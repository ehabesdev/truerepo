"""Commit and folder metadata of untrusted repositories.

Clones are bare and filtered: commits and folder listings arrive, file contents
do not. Nothing is checked out or run. Every step has a time, size and memory limit.
"""

import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from . import github

if os.name == "nt":
    import ctypes  # some Pythons on Linux are built without it

# git lists all files of a commit in memory before it prints the first one, so a
# tiny hostile repository can fill the memory. Where git's memory cannot be
# limited (macOS), only a short time limit helps.
CAN_LIMIT_MEMORY = sys.platform == "linux" or (os.name == "nt" and sys.maxsize > 2**32)
GIT_MEMORY = 1 << 30
CLONE_SECONDS = 180
CLONE_BYTES = 300 << 20
SMALL_CLONE_BYTES = 10 << 20  # enough for every small lookalike of a very large project
LOG_SECONDS = 40 if CAN_LIMIT_MEMORY else 4
MAX_FILES = 500_000
MAX_RECORDS = 2_000_000
LIST_BYTES = 64 << 20
LOG_BYTES = 256 << 20
GIT_EPOCH = 1_112_918_400  # April 2005: no real commit is older

_next_clone = 0.0  # time.monotonic() before which GitHub wants no more clones

# Otherwise Windows starts a git.exe or taskkill.exe from the current folder before the real one.
os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"

_FLAGS = [
    "-c", f"core.hooksPath={os.devnull}", "-c", "credential.helper=",
    "-c", "gc.auto=0", "-c", "maintenance.auto=false",
    "-c", "pack.threads=4",  # on computers with many processors git would exceed GIT_MEMORY
    "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=30",
]  # fmt: skip
_LOG = [
    "log", "--root", "-c", "--raw", "-z", "--no-abbrev", "--no-renames", "--no-mailmap",
    "--no-show-signature", "--no-color", "--no-decorate", "--no-notes",
    "--format=tformat:%H %ct",
]  # fmt: skip


class GitError(RuntimeError):
    """A repository cannot be judged, and trying again would not help."""


class TemporaryError(GitError):
    """This attempt failed, but the next one may work. Never remember it."""


@dataclass
class Snapshot:
    object_format: str = "sha1"
    head: str = ""
    files: dict = field(default_factory=dict)  # path -> blob id, default branch
    submodules: int = 0
    commits: dict = field(default_factory=dict)  # default branch: commit id -> date or None
    other_commits: list = field(default_factory=list)  # ids from other branches and tags
    blobs: dict = field(default_factory=dict)  # blob id -> earliest date or None, everywhere
    past_paths: list = field(default_factory=list)  # paths in history, not in files
    tags: int = 0
    replaced_history: bool = False  # an older tag shares no commit with the default branch
    earlier_folders: list = field(default_factory=list)  # top folders of that tag
    subjects: list = field(default_factory=list)  # titles of the newest commits
    history_complete: bool = True  # if False, blobs and past_paths miss some, and have no dates
    timed_out: bool = False  # only the newest version was read, but the next attempt may read all

    @property
    def first_commit(self):
        return min((date for date in self.commits.values() if date), default=None)

    def commit_at(self, moment):
        """The newest commit of the default branch up to a moment, or None."""
        dated = [(date, commit) for commit, date in self.commits.items() if date]
        return max((d for d in dated if d[0] <= moment), default=(None, None))[1]


def iso(seconds):
    """Format like GitHub does. datetime.fromtimestamp fails on odd values on Windows."""
    moment = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch(text):
    """The reverse of iso()."""
    moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _environment(network):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith("GIT_") and k.upper() != "SSH_ASKPASS"
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ASKPASS="",  # set but empty: otherwise an editor may show a login window
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="https" if network else "none",
        LC_ALL="C",
    )
    return env


