"""Compare two repositories and sort the result into a factual group."""

import re

from .gitdata import iso
from .text import (
    is_release_page,
    links_to,
    name_match,
    names_original,
    new_links,
    normalize_name,
    readme_credit,
    text_overlap,
    topic_overlap,
    visible,
)

# Most important first. The wording states what was found, not what it means.
KINDS = {
    "few_sources_download": "Same name and its own download, but far fewer source files",
    "copy_new_download": "Shares content, adds a download link but no link to the checked project",
    "copy_new_download_linked": "Shares content, adds a download link and names the checked project",
    "order_unclear": "Shares content, but is older or has more stars than the checked project",
    "copy": "Shares content, no download link of its own recognised",
    "unclear": "Could not be judged",
    "no_shared_files": "Similar name or topic, few or no files in common",
}

COPIED_README = 0.3
TOPIC_NEEDED = {"same": 0.3, "contains": 0.5}
OWN_TOPIC_NEEDED = 0.5
MIN_SHARED = 10
SHARED_FILES = 0.1
SHARED_PATHS = 0.6  # unrelated projects made with one framework reach 0.4
FEW_SOURCES = 5
MANY_SOURCES = 50
FEW_SOURCES_RATIO = 0.05

_EMPTY = {
    "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391",
    "473a0f4c3be8a93681a267e3b1e9a7dcda1185436fe141f7749120a303721813",
}
_LICENCE = re.compile(r"^(?:licen[sc]e|copying|unlicense)", re.I)
_NOTICE = re.compile(r"^(?:licen[sc]e|copying|notice|third.?party|authors|credits)", re.I)
_README = re.compile(r"readme(?:\.(md|markdown|mdown|rst|adoc|asciidoc|org|txt))?", re.I)
_IGNORED_FOLDERS = {"node_modules", "vendor", "third_party", "third-party", ".github", ".git"}
_LOCKS = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "cargo.lock", "poetry.lock", "uv.lock",
    "go.sum", "gradle-wrapper.jar", "gradle-wrapper.properties", "bun.lock", "bun.lockb",
}  # fmt: skip
_FONTS = re.compile(r"\.(?:ttf|otf|woff2?|eot)$", re.I)
_IMAGES = re.compile(r"\.(?:png|jpe?g|webp|ico|icns|svg)$", re.I)
_COMMON_NAMES = {
    "readme.md", "readme.rst", "readme", "contributing.md", "changelog.md", "security.md",
    "code_of_conduct.md", "agents.md", "claude.md", "index.html", "robots.txt", "sitemap.xml",
    "package.json", "tsconfig.json", "requirements.txt", "pyproject.toml", "setup.py",
    "cargo.toml", "go.mod", "makefile", "dockerfile", "cmakelists.txt", "__init__.py",
    "__main__.py", "main.py", "main.rs", "lib.rs", "mod.rs", "main.go", "main.c", "main.cpp",
    "index.js", "index.ts", "index.tsx", "app.tsx", "vite.config.ts", "skill.md", "build.rs",
    "install.sh",
}  # fmt: skip
# Everything else counts as source, so a rare language is never called empty.
_NOT_SOURCE = re.compile(
    r"\.(?:md|mdx|rst|txt|adoc|pdf|docx?|json|jsonl|ya?ml|toml|ini|cfg|conf|xml"
    r"|csv|tsv|lock|sum|svg|png|jpe?g|gif|webp|avif|ico|icns|bmp|mp[34]|mov|webm|wav|ogg|flac"
    r"|ttf|otf|woff2?|eot|zip|rar|7z|gz|tgz|xz|bz2|tar|exe|msi|dmg|pkg|apk|ipa|deb|rpm|jar|dll"
    r"|so|dylib|a|lib|bin|dat|db|sqlite|pem|crt|onnx|safetensors|pt|gguf|npy|npz|parquet|map)$",
    re.I,
)
_RECIPE = re.compile(
    r"(?:^|/)(?:dockerfile|pkgbuild|flake\.nix)$|\.(?:patch|diff|nuspec|spec)$"
    r"|(?:^|/)(?:formula|casks)/|^\.github/workflows/[^/]*(?:release|build|publish|package)",
    re.I,
)
_REPACKAGED = re.compile(
    r"\b(?:unofficial|port of|wrapper|mirror|compiled from|(?:pre)?built (?:from|binaries)"
    r"|builds of|portable (?:build|version)|closed[- ]source)\b",
    re.I,
)


