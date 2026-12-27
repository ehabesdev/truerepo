"""Read the metadata of candidates, compare them and look for links between them."""

import hashlib
import re
from collections import Counter
from dataclasses import asdict

from . import github, gitdata
from .collect import CODE_TRIES, gather_code, gather_history, in_threads, is_legal, telling_runs
from .evidence import (
    KINDS,
    MIN_SHARED,
    comparable_files,
    compare,
    is_shared_copy,
    likeness,
    notice_paths,
    path_ends,
    readme_path,
    resembles,
    shared,
    source_count,
)
from .groups import features, find
from .text import (
    MIN_SHINGLES,
    copyright_holders,
    is_release_page,
    links_to,
    name_match,
    names_original,
    new_links,
    shingles,
    visible,
)

MAX_REHASHED = 12
CODE_FILES = 8  # read at a time
CODE_ROUNDS = 4
CODE_BYTES = 384 * 1024  # GitHub does not search longer files
EARLY_SECONDS = 3 * 24 * 3600
NOTICE_BYTES = 64 * 1024
UNEXPLAINED = ("no_shared_files", "unclear")  # the files may come from another project
TIMED_OUT = "its history took too long to download, so only its newest version was read"
_OWN_LICENCE = re.compile(r"(?:licen[sc]e|copying)(?!.*(?:third|3rd))", re.I)
_NAME_WORDS = re.compile(r"[A-Z]{3,}(?![a-z])|[A-Za-z][a-z]{2,}")  # songList, song_list, SONGList
_HASH = re.compile(r"[\da-f]{8,}", re.I)  # in names that a program made
# Only the path counts: a program could be offered as setup.exe?x=.png
_PICTURE = re.compile(r"[^?#]+\.(?:png|jpe?g|gif|webp|avif|svg|mp4|webm|mov)(?:[?#]|$)", re.I)


def _failure(error):
    """Mark a repository to be read again. One odd repository must not stop a long scan."""
    expected = isinstance(error, (github.GitHubError, gitdata.TemporaryError))
    return {"error": str(error) if expected else f"unexpected {error!r}", "temporary": True}


def _blob_id(data, object_format):
    """The id that git gives to a file with this content."""
    return hashlib.new(object_format, b"blob %d\0" % len(data) + data).hexdigest()


def fetch_metadata(full_name, limit=None):
    try:
        snapshot = gitdata.snapshot(full_name, limit)
    except gitdata.TemporaryError:
        raise
    except gitdata.GitError as error:
        return {"error": str(error)}

    def read(path, limit=github.MAX_TEXT_BYTES):
        return github.get_text(full_name, path, snapshot.head, limit)

    path = readme_path(snapshot.files)
    readme = read(path) if path else ""
    if readme.strip() in snapshot.files:  # a symbolic link: GitHub returns the path in it
        readme = read(readme.strip())
    notices = {path: read(path, NOTICE_BYTES) for path in notice_paths(snapshot.files)}
    return {"snapshot": asdict(snapshot), "readme": readme, "notices": notices}


def _load(cache, kind, name, make, keep=lambda value: True):
    """Return what make() read, or why it failed. Failures that may pass are not kept."""
    try:
        return dict(cache.get(kind, name, make, keep))
    except Exception as error:
        return _failure(error)


def load_metadata(cache, full_name, limit=None):
    """Return snapshot, readme and notices, or an error."""
    kind = "git-small" if limit else "git"  # another project may need more than was read with a limit

    def keep(new):  # the next run may read all of what took too long
        return not new.get("snapshot", {}).get("timed_out")

    record = _load(cache, kind, full_name, lambda: fetch_metadata(full_name, limit), keep)
    if "snapshot" in record:
        record["snapshot"] = gitdata.Snapshot(**record["snapshot"])
    return record


def fetch_past_readmes(full_name, path):
    """All READMEs a project has had, for one with too much history to read. At most 100."""
    revisions = github.get_commits(full_name, path) if path else []
    texts = in_threads(lambda revision: github.get_text(full_name, path, revision), revisions)
    return {"past_readmes": [text for text in texts if text]}


