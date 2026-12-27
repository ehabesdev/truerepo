import unittest

from truerepo.evidence import (
    KINDS, compare, is_shared_copy, likeness, readme_path, resembles, shared, source_count,
)  # fmt: skip
from truerepo.gitdata import Snapshot

SUMMARY = "Kitchen timer that plays quiet songs on old tablets"
BODY = " ".join(f"word{i}" for i in range(200))
CREATED = "2026-12-10T00:00:00Z"
LATER = "2026-12-12T00:00:00Z"
DOWNLOAD = " https://github.com/b/tool/releases"


def files(count, prefix="src/part", tag="a"):
    return {f"{prefix}{i}/file{i}.py": f"{tag}{i}" for i in range(count)}


def snap(content, commits=("c1",), **more):
    return Snapshot(
        head="h", files=content, blobs=dict.fromkeys(content.values(), 1_800_000_000),
        commits=dict.fromkeys(commits, 1_800_000_000), **more,
    )  # fmt: skip


def record(full_name, readme, snapshot, created=CREATED, **more):
    owner, name = full_name.split("/")
    repo = {
        "full_name": full_name, "owner": owner, "name": name, "stars": 1,
        "description": "", "created_at": created, "fork": False,
    }  # fmt: skip
    base = {"repo": repo, "readme": readme, "summary": SUMMARY, "notices": {}, "holders": {"jane doe"}}
    return base | {"snapshot": snapshot} | more


