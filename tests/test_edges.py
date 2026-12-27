"""Edge cases of the search by commits, of links in a README and of the comparison the other way round."""
import contextlib
import io
import json
import unittest
from unittest import mock

from truerepo import cli, collect, gitdata, github, scan
from tests.test_collect import REPO, repo
from tests.test_scan import CREATED, LATER, World, content

OWN = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
FIRST = "\n".join(f"Chapter {i} tells what the gadget does with file number {i}." for i in range(20))
OLD = "2020-01-01T00:00:00Z"


class HistorySearchTest(unittest.TestCase):
    def history(self, commits, having, repos, cache=None, named=(True, False)):
        def search_commit(commit, limit):
            self.queries.append(commit)
            return having[commit]

        def search(query, sort=None, limit=100):
            self.queries.append(query)
            names = [part[5:].lower() for part in query.split()]
            return [r for r in repos if r["full_name"].lower() in names], *named

        self.queries = []
        replaced = {"search": search, "search_commit": search_commit, "get_readme": lambda name: ""}
        with mock.patch.multiple(github, **replaced):
            return collect.gather_history(REPO, commits, cache or collect.Cache())

    def test_exactly_as_many_sources_as_are_kept_is_a_complete_search(self):
        family = [repo(f"h{i}/relative", created_at=OLD, stars=i) for i in range(collect.MAX_OLDER)]
        having = {
            "published": (["B/Renamed"], True, False),
            "oldest": (["B/Renamed", *(r["full_name"] for r in family)], True, False),
        }
        found = self.history(["published", "oldest"], having, [repo("B/Renamed", stars=0), *family])
        self.assertEqual((len(found["candidates"]), found["complete"]), (1 + collect.MAX_OLDER, True))

    def test_what_the_search_by_name_leaves_out_or_cuts_short_counts_too(self):
        having = {"only": (["b/copy"], True, False)}
        found = self.history(["only"], having, [repo("b/copy")], named=(False, False))
        self.assertEqual((found["complete"], found["finished"]), (False, True))
        cache = collect.Cache()
        for _ in range(2):  # what GitHub cut short is not kept, so both searches are repeated
            found = self.history(["only"], having, [repo("b/copy")], cache, named=(True, True))
            self.assertEqual((found["complete"], found["finished"]), (True, False))
            self.assertEqual(self.queries, ["only", "repo:b/copy"])

    def test_long_names_are_asked_for_in_smaller_parts(self):
        # GitHub allows 39 and 100 characters. Fifty such names would make a very long address.
        long = [repo(f"{'o' * 37}{i}/{'n' * 98}{i}") for i in range(10, 40)]
        found = self.history(["only"], {"only": ([r["full_name"] for r in long], True, False)}, long)
        asked = [[name[5:] for name in query.split()] for query in self.queries[1:]]
        self.assertEqual([len(part) for part in asked], [21, 9])
        self.assertTrue(all(sum(map(len, part)) <= collect.NAMED_CHARS for part in asked))
        self.assertEqual(sorted(sum(asked, [])), sorted(r["full_name"] for r in long))
        self.assertEqual(len(found["candidates"]), 30)
        exact = [repo(f"{'o' * 17}{i}/{'n' * 98}{i}") for i in range(10, 35)]  # as long as one search may be
        longer = [*exact[:-1], repo(f"{'o' * 18}99/{'n' * 98}99")]  # one character more
        for names, parts in ((exact, [25]), (longer, [24, 1])):
            self.assertEqual(sum(len(r["full_name"]) for r in names), collect.NAMED_CHARS + len(parts) - 1)
            self.history(["only"], {"only": ([r["full_name"] for r in names], True, False)}, names)
            self.assertEqual([len(query.split()) for query in self.queries[1:]], parts)


class LinkTest(unittest.TestCase):
    def test_each_form_of_a_link_on_its_own(self):
        cases = {
            "http://www.github.com/b/x": ["b/x"],
            "HTTPS://GITHUB.COM/b/x": ["b/x"],
            "https://github.com/Big-Corp/Tool": ["big-corp/tool"],
            "https://RAW.GitHubUserContent.com/c/y/main/a": ["c/y"],
        }
        for text, expected in cases.items():
            self.assertEqual(collect.linked_repos({"owner": "Acme"}, text), expected, text)

    def test_pages_of_github_are_named_one_by_one(self):
        pages = "about apps codespaces collections enterprise features login marketplace notifications orgs readme"
        pages += " search security settings site sponsors stars topics trending user-attachments users"
        self.assertEqual(set(pages.split()), collect._NO_ACCOUNT)
        text = "https://github.com/stars/b/lists/tools https://github.com/sponsors/b https://github.com/orgs/b/people"
        self.assertEqual(collect.linked_repos({"owner": "Acme"}, text), [])


