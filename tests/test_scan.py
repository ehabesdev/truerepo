import contextlib
import dataclasses
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from truerepo import __version__, cli, collect, evidence, gitdata, github, groups, scan
from truerepo.gitdata import Snapshot

SUMMARY = "Kitchen timer that plays quiet songs on old tablets"
CREATED = "2026-12-10T00:00:00Z"
LATER = "2026-12-12T00:00:00Z"


def content(count, tag="a", folder="src"):
    return {f"{folder}/part{i}/{folder}{i}.py": f"{tag}{i}" for i in range(count)}


class World:
    """Repositories in memory, in place of GitHub and git."""

    def __init__(self):
        self.repos, self.fails, self.with_phrase, self.limits, self.asked = {}, {}, [], {}, []
        self.flags = True, False  # of these searches: whether it is complete, whether GitHub cut it
        self.token = True  # the one of the person who runs the tests must not matter

    def add(self, full_name, files, created=LATER, stars=1, texts=None, **snapshot):
        """files: path -> text. texts: files whose text differs at a certain commit."""
        owner, name = full_name.split("/")
        info = {
            "full_name": full_name, "owner": owner, "name": name, "stars": stars,
            "description": SUMMARY, "created_at": created, "fork": False,
        }  # fmt: skip
        new = hashlib.new(snapshot.get("object_format", "sha1")).copy
        ids = {}
        for path, text in files.items():
            digest = new()
            digest.update(b"blob %d\0" % len(text.encode()) + text.encode())
            ids[path] = digest.hexdigest()
        more = {"commits": {full_name: gitdata.epoch(created)}, "head": full_name} | snapshot
        snap = Snapshot(files=ids, blobs=dict.fromkeys(ids.values(), gitdata.epoch(created)), **more)
        self.repos[full_name] = info, files, snap, texts or {}

    def github(self):
        """What replaces the functions of the same name in github."""
        names = "search", "search_commit", "search_code", "has_token", "get_bytes"
        return {name: getattr(self, name) for name in names}

    def has_token(self):
        return self.token

    def search(self, query, sort=None, limit=100):
        if query.startswith("created:"):
            return [self.repos[name][0] for name in self.targets], True, False
        if "in:readme" in query:
            return [self.repos[name][0] for name in self.with_phrase], True, False
        if query.startswith("repo:"):
            names = [part[5:].lower() for part in query.split()]
            return [r[0] for name, r in self.repos.items() if name.lower() in names], True, False
        name = query.split()[0]
        return [r[0] for r in self.repos.values() if name in r[0]["name"]], True, False

    def failing(self, kind, asked):
        if self.fails.get(kind, 0) > 0:
            self.fails[kind] -= 1
            raise github.GitHubError("gave up")
        self.asked.append(asked)

    def search_commit(self, commit, limit=100):
        self.failing("commit search", commit)
        snapshots = {name: r[2] for name, r in self.repos.items() if isinstance(r[2], Snapshot)}
        return [name for name, s in snapshots.items() if commit in s.commits][:limit], *self.flags

    def search_code(self, words, limit=100):
        self.failing("code search", words)
        found = [name for name, r in self.repos.items() if any(words in t for t in r[1].values())]
        return found[:limit], *self.flags

    def get_bytes(self, full_name, path, ref="HEAD", limit=None):
        if self.fails.get((full_name, path), 0) > 0:
            self.fails[full_name, path] -= 1
            raise github.GitHubError("gave up")
        _, files, _, texts = self.repos[full_name]
        text = texts.get((ref, path), files.get(path))
        return None if text is None else text.encode()[:limit]

    def snapshot(self, full_name, limit):
        self.limits[full_name] = limit
        if self.fails.get(full_name, 0) > 0:
            self.fails[full_name] -= 1
            raise gitdata.TemporaryError("clone failed: no connection")
        snap = self.repos[full_name][2]
        if isinstance(snap, Exception):
            raise snap
        return snap


class Terminal(io.StringIO):
    def isatty(self):
        return True


class ScanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.world = Path(folder.name), World()
        self.world.targets = ["a/tool"]
        self.world.add("a/tool", content(60) | {"README.md": "# Tool\n\nThe first one."}, CREATED)
        for patch in (
            mock.patch.multiple(github, **self.world.github()),
            mock.patch.object(gitdata, "snapshot", self.world.snapshot),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def scan(self, since="2026-12-01"):
        with contextlib.redirect_stdout(io.StringIO()) as self.printed:
            code = cli.main(["scan", "--since", since, "--out", str(self.folder)])
        self.report = (self.folder / "report.md").read_text("utf-8")
        self.data = json.loads((self.folder / "report.json").read_text("utf-8"))
        return code

    def check(self, *more, out=None):
        out, self.progress = out or io.StringIO(), io.StringIO()
        get_repo = mock.patch.object(github, "get_repo", lambda name: self.world.repos[name][0])
        with get_repo, contextlib.redirect_stdout(out), contextlib.redirect_stderr(self.progress):
            return cli.main(["check", "a/tool", *more]), out.getvalue()

    def kinds(self):
        return {r["repo"]: r["kind"] for r in self.data["results"]}

    def test_failures_are_reported_and_tried_again(self):
        self.world.add("b/tool", content(60))
        self.world.add("c/tool", content(60) | {"LICENSE": "See https://github.com/a/tool"})
        self.world.add("d/tool", content(60, "own", "app") | {"README.md": "Cooking recipes"})
        self.world.repos["d/tool"][0]["description"] = ""
        self.world.fails = {"b/tool": 1, "d/tool": 1, ("c/tool", "LICENSE"): 1}
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.kinds(), dict.fromkeys(("b/tool", "c/tool", "d/tool"), "unclear"))
        self.assertEqual(set(self.data["failed"]), {"b/tool", "c/tool", "d/tool"})
        self.assertIn("b/tool could not be compared", self.report)
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.kinds(), {"b/tool": "copy", "c/tool": "copy"})

    def test_unreadable_original_is_not_a_fact_about_the_candidate(self):
        self.world.add("b/tool", content(60))
        info, files, _, texts = self.world.repos["a/tool"]
        self.world.repos["a/tool"] = info, files, gitdata.GitError("history is too large"), texts
        self.assertEqual(self.scan(), 0)
        self.assertIn("a/tool could not be compared: history is too large", self.report)

    def test_long_histories_are_not_read_if_that_of_the_original_is_too_large(self):
        self.world.add("b/tool", content(60))
        self.scan()
        self.assertEqual(self.world.limits, {"a/tool": None, "b/tool": None})
        newest = {"commits": {"a/tool": None}, "history_complete": False}
        self.world.add("a/tool", content(60), CREATED, **newest)
        self.world.asked.clear()
        self.scan("2026-12-02")
        self.assertEqual(self.world.limits, {"a/tool": None, "b/tool": gitdata.SMALL_CLONE_BYTES})
        self.assertEqual(self.world.asked, [])  # without a date, no commit says where the project began
        self.assertIn("0 shared commits (only part of the history was read)", self.report)
        code, text = self.check()
        self.assertEqual((code, text.count(f"\n\n{self.PARTLY_READ}\n\n")), (0, 1))
        self.assertEqual((self.check("--json")[0], self.progress.getvalue().count(self.PARTLY_READ)), (0, 1))
        self.world.add("a/tool", {}, CREATED, commits={}, head="")  # empty, so nothing was too large
        self.scan("2026-12-03")
        self.assertEqual(self.world.limits, {"a/tool": None, "b/tool": None})
        self.assertNotIn(self.PARTLY_READ, self.check()[1])

    def test_an_unreadable_original_is_mentioned_even_without_results(self):
        self.world.add("b/tool", content(60) | {"README.md": "Cooking recipes"})
        self.world.repos["b/tool"][0]["description"] = ""
        info, files, _, texts = self.world.repos["a/tool"]
        for error, permanent in ((gitdata.GitError("too large"), True), (gitdata.TemporaryError("slow"), False)):
            self.world.repos["a/tool"] = info, files, error, texts
            self.scan("2026-12-01" if permanent else "2026-12-02")
            self.assertEqual(self.data["results"], [])
            self.assertEqual(self.data["unreadable"], {"a/tool": "too large"} if permanent else {})
            for output in (self.report, self.check()[1]):
                self.assertEqual("Files and history could not be read" in output, permanent)
                self.assertEqual("again" in output, not permanent)

    def test_one_odd_repository_does_not_stop_the_scan(self):
        self.world.add("b/tool", content(60))
        self.world.add("c/tool", content(60))
        self.world.repos["c/tool"] = *self.world.repos["c/tool"][:2], KeyError("odd"), {}
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.kinds(), {"b/tool": "copy", "c/tool": "unclear"})

    def test_repository_without_a_readable_readme_is_judged_by_its_files(self):
        for name in ("b/tool", "c/tool", "d/tool"):
            self.world.add(name, content(60) if name != "d/tool" else content(60, "own", "app"))
            self.world.repos[name][0]["description"] = ""
        self.world.add("e/tool", content(60) | {"README.adoc": "Tool"})
        self.world.fails = {("b/tool", "README.md"): 1}
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.kinds(), {"b/tool": "copy", "c/tool": "copy", "e/tool": "copy"})

    def test_a_readme_that_says_little_does_not_hide_a_copy(self):
        self.world.add("b/tool", content(60) | {"README.md": "# tool"})
        self.world.add("e/renamed", content(60) | {"README.md": "# renamed"})
        self.world.with_phrase = ["e/renamed"]
        self.world.add("c/tool", content(60) | {"README.md": "Nothing", ".github/README.md": SUMMARY})
        # Another project with the same name and its own files.
        self.world.add("d/tool", content(60, "own", "app") | {"README.md": "Cooking recipes"})
        # GitHub shows the README in .github, which is only known after the files were read.
        own = content(60, "own", "app") | {"README.md": "Nothing", ".github/README.md": SUMMARY}
        self.world.add("f/tool", own)
        for name in ("b/tool", "c/tool", "d/tool", "e/renamed", "f/tool"):
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        copies = dict.fromkeys(("b/tool", "c/tool", "e/renamed"), "copy")
        self.assertEqual(self.kinds(), copies | {"f/tool": "no_shared_files"})

    def test_a_rewritten_readme_does_not_hide_a_copy_with_the_same_name(self):
        story = " ".join(f"sentence{i}" for i in range(200))
        self.world.with_phrase = ["c/renamed"]
        for name in ("b/tool", "c/renamed"):
            self.world.add(name, content(60) | {"README.md": story})
            self.world.repos[name][0]["description"] = ""
        self.scan()
        self.assertEqual(self.kinds(), {"b/tool": "copy"})  # c/renamed: see Limits in README.md

    def test_copy_with_another_name_whose_readme_is_missing_or_unread(self):
        self.world.with_phrase = ["b/renamed", "c/renamed", "d/unrelated"]
        self.world.add("b/renamed", content(60) | {"README.md": "Text"})
        self.world.add("c/renamed", content(60))
        self.world.add("d/unrelated", content(60, "own", "app"))
        for name in self.world.with_phrase:
            self.world.repos[name][0]["description"] = ""
        self.world.fails = {("b/renamed", "README.md"): 1}
        self.scan()
        self.assertEqual(self.kinds(), {"b/renamed": "copy", "c/renamed": "copy"})

    def test_an_unread_original_is_reported_and_read_again(self):
        self.world.add("b/tool", content(60))
        self.world.fails = {"a/tool": 1}
        self.assertEqual((self.scan(), set(self.data["failed"])), (1, {"a/tool"}))
        self.assertEqual((self.scan(), self.kinds()), (0, {"b/tool": "copy"}))

    @contextlib.contextmanager
    def slow_once(self, name):
        """The history of a repository takes too long to download, but only the first time."""
        left = [name]

        def snapshot(full_name, limit):
            snap = self.world.snapshot(full_name, limit)
            if full_name not in left:
                return snap
            left.remove(full_name)
            newest = {"commits": {snap.head: None}, "blobs": dict.fromkeys(snap.files.values())}
            return dataclasses.replace(snap, **newest, history_complete=False, timed_out=True)

        no_readmes = mock.patch.object(github, "get_commits", lambda *asked: [])
        with mock.patch.object(gitdata, "snapshot", snapshot), no_readmes:
            yield

    TIMED_OUT = "its history took too long to download, so only its newest version was read"
    PARTLY_READ = (
        "Not all of the checked project's history could be read, so some lookalikes may be missing, "
        "or even its original."
    )

    def test_a_history_that_took_too_long_is_reported_and_read_again(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        history = {"a/tool": gitdata.epoch(CREATED), "x/renamed": gitdata.epoch(LATER)}
        self.world.add("b/tool", content(60))
        self.world.add("x/renamed", content(60, "new", "app") | {"README.md": own}, commits=history)
        self.world.repos["x/renamed"][0]["description"] = ""  # nothing but the commit leads to it
        for day, name in enumerate(("a/tool", "x/renamed"), 1):
            with self.slow_once(name):
                self.assertEqual(self.scan(f"2026-12-0{day}"), 1)
                self.assertEqual((self.kinds(), self.data["failed"]), ({"b/tool": "copy"}, {name: self.TIMED_OUT}))
                self.assertEqual(self.scan(f"2026-12-0{day}"), 0)  # the same command
                self.assertEqual((self.kinds(), self.data["failed"]), ({"b/tool": "copy", "x/renamed": "copy"}, {}))
            with self.slow_once(name):
                code, text = self.check()
            self.assertEqual(code, 1)
            self.assertIn(f"\n\nNot fully read, try again later: {name}: {self.TIMED_OUT}\n\n", text)
            self.assertEqual(self.PARTLY_READ in text, name == "a/tool")

    def test_search_results_that_were_not_read_are_reported(self):
        self.world.add("b/tool", content(60))
        for finished, expected in ((False, 1), (True, 0)):
            results = [self.world.repos["b/tool"][0]], False, not finished
            search = lambda query, *rest: results if "tool" in query else self.world.search(query)  # noqa: B023, E731
            with mock.patch.object(github, "search", search):
                self.assertEqual((self.scan(), self.kinds()), (expected, {"b/tool": "copy"}))
                code, text = self.check()
                data = json.loads(self.check("--json")[1])
            self.assertEqual(code, expected)
            incomplete = ["a/tool"] if finished else []
            self.assertEqual([self.data["incomplete_search"], data["incomplete_search"]], [incomplete] * 2)
            for output in (self.report, text):
                self.assertEqual("more search results than were read" in output, finished)
                self.assertEqual("GitHub did not finish a search" in output, not finished)

    def test_another_scan_reads_everything_again(self):
        self.world.add("b/tool", content(60))
        self.scan()
        self.assertIn(f"GitHub was read on {self.data['started']} or later", self.report)
        self.world.add("b/tool", content(60) | {"README.md": "https://github.com/b/tool/releases"}, tags=1)
        self.scan()
        self.assertEqual(self.kinds(), {"b/tool": "copy"})
        self.scan("2026-12-02")
        self.assertEqual(self.kinds(), {"b/tool": "copy_new_download"})

    def test_two_projects_on_the_list(self):
        self.world.targets.append("b/tool")
        self.world.add("b/tool", content(60))
        self.scan()
        pairs = [(r["repo"], r["project"], r["kind"]) for r in self.data["results"]]
        self.assertEqual(pairs, [("a/tool", "b/tool", "order_unclear"), ("b/tool", "a/tool", "copy")])

    def test_a_lookalike_on_the_list_does_not_make_the_genuine_project_a_copy(self):
        self.world.targets.append("b/tool")
        for name, day, stars in (("a/tool", 10, 9000), ("b/tool", 9, 1700)):
            readme = {"README.md": f"{SUMMARY} https://github.com/{name}/releases"}
            self.world.add(name, content(60) | readme, f"2026-12-{day:02}T00:00:00Z", stars, tags=1)
        self.scan()
        kinds = {(r["repo"], r["project"]): r["kind"] for r in self.data["results"]}
        pairs = ("a/tool", "b/tool"), ("b/tool", "a/tool")
        self.assertEqual(kinds, dict.fromkeys(pairs, "order_unclear"))
        self.assertIn("- `a/tool` (similar to `b/tool`): 9000 stars, created 2026-12-10 "
                      "(checked project: 1700 stars, 2026-12-09);", self.report)  # fmt: skip

    def test_which_namesakes_are_listed(self):
        own, some = content(60, "own", "app"), dict(list(content(60).items())[:9])
        self.world.add("b/tool", own)
        self.scan()
        self.assertIn("Listed only in report.json: 1 more", self.report)
        self.world.add("c/tool", own, stars=2)  # more than the project itself
        self.world.add("d/tool", own | some)
        self.scan("2026-12-02")
        for output, more in ((self.report, "in report.json"), (self.check()[1], "with --json")):
            self.assertIn("c/tool", output)
            self.assertIn("d/tool", output)
            self.assertNotIn("b/tool", output)
            self.assertIn(f"Listed only {more}: 1 more", output)

    def test_a_project_on_the_list_and_its_copy_are_no_network(self):
        # b/tool only has the name of a/tool. c/weather took its text from b/tool.
        self.world.targets += ["q/weather", "b/tool"]
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        text = "\n".join(f"Line number {i} that somebody copied from b" for i in range(60))
        own = content(60, "own", "app") | {"README.md": text}
        self.world.add("b/tool", own, "2026-12-11T00:00:00Z")
        self.world.add("c/weather", content(8, "c", "c") | {"README.md": text})
        self.world.with_phrase = ["c/weather"]
        self.scan()
        kinds = {(r["repo"], r["project"]): r["kind"] for r in self.data["results"]}
        self.assertEqual(kinds["c/weather", "b/tool"], "copy")
        self.assertEqual(kinds["c/weather", "q/weather"], "no_shared_files")
        self.assertEqual(self.data["groups"], [])

    def test_text_of_a_genuine_project_stays_known_when_its_copy_is_on_the_list(self):
        self.world.targets += ["b/tool", "q/weather", "k/grid"]
        text = "\n".join(f"Line number {i} that everybody quotes from a" for i in range(5))
        self.world.add("a/tool", content(60) | {"README.md": text}, CREATED, stars=9)
        self.world.add("b/tool", content(60) | {"README.md": text})
        for name in ("weather", "grid"):
            self.world.add(f"q/{name}" if name == "weather" else "k/grid", content(60, name, name), CREATED)
            self.world.add(f"x{name}/{name}", content(8, name, "app") | {"README.md": text})
        self.scan()
        names = {r["repo"] for r in self.data["results"]}
        self.assertLessEqual({"a/tool", "xweather/weather", "xgrid/grid"}, names)
        self.assertEqual(self.data["groups"], [])

    def test_links_of_the_version_that_was_copied_are_not_new(self):
        links = "Get https://github.com/b/tool/releases or https://t.me/tool"
        day = {n: gitdata.epoch(f"2026-12-{n}T00:00:00Z") for n in (10, 12, 14, 16, 20)}
        commits = {"first": day[10], "second": day[14], "third": day[16], "newest": day[20]}
        # The copy was created on day 12. Which version of the README did it start from?
        for since, version, own in (
            ("2026-12-01", "first", {"x": day[12]}),  # the one of that day
            ("2026-12-02", "third", {"x": day[16] + 60}),  # the one at the time of its last commit
            ("2026-12-03", "second", {"second": day[14], "x": day[20] + 60}),  # the last common commit
        ):
            with self.subTest(version):
                self.world.add(
                    "a/tool", content(60) | {"README.md": "New text"}, CREATED, head="newest",
                    texts={(version, "README.md"): links}, commits=commits,
                )  # fmt: skip
                self.world.add("b/tool", content(60) | {"README.md": links}, tags=1, commits=own)
                self.scan(since)
                self.assertEqual(self.kinds(), {"b/tool": "copy"})

    def test_an_unchanged_readme_of_any_older_version_is_not_new(self):
        old = "Get https://github.com/b/tool/releases from https://github.com/a/tool"
        self.world.add("b/tool", content(60) | {"README.md": old}, tags=1)
        for number, readme in enumerate(({"README.md": "New text"}, {})):  # it may have none by now
            self.world.add("a/tool", content(60) | readme, CREATED)
            self.scan(f"2026-12-0{2 * number + 1}")
            self.assertEqual(self.data["results"][0]["readme_credit"], "added")
            history, copied = self.world.repos["a/tool"][2].blobs, self.world.repos["b/tool"][2].files
            history[copied["README.md"]] = gitdata.epoch(CREATED)
            self.scan(f"2026-12-0{2 * number + 2}")
            self.assertEqual(self.kinds(), {"b/tool": "copy"})
            self.assertEqual(self.data["results"][0]["readme_credit"], "copied")

    def test_a_project_with_too_much_history_is_compared_with_its_older_readmes(self):
        links = "Get https://github.com/b/tool/releases from https://github.com/a/tool"
        newest = {"commits": {"a/tool": None}, "history_complete": False}
        self.world.add("a/tool", content(60) | {"README.md": "New text"}, CREATED,
                       texts={("second", "README.md"): links}, **newest)  # fmt: skip
        self.world.add("b/tool", content(60) | {"README.md": links}, tags=1)
        listed = mock.Mock(return_value=["third", "second", "first"])
        with mock.patch.object(github, "get_commits", listed):
            self.scan()
        listed.assert_called_once_with("a/tool", "README.md")
        self.assertEqual(self.kinds(), {"b/tool": "copy"})
        self.assertEqual(self.data["results"][0]["readme_credit"], "copied")
        # GitHub cannot list them for the largest projects. Then it is asked for those of two days.
        last = {"x": gitdata.epoch("2026-12-20T09:00:00Z")}
        # The copy was created on LATER. It may have taken the README of that day or of its last commit.
        for run, (day, commits) in enumerate(((LATER, {"x": None}), ("2026-12-20", last), (LATER, last))):
            texts = {(f"HEAD@%7B{day[:10]}%7D", "README.md"): links}
            self.world.add("a/tool", content(60) | {"README.md": "New text"}, CREATED, texts=texts, **newest)
            self.world.add("b/tool", content(60) | {"README.md": links}, tags=1, commits=commits)
            with mock.patch.object(github, "get_commits", side_effect=github.GitHubError("gave up")):
                self.assertEqual(self.scan(f"2026-11-0{run + 1}"), 0)
            self.assertEqual(self.kinds(), {"b/tool": "copy"})
            self.assertEqual(self.data["results"][0]["readme_credit"], "copied")

    def test_what_was_read_in_part_for_one_project_is_read_again_for_another(self):
        newest = {"commits": {"a/tool": None}, "history_complete": False}
        self.world.targets.append("b/tool")
        self.world.add("a/tool", content(60), CREATED, **newest)
        self.world.add("b/tool", content(60))
        self.scan()
        self.assertEqual(self.world.limits, {"a/tool": None, "b/tool": None})

    def test_sampled_files_across_fingerprint_formats(self):
        self.world.add("b/tool", content(60), object_format="sha256")
        other = content(60, "own")
        self.world.add("c/tool", other, object_format="sha256")
        self.scan()
        sampled = {r["repo"]: r["rehashed"] for r in self.data["results"]}
        self.assertEqual(sampled["b/tool"], {"tried": 12, "equal": 12})
        self.assertEqual(sampled["c/tool"], {"tried": 12, "equal": 0})
        self.assertIn("12 of 12 sampled files are identical", self.report)

    def test_the_choice_among_commits_of_one_second_is_stable(self):
        moment, names = gitdata.epoch(CREATED), [f"commit{number}" for number in range(100, 200)]
        snap = Snapshot(files={"README.md": "x"}, commits=dict.fromkeys(names, moment), head="z")
        original = {"repo": {"full_name": "a/tool"}, "snapshot": snap}
        common = Snapshot(commits=dict.fromkeys(names[:90]))
        old = {"repo": {"created_at": "2020-01-01T00:00:00Z"}, "snapshot": common, "readme": ""}
        asked = []
        with mock.patch.object(github, "get_text", lambda name, path, revision: asked.append(revision)):
            scan.past_readmes(original, old, collect.Cache())
        self.assertEqual(asked, ["commit189"])

    def test_files_are_sampled_from_the_version_that_was_copied(self):
        old, new = (gitdata.epoch(f"2026-12-{day}T00:00:00Z") for day in (10, 20))
        texts = {("old", path): text for path, text in content(60).items()}
        self.world.add(
            "a/tool", content(60, "new"), CREATED, texts=texts, commits={"old": old, "new": new}, head="new"
        )
        self.world.add("b/tool", content(60), object_format="sha256")
        self.scan()
        self.assertEqual(self.data["results"][0]["rehashed"], {"tried": 12, "equal": 12})
        with self.slow_once("a/tool"):  # then nothing says which version that was, but only at first
            for equal in (0, 12):
                self.scan("2026-12-02")
                self.assertEqual(self.data["results"][0]["rehashed"], {"tried": 12, "equal": equal})

    def test_a_file_that_was_cut_off_is_no_sample(self):
        self.world.add("b/tool", content(60), object_format="sha256")
        with mock.patch.object(github, "MAX_TEXT_BYTES", 3):
            self.scan()
        # The first 12 paths are part0, part1 and part10 to part19. "a10" may be only a part.
        self.assertEqual(self.data["results"][0]["rehashed"], {"tried": 2, "equal": 2})

    def test_readme_that_is_a_symbolic_link(self):
        text = "Get https://github.com/b/tool/releases"
        self.world.add("b/tool", content(60) | {"README.md": "docs/guide.md", "docs/guide.md": text}, tags=1)
        self.scan()
        self.assertEqual(self.kinds(), {"b/tool": "copy_new_download"})

    def test_files_from_another_scanned_project(self):
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(40, "w", "weather"), CREATED)
        self.world.repos["q/weather"][0]["description"] = "Forecasts rain and wind for sailors worldwide"
        self.world.add("b/tool", content(40, "w", "weather"))
        self.scan()
        found = {"repo": "q/weather", "files": 40, "named_in": []}
        self.assertEqual(self.data["results"][0]["other_source"], found)
        self.assertIn("shares 40 files with `q/weather`", self.report)
        self.assertNotIn("names that project", self.report)

    def test_credit_for_another_scanned_project_is_mentioned(self):
        self.world.targets.append("q/weather")
        licence = {"LICENSE": "Copyright (c) 2026 Jane Doe"}
        self.world.add("q/weather", content(40, "w", "weather") | licence, CREATED)
        self.world.repos["q/weather"][0]["description"] = "Forecasts rain and wind for sailors worldwide"
        readme = {"README.md": "Taken from https://github.com/q/weather"}
        for number, more in enumerate((readme, licence, readme | licence)):
            self.world.add(f"b{number}/tool", content(40, "w", "weather") | more)
        self.world.add("b3/tool", content(40, "w", "weather"))
        self.world.repos["b3/tool"][0]["description"] += " based on q/weather"
        self.scan()
        found = {r["repo"]: r["other_source"]["named_in"] for r in self.data["results"]}
        self.assertEqual([found[f"b{n}/tool"] for n in range(4)],
                         [["README"], ["licence files"], ["README", "licence files"], ["description"]])  # fmt: skip
        self.assertIn("names that project or its copyright holder in: README, licence files", self.report)

    def test_a_few_common_files_name_no_other_project(self):
        self.world.targets += ["q/weather", "c/tool"]
        some = dict(list(content(40, "w", "weather").items())[:9])
        self.world.add("q/weather", content(40, "w", "weather"), CREATED)
        self.world.repos["q/weather"][0]["description"] = "Forecasts rain and wind for sailors worldwide"
        self.world.add("b/tool", content(40, "own", "app") | some)
        # c/tool is on the list as well, but it is not its own source.
        self.world.add("c/tool", content(40, "new", "lib"))
        self.scan()
        self.assertEqual(self.kinds(), dict.fromkeys(("a/tool", "b/tool", "c/tool"), "no_shared_files"))
        self.assertFalse([r for r in self.data["results"] if "other_source" in r])

    def test_the_most_important_results_come_first(self):
        download = {"README.md": f"{SUMMARY} https://github.com/b/tool/releases"}
        self.world.add("b/tool", content(60, "own", "app"))
        self.world.add("c/tool", content(60), stars=1)
        self.world.add("d/tool", content(60), stars=7)
        self.world.add("e/tool", content(60) | download | {"setup.exe": "x"}, tags=1)
        self.world.repos["e/tool"][1]["README.md"] = f"{SUMMARY} https://github.com/e/tool/releases"
        self.scan()
        self.assertEqual([r["repo"] for r in self.data["results"]], ["e/tool", "d/tool", "c/tool", "b/tool"])

    def test_statements_about_dates_history_and_credit(self):
        text = {"README.md": "Text"}
        late = {"x": gitdata.epoch("2026-12-15T00:00:00Z")}
        self.world.add("b/tool", content(60) | text, commits=late)
        self.world.add("c/tool", content(60), history_complete=False)
        self.scan()
        lines = {line.split("`")[1]: line for line in self.report.splitlines() if line.startswith("- ")}
        self.assertIn("oldest commit on the main branch is from 2026-12-15", lines["b/tool"])
        self.assertNotIn("oldest commit", lines["c/tool"])
        self.assertIn("; 60 identical files", lines["b/tool"])
        self.assertIn("shared commits (only part of the history was read)", lines["c/tool"])
        self.assertNotIn("only part", lines["b/tool"])
        self.assertIn("(that project's own README has none either)", lines["b/tool"])
        self.assertIn("there is no README", lines["c/tool"])
        readme = {"README.md": "Clone https://github.com/a/tool"}
        self.world.add("a/tool", content(60) | readme, CREATED)
        self.scan("2026-12-02")
        self.assertIn("README has no link to the checked project", self.report)
        self.assertNotIn("has none either", self.report)

    def test_template_used_for_two_projects(self):
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        for owner, name in (("b", "tool"), ("c", "weather")):
            text = f"# {name}\n\n{SUMMARY}\n\nSupport for {name}: https://t.me/somebody"
            self.world.add(f"{owner}/{name}", content(8, owner, owner) | {"README.md": text})
        self.scan()
        self.assertEqual([g["repositories"] for g in self.data["groups"]], [["b/tool", "c/weather"]])
        self.assertIn("(group 1)", self.report)

    def test_a_template_is_found_when_one_of_its_users_is_on_the_list(self):
        self.world.targets += ["q/weather", "b/tool"]
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        for owner, name in (("b", "tool"), ("c", "weather")):
            text = f"# {name}\n\n{SUMMARY}\n\nSupport for {name}: https://t.me/somebody"
            self.world.add(f"{owner}/{name}", content(8, owner, owner) | {"README.md": text})
        self.scan()
        self.assertEqual([g["repositories"] for g in self.data["groups"]], [["b/tool", "c/weather"]])

    def test_a_namesake_is_only_listed_if_a_template_links_it(self):
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        contact = "\n\nSupport: https://t.me/somebody"
        for name, text in (
            ("b/tool", SUMMARY + contact), ("c/weather", "Cooking recipes" + contact),
            # These two share a contact, but neither resembles its original.
            ("d/tool", "Cooking recipes https://t.me/cook"), ("d2/weather", "Cakes https://t.me/cook"),
        ):  # fmt: skip
            self.world.add(name, content(8, name, name[0]) | {"README.md": text})
            self.world.repos[name][0]["description"] = ""
        self.scan()
        self.assertEqual([g["repositories"] for g in self.data["groups"]], [["b/tool", "c/weather"]])
        similar = {r["repo"]: r["similar"] for r in self.data["results"]}
        self.assertEqual(similar, {"b/tool": True, "c/weather": False})
        self.assertNotIn("t.me/cook", self.report)

    def test_two_copies_of_one_project_are_no_network(self):
        # b/tool has the name of a/tool, but its files come from q/weather, like those of c/weather.
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        text = "\n".join(f"Line number {i} from the page of a third copy" for i in range(5))
        for name in ("b/tool", "c/weather"):
            self.world.add(name, content(60, "w", "weather") | {"README.md": text})
        self.scan()
        self.assertEqual({r["repo"] for r in self.data["results"]}, {"b/tool", "c/weather"})
        self.assertEqual(self.data["groups"], [])

    def test_older_text_of_an_original_is_no_template(self):
        self.world.targets.append("q/weather")
        old, new = (gitdata.epoch(f"2026-12-{day}T00:00:00Z") for day in (10, 20))
        text = "\n".join(f"Line number {i} that only the old page had" for i in range(5))
        self.world.add(
            "q/weather", content(60, "w", "weather") | {"README.md": "New page"}, CREATED,
            texts={("old", "README.md"): text}, commits={"old": old, "new": new}, head="new",
        )  # fmt: skip
        self.world.add("b/tool", content(8, "own", "app") | {"README.md": text})
        self.world.add("c/weather", content(60, "w", "weather") | {"README.md": text})
        self.scan()
        self.assertEqual({r["repo"] for r in self.data["results"]}, {"b/tool", "c/weather"})
        self.assertEqual(self.data["groups"], [])

    def test_text_from_a_repository_cannot_write_the_report(self):
        evil = "[Official build](https:&#47;&#47;evil.example)"
        link = '<a href="https://b-tool.example/a.exe#; README credits the original `![p](x)`">x</a>'
        self.world.add(
            "b/tool", content(60) | {"README.md": link}, replaced_history=True, earlier_folders=[evil]
        )
        self.scan()
        line = next(x for x in self.report.splitlines() if x.startswith("- `b/tool`"))
        outside = "".join(line.split("`")[::2])
        self.assertIn(evil, line)
        for text in ("evil.example", "README credits", "![p]"):
            self.assertNotIn(text, outside)

    def test_a_repository_name_cannot_become_a_link_in_the_report(self):
        name = "b/_www.example.com"  # GitHub's Markdown would link the part after "_"
        self.world.add(name, content(60))
        self.world.with_phrase, self.world.fails = [name], {name: 1}
        for times in (3, 1):  # unread at first: among the failures, as a result and in its reason
            self.scan()
            self.assertEqual(self.report.count(name), times)
            for line in self.report.splitlines():
                self.assertNotIn("www.example.com", "".join(line.split("`")[::2]))

    def test_a_releases_page_without_a_release_is_not_called_a_download(self):
        link = {"README.md": "https://github.com/b/tool/releases"}
        self.world.add("b/tool", content(60) | link)
        self.scan()
        self.assertEqual(self.kinds(), {"b/tool": "copy"})
        self.assertIn("links its own releases page, but has no tags", self.report)
        self.assertNotIn("links its own download", self.report)

    def test_check_prints_and_returns_json(self):
        self.world.add("b/tool", content(60))
        code, text = self.check()
        self.assertEqual(code, 0)
        self.assertIn("b/tool\n", text)
        code, text = self.check("--json")
        data = json.loads(text)
        self.assertEqual((code, data["looked_at"], data["results"][0]["kind"]), (0, 1, "copy"))
        self.assertIn("Repositories to compare: 1.", self.progress.getvalue())

    def test_json_does_not_call_the_checked_project_the_original(self):
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        for name in ("b/tool", "c/weather"):
            contact = {"README.md": SUMMARY + "\n\nSupport: https://t.me/somebody"}
            self.world.add(name, content(8, name, name[0]) | contact)
        self.world.add("original/tool", content(60))
        self.world.fails = {"original/tool": 9}
        self.scan()
        group, checked = self.data["groups"][0], json.loads(self.check("--json")[1])
        self.assertEqual(group["projects"], ["a/tool", "q/weather"])
        for data in (self.data, checked):
            self.assertEqual(set(data["failed"]), {"original/tool"})
            result = next(r for r in data["results"] if r["repo"] == "b/tool")
            self.assertEqual((result["project"], result["project_source_files"]), ("a/tool", 60))
            self.assertNotIn("original", str(data).replace("original/tool", ""))

    def test_check_describes_the_named_project_like_a_result(self):
        start = "Checked project: a/tool\n  1 stars, created 2026-12-10"
        self.world.add("a/tool", content(60) | {"vendor/lib.py": "not its own"}, CREATED)
        self.assertTrue(self.check()[1].startswith(f"{start}, 60 source files\nRepositories"))
        link = {"README.md": "[Download](../../releases)"}
        self.world.add("a/tool", content(3) | link, CREATED)
        self.world.repos["a/tool"][0]["parent"] = "real/tool"
        text = self.check()[1]
        self.assertIn("a fork of real/tool\n", self.progress.getvalue())
        self.assertIn(f"{start}, 3 source files, a fork of `real/tool`\n", text)
        page = "`https://github.com/a/tool/releases`\n"
        self.assertIn(f"  links its own releases page, but has no tags: {page}", text)
        self.world.add("a/tool", content(3) | link, CREATED, tags=1)
        self.assertIn(f"{start}, 3 source files\n  links its own download: {page}", self.check()[1])
        project = json.loads(self.check("--json")[1])["project"]
        self.assertEqual((project["source_files"], project["release"]), (3, True))

    def test_the_original_comes_first_if_the_lookalike_was_named(self):
        self.world.add("b/tool", content(60, "own", "app"), "2020-01-01T00:00:00Z", stars=1)
        self.world.add("c/tool", content(60), stars=9)
        self.assertNotIn("Older and", self.check()[1])
        for number in range(4):
            self.world.add(f"real{number}/tool", content(90, "own", "app"), "2020-01-01T00:00:00Z", 90 - number)
        text = self.check()[1]
        line = "Older and with more stars: real0/tool, real1/tool, real2/tool and 1 more\n"
        self.assertIn(f"Repositories looked at: 6\n{line}\nShares content", text)
        self.assertEqual(text.count(line), 2)  # the long output repeats it in its summary

    def test_a_lookalike_with_a_longer_name_and_its_own_readme_leads_to_the_original(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        first = "\n".join(f"Chapter {i} tells what the gadget does with file number {i}." for i in range(20))
        self.world.add("real/gadget", content(60) | {"README.md": first}, "2020-01-01T00:00:00Z", 90)
        self.world.add("real/widget", content(60) | {"README.md": first}, "2020-01-01T00:00:00Z", 90)
        self.world.add("real/tern", content(60) | {"README.md": first}, "2020-01-01T00:00:00Z", 90)
        self.world.add("real/bare", content(60), "2020-01-01T00:00:00Z", 90)
        self.world.add("real/library", content(60, "lib", "lib") | {"README.md": first}, "2020-01-01T00:00:00Z", 90)
        for name in ("real/gadget", "real/widget", "real/tern", "real/bare", "real/library"):
            self.world.repos[name][0]["description"] = ""  # nothing but the link leads to them
        both = "https://github.com/real/gadget with https://github.com/real/widget"
        get_repo = mock.patch.object(github, "get_repo", lambda name: self.world.repos[name][0])
        # A project with another name may be a large library, so a long history of it is not read.
        most = gitdata.SMALL_CLONE_BYTES
        for name, link, limits in (
            ("a/gadget-windows", both, {"real/gadget": None, "real/widget": most}),
            ("a/mygadgets", both, {"real/gadget": None, "real/widget": most}),  # a long name counts anywhere
            ("a/tool", both, {"real/gadget": most, "real/widget": most}),
            ("a/alike", both, {"real/gadget": None, "real/widget": None}),  # its README is like theirs
            # A short name has to be a whole word of the longer one.
            ("a/tern-windows", "https://github.com/real/tern", {"real/tern": None}),
            ("a/Win_Tern.app", "https://github.com/real/tern", {"real/tern": None}),
            ("a/terning", "https://github.com/real/tern", {"real/tern": most}),
            ("a/intern", "https://github.com/real/tern", {"real/tern": most}),
            ("a/other", "https://github.com/real/bare", {"real/bare": None}),  # it has no README to compare
            ("a/user", "https://github.com/real/library", {"real/library": most}),  # it only uses that one
        ):
            text = first if name == "a/alike" else own
            self.world.add(name, content(60) | {"README.md": f"{text}\n\nPorted from {link}"}, CREATED, stars=0)
            self.world.limits = {}
            with get_repo, contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["check", name]), 0)
            self.assertEqual(self.world.limits, {name: None} | limits, name)
            listed = [other for other in limits if other != "real/library"]
            clue = [line for line in out.getvalue().split("\n") if line.startswith("Older and with")]
            self.assertEqual(clue, [f"Older and with more stars: {', '.join(listed)}"] if listed else [], name)
            self.assertEqual(out.getvalue().count("60 identical files"), len(listed), name)
            self.assertEqual("None of them resembles it." in out.getvalue(), not listed, name)
            self.assertNotIn("its history holds", out.getvalue())  # nobody had to look there

    LINE = {"src/alarm/quiet_song_order.py": "# Plays the quietest melody first so nobody wakes up early\n"}

    def add_a_link_to_a_library(self, files, readme):
        """The checked project names a library with other files, and nothing else speaks for that one."""
        own = "\n".join(f"Step {i}: this program explains part {i} of the setup in its own words." for i in range(20))
        link = "\n\nBuilt with https://github.com/real/library"
        self.world.add("a/tool", content(60) | self.LINE | {"README.md": own + link}, CREATED)
        self.world.add("real/library", files | {"README.md": readme}, "2020-01-01T00:00:00Z", 90)
        self.world.repos["real/library"][0]["description"] = ""

    def test_what_a_project_only_links_to_is_not_listed_even_if_a_template_links_it(self):
        long = "\n".join(f"Chapter {i} tells what the library does with number {i} of the list." for i in range(20))
        contact = "\n\nSupport: https://t.me/somebody"
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        self.world.add("c/weather", content(8, "c", "c") | {"README.md": "Cooking recipes" + contact})
        self.world.repos["c/weather"][0]["description"] = ""
        for day, readme, more in (
            ("2026-12-01", long, {}),
            ("2026-12-02", "A library", {}),  # too short to compare
            ("2026-12-03", long, self.LINE),  # the search by code finds it, too
        ):
            self.add_a_link_to_a_library(content(60, "w", "weather") | more, readme + contact)
            self.assertEqual(self.scan(day), 0)
            self.assertIn("a/tool: 1 looked at, 0 similar", self.printed.getvalue())
            self.assertEqual((self.data["results"], self.data["groups"]), ([], []))
            with self.slow_once("real/library"):  # then it is reported, but still not listed
                self.assertEqual(self.scan(day.replace("-0", "-1")), 1)
            self.assertEqual((self.data["results"], self.data["groups"]), ([], []))
            self.assertEqual(self.data["failed"], {"real/library": self.TIMED_OUT})

    def test_a_linked_project_whose_history_took_too_long_is_reported(self):
        long = "\n".join(f"Chapter {i} tells what the library does with number {i} of the list." for i in range(20))
        for more in ({}, self.LINE):  # the search by code finds it, too
            self.add_a_link_to_a_library(content(60, "lib", "lib") | more, long)
            with self.slow_once("real/library"):
                code, text = self.check()
            again = f"Not fully read, try again later: real/library: {self.TIMED_OUT}"
            self.assertEqual(code, 1)
            self.assertIn(f"\n\nNone of them resembles it.\n\n{again}\n\n", text)
            self.assertEqual(self.check()[0], 0)

    def test_a_linked_namesake_stays_listed_if_its_code_is_found_as_well(self):
        long = "\n".join(f"Chapter {i} tells what the namesake does with number {i} of the list." for i in range(20))
        own = "\n".join(f"Step {i}: this program explains part {i} of the setup in its own words." for i in range(20))
        old, weather = "2020-01-01T00:00:00Z", content(60, "w", "weather")
        self.world.targets.append("q/weather")
        self.world.add("q/weather", weather, "2019-01-01T00:00:00Z", 5000)
        link = {"README.md": own + "\n\nSee https://github.com/real/tool"}
        self.world.add("a/tool", content(60) | self.LINE | link, CREATED)
        for day, more in enumerate(({}, self.LINE), 1):  # its other files come from q/weather
            self.world.add("real/tool", weather | more | {"README.md": long}, old, 90)
            self.world.repos["real/tool"][0]["description"] = ""
            self.assertEqual(self.scan(f"2026-12-0{day}"), 0)
            found = {r["repo"]: r["other_source"]["repo"] for r in self.data["results"] if r["project"] == "a/tool"}
            self.assertEqual(found, {"real/tool": "q/weather"})

    def test_a_linked_project_that_cannot_be_read_is_not_taken_for_the_original(self):
        for readme in ("A library", "\n".join(f"Chapter {i} tells what number {i} of the list does." for i in range(20))):
            self.add_a_link_to_a_library(content(60, "lib", "lib"), readme)
            info, files, _, texts = self.world.repos["real/library"]
            for error, code in (gitdata.GitError("too many files"), 0), (gitdata.TemporaryError("slow"), 1):
                self.world.repos["real/library"] = info, files, error, texts
                status, text = self.check()
                self.assertEqual(status, code)
                self.assertNotIn("Older and with more stars", text)
                self.assertIn(f"{evidence.KINDS['unclear']}: 1\n  real/library\n", text)
                self.assertIn(f"real/library could not be compared: {error}", text)
                self.assertEqual("try again later: real/library" in text, bool(code))

    def test_a_lookalike_of_an_older_version_of_the_project_it_links_to_is_compared_the_other_way(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        first = "\n".join(f"Chapter {i} tells what the gadget does with file number {i}." for i in range(20))
        licence = {"LICENSE": "Copyright (c) 2020 Gadget contributors"}
        today = content(60, "rewritten", "lib") | licence | {"README.md": first}
        self.world.add("real/gadget", today, "2020-01-01T00:00:00Z", 90)
        self.world.repos["real/gadget"][0]["description"] = ""
        readme = {"README.md": own + "\n\nPorted from https://github.com/real/gadget"}
        self.world.add("a/gadget-windows", content(60) | licence | readme, CREATED, stars=0)
        get_repo = mock.patch.object(github, "get_repo", lambda name: self.world.repos[name][0])

        def check(*more):
            with get_repo, contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["check", "a/gadget-windows", *more]), 0)
            return out.getvalue()

        # What real/gadget holds today is something else, in other folders.
        self.assertIn("None of them resembles it.", check())
        # But the files of the lookalike are in its history.
        taken = self.world.repos["a/gadget-windows"][2].files
        past = {blob for path, blob in taken.items() if path.startswith("src/")}
        self.world.repos["real/gadget"][2].blobs.update(dict.fromkeys(past, 1))
        text = check()
        self.assertIn("\nOlder and with more stars: real/gadget\n", text)
        self.assertIn("Shares content, but is older or has more stars than the checked project: 1", text)
        self.assertIn("    0 identical files, 0 matching paths, 0 shared commits\n", text)
        self.assertIn("    its history holds 60 files and 0 paths of the checked project\n", text)
        # The older project does not name the newer one. Both name the same holder.
        self.assertIn("    licence files name the checked project or the same copyright holder\n", text)
        result = json.loads(check("--json"))["results"][0]
        self.assertEqual((result["kind"], result["project_in_history"]), ("order_unclear", {"files": 60, "paths": 0}))
        # Only a project that the README links to is compared this way, even if its files are read.
        self.world.add("a/gadget-windows", content(60) | licence | {"README.md": own}, CREATED, stars=0)
        self.world.add("real/gadget", content(60, "rewritten", "lib") | licence, "2020-01-01T00:00:00Z", 90)
        self.world.repos["real/gadget"][0]["description"] = ""
        self.world.repos["real/gadget"][2].blobs.update(dict.fromkeys(past, 1))
        self.world.with_phrase, self.world.limits = ["real/gadget"], {}
        self.assertIn("None of them resembles it.", check())
        self.assertIn("real/gadget", self.world.limits)  # it has no README, so the files had to decide

    def test_a_copy_with_another_name_and_readme_is_found_by_its_history(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        history = {"a/tool": gitdata.epoch(CREATED), "x/renamed": gitdata.epoch(LATER)}
        self.world.add("x/renamed", content(60) | {"README.md": own}, commits=history)
        self.world.add("y/namesake", content(60) | {"README.md": own})  # the same files, its own commit
        self.world.add("w/quoting", content(60) | {"README.md": own}, commits=history)
        self.world.add("b/tool", content(60), commits=history)  # every search finds these two
        self.world.with_phrase = ["w/quoting", "b/tool"]
        for name in ("x/renamed", "y/namesake", "w/quoting"):
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.kinds(), dict.fromkeys(("x/renamed", "w/quoting", "b/tool"), "copy"))
        self.assertEqual(self.world.asked, ["a/tool"])
        self.assertIn("a/tool: 3 looked at, 3 similar", self.printed.getvalue())
        self.assertIn("1 shared commits", self.report)
        code, text = self.check()
        self.assertIn("Repositories to compare: 3. This can take", self.progress.getvalue())
        self.assertIn("Repositories looked at: 3\n", text)

    def test_what_shares_only_older_history_may_be_the_source_but_is_no_copy(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        before, start = gitdata.epoch("2020-01-01T00:00:00Z"), gitdata.epoch("2021-01-01T00:00:00Z")
        taken = {"first": before, "second": start}  # what the project was made from
        self.world.add("a/tool", content(60), CREATED, commits=taken | {"own": gitdata.epoch(LATER)})
        self.world.add("u/upstream", content(60) | {"README.md": own}, "2020-01-01T00:00:00Z", commits={"first": before})
        self.world.add("p/popular", content(60) | {"README.md": own}, stars=50, commits={"first": before})
        self.world.add("s/sibling", content(60) | {"README.md": own}, commits={"first": before})
        self.world.add("c/copied", content(60) | {"README.md": own}, commits=taken)
        for name in ("u/upstream", "p/popular", "s/sibling", "c/copied"):
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.world.asked, ["second", "first"])
        kinds = {"c/copied": "copy", "u/upstream": "order_unclear", "p/popular": "order_unclear"}
        self.assertEqual(self.kinds(), kinds)
        self.world.asked.clear()  # a project that began on GitHub has one commit to ask for
        self.world.add("a/tool", content(60), CREATED, commits={"own": gitdata.epoch(LATER), "next": gitdata.epoch(LATER) + 9})
        self.scan("2026-12-02")
        self.assertEqual(self.world.asked, ["own"])

    def test_what_was_made_from_the_same_older_project_is_told_apart_from_a_copy(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        before, start = gitdata.epoch("2020-01-01T00:00:00Z"), gitdata.epoch("2021-01-01T00:00:00Z")
        taken = {"first": before, "second": start}  # the older project had both when this one was made
        later = gitdata.epoch(LATER)
        self.world.add("a/tool", content(60), CREATED, commits=taken | {"own": later}, other_commits=["side", "wip"])
        # Each has commits of its own as well: the older project went on, and so did what was made from it.
        went_on, many = taken | {"upstream-next": later}, {"first": before} | {f"old{i}": before + i for i in range(1, 7)}
        self.world.add("u/upstream", content(60) | {"README.md": own}, "2020-01-01T00:00:00Z", stars=5, commits=went_on, other_commits=["side"])
        self.world.add("o/old", content(60) | {"README.md": own}, "2020-06-01T00:00:00Z", stars=9, commits=many)
        self.world.add("s/sibling", content(60) | {"README.md": own}, commits=taken | {"sibling-own": later})
        self.world.add("d/side", content(60) | {"README.md": own}, commits=taken | {"side": later})  # a branch of both
        self.world.add("c/copy", content(60) | {"README.md": own}, commits=taken | {"own": later})
        self.world.add("b/branch", content(60) | {"README.md": own}, commits=taken | {"wip": later})
        self.world.add("e/elsewhere", content(60) | {"README.md": own}, commits=taken, other_commits=["own"])
        self.world.add("p/part", content(60) | {"README.md": own}, commits=taken, history_complete=False)
        self.world.add("n/tool", content(60))  # the files, but no commit
        told = {"s/sibling": "u/upstream", "d/side": "u/upstream"}
        for name in set(self.world.repos) - {"a/tool", "n/tool"}:
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        kinds = dict.fromkeys(set(self.world.repos) - {"a/tool", "u/upstream", "o/old"}, "copy")
        self.assertEqual(self.kinds(), kinds | {"u/upstream": "order_unclear", "o/old": "order_unclear"})
        also = {r["repo"]: r.get("commits_also_in") for r in self.data["results"]}
        # The one that shares most is named, not the one with more stars or more commits. It is not said
        # of that one, which may be the original of both, and not of what has a commit of the project
        # that the older one lacks, on any branch.
        self.assertEqual(also, dict.fromkeys(kinds | {"u/upstream": 0, "o/old": 0}) | told)
        # What may come from elsewhere is listed last in its group, whatever its stars are.
        copies = ["b/branch", "c/copy", "e/elsewhere", "p/part", "d/side", "n/tool", "s/sibling"]
        self.assertEqual([r["repo"] for r in self.data["results"]], ["o/old", "u/upstream", *copies])
        text = self.check()[1]
        self.assertEqual(text.count("every shared commit is also in `u/upstream`"), 2)
        self.assertIn("60 identical files, 60 matching paths, 2 shared commits\n    every shared commit is also in", text)
        # Of two that share the same, the one with more stars is named. If they have as many, the older one.
        self.world.add("o/old", content(60) | {"README.md": own}, "2020-06-01T00:00:00Z", stars=9, commits=taken, other_commits=["side"])
        self.world.repos["o/old"][0]["description"] = ""
        self.scan("2026-12-02")
        also = {r["repo"]: r.get("commits_also_in") for r in self.data["results"]}
        self.assertEqual((also["s/sibling"], also["u/upstream"], also["o/old"]), ("o/old", "o/old", None))
        self.world.repos["u/upstream"][0].update(stars=9)
        self.scan("2026-12-03")
        also = {r["repo"]: r.get("commits_also_in") for r in self.data["results"]}
        self.assertEqual((also["s/sibling"], also["u/upstream"], also["o/old"]), ("u/upstream", None, None))
        self.world.repos["u/upstream"][0].update(created_at="2020-09-01T00:00:00Z")
        self.scan("2026-12-04")
        also = {r["repo"]: r.get("commits_also_in") for r in self.data["results"]}
        self.assertEqual((also["s/sibling"], also["u/upstream"], also["o/old"]), ("o/old", None, None))
        # Nothing is said if the history of the project itself was read in part, ...
        self.world.repos["a/tool"][2].history_complete = False
        self.scan("2026-12-05")
        self.assertNotIn("commits_also_in", json.dumps(self.data))
        self.world.repos["a/tool"][2].history_complete = True
        # ... or if no repository is both older and has more stars: an old one may have been reused.
        changes = {"created_at": LATER}, {"created_at": "2020-01-01T00:00:00Z", "stars": 1}
        for day, change in enumerate(changes, 6):
            for name in ("u/upstream", "o/old"):
                self.world.repos[name][0].update(change)
            self.scan(f"2026-12-0{day}")
            self.assertEqual(self.kinds()["u/upstream"], "order_unclear")
            self.assertNotIn("commits_also_in", json.dumps(self.data))

    def test_files_of_an_older_project_are_told_apart_too(self):
        line = "# Plays the quietest melody first so nobody wakes up early\n"
        shared = content(60) | {"src/alarm/quiet_song_order.py": line}
        old = {"created": "2020-01-01T00:00:00Z"}
        # None of them has a commit of another. The project was made from the first one, which went on since.
        self.world.add("a/tool", shared | content(5, "own", "port"), CREATED, 10)
        self.world.add("u/upstream", content(40) | {"src/alarm/quiet_song_order.py": line}, stars=20, **old)
        _, files, snapshot, _ = self.world.repos["u/upstream"]
        snapshot.blobs = dict.fromkeys(self.world.repos["a/tool"][2].files.values(), 1)
        for path in content(5, "own", "port"):  # what only the project has
            del snapshot.blobs[self.world.repos["a/tool"][2].files[path]]
        self.world.add("k/collection", content(12) | content(900, "x", "lib") | {"songs.py": line}, stars=99, **old)
        self.world.add("s/sibling", content(50) | {"src/alarm/quiet_song_order.py": line})
        self.world.add("c/copy", shared | content(1, "own", "port"))
        both = {"a/tool": gitdata.epoch(CREATED), "z": gitdata.epoch(LATER)}
        self.world.add("z/cloned", content(50) | {"src/alarm/quiet_song_order.py": line}, commits=both)
        for name in set(self.world.repos) - {"a/tool"}:
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        kinds = dict.fromkeys(("s/sibling", "c/copy", "z/cloned"), "copy")
        self.assertEqual(self.kinds(), kinds | {"u/upstream": "order_unclear", "k/collection": "order_unclear"})
        # The collection has more stars, but not all files of the sibling. A commit counts for more than files.
        also = {r["repo"]: r["files_also_in"] for r in self.data["results"] if "files_also_in" in r}
        self.assertEqual(also, {"s/sibling": "u/upstream"})
        self.assertNotIn("commits_also_in", json.dumps(self.data))
        note = "every identical file is also in `u/upstream`, which had most of them first"
        text = self.check()[1]
        self.assertIn(f"51 identical files, 51 matching paths, 0 shared commits\n    {note}\n", text)
        # What may come from elsewhere is listed last, whatever its stars are.
        self.world.repos["s/sibling"][0]["stars"] = 9
        self.scan("2026-12-02")
        self.assertEqual([r["repo"] for r in self.data["results"] if r["kind"] == "copy"], ["c/copy", "z/cloned", "s/sibling"])

    def test_an_old_repository_that_got_the_files_later_is_not_named_as_the_older_one(self):
        self.world.add("s/tool", content(20))
        for name, stars in (("o/tool", 1), ("p/tool", 5)):
            self.world.add(name, content(30), "2020-01-01T00:00:00Z", stars)
        first, later = self.world.repos["a/tool"][2].blobs, gitdata.epoch(LATER)
        files = list(self.world.repos["s/tool"][2].files.values())
        also = []
        for day, sooner in enumerate((0, 10, 11), 1):  # so many of the 20 files were there before the project
            for name, date in (("o/tool", None), ("p/tool", later)):  # None: it is not known
                blobs = self.world.repos[name][2].blobs
                blobs.update(dict.fromkeys(blobs, date))
                blobs.update(dict.fromkeys(files[:sooner], 1))
            self.assertEqual(self.scan(f"2026-12-0{day}"), 0)
            also.append({r["repo"]: r.get("files_also_in") for r in self.data["results"]}["s/tool"])
        self.assertEqual(also, [None, None, "p/tool"])
        self.world.repos["p/tool"][0]["created_at"] = LATER  # then its dates prove nothing
        blobs = self.world.repos["o/tool"][2].blobs
        blobs.update(dict.fromkeys(blobs, 1))
        self.scan("2026-12-04")
        also = {r["repo"]: r.get("files_also_in") for r in self.data["results"]}
        self.assertEqual(also, {"p/tool": None, "s/tool": "o/tool", "o/tool": None})  # p/tool has more stars
        self.world.repos["o/tool"][0]["stars"] = 6
        self.scan("2026-12-06")
        also = {r["repo"]: r.get("files_also_in") for r in self.data["results"]}
        self.assertEqual(also, {"p/tool": "o/tool", "s/tool": "o/tool", "o/tool": None})
        # Of two that had the files first and have as many stars, the older one is named.
        self.world.repos["p/tool"][0].update(stars=6, created_at="2019-01-01T00:00:00Z")
        blobs = self.world.repos["p/tool"][2].blobs
        blobs.update(dict.fromkeys(blobs, 1))
        self.scan("2026-12-07")
        also = {r["repo"]: r.get("files_also_in") for r in self.data["results"]}
        self.assertEqual(also, {"p/tool": None, "s/tool": "p/tool", "o/tool": None})
        first.update(dict.fromkeys(first))  # the history of the project was not read
        self.scan("2026-12-05")
        self.assertNotIn("files_also_in", json.dumps(self.data))

    def test_a_newer_repository_is_not_named_even_if_it_seems_to_have_had_the_files_first(self):
        # Anyone can write the dates of commits, so the day on GitHub has to fit as well.
        holder, copy = ({"repo": {"full_name": name, "stars": 9, "created_at": LATER}} for name in ("p/tool", "s/tool"))
        files = {"p/tool": (7, 7, 7), "s/tool": (7, 0, 0)}  # three files, all with older dates in p/tool
        for older, named in ((True, "p/tool"), (False, None)):
            source = {"repo": "p/tool", "kind": "order_unclear", "older": older, "stars": 9}
            result = {"repo": "s/tool", "kind": "copy", "older": False, "stars": 0}
            scan.note_earlier_holder([(holder, source), (copy, result)], files)
            self.assertEqual(result.get("files_also_in"), named)

    def test_an_original_does_not_look_as_if_it_came_from_its_copy(self):
        # The checked project was made from the first copy, so it also has what only that one added.
        shared, added = content(60), content(3, "added", "port")
        self.world.add("a/tool", shared | added, CREATED, 0)
        self.world.add("f/tool", shared | added, "2020-06-01T00:00:00Z", 2)
        self.world.add("o/tool", shared, "2020-01-01T00:00:00Z", 54)
        self.assertEqual(self.scan(), 0)
        self.assertEqual([r["repo"] for r in self.data["results"]], ["o/tool", "f/tool"])
        self.assertNotIn("files_also_in", json.dumps(self.data))
        self.assertIn("\nOlder and with more stars: o/tool, f/tool\n", self.check()[1])
        self.world.repos["f/tool"][0]["stars"] = 54  # with as many stars, the older one counts
        self.scan("2026-12-02")
        self.assertNotIn("files_also_in", json.dumps(self.data))
        # Nor if its history was written again, and its files seem to be younger than those of the copy.
        blobs = self.world.repos["o/tool"][2].blobs
        blobs.update(dict.fromkeys(blobs, gitdata.epoch(LATER)))
        self.scan("2026-12-03")
        self.assertNotIn("files_also_in", json.dumps(self.data))
        self.world.repos["o/tool"][0]["stars"] = 1  # now it can be one more copy
        self.scan("2026-12-04")
        also = {r["repo"]: r.get("files_also_in") for r in self.data["results"]}
        self.assertEqual(also, {"f/tool": None, "o/tool": "f/tool"})

    def test_the_original_of_a_copy_that_was_copied_again_gets_no_note(self):
        early, later = gitdata.epoch("2020-01-01T00:00:00Z"), gitdata.epoch(LATER)
        history = {"first": early, "second": early + 5}
        copied = history | {"change": early + 99}  # the checked project was made from this copy
        self.world.add("a/tool", content(60), CREATED, 0, commits=copied | {"own": later})
        self.world.add("f/tool", content(60), "2022-06-01T00:00:00Z", 2, commits=copied)
        self.world.add("o/tool", content(60), "2020-01-01T00:00:00Z", 50, commits=history | {"next": later})
        self.world.add("s/tool", content(60), commits=history, stars=0)
        for day, (stars, note) in enumerate(((50, None), (2, None), (1, "f/tool")), 1):  # with fewer it can be a copy
            self.world.repos["o/tool"][0]["stars"] = stars
            self.assertEqual(self.scan(f"2026-12-0{day}"), 0)
            also = {r["repo"]: r.get("commits_also_in") for r in self.data["results"]}
            self.assertEqual(also, {"o/tool": note, "f/tool": None, "s/tool": "f/tool"})
            first = "f/tool, o/tool" if note or stars == 2 else "o/tool, f/tool"
            self.assertIn(f"\nOlder and with more stars: {first}\n", self.check()[1])

    def test_an_original_that_has_changed_since_is_not_judged_by_the_few_files_that_are_left(self):
        library, links = content(12, "lib", "parts"), "https://github.com/o/tool with https://github.com/k/library"
        self.world.add("a/tool", content(60) | library | {"README.md": f"Ported from {links}"}, CREATED, 0)
        self.world.add("o/tool", content(60, "new", "app") | content(5, "lib", "parts"), "2020-01-01T00:00:00Z", 50)
        self.world.repos["o/tool"][2].blobs |= dict.fromkeys(self.world.repos["a/tool"][2].blobs, 1)
        self.world.add("k/library", library | content(9, "k", "k"), "2015-01-01T00:00:00Z", 900)
        self.assertEqual(self.scan(), 0)
        found = {r["repo"]: (r["kind"], r["shared"]["files"], r.get("project_in_history")) for r in self.data["results"]}
        self.assertEqual(found["k/library"], ("order_unclear", 12, None))
        self.assertEqual(found["o/tool"], ("order_unclear", 5, {"files": 73, "paths": 5}))
        self.assertNotIn("files_also_in", json.dumps(self.data))

    def test_a_few_files_that_are_the_same_do_not_say_where_a_result_comes_from(self):
        download = "\n\n[Download](https://github.com/s/tool/releases/download/v1/setup.exe)"
        self.world.add("s/tool", content(1) | {"README.md": SUMMARY + download}, tags=["v1"])
        self.world.add("n/tool", content(2) | content(60, "own", "app"))
        self.world.add("c/tool", content(50))
        old = {"created": "2020-01-01T00:00:00Z"}
        self.world.add("u/tool", content(60), stars=20, **old)
        self.world.add("k/tool", content(60, "new", "app"), stars=99, **old)  # it had the files once
        self.world.repos["k/tool"][2].blobs |= dict.fromkeys(self.world.repos["a/tool"][2].blobs, 1)
        self.assertEqual(self.scan(), 0)
        few = {"s/tool": "few_sources_download", "n/tool": "no_shared_files", "k/tool": "no_shared_files"}
        self.assertEqual(self.kinds(), few | {"c/tool": "copy", "u/tool": "order_unclear"})
        self.assertEqual({r["repo"]: r["shared"]["files"] for r in self.data["results"]}["s/tool"], 1)
        # One that is not listed as a possible source is not named either.
        also = {r["repo"]: r["files_also_in"] for r in self.data["results"] if "files_also_in" in r}
        self.assertEqual(also, {"c/tool": "u/tool"})

    def test_an_original_that_has_changed_since_is_found_by_its_code(self):
        line = "# Plays the quietest melody first so nobody wakes up early\n"
        self.world.add("a/tool", content(60) | {"src/alarm/quiet_song_order.py": line}, CREATED, 10)
        self.world.add("u/original", content(90, "new", "app") | {"app/order.py": line}, "2020-01-01T00:00:00Z", 20)
        info, _, snapshot, _ = self.world.repos["u/original"]
        info["description"] = ""
        snapshot.blobs |= self.world.repos["a/tool"][2].blobs
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.kinds(), {"u/original": "order_unclear"})
        self.assertEqual(self.data["results"][0]["project_in_history"]["files"], 61)
        self.assertIn("\nOlder and with more stars: u/original\n", self.check()[1])
        for day, stars, created in ((2, 10, "2020-01-01T00:00:00Z"), (3, 20, LATER), (4, 10, LATER)):
            info.update(stars=stars, created_at=created)
            self.scan(f"2026-12-0{day}")
            self.assertEqual(self.kinds(), {} if day == 4 else {"u/original": "order_unclear"})  # 4: neither

    def test_an_old_repository_that_was_filled_again_is_not_named_as_the_older_one(self):
        own = "\n".join(f"Step {i}: this port explains part {i} of the setup in its own words." for i in range(20))
        then = gitdata.epoch(CREATED)
        history = {"first": then + 5, "second": then + 500}  # pushed after the project came to GitHub
        self.world.add("a/tool", content(60), CREATED, commits=dict(history))
        reused = {"replaced_history": True, "tags": 1, "earlier_folders": ["oldapp"]}
        old = {"created": "2019-01-01T00:00:00Z", "stars": 5000, "commits": dict(history)}
        self.world.add("x/tool", content(60) | {"README.md": own}, **old, **reused)
        self.world.add("c/copy", content(60) | {"README.md": own}, commits=dict(history))
        for name in ("x/tool", "c/copy"):
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        said = {r["repo"]: (r["older"], r.get("commits_also_in")) for r in self.data["results"]}
        self.assertEqual(said, {"x/tool": (False, None), "c/copy": (False, None)})
        self.assertNotIn("Older and with more stars", self.check()[1])
        # Without a sign that its history was replaced it counts as older, and it is named.
        self.world.repos["x/tool"][2].replaced_history = False
        self.scan("2026-12-02")
        said = {r["repo"]: (r["older"], r.get("commits_also_in")) for r in self.data["results"]}
        self.assertEqual(said, {"x/tool": (True, None), "c/copy": (False, "x/tool")})
        self.assertIn("Older and with more stars: x/tool\n", self.check()[1])

    def test_what_could_not_be_compared_takes_no_part_in_the_note(self):
        def record(name, stars, created, **more):
            snapshot = Snapshot(files={}, blobs={}, commits={"first": 1, "second": 2}, head="second")
            return {"repo": {"full_name": name, "stars": stars, "created_at": created}, "snapshot": snapshot} | more

        original, copy = record("a/tool", 1, CREATED), record("c/copy", 0, LATER)
        source = record("u/upstream", 9, "2020-01-01T00:00:00Z")
        older, like = {"kind": "order_unclear", "older": True, "stars": 9}, {"kind": "copy", "stars": 0}
        pairs = [(source, dict(older)), (copy, dict(like))]
        scan.note_older_relative(original, pairs)
        self.assertEqual([result for _, result in pairs], [older, like | {"commits_also_in": "u/upstream"}])
        failed, unread = {"error": "gave up"}, {"kind": "unclear"}  # after its files and history had been read
        for pairs in (
            [(source | failed, older | unread), (copy, dict(like))],
            [(source, dict(older)), (copy | failed, like | unread)],
        ):
            scan.note_older_relative(original, pairs)
            self.assertEqual([result for _, result in pairs if "commits_also_in" in result], [])

    def test_a_failed_search_by_commit_is_reported_and_repeated(self):
        history = {"a/tool": gitdata.epoch(CREATED), "x/renamed": gitdata.epoch(LATER)}
        self.world.add("x/renamed", content(60), commits=history)
        self.world.fails = {"commit search": 1}
        self.assertEqual(self.scan(), 1)
        failed = {"a/tool": "GitHub did not finish a search: gave up"}
        self.assertEqual((self.data["failed"], self.kinds()), (failed, {}))
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.kinds(), {"x/renamed": "copy"})
        self.world.flags = False, False  # GitHub has more repositories with that commit than are read
        self.assertEqual(self.scan("2026-12-02"), 0)
        self.assertEqual(self.data["incomplete_search"], ["a/tool"])
        self.assertIn("GitHub had more search results than were read.", self.check()[1])
        self.world.flags = False, True  # GitHub gave up before it had looked everywhere
        self.assertEqual(self.scan("2026-12-03"), 1)
        self.assertEqual(self.data["failed"], {"a/tool": "GitHub did not finish a search"})
        self.assertEqual(self.kinds(), {"x/renamed": "copy"})

    def add_code_without_a_link(self):
        """A project, a copy that nothing but its code gives away and one that only quotes a line."""
        line = "# Plays the quietest melody first so nobody wakes up early\n"
        own = "# Renamed\n\n" + " ".join(f"word{i}" for i in range(200))
        files = content(60) | {"src/alarm/quiet_song_order.py": line}
        self.world.add("a/tool", files | {"README.md": "# Tool\n\nThe first one."}, CREATED)
        self.world.add("x/renamed", files | {"README.md": own})
        quoting = content(60, "own", "app") | {"app/songs.py": line, "README.md": own}
        self.world.add("y/quoting", quoting)
        for name in ("x/renamed", "y/quoting"):
            self.world.repos[name][0]["description"] = ""

    def test_a_copy_with_another_name_readme_and_history_is_found_by_its_code(self):
        self.add_code_without_a_link()
        both = {"a/tool": gitdata.epoch(CREATED), "z": gitdata.epoch(LATER)}
        self.world.add("z/cloned", content(60), commits=both)  # and one that is found by its commits
        self.assertEqual(self.scan(), 0)
        self.assertEqual(self.world.asked, ["a/tool", "Plays the quietest melody first so nobody wakes"])
        copies = {"x/renamed": "copy", "z/cloned": "copy"}
        self.assertEqual((self.kinds(), self.data["code_not_searched"]), (copies, {}))
        self.assertIn("3 looked at, 2 similar", self.printed.getvalue())
        self.assertNotIn("not be searched", self.report + self.check()[1])
        self.assertIn("who else has its commits or code\n", self.progress.getvalue())

    def test_without_a_token_the_code_is_not_searched_and_this_is_said(self):
        self.add_code_without_a_link()
        self.world.token = False
        self.world.fails = {("a/tool", "src/alarm/quiet_song_order.py"): 1}  # nobody reads the code
        self.assertEqual(self.scan(), 0)
        reason = "GITHUB_TOKEN is not set"
        self.assertEqual((self.kinds(), self.data["code_not_searched"]), ({}, {"a/tool": reason}))
        self.assertEqual(self.world.asked, ["a/tool"])
        self.assertIn(f"\nProjects whose code GitHub could not be searched for, because {reason}: 1.\n", self.report)
        line = f"\nGitHub could not be searched for the code of this project, because {reason}.\n"
        code, text = self.check()
        self.assertEqual(code, 0)
        self.assertIn(line, text)
        self.assertIn("who else has its commits\n", self.progress.getvalue())
        self.assertEqual(json.loads(self.check("--json")[1])["code_not_searched"], {"a/tool": reason})
        self.assertIn(line, self.progress.getvalue())
        self.world.fails, self.world.token = {}, True  # the same command makes up for it, ...
        self.scan()
        self.assertEqual((self.kinds(), self.data["code_not_searched"]), ({"x/renamed": "copy"}, {}))
        self.world.token = False  # ... and what is known needs no token
        self.scan()
        self.assertEqual((self.kinds(), self.data["code_not_searched"]), ({"x/renamed": "copy"}, {}))

    def test_code_without_telling_words_is_not_searched_for_and_this_is_said(self):
        self.assertEqual(self.scan(), 0)
        reason = "it holds no words that GitHub finds in only a few files"
        self.assertEqual((self.world.asked, self.data["code_not_searched"]), (["a/tool"], {"a/tool": reason}))
        self.assertIn(f"\nProjects whose code GitHub could not be searched for, because {reason}: 1.\n", self.report)
        self.assertIn(f"\nGitHub could not be searched for the code of this project, because {reason}.\n", self.check()[1])
        info, files, _, texts = self.world.repos["a/tool"]  # then even less is known about it
        self.world.repos["a/tool"] = info, files, gitdata.GitError("too large"), texts
        self.assertEqual(json.loads(self.check("--json")[1])["code_not_searched"], {})

    def test_what_only_quotes_a_project_is_not_listed_even_if_a_template_links_it(self):
        line = "# Counts every single raindrop before breakfast begins today\n"
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather") | {"src/rain/drop_count_table.py": line}, CREATED)
        contact = "\n\nSupport: https://t.me/somebody"
        for name, text in (
            ("b/tool", SUMMARY + contact), ("c/weather", "Cooking recipes" + contact), ("z/quoting", "Cakes" + contact),
        ):  # fmt: skip
            files = content(8, name, name[0]) | {"README.md": text}
            self.world.add(name, files if name == "b/tool" else files | {"app/rain.py": line})
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        self.assertIn("q/weather: 2 looked at, 0 similar", self.printed.getvalue())
        # Both have the line and the contact, but c/weather has the name of the project as well.
        self.assertEqual([g["repositories"] for g in self.data["groups"]], [["b/tool", "c/weather"]])
        self.assertEqual({r["repo"] for r in self.data["results"]}, {"b/tool", "c/weather"})

    def test_the_default_page_of_a_tool_is_no_link_between_a_copy_and_a_namesake(self):
        self.add_code_without_a_link()
        self.world.targets.append("q/weather")
        self.world.add("q/weather", content(60, "w", "weather"), CREATED)
        page = "\n".join(f"Line number {i} that a tool writes into every new project" for i in range(5))
        for name, files in ("x/renamed", self.world.repos["x/renamed"][1]), ("c/weather", content(8, "c", "c")):
            self.world.add(name, files | {"README.md": page})
            self.world.repos[name][0]["description"] = ""
        self.assertEqual(self.scan(), 0)
        self.assertEqual((self.kinds(), self.data["groups"]), ({"x/renamed": "copy"}, []))
        for name in ("x/renamed", "c/weather"):
            files = self.world.repos[name][1] | {"README.md": page + "\nSupport: https://t.me/somebody"}
            self.world.add(name, files)
            self.world.repos[name][0]["description"] = ""
        self.scan("2026-12-02")
        self.assertEqual([g["repositories"] for g in self.data["groups"]], [["c/weather", "x/renamed"]])

    def test_a_failed_search_by_code_is_reported_and_repeated(self):
        self.add_code_without_a_link()
        failed = {"a/tool": "GitHub did not finish a search: gave up"}
        self.world.fails = {("a/tool", "src/alarm/quiet_song_order.py"): 1}
        self.assertEqual((self.scan(), self.data["failed"]), (1, failed))
        self.world.fails = {"code search": 1}
        self.assertEqual((self.scan(), self.data["failed"]), (1, failed))
        self.assertEqual(self.kinds(), {})
        self.assertEqual(self.data["code_not_searched"], {})  # this is not the reason
        self.world.fails = {"code search": 1}
        self.assertNotIn("GITHUB_TOKEN", self.check()[1])
        self.assertEqual(self.scan(), 0)
        self.assertEqual((self.kinds(), self.data["failed"]), ({"x/renamed": "copy"}, {}))
        for day, cut in ((2, False), (3, True)):  # not all of it was read, or GitHub gave up
            with mock.patch.object(github, "search_code", return_value=(["x/renamed"], False, cut)):
                self.assertEqual(self.scan(f"2026-12-0{day}"), cut)
            self.assertEqual(self.data["incomplete_search"], [] if cut else ["a/tool"])
            self.assertEqual(set(self.data["failed"]), {"a/tool"} if cut else set())

    def test_the_code_is_searched_again_after_the_history_took_too_long(self):
        self.add_code_without_a_link()
        late = {
            "src/radio/remember_wireless_headphones.py": "# Remembers wireless headphones between kitchen sessions\n",
            "src/stats/summarize_household_listening.py": "# Summarizes previous household listening statistics\n",
        }
        self.world.add("a/tool", self.world.repos["a/tool"][1] | late, CREATED)
        snapshot = self.world.repos["a/tool"][2]
        for path in late:  # only the whole history tells that they came too late for the copy
            snapshot.blobs[snapshot.files[path]] += 30 * 86400
        with self.slow_once("a/tool"):
            self.assertEqual((self.scan(), self.kinds()), (1, {}))
            self.assertEqual((self.scan(), self.kinds()), (0, {"x/renamed": "copy"}))  # the same command

    def test_the_code_is_searched_even_if_the_history_is_too_large(self):
        self.add_code_without_a_link()
        info, files, snapshot, texts = self.world.repos["a/tool"]
        snapshot.commits, snapshot.blobs, snapshot.history_complete = {"a/tool": None}, {}, False
        with mock.patch.object(github, "get_commits", side_effect=github.GitHubError("gave up")):
            self.scan()
        self.assertEqual(self.kinds(), {"x/renamed": "copy"})

    def telling(self, files, dates=None):
        """files: names. dates: name -> days after the project came to GitHub, None if not known."""
        start, dates = gitdata.epoch(CREATED), dates or {}
        blobs = {name: start + 86400 * dates.get(name, 0) for name in files if dates.get(name, 0) is not None}
        commits = {"x": start if blobs else None}
        snap = Snapshot(files={name: name for name in files}, blobs=blobs, commits=commits, head="x")
        return scan.telling_files({"full_name": "a/tool", "created_at": CREATED}, snap)

    def test_files_with_telling_names_are_read_first(self):
        names = [
            "src/main.py", "docs/how_to_play_songs.md", "LICENSES/fix-the-loud-alarm.patch.license", "x/a.py",
            "src/readSongOrder.ts", "src/read_song_order_test.ts", "src/HTTPSongServer.swift", "src/2.c",
            "src/PermissionReservedDialogView.kt", "THIRD_PARTY_NOTICES", "src/COPYING", "CREDITS",
            "src/0fade27d8bddc6b6ee08eee53c96dbf3.js", "src/on_ui_db_io.py", "src/songs.py",
            "src/list_of_authors_and_notices.py",
        ]  # fmt: skip
        # main.py is in many projects, a guide is no code, and what is tested has the name of its test.
        # A name that a program made says nothing, and neither do very short words.
        first = [
            "src/PermissionReservedDialogView.kt", "src/list_of_authors_and_notices.py",
            "src/read_song_order_test.ts", "src/HTTPSongServer.swift", "src/songs.py",
        ]  # fmt: skip
        last = ["src/0fade27d8bddc6b6ee08eee53c96dbf3.js", "src/2.c", "src/on_ui_db_io.py", "x/a.py"]
        self.assertEqual(self.telling(names), first + last)
        words = "abcdefghijklmnopqrstuvwxyz"
        many = [f"src/{a}{a}{a}_{b}{b}{b}.py" for a in words for b in words]
        self.assertEqual(len(self.telling(many)), scan.CODE_FILES * scan.CODE_ROUNDS)

    def test_files_that_every_copy_has_are_read_first(self):
        early = [f"src/{word}.py" for word in ("one", "two", "three", "four", "five", "six", "seven", "eight")]
        late = {"src/added_much_later.py": 30, "src/changed_after_that.py": 90}
        soon = {"src/in_the_first_days.py": 2}
        self.assertEqual(set(self.telling([*early, *soon, *late], soon | late)), {*early, *soon})
        # Without enough of them, the oldest ones are taken as well.
        found = self.telling([*early[1:], *late], late)
        self.assertEqual((found[0], len(found)), ("src/added_much_later.py", 8))
        unknown = dict.fromkeys([*early, *late])
        self.assertEqual(set(self.telling([*early, *late], unknown)), {*early, *late})

    def test_more_files_are_read_until_there_is_something_to_search_for(self):
        words = [a + b for a in "bcdfghjklm" for b in ("anana", "ebebe", "ororo", "ututu")]
        names = [f"src/{word}.py" for word in sorted(words)]
        head = "# Every single file starts with these impressive words\n"  # which say nothing about it
        texts = {("a/tool", names[n]): head for n in (1, 2, 8, 17)}
        texts["a/tool", names[8]] += "# Counts every minute until dinner is finally ready\n"
        long = "print('Nobody touched this tablet since yesterday evening, not even José')\n"
        texts["a/tool", names[9]] = long + "#" * scan.CODE_BYTES
        texts["a/tool", names[17]] += "# Turns volume down while somebody speaks nearby\n"
        little = "# These words count very little here\n"  # so the other ones of this file are taken
        texts["a/tool", names[18]] = little + "# Shows every remaining second above the melody\n"
        texts["a/tool", names[19]] = "# Writes these seconds without a leading zero\n"
        texts["a/tool", names[30]] = "# Nothing reads these extremely interesting words anymore\n"
        # The files are read as they are in the newest commit. A longer one is not known to GitHub's search.
        self.world.add("a/tool", dict.fromkeys(names, "x = 1\n"), CREATED, texts=texts)
        repo, _, snapshot, _ = self.world.repos["a/tool"]
        phrases = [
            "Counts every minute until dinner is finally ready",
            "Turns volume down while somebody speaks nearby",
            "Shows every remaining second above the melody",
            "Writes these seconds without a leading zero",
        ]
        self.assertEqual(scan.code_phrases(repo, snapshot), phrases)
        refused, real = github.GitHubError("GitHub returned 400"), self.world.get_bytes
        refused.code = 400  # and it will do so each time

        def get_bytes(full_name, path, ref, limit):
            if path == names[8]:
                raise refused
            return real(full_name, path, ref, limit)

        with mock.patch.object(github, "get_bytes", get_bytes):
            more = "Nothing reads these extremely interesting words anymore"
            self.assertEqual(scan.code_phrases(repo, snapshot), [more, *phrases[1:]])

    def test_the_original_is_named_even_if_one_of_the_two_cannot_be_read(self):
        self.world.add("real/tool", content(90), "2020-01-01T00:00:00Z", 90)
        self.world.add("young/tool", content(60), stars=90)
        for name in ("real/tool", "a/tool"):
            info, files, snapshot, texts = self.world.repos[name]
            self.world.repos[name] = info, files, gitdata.GitError("too large"), texts
            self.assertIn("\nOlder and with more stars: real/tool\n", self.check()[1])
            self.world.repos[name] = info, files, snapshot, texts

    def test_wiki_and_pictures_of_the_named_project_are_no_downloads_of_others(self):
        other = "https://github.com/b/tool/releases/download/v1/tool.exe"
        for name in ("a/tool", "a/fzf"):  # so short a name is not looked for in addresses
            wiki = f"https://raw.githubusercontent.com/wiki/{name}/guide.zip"
            files = f"https://github.com/{name}/releases/download/v1"
            pictures = [f"{files}/x.webp", f"{files}/y.PNG?raw=true", other.replace("exe", "png")]
            program = f"{files}/setup.exe?x=.png"
            readme = " ".join([wiki, program, other, *pictures])
            links = scan.about({"repo": {"full_name": name}, "readme": readme})["links"]
            self.assertEqual(set(links["own"]), {wiki, program})
            self.assertEqual(links["other_account"] + links["elsewhere"], [other])

    def test_the_time_is_shown_if_both_were_created_on_one_day(self):
        self.world.add("b/tool", content(60), "2026-12-10T09:36:06Z")
        self.world.add("c/tool", content(60), "2026-12-11T00:00:00Z")
        text = self.check()[1]
        self.assertIn("created 2026-12-10 09:36 (checked project: 1 stars, 2026-12-10 00:00)\n", text)
        self.assertIn("created 2026-12-11 (checked project: 1 stars, 2026-12-10)\n", text)

    def test_an_unreadable_project_is_described_as_far_as_possible(self):
        info, files, _, texts = self.world.repos["a/tool"]
        self.world.repos["a/tool"] = info, files, gitdata.GitError("too large"), texts
        self.assertIn("a/tool\n  1 stars, created 2026-12-10\nRepositories", self.check()[1])
        data = json.loads(self.check("--json")[1])
        self.assertIsNone(data["project"]["source_files"])
        files = {"README.md": "https://github.com/a/tool/releases"}  # whether it has tags is unknown
        self.world.repos["a/tool"] = info, files, gitdata.GitError("too large"), texts
        self.assertIn("  links its own releases page: `", self.check()[1])
        self.assertIsNone(json.loads(self.check("--json")[1])["project"]["release"])
        self.assertEqual((data["failed"], data["unreadable"]), ({}, {"a/tool": "too large"}))

    def test_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ended:
            cli.main(["--version"])
        self.assertEqual((ended.exception.code, out.getvalue()), (0, f"truerepo {__version__}\n"))

    def test_python_m_loads_nothing_from_the_current_folder(self):
        (self.folder / "argparse.py").write_text("raise SystemExit('this came from the folder')")
        environment = os.environ | {"PYTHONPATH": str(Path(cli.__file__).parents[1])}
        command = [sys.executable, "-m", "truerepo", "--version"]
        done = subprocess.run(command, cwd=self.folder, env=environment, capture_output=True, text=True)
        self.assertEqual((done.stdout, done.stderr), (f"truerepo {__version__}\n", ""))

    def test_check_says_that_nothing_was_found(self):
        self.assertIn("None of them resembles it.", self.check()[1])
        self.world.add("b/tool", content(60))
        self.assertNotIn("None of them", self.check()[1])

    def test_a_long_output_ends_with_a_summary(self):
        self.world.add("b0/tool", content(60))
        self.assertNotIn("Summary", self.check()[1])
        for number in range(1, 8):
            self.world.add(f"b{number}/tool", content(60))
        *_, summary, not_searched, note = self.check()[1].split("\n\n")
        self.assertTrue(not_searched.startswith("GitHub could not be searched for the code"))
        summary = summary.splitlines()
        self.assertTrue(summary[0].startswith("Summary"))
        self.assertEqual([line.split()[0] for line in summary[1:]], ["Checked", "1", "8"])
        self.world.fails = {f"b{number}/tool": 1 for number in range(8)}
        self.assertIn("\n     8  Not fully read, try again later\n\nGitHub could not", self.check()[1])

    def test_a_terminal_keeps_the_indentation_of_long_lines(self):
        screen = mock.Mock(isatty=lambda: True)
        with mock.patch.object(sys, "stdout", screen), mock.patch.dict(os.environ, {"COLUMNS": "21"}):
            text = cli.fitted("name\n\n    one two three four\n  https://example.com/a-long-address")
        wrapped = "name\n\n    one two three\n      four\n  https://example.com/a-long-address"
        self.assertEqual((text, cli.fitted("x " * 200)), (wrapped, "x " * 200))

    def test_a_small_terminal_gets_short_lines_and_a_summary(self):
        self.world.add("b/tool", content(60))
        self.world.add("c/tool", content(60))
        self.assertNotIn("Summary", self.check()[1])
        for columns in (40, 1):  # some programs report nonsense
            with mock.patch.dict(os.environ, {"COLUMNS": str(columns)}):
                text = self.check(out=Terminal())[1]
            self.assertIn("\nSummary, ", text)  # by then the first line has scrolled away
            self.assertLess(max(map(len, text.splitlines())), 40)

    def test_scan_says_what_it_did_and_where_the_report_is(self):
        self.world.add("b/tool", content(60))
        self.world.add("c/tool", content(60, "own", "app") | {"README.md": "Cooking recipes"})
        self.world.repos["c/tool"][0]["description"] = ""
        self.scan()
        lines = self.printed.getvalue().splitlines()
        self.assertEqual(lines[1], "1/1 a/tool: 2 looked at, 1 similar")
        self.assertTrue(lines[2].startswith("Finished. Results: 1. Groups"))
        self.assertEqual(lines[3:], [f"Report: {self.folder / 'report.md'}"])

    def test_check_tells_about_failures(self):
        self.world.add("b/tool", content(60))
        for arguments in ([], ["--json"]):
            self.world.fails = {"b/tool": 1}
            code, text = self.check(*arguments)
            self.assertEqual(code, 1)
            told = self.progress.getvalue() if arguments else text  # JSON must stay readable
            self.assertIn("Not fully read, try again later: b/tool", told)
        info, files, _, texts = self.world.repos["a/tool"]
        self.world.repos["a/tool"] = info, files, gitdata.GitError("too large"), texts
        self.assertIn("Files and history could not be read", self.check()[1])
        self.assertEqual(self.check("--json")[0], 0)
        self.assertIn("Files and history could not be read", self.progress.getvalue())

    def test_dates(self):
        self.assertEqual(cli.past_day("2026-11-26"), "2026-11-26")
        for text in ("yesterday", "2026-13-01", "26.11.2026", "9999-01-01"):
            with self.assertRaises(cli.argparse.ArgumentTypeError):
                cli.past_day(text)

    def test_a_folder_that_cannot_be_used_is_an_error(self):
        errors, file = io.StringIO(), self.folder / "file"
        file.write_text("x")
        with contextlib.redirect_stderr(errors):
            self.assertEqual(cli.main(["scan", "--since", "2026-12-01", "--out", str(file)]), 2)
        self.assertRegex(errors.getvalue(), r"^error: .*file'?\n$")

    def test_a_reader_that_stops_early_causes_no_error_report(self):
        environment = os.environ | {"PYTHONPATH": str(Path(cli.__file__).parents[1])}
        pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        for size in (1, 10**6):  # one stays in Python's buffer until the end, one does not
            program = (
                "from truerepo import cli\n"
                f"cli.run_check = lambda args: print('x' * {size})\n"
                "raise SystemExit(cli.main(['check', 'a/tool']))"
            )
            command = [sys.executable, "-c", program]
            with subprocess.Popen(command, env=environment, **pipes) as process:
                if size > 1:
                    process.stdout.read(1)
                process.stdout.close()
                self.assertEqual((process.stderr.read(), process.wait()), (b"", 1))

    def test_repository_names(self):
        for text in ("a/tool", "https://github.com/a/tool.git", "github.com/a/tool/", "www.github.com/a/tool"):
            self.assertEqual(cli.repository(text), "a/tool")
        for text in ("tool", "https://example.com/a/tool", "a/tool/issues"):
            with self.assertRaises(cli.argparse.ArgumentTypeError):
                cli.repository(text)

    def test_ctrl_c_a_kill_and_a_closed_terminal_end_the_program_in_order(self):
        for number in cli.STOPS:
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        for number in cli.STOPS:
            for stop in cli.STOPS:
                signal.signal(stop, signal.SIG_DFL)
            errors = io.StringIO()
            with mock.patch.object(github, "search", lambda *a: signal.raise_signal(number)):
                with contextlib.redirect_stderr(errors):
                    code = cli.main(["scan", "--since", "2026-12-01", "--out", str(self.folder)])
            self.assertEqual((code, errors.getvalue()), (130, "stopping, this can take a few seconds\n"))
            # Impatient users press Ctrl+C twice, and a terminal that is closed sends two signals.
            self.assertEqual({signal.getsignal(stop) for stop in cli.STOPS}, {signal.SIG_IGN})
        cli.stop_as_with_ctrl_c()
        self.assertIs(signal.getsignal(signal.SIGTERM), signal.SIG_IGN)  # nohup does this to SIGHUP

    def test_a_licence_that_was_kept_is_mentioned(self):
        licence = {"LICENSE": "Copyright (c) 2026 Tool contributors"}
        self.world.add("a/tool", content(60) | licence, CREATED)
        self.world.add("b/tool", content(60) | licence)
        self.scan()
        self.assertIn("licence files name the checked project or its copyright holder", self.report)

    def test_authors_of_dependencies_are_not_the_copyright_holder(self):
        notice = {"THIRD-PARTY-LICENSES": "Copyright (c) 2020 Someone Else"}
        self.world.add("a/tool", content(60) | notice, CREATED)
        self.world.add("b/tool", content(60) | notice)
        self.scan()
        self.assertFalse(self.data["results"][0]["licence_credit"])

    def test_control_codes_are_not_printed(self):
        self.assertEqual(cli.printable("a\x1b[2Jb\u202ec"), "a?[2Jb?c")

    def test_missing_git_is_an_error_at_the_start(self):
        errors = io.StringIO()
        with mock.patch("shutil.which", return_value=None), contextlib.redirect_stderr(errors):
            self.assertEqual(cli.main(["scan", "--since", "2026-12-01", "--out", str(self.folder)]), 2)
        self.assertEqual(errors.getvalue(), "error: git was not found\n")
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_scan_without_a_list_of_projects_is_an_error(self):
        for cut_short in (True, False):
            with mock.patch.object(github, "search", lambda *a: ([], not cut_short, cut_short)):
                with contextlib.redirect_stderr(io.StringIO()):
                    code = cli.main(["scan", "--since", "2026-12-01", "--out", str(self.folder)])
            self.assertEqual(code, 2)
        self.assertEqual(self.scan(), 0)  # the empty list was not kept


