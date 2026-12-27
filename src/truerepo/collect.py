"""Search GitHub for possible lookalikes and remember what was read."""

import gzip
import hashlib
import json
import re
import sys
import threading
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import quote

from . import github
from .text import MIN_TOPIC_WORDS, name_match, normalize_name, topic_words, visible

NAME_RESULTS = 300
MAX_OLDER = 15
MAX_LINKED = 3
MAX_NAMED = 50  # repositories that one search asks for by name
NAMED_CHARS = 3000  # and the length of these names, so that the address does not get too long
WELL_KNOWN = 1000  # stars
PHRASE_WORDS = 8
PHRASE_CHARS = 200  # GitHub refuses searches with more than 256 characters
CODE_PHRASES = 2
CODE_TRIES = 4  # some phrases are in too many repositories
CODE_RESULTS = 300
LEGAL_LINES = 3  # so close to a line of a licence, the other lines belong to it as well
README_TOPIC_WORDS = 12
WORKERS = 4
NEWS_SECONDS = 15
# GitHub allows 39 characters for an account and 100 for a repository. The limits also keep a
# hostile README from making this slow. gist.github.com and the like hold no repositories.
_REPO_LINK = re.compile(
    r"(?<![\w.-])(?:(?:(?:www|raw|codeload)\.)?github\.com[/:]|api\.github\.com/repos/"
    r"|raw\.githubusercontent\.com/(?:wiki/)?)([a-z\d-]{1,39})/([\w.-]{1,100})(?![\w.-])",
    re.I | re.A,
)
_LEGAL = re.compile(  # words that are in the licence of many projects
    r"licen[sc]e|copyright|warrant|permission|redistribut|reserved|merchantab|infring|\bliab"
    r"|particular purpose|applicable law|\bsoftware\b",
    re.I,
)
_LEGAL_FILE = re.compile(r"licen[sc]e|copyright|^[^.]*(?:copying|notice|authors|credits)[^.]*$", re.I)
_NO_ACCOUNT = {  # pages of GitHub itself
    "about", "apps", "codespaces", "collections", "enterprise", "features", "login", "marketplace",
    "notifications", "orgs", "readme", "search", "security", "settings", "site", "sponsors", "stars",
    "topics", "trending", "user-attachments", "users",
}  # fmt: skip


class Cache:
    """Results kept as JSON files in a folder, or in memory when folder is None.

    If make() raises or keep() says no, nothing is kept, so the next run tries again.
    """

    def __init__(self, folder=None):
        self.folder = folder
        self.memory = {}
        self.locks = {}

    def get(self, kind, name, make, keep=lambda value: True):
        # Threads may ask for the same result: one of them makes it, the others wait.
        with self.locks.setdefault((kind, name), threading.Lock()):
            if self.folder is None:
                if (kind, name) in self.memory:
                    return self.memory[kind, name]
                value = make()
                if keep(value):
                    self.memory[kind, name] = value
                return value
            key = quote(name, safe="")
            if len(key) > 150:
                key = key[:100] + hashlib.sha256(key.encode()).hexdigest()[:40]
            path = self.folder / kind / f"{key}.json.gz"
            try:
                with gzip.open(path, "rt", encoding="ascii") as file:
                    return json.load(file)
            except (OSError, EOFError, ValueError, zlib.error):  # missing or damaged
                pass
            value = make()
            if not keep(value):
                return value
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".tmp")
            with gzip.open(partial, "wt", encoding="ascii") as file:
                json.dump(value, file)
            partial.replace(path)
            return value


def in_threads(function, items):
    """Like map(), but Ctrl+C stops new work at once, on Windows too. Long work gives a sign of life."""
    pool, told = ThreadPoolExecutor(WORKERS), time.monotonic()
    try:
        futures = [pool.submit(function, item) for item in items]
        while left := wait(futures, timeout=0.5).not_done:
            if time.monotonic() - told > NEWS_SECONDS:
                told = time.monotonic()
                done = len(futures) - len(left)
                print(f"Still reading: {done} of {len(futures)} done", file=sys.stderr, flush=True)
        return [future.result() for future in futures]
    except KeyboardInterrupt:
        github.stopping.set()  # Python waits for running workers before it exits
        raise
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _runs(line):
    """Yield runs of plain words: punctuation breaks GitHub's phrase search."""
    for run in re.split(r"[^\w\s'-]+", line):
        words = run.split()
        if len(words) >= 5:
            yield " ".join(words[:PHRASE_WORDS])


def _plain_runs(text):
    for line in text.splitlines():
        yield from _runs(re.sub(r"<[^<>]+>|https?://\S+", " ", line))