def past_readmes(original, candidate, cache):
    """Older READMEs of the original that a copier may have started from."""
    if original.get("past_readmes"):
        return original["past_readmes"]
    first, second = original["snapshot"], candidate["snapshot"]
    # The copier may have taken any version. An unchanged one is in the history of the original.
    readme = candidate["readme"]
    same = readme and _blob_id(readme.encode(), first.object_format) in first.blobs
    path, name = readme_path(first.files), original["repo"]["full_name"]
    if not path:
        return [readme] if same else []
    created = gitdata.epoch(candidate["repo"]["created_at"])
    last = max((date for date in second.commits.values() if date), default=created)
    if first.first_commit:
        common = first.commits.keys() & second.commits.keys()
        revisions = {
            first.commit_at(created),
            first.commit_at(last),
            max(common, key=lambda commit: (first.commits[commit] or 0, commit), default=None),
        }
    else:  # its history was not read, but GitHub finds the version of a day
        revisions = {f"HEAD@%7B{gitdata.iso(moment)[:10]}%7D" for moment in (created, last)}
    texts = [
        cache.get("past-readme", f"{name}@{r}", lambda: github.get_text(name, path, r))
        for r in sorted(revisions - {None, first.head})
    ]
    return [text for text in texts if text] + ([readme] if same else [])


def rehash(original, candidate):
    """Compare a few files across fingerprint formats.

    GitHub can store a repository with SHA-256 ids, which never equal SHA-1 ids.
    The original's text is read and hashed the way the candidate's format does.
    """
    first, second = original["snapshot"], candidate["snapshot"]
    if first.object_format == second.object_format:
        return None

    def by_end(files):
        return {"/".join(path.split("/")[-2:]): path for path in sorted(files, reverse=True)}

    revision = first.commit_at(gitdata.epoch(candidate["repo"]["created_at"])) or "HEAD"
    theirs, mine = map(by_end, map(comparable_files, (first.files, second.files)))
    ids = set(second.files.values())
    tried = equal = 0
    for end in sorted(theirs.keys() & mine.keys())[:MAX_REHASHED]:
        data = github.get_bytes(original["repo"]["full_name"], theirs[end], revision)
        if data and len(data) < github.MAX_TEXT_BYTES:
            tried += 1
            equal += _blob_id(data, second.object_format) in ids
    return {"tried": tried, "equal": equal}


def _is_part(name, longer):
    """Whether a name is in a longer one: anywhere if it is long enough, else as whole words."""
    words = rf"(?<![a-z\d]){re.escape(name.lower())}(?![a-z\d])"
    return bool(name_match(name, longer) or re.search(words, longer.lower()))


def _add(found, more):
    """Add the candidates of another search to found, and return their names."""
    known = {candidate["repo"]["full_name"] for candidate in found["candidates"]}
    new = [c for c in more["candidates"] if c["repo"]["full_name"] not in known]
    found["candidates"] = found["candidates"] + new
    found["complete"] = found["complete"] and more["complete"]
    found["finished"] = found["finished"] and more["finished"]
    return {candidate["repo"]["full_name"] for candidate in more["candidates"]}


def _failed(found, error):
    """Remember why another search failed, so that the next run does it again."""
    found["finished"], found["reason"] = False, str(error)
    return set()


def add_history(repo, snapshot, found, cache):
    """Add the repositories with commits of the project to found, and return their names."""
    dated = sorted((date, commit) for commit, date in snapshot.commits.items() if date)
    if not dated:  # empty, or only its newest version was read
        return set()
    # Work of others can come before the day the project came to GitHub, but a copy has all of it.
    published = snapshot.commit_at(gitdata.epoch(repo["created_at"])) or dated[0][1]
    try:
        more = gather_history(repo, list(dict.fromkeys([published, dated[0][1]])), cache)
    except github.GitHubError as error:
        return _failed(found, error)
    return _add(found, more)