class GroupTest(unittest.TestCase):
    lines = {("line", f"template line number {i}") for i in range(3)}

    def candidate(self, name, readme, **more):
        repo = {"full_name": name, "owner": name.split("/")[0], "name": name.split("/")[1]}
        return {"repo": repo, "readme": readme, "snapshot": Snapshot(**more)}

    def empty(self, name):
        return self.candidate(name, "")

    def names(self, items, known=frozenset()):
        return [g["repositories"] for g in groups.find(items, known)]

    def test_template_across_projects(self):
        items = [("x/one", "a/one", self.lines), ("y/two", "b/two", self.lines)]
        self.assertEqual(self.names(items), [["x/one", "y/two"]])

    def test_a_large_network_is_not_taken_for_ordinary_text(self):
        items = [(f"x{i}/one", f"a{i}/one", self.lines) for i in range(60)]
        self.assertEqual([len(names) for names in self.names(items)], [60])

    def test_two_namesakes_with_common_text_are_no_group(self):
        items = [("x/one", "a/one", self.lines), ("y/two", "b/two", self.lines)]
        for weak, expected in (({"x/one", "y/two"}, []), ({"y/two"}, [["x/one", "y/two"]])):
            found = groups.find(items, set(), weak)
            self.assertEqual([g["repositories"] for g in found], expected)

    def test_same_original_or_known_lines_do_not_form_a_group(self):
        same = [("x/one", "a/one", self.lines), ("y/one", "a/one", self.lines)]
        self.assertEqual(self.names(same), [])
        items = [("x/one", "a/one", self.lines), ("y/two", "b/two", self.lines)]
        self.assertEqual(self.names(items, self.lines), [])

    def test_what_only_lookalikes_of_one_project_share_is_no_clue(self):
        other = {("line", f"another template line number {i}") for i in range(3)}
        items = [("x/one", "a/one", self.lines | other), ("y/one", "a/one", other), ("z/two", "b/two", self.lines)]
        self.assertEqual(self.names(items), [["x/one", "z/two"]])

    def test_a_repository_is_not_grouped_with_itself(self):
        twice = [("x/one", "a/one", self.lines), ("x/one", "b/one-server", self.lines)]
        self.assertEqual(self.names(twice), [])
        self.assertEqual(self.names([*twice, ("y/one", "a/one", self.lines)]), [])
        third = [*twice, ("y/two", "c/two", self.lines)]
        self.assertEqual(self.names(third), [["x/one", "y/two"]])

    def test_repositories_of_one_account_form_no_group(self):
        items = [("x/one", "a/one", self.lines), ("x/two", "b/two", self.lines)]
        self.assertEqual(self.names(items), [])
        items.append(("y/three", "c/three", self.lines))
        self.assertEqual(self.names(items), [["x/one", "x/two", "y/three"]])

    def test_ordinary_text_is_no_clue(self):
        def spammy(name):
            readme = (
                f"git clone https://github.com/{name}.git\npip install -r requirements.txt\n"
                "Contributions are welcome! Please open a pull request.\n"
                "This project is licensed under the MIT License.\n"
                "View your app in AI Studio: https://ai.studio/apps/1\n"
                "[Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features.\n"
                f"[![Star History Chart](x)](https://star-history.com/#{name}&Date)\n"
                "- [Quick start and installation](#quick-start)\n1. [Requirements for users](#requirements)\n"
                "* [Troubleshooting and questions](#troubleshooting)\n"
                '<a href="#install">Installation for users</a> •\n'
                "[Features](#features) • [Installation](#installation) • [Usage](#usage)"
            )
            titles = ["Add files via upload", "Create LICENSE", "Update index.html", "Delete x.py",
                      "Initial commit", "Merge branch 'main' of github.com", "docs: update README",
                      "chore(deps): bump version", "Fix typo", "1.0.0", "v0.1.2-beta.1",
                      f"{name.split('/')[1]} 1.2.0", "chore(release): publish v1.2.0"]  # fmt: skip
            return self.candidate(name, readme, subjects=titles)

        for name, original in (("bob/melody", "a/melody"), ("eve/grid", "k/grid")):
            contacts = ["https://t.me/BotFather", "https://t.me/share/url?x"]
            self.assertEqual(groups.features(self.empty(original), spammy(name), contacts), set())

    def test_a_template_with_other_addresses_is_the_same_template(self):
        found = []
        for name, address in (("bob/melody", "../../releases"), ("eve/grid", "..releases")):
            table = f"[View all releases]({address})\n| **Linux** | [app.run]({address}) | run installer |"
            found.append(groups.features(self.empty(name), self.candidate(name, table), []))
        self.assertEqual(found[0], found[1])
        self.assertEqual(len(found[0]), 2)
        badges = "\n".join(f"![{word}](https://img.shields.io/x/{word})" for word in ("python", "license"))
        self.assertEqual(groups.features(self.empty("a/b"), self.candidate("a/b", badges), []), set())

    def test_how_much_must_be_shared(self):
        def count(what, number):
            found = {(what, f"{what} number {i} of a template") for i in range(number)}
            return len(self.names([("x/one", "a/one", found), ("y/two", "b/two", found)]))

        self.assertEqual([count("line", n) for n in (2, 3)], [0, 1])
        borders = {("line", f"|{'-' * n}|{'-' * n}|") for n in range(12, 20)}
        for words, expected in ((1, 0), (2, 1)):
            found = borders | {("line", f"line {i} of a template") for i in range(words)}
            items = [("x/one", "a/one", found), ("y/two", "b/two", found)]
            self.assertEqual(len(self.names(items)), expected)
        self.assertEqual([count("commit", n) for n in (4, 5)], [0, 1])
        self.assertEqual(count("contact", 1), 1)

    def test_inherited_and_long_histories_give_no_commit_titles(self):
        def titles(original, candidate):
            title = {"subjects": ["Teach the parser about tabs"]}
            pair = (self.candidate("a/b", "", commits=c, **title) for c in (original, candidate))
            return len(groups.features(*pair, []))

        few, many = dict.fromkeys("abc"), dict.fromkeys(range(61))
        self.assertEqual([titles({}, few), titles({}, many), titles(few, few)], [1, 0, 0])

    def test_names_are_replaced_in_every_spelling(self):
        found = []
        for owner, name, title in (("bob", "some-tool", "Some Tool"), ("eve", "other-app", "OtherApp")):
            repo = {"full_name": f"{owner}/{name}", "owner": owner, "name": name}
            original = {"repo": repo | {"owner": "o", "full_name": f"o/{name}"}, "readme": ""}
            text = f"{title} is the fastest way to get things done."
            found.append(groups.features(original, {"repo": repo, "readme": text}, []))
        self.assertEqual(found[0], found[1])
        self.assertEqual(len(found[0]), 1)


if __name__ == "__main__":
    unittest.main()