def search_phrases(repo, readme):
    """Pick sentence starts a copy is likely to keep, from description and README."""
    phrases = []
    for text in (repo["description"], visible(readme)):
        runs = [r for r in _plain_runs(text) if len(r) <= PHRASE_CHARS]
        runs = [r for r in runs if r.lower() not in (p.lower() for p in phrases)]
        long_enough = [r for r in runs if len(r.split()) == PHRASE_WORDS]
        phrases += (long_enough or runs)[:1]
    return phrases


def telling_runs(repo, text):
    """Words in a source file that say something, with the number of letters that say it.

    Most often this is a comment, a message or the name of a test. A copy may have another name
    than the project, and the words of a licence are everywhere, so both are left out.
    """
    name, lines, runs = normalize_name(repo["name"]), text.splitlines(), {}
    near = range(-LEGAL_LINES, LEGAL_LINES + 1)
    legal = {n + distance for n, line in enumerate(lines) if _LEGAL.search(line) for distance in near}
    for n, line in enumerate(lines):
        for run in [] if n in legal else _runs(line):
            telling = {word.lower() for word in run.split() if len(word) >= 5 and word.isalpha()}
            if len(telling) < 3 or len(run) > PHRASE_CHARS:
                continue
            if not name or name not in normalize_name(run):
                runs[run] = sum(map(len, telling))
    return runs


def is_legal(path):
    """Whether a file is named after a licence, like the ones next to files that cannot hold one."""
    return bool(_LEGAL_FILE.search(path.split("/")[-1]))


def summary(repo, readme):
    """The description, extended from the README if it says too little about the topic."""
    text, name = visible(repo["description"]), repo["name"]
    words = topic_words(text, name)
    if len(words) < MIN_TOPIC_WORDS:
        for run in _plain_runs(visible(readme)):
            new = topic_words(run, name) - words
            if new:
                text, words = f"{text}\n{run}", words | new
            if len(words) >= README_TOPIC_WORDS:
                break
    return text


def linked_repos(repo, readme):
    """Repositories of other accounts that a README links to, the ones it names most often first."""
    counts = Counter()
    for owner, name in _REPO_LINK.findall(readme):
        name = name.rstrip("._")  # the end of a sentence or of an emphasis, not of the name
        name = name[:-4] if name.lower().endswith(".git") else name
        if name and owner.lower() not in {repo["owner"].lower(), *_NO_ACCOUNT}:
            counts[f"{owner}/{name}".lower()] += 1
    return [name for name, _ in counts.most_common(MAX_LINKED)]


def search_candidates(repo, readme):
    since, name = repo["created_at"][:10], repo["name"]
    # Lookalikes may carry many stars, so read the most-starred results first.
    recent = github.search(f"{name} in:name created:>={since}", "stars", NAME_RESULTS)
    # An old repository can be renamed to imitate a new project.
    before = f"{name} in:name created:<{since}"
    older, linked = [github.search(f"{before} pushed:>={since}", "stars")], ([], True, False)
    if repo["stars"] < WELL_KNOWN:
        # This project may be the lookalike itself, and nobody may work on the original any more.
        older.append(github.search(f"{before} stars:>{repo['stars']}", "stars"))
        # Its README may link to the original, which can have a shorter or another name.
        if names := linked_repos(repo, readme):
            linked = github.search_named(names)
    phrases = search_phrases(repo, readme)
    by_phrase = [github.search(f'"{phrase}" in:readme,description') for phrase in phrases]

    same = [[c for c in found if name_match(name, c["name"]) == "same"] for found, *_ in older]
    first = [
        c for c in linked[0] if c["created_at"] < repo["created_at"] and c["stars"] > repo["stars"]
    ]
    found = [c for c in recent[0] if name_match(name, c["name"])]
    found += [c for matches in same for c in matches[:MAX_OLDER]]
    found += first
    found += [c for matches, *_ in by_phrase for c in matches]
    searches = [recent, *older, linked, *by_phrase]
    candidates = {
        c["full_name"]: c
        for c in found
        if c["owner"].lower() != repo["owner"].lower()
        and not c["fork"]
        and c["created_at"] != repo["created_at"]  # the same repository after a rename
    }
    return {
        "phrases": phrases,
        "candidates": list(candidates.values()),
        "linked": [c["full_name"] for c in first if c["full_name"] in candidates],
        "complete": all(complete for _, complete, _ in searches)
        and all(len(matches) <= MAX_OLDER for matches in same),
        "finished": not any(cut_short for *_, cut_short in searches),
    }


