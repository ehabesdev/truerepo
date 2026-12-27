"""Small read-only GitHub client: repository search and text files."""

import http.client
import json
import os
import posixpath
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
README_NAMES = (
    "README.md", "readme.md", "Readme.md", "README.MD", "README.rst", "README", "README.txt",
    "README.markdown", "README.adoc", ".github/README.md", "docs/README.md",
)  # fmt: skip
MAX_TEXT_BYTES = 512 * 1024
MAX_ATTEMPTS = 5
PAGE = 100
_TEMPORARY = {408, 429, 500, 502, 503, 504}
# A token may also find private repositories, and those must not end up in a report.
_PUBLIC = "is:public"
_last_search = 0.0
stopping = threading.Event()  # set by Ctrl+C, so that no thread keeps waiting or asks again


class GitHubError(RuntimeError):
    """GitHub could not be read. Never means that something does not exist."""

    code = None  # the HTTP status, if GitHub refused the request


def pause(seconds):
    """Wait in short steps, so that every thread notices Ctrl+C."""
    end = time.monotonic() + seconds
    while not stopping.is_set():
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 1))
    raise GitHubError("stopped")


def _token():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not re.fullmatch(r"[!-~]*", token):  # Python's own error message would show the token
        raise GitHubError("GITHUB_TOKEN contains characters that no token has")
    return token


def has_token():
    """GitHub searches code only for those who are signed in."""
    return bool(_token())


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Take the token along to the same server only. GitHub redirects renamed repositories."""

    def redirect_request(self, request, file, code, message, headers, address):
        new = super().redirect_request(request, file, code, message, headers, address)
        token, places = request.get_header("Authorization"), (request.full_url, address)
        servers = {urllib.parse.urlsplit(place)[:2] for place in places}  # https and the host
        if new and token and len(servers) == 1:
            new.add_unredirected_header("Authorization", token)
        return new


_opener = urllib.request.build_opener(_Redirects)


def _open(url, headers):
    request = urllib.request.Request(url, headers={"User-Agent": "truerepo"})
    for name, value in headers.items():
        request.add_unredirected_header(name, value)
    return _opener.open(request, timeout=30)


def _is_temporary(error):
    if error.code == 403:  # either a rate limit or a repository GitHub has blocked
        try:
            return b"rate limit" in error.read(4000)
        except (OSError, http.client.HTTPException):
            return True
    return error.code in _TEMPORARY


def _retry_delay(error, attempt):
    """Seconds to wait, following GitHub's rules: asking too soon makes a block last longer."""
    retry_after = error.headers.get("Retry-After")
    if retry_after and retry_after.isdigit():
        return int(retry_after) + 1
    if error.headers.get("X-RateLimit-Remaining") == "0":
        try:  # GitHub's clock, because the one of this computer may be wrong
            now = parsedate_to_datetime(error.headers["Date"]).timestamp()
        except (TypeError, ValueError):
            now = time.time()
        return max(1, int(error.headers.get("X-RateLimit-Reset", "0")) - int(now) + 1)
    return (60 if error.code in (403, 429) else 5) * 2**attempt


def _fetch(url, headers, limit=None, attempts=MAX_ATTEMPTS):
    """Return the whole body (at most limit bytes), or None if nothing is there."""
    reason = None
    for attempt in range(attempts):
        try:
            with _open(url, headers) as response:
                data = response.read(limit)
                if response.length and (limit is None or len(data) < limit):
                    # The connection closed early. Without this check a part looks complete.
                    raise http.client.IncompleteRead(data, response.length)
                return data
        except urllib.error.HTTPError as error:
            with error:
                if error.code == 404:
                    return None
                if error.code == 401:
                    raise GitHubError("GitHub does not accept this GITHUB_TOKEN") from error
                if not _is_temporary(error):
                    failure = GitHubError(f"GitHub returned {error.code} for {url}")
                    failure.code = error.code
                    raise failure from error
                delay, reason = _retry_delay(error, attempt), f"HTTP error {error.code}"
        except (OSError, http.client.HTTPException) as error:
            delay, reason = 2 * 2**attempt, getattr(error, "reason", None) or repr(error)
        if attempt + 1 < attempts:
            if delay > 60:
                print(f"GitHub asks for a pause of {delay} seconds", file=sys.stderr, flush=True)
            elif attempt:
                print(f"GitHub could not be read ({reason}), trying again", file=sys.stderr, flush=True)
            pause(delay)
    raise GitHubError(f"gave up on {url} after {attempts} attempts: {reason}")


def _api(path, params=None, attempts=MAX_ATTEMPTS):
    url = f"{API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"Accept": "application/vnd.github+json"}
    if token := _token():
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(MAX_ATTEMPTS):
        data = _fetch(url, headers, attempts=attempts)
        if data is None:
            raise GitHubError(f"GitHub has nothing at {path}")
        try:
            return json.loads(data)
        except ValueError:
            pause(2**attempt)
    raise GitHubError(f"GitHub sent an unreadable answer for {path}")