def telling_files(repo, snapshot):
    """Source files that every copy should have, the ones with the most telling names first.

    What was there early and has not changed since is also in a copy that was made later.
    """
    dates = {
        path: snapshot.blobs.get(blob)
        for path, blob in comparable_files(snapshot.files).items()
        # No main.py or index.js, which are in many projects.
        if source_count({path: blob}) and path_ends([path]) and not is_legal(path)
    }
    start = max(gitdata.epoch(repo["created_at"]), snapshot.first_commit or 0) + EARLY_SECONDS
    oldest = sorted(date for date in dates.values() if date)[:CODE_FILES]
    until = max([start, *oldest])  # a few files at least
    names = {
        path: _HASH.sub("", path.split("/")[-1].rsplit(".", 1)[0])
        for path, date in dates.items()
        if not date or date <= until  # no date: only part of the history was read
    }
    words = {path: set(_NAME_WORDS.findall(name)) for path, name in names.items()}
    words = {path: {word.lower() for word in found} for path, found in words.items()}
    chosen = []
    for path in sorted(words, key=lambda p: (-min(len(words[p]), 6), -sum(map(len, words[p])), p)):
        if all(2 * len(words[path] & words[other]) <= len(words[path]) for other in chosen):
            chosen.append(path)
        if len(chosen) == CODE_FILES * CODE_ROUNDS:
            break
    return chosen


def code_phrases(repo, snapshot):
    """Words from the project's code to search for, the most telling ones first."""

    def read(path):
        try:
            data = github.get_bytes(repo["full_name"], path, snapshot.head, CODE_BYTES) or b""
        except github.GitHubError as error:
            if not error.code:  # it may work the next time
                raise
            return {}
        return telling_runs(repo, github.decode(data)) if len(data) < CODE_BYTES else {}

    paths, files, found = telling_files(repo, snapshot), [], set()
    while paths and len(found) < CODE_TRIES:
        files += in_threads(read, paths[:CODE_FILES])
        paths = paths[CODE_FILES:]
        # What several files say is a heading that all of them have, and not about one of them.
        times = Counter(run for runs in files for run in runs)
        own = [[(runs[run], run) for run in runs if times[run] == 1] for runs in files]
        found = {max(runs) for runs in own if runs}
    return [run for _, run in sorted(found, reverse=True)]


def add_code(repo, snapshot, found, cache):
    """Like add_history(), for the repositories that have the same words in their code."""
    try:
        # Without dates, the phrases may come from files that no copy has yet.
        more = gather_code(repo, lambda: code_phrases(repo, snapshot), cache, not snapshot.timed_out)
    except github.GitHubError as error:
        return _failed(found, error)
    found["code"] = more["phrases"] if more else False  # what was searched for, False: no token
    return _add(found, more) if more else set()


def may_be_the_original(result, holder):
    """Whether what a result shares could be its own, even if an older repository has all of it.

    If a copy is checked, its original must not look as if it came from another copy. So a result
    that is older or has more stars than the checked project needs a holder with more stars.
    """
    return result["kind"] == "order_unclear" and result["stars"] >= holder["stars"]


def note_older_relative(original, pairs):
    """Say in a result that an older project with more stars has every commit it shares.

    A project that was made from another one shares that one's commits with everything else that
    was made from it. Such a repository is listed, but it need not come from the checked project.
    Age alone does not make a source: an old repository can be filled with a newer project.
    See may_be_the_original() for the results that this is not said of.
    """
    first, repo = original.get("snapshot"), original["repo"]
    if not first or not first.history_complete:
        return
    mine = {*first.commits, *first.other_commits}
    read = [
        (record, result, record["snapshot"])
        for record, result in pairs
        if "snapshot" in record and "error" not in record  # what was compared
    ]
    common = [mine & {*snapshot.commits, *snapshot.other_commits} for *_, snapshot in read]
    older = [
        (-len(both), -record["repo"]["stars"], record["repo"]["created_at"], number)
        for number, ((record, result, _), both) in enumerate(zip(read, common))
        # Not by the day GitHub gives alone: a repository that was emptied and filled again is not older.
        if result.get("older") and record["repo"]["stars"] > repo["stars"]
    ]
    if not older:
        return
    source = min(older)[-1]  # the one that shares most; of several, the one with the most stars
    theirs, holder = {*read[source][2].commits, *read[source][2].other_commits}, read[source][0]["repo"]
    for number, ((_, result, snapshot), both) in enumerate(zip(read, common)):
        if number == source or may_be_the_original(result, holder):
            continue
        if both and both <= theirs and snapshot.history_complete:
            result["commits_also_in"] = holder["full_name"]


