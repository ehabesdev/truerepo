"""Link repositories that resemble different projects but share contacts, text or commit titles."""

import re
from collections import defaultdict

from .text import lines, normalize_name

LINE_LENGTH = range(25, 501)
MIN_LINE_TEXT = 15  # without link addresses
MIN_SHARED_LINES = 3
MIN_SHARED_SUBJECTS = 5
MAX_COMMITS = 60
MAX_CLUES = 6

# GitHub's web editor, git, npm and coding assistants write these titles, also after "docs: ".
_ORDINARY_SUBJECT = re.compile(
    r"(?:[\w-]+(?:\([^()]*\))?!?: ?)?(?:"
    r"(?:initial|first) commit|add files via upload|(?:create|update|delete|add|remove|fix|bump) \S+"
    r"|rename \S+ to \S+|merge (?:pull request|branch|remote-tracking branch) .*"
    r"|(?:\S+ ){0,3}v?\d+\.\d+[\w.-]*|\S)",
    re.I,
)
_COMMAND = re.compile(
    r"\W{0,10}(?:git clone|cd|(?:python3? -m )?pip3? install|npm|npx|pnpm|yarn|bun|cargo"
    r"|go install|docker|brew|winget|sudo|curl) ",
    re.I,
)
_BOILERPLATE = re.compile(
    r"\b(?:contributions|pull requests?|prs) (?:are|is) (?:always )?welcome\b"
    r"|\b(?:licen[sc]ed|released|distributed|available) under\b|\b(?:mit|apache) license\b"
    # Default pages of common tools, a chart that many projects embed, and tables of contents.
    r"|\bai ?studio\b|\bgemini_api_key\b|\bnext\.js\b|\bvite\b|star-history\.com"
    r"|\]\(#|href=[\"']?#",
    re.I,
)
_TARGET = re.compile(r"\]\([^()\s]*\)")
_PUBLIC_CONTACT = re.compile(r"//(?:t|telegram)\.me/(?:botfather|userinfobot|share)\b", re.I)


def _placeholder(*repos):
    """Replace project and account names, so a filled-in template looks the same."""
    names = {normalize_name(n) for r in repos for n in (r["full_name"], r["owner"], r["name"])}
    # "Some Tool", "some-tool" and "SomeTool" are the same name.
    patterns = [r"[\s._/-]?".join(n) for n in sorted(names, key=len, reverse=True) if len(n) >= 3]
    if not patterns:
        return str.lower
    pattern = re.compile("|".join(patterns), re.I)
    return lambda text: pattern.sub("x", text).lower()


def features(original, candidate, contacts):
    """What a candidate has that its original does not: contacts, README lines, commit titles."""
    replace = _placeholder(original["repo"], candidate["repo"])

    def template(readme):
        found = set()
        for line in lines(readme):
            # Link addresses often differ between uses of one template, so compare the text only.
            text = replace(_TARGET.sub("]", line))
            if (
                len(replace(line)) in LINE_LENGTH
                and len(text) >= MIN_LINE_TEXT
                and not _COMMAND.match(line)
                and not _BOILERPLATE.search(line)
            ):
                found.add(text)
        return found

    found = {("line", x) for x in template(candidate["readme"]) - template(original["readme"])}
    found |= {
        ("contact", url.lower().rstrip("/")) for url in contacts if not _PUBLIC_CONTACT.search(url)
    }
    mine, theirs = candidate.get("snapshot"), original.get("snapshot")
    if mine and len(mine.commits) <= MAX_COMMITS:
        # Titles that came with the original's history say nothing about the candidate.
        if not theirs or not mine.commits.keys() & theirs.commits.keys():
            titles = map(replace, mine.subjects)
            found |= {("commit", t) for t in titles if not _ORDINARY_SUBJECT.fullmatch(t)}
    return found


def _weight(lines):
    """Count lines of text. Table borders say little, so all of them together count as one."""
    worded = sum(any(map(str.isalnum, line)) for line in lines)
    return worded + (worded < len(lines))


def find(items, known, weak=frozenset()):
    """Group repositories that share features although they resemble different originals.

    items: (repository, original, features). known: features of the originals
    themselves, which any copy may legitimately contain. weak: repositories that have
    nothing but a name in common with their original. Common text of two of them is no clue.
    """
    originals, found = defaultdict(set), defaultdict(set)
    for repository, original, new in items:
        originals[repository].add(original)
        found[repository] |= new - known

    def is_expected(repositories):
        """Lookalikes of one project resemble each other, and so do one account's repositories."""
        accounts = {r.split("/")[0].lower() for r in repositories}
        return len(accounts) == 1 or bool(set.intersection(*(originals[r] for r in repositories)))

    users = defaultdict(set)
    for repository, its in found.items():
        for feature in its:
            users[feature].add(repository)
    pairs = defaultdict(lambda: defaultdict(set))
    for (what, value), members in users.items():
        if is_expected(members):
            continue
        ordered = sorted(members)
        for position, a in enumerate(ordered):
            for b in ordered[position + 1 :]:
                if not (a in weak and b in weak):
                    pairs[a, b][what].add(value)

    parent = {repository: repository for repository in found}

    def root(repository):
        while parent[repository] != repository:
            repository = parent[repository]
        return repository

    linked = {}
    for (a, b), common in pairs.items():
        if (
            common["contact"]
            or _weight(common["line"]) >= MIN_SHARED_LINES
            or len(common["commit"]) >= MIN_SHARED_SUBJECTS
        ):
            parent[root(a)] = root(b)
            linked[a, b] = common

    groups = defaultdict(set)
    for repository in found:
        groups[root(repository)].add(repository)
    result = []
    for members in groups.values():
        if is_expected(members):
            continue
        clues = defaultdict(lambda: defaultdict(set))
        for (a, b), common in linked.items():
            if a in members:
                for what, values in common.items():
                    for value in values:
                        clues[what][value] |= {a, b}
        result.append(
            {
                "repositories": sorted(members),
                "originals": sorted(set().union(*(originals[r] for r in members))),
                "clues": {
                    what: sorted(values, key=lambda v: (-len(values[v]), v))[:MAX_CLUES]
                    for what, values in clues.items()
                    if values
                },
            }
        )
    return sorted(result, key=lambda g: (-len(g["repositories"]), g["repositories"]))