class NamePartTest(unittest.TestCase):
    def test_a_short_name_is_a_whole_word_and_a_long_one_can_be_anywhere(self):
        for name, longer, expected in (
            ("tern", "tern-windows", True),
            ("tern", "intern-windows", False),  # the end of another word
            ("tern", "win-tern", True),
            ("gadget", "supergadgets", True),  # six characters are enough anywhere
            ("gadge", "supergadgets", False),
            ("a.b", "axb-windows", False),  # the dot is a dot
            ("a.b", "a.b-windows", True),
            ("c++", "c++-port", True),
        ):
            self.assertEqual(scan._is_part(name, longer), expected, (name, longer))


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.world.targets = ["a/tool"]
        self.world.add("a/tool", content(60) | {"README.md": "# Tool\n\nThe first one."}, CREATED)
        for patch in (
            mock.patch.multiple(github, **self.world.github()),
            mock.patch.object(gitdata, "snapshot", self.world.snapshot),
            mock.patch.object(github, "get_repo", lambda name: self.world.repos[name][0]),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def check(self, name, *more):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["check", name, *more])
        return code, out.getvalue()

    def results(self, name):
        return {r["repo"]: r for r in json.loads(self.check(name, "--json")[1])["results"]}

    def test_the_wait_before_the_comparison_is_announced(self):
        search, before = cli.gather, []

        def gather(*args):
            before.append(told.getvalue())  # what was said when the search by name began
            return search(*args)

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as told:
            with mock.patch.object(cli, "gather", gather):
                cli.main(["check", "a/tool"])
        self.assertEqual(before, ["Searching GitHub for repositories like a/tool\n"])
        first, second, third = told.getvalue().splitlines()[:3]
        self.assertEqual(first, "Searching GitHub for repositories like a/tool")
        self.assertEqual(second, "Reading the project itself and asking GitHub who else has its commits or code")
        self.assertEqual(third, "Repositories to compare: 0. This can take a few minutes.")

    def test_a_project_whose_history_was_read_in_part_is_still_searched_by_commit(self):
        history = {"a/tool": gitdata.epoch(CREATED), "x/renamed": gitdata.epoch(LATER)}
        self.world.add("a/tool", content(60), CREATED, history_complete=False)
        self.world.add("x/renamed", content(60) | {"README.md": OWN}, commits=history)
        self.world.repos["x/renamed"][0]["description"] = ""
        self.assertEqual(list(self.results("a/tool")), ["x/renamed"])
        self.assertEqual(self.world.asked, ["a/tool"])

    def test_a_commit_of_the_second_the_project_came_to_github_was_there(self):
        then = gitdata.epoch(CREATED)
        self.world.add("a/tool", content(60), CREATED, commits={"before": then - 9, "then": then, "after": then + 9})
        self.check("a/tool")
        self.assertEqual(self.world.asked, ["then", "before"])

    def test_a_repository_that_both_searches_find_is_compared_once(self):
        history = {"a/tool": gitdata.epoch(CREATED), "X/tool": gitdata.epoch(LATER)}
        self.world.add("X/tool", content(60), commits=history)
        code, text = self.check("a/tool")
        self.assertIn("Repositories looked at: 1\n", text)
        self.assertEqual(text.count("\n  X/tool\n"), 1)

    def linked(self, today=None, readme=FIRST, **snapshot):
        files = (today or content(60, "rewritten", "lib")) | {"README.md": readme}
        self.world.add("real/gadget", files, OLD, 90, **snapshot)
        self.world.repos["real/gadget"][0]["description"] = ""
        text = {"README.md": OWN + "\n\nPorted from https://github.com/real/gadget"}
        self.world.add("a/gadget-windows", content(60) | text, CREATED, stars=0)
        return self.world.repos["a/gadget-windows"][2].files, self.world.repos["real/gadget"][2]

    def test_a_few_files_in_the_history_of_the_linked_project_are_not_enough(self):
        taken, older = self.linked()
        older.blobs.update(dict.fromkeys(sorted(taken.values())[:2], 1))
        self.assertIn("None of them resembles it.", self.check("a/gadget-windows")[1])
        older.blobs.update(dict.fromkeys(taken.values(), 1))
        self.assertEqual(self.results("a/gadget-windows")["real/gadget"]["kind"], "order_unclear")

    def test_other_fingerprints_in_the_linked_project_leave_its_paths(self):
        taken, older = self.linked(object_format="sha256")
        older.past_paths = sorted(path for path in taken if path.startswith("src/"))
        text = self.check("a/gadget-windows")[1]
        self.assertIn("    its history holds 60 paths of the checked project\n", text)
        self.assertNotIn("None", text)
        back = self.results("a/gadget-windows")["real/gadget"]["project_in_history"]
        self.assertEqual(back, {"files": None, "paths": 60})

    def test_what_could_not_be_judged_stays_so(self):
        # A namesake that says the same about itself, but its fingerprints cannot be compared.
        today = content(60, "rewritten", "lib") | {"README.md": FIRST}
        self.world.add("real/gadget", today, OLD, 90, object_format="sha256")
        text = {"README.md": OWN + "\n\nPorted from https://github.com/real/gadget"}
        self.world.add("a/gadget", content(60) | text, CREATED, stars=0)
        taken = self.world.repos["a/gadget"][2].files
        self.world.repos["real/gadget"][2].past_paths = sorted(path for path in taken if path.startswith("src/"))
        result = self.results("a/gadget")["real/gadget"]
        self.assertEqual((result["kind"], result["reason"]), ("unclear", "file fingerprints use different formats"))
        self.assertNotIn("project_in_history", result)

    def test_only_a_linked_project_is_compared_the_other_way(self):
        # A namesake is always read. The project's files are in its history, but no link leads to it.
        self.world.add("z/tool", content(60, "other", "lib") | {"README.md": OWN}, LATER, stars=0)
        self.world.repos["z/tool"][0]["description"] = ""
        mine = self.world.repos["a/tool"][2].files
        self.world.repos["z/tool"][2].blobs.update(dict.fromkeys(mine.values(), 1))
        self.assertIn("None of them resembles it.", self.check("a/tool")[1])
        self.assertIn("z/tool", self.world.limits)  # it was read, so the files could have decided
        result = json.loads(self.check("a/tool", "--json")[1])
        self.assertEqual([r for r in result["results"] if "project_in_history" in r], [])