def slim(repo):
    return {
        "full_name": repo["full_name"],
        "owner": repo["owner"]["login"],
        "name": repo["name"],
        "description": repo["description"] or "",
        "stars": repo["stargazers_count"],
        "created_at": repo["created_at"],
        "fork": repo["fork"],
        "parent": (repo.get("parent") or {}).get("full_name"),  # not in search results
    }


def get_repo(full_name):
    return slim(_api(f"/repos/{full_name}"))


def get_commits(full_name, path):
    """Ids of the newest commits that changed a file, at most 100.

    For the largest projects GitHub fails at this each time, so it is not asked often.
    """
    found = _api(f"/repos/{full_name}/commits", {"path": path, "per_page": PAGE}, attempts=2)
    return [commit["sha"] for commit in found]


def _wait_for_search_turn(kind):
    """Spread searches evenly, because GitHub dislikes bursts.

    It allows 10 a minute. With a token it is 30, but still 10 for code.
    """
    global _last_search
    distance = 2.2 if _token() and kind != "code" else 6.5
    pause(_last_search + distance - time.monotonic())
    _last_search = time.monotonic()


def _search(kind, query, sort, limit, read, rare=False):
    """Return (what read() keeps of the matches, whether these are all, whether GitHub cut it short).

    rare: more than limit matches say nothing, so then none are kept.
    """
    found, total, cut, page = {}, 0, False, 1
    while len(found) < limit:
        params = {"q": query, "per_page": min(PAGE, limit), "page": page}
        if sort:
            params["sort"] = sort
        for attempt in range(MAX_ATTEMPTS):
            _wait_for_search_turn(kind)
            result = _api(f"/search/{kind}", params)
            if not result.get("incomplete_results"):
                break
        cut = cut or bool(result.get("incomplete_results"))
        total = result["total_count"]
        if rare and total > limit:
            return [], False, False
        found |= dict(map(read, result["items"]))
        if len(result["items"]) < params["per_page"] or len(found) >= total:
            break
        page += 1
    return list(found.values())[:limit], not cut and len(found) >= total, cut


def search(query, sort=None, limit=PAGE):
    """Return (repositories, whether these are all matches, whether GitHub cut it short)."""
    query = f"{query} {_PUBLIC}"
    return _search("repositories", query, sort, limit, lambda repo: (repo["full_name"], slim(repo)))


def search_commit(commit, limit=PAGE):
    """Like search(), for the names of the repositories whose default branch has this commit."""

    def name(match):
        return 2 * (match["repository"]["full_name"],)

    return _search("commits", f"hash:{commit} {_PUBLIC}", None, limit, name)


def search_code(words, limit=PAGE):
    """Like search(), for the names of the repositories with a file that has these words in a row.

    Needs a token. Words in more than limit files belong to no single project: no names then.
    """

    def name(match):  # this search does not know "is:public"
        repository = match["repository"]
        return match["html_url"], None if repository["private"] else repository["full_name"]

    try:
        found, complete, cut = _search("code", f'"{words}"', None, limit, name, rare=True)
    except GitHubError as error:
        if error.code != 422:  # GitHub refuses these words, and would do so each time
            raise
        return [], True, False
    return list(dict.fromkeys(filter(None, found))), complete, cut


def search_named(names):
    """Like search(), for the repositories with these names that exist."""
    try:
        return search(" ".join(f"repo:{name}" for name in names))
    except GitHubError as error:
        # GitHub refuses the search if none of them exists. It ignores names that cannot exist.
        if error.code != 422:
            raise
        return [], True, False


def get_bytes(full_name, path, ref="HEAD", limit=MAX_TEXT_BYTES):
    """Return a file's bytes, or None if it does not exist."""
    # Git paths are bytes. Names that are not UTF-8 arrive with escaped surrogates.
    quoted = urllib.parse.quote(path.encode("utf-8", "surrogateescape"))
    return _fetch(f"{RAW}/{full_name}/{ref}/{quoted}", {}, limit)


def decode(data):
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    return data.decode(encoding, "replace")


def get_text(full_name, path, ref="HEAD", limit=MAX_TEXT_BYTES):
    """Return a file's text, or "" if it does not exist."""
    return decode(get_bytes(full_name, path, ref, limit) or b"")


def get_readme(full_name):
    """Return the README from the usual places, or "" if they have none."""
    for name in README_NAMES:
        text = get_text(full_name, name)
        if re.fullmatch(r"[^\s./]*[./]\S{1,300}", text):
            # For a symbolic link GitHub returns the path in it.
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), text))
            text = get_text(full_name, target) or text
        if text:
            return text
    return ""