def _kill_tree(process):
    """git starts helpers, and killing only the parent leaves them running."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # macOS: no permission for an ended git
            pass
    process.kill()


@lru_cache(maxsize=None)
def _job():
    """A Windows job: limits the memory of each git process, and ends them all with Python."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    limits = (ctypes.c_uint64 * 18)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    limits[2], limits[14] = 0x2100, GIT_MEMORY  # KILL_ON_JOB_CLOSE and PROCESS_MEMORY
    kernel.SetInformationJobObject(job, 9, limits, ctypes.sizeof(limits))
    return job


def _limit_memory(process):
    if sys.platform == "linux":
        import resource

        try:  # RLIMIT_AS would also count the address space that threads only reserve
            resource.prlimit(process.pid, resource.RLIMIT_DATA, (GIT_MEMORY, GIT_MEMORY))
        except ProcessLookupError:  # it has already finished
            pass
    elif CAN_LIMIT_MEMORY:
        handle = ctypes.c_void_p(int(process._handle))
        ctypes.WinDLL("kernel32").AssignProcessToJobObject(_job(), handle)


@lru_cache(maxsize=None)
def _git():
    """The real git. On Windows the PATH often has a launcher, whose child escapes the limits."""

    def run(*command):
        return subprocess.run(command, env=_environment(False), capture_output=True)

    path = os.path.join(os.fsdecode(run("git", "--exec-path").stdout.strip()), "git.exe")
    return path if os.path.exists(path) and run(path, "--version").returncode == 0 else "git"


def _start(args, network, **options):
    if os.name == "nt":
        # Ctrl+C and a closed window are for us only: a killed git looks like an odd repository.
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        options["start_new_session"] = True
    process = subprocess.Popen(
        [_git(), *_FLAGS, *args], env=_environment(network), stdin=subprocess.DEVNULL, **options
    )
    try:
        _limit_memory(process)
    except BaseException:
        _kill_tree(process)
        raise
    return process


def _folder_bytes(folder):
    total = 0
    for root, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.stat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def _ask_github(command, *args):
    """Run a git command that needs the network. If GitHub asks for a pause, all workers keep it."""
    global _next_clone
    for attempt in range(github.MAX_ATTEMPTS):
        github.pause(_next_clone - time.monotonic())
        try:
            return command(*args)
        except TemporaryError as error:
            if "error: 429" not in str(error):
                raise
            _next_clone = max(_next_clone, time.monotonic() + 60 * 2**attempt)
    raise TemporaryError("GitHub allows no more clones for now")


def _online(args, folder, limit, expected=(0,)):
    """Run git with network access. Return its exit code and what it said."""
    with tempfile.TemporaryFile() as errors:
        process = _start(args, True, stdout=subprocess.DEVNULL, stderr=errors)
        deadline = time.monotonic() + CLONE_SECONDS
        try:
            while True:
                try:
                    process.wait(0.5)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if github.stopping.is_set():
                    raise TemporaryError("stopped")
                if time.monotonic() > deadline:
                    raise TemporaryError("clone took too long")
                if _folder_bytes(folder) > limit:
                    raise GitError("repository history is too large")
        finally:
            _kill_tree(process)
            process.wait()
        errors.seek(0)
        message = errors.read(4000).decode("utf-8", "replace").strip()
    if process.returncode not in expected:
        if re.search(r"could not read Username|Authentication failed|not found", message):
            raise GitError("repository is gone or private")
        raise TemporaryError(f"clone failed: {message[:200]}")
    return process.returncode, message


def _clone(full_name, folder, limit, *options):
    args = ["clone", "-q", "--bare", "--template=", "--filter=blob:none", *options, "--"]
    _, message = _online([*args, f"https://github.com/{full_name}", folder], folder, limit)
    if "filtering not recognized" in message:
        raise GitError("server ignored the metadata-only filter")


def clone(full_name, folder, limit=None, *options):
    """Clone commits and folder listings, but no file contents."""
    _ask_github(_clone, full_name, folder, limit or CLONE_BYTES, *options)


def _has_tags(folder):
    args = [f"--git-dir={folder}", "ls-remote", "--tags", "--exit-code", "origin"]
    return _online(args, folder, CLONE_BYTES, expected=(0, 2))[0] == 0  # 2 means none