def note_earlier_holder(pairs, files):
    """Say in a result that an older repository has every identical file, and had most of them first.

    Then these files may come from there, and not from the checked project. Of several, the one with
    the most stars is named.

    files: name -> the project's files that a repository has now, that it ever had, and that it had
    before the project. Each is a number with one bit for every file.
    """

    def holds(name, now):
        _, ever, sooner = files[name]
        return now | ever == ever and 2 * (now & sooner).bit_count() > now.bit_count()

    older = [r["repo"] for r, result in pairs if result["kind"] == "order_unclear" and result["older"]]
    older.sort(key=lambda r: (-r["stars"], r["created_at"], r["full_name"]))
    for _, result in pairs:
        if result["kind"] in (*UNEXPLAINED, "few_sources_download") or "original_in_history" in result:
            continue  # the few files that are the same prove nothing here
        for holder in older:
            if may_be_the_original(result, holder):
                break  # the others have no more stars than this one
            if holds(holder["full_name"], files[result["repo"]][0]):
                result["files_also_in"] = holder["full_name"]
                break


def examine(repo, found, cache, tell=None):
    """Return the original's record and a (record, result) pair for each candidate that was read.

    Repositories that share the project's history are added to found, whatever they are called.
    tell() gets the number of candidates as soon as it is known.

    result["similar"] is false if neither the text nor the files resemble the original. Such a
    result only matters if find_groups() or find_other_sources() links it to something else.
    """
    name = repo["full_name"]
    original = {"repo": repo, "readme": found["readme"], "summary": found["summary"]}
    original |= load_metadata(cache, name)
    first, limit = original.get("snapshot"), None
    if first and first.files and not first.first_commit:
        # Only the newest version of the original could be read. Then a long history proves nothing,
        # and GitHub has to tell which READMEs came before. If it cannot, past_readmes() asks by day.
        limit, path = gitdata.SMALL_CLONE_BYTES, readme_path(first.files)
        past = _load(cache, "past-readmes", name, lambda: fetch_past_readmes(name, path))
        original["past_readmes"] = past.get("past_readmes")
    original["late"] = set()  # what took too long to read, but is not listed: see failures()
    original["holders"] = set()
    for path, text in original.get("notices", {}).items():
        if _OWN_LICENCE.match(path):
            original["holders"] |= copyright_holders(text)

    linked = set(found.get("linked", ()))
    sharing, by_code = set(), set()  # these are compared even if neither name nor README is alike
    if first:
        sharing = add_history(repo, first, found, cache)
        # A link and a line of code say as little together as each of them does alone.
        alone = {name for name in linked if name_match(repo["name"], name.split("/")[1]) != "same"}
        known = {candidate["repo"]["full_name"] for candidate in found["candidates"]} - alone
        by_code = add_code(repo, first, found, cache)
        sharing, by_code = sharing | by_code, by_code - known
    if tell:
        tell(len(found["candidates"]))

    compared = set(comparable_files(first.files).values()) if first else set()
    numbers = {blob: number for number, blob in enumerate(first.blobs)} if first else {}
    files = {}

    def bits(blobs):
        """Which files of the project are among some, as a number. Sets could need gigabytes."""
        held = bytearray(len(numbers) // 8 + 1)
        for blob in numbers.keys() & blobs:
            held[numbers[blob] // 8] |= 1 << numbers[blob] % 8
        return int.from_bytes(held, "little")

    def is_similar(record, known, readme):
        return resembles(likeness(original, record, known, readme))

    def judge(candidate):
        record, seen = dict(candidate), candidate["readme"] or ""
        other = record["repo"]
        similar = is_similar(record, [original["readme"]], seen)
        look = name_match(repo["name"], other["name"]) == "same" or other["full_name"] in sharing
        # The README may link to a project whose name is part of this one's name.
        look = look or (other["full_name"] in linked and _is_part(other["name"], repo["name"]))
        # Any other project that it links to can be the original as well, or only a library.
        only_linked = other["full_name"] in linked and not (similar or look)
        # If its own README is too short to compare, the files have to decide, too.
        short = len(shingles(seen)) < MIN_SHINGLES
        look = look or only_linked or short
        if not similar and ("error" in original or not look):
            return None
        try:
            if "error" not in original:
                # A library can have a long history. Then only its newest version is read.
                most = gitdata.SMALL_CLONE_BYTES if only_linked and not short else limit
                record |= load_metadata(cache, other["full_name"], most)
            if "snapshot" in original and "snapshot" in record:
                record["known_readmes"] = past_readmes(original, record, cache)
                key, whole = f"{name}--{other['full_name']}", not first.timed_out
                record["rehashed"] = cache.get(
                    "rehash", key, lambda: rehash(original, record), lambda _: whole
                )
                known = [original["readme"], *record["known_readmes"]]
                similar = similar or is_similar(record, known, record["readme"])
            result = compare(original, record)
            if result["kind"] == "no_shared_files":
                # The project may hold an older version of that one, which has changed since. Then
                # its files of today are not here, but those of the project are in its past.
                ahead = result["older"] or other["stars"] > repo["stars"]
                source = other["full_name"] in linked or (ahead and other["full_name"] in sharing)
                back = shared(record["snapshot"], first) if source else None
                if back and is_shared_copy(back):
                    result["kind"] = "order_unclear"
                    result["original_in_history"] = {"files": back["files"], "paths": back["paths"]}
        except Exception as error:
            record |= _failure(error)
            result = compare(original, record)
        result["similar"] = similar or result["kind"] != "no_shared_files"
        if only_linked and "shared" not in result:
            result["similar"] = False  # it could not be read, and a link alone says nothing
        elif not result["similar"] and (only_linked or other["full_name"] in by_code):
            if record["snapshot"].timed_out:
                original["late"].add(other["full_name"])
            return None  # one only names the other, or a library is in both
        if "shared" in result:
            snapshot, ever, sooner = record["snapshot"], 0, 0
            now = bits(set(comparable_files(snapshot.files, compared).values()))
            if result["older"]:
                dates = snapshot.blobs
                ever = now | bits(dates.keys())
                sooner = bits({b for b in dates if 0 < (dates[b] or 0) < (first.blobs.get(b) or 0)})
            # Shared commits tell more than files.
            files[other["full_name"]] = 0 if result["shared"]["commits"] else now, ever, sooner
        if "snapshot" in record:  # drop what is large and no longer needed
            record["snapshot"].blobs, record["snapshot"].past_paths = {}, []
            if result["kind"] not in UNEXPLAINED:
                record["snapshot"].files = {}
        return record, result

    pairs = [pair for pair in in_threads(judge, found["candidates"]) if pair]
    note_older_relative(original, pairs)
    note_earlier_holder(pairs, files)
    return original, pairs


def about(original):
    """Facts about the project itself, because the one that was named may be the lookalike."""
    repo, snapshot = original["repo"], original.get("snapshot")
    name = repo["full_name"]
    # Read it as a candidate of an empty project, so both sides look the same.
    links = new_links([""], original["readme"], "", name)
    # Those rules are for links that a copier added. They do not know the project's own wiki, and
    # they take embedded pictures for downloads.
    wiki = f"//raw.githubusercontent.com/wiki/{name}/".lower()
    for kind in ("own", "other_account", "elsewhere"):
        urls, links[kind] = links[kind], []
        for url in urls:
            if not _PICTURE.match(url):
                links["own" if wiki in url.lower() else kind].append(url)
    release = any(not (is_release_page(url) and links_to(url, name)) for url in links["own"])
    if links["own"] and not release:  # without a tag, its releases page is empty
        release = bool(snapshot.tags) if snapshot else None
    return repo | {
        "source_files": snapshot and source_count(comparable_files(snapshot.files)),
        "links": links,
        "release": release,
    }


def failures(found, original, pairs):
    """Repositories that a later run should read again, with the reason."""
    failed = {}
    if not found["finished"]:
        reason = f": {found['reason']}" if "reason" in found else ""
        failed[original["repo"]["full_name"]] = f"GitHub did not finish a search{reason}"
    for record in [original, *(record for record, _ in pairs)]:
        if record.get("temporary"):
            failed[record["repo"]["full_name"]] = record["error"]
        elif "snapshot" in record and record["snapshot"].timed_out:
            failed[record["repo"]["full_name"]] = TIMED_OUT
    return failed | dict.fromkeys(sorted(original["late"]), TIMED_OUT)


def unreadable(originals):
    """Projects that could not be read and never will be, with the reason."""
    failed = [o for o in originals if "error" in o and not o.get("temporary")]
    return {original["repo"]["full_name"]: original["error"] for original in failed}


def _named_in(source, record):
    """Where a repository names the project that its files come from, or its copyright holder."""
    name, notices = source["repo"]["full_name"], record["notices"].values()
    places = {
        "README": links_to(visible(record["readme"]), name),
        "description": links_to(record["repo"]["description"], name),
        "licence files": names_original(notices, name, source["holders"], source["notices"].values()),
    }
    return [place for place, named in places.items() if named]


def find_other_sources(originals, pairs):
    """Name another scanned project when a candidate's files come from there."""
    index = {}
    for number, original in enumerate(originals):
        if "snapshot" in original:
            for blob in comparable_files(original["snapshot"].files).values():
                index.setdefault(blob, set()).add(number)
    for record, result in pairs:
        if result["kind"] not in UNEXPLAINED or "snapshot" not in record:
            continue
        blobs = set(comparable_files(record["snapshot"].files).values())
        counts = Counter(number for blob in blobs for number in index.get(blob, ()))
        for number, _ in counts.most_common(3):
            source, name = originals[number], originals[number]["repo"]["full_name"]
            if name in (result["original"], result["repo"]):
                continue
            numbers = shared(source["snapshot"], record["snapshot"])
            if numbers["commits"] or (numbers["files"] >= MIN_SHARED and is_shared_copy(numbers)):
                places = _named_in(source, record)
                result["other_source"] = {"repo": name, "files": numbers["files"], "named_in": places}
                break


def find_groups(originals, pairs):
    """Find repositories of different originals that share a template, and mark their results."""
    known, items = set(), []
    by_name = {original["repo"]["full_name"]: original for original in originals}
    # A project on the list that resembles an older one may itself use such a template.
    lookalikes = {r["repo"] for _, r in pairs if r["similar"] and r["kind"] != "order_unclear"}
    readmes = {(n, original["readme"]) for n, original in by_name.items() if n not in lookalikes}
    readmes |= {(r["original"], text) for c, r in pairs for text in c.get("known_readmes", ())}
    for name, readme in readmes:
        # Read each original as a candidate of an empty project, so both sides look the same.
        contacts = new_links([""], readme, "", name)["contact"]
        own = by_name[name] | {"readme": readme}
        known |= features({"repo": own["repo"], "readme": ""}, own, contacts)
    for record, result in pairs:
        if "shared" in result:
            found = features(by_name[result["original"]], record, result["links"]["contact"])
            if result["name"] != "same" and not resembles(result):
                # It was found by its commits or code. A README that is not about the project can be
                # the default page of a tool, so only a contact is a clue.
                found = {clue for clue in found if clue[0] == "contact"}
            sources = {result["original"], result.get("other_source", {}).get("repo")}
            sources |= {result["repo"]} & by_name.keys()  # others may have copied it
            items += [(result["repo"], source, found) for source in sources if source]
    weak = {result["repo"] for _, result in pairs} - {r["repo"] for _, r in pairs if r["similar"]}
    groups = find(items, known, weak)
    numbers = {name: n for n, group in enumerate(groups, 1) for name in group["repositories"]}
    for _, result in pairs:
        result["group"] = numbers.get(result["repo"])
    return groups


def select(pairs):
    """Sort the results, without namesakes that have nothing else in common."""
    order = list(KINDS)

    def key(result):  # what may come from another project is less important
        noted = "commits_also_in" in result or "files_also_in" in result
        return order.index(result["kind"]), noted, -result["stars"], result["repo"]

    def matters(result):  # what could not be read is listed, too
        return result["similar"] or "shared" not in result or result.get("group") or result.get("other_source")

    return sorted((r for _, r in pairs if matters(r)), key=key)
