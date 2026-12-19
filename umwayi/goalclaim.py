"""Who owns a goal (G-0352). The Mac and Modal push to the same repo, so the repo says which side runs a goal.

With the word `UMWAYI_CLAIM=1` in the environment (the Modal container and the driver set it), a side makes a CLAIM before
it starts a goal: it pushes one new branch, `umwayi/claim/G-NNNN`. A push that makes a branch that exists is refused, so
the check and the claim are one step. The branch holds one commit whose message names the goal, the side, the time and
the run, and nothing else. A side whose push is refused reads that message, says who holds the goal, and does not start it.
A claim of the same side is its own, so a re run goes on. With the word unset nothing here runs and nothing changes.

* FAIL CLOSED: any failure of a GitHub call (no network, no token, a refusal for another reason than "exists") means the
  goal is not started, and one line says so. No line holds a value of the environment.
* STALE: a claim older than `STALE_CLAIM_S`, whose goal has no newer commit on a task branch, may be taken over by the
  other side: the old claim is deleted only while it still is that commit, then claimed again, and only a win counts.
* RELEASE: the branch is deleted when the goal is done or stopped. A failed delete is ignored (a stale claim ends itself).
* ENCRYPTION (`UMWAYI_CLAIM_ENCRYPT=1`, default off) asks for a private note on the claim, encrypted with git-crypt. This
  module only CHECKS whether git-crypt is set up here, and never runs `git-crypt unlock`, reads or writes a key. The note
  itself is NOT built: git is started here with no standard input, so a tree with one encrypted file cannot be made. With
  the option on, the claim is refused, with a line that says which of the two it was. Nothing is ever pushed in plain text.

Every git call goes through `goalgit._spawn` (no shell, a clean environment, a time limit); a push or a read of the remote
asks for `home=True`, as `goal publish` does, so the credential helper finds the token that `spawn_env` passes on.
"""
from __future__ import annotations

import os
import re
import calendar
import time
from typing import NamedTuple

from umwayi import anyproject, goalgit as gg, goalpush
from umwayi.errors import UmwayiError

CLAIM_ENV = "UMWAYI_CLAIM"
ENCRYPT_ENV = "UMWAYI_CLAIM_ENCRYPT"
SIDE_ENV = "UMWAYI_QUEUE_SIDE"  # the side letter of PR 518 (`M` on Modal); unset on the Mac
STALE_CLAIM_S = 21600  # six hours: the interval of the Modal schedule
REF_PREFIX = "umwayi/claim/"
LOCAL_CLAIMS = "refs/umwayi-claims/"  # where a fetched claim is read, never pushed

_GOAL = re.compile(r"G-[A-Z]?[0-9]{4,6}")
_RUN = re.compile(r"[a-z0-9-]{1,40}")
_SIDE = re.compile(r"M|mac|[A-Z]")
_MESSAGE = re.compile(r"umwayi claim (G-[A-Z]?[0-9]{4,6}) side=(mac|[A-Z]) at=([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) "
                      r"run=([a-z0-9-]{1,40})")
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_IDENT = ("-c", "user.name=umwayi-os claim", "-c", "user.email=umwayi-os@invalid")
_QUIET = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")

NOT_READY = "claim encryption was asked for but git-crypt is not ready here, so the claim was not made"
NOT_BUILT = ("claim encryption was asked for and git-crypt is ready here, but the encrypted note is not built yet, so the claim was "
             "not made")

OFF, WON, OWN, HELD, FAILED = "off", "won", "own", "held", "failed"
_WON_HERE: set = set()  # (root, goal) this process claimed or found its own: asked of the remote once
_RELEASED: set = set()


class Result(NamedTuple):
    state: str
    line: str

    @property
    def proceed(self) -> bool:
        return self.state in (OFF, WON, OWN)