class CompareTest(unittest.TestCase):
    original = record("a/tool", BODY, snap(files(100)))
    shell = {"tool/__main__.py": "z"}

    def result(self, readme, snapshot, name="b/tool", created=LATER, **more):
        result = compare(self.original, record(name, readme, snapshot, created, **more))
        self.assertIn(result["kind"], KINDS)
        return result

    def kind(self, *args, **more):
        return self.result(*args, **more)["kind"]

    def test_almost_empty_repository_with_a_download(self):
        shell = snap(self.shell, ("x",), tags=1)
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, shell), "few_sources_download")
        # Also when it copied the README, with all links in it.
        self.original_with_link = record("a/tool", BODY + " github.com/a/tool", snap(files(100)))
        copy = record("b/tool", BODY + " github.com/a/tool\n" + DOWNLOAD, shell, LATER)
        self.assertEqual(compare(self.original_with_link, copy)["kind"], "few_sources_download")

    def test_small_repositories_with_an_explanation_are_not_put_in_that_group(self):
        readme = SUMMARY + DOWNLOAD
        workflow = {".github/workflows/release.yml": "w"}
        cases = {
            "credit": (readme + "\nbased on https://github.com/a/tool", {}, {}),
            "account": (readme + "\nthanks to https://github.com/a", {}, {}),
            "licence": (readme, {}, {"notices": {"LICENSE": "(c) Jane Doe"}}),
            "recipe": (readme, {"files": self.shell | {"Dockerfile": "d"}}, {}),
            "workflow": (readme, {"files": self.shell | workflow}, {}),
            "wrapper": (readme + " unofficial", {}, {}),
            "submodule": (readme, {"submodules": 1}, {}),
            "other branch": (readme, {"past_paths": [f"src/{i}.py" for i in range(50)]}, {}),
            "older": (readme, {}, {"created": "2020-01-01T00:00:00Z"}),
        }
        cases["other topic"] = ("Cooking recipes for large families" + DOWNLOAD, {}, {})
        for label, (text, changes, more) in cases.items():
            with self.subTest(label):
                content = changes.pop("files", self.shell)
                result = self.result(text, snap(content, ("x",), tags=1, **changes), **more)
                self.assertEqual(result["kind"], "unclear")
                self.assertIn("few source files, but", result["reason"])
        wrapper = self.result(readme + " unofficial", snap(self.shell, ("x",), tags=1))
        self.assertIn("its README says 'unofficial'", wrapper["reason"])
        shell = snap(self.shell, ("x",), tags=1, submodules=1)
        self.assertIn("includes other repositories", self.result(readme, shell)["reason"])

    def test_web_pages_are_source_files(self):
        site = snap({f"p{i}.html": str(i) for i in range(30)}, ("x",), tags=1)
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, site), "no_shared_files")

    def test_releases_link_without_a_tag_is_not_a_download(self):
        untagged = snap(self.shell, ("x",))
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, untagged), "no_shared_files")
        # Only GitHub's own release pages need a tag.
        for link in (
            " https://dl.b-tool.example/releases/setup.exe", " [x](releases/setup.exe)",
            " https://github.com/b/tool-files/releases/download/v1/setup.exe",
        ):  # fmt: skip
            self.assertEqual(self.kind(SUMMARY + link, untagged), "few_sources_download", link)

    def test_small_repository_that_links_a_file_elsewhere(self):
        for link in (
            "https://mega.nz/file/x", "https://cdn.example/setup.exe", "https://t.me/x",
            "https://github.com/c/files/releases/latest", "https://b-tool.example/install.ps1",
        ):  # fmt: skip
            result = self.result(SUMMARY + " " + link, snap(self.shell, ("x",)))
            self.assertEqual(result["kind"], "unclear")
            self.assertIn("README links", result["reason"])

    def test_independent_project(self):
        own = snap(files(40, "app/own", "own"), ("x",), tags=1)
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, own), "no_shared_files")

    def test_copies(self):
        same = snap(files(100), ("x",), tags=1)
        self.assertEqual(self.kind(SUMMARY, same), "copy")
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, same), "copy_new_download")
        self.assertEqual(self.kind(SUMMARY + " https://mega.nz/file/x", same), "copy_new_download")
        credited = SUMMARY + DOWNLOAD + "\nA fork of https://github.com/a/tool"
        self.assertEqual(self.kind(credited, same), "copy_new_download_linked")

    def test_download_of_another_account(self):
        same = snap(files(100), ("x",))
        installer = " https://github.com/c/tool/releases/download/v1/setup.exe"
        self.assertEqual(self.kind(SUMMARY + installer, same), "copy_new_download")
        dependency = " https://github.com/c/models/releases/download/v1/voices.zip"
        self.assertEqual(self.kind(SUMMARY + dependency, same), "copy")

    def test_credit_in_the_repository_description(self):
        copy = record("b/tool", SUMMARY + DOWNLOAD, snap(files(100), ("x",), tags=1), LATER)
        copy["repo"]["description"] = "Linux builds of a/tool"
        result = compare(self.original, copy)
        self.assertEqual(result["kind"], "copy_new_download_linked")
        self.assertIsNone(result["readme_credit"])

    def test_copy_in_a_folder_for_dependencies(self):
        for folder in ("vendor", "third_party", ".github", "node_modules/tool"):
            moved = {f"{folder}/{path}": blob for path, blob in files(100).items()}
            result = self.result(SUMMARY + DOWNLOAD, snap(moved | self.shell, ("x",), tags=1))
            self.assertEqual(result["kind"], "copy_new_download", folder)
            self.assertEqual((result["shared"]["files"], result["source_files"]), (100, 101))
        # Dependencies that both projects use are still no sign of a copy.
        both = {f"vendor/lib/{i}.c": f"v{i}" for i in range(50)}
        original = record("a/tool", BODY, snap(files(100) | both))
        own = record("b/tool", SUMMARY, snap(files(40, "app/own", "own") | both, ("x",)), LATER)
        self.assertEqual(compare(original, own)["shared"]["files"], 0)

    def test_empty_repository(self):
        result = self.result("", Snapshot())
        self.assertEqual((result["kind"], result["source_files"]), ("no_shared_files", 0))

    def test_copy_of_a_small_project(self):
        small = record("a/tool", BODY, snap(files(6)))
        copy = record("b/tool", SUMMARY, snap(files(6), ("x",)), LATER)
        self.assertEqual(compare(small, copy)["kind"], "copy")

    def test_copy_with_a_new_folder_and_edited_files(self):
        moved = snap({f"part{i}/file{i}.py": f"edited{i}" for i in range(60)}, ("x",), tags=1)
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, moved), "copy_new_download")

    def test_junk_files_do_not_hide_a_copy(self):
        padded = snap(files(100) | files(2000, "junk/j", "junk"), ("x",))
        self.assertEqual(self.kind(SUMMARY, padded), "copy")

    def test_links_of_an_older_readme_are_not_new(self):
        known = {"known_readmes": ["Get it from https://cdn.example/setup.exe " + DOWNLOAD]}
        same = snap(files(100), ("x",), tags=1)
        text = SUMMARY + " https://cdn.example/setup.exe " + DOWNLOAD
        self.assertEqual(self.kind(text, same, **known), "copy")

    def test_other_fingerprint_format_is_never_called_unrelated(self):
        other = snap(files(40, "app/own", "own"), ("x",), object_format="sha256", tags=1)
        result = self.result(SUMMARY + DOWNLOAD, other)
        self.assertEqual(result["kind"], "unclear")
        self.assertIsNone(result["shared"]["files"])
        for tried, equal, expected in ((4, 3, "copy_new_download"), (4, 1, "unclear"), (12, 5, "unclear")):
            sampled = {"rehashed": {"tried": tried, "equal": equal}}
            self.assertEqual(self.kind(SUMMARY + DOWNLOAD, other, **sampled), expected)

    def test_a_mere_namesake_is_not_called_unclear(self):
        other = snap(files(40, "app/own", "own"), ("x",), object_format="sha256")
        self.assertEqual(self.kind("Cooking recipes", other), "no_shared_files")
        # One identical file is not enough for a copy, but enough for a doubt.
        sampled = {"rehashed": {"tried": 4, "equal": 1}}
        self.assertEqual(self.kind("Cooking recipes", other, **sampled), "unclear")

    def test_a_small_repository_that_names_the_original_in_its_description(self):
        shell = record("b/tool", SUMMARY + DOWNLOAD, snap(self.shell, ("x",), tags=1), LATER)
        shell["repo"]["description"] = "Installer for a/tool"
        result = compare(self.original, shell)
        self.assertEqual(result["kind"], "unclear")
        self.assertIn("its description names the checked project", result["reason"])

    def test_older_repository_is_not_called_a_copy(self):
        same = snap(files(100), ("x",), tags=1)
        kind = self.kind(SUMMARY + DOWNLOAD, same, created="2026-01-01T00:00:00Z")
        self.assertEqual(kind, "order_unclear")

    def test_a_repository_with_more_stars_is_not_called_a_copy(self):
        # Somebody may check the lookalike itself.
        copy = record("b/tool", SUMMARY + DOWNLOAD, snap(files(100), ("x",), tags=1), LATER)
        for stars, expected in ((1, "copy_new_download"), (2, "order_unclear")):
            copy["repo"]["stars"] = stars
            self.assertEqual(compare(self.original, copy)["kind"], expected)

    def test_a_renamed_old_repository_with_new_content_is_not_older(self):
        old = "2026-01-01T00:00:00Z"
        shell = snap(self.shell, ("x",), tags=1, replaced_history=True)
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, shell, created=old), "few_sources_download")
        # What the old project contained explains nothing about the new one.
        shell.past_paths = [f"src/{i}.py" for i in range(50)]
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, shell, created=old), "few_sources_download")
        shell.replaced_history = False
        self.assertEqual(self.kind(SUMMARY + DOWNLOAD, shell, created=old), "unclear")

    def test_partly_read_history_is_not_called_unrelated(self):
        original = record("a/tool", BODY, snap(files(100), history_complete=False))
        own = record("b/tool", SUMMARY, snap(files(40, "app/own", "own"), ("x",)), LATER)
        result = compare(original, own)
        self.assertEqual((result["kind"], result["history_complete"]), ("unclear", False))
        own["readme"] = "Cooking recipes"
        self.assertEqual(compare(original, own)["kind"], "no_shared_files")

    def test_few_files_and_a_partly_read_history(self):
        shell = snap(self.shell, ("x",), tags=1, history_complete=False)
        result = self.result(SUMMARY + DOWNLOAD, shell)
        self.assertEqual(result["kind"], "unclear")
        self.assertIn("could only be read in part", result["reason"])

    def test_an_error_names_the_repository_it_belongs_to(self):
        broken = record("b/tool", SUMMARY, None, LATER, error="gone")
        self.assertEqual(compare(self.original, broken)["reason"], "b/tool could not be compared: gone")
        broken = record("a/tool", SUMMARY, None, error="gone")
        good = record("b/tool", SUMMARY, snap(files(3)), LATER)
        self.assertEqual(compare(broken, good)["reason"], "a/tool could not be compared: gone")

    def test_account_named_after_the_project(self):
        own = snap(files(40, "app/own", "own"), ("x",))
        for owner, project, expected in (
            ("hammer-foundation", "hammer", True), ("PaperBoatHQ", "Paper-Boat", True),
            ("chatterjee", "chat", False), ("agentsmith99", "agent", False), ("me-app", "me", False),
        ):  # fmt: skip
            original = record(f"a/{project}", BODY, snap(files(100)))
            result = compare(original, record(f"{owner}/{project}", SUMMARY, own, LATER))
            self.assertEqual(result["owner_named_after_project"], expected, owner)