def _parts(path):
    return path.lower().split("/")


def comparable_files(files, keep=()):
    """Drop files that unrelated projects often share, except the contents in keep."""
    kept = {}
    for path, blob in files.items():
        *folders, name = _parts(path)
        if blob not in keep and (
            blob in _EMPTY
            or name.startswith(".")
            or name in _LOCKS
            or _LICENCE.match(name)
            or _FONTS.search(name)
            or _IGNORED_FOLDERS & set(folders)
        ):
            continue
        kept[path] = blob
    return kept


def comparable_pair(original, candidate):
    """Comparable files of two snapshots. Files of the original count in every folder."""
    theirs = comparable_files(original.files)
    return theirs, comparable_files(candidate.files, set(theirs.values()))


def source_count(files):
    """Count distinct source files among comparable files."""
    return len({blob for path, blob in files.items() if not _NOT_SOURCE.search(path)})


def path_ends(paths):
    """Last folder and file name, so moving a copied folder does not hide it."""
    return {
        "/".join(parts[-2:])
        for parts in map(_parts, paths)
        if parts[-1] not in _COMMON_NAMES and not _IMAGES.search(parts[-1])
    }


def notice_paths(files):
    """Licence and credit files in the top folder."""
    return [p for p in files if "/" not in p and _NOTICE.match(p)][:5]


def readme_path(files):
    """The README that GitHub shows: from .github, then the top folder, then docs."""
    kinds = ["md", "markdown", "mdown", "rst", "adoc", "asciidoc", "org", None, "txt"]
    found = []
    for path in files:
        folder, _, name = path.rpartition("/")
        match = _README.fullmatch(name)
        if match and folder.lower() in (".github", "", "docs"):
            kind = match[1] and match[1].lower()
            found.append(([".github", "", "docs"].index(folder.lower()), kinds.index(kind), path))
    return min(found)[2] if found else None


def shared(original, candidate):
    """Compare two snapshots. Ids are None when the formats cannot be compared."""
    theirs, mine = comparable_pair(original, candidate)
    result = {"commits": None, "files": None, "files_share": None, "files_share_of_original": None}
    if original.object_format == candidate.object_format:
        same = {b for b in mine.values() if b in original.blobs}
        commits = {*original.commits, *original.other_commits}
        result["commits"] = len(commits & {*candidate.commits, *candidate.other_commits})
        result["files"] = len(same)
        result["files_share"] = len(same) / max(1, len(set(mine.values())))
        current = set(theirs.values())
        result["files_share_of_original"] = len(same & current) / max(1, len(current))
    ends, original_now = path_ends(mine), path_ends(theirs)
    original_past = path_ends(comparable_files(dict.fromkeys(original.past_paths)))
    common = ends & (original_now | original_past)
    result["paths"] = len(common)
    result["paths_share"] = len(common) / max(1, len(ends))
    result["paths_share_of_original"] = len(common & original_now) / max(1, len(original_now))
    return result


def is_shared_copy(numbers):
    if numbers["commits"]:
        return True
    files = numbers["files"] or 0
    if files >= 3 and numbers["files_share_of_original"] >= 0.5:
        return True  # most of a small project
    if files >= MIN_SHARED and (
        max(numbers["files_share"], numbers["files_share_of_original"]) >= SHARED_FILES
    ):
        return True
    return numbers["paths"] >= MIN_SHARED and (
        max(numbers["paths_share"], numbers["paths_share_of_original"]) >= SHARED_PATHS
    )


