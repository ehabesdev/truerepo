import email.message
import http.client
import http.server
import io
import json
import os
import threading
import time
import unittest
import urllib.error
from unittest import mock

from truerepo import github


def failure(code, body=b"", **headers):
    message = email.message.Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return urllib.error.HTTPError("https://example.com", code, "x", message, io.BytesIO(body))


def answer(data, missing=0):
    response = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    response.length = missing
    return response


def found(*names, total=None, incomplete=False):
    items = [
        {
            "full_name": name, "owner": {"login": name.split("/")[0]}, "name": name.split("/")[1],
            "description": None, "stargazers_count": 1, "created_at": "2026-12-10T00:00:00Z",
            "fork": False,
        }
        for name in names
    ]  # fmt: skip
    total = len(items) if total is None else total
    return answer({"total_count": total, "incomplete_results": incomplete, "items": items})


class GitHubTest(unittest.TestCase):
    """The network and the clock are replaced, so nothing is requested."""

    def setUp(self):
        self.answers, self.urls, self.headers, self.pauses = [], [], [], []

        def open_url(url, headers):
            self.urls.append(url)
            self.headers.append(headers)
            step = self.answers.pop(0)
            if isinstance(step, Exception):
                raise step
            return step

        for patch in (
            mock.patch.object(github, "_open", open_url),
            mock.patch.object(github, "pause", lambda s: self.pauses.append(round(s, 1))),
            mock.patch.object(github, "_last_search", 0.0),
            mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}),
            mock.patch.object(github.sys, "stderr", io.StringIO()),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_missing_file_is_none_and_unreadable_file_is_an_error(self):
        self.answers = [failure(404)]
        self.assertIsNone(github.get_bytes("a/b", "x"))
        self.answers = [failure(500) for _ in range(github.MAX_ATTEMPTS)]
        with self.assertRaises(github.GitHubError):
            github.get_bytes("a/b", "x")

    def test_errors_that_pass_are_tried_again(self):
        for code in (408, 429, 500, 502, 503, 504):
            self.answers = [failure(code), answer(b"ok")]
            self.assertEqual(github.get_bytes("a/b", "x"), b"ok", code)

    def test_a_lost_connection_is_mentioned_if_it_does_not_come_back_at_once(self):
        for failures, notes in ((1, 0), (2, 1), (3, 2)):
            github.sys.stderr.truncate(0)
            self.answers = [ConnectionResetError("reset") for _ in range(failures)] + [answer(b"ok")]
            github.get_bytes("a/b", "x")
            self.assertEqual(github.sys.stderr.getvalue().count("could not be read"), notes)

    def test_the_last_error_is_part_of_the_message(self):
        causes = {
            "HTTP error 502": lambda: failure(502),
            "certificate verify failed": lambda: urllib.error.URLError("certificate verify failed"),
            "RemoteDisconnected": lambda: http.client.RemoteDisconnected("closed"),
        }
        for text, error in causes.items():
            self.answers = [error() for _ in range(github.MAX_ATTEMPTS)]
            with self.assertRaisesRegex(github.GitHubError, f"gave up on .* attempts: .*{text}"):
                github.get_bytes("a/b", "x")

    def test_a_missing_repository_is_an_error(self):
        self.answers = [failure(404)]
        with self.assertRaisesRegex(github.GitHubError, "nothing at /repos/a/b"):
            github.get_repo("a/b")

    def test_a_body_that_was_cut_short_is_read_again(self):
        self.answers = [answer(b"par", missing=4), ConnectionResetError(), answer(b"whole")]
        self.assertEqual(github.get_bytes("a/b", "x"), b"whole")

    def test_waits_as_long_as_github_asks(self):
        limit = b"You have exceeded a secondary rate limit"
        self.answers = [failure(403, limit), failure(403, limit), answer(b"ok")]
        self.assertEqual(github.get_bytes("a/b", "x"), b"ok")
        self.assertEqual(self.pauses, [60, 120])
        self.pauses.clear()
        self.answers = [failure(429, Retry_After="30"), answer(b"ok")]
        github.get_bytes("a/b", "x")
        self.assertEqual(self.pauses, [31])

    def test_waits_until_the_limit_resets(self):
        limit = {"X_RateLimit_Remaining": "0", "X_RateLimit_Reset": "1000100"}
        # The time comes from GitHub, because the clock of this computer may be wrong.
        self.answers = [failure(403, b"rate limit", Date="Mon, 12 Jan 1970 13:46:40 GMT", **limit), answer(b"ok")]
        github.get_bytes("a/b", "x")
        limit["X_RateLimit_Reset"] = str(int(time.time()) + 200)
        self.answers = [failure(403, b"rate limit", **limit), answer(b"ok")]
        github.get_bytes("a/b", "x")
        self.assertEqual(self.pauses[0], 101)
        self.assertAlmostEqual(self.pauses[1], 201, delta=2)

    def test_searches_keep_their_distance(self):
        def searches():
            yield "", 6.5, lambda: github.search("tool", "stars")
            yield "secret", 2.2, lambda: github.search("tool", "stars")
            yield "secret", 6.5, lambda: github.search_code("quiet songs")  # a limit of its own

        for token, distance, search in searches():
            self.answers = [found()]
            github._last_search = time.monotonic()
            with mock.patch.dict(os.environ, {"GITHUB_TOKEN": token}):
                self.assertEqual(github.has_token(), bool(token))
                search()
            self.assertAlmostEqual(self.pauses[-1], distance, delta=0.2)
        self.assertIn("sort=stars", self.urls[1])
        self.assertNotIn("Authorization", self.headers[0])
        self.assertEqual(self.headers[1]["Authorization"], "Bearer secret")

    def test_a_token_is_cleaned_and_never_shown(self):
        repository = json.loads(found("a/b").getvalue())["items"][0]
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": " secret\r\n"}):
            self.answers = [answer(repository)]
            github.get_repo("a/b")
            self.assertEqual(self.headers[-1]["Authorization"], "Bearer secret")
        for token in ("sec\nret", "sec ret", "secr\u00e9t"):
            with (
                mock.patch.dict(os.environ, {"GITHUB_TOKEN": token}),
                self.assertRaisesRegex(github.GitHubError, "^GITHUB_TOKEN contains characters that no token has$"),
            ):
                github.get_repo("a/b")

    def test_a_token_that_github_refuses_is_named_as_the_cause(self):
        self.answers = [failure(401)]
        with self.assertRaisesRegex(github.GitHubError, "does not accept this GITHUB_TOKEN"):
            github.get_repo("a/b")

    def test_the_parent_of_a_fork_is_read(self):
        repository = json.loads(found("a/b").getvalue())["items"][0]
        self.answers = [answer(repository | {"parent": {"full_name": "c/b"}}), answer(repository)]
        self.assertEqual([github.get_repo("a/b")["parent"] for _ in range(2)], ["c/b", None])

    def test_the_commits_that_changed_a_file_are_listed(self):
        self.answers = [answer([{"sha": "second"}, {"sha": "first"}])]
        self.assertEqual(github.get_commits("a/tool", "docs/README.md"), ["second", "first"])
        address = f"{github.API}/repos/a/tool/commits?path=docs%2FREADME.md&per_page=100"
        self.assertEqual(self.urls, [address])
        self.answers = [failure(500), failure(500)]
        with self.assertRaisesRegex(github.GitHubError, "after 2 attempts"):
            github.get_commits("a/tool", "README.md")

    def test_only_public_repositories_are_searched(self):
        self.answers = [found("b/tool")]
        github.search("tool in:name")
        self.assertIn("q=tool+in%3Aname+is%3Apublic&", self.urls[0])

    def test_the_repositories_with_a_commit_are_searched(self):
        def having(*names, total=None):
            items = [{"sha": "abc123", "repository": {"full_name": name}} for name in names]
            total = len(items) if total is None else total
            return answer({"total_count": total, "incomplete_results": False, "items": items})

        self.answers = [having("a/tool", "b/renamed")]
        self.assertEqual(github.search_commit("abc123"), (["a/tool", "b/renamed"], True, False))
        self.assertIn("/search/commits?q=hash%3Aabc123+is%3Apublic&per_page=100&page=1", self.urls[0])
        pages = [[f"o{page}/r{i}" for i in range(100)] for page in range(3)]
        self.answers = [having(*page, total=350) for page in pages]
        names, complete, cut = github.search_commit("abc123", 300)
        self.assertEqual((len(names), complete, cut, len(self.urls)), (300, False, False, 4))

    def test_the_repositories_with_words_in_their_code_are_searched(self):
        def having(*names, total=None, private=()):
            items = [
                {"html_url": f"https://{n}/{name}", "repository": {"full_name": name, "private": name in private}}
                for n, name in enumerate(names)
            ]
            total = len(items) if total is None else total
            return answer({"total_count": total, "incomplete_results": False, "items": items})

        self.answers = [having("a/tool", "b/renamed", "a/tool", "a/secret", private=["a/secret"])]
        found = github.search_code("wakes nobody up early")
        self.assertEqual(found, (["a/tool", "b/renamed"], True, False))  # two files of a/tool have them
        # Here GitHub does not know "is:public" and would find nothing.
        self.assertIn("/search/code?q=%22wakes+nobody+up+early%22&per_page=100&page=1", self.urls[0])
        pages = [[f"o{page}/r{i}" for i in range(100)] for page in range(2)]
        self.answers = [having(*page, total=200) for page in pages]
        names, complete, cut = github.search_code("quiet songs", 200)
        self.assertEqual((len(names), complete, cut, len(self.urls)), (200, True, False, 3))
        # Words in more files than that belong to no single project.
        self.answers = [having(*pages[0], total=201)]
        self.assertEqual(github.search_code("quiet songs", 200), ([], False, False))
        self.assertEqual((len(self.urls), self.answers), (4, []))
        self.answers = [failure(422, b"Validation Failed")]  # then other words may do
        self.assertEqual(github.search_code("quiet songs"), ([], True, False))
        self.answers = [failure(401)]
        with self.assertRaisesRegex(github.GitHubError, "GITHUB_TOKEN"):
            github.search_code("quiet songs")

    def test_named_repositories_are_searched_and_none_of_them_may_exist(self):
        self.answers = [found("b/tool")]
        repos, complete, cut = github.search_named(["b/tool", "c/gone"])
        self.assertEqual(([r["full_name"] for r in repos], complete, cut), (["b/tool"], True, False))
        self.assertIn("q=repo%3Ab%2Ftool+repo%3Ac%2Fgone+is%3Apublic&", self.urls[0])
        self.answers = [failure(422, b"The listed users and repositories cannot be searched")]
        self.assertEqual(github.search_named(["c/gone"]), ([], True, False))
        self.answers = [failure(401)]
        with self.assertRaisesRegex(github.GitHubError, "GITHUB_TOKEN"):
            github.search_named(["b/tool"])
        for code, body in ((400, b""), (403, b"Repository access blocked")):
            self.answers = [failure(code, body)]
            with self.assertRaisesRegex(github.GitHubError, f"returned {code}") as caught:
                github.search_named(["b/tool"])
            self.assertEqual(caught.exception.code, code)

    def test_a_blocked_repository_is_not_asked_for_again(self):
        self.answers = [failure(403, b"Repository access blocked")]
        with self.assertRaises(github.GitHubError):
            github.get_repo("a/b")
        self.assertEqual(self.pauses, [])

    def test_unfinished_search_is_repeated_and_never_called_complete(self):
        self.answers = [found(total=0, incomplete=True), found("b/tool")]
        repos, complete, cut = github.search("tool")
        self.assertEqual(([r["full_name"] for r in repos], complete, cut), (["b/tool"], True, False))
        self.answers = [found(total=0, incomplete=True) for _ in range(github.MAX_ATTEMPTS)]
        self.assertEqual(github.search("tool"), ([], False, True))

    def test_an_unfinished_first_page_is_remembered(self):
        first = [f"o/r{i}" for i in range(100)]
        pages = [found(*first, total=101, incomplete=True) for _ in range(github.MAX_ATTEMPTS)]
        self.answers = [*pages, found("o/last", total=101)]
        self.assertEqual(github.search("tool", limit=300)[1:], (False, True))

    def test_search_reads_further_pages_and_reports_the_rest(self):
        pages = [[f"o{page}/r{i}" for i in range(100)] for page in range(2)]
        self.answers = [found(*page, total=250) for page in pages]
        repos, complete, _ = github.search("tool", limit=200)
        self.assertEqual((len(repos), complete), (200, False))
        self.assertIn("page=2", self.urls[1])

    def test_broken_json_is_read_again(self):
        self.answers = [answer(b"{"), found("b/tool")]
        self.assertEqual(len(github.search("tool")[0]), 1)

    def test_a_long_file_is_cut_and_read_from_the_right_commit(self):
        self.answers = [answer(b"0123456789")]
        self.assertEqual(github.get_bytes("a/b", "x", "abc", 4), b"0123")
        self.assertTrue(self.urls[0].endswith("/a/b/abc/x"))

    def test_file_names_that_are_not_utf8(self):
        self.answers = [answer(b"x")]
        github.get_bytes("a/b", b"LICENSE\xff #?".decode("utf-8", "surrogateescape"))
        self.assertTrue(self.urls[0].endswith("/a/b/HEAD/LICENSE%FF%20%23%3F"))

    def test_readme_places_and_encoding(self):
        self.answers = [failure(404), answer("Tool".encode("utf-16"))]
        self.assertEqual(github.get_readme("a/b"), "Tool")
        self.answers = [failure(404) for _ in github.README_NAMES]
        self.assertEqual(github.get_readme("a/b"), "")

    def test_readme_that_is_a_symbolic_link(self):
        self.answers = [answer(b"packages/tool/README.md"), answer(b"# Tool")]
        self.assertEqual(github.get_readme("a/b"), "# Tool")
        self.assertTrue(self.urls[1].endswith("/a/b/HEAD/packages/tool/README.md"))
        self.answers = [answer(b"https://tool.example"), failure(404)]
        self.assertEqual(github.get_readme("a/b"), "https://tool.example")