def _named(names):
    """Ask for repositories by name, as many at once as fit into one search."""
    searches, part, size = [], [], 0
    for name in [*dict.fromkeys(names), None]:
        if part and (name is None or len(part) == MAX_NAMED or size + len(name) > NAMED_CHARS):
            searches.append(github.search_named(part))
            part, size = [], 0
        if name:
            part, size = [*part, name], size + len(name)
    return searches


def search_history(repo, commits):
    """Other repositories that have commits of this project, whatever they are called.

    commits: the newest one the project had when it came to GitHub, and its oldest one if that is
    another. Who has the first holds the project as it was published. Who has only the second
    shares an earlier part, like the project that this one was made from. Such a repository only
    counts if it is older or has more stars, because anything else may come from that project
    instead. Of these, the ones with the most stars are kept.
    """
    owner, searches, names = repo["owner"].lower(), [], []
    for commit in commits:
        searches.append(github.search_commit(commit, NAME_RESULTS))
        names.append([n for n in searches[-1][0] if n.split("/")[0].lower() != owner])
    searches += _named(name for found in names for name in found)
    published = {name.lower() for name in names[0]}
    found = [
        c
        for matches, *_ in searches[len(commits) :]
        for c in matches
        if not c["fork"] and c["created_at"] != repo["created_at"]  # the same one after a rename
    ]
    copies = [c for c in found if c["full_name"].lower() in published]
    earlier = [
        c
        for c in found
        if c["full_name"].lower() not in published
        and (c["created_at"] < repo["created_at"] or c["stars"] > repo["stars"])
    ]
    earlier.sort(key=lambda c: -c["stars"])
    return {
        "candidates": copies + earlier[:MAX_OLDER],
        "complete": all(complete for _, complete, _ in searches) and len(earlier) <= MAX_OLDER,
        "finished": not any(cut_short for *_, cut_short in searches),
    }


def search_code(repo, phrases):
    """Other repositories that have the same words in their code, whatever they are called.

    phrases: from the code of this project, the most telling ones first. The next one is tried if
    one is in very many files, because then it comes from a library that others use as well, or in
    none, because then GitHub does not know it.
    """
    owner, searches, used = repo["owner"].lower(), [], []
    for phrase in phrases[:CODE_TRIES]:
        names, complete, cut = github.search_code(phrase, CODE_RESULTS)
        if names or cut:
            searches.append((names, complete, cut))
            used.append(phrase)
        if len(used) == CODE_PHRASES:
            break
    names = [name for found, *_ in searches for name in found if name.split("/")[0].lower() != owner]
    named = _named(names)
    searches += named
    return {
        "phrases": used,
        "candidates": [
            c
            for matches, *_ in named
            for c in matches
            if not c["fork"] and c["created_at"] != repo["created_at"]  # the same one after a rename
        ],
        "complete": all(complete for _, complete, _ in searches),
        "finished": not any(cut_short for *_, cut_short in searches),
    }


def _with_readmes(repos, cache):
    def read(candidate):
        other = candidate["full_name"]
        try:
            return cache.get("readme", other, lambda: github.get_readme(other))
        except github.GitHubError:
            return None  # unread, which is not the same as empty

    return [{"repo": c, "readme": r} for c, r in zip(repos, in_threads(read, repos))]


def gather_history(repo, commits, cache):
    """Like gather(), for the repositories that search_history() finds."""
    found = cache.get(
        "history", repo["full_name"], lambda: search_history(repo, commits), lambda new: new["finished"]
    )
    return found | {"candidates": _with_readmes(found["candidates"], cache)}


def gather_code(repo, find_phrases, cache, keep=True):
    """Like gather(), for the repositories that search_code() finds. None if there is no token.

    keep: False if the next run should choose the phrases again.
    """
    found = cache.get(
        "code",
        repo["full_name"],
        lambda: search_code(repo, find_phrases()) if github.has_token() else None,
        lambda new: keep and new and new["finished"],
    )
    return found and found | {"candidates": _with_readmes(found["candidates"], cache)}


def gather(repo, cache):
    """Return a project's README and its possible lookalikes with theirs."""
    name = repo["full_name"]
    readme = cache.get("readme", name, lambda: github.get_readme(name))
    # Results of a search that GitHub cut short are used, but the next run searches again.
    found = cache.get(
        "search", name, lambda: search_candidates(repo, readme), lambda new: new["finished"]
    )
    return {
        "readme": readme,
        "summary": summary(repo, readme),
        "candidates": _with_readmes(found["candidates"], cache),
        "linked": found.get("linked", []),  # missing in what an older version kept
        "complete": found["complete"],
        "finished": found["finished"],
    }