class ThresholdTest(unittest.TestCase):
    """The limits were chosen with real repositories, so a change must be noticed."""

    def result(self, original, candidate, readme=SUMMARY, known=BODY):
        return compare(record("a/tool", known, original), record("b/tool", readme, candidate, LATER))

    def kind(self, *args):
        return self.result(*args)["kind"]

    def test_share_of_common_paths_and_files(self):
        def mixed(same, own, tag):
            return snap(files(same, tag=tag) | files(own, "own/x", "own"), ("x",))

        original, large = snap(files(100)), snap(files(1000))
        for project, candidate, expected in (
            (original, mixed(40, 60, "edited"), "no_shared_files"),
            (original, mixed(70, 30, "edited"), "copy"),
            (original, mixed(9, 30, "a"), "no_shared_files"),
            (large, mixed(12, 500, "a"), "no_shared_files"),
            (large, mixed(60, 500, "a"), "copy"),
        ):
            self.assertEqual(self.kind(project, candidate), expected)

    def test_share_of_common_readme_text(self):
        original, own = snap(files(100)), snap(files(100, "own/x", "own"), ("x",))
        for same, expected in ((20, "no_shared_files"), (90, "copy")):
            text = " ".join(BODY.split()[:same] + [f"new{i}" for i in range(200 - same)])
            self.assertEqual(self.kind(original, own, text), expected)
        short = "Get the best tool now"
        self.assertIsNone(self.result(original, own, short, short)["readme"])

    def test_number_of_source_files(self):
        def kind(original, candidate, commits=("x",)):
            shell = snap(files(candidate, "own/x", "own"), commits, tags=1)
            return self.kind(snap(files(original)), shell, SUMMARY + DOWNLOAD)

        self.assertEqual(kind(200, 5), "few_sources_download")
        for numbers in ((30, 1), (80, 5), (200, 6), (200, 5, ("c1",))):
            self.assertNotEqual(kind(*numbers), "few_sources_download", numbers)

    def test_older_versions_of_the_original_count(self):
        now, then = files(100, "new/x", "new"), files(60, "old/y", "old")
        original = snap(now, past_paths=list(then))
        original.blobs |= dict.fromkeys(then.values(), 1_800_000_000)
        result = self.result(original, snap(then, ("x",)))
        numbers = result["shared"]
        self.assertEqual((result["kind"], numbers["files"], numbers["paths"]), ("copy", 60, 60))

    def test_which_repository_had_a_file_first(self):
        copy = snap(files(60), ("x",))
        copy.blobs = dict.fromkeys(copy.blobs, 1_900_000_000)
        dates = self.result(snap(files(60)), copy)["first_dates"]
        self.assertEqual(dates, {"original": 60, "candidate": 0, "same": 0})

    def test_topic(self):
        like = {"name": "same", "readme": None, "topic": 0.3, "own_topic": None}
        for change, expected in (
            ({}, True), ({"topic": 0.2}, False), ({"topic": None, "own_topic": 0.5}, True),
            ({"topic": None, "own_topic": 0.4}, False), ({"name": "contains"}, False),
            ({"name": "contains", "topic": 0.5}, True), ({"name": None, "topic": 1.0}, False),
            ({"name": None, "topic": None, "readme": 0.3}, True),
        ):  # fmt: skip
            self.assertEqual(resembles(like | change), expected, change)


