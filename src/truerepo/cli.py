"""Find GitHub repositories that look like another project, and show the evidence."""

import argparse
import errno
import json
import os
import re
import shutil
import signal
import sys
import textwrap
import time
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import quote

from . import __version__, github
from .collect import Cache, gather
from .evidence import KINDS
from .scan import about, examine, failures, find_groups, find_other_sources, select, unreadable
from .text import is_package

NOTE = (
    "Copying may be allowed by the licence.\n"
    "These are facts about public data, not a finding of wrongdoing or malware."
)
UNREADABLE = (
    "Files and history could not be read, so only names, descriptions and READMEs were compared"
)
PARTLY_READ = (
    "Not all of the checked project's history could be read, so some lookalikes may be missing, "
    "or even its original."
)
TRY_AGAIN = "Not fully read, try again later"
NO_TOKEN = "GITHUB_TOKEN is not set"
NO_WORDS = "it holds no words that GitHub finds in only a few files"
PATIENCE = "This can take a few minutes."
SCREEN = 25  # lines that stay visible in a small terminal
STOPS = [getattr(signal, n) for n in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, n)]
CREDIT = {
    "added": "README has a new line that links to the checked project",
    "account": "README has a new link to the owner of the checked project",
    "copied": "README links to the checked project only where that project's README does too",
    None: "README has no link to the checked project",
}
LINKS = {
    "own": "links its own download",
    "script": "links its own install script",
    "other_account": "links a download of another account",
    "file_host": "links a file-sharing site",
    "elsewhere": "links a file or page elsewhere",
    "contact": "links a messenger contact",
}


def printable(value):
    """Names from other people's repositories may hold terminal control codes."""
    text = str(value).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return "".join(c if c.isprintable() else "?" for c in text)


def quoted(value, length=160):
    """Mark text from a repository, so it cannot become a link or pass for our own words."""
    return "`" + printable(value).replace("`", "")[:length] + "`"


def link_facts(links, release):
    """Name the download and contact links, files first."""
    facts = []
    for kind, label in LINKS.items():
        urls = sorted(links[kind], key=lambda url: not is_package(url))
        if kind == "own" and not release:
            label = "links its own releases page"
            label += ", but has no tags" if release is False else ""  # None: tags were not read
        if urls:
            more = f" and {len(urls) - 2} more" if len(urls) > 2 else ""
            facts.append(f"{label}: {', '.join(map(quoted, urls[:2]))}{more}")
    return facts


def describe(project):
    """Describe the project that was named in the same words as the results."""
    numbers = f"{project['stars']} stars, created {project['created_at'][:10]}"
    if project["source_files"] is not None:
        numbers += f", {project['source_files']} source files"
    if project.get("parent"):
        numbers += f", a fork of {quoted(project['parent'])}"
    return [numbers, *link_facts(project["links"], project["release"])]


def explain(result):
    """Describe one result as short factual statements."""
    created, other = (result[key].replace("T", " ") for key in ("created_at", "original_created_at"))
    end = 16 if created[:10] == other[:10] else 10  # the time only matters on the same day
    facts = [
        f"{result['stars']} stars, created {created[:end]} "
        f"(checked project: {result['original_stars']} stars, {other[:end]})"
    ]
    if result.get("reason"):
        facts.append(quoted(result["reason"], 400))
    if result.get("group"):
        shares = "shares contacts, text or commit titles with lookalikes of other projects"
        facts.append(f"{shares} (group {result['group']})")
    if result["owner_named_after_project"]:
        facts.append("account name starts with the project name")
    if "shared" not in result:
        return facts

    numbers = result["shared"]
    facts.append(
        f"{result['source_files']} source files (checked project: {result['original_source_files']})"
    )
    if numbers["files"] is None:
        facts.append(f"{numbers['paths']} matching paths, file fingerprints use another format")
    else:
        facts.append(
            f"{numbers['files']} identical files, {numbers['paths']} matching paths, "
            f"{numbers['commits']} shared commits"
            + ("" if result["history_complete"] else " (only part of the history was read)")
        )
    if result.get("commits_also_in"):
        # Then both may come from that repository.
        facts.append(f"every shared commit is also in {quoted(result['commits_also_in'])}")
    if result.get("files_also_in"):
        holder = quoted(result["files_also_in"])
        facts.append(f"every identical file is also in {holder}, which had most of them first")
    if back := result.get("original_in_history"):
        files = "" if back["files"] is None else f"{back['files']} files and "
        facts.append(f"its history holds {files}{back['paths']} paths of the checked project")
    if result["rehashed"] and result["rehashed"]["tried"]:
        facts.append("{equal} of {tried} sampled files are identical".format(**result["rehashed"]))
    if result["readme"] is not None:
        facts.append(f"{result['readme']:.0%} README overlap")
    credit = CREDIT[result["readme_credit"]]
    if not result["readme_credit"] and not result["original_links_itself"]:
        credit += " (that project's own README has none either)"
    facts.append(credit if result["has_readme"] else "there is no README")
    if result["description_credit"]:
        facts.append("the description names the checked project")
    if result["licence_credit"]:
        # An older project does not name a newer one. The newer one may have taken its licence file.
        whose = "the same" if result["older"] else "its"
        facts.append(f"licence files name the checked project or {whose} copyright holder")
    dates = result["first_dates"]
    if dates and dates["original"] + dates["candidate"]:
        facts.append(
            f"commit dates put {dates['original']} shared files first in the checked project, "
            f"{dates['candidate']} first here and {dates['same']} at the same time "
            "(dates can be set freely)"
        )
    if (result["first_commit"] or "") > result["created_at"][:10]:
        facts.append(f"oldest commit on the main branch is from {result['first_commit']}")
    if result["replaced_history"]:
        folders = ", ".join(map(quoted, result["earlier_folders"][:4]))
        facts.append("an older tag holds a different history" + (f" ({folders})" if folders else ""))
    if source := result.get("other_source"):
        facts.append(f"shares {source['files']} files with {quoted(source['repo'])}")
        if places := ", ".join(source["named_in"]):
            facts.append(f"names that project or its copyright holder in: {places}")
    return facts + link_facts(result["links"], result["release"])