def records(folder, args, seconds=60, limit=MAX_RECORDS, size=LOG_BYTES):
    """Yield NUL-separated output records, bounded in time, number and bytes."""
    too_slow = threading.Event()

    def stop():
        too_slow.set()
        _kill_tree(process)

    with tempfile.TemporaryFile() as errors:
        process = _start([f"--git-dir={folder}", *args], False, stdout=subprocess.PIPE, stderr=errors)
        timer = threading.Timer(seconds, stop)
        timer.start()
        finished, rest = False, b""
        try:
            while chunk := process.stdout.read1(1 << 16):
                *parts, rest = (rest + chunk).split(b"\0")
                rest = rest[: 1 << 16]  # no real record is longer, and joining gets ever slower
                yield from parts
                limit, size = limit - len(parts), size - len(chunk)
                if limit < 0 or size < 0:
                    raise GitError("too many records")
            finished = True
        finally:
            timer.cancel()
            if not finished:
                _kill_tree(process)
            process.stdout.close()
            code = process.wait()
        if too_slow.is_set():
            raise TemporaryError("reading the repository took too long")
        if code:
            errors.seek(0)
            message = errors.read(500).decode("utf-8", "replace").strip()
            if not message:  # git explains its own errors, so something else ended it
                raise TemporaryError(f"git stopped with code {code}")
            raise GitError(message)
        if rest.strip():
            raise GitError("incomplete git output")


def _files(folder, revision):
    files, submodules = {}, 0
    args = ["ls-tree", "-r", "-z", "--full-tree", revision]
    for record in records(folder, args, limit=MAX_FILES, size=LIST_BYTES):
        meta, path = record.split(b"\t", 1)
        mode, _, blob = meta.split(b" ")
        if mode == b"160000":
            submodules += 1
        else:
            files[path.decode("utf-8", "surrogateescape")] = blob.decode()
    return files, submodules


def _date(raw):
    """Return a commit date, or None if it cannot be true."""
    if not re.fullmatch(rb"\d{1,11}", raw):
        return None
    value = int(raw)
    return value if GIT_EPOCH <= value <= time.time() + 86_400 else None


def _history(folder):
    """Return {commit: date}, {blob: earliest date}, paths and whether that is all.

    Covers every branch and tag. A history that is too long keeps the part that was
    read, but no dates: git prints new commits first, so the oldest ones are missing.
    """
    commits, blobs, paths, date = {}, {}, set(), None
    stream = records(folder, [*_LOG, "--all"], LOG_SECONDS, MAX_RECORDS)
    try:
        for token in stream:
            token = token.lstrip(b"\n")
            if not token:
                continue
            if token.startswith(b":"):
                parents = len(token) - len(token.lstrip(b":"))
                fields = token[parents:].split(b" ")
                path = next(stream, b"").decode("utf-8", "surrogateescape")
                mode, blob = fields[parents], fields[2 * parents + 1].decode()
                if mode in (b"000000", b"160000"):
                    continue
                paths.add(path)
                earlier = blobs.get(blob)
                if blob not in blobs or (date and (earlier is None or date < earlier)):
                    blobs[blob] = date
            else:
                commit, _, raw = token.partition(b" ")
                date = _date(raw)
                commits[commit.decode()] = date
    except GitError as error:
        if isinstance(error, TemporaryError) and "too long" not in str(error):
            raise  # something else ended git, so the next attempt may read everything
        return dict.fromkeys(commits), dict.fromkeys(blobs), paths, False
    return commits, blobs, paths, True


def _commits(folder, revisions):
    """Return {commit: date}, newest first. Unlike _history(), this short list is always complete."""
    listed = records(folder, ["log", "-z", "--no-mailmap", "--format=%H %ct", revisions])
    pairs = (record.strip().partition(b" ") for record in listed)
    return {commit.decode(): _date(raw) for commit, _, raw in pairs if commit}