class ResemblesTest(unittest.TestCase):
    def test_topic_is_compared_in_both_directions(self):
        # The original has no description, and its README opens with something else.
        original = record("a/tool", "Not maintained. Not audited.\n" + SUMMARY, None)
        original["summary"] = "Not maintained, not accepting contributions, not security audited"
        for description, expected in ((SUMMARY, True), ("Wavetable synth plugin for music studios", False)):
            other = record("b/tool", "", None)
            other["repo"]["description"] = description
            self.assertEqual(resembles(likeness(original, other, [original["readme"]], "")), expected)


class SharedTest(unittest.TestCase):
    def test_a_few_ordinary_files_are_not_a_copy(self):
        a = snap({"README.md": "1", "LICENSE": "2", "src/main.rs": "3", "x/a.py": "4"} | files(9))
        b = snap({"README.md": "9", "LICENSE": "2", "src/main.rs": "8", "x/a.py": "4"}, ("other",))
        self.assertFalse(is_shared_copy(shared(a, b)))

    def test_same_framework_is_not_a_copy(self):
        icons = {f"src-tauri/icons/{i}x{i}.png": f"i{i}" for i in range(30)}
        names = {f"src/{n}.rs": n for n in ("app", "config", "error", "ui", "state", "theme", "log")}
        a = snap(icons | names | files(10, "one/x"))
        b = snap(
            {path: "other" + blob for path, blob in (icons | names).items()} | files(9, "two/y", "y"),
            ("other",),
        )
        self.assertFalse(is_shared_copy(shared(a, b)))

    def test_commits_on_any_branch_count(self):
        a = snap(files(5), ("a1",), other_commits=["side"])
        b = snap(files(5, "z/z", "z"), ("b1",), other_commits=["side"])
        self.assertEqual(shared(a, b)["commits"], 1)

    def test_unknown_languages_count_as_source(self):
        self.assertEqual(source_count({"a.lean": "1", "b.newlang": "2", "run": "3", "c.md": "4"}), 3)

    def test_duplicates_count_once(self):
        self.assertEqual(source_count({f"junk{i}.py": "same" for i in range(200)}), 1)

    def test_readme_path_follows_github(self):
        for expected, paths in {
            ".github/README.md": ["README.md", ".github/README.md", "docs/README.md"],
            "Readme.md": ["README.txt", "Readme.md", "README.zh-CN.md"],
            "docs/readme.rst": ["docs/readme.rst", "src/README.md"],
            None: ["src/README.md", "README.zh-CN.md"],
        }.items():
            self.assertEqual(readme_path(dict.fromkeys(paths)), expected)


if __name__ == "__main__":
    unittest.main()
