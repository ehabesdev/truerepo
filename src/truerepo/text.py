"""What READMEs have in common and where their links go. No network access.

Every pattern here runs on text from strangers, so none may become slow on
hostile input: repeated parts are bounded or cannot overlap.
"""

import html
import re
import unicodedata
from functools import lru_cache
from urllib.parse import unquote, urljoin, urlsplit

SHINGLE = 5
MIN_SHINGLES = 40
MIN_CONTAINED_NAME = 6
MIN_TOPIC_WORDS = 4
INTRO_CHARS = 3000

# A code block, inline code or the start of a comment, whichever comes first.
_CODE_OR_COMMENT = re.compile(
    r"^[ \t>]*(`{3,}(?!`)(?![^\n]*`)|~{3,})[^\n]*"
    r"(?:\n(?![ \t>]*\1[`~ \t]*$)[^\n]*)*(?:\n[ \t>]*\1[`~ \t]*$)?"
    r"|`[^`\n]+`|(^[ \t]{0,3})?(<!--)",
    re.M,
)
_LONG_ENTITY = re.compile(r"&#0*([0-9]{1,7})[0-9]*")  # int() refuses very long numbers
# Markdown comments and links without text: a reader never sees them.
_HIDDEN = re.compile(
    r"^ {0,3}\[[^\]\n]+\]:[ \t]*(?:#|<>)[^\n]*|(?<!!)\[\]\([^)\n]{0,500}\)", re.M
)
_URL = re.compile(r"https?://(?:[^\s<>\"'`()\]|]|\([^\s<>\"'`()\]|]*\))+", re.I)
_MARKDOWN_LINK = re.compile(
    r"\]\(\s*(?:<([^<>\n]{1,2000})>|((?:[^\s()<>]|\([^\s()<>]*\))+))"
)
_REFERENCE_LINK = re.compile(r"^[ \t]{0,3}\[[^\]\n]+\]:\s*<?([^\s>]+)", re.M)
_HREF = re.compile(
    r"href\s*=\s*(?:\"([^\"]{1,2000})\"|'([^']{1,2000})'|([^\s\"'<>`]+))", re.I
)
_TAG = re.compile(r"</?[a-z][^<>]*>", re.I)
_IMAGE = re.compile(r"!\[[^\[\]\n]*\]\([^()\n]*\)|<img\b[^<>]*>", re.I)
# CJK text has no spaces: each character counts as a word, each pair as a topic word.
_CJK = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"
_WORD = re.compile(rf"{_CJK}|[^\W_]+")
_CJK_PAIR = re.compile(rf"(?=({_CJK}{{2}}))")

_PACKAGE = re.compile(
    r"\.(?:exe|msi|msix|dmg|pkg|iso|zip|rar|7z|tgz|tar\.\w+|apk|ipa|deb|rpm|appimage|run|jar|scr)$",
    re.I,
)
_SCRIPT = re.compile(r"\.(?:sh|ps1|bat|cmd|vbs)$", re.I)
_RELEASES = re.compile(r"https?://(?:www\.)?github\.com/[^/]+/[^/]+/releases(?![\w.-])", re.I)
_MESSENGERS = {"t.me", "telegram.me", "discord.gg", "wa.me"}
_FILE_HOSTS = {"mega.nz", "mediafire.com", "gofile.io", "pan.baidu.com", "pixeldrain.com"}
# In READMEs these mostly lead to videos and documents, so they are no sure sign of a download.
_ANY_CONTENT = {"drive.google.com", "dropbox.com", "bit.ly", "tinyurl.com"}
# Packages here are dependencies or models, not the repository's own release.
_KNOWN_HOSTS = (
    ".python.org", ".nodejs.org", ".huggingface.co", ".microsoft.com", ".apple.com",
    ".docker.com", ".nvidia.com", ".google.com", ".pythonhosted.org", ".npmjs.org", ".go.dev",
)  # fmt: skip
_CODE_HOSTS = {"github.com", "raw.githubusercontent.com", "codeload.github.com"}
_STOPWORDS = frozenset(
    "about also and any are best can for from free has have into its more most new not "
    "one open our out over project source that the their them this tool use used using "
    "want was what when with without works you your".split()
)
LINK_KINDS = ("own", "script", "other_account", "file_host", "elsewhere", "contact")