def shown(kind, results):
    """Results worth a line of their own."""

    def matters(result):
        return (
            result["shared"]["files"]
            or result.get("other_source")
            or result.get("group")
            or result["stars"] > result["original_stars"]  # which one do people look for?
        )

    matches = [r for r in results if r["kind"] == kind]
    return list(filter(matters, matches)) if kind == "no_shared_files" else matches


def for_json(facts):
    """What the code calls the original is the project that was checked. It may be the copy."""
    if isinstance(facts, list):
        return [for_json(item) for item in facts]
    if not isinstance(facts, dict):
        return facts
    return {key.replace("original", "project"): for_json(value) for key, value in facts.items()}


def progress(text):
    print(text, file=sys.stderr, flush=True)


def fitted(text):
    """Wrap long lines for a terminal, which would lose their indentation. A file gets them whole."""
    if not sys.stdout.isatty():
        return text
    width, lines = max(20, shutil.get_terminal_size().columns - 1), []
    keep = {"break_long_words": False, "break_on_hyphens": False}  # links stay whole
    for line in text.split("\n"):
        words = line.lstrip()
        start = line[: len(line) - len(words)]
        lines += textwrap.wrap(words, width, initial_indent=start, subsequent_indent=start + "  ", **keep) or [""]
    return "\n".join(lines)


def no_code_search(found):
    """Why no repository was found by a project's code. None if GitHub was asked, or if that failed."""
    code = found.get("code")
    return NO_TOKEN if code is False else NO_WORDS if code == [] else None