def enabled(environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return environ.get(CLAIM_ENV) == "1"


def encrypting(environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return environ.get(ENCRYPT_ENV) == "1"


def side_word(environ=None) -> str:
    """`M` for Modal (any one capital letter of the side word), `mac` for the Mac. Pure."""
    environ = os.environ if environ is None else environ
    value = environ.get(SIDE_ENV, "")
    return value if re.fullmatch(r"[A-Z]", value) else "mac"


def claim_message(goal: str, side: str, when: str, run: str) -> str:
    return f"umwayi claim {goal} side={side} at={when} run={run}"


def parse_message(text: str):
    """(goal, side, when, run) of a claim message, or None for any other text. Pure."""
    m = _MESSAGE.fullmatch((text or "").strip())
    return m.groups() if m else None


def _epoch(when: str) -> float:
    return float(calendar.timegm(time.strptime(when, "%Y-%m-%dT%H:%M:%SZ")))


def _utc(now: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def _ref(goal: str) -> str:
    return "refs/heads/" + REF_PREFIX + goal


def _argv(directory: str, *words, gh=None) -> list:
    return ["git", *goalpush.credential_args(gh), *_QUIET, "-C", directory, *words]


class _Fault(Exception):
    """A GitHub or git call that could not be made: the goal is not started."""


def _call(git, argv, home=False):
    try:
        code, out = git(argv, home)
    except (gg.GitError, OSError, ValueError):
        raise _Fault("git could not be run") from None
    return code, out.decode("utf-8", "replace").strip()


def _read_claim(git, directory, remote, goal, gh):
    """(sha, parsed message) of the claim branch on the remote, (None, None) when there is none. _Fault when it cannot be told."""
    code, out = _call(git, _argv(directory, "ls-remote", "--refs", remote, _ref(goal), gh=gh), home=True)
    if code != 0:
        raise _Fault("the remote could not be read")
    line = out.split("\n")[0].split("\t") if out else []
    if not line or not line[0]:
        return None, None
    sha = line[0]
    if not _SHA.fullmatch(sha):
        raise _Fault("the remote answered in a shape that is not read")
    local = LOCAL_CLAIMS + goal
    code, _ = _call(git, _argv(directory, "fetch", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no", remote,
                               f"+{_ref(goal)}:{local}", gh=gh), home=True)
    if code != 0:
        raise _Fault("the claim could not be fetched")
    code, text = _call(git, _argv(directory, "--no-replace-objects", "log", "-1", "--no-show-signature", "--format=%B", local))
    return sha, (parse_message(text) if code == 0 else None)


def _newest_task_commit(git, directory, remote, goal, prefix, gh):
    """The committer time of the newest commit on a pushed task branch of the goal, or 0.0 when there is none. _Fault when unread."""
    pattern = f"refs/heads/{prefix}{goal.lower()}-t-*"
    code, out = _call(git, _argv(directory, "ls-remote", "--refs", remote, pattern, gh=gh), home=True)
    if code != 0:
        raise _Fault("the task branches could not be read")
    names = [ln.split("\t")[1] for ln in out.split("\n") if "\t" in ln]
    if not names:
        return 0.0
    spec = [f"+{n}:{LOCAL_CLAIMS}tasks/{i}" for i, n in enumerate(names[:20])]
    code, _ = _call(git, _argv(directory, "fetch", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no", remote, *spec,
                               gh=gh), home=True)
    if code != 0:
        raise _Fault("the task branches could not be fetched")
    code, text = _call(git, _argv(directory, "for-each-ref", "--format=%(committerdate:unix)", LOCAL_CLAIMS + "tasks/"))
    if code != 0:
        raise _Fault("the task branches could not be read")
    times = [float(t) for t in text.split() if t.isdigit()]
    return max(times) if times else 0.0


def _make_commit(git, directory, message):
    code, head = _call(git, _argv(directory, "rev-parse", "--verify", "HEAD^{commit}"))
    code2, tree = _call(git, _argv(directory, "rev-parse", "--verify", "HEAD^{tree}"))
    if code != 0 or code2 != 0 or not _SHA.fullmatch(head) or not _SHA.fullmatch(tree):
        raise _Fault("the root has no commit to claim from")
    code, sha = _call(git, _argv(directory, *_IDENT, "commit-tree", tree, "-p", head, "-m", message))
    if code != 0 or not _SHA.fullmatch(sha):
        raise _Fault("the claim commit could not be made")
    return sha


def _push_new(git, directory, remote, goal, sha, gh) -> bool:
    code, _ = _call(git, _argv(directory, "push", "--no-follow-tags", "--recurse-submodules=no", remote,
                               f"{sha}:{_ref(goal)}", gh=gh), home=True)
    return code == 0


def _git_crypt_ready(git, directory) -> bool:
    """True when this repo's config names the git-crypt filter. A check only: no key is read, nothing is unlocked."""
    code, _ = _call(git, _argv(directory, "config", "--get", "filter.git-crypt.clean"))
    return code == 0


def claim(root, goal: str, run_id: str = "run", environ=None, now=None, git=None, gh=None) -> Result:
    """Make the claim of `goal`, or find out who holds it. `proceed` is True only for OFF, WON and OWN."""
    environ = os.environ if environ is None else environ
    if not enabled(environ):
        return Result(OFF, "")
    git = git or gg._spawn
    if gh is None:
        gh = goalpush._gh_path()
    now = time.time() if now is None else now
    side = side_word(environ)
    run = run_id if isinstance(run_id, str) and _RUN.fullmatch(run_id) else "run"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal)):
        return Result(FAILED, "The claim was not made: the goal id is not in its shape, so the goal is not started.")
    key = (str(root), goal)
    if key in _WON_HERE:
        return Result(OWN, "")
    try:
        directory = gg.real_root(root)
        remote = anyproject.remote(root)
        prefix = anyproject.branch_prefix(root)
    except (UmwayiError, ValueError, OSError):
        return Result(FAILED, f"Goal {goal} is not started: the claim could not find the project's remote.")
    try:
        if encrypting(environ):
            if not _git_crypt_ready(git, directory):
                return Result(FAILED, f"Goal {goal} is not started: {NOT_READY}.")
            return Result(FAILED, f"Goal {goal} is not started: {NOT_BUILT}.")
        message = claim_message(goal, side, _utc(now), run)
        sha = _make_commit(git, directory, message)
        if _push_new(git, directory, remote, goal, sha, gh):
            _WON_HERE.add(key)
            return Result(WON, f"Goal {goal} is claimed by this side ({side}).")
        held_sha, held = _read_claim(git, directory, remote, goal, gh)
        if held_sha is None:  # refused, and no claim to read: not "exists", so it is a fault
            raise _Fault("the push of the claim was refused")
        if held is None:
            return Result(HELD, f"Goal {goal} is claimed by another side (its claim cannot be read), so this side does not start it.")
        _g, holder, since, _r = held
        if holder == side:
            _WON_HERE.add(key)
            return Result(OWN, f"Goal {goal} is already claimed by this side ({side}) since {since}, so it goes on.")
        newest = max(_epoch(since), _newest_task_commit(git, directory, remote, goal, prefix, gh))
        if now - newest <= STALE_CLAIM_S:
            return Result(HELD, f"Goal {goal} is claimed by {holder} since {since}, so this side does not start it.")
        code, _ = _call(git, _argv(directory, "push", "--no-follow-tags", "--recurse-submodules=no",
                                   f"--force-with-lease={_ref(goal)}:{held_sha}", remote, f":{_ref(goal)}", gh=gh), home=True)
        if code != 0 or not _push_new(git, directory, remote, goal, sha, gh):
            return Result(HELD, f"Goal {goal} is claimed by {holder} since {since}; the stale claim could not be taken over, so "
                                "this side does not start it.")
        _WON_HERE.add(key)
        return Result(WON, f"Goal {goal}: the claim of {holder} from {since} was older than {STALE_CLAIM_S // 3600} hours with no "
                           f"newer task commit, so this side ({side}) took it over.")
    except _Fault as fault:
        return Result(FAILED, f"Goal {goal} is not started: the claim could not be made ({fault}).")


def release(root, goal: str, environ=None, git=None, gh=None) -> bool:
    """Delete the claim branch of `goal` when it names this side. True when it is gone; a failure of any kind is False and
    is ignored by the caller. Once per process and goal."""
    environ = os.environ if environ is None else environ
    if not enabled(environ) or not (isinstance(goal, str) and _GOAL.fullmatch(goal)):
        return False
    key = (str(root), goal)
    if key in _RELEASED:
        return False
    _RELEASED.add(key)
    git = git or gg._spawn
    if gh is None:
        gh = goalpush._gh_path()
    try:
        directory = gg.real_root(root)
        remote = anyproject.remote(root)
        sha, held = _read_claim(git, directory, remote, goal, gh)
        if sha is None or held is None or held[1] != side_word(environ):
            return False
        code, _ = _call(git, _argv(directory, "push", "--no-follow-tags", "--recurse-submodules=no",
                                   f"--force-with-lease={_ref(goal)}:{sha}", remote, f":{_ref(goal)}", gh=gh), home=True)
        _WON_HERE.discard(key)
        return code == 0
    except (_Fault, UmwayiError, ValueError, OSError):
        return False