def _without_comments(text):
    """Remove HTML comments, but not the ones that code shows to the reader."""
    kept, start, position, last_end = [], 0, 0, text.rfind("-->")
    while match := _CODE_OR_COMMENT.search(text, position):
        _, at_line_start, comment = match.groups()
        position = match.end()
        if not comment:
            continue
        if position - 2 <= last_end:  # "<!-->" is complete, so the marks may overlap
            end = text.find("-->", position - 2) + 3
        elif at_line_start is not None:
            end = len(text)  # never closed: GitHub hides the rest of the page
        else:
            continue  # GitHub shows such a mark as text
        kept.append(text[start : match.start()])
        start = position = end
    return " ".join([*kept, text[start:]])


@lru_cache(maxsize=256)
def visible(text):
    """Text as a reader sees it: no comments, entities or invisible characters."""
    text = html.unescape(_LONG_ENTITY.sub(r"&#\1", _without_comments(text)))
    pieces = (text[i : i + 4096] for i in range(0, len(text), 4096))
    text = "".join(unicodedata.normalize("NFKC", piece) for piece in pieces)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return _HIDDEN.sub(" ", text)


def lines(text):
    return [" ".join(line.split()) for line in visible(text).splitlines() if line.strip()]


def normalize_name(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def name_match(original, candidate):
    """Return "same", "contains" or None."""
    a, b = normalize_name(original), normalize_name(candidate)
    if not a or not b:
        return None
    if a == b:
        return "same"
    if len(a) >= MIN_CONTAINED_NAME and a in b:
        return "contains"
    return None


@lru_cache(maxsize=256)
def shingles(text):
    words = _WORD.findall(_TAG.sub(" ", _URL.sub(" ", visible(text))).lower())
    return frozenset(tuple(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1))


def text_overlap(a, b):
    """Share of the shorter text found in the longer one, or None if too short."""
    first, second = shingles(a), shingles(b)
    smaller = min(len(first), len(second))
    if smaller < MIN_SHINGLES:
        return None
    return len(first & second) / smaller


def topic_words(text, name):
    """Distinctive words of a visible() text, without the project's own name."""
    text = _URL.sub(" ", text).lower()
    words = {w for w in _WORD.findall(text) if len(w) > 2 and w not in _STOPWORDS}
    words -= {normalize_name(name), *_WORD.findall(name.lower())}
    return words | set(_CJK_PAIR.findall(text))


def topic_overlap(summary, name, text):
    """Share of the summary's distinctive words that text uses, or None if too few."""
    words = topic_words(visible(summary), name)
    if len(words) < MIN_TOPIC_WORDS:
        return None
    intro = _TAG.sub(" ", visible(text))[:INTRO_CHARS]
    return len(words & topic_words(intro, name)) / len(words)


@lru_cache(maxsize=256)
def link_targets(text):
    text = visible(text)
    found = ["".join(groups) for groups in _MARKDOWN_LINK.findall(text) + _HREF.findall(text)]
    found += _REFERENCE_LINK.findall(text) + _URL.findall(text)
    found = (target.rstrip(".,;:!*\\") for target in found)
    return frozenset(t for t in found if t and not t.startswith(("#", "mailto:")))


def absolute(target, full_name):
    """Resolve a README link the way GitHub does."""
    target = re.sub(r"^/(?!/)", "", target)  # GitHub starts at the top of the repository
    try:
        return urljoin(f"https://github.com/{full_name}/blob/HEAD/", target)
    except ValueError:  # a malformed address, which must not stop a scan
        return target


def _host(url):
    try:
        return (urlsplit(url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def is_package(url):
    return _PACKAGE.search(urlsplit(url).path) is not None


def is_release_page(url):
    return _RELEASES.match(url) is not None


def _describe(url):
    """Return (kind of link, GitHub account or None), or None if it is not a download."""
    host = _host(url)
    path = unquote(urlsplit(url).path) if host else ""
    segments = [s for s in path.split("/") if s]
    if host in _MESSENGERS or (host == "discord.com" and segments[:1] == ["invite"]):
        return "contact", None
    if host in _FILE_HOSTS:
        return "file_host", None
    if host in _ANY_CONTENT:
        return "elsewhere", None
    owner = None
    if host in _CODE_HOSTS:
        owner = segments[0].lower() if segments else None
        if owner == "user-attachments":  # uploaded through a comment, by an unknown account
            owner = None
        area = segments[2] if len(segments) > 2 else ""
        if host == "github.com" and area == "releases":
            return "package", owner
        if host == "codeload.github.com" or (
            host == "github.com" and area in ("archive", "zipball", "tarball")
        ):
            return None  # the repository's own source code
        if area == "blob" and _SCRIPT.search(path):
            return None  # a page that shows a source file
    elif host.endswith(".github.io"):
        owner = host.removesuffix(".github.io")
    if _PACKAGE.search(path):
        return None if f".{host}".endswith(_KNOWN_HOSTS) else ("package", owner)
    if _SCRIPT.search(path):
        return "script", owner
    return None


def new_links(known_readmes, candidate_readme, original, candidate):
    """Sort the download and contact links that the original's README never had.

    own, script: a file or an install script of the candidate's account, or on a website
    whose address names the project. other_account: a file of another GitHub account that
    names the project. file_host: a file-sharing site. elsewhere: any other file, such as
    an installer of a dependency. Files of the original's own account are left out.
    """
    known_targets = frozenset().union(*map(link_targets, known_readmes))
    known_urls = {absolute(target, original).lower() for target in known_targets}
    known_hosts = set(map(_host, known_urls)) - _CODE_HOSTS
    owner, name = candidate.lower().split("/")
    first_owner, _, first_name = original.lower().partition("/")
    result = {kind: set() for kind in LINK_KINDS}

    def names(url, *words):
        words = [word for word in map(normalize_name, words) if len(word) >= 4]
        return any(word in normalize_name(url) for word in words)

    for target in link_targets(candidate_readme):
        url = absolute(target, candidate)
        # An unchanged relative link was inherited, wherever it now leads.
        if target in known_targets or url.lower() in known_urls:
            continue
        described = _describe(url)
        if not described:
            continue
        kind, account = described
        if kind in ("package", "script"):
            if account == first_owner:
                continue
            # The release page of the owner's other project is no download of this one.
            page = is_release_page(url) and "/download/" not in url.lower()
            if account == owner and page and not links_to(url, candidate):
                continue
            website = not account and _host(url) not in known_hosts
            if account == owner or (website and names(url, owner, name)):
                kind = "own" if kind == "package" else "script"
            elif account and names(url, name, first_name):
                kind = "other_account"
            else:
                kind = "elsewhere"
        result[kind].add(url)
    return {kind: sorted(urls) for kind, urls in result.items()}


def links_to(text, full_name):
    """Whether text links to a repository or names it as owner/name."""
    owner, name = map(re.escape, full_name.split("/"))
    end = r"(?:\.git)?_{0,3}(?![\w.-]*\w)"  # underscores may be the end of italics
    pattern = (
        rf"(?<![\w-])(?:(?:github\.com[/:]|raw\.githubusercontent\.com/){owner}/{name}"
        rf"|{owner}\.github\.io/{name}){end}"
        rf"|(?<![\w./-]){owner}/{name}{end}"
    )
    # ASCII only: Chinese or Japanese text may touch the name without a space.
    return re.search(pattern, text, re.I | re.A) is not None


def readme_credit(known_readmes, candidate_readme, original):
    """How a README points to the original, or None.

    "added": a new line links to the project. "account": a new line links to its
    owner. "copied": only lines from the original's own README link to it.
    """

    def shown(text):  # an embedded picture is not a link that a reader would follow
        return lines(_IMAGE.sub(" ", visible(text)))

    def wording(line):
        return _URL.sub("", line).strip() or line

    def names_owner(line):
        return re.search(account, line, re.I | re.A)

    account = rf"(?<![\w-])github\.com/{re.escape(original.split('/')[0])}(?![\w-]|\.png)"
    known = {line for text in known_readmes for line in shown(text)}
    # A line that linked to the original stays copied when only its address was changed.
    known |= {wording(line) for line in known if names_owner(line) or links_to(line, original)}
    used = set(re.findall(r"\[([^\]\n]{1,200})\](?!:)", visible(candidate_readme).lower()))
    present, new = [], []
    for line in shown(candidate_readme):
        label = re.match(r"\[([^\]]{1,200})\]:", line.lower())
        if label and label[1] not in used:
            continue  # "[label]: address" is only visible where [label] is used
        present.append(line)
        if line not in known and wording(line) not in known:
            new.append(line)
    if any(links_to(line, original) for line in new):
        return "added"
    if any(map(names_owner, new)):
        return "account"
    return "copied" if any(links_to(line, original) for line in present) else None


_HOLDER_LINE = re.compile(
    r"[^\w(©]{0,3}(copyright\b:?\s*)?((?:\(c\)|©)?(?:\d{4}\b|[\s,–-])*)(?:present\b)?[\s,]*(\S.*)",
    re.I,
)
_NOT_A_HOLDER = re.compile(
    r"[\[{]|\b(?:holders?|owners?|notices?|licen[sc]es?)\b"
    # These names are part of a standard licence text itself.
    r"|\b(?:free software foundation|perl foundation|latex3 project|sam hocevar)\b",
    re.I,
)
_ANYONE = re.compile(
    r"\b(?:the|and|its|project|original|authors?|contributors?|developers?|maintainers?|team)\b"
)
_PLACEHOLDER = re.compile(r"\b(?:your|name|username|fullname)\b")


def copyright_holders(text):
    """Names in the copyright lines of a licence, without its standard wording."""
    holders = set()
    for line in lines(text):
        match = _HOLDER_LINE.match(line)
        if not match:
            continue
        word, mark, name = match.groups()
        signed = "©" in mark or re.search(r"\(c\)\s*\d{4}", mark, re.I)
        # Licence sentences start with the word too, but go on in lower case.
        if not signed and not (word and (mark.strip(" ,–-") or name[0].isupper())):
            continue
        name = re.sub(r"\[([^\]]{1,200})\]\([^)]{0,500}\)", r"\1", name).split("<")[0]
        if _NOT_A_HOLDER.search(name):
            continue
        name = re.split(r"\ball rights reserved\b|\(?https?://", name, flags=re.I)[0]
        name = name.strip(" .,;*_-").lower()
        if len(name) >= 3 and _ANYONE.sub("", name).strip() and not _PLACEHOLDER.search(name):
            holders.add(name)
    return holders


def names_original(texts, original, holders, own_texts=()):
    """Whether licence or notice texts link the original or name its copyright holder.

    "Tool contributors" may just as well mean another project called Tool. Such a name only
    counts in an unchanged copy of one of the original's own_texts.
    """
    project = normalize_name(original.split("/")[1])
    own_texts = set(own_texts)

    def names(text):
        words = " ".join(lines(text)).lower()
        return links_to(words, original) or any(
            re.search(rf"(?<!\w){re.escape(holder)}(?!\w)", words)
            for holder in holders
            if text in own_texts or normalize_name(_ANYONE.sub("", holder)) != project
        )

    return any(map(names, texts))