def _read_tags(folder, snap, dates):
    """Count the tags and notice an older history that the default branch replaced."""
    form = "%(objecttype) %(objectname) %(*objecttype) %(*objectname)%00"
    listed = [
        record.split()
        for record in records(folder, ["tag", "--sort=creatordate", f"--format={form}"])
        if record.strip()
    ]
    snap.tags = len(listed)
    # A tag may also name a file or a folder. Annotated tags name their target last.
    tagged = [t[-1].decode() for t in listed if t[-2] == b"commit"]
    if not tagged or not snap.first_commit:
        return
    date = dates.get(tagged[0])
    if date and date < snap.first_commit and not _commits(folder, "--tags").keys() & snap.commits.keys():
        snap.replaced_history = True
        earlier, _ = _files(folder, tagged[0])
        snap.earlier_folders = sorted({p.split("/")[0] for p in earlier if "/" in p})[:12]


def _read_subjects(folder, snap, _):
    newest = ["log", "-z", "--no-mailmap", "--format=%s", "-n", "60", "HEAD"]
    snap.subjects = [
        s.strip().decode("utf-8", "replace")[:200] for s in records(folder, newest) if s.strip()
    ]


def read(folder):
    """Build a Snapshot from a clone made by clone()."""
    snap = Snapshot()
    try:
        snap.commits = _commits(folder, "HEAD")
    except GitError as error:
        if "'HEAD'" not in str(error):
            raise
        if any(records(folder, ["for-each-ref", "--count=1", "--format=%(refname)%00"])):
            raise GitError("repository has no default branch") from None
        return snap  # nothing was ever pushed
    snap.head = next(iter(snap.commits))
    snap.object_format = "sha256" if len(snap.head) == 64 else "sha1"
    snap.files, snap.submodules = _files(folder, "HEAD")
    if os.path.exists(os.path.join(folder, "shallow")):  # snapshot() fetched one commit only
        snap.commits, snap.blobs = {snap.head: None}, dict.fromkeys(snap.files.values())
        snap.tags, snap.history_complete = int(_ask_github(_has_tags, folder)), False
        return snap

    dates, snap.blobs, paths, snap.history_complete = _history(folder)
    snap.other_commits = [commit for commit in dates if commit not in snap.commits]
    snap.past_paths = sorted(paths - snap.files.keys())
    for blob in snap.files.values():
        snap.blobs.setdefault(blob, None)
    for step in (_read_tags, _read_subjects):
        try:
            step(folder, snap, dates)
        except TemporaryError:
            raise
        except GitError:  # odd tags or titles must not keep a repository from being judged
            pass
    return snap


def _remove(folder):
    def retry(function, path, _):
        os.chmod(path, stat.S_IWRITE)  # git marks its pack files read-only
        function(path)

    handler = "onexc" if sys.version_info >= (3, 12) else "onerror"
    for delay in (0, 0.5, 1, 2, 4):  # a killed helper or a virus scanner may hold a file
        time.sleep(delay)
        if not os.path.exists(folder):  # git removes it itself if a clone fails
            return
        try:
            return shutil.rmtree(folder, **{handler: retry})
        except OSError:
            pass


def snapshot(full_name, limit=None):
    """Clone, read and delete. Raises GitError with a reason if any step fails.

    If the history is larger than limit or takes too long, only the newest version is read.
    """
    parent = tempfile.mkdtemp(prefix="truerepo-")
    # A clone that stalled is tried once more, because perhaps only the network paused.
    attempts, late = [(limit,), (limit,), (CLONE_BYTES, "--depth=1")], False
    try:
        while True:
            # Fixed folder names: some repository names are not valid on Windows.
            folder = os.path.join(parent, str(len(attempts)))
            try:
                clone(full_name, folder, *attempts.pop(0))
                break
            except GitError as error:
                if not attempts or not re.search("too (?:large|long|slow)", str(error)):
                    raise
                if "too slow" not in str(error):  # it would become too large or take too long again
                    del attempts[:-1]
                late = isinstance(error, TemporaryError)
            _remove(folder)
        snap = read(folder)
        snap.timed_out = late and not attempts
        return snap
    finally:
        _remove(parent)