def first_dates(original, candidate):
    """For identical files, count in which repository the oldest commit has them."""
    counts = {"original": 0, "candidate": 0, "same": 0}
    _, files = comparable_pair(original, candidate)
    for blob in set(files.values()):
        theirs, mine = original.blobs.get(blob), candidate.blobs.get(blob)
        if theirs and mine:
            counts["same" if theirs == mine else "original" if theirs < mine else "candidate"] += 1
    return counts


def likeness(original, candidate, known_readmes, readme):
    """How far name, README text and topic resemble the original."""
    repo, other = original["repo"], candidate["repo"]
    overlaps = [text_overlap(known, readme) for known in known_readmes]
    return {
        "name": name_match(repo["name"], other["name"]),
        "readme": max((o for o in overlaps if o is not None), default=None),
        "topic": topic_overlap(
            original["summary"], repo["name"], other["description"] + "\n" + readme
        ),
        # The other way round: is what the candidate says about itself true of the original?
        "own_topic": topic_overlap(
            other["description"], repo["name"], repo["description"] + "\n" + original["readme"]
        ),
    }


def resembles(like):
    """First filter. Links never exclude a repository, because a copier chooses them."""
    if (like["readme"] or 0) >= COPIED_README:
        return True
    if like["name"] == "same" and (like["own_topic"] or 0) >= OWN_TOPIC_NEEDED:
        return True
    return bool(like["name"]) and (like["topic"] or 0) >= TOPIC_NEEDED[like["name"]]


def _named_after(name, owner):
    """Whether an account is called like the project, or like the project and a suffix."""
    letters = normalize_name(name)
    suffix = r"(?:-.+|app|hq|dev|ai|labs?|team|official|org|io)?"
    return len(letters) >= 4 and bool(re.fullmatch("-?".join(letters) + suffix, owner, re.I))


def _day(seconds):
    return seconds and iso(seconds)[:10]


def compare(original, candidate):
    """Compare two records and return all facts with the group they lead to.

    Records have "repo", and either "error" or "snapshot", "readme" and "notices".
    The original also has "summary" and "holders". A candidate may have
    "known_readmes" (older versions of the original's README) and "rehashed".
    """
    repo, other = original["repo"], candidate["repo"]
    facts = {
        "repo": other["full_name"],
        "stars": other["stars"],
        "created_at": other["created_at"],
        "original": repo["full_name"],
        "original_stars": repo["stars"],
        "original_created_at": repo["created_at"],
        "name": name_match(repo["name"], other["name"]),
        "owner_named_after_project": _named_after(repo["name"], other["owner"]),
    }
    for record in (original, candidate):
        if record.get("error"):
            # The file that could not be read may belong to the other one.
            reason = f"{record['repo']['full_name']} could not be compared: {record['error']}"
            return facts | {"kind": "unclear", "reason": reason}

    first, second, readme = original["snapshot"], candidate["snapshot"], candidate["readme"]
    known = [original["readme"], *candidate.get("known_readmes", [])]
    links = new_links(known, readme, repo["full_name"], other["full_name"])
    numbers = shared(first, second)
    theirs, mine = comparable_pair(first, second)
    # A release always has a tag, so the release page of a repository without tags is empty.
    release = any(
        second.tags or not (is_release_page(url) and links_to(url, other["full_name"]))
        for url in links["own"]
    )
    # An old repository can be emptied and renamed. Then its present content is younger.
    begun = iso(second.first_commit) if second.replaced_history else ""
    facts |= likeness(original, candidate, known, readme)
    facts |= {
        "older": max(begun, other["created_at"]) < repo["created_at"],
        "has_readme": bool(readme.strip()),
        "links": links,
        "release": release,
        "new_download": release or any(links[k] for k in ("script", "other_account", "file_host")),
        "readme_credit": readme_credit(known, readme, repo["full_name"]),
        "description_credit": links_to(other["description"], repo["full_name"]),
        "licence_credit": names_original(
            candidate["notices"].values(),
            repo["full_name"],
            original["holders"],
            original["notices"].values(),
        ),
        "original_links_itself": links_to(visible(original["readme"]), repo["full_name"]),
        "shared": numbers,
        "rehashed": candidate.get("rehashed"),
        "same_object_format": first.object_format == second.object_format,
        "history_complete": first.history_complete and second.history_complete,
        "source_files": source_count(mine),
        "original_source_files": source_count(theirs),
        "files": len(second.files),
        "original_files": len(first.files),
        "first_commit": _day(second.first_commit),
        "replaced_history": second.replaced_history,
        "earlier_folders": second.earlier_folders,
        "first_dates": first_dates(first, second) if numbers["files"] else None,
    }
    kind, reason = _classify(facts, first, second, readme)
    return facts | {"kind": kind, "reason": reason}


