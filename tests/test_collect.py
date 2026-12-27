import contextlib
import io
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from truerepo import collect, github

REPO = {
    "full_name": "a/tool", "owner": "a", "name": "tool", "stars": 5000, "fork": False,
    "description": "Kitchen timer that plays quiet songs on old tablets",
    "created_at": "2026-12-10T00:00:00Z",
}  # fmt: skip


BSD = """Redistribution and use in source and binary forms, with or without modification, are
permitted provided that the following conditions are met: 1. Redistributions of source code must
retain the above copyright notice, this list of conditions and the following disclaimer. 2.
Redistributions in binary form must reproduce the above copyright notice, this list of conditions
and the following disclaimer in the documentation and/or other materials provided with the
distribution. 3. Neither the name of the copyright holder nor the names of its contributors may be
used to endorse or promote products derived from this software without specific prior written
permission. THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY
EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR
OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY
OF SUCH DAMAGE."""
ISC = """Permission to use, copy, modify, and/or distribute this software for any purpose with or
without fee is hereby granted, provided that the above copyright notice and this permission notice
appear in all copies. THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT
SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY
DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT,
NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE."""


def repo(full_name, **more):
    owner, name = full_name.split("/")
    base = {"full_name": full_name, "owner": owner, "name": name, "created_at": "2026-12-11T00:00:00Z"}
    return REPO | base | more


class CacheTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.caches = [collect.Cache(), collect.Cache(Path(folder.name))]

    def test_results_are_kept_but_failures_are_not(self):
        for cache in self.caches:
            with self.assertRaises(github.GitHubError):
                cache.get("x", "a/b", mock.Mock(side_effect=github.GitHubError))
            self.assertEqual(cache.get("x", "a/b", lambda: {"n": "\udcff"}), {"n": "\udcff"})
            self.assertEqual(cache.get("x", "a/b", lambda: 1 / 0), {"n": "\udcff"})

    def test_a_damaged_file_is_made_again(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(collect.Cache(Path(folder)).get("k", "a", lambda: [1]), [1])
            (path,) = Path(folder).rglob("*.gz")
            whole = path.read_bytes()
            for damaged in (b"", b"no gzip", whole[:-9], whole[:-8] + bytes(8), whole[:-13] + b"\xff" * 5 + whole[-8:]):
                path.write_bytes(damaged)
                self.assertEqual(collect.Cache(Path(folder)).get("k", "a", lambda: [2]), [2])
                self.assertEqual(collect.Cache(Path(folder)).get("k", "a", lambda: [3]), [2])

    def test_unwanted_results_are_returned_but_not_kept(self):
        for cache in self.caches:
            self.assertEqual(cache.get("x", "a/b", lambda: 1, lambda value: value > 1), 1)
            self.assertEqual(cache.get("x", "a/b", lambda: 2, lambda value: value > 1), 2)
            self.assertEqual(cache.get("x", "a/b", lambda: 1 / 0), 2)

    def test_threads_asking_for_the_same_result_share_it(self):
        for cache in self.caches:
            make = mock.Mock(side_effect=lambda: time.sleep(0.01) or 5)
            got = collect.in_threads(lambda _: cache.get("x", "a/b", make), range(20))
            self.assertEqual((got, make.call_count), ([5] * 20, 1))

    def test_similar_and_long_names_do_not_collide(self):
        cache = self.caches[1]
        names = ["a/b_c", "a_b/c", "a__b/c", "x" * 300, "x" * 299 + "y"]
        for name in names:
            cache.get("x", name, lambda: name)
        self.assertEqual([cache.get("x", name, lambda: 1 / 0) for name in names], names)


class GatherTest(unittest.TestCase):
    def gather(self, results, readmes, target=REPO):
        """results: one list for every search, or a list for each part of a search text."""

        def search(query, sort=None, limit=100):
            self.queries.append((query, sort, limit))
            if isinstance(results, dict):
                return next((r for part, r in results.items() if part in query), []), True, False
            return results, True, False

        def get_readme(name):
            if isinstance(readmes.get(name), Exception):
                raise readmes[name]
            return readmes.get(name, "")

        self.queries = []
        with mock.patch.multiple(github, search=search, get_readme=get_readme):
            return collect.gather(target, collect.Cache())

    def test_the_original_its_forks_and_renames_are_no_candidates(self):
        found = self.gather(
            [
                repo("b/tool"), repo("c/other"), repo("a/tool-two"), repo("d/tool", fork=True),
                repo("e/tool", created_at=REPO["created_at"]),
            ],
            {},
        )  # fmt: skip
        # c/other has another name, but the phrase search returned it as well.
        self.assertEqual([c["repo"]["full_name"] for c in found["candidates"]], ["b/tool", "c/other"])

    def test_unread_is_not_the_same_as_empty(self):
        found = self.gather(
            [repo("b/tool"), repo("c/tool")], {"b/tool": github.GitHubError("429")}
        )
        self.assertEqual([c["readme"] for c in found["candidates"]], [None, ""])

    def test_unreadable_original_is_an_error(self):
        with self.assertRaises(github.GitHubError):
            self.gather([], {"a/tool": github.GitHubError("429")})

    def test_a_search_that_github_cut_short_is_used_but_repeated(self):
        link, little_known = "https://github.com/b/hammer", REPO | {"stars": 0}
        cases = [(part, REPO, "", 3) for part in ("created:>=", "created:<", "in:readme")]
        for unfinished, target, readme, searches in [*cases, ("repo:", little_known, link, 5)]:
            def search(query, *rest):
                self.queries.append(query)
                cut = self.cut and unfinished in query  # noqa: B023
                return [repo("b/tool")], not cut, cut

            self.queries, cache = [], collect.Cache()
            with mock.patch.multiple(github, search=search, get_readme=lambda name: readme):  # noqa: B023
                states = []
                for self.cut in (True, False, False):
                    found = collect.gather(target, cache)
                    self.assertEqual(len(found["candidates"]), 1)
                    states.append((found["finished"], found["complete"], len(self.queries)))
            twice = 2 * searches
            self.assertEqual(states, [(False, False, searches), (True, True, twice), (True, True, twice)])

    def test_a_short_description_is_extended_from_the_readme(self):
        readme = "# Tool\n\nTurns long meeting recordings into searchable notes with speaker names.\n"
        found = self.gather([], {"a/tool": readme}, REPO | {"description": "A tool"})
        self.assertIn("meeting recordings", found["summary"])
        self.assertEqual(self.gather([], {"a/tool": readme})["summary"], REPO["description"])

    def test_a_readme_that_repeats_itself_does_not_slow_us_down(self):
        start = time.perf_counter()
        text = collect.summary(REPO | {"description": ""}, "Plain words that say nothing new\n" * 15_000)
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual(text, "\nPlain words that say nothing new")

    def test_searches_by_name_and_by_phrases(self):
        self.gather([], {"a/tool": "Clicks every button you ask for in any app"})
        self.assertEqual(
            self.queries,
            [
                ("tool in:name created:>=2026-12-10", "stars", 300),
                ("tool in:name created:<2026-12-10 pushed:>=2026-12-10", "stars", 100),
                ('"Kitchen timer that plays quiet songs on old" in:readme,description', None, 100),
                ('"Clicks every button you ask for in any" in:readme,description', None, 100),
            ],
        )

    def test_older_projects_with_more_stars_are_searched_for_a_little_known_one(self):
        old = {"created_at": "2020-01-01T00:00:00Z"}
        found = self.gather(
            {"stars:>5": [repo("c/tool", **old), repo("c/toolbox", **old)], "pushed:": [repo("d/tool", **old)]},
            {}, REPO | {"stars": 5},
        )  # fmt: skip
        self.assertIn(("tool in:name created:<2026-12-10 stars:>5", "stars", 100), self.queries)
        self.assertEqual([c["repo"]["full_name"] for c in found["candidates"]], ["d/tool", "c/tool"])

    def test_older_projects_that_the_readme_links_to_are_searched_for_a_little_known_one(self):
        old = {"created_at": "2020-01-01T00:00:00Z", "stars": 9}
        own = "https://github.com/a/other/wiki ![x](https://github.com/user-attachments/assets/1) "
        readme = 3 * own + (
            "Thanks to https://github.com/e/fifth. Based on https://github.com/b/Hammer. Clone\n"
            "git@github.com:b/hammer.git or read https://raw.githubusercontent.com/c/saw/main/x.sh\n"
            "and https://github.com/c/saw/issues, _https://github.com/d/drill_ https://github.com/d/drill\n"
            "https://github.com/b\n"
        )
        named = [repo("b/Hammer", **old), repo("c/saw", stars=9), repo("d/drill", **old | {"stars": 5})]
        little_known = REPO | {"stars": 5}
        found = self.gather({"repo:": named}, {"a/tool": readme}, little_known)
        # Its own repositories and pages that are no repository are left out. The three it names most count.
        self.assertIn(("repo:b/hammer repo:c/saw repo:d/drill", None, 100), self.queries)
        # c/saw is not older and d/drill has no more stars, so neither can be where it comes from.
        self.assertEqual([c["repo"]["full_name"] for c in found["candidates"]], ["b/Hammer"])
        self.assertEqual(found["linked"], ["b/Hammer"])
        known = REPO | {"stars": collect.WELL_KNOWN}
        for target, text in ((known, readme), (little_known, "No link at all in these few words")):
            self.assertEqual(self.gather({"repo:": named}, {"a/tool": text}, target)["linked"], [])
            self.assertEqual([query for query, *_ in self.queries if " in:" not in query], [])
        forks = [repo("b/Hammer", **old | {"fork": True})]
        self.assertEqual(self.gather({"repo:": forks}, {"a/tool": readme}, little_known)["linked"], [])

    def test_links_to_repositories_are_read_in_every_form_and_nothing_else_is(self):
        pages = (
            "about apps codespaces collections enterprise features login marketplace notifications orgs readme "
            "search security settings site sponsors stars topics trending user-attachments users"
        )
        cases = {
            "See GitHub.com/b/x, and then HTTP://WWW.GITHUB.COM/c/y": ["b/x", "c/y"],
            "ssh://git@github.com/b/x.GIT. git@github.com:c/y.git, https://github.com/d/z_": ["b/x", "c/y", "d/z"],
            "https://github.com/b/vue.js/tree/main github.com/tauri-apps/tauri#readme": ["b/vue.js", "tauri-apps/tauri"],
            "https://api.github.com/repos/b/x/releases https://codeload.github.com/c/y/zip/main": ["b/x", "c/y"],
            "https://raw.githubusercontent.com/wiki/b/x/a.png https://raw.github.com/c/y/main/a": ["b/x", "c/y"],
            "这个项目https://github.com/b/gadget项目": ["b/gadget"],
            # The project's own repositories, in any spelling of its account.
            "https://github.com/acme/other https://api.github.com/repos/ACME/tool": [],
            "https://gist.github.com/b/123 https://docs.github.com/en/actions notgithub.com/b/x": [],
            "https://github.com/b/ https://github.com/b/.git https://github.com/b/...": [],
            "https://github.com/your_name/x https://github.com/" + 40 * "a" + "/x": [],
            "https://github.com/b/" + 101 * "x": [],
            " ".join(f"https://github.com/{page}/x" for page in pages.split()): [],
        }  # fmt: skip
        for text, expected in cases.items():
            self.assertEqual(collect.linked_repos({"owner": "Acme"}, text), expected, text)

    def test_a_hostile_link_does_not_slow_us_down(self):
        start = time.perf_counter()
        for filler in "_", ".", "-":
            readme = "https://github.com/b/" + 60_000 * filler + "x https://github.com/c/saw"
            self.assertEqual(collect.linked_repos(REPO, readme), ["c/saw"])
        self.assertLess(time.perf_counter() - start, 5)

    def test_links_to_repositories_that_are_all_gone_find_nothing(self):
        def search(query, sort=None, limit=100):
            if not query.startswith("repo:"):
                return [], True, False
            error = github.GitHubError("GitHub returned 422")
            error.code = 422
            raise error

        readme = "Made from https://github.com/b/gone"
        with mock.patch.multiple(github, search=search, get_readme=lambda name: readme):
            found = collect.gather(REPO | {"stars": 5}, collect.Cache())
        self.assertEqual((found["linked"], found["finished"], found["complete"]), ([], True, True))

    def test_what_an_older_version_kept_is_still_read(self):
        cache = collect.Cache()
        kept = {"phrases": [], "candidates": [repo("b/tool")], "complete": True, "finished": True}
        cache.get("search", "a/tool", lambda: kept)
        with mock.patch.object(github, "get_readme", lambda name: ""):
            found = collect.gather(REPO, cache)
        self.assertEqual((len(found["candidates"]), found["linked"]), (1, []))

    def history(self, commits, having, repos, cache=None):
        """having: commit -> what the search for it returns. repos: what GitHub knows by name."""

        def search_commit(commit, limit):
            self.queries.append((commit, limit))
            return having[commit]

        def search(query, sort=None, limit=100):
            self.queries.append(query)
            names = [part[5:].lower() for part in query.split()]
            return [r for r in repos if r["full_name"].lower() in names], True, False

        self.queries = []
        replaced = {"search": search, "search_commit": search_commit, "get_readme": lambda name: name}
        with mock.patch.multiple(github, **replaced):
            return collect.gather_history(REPO, commits, cache or collect.Cache())

    def test_repositories_with_commits_of_the_project_are_candidates_whatever_their_name(self):
        old = {"created_at": "2020-01-01T00:00:00Z"}
        repos = [
            repo("B/Renamed", stars=REPO["stars"] + 2), repo("c/fork", fork=True),
            repo("d/moved", created_at=REPO["created_at"]),
            repo("e/source", **old, stars=0), repo("f/known", stars=REPO["stars"] + 1), repo("g/relative"),
        ]  # fmt: skip
        having = {
            "published": (["a/other", "B/Renamed", "c/fork", "d/moved"], True, False),
            "oldest": (["B/Renamed", "e/source", "f/known", "g/relative", "A/tool"], True, False),
        }
        found = self.history(["published", "oldest"], having, repos)
        asked = "repo:B/Renamed repo:c/fork repo:d/moved repo:e/source repo:f/known repo:g/relative"
        self.assertEqual(self.queries, [("published", 300), ("oldest", 300), asked])
        # B/Renamed has the project as it was published. e/source and f/known share only its
        # beginning, but are older or better known. g/relative may come from where the project does.
        names = [c["repo"]["full_name"] for c in found["candidates"]]
        self.assertEqual(names, ["B/Renamed", "f/known", "e/source"])
        self.assertEqual(found["candidates"][0]["readme"], "B/Renamed")
        self.assertEqual((found["complete"], found["finished"]), (True, True))
        found = self.history(["oldest"], having, repos)  # then each of them has all of it
        names = [c["repo"]["full_name"] for c in found["candidates"]]
        self.assertEqual(names, ["B/Renamed", "e/source", "f/known", "g/relative"])
        # A project that was made from a much-copied one shares its beginning with many.
        family = [repo(f"h{i}/relative", **old, stars=i) for i in range(collect.MAX_OLDER + 1)]
        having["oldest"] = ([r["full_name"] for r in family], True, False)
        found = self.history(["published", "oldest"], having, repos + family)
        names = [c["repo"]["full_name"] for c in found["candidates"]]
        self.assertEqual(names[:3], ["B/Renamed", f"h{collect.MAX_OLDER}/relative", f"h{collect.MAX_OLDER - 1}/relative"])
        self.assertEqual((len(names), found["complete"]), (1 + collect.MAX_OLDER, False))

    def test_many_repositories_are_asked_for_in_parts_and_an_unfinished_search_is_repeated(self):
        many = [repo(f"o{i}/copy") for i in range(2 * collect.MAX_NAMED + 1)]
        names = [r["full_name"] for r in many]
        found = self.history(["only"], {"only": (names, True, False)}, many)
        self.assertEqual((len(found["candidates"]), len(self.queries)), (len(many), 1 + 3))
        self.assertEqual(self.queries[-1], f"repo:{names[-1]}")
        for flags, state, again in (((False, False), (False, True), 0), ((False, True), (False, False), 4)):
            cache = collect.Cache()
            for searches in (4, again):  # what GitHub cut short is searched for again
                found = self.history(["only"], {"only": (names, *flags)}, many, cache)
                self.assertEqual((found["complete"], found["finished"]), state)
                self.assertEqual(len(self.queries), searches)

    def code(self, phrases, having, repos=(), cache=None, token=True):
        """having: words -> what the search for them returns. repos: what GitHub knows by name."""

        def search_code(words, limit):
            self.queries.append((words, limit))
            return having[words]

        def search(query, sort=None, limit=100):
            self.queries.append(query)
            names = [part[5:].lower() for part in query.split()]
            return [r for r in repos if r["full_name"].lower() in names], True, False

        self.queries = []
        replaced = {
            "search": search, "search_code": search_code, "has_token": lambda: token,
            "get_readme": lambda name: name,
        }  # fmt: skip
        with mock.patch.multiple(github, **replaced):
            return collect.gather_code(REPO, lambda: phrases, cache or collect.Cache())

    def test_repositories_with_the_same_words_in_their_code_are_candidates_whatever_their_name(self):
        repos = [
            repo("B/Renamed"), repo("c/fork", fork=True), repo("d/moved", created_at=REPO["created_at"]),
            repo("e/older", created_at="2020-01-01T00:00:00Z"),
        ]  # fmt: skip
        having = {
            "first": (["a/tool", "A/other", "B/Renamed", "c/fork"], True, False),
            "second": (["B/Renamed", "d/moved", "e/older"], True, False),
        }
        found = self.code(["first", "second", "third"], having, repos)
        asked = "repo:B/Renamed repo:c/fork repo:d/moved repo:e/older"
        self.assertEqual(self.queries, [("first", 300), ("second", 300), asked])
        names = [(c["repo"]["full_name"], c["readme"]) for c in found["candidates"]]
        self.assertEqual(names, [("B/Renamed", "B/Renamed"), ("e/older", "e/older")])
        self.assertEqual((found["phrases"], found["complete"], found["finished"]), (["first", "second"], True, True))

    def test_words_that_say_nothing_about_the_project_are_replaced(self):
        having = {
            "in too many files": ([], False, False), "in no file": ([], True, False),
            "only here": (["a/tool"], True, False), "telling": (["b/copy"], True, False),
        }  # fmt: skip
        found = self.code([*having, "one too many"], having, [repo("b/copy")])
        self.assertEqual((found["phrases"], found["complete"]), (["only here", "telling"], True))
        self.assertEqual([c["repo"]["full_name"] for c in found["candidates"]], ["b/copy"])
        useless = {f"useless {n}": ([], False, False) for n in range(collect.CODE_TRIES + 1)}
        found = self.code(list(useless), useless)
        self.assertEqual(len(self.queries), collect.CODE_TRIES)  # and nobody is asked for by name
        self.assertEqual((found["phrases"], found["candidates"], found["complete"]), ([], [], True))

    def test_an_unfinished_search_by_code_is_repeated_and_none_is_kept_without_a_token(self):
        cache, copy = collect.Cache(), [repo("b/copy")]
        self.assertIsNone(self.code(["words"], {}, cache=cache, token=False))
        self.assertEqual(self.queries, [])
        for names, complete, cut, state in (
            ([], False, True, (False, False)),
            (["b/copy"], False, True, (False, False)),
            (["b/copy"], False, False, (False, True)),
        ):
            found = self.code(["words"], {"words": (names, complete, cut)}, copy, cache)
            self.assertEqual((found["complete"], found["finished"]), state)
            self.assertEqual(len(found["candidates"]), len(names))
        for token in (True, False):  # now it is known
            found = self.code(["words"], {}, copy, cache, token)
            self.assertEqual((len(found["candidates"]), self.queries), (1, []))

    def test_words_that_say_something_are_taken_from_the_code(self):
        def runs(text, name="tool"):
            return collect.telling_runs({"name": name}, text)

        lines = [
            "for (const song of songs) { play(song); }",
            "// Plays the quietest melody first, so that nobody wakes up too early in the morning",
            'throw new Error("The tablet suddenly lost its connection to every kitchen speaker");',
        ]
        # Letters of the words with five or more: plays, quietest, melody, first.
        melody, tablet = "Plays the quietest melody first", "The tablet suddenly lost its connection to every"
        nobody = "so that nobody wakes up too early in"  # nobody, wakes, early
        self.assertEqual(runs("\n".join(lines)), {melody: 24, nobody: 16, tablet: 29})
        for line in (
            "# Opens the speaker if it is not on",  # two words are not enough, ...
            "float float float float float",  # ... nor is one that comes again
            "0x12ab34 0x98fe76 0x55aa55 0x77cc88 0x1234ff",
            " ".join(["VeryLongNameOfOneSettingInThisFile"[n:] for n in range(8)]),
        ):
            self.assertEqual(runs(line), {}, line)
        # A copy may have replaced the name of the project, in any spelling.
        self.assertEqual(runs("# Tells the Quiet-Timer which melody plays first", "quiet_timer"), {})
        self.assertEqual(len(runs("# 覆写里 Tells which melody plays first", "计时器")), 1)

    def test_the_words_of_a_licence_are_not_searched_for(self):
        ours = (Path(__file__).parents[1] / "LICENSE").read_text("utf-8")  # MIT
        for text in (ours, BSD, ISC):
            for width in range(50, 111):  # wherever the lines of a heading break
                self.assertEqual(collect.telling_runs({"name": "tool"}, textwrap.fill(text, width)), {}, width)
        own = "# Keeps reliable connections between several speakers"
        apart = "\n" * collect.LEGAL_LINES
        for text, count in ((f"{own}\n{apart}# Copyright", 1), (f"# Copyright\n{apart}{own}", 1)):
            self.assertEqual(len(collect.telling_runs({"name": "tool"}, text)), count)
            self.assertEqual(collect.telling_runs({"name": "tool"}, text.replace("\n\n", "\n", 1)), {})

    def test_a_phrase_that_github_would_refuse_is_left_out(self):
        long = " ".join(["VERY_LONG_NAME_OF_ONE_SETTING"] * 8)
        repo = {"description": "", "name": "tool"}
        self.assertEqual(collect.search_phrases(repo, f"{long}\nReads five words from here"), ["Reads five words from here"])
        self.assertEqual(collect.search_phrases(repo, long), [])

    def test_every_search_adds_candidates(self):
        old = {"created_at": "2020-01-01T00:00:00Z"}
        found = self.gather(
            {
                "created:>=": [repo("b/tool"), repo("b/hammer")],
                "created:<": [repo("c/tool", **old), repo("c/toolbox", **old)],
                "in:readme": [repo("d/renamed")],
            },
            {},
        )
        names = [c["repo"]["full_name"] for c in found["candidates"]]
        self.assertEqual((names, found["complete"]), (["b/tool", "c/tool", "d/renamed"], True))
        many = [repo(f"c{i}/tool", **old) for i in range(collect.MAX_OLDER + 1)]
        found = self.gather({"created:<": many}, {})
        self.assertEqual((len(found["candidates"]), found["complete"]), (collect.MAX_OLDER, False))


class ThreadTest(unittest.TestCase):
    def test_order_and_errors(self):
        self.assertEqual(collect.in_threads(lambda x: x * 2, range(20)), [x * 2 for x in range(20)])
        with self.assertRaises(ZeroDivisionError):
            collect.in_threads(lambda x: 1 / x, [1, 0])

    def test_long_work_gives_a_sign_of_life(self):
        errors = io.StringIO()
        with mock.patch.object(collect, "NEWS_SECONDS", 0), contextlib.redirect_stderr(errors):
            collect.in_threads(lambda _: time.sleep(0.8), [1])
        self.assertIn("Still reading: 0 of 1 done\n", errors.getvalue())

    def test_ctrl_c_ends_waiting_threads(self):
        started, ended = [], []

        def work(number):
            started.append(number)
            try:
                github.pause(60)
            finally:
                ended.append(number)

        def until(condition):
            deadline = time.monotonic() + 10
            while not condition() and time.monotonic() < deadline:
                time.sleep(0.01)

        def interrupted(*args, **more):
            until(lambda: len(started) == collect.WORKERS)
            raise KeyboardInterrupt

        stop = mock.patch.object(github, "stopping", threading.Event())
        with stop, mock.patch.object(collect, "wait", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                collect.in_threads(work, range(20))
            until(lambda: len(ended) == collect.WORKERS)
        self.assertEqual((len(started), len(ended)), (collect.WORKERS, collect.WORKERS))


if __name__ == "__main__":
    unittest.main()