def run_check(args):
    repo = github.get_repo(args.repo)
    fork = f", a fork of {repo['parent']}" if repo.get("parent") else ""
    progress(f"Searching GitHub for repositories like {repo['full_name']}{fork}")
    cache = Cache()
    found = gather(repo, cache)
    what = "its commits or code" if github.has_token() else "its commits"
    progress(f"Reading the project itself and asking GitHub who else has {what}")
    original, pairs = examine(
        repo, found, cache, lambda count: progress(f"Repositories to compare: {count}. {PATIENCE}")
    )
    project, results, failed = about(original), select(pairs), failures(found, original, pairs)
    cut, reason = found["finished"] and not found["complete"], no_code_search(found)
    unread = [f"{UNREADABLE}: {printable(error)}" for error in unreadable([original]).values()]
    if "snapshot" in original and not original["snapshot"].history_complete:
        unread.append(PARTLY_READ)
    unread += ["GitHub had more search results than were read."] if cut else []
    if reason:
        unread.append(f"GitHub could not be searched for the code of this project, because {reason}.")
    again = [f"{TRY_AGAIN}: {name}: {printable(error)}" for name, error in failed.items()]
    if args.json:
        data = {  # the last five are the same as in report.json
            "project": project,
            "looked_at": len(found["candidates"]),
            "failed": failed,
            "unreadable": unreadable([original]),
            "incomplete_search": [repo["full_name"]] if cut else [],
            "code_not_searched": {repo["full_name"]: reason} if reason else {},
            "results": for_json(results),
        }
        print(json.dumps(data, indent=2))
        for line in unread + again:
            progress(line)
        return 1 if failed else 0
    head = [f"Checked project: {repo['full_name']}", *(f"  {fact}" for fact in describe(project))]
    # The project that was named may be the lookalike. Then its original should not come last.
    first = [
        r["repo"]
        for r in results
        if r["similar"]
        and r.get("older", r["created_at"] < r["original_created_at"])
        and r["stars"] > r["original_stars"]
    ]
    more = f" and {len(first) - 3} more" if len(first) > 3 else ""
    clue = [f"Older and with more stars: {', '.join(first[:3])}{more}"] if first else []
    out = [*head, f"Repositories looked at: {len(found['candidates'])}", *clue]
    counts = Counter(result["kind"] for result in results)
    for kind, title in KINDS.items():
        matches = shown(kind, results)
        if counts[kind]:
            out += ["", f"{title}: {counts[kind]}"]
        for result in matches:
            out += [f"  {result['repo']}", *(f"    {fact}" for fact in explain(result))]
        if counts[kind] > len(matches):
            out.append(f"  Listed only with --json: {counts[kind] - len(matches)} more")
    if not results:
        out += ["", "None of them resembles it."]
    if again:
        out += ["", *again]
    if fitted("\n".join(out)).count("\n") >= SCREEN:  # the first group has scrolled out of sight
        out += ["", "Summary, the most important group first. The details are above."]
        out += [*head[:2], *clue]
        out += [f"  {counts[kind]:4}  {title}" for kind, title in KINDS.items() if counts[kind]]
        out += [f"  {len(failed):4}  {TRY_AGAIN}"] if failed else []
    for line in unread:
        out += ["", line]
    print(fitted("\n".join([*out, "", NOTE])))
    return 1 if failed else 0


def write_report(folder, started, targets, results, groups, incomplete, no_code, failed, unread):
    """no_code, failed and unread: project -> reason."""
    data = {
        "started": started,
        "projects": len(targets),
        "failed": failed,
        "unreadable": unread,
        "incomplete_search": incomplete,
        "code_not_searched": no_code,
        "results": for_json(results),
        "groups": for_json(groups),
    }
    (folder / "report.json").write_text(json.dumps(data, indent=1), "utf-8")

    out = ["# Scan report", "", NOTE, "", "Review every entry by hand before sharing it.", ""]
    out += [f"Projects checked: {len(targets)}. Results: {len(results)}.", ""]
    out += ["A repository that resembles two projects is listed twice.", ""]
    out += [f"GitHub was read on {started} or later. Repositories change.", ""]
    if incomplete:
        out += [f"Projects with more search results than were read: {len(incomplete)}.", ""]
    for reason, count in Counter(no_code.values()).items():
        out += [f"Projects whose code GitHub could not be searched for, because {reason}: {count}.", ""]
    if failed:
        out += ["Not fully read, run the scan again:", ""]
        out += [f"- {quoted(name)}: {quoted(error)}" for name, error in failed.items()] + [""]
    if unread:
        out += [f"{UNREADABLE}:", ""]
        out += [f"- {quoted(name)}: {quoted(error)}" for name, error in unread.items()] + [""]
    out += ["| Finding | Repositories |", "|---|---|"]
    counts = Counter(r["kind"] for r in results)
    out += [f"| {title} | {counts[kind]} |" for kind, title in KINDS.items()]
    out += ["", "## Shared contacts, text or commit titles across different projects", ""]
    for number, group in enumerate(groups, 1):
        out += [f"### Group {number}: {len(group['repositories'])} repositories", ""]
        out += ["Repositories: " + ", ".join(map(quoted, group["repositories"])), ""]
        out += ["Similar to: " + ", ".join(map(quoted, group["originals"])), ""]
        out += [f"- {what}: {quoted(v)}" for what, values in group["clues"].items() for v in values]
        out.append("")
    for kind, title in KINDS.items():
        matches = shown(kind, results)
        if counts[kind]:
            out += [f"## {title}", ""]
            for r in matches:
                names = f"{quoted(r['repo'])} (similar to {quoted(r['original'])})"
                out.append(f"- {names}: " + "; ".join(explain(r)))
            if counts[kind] > len(matches):
                out += ["", f"Listed only in report.json: {counts[kind] - len(matches)} more."]
            out.append("")
    (folder / "report.md").write_text("\n".join(out), "utf-8")