class PauseTest(unittest.TestCase):
    def test_a_pause_ends_when_the_program_stops(self):
        github.pause(-1)
        start = time.monotonic()
        github.pause(0.05)
        self.assertGreaterEqual(time.monotonic() - start, 0.05)
        with mock.patch.object(github, "stopping", threading.Event()):
            github.stopping.set()
            with self.assertRaises(github.GitHubError):
                github.pause(60)


class RedirectTest(unittest.TestCase):
    def test_only_a_redirect_to_the_same_server_takes_the_token_along(self):
        seen, targets = [], ["/new"]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers["Authorization"]))
                self.send_response(301 if self.path == "/old" else 200)
                self.send_header("Location", targets[-1])
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        addresses = []
        for _ in range(2):
            server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            addresses.append(f"http://127.0.0.1:{server.server_port}")
        first, other = addresses
        for target, token in (("/new", "Bearer secret"), (f"{other}/new", None)):
            targets.append(target)
            with github._open(f"{first}/old", {"Authorization": "Bearer secret"}):
                pass
            self.assertEqual(seen[-2:], [("/old", "Bearer secret"), ("/new", token)])

    def test_a_redirect_without_encryption_loses_the_token(self):
        request = urllib.request.Request("https://github.com/old")
        request.add_unredirected_header("Authorization", "Bearer secret")
        for address, token in (("https://github.com/new", "Bearer secret"), ("http://github.com/new", None)):
            new = github._Redirects().redirect_request(request, None, 301, "Moved", {}, address)
            self.assertEqual((new.full_url, new.get_header("Authorization")), (address, token))


if __name__ == "__main__":
    unittest.main()
