import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from truerepo import gitdata, github


class LocalRepository(unittest.TestCase):
    """Runs against a small local repository. No network access."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "remote" / "a" / "tool"
        self.path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main", "--object-format=sha1")

    def git(self, *args, date="2026-12-10T00:00:00Z", text=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env |= {
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
            "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
        }  # fmt: skip
        done = subprocess.run(
            ["git", *args], cwd=self.path, env=env, check=True, capture_output=True, input=text
        )
        return done.stdout.decode().strip()

    def commit(self, name, text, message="work", **more):
        (self.path / name).parent.mkdir(exist_ok=True)
        (self.path / name).write_text(text, "utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, **more)
        return self.git("rev-parse", "HEAD")

    def fresh_branch(self, name):
        self.git("checkout", "-q", "--orphan", name)
        self.git("rm", "-rfq", ".")

    def read(self):
        return gitdata.read(str(self.path / ".git"))

    def program(self, code):
        """Run a Python program in place of git."""

        def start(args, network, **options):
            return subprocess.Popen([sys.executable, "-c", code], **options)

        return mock.patch.object(gitdata, "_start", start)


class GitDataTest(LocalRepository):
    def test_files_dates_and_non_ascii_names(self):
        self.commit("Şehir.py", "one", date="2026-12-01T00:00:00Z")
        self.commit("b.py", "two", date="2026-12-05T00:00:00Z")
        snap = self.read()
        self.assertEqual(set(snap.files), {"Şehir.py", "b.py"})
        self.assertEqual(len(snap.commits), 2)
        self.assertEqual(gitdata.iso(snap.first_commit), "2026-12-01T00:00:00Z")
        self.assertEqual(gitdata.iso(snap.blobs[snap.files["b.py"]]), "2026-12-05T00:00:00Z")
        self.assertTrue(snap.history_complete)
        self.assertEqual((snap.object_format, snap.head), ("sha1", self.git("rev-parse", "HEAD")))

    def test_repository_with_sha256_ids(self):
        self.path = self.folder / "other"
        self.path.mkdir()
        self.git("init", "-q", "-b", "main", "--object-format=sha256")
        self.commit("a.py", "a")
        self.assertEqual(self.read().object_format, "sha256")

    def test_impossible_date_is_ignored(self):
        for date in ("@0 +0000", "@100000 +0000", "@99999999999 +0000"):
            self.commit("a.py", date, date=date)
        self.assertIsNone(self.read().first_commit)

    def test_time_formats(self):
        self.assertEqual(gitdata.iso(gitdata.epoch("2026-12-05T10:20:30Z")), "2026-12-05T10:20:30Z")

    def test_file_added_in_a_merge_is_found(self):
        self.commit("a.py", "a")
        self.git("checkout", "-q", "-b", "side")
        self.commit("side.py", "side")
        self.git("checkout", "-q", "main")
        self.commit("b.py", "b")
        self.git("merge", "-q", "--no-commit", "--no-ff", "side")
        self.commit("merged.py", "only in the merge")
        blob = self.read().files["merged.py"]
        (self.path / "merged.py").unlink()
        self.commit("c.py", "c")
        snap = self.read()
        self.assertNotIn("merged.py", snap.files)
        self.assertIn(blob, snap.blobs)
        self.assertIn("merged.py", snap.past_paths)

    def test_other_branches_are_kept_apart(self):
        first = self.commit("a.py", "a", date="2026-12-01T00:00:00Z")
        second = self.commit("a.py", "b", date="2026-12-03T00:00:00Z")
        self.fresh_branch("pages")
        other = self.commit("index.html", "x", date="2026-12-04T00:00:00Z")
        self.git("checkout", "-q", "main")
        snap = self.read()
        self.assertEqual((set(snap.commits), snap.other_commits), ({first, second}, [other]))
        self.assertEqual(snap.commit_at(gitdata.epoch("2026-12-09T00:00:00Z")), second)
        self.assertEqual(snap.commit_at(gitdata.epoch("2026-12-02T00:00:00Z")), first)
        self.assertIsNone(snap.commit_at(gitdata.epoch("2026-11-01T00:00:00Z")))

    def test_replaced_history_is_reported(self):
        self.commit("old_project/core.py", "old", date="2026-12-01T00:00:00Z")
        self.git("tag", "file", "HEAD:old_project/core.py")  # git lists it first
        self.git("tag", "v1")
        self.assertFalse(self.read().replaced_history)
        self.fresh_branch("fresh")
        self.commit("new.py", "new")
        snap = self.read()
        self.assertTrue(snap.replaced_history)
        self.assertEqual(snap.earlier_folders, ["old_project"])

    def test_newer_tags_on_another_branch_are_no_replaced_history(self):
        self.commit("a.py", "a", date="2026-12-01T00:00:00Z")
        self.fresh_branch("release")
        self.commit("dist/a.js", "built", date="2026-12-09T00:00:00Z")
        self.git("tag", "-a", "v1", "-m", "release", date="2026-12-09T00:00:00Z")
        self.git("checkout", "-q", "main")
        snap = self.read()
        self.assertFalse(snap.replaced_history)
        self.assertEqual(snap.tags, 1)

    def test_an_older_date_on_a_tag_is_not_enough(self):
        self.commit("a.py", "a", date="2026-12-05T00:00:00Z")
        self.git("checkout", "-q", "-b", "side")
        self.commit("b.py", "b", date="2026-12-01T00:00:00Z")
        self.git("tag", "v1")
        self.git("checkout", "-q", "main")
        self.assertFalse(self.read().replaced_history)

    def test_submodules_are_no_files(self):
        first = self.commit("a.py", "a")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{first},lib")
        self.git("commit", "-q", "-m", "x")
        snap = self.read()
        self.assertEqual((set(snap.files), snap.submodules), ({"a.py"}, 1))

    def test_tags_on_files_and_folders_do_not_prevent_reading(self):
        self.commit("src/a.py", "a")
        self.git("tag", "file", "HEAD:src/a.py")
        self.git("tag", "folder", "HEAD:src")
        snap = self.read()
        self.assertEqual((snap.tags, snap.replaced_history), (2, False))

    def test_what_happens_if_tags_or_titles_cannot_be_read(self):
        self.commit("a.py", "a", message="title")
        self.git("tag", "v1")
        records = gitdata.records
        for part, expected in (("tag", (0, ["title"])), ("60", (1, []))):
            for error in (gitdata.GitError, gitdata.TemporaryError):

                def fail(folder, args, *more, **options):
                    if part in args:  # noqa: B023
                        raise error("x")  # noqa: B023
                    return records(folder, args, *more, **options)

                with self.subTest((part, error)), mock.patch.object(gitdata, "records", fail):
                    if error is gitdata.TemporaryError:  # the next run may read everything
                        self.assertRaises(error, self.read)
                    else:
                        snap = self.read()
                        self.assertEqual((snap.tags, snap.subjects), expected)

    def test_empty_repository(self):
        self.assertEqual((self.read().files, self.read().commits), ({}, {}))

    def test_missing_default_branch_is_an_error(self):
        self.commit("a.py", "a")
        self.git("symbolic-ref", "HEAD", "refs/heads/gone")
        with self.assertRaisesRegex(gitdata.GitError, "^repository has no default branch$"):
            self.read()

    def test_too_many_files_stops(self):
        for i in range(5):
            (self.path / f"{i}.py").write_text(str(i))
        self.commit("last.py", "x")
        with mock.patch.object(gitdata, "MAX_FILES", 3), self.assertRaises(gitdata.GitError):
            self.read()
        with self.assertRaises(gitdata.GitError):
            list(gitdata.records(str(self.path / ".git"), ["ls-tree", "-z", "HEAD"], size=40))

    def test_a_long_history_is_marked_as_partly_read(self):
        for i in range(1, 7):
            self.commit("a.py", str(i), date=f"2026-12-0{i}T00:00:00Z")
        with mock.patch.object(gitdata, "MAX_RECORDS", 8):
            snap = self.read()
        self.assertFalse(snap.history_complete)
        self.assertGreater(len(snap.blobs), 1)
        self.assertEqual(set(snap.blobs.values()), {None})
        # The commits of the main branch are always known in full.
        self.assertEqual(len(snap.commits), 6)
        self.assertEqual(gitdata.iso(snap.first_commit), "2026-12-01T00:00:00Z")

    @unittest.skipUnless(gitdata.CAN_LIMIT_MEMORY, "the memory of git cannot be limited here")
    def test_a_tiny_hostile_repository_cannot_fill_the_memory(self):
        self.commit("a.py", "one")
        long = "n" * 240
        listing = f"100644 blob {self.git('rev-parse', 'HEAD:a.py')}\t{long}%d\n"
        for _ in range(10):  # ten folders with ten folders each, and so on
            tree = self.git("mktree", text="".join(listing % i for i in range(10)).encode())
            listing = f"040000 tree {tree}\t{long}%d\n"
        self.git("branch", "deep", self.git("commit-tree", tree, "-m", "x"))
        # A small limit. If it does not work, the time limit ends this before it does any harm.
        # git names the request that hit the limit: "Out of memory, malloc failed" or "mmap failed".
        gitdata._job.cache_clear()
        self.addCleanup(gitdata._job.cache_clear)
        with (
            mock.patch.object(gitdata, "GIT_MEMORY", 100 << 20),
            self.assertRaisesRegex(gitdata.GitError, "(?i)out of memory|mmap failed"),
        ):
            list(gitdata.records(str(self.path / ".git"), [*gitdata._LOG, "--all"], 3))

    def test_very_long_commit_titles_are_cut(self):
        self.commit("a.py", "a", message="ş" * 5000)
        self.assertEqual(self.read().subjects, ["ş" * 200])

    def test_a_record_without_an_end_does_not_slow_us_down(self):
        code = "import os; [os.write(1, b'x' * 65536) for _ in range(1500)]; os.write(1, b'\\0next\\0')"
        with self.program(code):
            start = time.perf_counter()
            found = list(gitdata.records("folder", []))
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual((len(found), found[1]), (2, b"next"))
        self.assertLessEqual(len(found[0]), 1 << 17)

    def test_git_that_was_ended_from_outside_is_read_again(self):
        # git explains its own errors. Closing the window or a full memory does not.
        for code, expected in (
            ("import os; os._exit(1)", gitdata.TemporaryError),
            ("import sys; sys.exit('fatal: bad object')", gitdata.GitError),
        ):
            with self.program(code), self.assertRaises(gitdata.GitError) as caught:
                gitdata.read("folder")
            self.assertIs(type(caught.exception), expected)

    def test_an_ended_git_does_not_mean_that_the_repository_is_empty(self):
        start = gitdata._start

        def end_the_first(args, network, **options):
            if args[1] != "log":
                return start(args, network, **options)
            return subprocess.Popen([sys.executable, "-c", "import os; os._exit(1)"], **options)

        with (
            mock.patch.object(gitdata, "_start", end_the_first),
            self.assertRaises(gitdata.TemporaryError),
        ):
            self.read()

    def test_ctrl_c_ends_a_clone(self):
        github.stopping.set()
        self.addCleanup(github.stopping.clear)
        with (
            self.program("import time; time.sleep(9)"),
            self.assertRaisesRegex(gitdata.TemporaryError, "^stopped$"),
        ):
            gitdata._clone("a/tool", str(self.folder / "clone"), gitdata.CLONE_BYTES)

    def test_a_git_that_cannot_be_started_directly_is_started_by_its_name(self):
        gitdata._git.cache_clear()
        self.addCleanup(gitdata._git.cache_clear)
        with mock.patch.object(gitdata.os.path, "exists", return_value=False):
            self.assertEqual(gitdata._git(), "git")

    @unittest.skipUnless(os.name == "nt", "only Windows looks for programs in the current folder")
    def test_a_program_in_the_current_folder_is_not_run(self):
        other = Path(os.environ["SystemRoot"], "System32", "hostname.exe")
        for name in ("git.exe", "taskkill.exe"):
            shutil.copy(other, self.folder / name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.folder)
        gitdata._git.cache_clear()
        self.addCleanup(gitdata._git.cache_clear)
        answer = subprocess.run([gitdata._git(), "--version"], capture_output=True).stdout
        self.assertIn(b"git version", answer)
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(9)"])
        with mock.patch.object(sleeper, "kill"):  # taskkill alone has to end it
            gitdata._kill_tree(sleeper)
            self.assertNotEqual(sleeper.wait(4), 0)

    def test_ending_a_git_that_has_just_ended_is_no_error(self):
        # Between poll() and killpg(). Linux still allows it, macOS says "not permitted".
        for error in (ProcessLookupError, PermissionError):
            process = mock.Mock(pid=1, **{"poll.return_value": None})
            with (
                mock.patch.object(gitdata.os, "name", "posix"),
                mock.patch.object(gitdata.os, "killpg", side_effect=error, create=True),
                mock.patch.object(gitdata.signal, "SIGKILL", 9, create=True),
            ):
                gitdata._kill_tree(process)
            process.kill.assert_called_once_with()

    @unittest.skipUnless(os.name == "nt", "a Windows job does this")
    def test_git_ends_together_with_python(self):
        code = (
            "import os, sys; from truerepo import gitdata;"
            "gitdata._start(['ls-remote', sys.argv[1]], True); os._exit(0)"
        )
        environment = os.environ | {"PYTHONPATH": str(Path(gitdata.__file__).parents[1])}
        server = socket.create_server(("127.0.0.1", 0))  # it never answers
        self.addCleanup(server.close)
        hang_up = threading.Timer(5, server.close)
        hang_up.start()
        self.addCleanup(hang_up.cancel)
        command = [sys.executable, "-c", code, f"https://127.0.0.1:{server.getsockname()[1]}/x"]
        start = time.monotonic()
        # This waits until the last program that has our pipes is gone, and git has them too.
        subprocess.run(command, env=environment, capture_output=True)
        self.assertLess(time.monotonic() - start, 4)

    def test_network_is_blocked_after_the_clone(self):
        self.assertEqual(gitdata._environment(False)["GIT_ALLOW_PROTOCOL"], "none")
        self.assertEqual(gitdata._environment(False)["GIT_NO_LAZY_FETCH"], "1")

    def test_git_settings_of_the_user_are_ignored(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": "elsewhere", "GIT_SSH_COMMAND": "x"}):
            environment = gitdata._environment(True)
        self.assertFalse({"GIT_DIR", "GIT_SSH_COMMAND"} & environment.keys())


class CloneTest(LocalRepository):
    """The real clone command, with a local folder in place of https://github.com/."""

    def setUp(self):
        super().setUp()
        self.git("config", "uploadpack.allowFilter", "true")
        self.temp = self.folder / "temp"
        self.temp.mkdir()
        address = f"url.{(self.folder / 'remote').as_uri()}/.insteadOf=https://github.com/"
        environment = gitdata._environment

        def allow_folder(network):
            return environment(network) | ({"GIT_ALLOW_PROTOCOL": "file"} if network else {})

        for patch in (
            mock.patch.object(gitdata, "_FLAGS", [*gitdata._FLAGS, "-c", address]),
            mock.patch.object(gitdata, "_environment", allow_folder),
            mock.patch.object(tempfile, "tempdir", str(self.temp)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_no_file_contents_are_fetched_and_nothing_is_left_behind(self):
        self.commit("a.py", "one", date="2026-12-01T00:00:00Z")
        self.commit("b.py", "one", date="2026-12-05T00:00:00Z")
        snap = gitdata.snapshot("a/tool")
        self.assertEqual((set(snap.files), snap.past_paths), ({"a.py", "b.py"}, []))
        self.assertEqual(gitdata.iso(snap.blobs[snap.files["b.py"]]), "2026-12-01T00:00:00Z")
        self.assertEqual(list(self.temp.iterdir()), [])
        folder = str(self.temp / "0")
        gitdata.clone("a/tool", folder)
        listed = self.git(f"--git-dir={folder}", "rev-list", "--objects", "--all", "--missing=print")
        self.assertIn("?" + snap.files["a.py"], listed)

    def test_only_the_newest_version_is_read_if_the_history_is_too_large(self):
        self.commit("old.py", "one", date="2026-12-01T00:00:00Z")
        self.git("rm", "-q", "old.py")
        head = self.commit("new.py", "two", date="2026-12-05T00:00:00Z")
        clone, limits = gitdata._clone, []

        def full_clone_fails(name, folder, limit, *options):
            limits.append(limit)
            if not options:
                raise error
            clone(name, folder, limit, *options)

        with mock.patch.object(gitdata, "_clone", full_clone_fails):
            for tags, error in enumerate((
                gitdata.GitError("repository history is too large"),
                gitdata.TemporaryError("clone took too long"),
                gitdata.TemporaryError("clone failed: error: RPC failed; curl 28 Operation too slow."),
            )):  # fmt: skip
                snap = gitdata.snapshot("a/tool", 5)
                self.assertEqual((list(snap.files), snap.commits), (["new.py"], {head: None}))
                self.assertEqual(snap.blobs, {snap.files["new.py"]: None})  # its real age is not known
                self.assertEqual((bool(snap.tags), snap.history_complete), (tags > 0, False))
                self.assertEqual(snap.timed_out, isinstance(error, gitdata.TemporaryError))
                self.git("tag", f"v{tags}", "HEAD~1")
            all_, newest = 5, gitdata.CLONE_BYTES  # too slow: perhaps only the network paused
            self.assertEqual(limits, [*[all_, newest] * 2, all_, all_, newest])
            error = gitdata.TemporaryError("clone failed: connection reset")
            with self.assertRaisesRegex(gitdata.TemporaryError, "reset"):
                gitdata.snapshot("a/tool")
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_all_is_read_if_the_network_only_paused(self):
        self.commit("a.py", "one", date="2026-12-01T00:00:00Z")
        slow = gitdata.TemporaryError("clone failed: error: RPC failed; curl 28 Operation too slow.")
        clone, answers = gitdata._clone, [slow]

        def first_clone_fails(*args):
            if answers:
                raise answers.pop()
            clone(*args)

        with mock.patch.object(gitdata, "_clone", first_clone_fails):
            snap = gitdata.snapshot("a/tool")
            self.assertEqual((snap.history_complete, snap.timed_out), (True, False))
            answers += [gitdata.GitError("repository history is too large"), slow]  # the last one first
            snap = gitdata.snapshot("a/tool")
            self.assertEqual((snap.history_complete, snap.timed_out), (False, False))
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_what_may_work_the_next_time(self):
        folder = str(self.temp)
        (self.temp / "pack").write_text("some bytes")
        with self.program("import time; time.sleep(1.2)"):
            gitdata.clone("a/tool", folder)
            with mock.patch.object(gitdata, "CLONE_SECONDS", 0):
                with self.assertRaises(gitdata.TemporaryError):
                    gitdata.clone("a/tool", folder)
            with self.assertRaises(gitdata.TemporaryError):
                list(gitdata.records(folder, [], seconds=0.1))
        with self.program("import sys; sys.exit('fatal: the remote end hung up')"):
            with self.assertRaises(gitdata.TemporaryError):
                gitdata.clone("a/tool", folder)

    def test_what_will_not_work_the_next_time(self):
        with (
            self.program("import time; time.sleep(1.2)"),
            self.assertRaisesRegex(gitdata.GitError, "too large") as too_large,
        ):
            (self.temp / "pack").write_text("some bytes")
            gitdata.clone("a/tool", str(self.temp), 5)
        errors = [too_large.exception]
        for message, code in (
            ("fatal: could not read Username for 'https://github.com'", 128),
            ("warning: filtering not recognized by server", 0),
        ):
            with (
                self.program(f"import sys; sys.stderr.write({message!r}); sys.exit({code})"),
                self.assertRaises(gitdata.GitError) as caught,
            ):
                gitdata.clone("a/tool", str(self.temp))
            errors.append(caught.exception)
        self.assertEqual([type(e) for e in errors], [gitdata.GitError] * 3)

    def test_all_threads_keep_a_pause_that_github_asks_for(self):
        busy = gitdata.TemporaryError("clone failed: The requested URL returned error: 429")
        lost = gitdata.TemporaryError("clone failed: connection reset")
        with (
            mock.patch.object(gitdata, "_next_clone", 0.0),
            mock.patch.object(gitdata, "_clone", side_effect=[busy, busy, None, lost]) as clone,
            mock.patch.object(github, "pause") as pause,
        ):
            gitdata.clone("a/tool", "x")
            self.assertEqual([round(call.args[0]) for call in pause.call_args_list[1:]], [60, 120])
            with self.assertRaisesRegex(gitdata.TemporaryError, "connection reset"):
                gitdata.clone("b/tool", "x")
            self.assertEqual((round(pause.call_args.args[0]), clone.call_count), (120, 4))


class SnapshotTest(unittest.TestCase):
    def test_a_git_that_was_ended_from_outside_is_no_short_history(self):
        def ends_with(message):
            def records(*_):
                yield b"a" * 40 + b" 1796000000"
                raise gitdata.TemporaryError(message)

            return mock.patch.object(gitdata, "records", records)

        with ends_with("reading the repository took too long"):
            self.assertEqual(gitdata._history("folder"), ({"a" * 40: None}, {}, set(), False))
        with ends_with("git stopped with code 9"), self.assertRaises(gitdata.TemporaryError):
            gitdata._history("folder")

    def test_a_lost_connection_is_temporary(self):
        nowhere = {"HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
        with mock.patch.dict(os.environ, nowhere), self.assertRaises(gitdata.TemporaryError):
            gitdata.snapshot("a/tool")

    def test_a_folder_that_cannot_be_deleted_is_left_behind(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gitdata.time, "sleep"):
            with mock.patch.object(gitdata.shutil, "rmtree", side_effect=PermissionError) as rmtree:
                gitdata._remove(folder)
        self.assertGreater(rmtree.call_count, 2)

    def test_a_folder_is_deleted_without_a_pause(self):
        folder = tempfile.mkdtemp()
        with mock.patch.object(gitdata.time, "sleep") as sleep:
            gitdata._remove(folder)
            self.assertFalse(os.path.exists(folder))
            gitdata._remove(folder)  # git removes it itself if a clone fails
        self.assertEqual(sleep.call_args_list, [mock.call(0)] * 2)


if __name__ == "__main__":
    unittest.main()