def fetch_targets(since, limit):
    found, _, cut = github.search(f"created:>={since}", "stars", limit)
    if cut:
        raise github.GitHubError("GitHub did not finish the search for new projects")
    if not found:  # an error, so that the next run searches again
        raise github.GitHubError(f"GitHub has no project from {since} or later")
    return found


def run_scan(args):
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    key = f"{args.since}-{args.limit}"
    cache = Cache(folder / "cache" / quote(key, safe=""))  # another scan reads everything again
    started = cache.get("scan", "started", lambda: time.strftime("%Y-%m-%d"))
    targets = cache.get("scan", "targets", lambda: fetch_targets(args.since, args.limit))
    print(f"Projects to check: {len(targets)}. Ctrl+C stops, the same command continues.", flush=True)
    failed, incomplete, no_code, originals, pairs = {}, [], {}, [], []
    for number, repo in enumerate(targets, 1):
        name = repo["full_name"]
        try:
            found = gather(repo, cache)
        except github.GitHubError as error:
            failed[name] = str(error)
            print(f"{number}/{len(targets)} {name}: FAILED, {error}", flush=True)
            continue
        original, new = examine(repo, found, cache)
        if found["finished"] and not found["complete"]:
            incomplete.append(name)
        if reason := no_code_search(found):
            no_code[name] = reason
        originals.append(original)
        pairs += new
        failed |= failures(found, original, new)
        looked, similar = len(found["candidates"]), sum(result["similar"] for _, result in new)
        print(f"{number}/{len(targets)} {name}: {looked} looked at, {similar} similar", flush=True)

    find_other_sources(originals, pairs)
    groups = find_groups(originals, pairs)
    results = select(pairs)
    unread = unreadable(originals)
    write_report(folder, started, targets, results, groups, incomplete, no_code, failed, unread)
    print(
        f"Finished. Results: {len(results)}. Groups with shared contacts, text or commit titles: "
        f"{len(groups)}. Not fully read: {len(failed)}.\nReport: {folder / 'report.md'}"
    )
    return 1 if failed else 0


def repository(text):
    """Accept owner/name or the address of a repository."""
    match = re.fullmatch(
        r"(?:https?://)?(?:www\.)?(?:github\.com/)?([\w-]+/[\w.-]+?)(?:\.git)?/?", text, re.A
    )
    if not match:
        raise argparse.ArgumentTypeError("expected owner/name")
    return match[1]


def past_day(text):
    """Accept a date. For anything else GitHub's search would just find nothing."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a date like 2026-11-26") from None
    if day > date.today():
        raise argparse.ArgumentTypeError("this day is still to come")
    return day.isoformat()


def stop_as_with_ctrl_c():
    """A closed terminal or a kill would otherwise leave git running, without its limits."""
    for number in STOPS:
        if signal.getsignal(number) is signal.SIG_DFL:  # nohup sets SIGHUP to "ignore"
            signal.signal(number, signal.default_int_handler)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="truerepo", description=__doc__)
    parser.add_argument("--version", action="version", version=f"truerepo {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    one = commands.add_parser("check", help="check one repository")
    one.add_argument("repo", metavar="owner/name", type=repository)
    one.add_argument("--json", action="store_true", help="print all facts as JSON")
    one.set_defaults(run=run_check)

    many = commands.add_parser("scan", help="check the most-starred new repositories")
    many.add_argument(
        "--since", required=True, type=past_day, metavar="YYYY-MM-DD",
        help="created on this day or later",
    )  # fmt: skip
    many.add_argument(
        "--limit", type=int, default=100, choices=range(1, 101), metavar="1-100",
        help="how many projects to check (default: 100)",
    )  # fmt: skip
    many.add_argument("--out", default="data", help="folder for the reports (default: data)")
    many.set_defaults(run=run_scan)

    args = parser.parse_args(argv)
    if not shutil.which("git"):  # otherwise every repository would fail, hours later
        print("error: git was not found", file=sys.stderr)
        return 2
    stop_as_with_ctrl_c()
    try:
        code = args.run(args)
        sys.stdout.flush()
        return code
    except OSError as error:
        if error.filename is None and error.errno in (errno.EPIPE, errno.EINVAL):
            # Whoever read our output, such as head, has seen enough. Python would complain at the end.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return 1
        print(f"error: {error}", file=sys.stderr)
        return 2
    except github.GitHubError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        for number in STOPS:  # a closed terminal sends two, and the last threads have to clean up
            signal.signal(number, signal.SIG_IGN)
        print("stopping, this can take a few seconds", file=sys.stderr)
        return 130