def _few_sources_reason(facts, snapshot, readme):
    """What may explain that a repository has few source files, or None."""
    past = [path for path in snapshot.past_paths if not _NOT_SOURCE.search(path)]
    enough = max(2 * FEW_SOURCES, facts["original_source_files"] * FEW_SOURCES_RATIO)
    if not resembles(facts):
        return "only the name is similar"
    if facts["older"]:
        return "it is older than the checked project"
    if facts["description_credit"]:
        return "its description names the checked project"
    if facts["readme_credit"] in ("added", "account"):
        return "its README has a new link to the checked project or its owner"
    if facts["licence_credit"]:
        return "its licence files name the checked project or its copyright holder"
    if snapshot.submodules:
        return "it includes other repositories"
    if any(_RECIPE.search(path) for path in snapshot.files):
        return "it holds a build recipe"
    if words := _REPACKAGED.search(visible(readme)):
        return f"its README says '{words[0]}'"
    if len(past) >= enough and not snapshot.replaced_history:
        return "other branches or older versions hold more"
    if not snapshot.history_complete:
        return "its history could only be read in part"
    return None


def _classify(facts, first, second, readme):
    numbers, links = facts["shared"], facts["links"]
    sampled = facts["rehashed"] or {"tried": 0, "equal": 0}
    copied = (
        is_shared_copy(numbers)
        or (facts["readme"] or 0) >= COPIED_README
        or (sampled["equal"] >= 3 and sampled["equal"] * 2 >= sampled["tried"])
    )
    few = (
        facts["name"] == "same"
        and facts["source_files"] <= FEW_SOURCES
        and facts["original_source_files"] >= MANY_SOURCES
        and facts["source_files"] < facts["original_source_files"] * FEW_SOURCES_RATIO
        and not numbers["commits"]
    )
    if few and facts["release"]:
        reason = _few_sources_reason(facts, second, readme)
        if not reason:
            return "few_sources_download", None
        if not copied:
            return "unclear", f"few source files, but {reason}"
    elif few and not copied and not facts["older"] and any(links[k] for k in links if k != "own"):
        return "unclear", "few source files, and its README links files, pages or contacts elsewhere"
    if copied:
        if facts["older"] or facts["stars"] > facts["original_stars"]:
            return "order_unclear", None
        if not facts["new_download"]:
            return "copy", None
        linked = facts["readme_credit"] == "added" or facts["description_credit"]
        return ("copy_new_download_linked" if linked else "copy_new_download"), None
    if resembles(facts) or sampled["equal"]:  # if not, it is a namesake like many others
        if not facts["same_object_format"]:
            return "unclear", "file fingerprints use different formats"
        if not first.history_complete:
            return "unclear", "the history of the checked project could only be read in part"
    return "no_shared_files", None
