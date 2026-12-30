"""Runs the steps of one container for one project: take the lease, restore the snapshot, run the driver as the project's user, save a snapshot, release the lease.

What one container does for one project (G-0256 T-03): the steps around the driver, as root. No `modal` here, so it
is tested as it is; `modal_projects.py` only gives it the Volume's folder and the Volume's commit and reload.

In order: take the project's lease (a second container for the same project does nothing); unpack the newest good
snapshot when the container is fresh; make the project's Linux user and give it its home (mode 0700: no other project
reads it); copy the owner's stop flag from the Volume into the home; run the driver as that user with a short list of
environment variables; keep the stop flag in step while it runs; write the next snapshot, commit, give the lease back.

The environment of the driver is built from nothing: a path, the home, and the variables of PASSED_ON that are set.
Their names are fixed here and their values are never printed.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import uuid

from deploy import driver, logins as login_store, seed, sessionstore, snapshot
from umwayi import muse as muse_route
from umwayi import routeplatform

TOOL = driver.TOOL
LABEL = "cooperative"
# No API key of any kind is passed on to a container as an environment variable, and none is read from one (G-0304 PR 4, the owner 2026-12-17: every helper
# is a signed-in CLI on a subscription). `MUSE_API_KEY` never worked (muse reads `META_API_KEY`, and `child_env` of
# umwayi/muse.py removes every such name before a Muse start). `CLAUDE_CODE_OAUTH_TOKEN` is not an API key: it is the
# subscription token that `claude setup-token` prints, set from the Secret umwayi-cli-signin. `child_environ` also drops
# any name `muse.is_key_variable` calls a key variable, so a later addition cannot leak one.
CHILD_TOKEN_NAMES = ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")  # G-0374: the token names a `goal next` child may be given (deploy/seedqueue.py)
PASSED_ON = ("GH_TOKEN", "NTFY_TOPIC", "NTFY_SERVER", "UMWAYI_BLOCKLIST", "CLAUDE_CODE_OAUTH_TOKEN")
QUEUE_SIDE_ENV, QUEUE_SIDE = "UMWAYI_QUEUE_SIDE", "M"  # a word, never a secret (umwayi/taskqueue.py side_letter)
HELPER_VARS = ("CLAUDE_CODE_OAUTH_TOKEN",)  # the one sign-in variable a CLI takes for a subscription, by name
# G-0310 point 5: the subscription token is the admin's only. A project whose owner is not the admin gets no such variable,
# in its environment or in its status command. The admin's user id is not in this repo: the owner puts it in the Secret
# umwayi-cli-signin under this name. With the name unset, or an owner that differs, or no owner, no project gets the token.
ADMIN_OWNER_ENV = "UMWAYI_ADMIN_OWNER"
HELPER_COMMANDS = ("claude", "muse", "opencode", "codex", "copilot", "kimi", "amp", "droid", "vibe", "agy")
# A helper's own read only status command, a fixed argument list from the help of the installed CLI. It exits 0 when
# signed in. Its output is thrown away: only the exit code is read. A helper not named here has no status command
# (opencode: `auth list` exits 0 with no account; the route CLIs: none was read) and is reported as
# `sign_in_unchecked`, never as signed in.
STATUS_COMMANDS = {"claude": ("auth", "status"), "codex": ("login", "status"), "muse": ("usage",)}
PANEL_HELPERS = ("claude", "muse", "opencode")  # Q-1254: only the fallback, when the project's panel names cannot be read; see panel_helpers_of
USAGE_RETRIES = 2  # G-0681e (e2e33 A2): extra asks of a failed `muse usage` refresh before the state stays not_known
USAGE_RETRY_S = 3  # the wait between those asks (a real run only)
STATUS_S = 60  # a status command starts no model turn and must answer within this
UNCHECKED = "sign_in_unchecked"
HELPER_MISSING, NO_SIGN_IN = "helper_missing", "no_sign_in_variable"
MARGIN_S = 600  # after the slice: the driver's own end, then the snapshot
FLAG_EVERY_S = 60
SNAPSHOT_EVERY_ENV = "UMWAYI_SNAPSHOT_EVERY_MIN"  # G-0724e (E49-02): minutes between the snapshots of a running slice
SNAPSHOT_EVERY_MIN = 10  # a container that dies loses at most this much work (it was 30 minutes; Modal preempted twice in e2e49)
SNAPSHOT_MIN_GAP_S = 60  # no snapshot before the end steps when one was written less than this ago (Flink's minimum pause between checkpoints)
_mono = time.monotonic
GIT_IDENTITY = (("user.name", "umwayi-os"), ("user.email", "umwayi-os@users.noreply.github.com"), ("init.defaultBranch", "main"))


RUNUSER_DIRS = ("/usr/sbin", "/sbin", "/usr/bin", "/bin")


def runuser_path() -> str:
    """Where `runuser` is, looked up at the time of the call, or the plain name. Python finds a bare program name on the
    PATH of the `env` it is given, and the narrow environments of a status command and a helper start (`PATH=/usr/local/bin:
    /usr/bin:/bin`) do not hold /usr/sbin, where Debian keeps `runuser`: a bare name raised FileNotFoundError for every call
    (the owner's slice of 2026-12-18, G-0330)."""
    for folder in RUNUSER_DIRS:  # a plain file check, so a test that replaces `shutil.which` does not reach this
        candidate = os.path.join(folder, "runuser")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    _note_runuser_missing()
    return "runuser"


_RUNUSER_NOTE = []  # one fixed line per process when the plain name is the fallback (G-0326 point 1 of the guide)


def _note_runuser_missing(out=None) -> None:
    """One fixed line, once per process, when `runuser` is in none of `RUNUSER_DIRS`: the plain name then fails the old way
    for a narrow PATH, and the line says why."""
    if not _RUNUSER_NOTE:
        _RUNUSER_NOTE.append(True)
        (out or (lambda text: print(text, file=sys.stderr, flush=True)))("runuser not found in known folders")


def _found(argv):
    """`argv` with a leading plain `runuser` replaced by its found path. `as_user` still builds the plain name; the two
    runners below (`_run`, `_capture`) are the only places a program is started, so the path is put in front there."""
    if argv and argv[0] == "runuser":
        return [runuser_path(), *list(argv)[1:]]
    return argv


def runuser_argv(user, argv) -> list:
    """`[runuser path, "-u", user, "--", *argv]`: the probe code starts programs with `subprocess.run` itself, which does not
    pass through `_run`, so it builds its argv with the found path here (G-0330). `as_user` keeps the plain name because
    tests pin its shape, and `_run`/`_capture` put the path in front for it."""
    return [runuser_path(), "-u", user, "--", *argv]


def fault_words(exc) -> str:
    """Why a program could not be started, as fixed words: the class name of the exception and, for an OSError, its errno
    number. Never the message text (a message can hold a path or a value)."""
    name = type(exc).__name__
    errno = getattr(exc, "errno", None) if isinstance(exc, OSError) else None
    return f"{name} errno {errno}" if errno is not None else name


RUNUSER_TERM_HOLD_S = 5  # G-0715g: how long the probe child keeps working after SIGTERM, to see whether `runuser` kills it sooner
RUNUSER_TERM_WAIT_S = 15  # G-0715g: how long the probe waits for the child to end


def runuser_term_probe(user, argv_of=None) -> dict:
    """G-0715g (guide G-0404 ask 4, Q-1578): a real `runuser` call that answers what `TERM_GRACE_S` assumes. util-linux `runuser -u` forks a watcher
    that, on SIGTERM, sends SIGTERM to the child, sleeps 2 s and sends SIGKILL (su-common.c `create_watching_parent`), so the driver may have 2 s and
    not `TERM_GRACE_S`. The child is a shell that says `seen` on SIGTERM and works `RUNUSER_TERM_HOLD_S` s more. Returns `saw_term`, `kept_hold`,
    `seconds` and `text`, one fixed sentence. Fixed words and numbers only; never raises."""
    import select
    argv_of = argv_of or runuser_argv
    hold = int(RUNUSER_TERM_HOLD_S)
    script = f"trap 'echo seen; sleep {hold}; echo held; exit 0' TERM; echo ready; while :; do sleep 0.2; done"
    proc = None
    try:
        proc = subprocess.Popen(argv_of(user, ["sh", "-c", script]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        ready = select.select([proc.stdout], [], [], 20)[0] and proc.stdout.readline().strip() == "ready"
        if not ready:
            return {"text": "runuser term probe: the child did not start"}
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=RUNUSER_TERM_WAIT_S)  # the end of the watcher, not of the pipe: a killed shell leaves its `sleep` holding the pipe open
        except subprocess.TimeoutExpired:
            pass
        seconds = round(time.monotonic() - began, 1)
        out, fd = "", proc.stdout.fileno()
        os.set_blocking(fd, False)
        try:
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                out += chunk.decode("utf-8", "replace")
        except OSError:  # nothing more to read now
            pass
        saw, kept = "seen" in out, "held" in out
        if not saw:
            text = "runuser did not pass SIGTERM on"
        elif kept:
            text = f"runuser passed SIGTERM on and the child kept its whole {hold} s"
        else:
            text = f"runuser passed SIGTERM on and the child was killed {seconds} s later"
        return {"saw_term": saw, "kept_hold": kept, "seconds": seconds, "text": text}
    except Exception as exc:  # noqa: BLE001
        return {"text": "runuser term probe could not run: " + fault_words(exc)}
    finally:
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # the child and the watcher: nothing of the probe stays
            except OSError:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.stdout.close()
            except Exception:  # noqa: BLE001
                pass


TERM_GRACE_S = 20  # G-0711d (E38-42): the wait between SIGTERM and SIGKILL when a run passes its timeout (as a pod's grace period does)


def _run(argv, **kw):
    """The exit code of `argv`. G-0711d (E38-42): with a `timeout` the child gets SIGTERM first, so the driver's handler says the end lines, and
    SIGKILL only after `TERM_GRACE_S` s; `subprocess.run(timeout=)` sent SIGKILL at once, so that handler never ran. The timeout still raises
    `subprocess.TimeoutExpired`, as before."""
    timeout = kw.pop("timeout", None)
    if timeout is None:
        return subprocess.run(_found(argv), check=False, **kw).returncode
    proc = subprocess.Popen(_found(argv), **kw)
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=TERM_GRACE_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    except BaseException:
        proc.kill()
        proc.wait()
        raise


def user_exists(name: str) -> bool:
    import pwd
    try:
        pwd.getpwnam(name)
        return True
    except KeyError:
        return False


def tagged_print(tag):
    """G-0686e: a printer whose every line is `TIME [tag] text` (`umwayi.logline.tagged`), a text of several lines line by line."""
    from umwayi import logline

    def say(line="") -> None:
        print("\n".join(logline.tagged(part, tag) for part in str(line).split("\n")), flush=True)
    return say


def say_changed(out, memo, key, text) -> None:
    """G-0660: say `text` unless it is the text last said under `key` in `memo` (a repeat with the same words adds nothing)."""
    if memo.get(key) != text:
        memo[key] = text
        out(text)


def ensure_user(project, run=_run, exists=user_exists) -> bool:
    """The project's user, its home owned by it and closed to others."""
    if not exists(project.user):
        if run(["useradd", "--no-create-home", "--home-dir", project.home, "--shell", "/bin/sh", project.user]) != 0:  # G-0660: the home exists on the Volume; makedirs below creates it, so no skel warning
            return False
    try:
        os.makedirs(project.home, exist_ok=True)
        os.chmod(project.home, 0o700)
    except OSError:
        return False
    return run(["chown", "-R", f"{project.user}:{project.user}", project.home]) == 0


def token_allowed(project, environ) -> bool:
    """True only when the project's owner is the admin named in `UMWAYI_ADMIN_OWNER`. Fails closed."""
    admin, owner = (environ or {}).get(ADMIN_OWNER_ENV), getattr(project, "owner", None)
    return bool(admin) and isinstance(owner, str) and owner == admin


def child_environ(project, environ) -> dict:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "LANG": "C.UTF-8", "PYTHONPATH": TOOL,
           "USER": project.user, "LOGNAME": project.user,
           QUEUE_SIDE_ENV: QUEUE_SIDE}  # G-0351: queue rows made in a container read Q-M0969, never the Mac's Q-0969
    for name in PASSED_ON:
        if name in HELPER_VARS and not token_allowed(project, environ):
            continue
        if environ.get(name) and not muse_route.is_key_variable(name):
            env[name] = environ[name]
    env["UMWAYI_ALL_HELPERS"] = "0" if str((environ or {}).get("UMWAYI_ALL_HELPERS", "")).strip() == "0" else "1"  # G-0451a: every helper that is on takes part in the role draws (umwayi/roleseats.py)
    env["UMWAYI_POOL"] = "0" if str((environ or {}).get("UMWAYI_POOL", "")).strip() == "0" else "1"  # G-0715l: the elastic agent pool (umwayi/pool.py); the owner's word 0 turns it off
    env["UMWAYI_PIN_MODELS"] = "0" if str((environ or {}).get("UMWAYI_PIN_MODELS", "")).strip() == "0" else "1"  # G-0452: Claude Code and Muse runs use the agent's own pin (umwayi/agents.py PIN_ENV)
    env["FACTORY_DISABLE_KEYRING"] = "1"  # G-0596: Droid keeps its sign in on disk (`~/.factory/auth.v2.file` and `.key`), not in a keyring a container lacks (a Factory CLI user thread, github.com/codeious/orca/issues/7; unverified on Modal)
    env["VIBE_TOKEN_STORE"] = "file"  # G-0596: Vibe keeps its account sign in in ~/.vibe, not the system keyring a container lacks (docs.mistral.ai config reference: keyring, file, memory)
    env["UMWAYI_CLAIM"] = "1"  # G-0352: a goal is claimed on the remote before it starts (umwayi/goalclaim.py); a word, never a value
    if token_allowed(project, environ):  # G-0402: the admin's project only; a word, never a value (umwayi/agents.py cooperative_container)
        env["UMWAYI_COOPERATIVE_CONTAINER"] = "1"
    if str((environ or {}).get("UMWAYI_SHARED_SESSIONS", "")).strip() == "1":  # G-0390: the shared session design reaches the child (a word, never a value)
        env["UMWAYI_SHARED_SESSIONS"] = "1"
    from umwayi import clienable
    env.update(clienable.passed_on(environ))  # G-0427: the CLIs the owner switched on or off reach the driver (words 0 and 1)
    return env


SIGNIN_REPAIR = {
    "claude": "run `claude setup-token` on a machine you are signed in on and put CLAUDE_CODE_OAUTH_TOKEN in the Secret "
              "umwayi-cli-signin (docs/modal-deploy.md)",
    "muse": "the owner signs in once with `muse login` in the login container (docs/modal-deploy.md)",
    "codex": "the owner signs in once with `codex login --device-auth` in the login container (docs/modal-deploy.md)",
    "opencode": "the owner signs in once with `opencode auth login` in the login container (docs/modal-deploy.md)",
    # G-0373: the real sign in words, from each CLI's own `--help` (2026-12-20). The help of droid and vibe shows no login command.
    **{name: f"the owner signs in once with `{words}` in the login container (docs/modal-deploy.md)"
       for name, words in (("copilot", "copilot login --device-code"), ("kimi", "kimi login"), ("amp", "amp login"),
                           ("agy", "agy login"))},
    **{name: f"the owner signs in once with `{name}` in the login container (its help shows no login command; docs/modal-deploy.md)"
       for name in ("droid", "vibe")},
    "bedrock": "the owner runs `aws configure` in the login container with HOME=/logins; the files in ~/.aws stay on the Volume (docs/bedrock.md)",  # G-0548
}


SIGNIN_AUTO = "shadow mode, no user: the sign in check runs again next slice by itself; a sign in that stays missing is one gap row for goal creation"


def signin_repair(project, name) -> str:
    """G-0681b (e2e33: `muse login` and `aws configure` told a person in a run with no user): in shadow mode the repair sentence is the fixed
    cause line `SIGNIN_AUTO` (an automatic retry of the check, then a gap row); elsewhere it is the owner's step in `SIGNIN_REPAIR`."""
    try:
        from umwayi import panelbackup
        if panelbackup.shadow_on(project.root):
            return SIGNIN_AUTO
    except Exception:  # noqa: BLE001  closed: the owner's step as before
        pass
    return SIGNIN_REPAIR[name]


CLAUDE_FALLBACK = ("-p", "reply ok", "--no-session-persistence")  # flags read from `claude --help` (2026-12-18); --max-turns is
# NOT in that help text, so it is not used. One short call, as the project user, bounded by FALLBACK_S.
FALLBACK_S = 90


def status_env(name, environ, project) -> dict:
    """The environment of a status command: a path, the home and, for Claude, the subscription token variable if it is set."""
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "USER": project.user,
           "LOGNAME": project.user, "LANG": "C.UTF-8"}
    for var in HELPER_VARS if name == "claude" and token_allowed(project, environ) else ():  # G-0310: the admin's project only
        if environ.get(var) and not muse_route.is_key_variable(var):
            env[var] = environ[var]
    return env


STATUS_HEAD_MAX = 120  # characters of a redacted status head
_EMAIL = re.compile(r"[^\s@:;,<>()\"']+@[^\s@:;,<>()\"']+")
_BEARER = re.compile(r"(?i)\bbearer\s+\S+")
_AFTER_WORD = re.compile(r"(?i)(\b(?:\w+[_-])?(?:token|key|secret|password)\b[^:=\n]*)[:=].*$")  # G-0379: api_key=, db-password: too
_RUN = re.compile(r"[A-Za-z0-9_\-]{20,}")
_AWS_SECRET = re.compile(r"(?<![A-Za-z0-9/+])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])")  # G-0548: an AWS secret access key, `/` and `+` break the run of 20
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")  # G-0409: a session or thread id
_LONGID = re.compile(r"\b(?:[A-Za-z]{2,10}[-_])?[0-9a-fA-F]{32,}\b")  # G-0410: hermes ids (`local-` and 64 hex), thread ids: one kept character, shown as `<id>`
_ID_MARK = "\x02"
# G-0321: the head is built from an ALLOWLIST. Only these characters survive, so a secret in a shape that no pattern knew
# cannot pass: any other character is dropped, and any run of 20 or more token characters becomes `<redacted>` whatever
# it looks like (a key, a JWT part, a long word). Three runs joined by dots (a JWT) become one placeholder.
_KEEP = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,:;-_/()'\"!?=+\x02")
_MARK = "\x00"
PLACEHOLDER = "<redacted>"


def scrub_head(text) -> str | None:
    """The first non empty line of a status command's output, cut down to the allowlist, at most STATUS_HEAD_MAX
    characters, or None when nothing is left to show. Kept: ASCII letters, digits, spaces and the punctuation of `_KEEP`.
    Removed: every other character, email addresses, `Bearer ...`, anything after a colon or equals sign that follows the
    word token, key or secret, and every run of 20 or more token characters (replaced by `<redacted>`). When the scrub
    removed more than half of the line, nothing is shown (the line was mostly a secret)."""
    if not isinstance(text, str):
        return None
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    first = "".join(c for c in first if c.isprintable())
    if not first:
        return None
    cleaned = _AFTER_WORD.sub(r"\1", first)  # the patterns see the line whole, before any character is dropped
    cleaned = _BEARER.sub("", _EMAIL.sub("", cleaned))
    cleaned = _LONGID.sub(_ID_MARK, _UUID.sub(_ID_MARK, cleaned))  # G-0409: an id is shown as `<id>` and counts as kept, so `session <id> not found` is not dropped as mostly a secret
    cleaned = "".join(c for c in cleaned if c in _KEEP)
    cleaned = _RUN.sub(_MARK, _AWS_SECRET.sub(_MARK, cleaned))
    cleaned = re.sub(_MARK + r"(?:\." + _MARK + r")+", _MARK, cleaned)
    cleaned = " ".join(cleaned.split())
    kept = len(cleaned.replace(_MARK, ""))
    whole = len(_LONGID.sub(_ID_MARK, _UUID.sub(_ID_MARK, first)))  # G-0409: an id counts as one character here, so it does not make the line look like a secret
    if not kept or (whole - kept) * 2 > whole:
        return None
    if not cleaned.replace(_ID_MARK, "").replace(_MARK, "").strip():  # G-0410: a line that is only ids or keys has no words left to show
        return None
    return cleaned.replace(_MARK, PLACEHOLDER).replace(_ID_MARK, "<id>")[:STATUS_HEAD_MAX]


OUTPUT_LINES = 3  # lines of a failed run's output that are shown, each through `scrub_head`
OUTPUT_SCAN = 8   # raw non empty lines looked at to find them (a line that was mostly a secret is skipped)


def scrub_lines(text, count=OUTPUT_LINES) -> list:
    """G-0328: up to `count` lines of `text`, each one cut down by `scrub_head` (the allowlist, at most STATUS_HEAD_MAX
    characters, nothing when the scrub removed more than half). The first OUTPUT_SCAN non empty lines are looked at in order;
    a line that has nothing left to show is skipped. A text that is not a string gives an empty list."""
    if not isinstance(text, str):
        return []
    found = []
    seen = 0
    for raw in text.splitlines():
        if not raw.strip():
            continue
        seen += 1
        if seen > OUTPUT_SCAN:
            break
        head = scrub_head(raw)
        if head:
            found.append(head)
            if len(found) >= count:
                break
    return found



REASON_MAX = 80  # characters of the scrubbed line a failed probe turn shows (G-0374, Q-1048)


_NOISE = re.compile(r"(?i)^\s*reading (additional )?(input|prompt) from stdin")  # an info line some CLIs print before the real result
_WARNING = re.compile(r"(?i)^\s*warn(ing)?\b")  # a `warning:` line is not the reason a turn failed
_ERRORISH = re.compile(r"(?i)error|fail|denied|unauthori|not (supported|available|found|allowed|signed)|invalid|refused|quota|limit|expired|permission|timed? ?out|no such|cannot|unable|missing|exception|traceback")


def _json_error(line) -> str:
    """The text of the `error` field when `line` is one JSON object that has a text one, else an empty string (G-0383)."""
    if not (isinstance(line, str) and line.lstrip().startswith("{")):
        return ""
    import json  # local: a new top line would move the line numbers that docs/modal-deploy.md names
    try:
        data = json.loads(line)
    except ValueError:
        return ""
    err = data.get("error") if isinstance(data, dict) else None
    return err.strip() if isinstance(err, str) and err.strip() else ""


def _reason_line(text) -> str:
    """G-0377 (Q-1059): the line of a failed turn worth showing: the notice lines are dropped (the codex `Reading additional input
    from stdin` hid the real error on Modal), and the first line that looks like an error wins over the first line."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip() and not _NOISE.match(ln)]
    lines = [_json_error(ln) or ln for ln in lines]  # G-0383 (Q-1112): agy prints a JSON object, its `error` field is the reason
    # G-0378 (Q-1072): the LAST error line that is not a `warning:` line (codex printed `warning: Model metadata ... not found` first and
    # its real error after it); with no such line, the first line that looks like an error, else the first line
    errors = [ln for ln in lines if _ERRORISH.search(ln) and not _WARNING.match(ln)]
    if errors:
        return errors[-1]
    return next((ln for ln in lines if _ERRORISH.search(ln)), lines[-1] if lines else "")  # G-0407: no error word anywhere: the LAST line (hermes printed its query back first)


_NAME_DROP = re.compile(r"(?i)auth|token|credential|key|secret|oauth|password")
_NAME_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}")
NAMES_MAX = 40


def names_line(label, folder) -> str | None:
    """G-0383 (Q-1111, Q-1112): `LABEL: a, b, c` with the NAMES only that sit directly in `folder` (never a file, never any text). A
    name with auth, token, credential, key, secret, oauth or password in it, or with an odd character, is left out and counted; an id
    inside a name becomes `<uuid>`. None when the folder cannot be listed."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    keep, left = [], 0
    for n in names:
        if re.fullmatch(r"[A-Za-z0-9._-]{1,80}", n) and not _NAME_DROP.search(n):
            keep.append(_NAME_ID.sub("<uuid>", n))
        else:
            left += 1
    shown = sorted(set(keep))[:NAMES_MAX]
    more = len(set(keep)) - len(shown)
    tail = ("; %d more" % more if more > 0 else "") + ("; %d left out by name" % left if left else "")
    return "%s: %s%s" % (label, ", ".join(shown) if shown else "(none)", tail)


def fault_word(exc) -> str:
    """`fault CLASS` for one helper that raised, never the text of the error. G-0383 (Q-1110): a NameError adds the name that was
    missing (`fault NameError: name 'x'`), because the sixth and seventh runs showed a bare `fault NameError` hides a bug in our own code.
    Only a plain identifier is printed, so no text of the error reaches the log."""
    word = "fault " + type(exc).__name__
    name = getattr(exc, "name", None) if isinstance(exc, NameError) else None
    if isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,40}", name):
        word += ": name '%s'" % name
    return word


def turn_reason(code, timed, text, fault="") -> str:
    """Why a probe turn failed, for one log line: `timed out` or `exit N`, then one line it printed (`_reason_line`), cut down by
    `scrub_head` (allowlist, runs of 20 or more token characters such as an id become `<redacted>`) and to REASON_MAX characters.
    G-0377 (Q-1060): `fault NAME` when the program could not be run at all (the exception class only), and `empty output` when it
    exited with nothing to read. Empty when there is nothing to say. Names and numbers only; it never shows more than one line."""
    parts = []
    if timed:
        parts.append("timed out")
    elif isinstance(code, int) and not isinstance(code, bool):
        parts.append("exit %d" % code)
    elif fault:
        parts.append(("fault " + str(fault))[:40])
    head = scrub_head(_reason_line(text)) if isinstance(text, str) else None
    if head:
        parts.append(head[:REASON_MAX])
    elif not timed and isinstance(code, int) and not isinstance(code, bool) and isinstance(text, str) and code == 0 and not text.strip():
        parts.append("empty output")
    elif not timed and isinstance(code, int) and not isinstance(code, bool) and code != 0 and isinstance(text, str) and not text.strip():
        parts.append("no output")  # G-0407: a failed exit with nothing printed is never a bare `exit 1`
    elif not timed and isinstance(code, int) and not isinstance(code, bool) and code != 0 and isinstance(text, str) and _reason_line(text):
        parts.append("no line left after the scrub")  # G-0407: it printed text, but every line was mostly a secret or a symbol
    return ": ".join(parts)


def _capture(argv, **kw):
    """Run a status command again with its output kept: `(exit code, text)`. Used only after a failed check, to show a
    redacted head of the first line (G-0323)."""
    r = subprocess.run(_found(argv), check=False, capture_output=True, text=True, errors="replace", **kw)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def status_head(name, environ, project, which=None, capture=_capture) -> str | None:
    """`exit N, status_head: "..."` for helper `name` after a failed status check, or None. Runs the same read only command
    with the same environment as `_signed_in`; a failure to run reads as nothing to show."""
    tail = STATUS_COMMANDS.get(name)
    if tail is None or project is None or capture is None:
        return None
    import shutil
    found = (which or shutil.which)(name)
    if not found:
        return None
    env = status_env(name, environ, project)
    try:
        code, text = capture(as_user(project, [found, *tail]), env=env, cwd=project.home if os.path.isdir(project.home) else None,
                             timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:  # a run that could not start: the kind, names only
        return f"could not run: {fault_words(exc)}"
    head = scrub_head(text)
    return f'exit {code}, status_head: "{head}"' if head else f"exit {code}"


TAIL_LINES = 3  # G-0681e (LV-X1): lines of a failed status command's end that are shown


def status_tail(name, environ, project, which=None, capture=_capture, count=TAIL_LINES) -> list:
    """G-0681e (ledger LV-X1): the LAST `count` non empty lines (stderr is last in the captured text) of a failed status command, each through
    `scrub_head` (the allowlist: no email, no token, no run of 20 token characters). The same read only command and environment as `status_head`.
    An empty list when nothing can be shown or the run cannot start."""
    tail = STATUS_COMMANDS.get(name)
    if tail is None or project is None or capture is None:
        return []
    import shutil
    found = (which or shutil.which)(name)
    if not found:
        return []
    try:
        _code, text = capture(as_user(project, [found, *tail]), env=status_env(name, environ, project),
                              cwd=project.home if os.path.isdir(project.home) else None, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    lines = [ln for ln in (text or "").splitlines() if ln.strip()][-count:]
    return [h for h in (scrub_head(ln) for ln in lines) if h]


OPENCODE_EXPORT = ".config/opencode/export.json"  # made once by the owner: `opencode auth export` (snapshot.LOGIN_FILES)
IMPORT_S = 60


def import_opencode(project, run, capture, out, which=None):
    """Load the owner's exported OpenCode credentials into the project user's own OpenCode database, then delete the copy.

    OpenCode keeps its login in a database that also holds session history, so the database is never copied; the owner's
    export file is (`snapshot.LOGIN_FILES`). Returns None when the file is not in the home, else the exit code of
    `opencode auth import --standalone FILE` (-1 when it could not run or ran out of time). The command runs as the project
    user with a built from nothing environment. One fixed line is printed with the exit code; on a failure also the
    scrubbed first line of its output, never the output. The copy of the export is removed in every case."""
    import shutil
    path = os.path.join(project.home, OPENCODE_EXPORT)
    if not os.path.isfile(path):
        return None
    found = (which or shutil.which)("opencode") or "opencode"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "USER": project.user, "LOGNAME": project.user,
           "LANG": "C.UTF-8"}
    argv = runuser_argv(project.user, [found, "auth", "import", "--standalone", path])  # G-0331: works with any runner
    head = fault = None
    try:
        if capture is not None:
            code, text = capture(argv, env=env, cwd=project.home, timeout=IMPORT_S, stdin=subprocess.DEVNULL)
            head = scrub_head(text) if code != 0 else None
        else:
            code = run(argv, env=env, cwd=project.home, timeout=IMPORT_S, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        code, fault = -1, fault_words(exc)
    try:
        os.remove(path)
    except OSError:
        pass
    out(f"project {project.id}: opencode credentials imported (exit {code})")
    if fault:
        out(f"project {project.id}: opencode import could not run: {fault}")
    elif isinstance(code, int) and code < 0:  # G-0331: a negative exit code is a signal, never silent
        out(f"project {project.id}: opencode import was stopped by signal {-code}")
    if code != 0 and head:
        out(f'project {project.id}: opencode import status_head: "{head}"')
    return code


CATALOG_WARM_S = 30  # G-0438: seconds `opencode models` may take at the start of a slice


def _models_run(argv, env, cwd, timeout):
    """The one start of `opencode models`: (exit code, number of output lines). The output is counted and never kept."""
    done = subprocess.run(_found(argv), env=env, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=False)
    return done.returncode, len(done.stdout.decode("utf-8", "replace").splitlines())


def warm_opencode_catalog(project, out, which=None, runner=None, clock=time.monotonic):
    """G-0438 (e2e six): `opencode acp` loads its model catalog in the background; a `session/new` that arrives first is answered with
    `CatalogNotReady`. After the import succeeded, `opencode models` is run once as the project user, so the background service
    holds the catalog before the first agent starts. One fixed line with a count; no model name. A failure or a timeout is
    printed as one line and the slice goes on. Returns the exit code, or None when it could not run."""
    found = (which or shutil.which)("opencode") or "opencode"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "USER": project.user, "LOGNAME": project.user,
           "LANG": "C.UTF-8"}
    argv = runuser_argv(project.user, [found, "models"])
    begun = clock()
    try:
        code, count = (runner or _models_run)(argv, env, project.home, CATALOG_WARM_S)
    except subprocess.TimeoutExpired:
        out(f"project {project.id}: OpenCode catalog warm up failed (exit timeout)")
        return None
    except (OSError, subprocess.SubprocessError, ValueError):
        out(f"project {project.id}: OpenCode catalog warm up failed (exit none)")
        return None
    if code != 0:
        out(f"project {project.id}: OpenCode catalog warm up failed (exit {code})")
        return code
    out(f"project {project.id}: OpenCode catalog: {count} models listed (exit {code}, {max(0, int(clock() - begun))} s)")
    return code


LINE_WARM_AGENT = "OpenCode warm up: %s %s (%d s)"  # G-0466 (e2e nine): one fixed line per OpenCode agent, ok or failed, with the seconds it took
LINE_WARM_ALL = "OpenCode warm up: %d agents ok (%d s)"  # G-0613: the ok agents of one pass in one line; a failed agent keeps its own line
LINE_WARM_NONE = "OpenCode warm up: no OpenCode agent found (%s)"


def _probe_run(argv, env, cwd, timeout):
    """G-0483: one fail fast start of a helper with a model it cannot know: its output (the list it prints), never kept."""
    done = subprocess.run(_found(argv), env=env, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=False)
    return done.stdout.decode("utf-8", "replace")


def check_agent_models(project, out, which=None, runner=None, agents_of=None, cache=None) -> int:
    """G-0483 (Q-1221): at the warm up, each `models:` entry of an agent is checked against the list its helper prints (modelcheck).
    One LOG line for each unknown name: `Models: u-droid lists mistral-5-nano, droid does not know it`. Nothing is edited and no name is
    removed. The helper is started once for each platform (`cache`), with an invalid model, which fails at once. A failure is silent.
    Returns how many lines were printed."""
    from deploy import modelcheck
    root = os.path.join(project.home, "root")
    try:
        if agents_of is not None:
            rows = list(agents_of(root))
        else:
            from pathlib import Path
            from umwayi import agents as agent_file
            rows = [(a.name, a.platform, tuple(a.models or ())) for a in agent_file.load(Path(root))]
    except Exception:  # noqa: BLE001
        return 0
    listed = {} if cache is None else cache
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "USER": project.user, "LOGNAME": project.user,
           "LANG": "C.UTF-8"}
    printed = 0
    for name, platform, models in rows:
        if platform not in modelcheck.PROBE_ARGV or not models:
            continue
        if platform not in listed:
            found = (which or shutil.which)(platform) or platform
            try:
                text = (runner or _probe_run)([found, *modelcheck.PROBE_ARGV[platform]], env, project.home, 60)
            except (subprocess.SubprocessError, OSError, ValueError):
                text = ""
            listed[platform] = modelcheck.PARSERS[platform](text)
        for bad in modelcheck.unknown(models, listed[platform]):
            out(modelcheck.line(name, platform, bad))
            printed += 1
    return printed


def warm_opencode_agents(project, out, which=None, runner=None, agents_of=None, chown=os.chown, clock=time.monotonic,
                         direct=False) -> int:
    """G-0451 point 3: an OpenCode agent runs on its OWN database (`umwayi/opencodesession.py`, `OPENCODE_DB`), so the warm up of the
    catalog fills that database, once per OpenCode agent, with the same allow listed environment as the plain warm up. G-0466: one fixed
    line per agent, `OpenCode warm up: NAME ok (N s)` or `... NAME failed (N s)`, and one line when no agent could be listed (e2e nine
    printed nothing, so a silent skip looked like a warm up that never ran). Returns how many agents were warmed.
    `UMWAYI_OPENCODE_OWN_DB=0` turns the own databases (and this warm up) off.
    G-0468 (e2e ten): the driver calls this after its seed step has placed and rewritten the root's agents.yaml (the slice start here
    ran before that file was readable). `direct` is that call: the driver already runs as the project user, so no `runuser` and no chown."""
    from umwayi import opencodesession
    if os.environ.get("UMWAYI_OPENCODE_OWN_DB") == "0":
        return 0
    root = os.path.join(project.home, "root")
    try:
        if agents_of is not None:
            names = list(agents_of(root))
        else:
            from pathlib import Path
            from umwayi import agents as agent_file
            names = [a.name for a in agent_file.load(Path(root)) if a.platform == "opencode"]
    except Exception:  # noqa: BLE001  no readable agents.yaml: nothing to warm
        out(LINE_WARM_NONE % "agents.yaml not readable")
        return 0
    if not names:
        out(LINE_WARM_NONE % "none listed")
        return 0
    found = (which or shutil.which)("opencode") or "opencode"
    done = 0
    oks = []  # G-0613: (name, seconds) of each ok agent; printed as one line when there is more than one
    for name in names:
        begun = clock()
        db = opencodesession.db_path(root, name)
        if db is None or not opencodesession.ensure_dir(root):
            out(LINE_WARM_AGENT % (name, "failed", 0))
            continue
        ids = None if direct else _user_ids(project)
        if ids is not None:
            try:
                for part in (os.path.dirname(db), os.path.dirname(os.path.dirname(db))):
                    chown(part, *ids)
            except OSError:
                pass
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "USER": project.user, "LOGNAME": project.user,
               "LANG": "C.UTF-8"}
        inner = ["env", f"OPENCODE_DB={db}", found, "models"]
        argv = inner if direct else runuser_argv(project.user, inner)
        try:
            code, _count = (runner or _models_run)(argv, env, project.home, CATALOG_WARM_S)
        except (subprocess.SubprocessError, OSError, ValueError):
            code = None
        if code != 0:
            out(LINE_WARM_AGENT % (name, "failed", max(0, int(clock() - begun))))
            continue
        oks.append((name, max(0, int(clock() - begun))))
        done += 1
    if len(oks) == 1:
        out(LINE_WARM_AGENT % (oks[0][0], "ok", oks[0][1]))
    elif oks:
        out(LINE_WARM_ALL % (len(oks), sum(sec for _n, sec in oks)))
    return done


def _user_exists(project) -> bool:
    """Whether the project's user is in the passwd file. The first sign in report of a slice runs before `ensure_user`, so on a
    new container the user is not there yet and `runuser` fails for that reason alone (Q-0900)."""
    import pwd
    try:
        pwd.getpwnam(project.user)
        return True
    except KeyError:
        return False


def _signed_in(name, environ, project=None, which=None, run=_run, notes=None, fallback=None) -> bool | None:
    """Whether helper `name` is signed in, by its own status command. None for a helper with no status command
    (`sign_in_unchecked`). True or False otherwise; only the exit code is read, never any output or value.

    The command runs as the project's user with an environment built from nothing: a path, the home and, for Claude,
    the subscription token variable if it is set. It never gets a key variable. Without a project and a runner (older
    callers, tests) the check runs nothing and the helper counts as not signed in. A missing command, a missing home,
    a refused run and a late answer all read as not signed in, never as an error.

    `fallback` is a dict held by one slice: the Claude fallback call (a real model call) runs at most once there, and a
    later check in the same slice gets the answer of the first (G-0321). With None there is no cap."""
    tail = STATUS_COMMANDS.get(name)
    if tail is None:
        return None
    if project is None or run is None:
        return False
    import shutil
    found = (which or shutil.which)(name)
    if not found:
        return False
    if run is _run and not _user_exists(project):  # a real run before the user exists: no false answer, no fallback call
        if notes is not None:
            notes[f"{name}_deferred"] = True
        return False
    env = status_env(name, environ, project)
    cwd = project.home if os.path.isdir(project.home) else None
    try:
        if run(as_user(project, [found, *tail]), env=env, cwd=cwd, timeout=STATUS_S, stdin=subprocess.DEVNULL,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            return True
        if name == "claude" and HELPER_VARS[0] in env:  # the token is there but `auth status` failed: one bounded call
            if fallback is not None and "ok" in fallback:  # already asked in this slice: the same answer, no second call
                return fallback["ok"]
            code = run(as_user(project, [found, *CLAUDE_FALLBACK]), env=env, cwd=cwd, timeout=FALLBACK_S,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if notes is not None:
                notes[name] = "auth status failed with the token variable set; one fallback call was tried"
                notes["claude_exit"] = code
            if fallback is not None:
                fallback["ok"] = code == 0
            return code == 0
        return False
    except (OSError, subprocess.SubprocessError) as exc:  # the command could not start or ran out of time: say which kind
        if notes is not None:
            notes[f"{name}_fault"] = fault_words(exc)
        return False


def panel_helpers_of(project, load=None) -> tuple:
    """Q-1254: the helper commands of the platforms of the project's own `panel` names (deploy/projects.json), one word each, in order
    (claude-code is `claude`, a route platform its command). A platform with no helper command here (bedrock) is left out. `load` reads
    the agents of the root (default: umwayi.agents.load of the project's root). When the names or the file cannot be read, the old default
    `PANEL_HELPERS` stands. Never raises."""
    names = list(getattr(project, "panel", ()) or ())
    if not names:
        return PANEL_HELPERS
    try:
        from pathlib import Path
        from umwayi import agents as agent_file, routeplatform
        loaded = load() if load is not None else agent_file.load(Path(getattr(project, "home", "")) / "root")
        platforms = [agent_file.find(loaded, n).platform for n in names]
        words = []
        for plat in platforms:
            word = "claude" if plat == "claude-code" else (routeplatform.command_of(plat) or plat)
            if word in HELPER_COMMANDS and word not in words:
                words.append(word)
        return tuple(words) or PANEL_HELPERS
    except Exception:  # noqa: BLE001  no readable agents.yaml yet (the first slice): the default stands
        return PANEL_HELPERS


def signin_report(project, environ, which=None, run=_run, capture=None, fallback=None, opencode_ok=False, panel_helpers=None) -> dict:
    """One line per installed helper command, and how many of the three panel platforms are signed in.

    `{"lines", "signed", "installed"}`: `installed` is whether any helper command is on the path; `signed`
    counts the `PANEL_HELPERS` with a working sign-in. Every line holds names only, never a value."""
    import shutil
    which = which or shutil.which
    lines, signed, installed, unchecked, deferred = [], 0, False, 0, False
    waiting = []  # G-0681e (e2e33 A3): the helpers whose check waits for the project user
    states = {}  # G-0578: helper -> True or False, only for a clear answer (a late, refused or deferred check is left out)
    panel_helpers = panel_helpers or PANEL_HELPERS
    for name in HELPER_COMMANDS:
        if not which(name):
            continue
        installed = True
        from umwayi import clienable
        if not clienable.state(name, environ)[0] and clienable.state(name, environ)[1] != "default":
            # G-0696b (e2e35 S3-15): Muse is switched off by the owner (UMWAYI_CLI_MUSE=0), yet its usage check ran three times and printed
            # `usage check failed ... state not_known`, which reads as a fault. A helper that the owner switched off is not checked: one fixed
            # line says so. A helper that is off by default (kimi, amp) is checked as before.
            lines.append(f"project {project.id if project is not None else ''}: helper {name}: switched off by the owner "
                         f"({clienable.env_name(name)}=0), so it is not checked and sits out; this is not a fault and no sign in is asked.")
            continue
        notes = {}
        state = _signed_in(name, environ, project, which, run, notes, fallback)
        if notes.get(f"{name}_deferred"):
            deferred = True
            waiting.append(name)  # G-0681e (e2e33 A3): said once for all of them below, not one line a helper
            continue
        if state is not None and not notes.get(f"{name}_fault"):
            states[name] = bool(state)
        if name in STATUS_COMMANDS and project is not None and run is not None:  # names only, never a value
            lines.append(f"project {project.id}: helper {name}: status command was given the variables: "
                         + ", ".join(sorted(status_env(name, environ, project))) + ".")
        if name in notes:
            lines.append(f"project {project.id}: helper {name}: {notes[name]}"
                         + (" and it worked." if state else " and it failed too."))
            lines.append(f"project {project.id}: claude fallback call ran (exit {notes.get('claude_exit')})")
        if state is None and name == "opencode" and opencode_ok:
            # G-0354 (Q-0995): OpenCode has no status command. Its login files are on the Volume and its credentials import
            # worked in this slice, so it is signed in for the panel, as the owner put it back in work.
            lines.append(f"project {project.id}: helper {name}: assumed signed in (login files present, credentials import ok; no status command, so the sign in probe has not proven it yet).")  # G-0686d (R1-09)
            signed += 1
        elif state is None and not clienable.state(name, environ)[0]:  # G-0713d (E39-18): kimi and amp are off by default: they are never probed, so the line must not promise a probe
            lines.append(f"project {project.id if project is not None else ''}: helper {name}: installed, off by default ({UNCHECKED}: no status command, and it is not probed), so it sits out.")
        elif state is None:
            if name in panel_helpers:
                unchecked += 1
            lines.append(f"project {project.id}: helper {name}: installed, {UNCHECKED} (it has no status command; the sign in probe below checks it).")  # G-0655: the later "Sign-in check" line is that probe
        elif state:
            lines.append(f"project {project.id}: helper {name}: signed in.")
            if name in panel_helpers:
                signed += 1
        else:
            seen = status_head(name, environ, project, which, capture) if capture is not None else None
            if not seen and notes.get(f"{name}_fault"):  # the first check could not start: the same fault, names only
                seen = f"could not run: {notes[f'{name}_fault']}"
            if seen and "usage refresh failed" in seen:  # G-0647 (e2e29): Muse's usage call failed; that alone does not prove a sign in problem
                states.pop(name, None)  # G-0655: so it is not marked, not told to the owner and not said "not signed in": it is not known
                seen = re.sub(r"\s*\(<redacted>\)", "", seen)  # G-0674a (F3): the scrubbed rest of the usage text says nothing; the state word below does
                tries = 1 + USAGE_RETRIES  # G-0681e (e2e33 A2): the refresh asks the vendor, which fails now and then; it is asked again here, by itself
                if USAGE_RETRIES and run is not None and project is not None:
                    for _n in range(USAGE_RETRIES):
                        if run is _run:
                            time.sleep(USAGE_RETRY_S)  # a real run waits between the tries (a retry with a backoff, as a CI step retry does); a fake run does not
                        if _signed_in(name, environ, project, which, run, {}, fallback):
                            states[name] = True
                            lines.append(f"project {project.id}: helper {name}: usage check passed on try {_n + 2} of {tries}.")
                            if name in panel_helpers:
                                signed += 1
                            break
                    else:
                        tail_lines = status_tail(name, environ, project, which, capture) if capture is not None else []
                        if tail_lines:  # G-0681e (LV-X1): the last lines of the failed check, redacted, so the cause is in the log
                            lines.append(f"project {project.id}: helper {name}: usage check last lines: " + " | ".join(f'"{t}"' for t in tail_lines))
                        lines.append(f"project {project.id}: helper {name}: usage check failed on {tries} tries ({seen}), state {STATE_NOT_KNOWN}; a sign in "
                                     "problem is not proven; no sign in is asked of the owner and the helper is not switched off by this; the next slice asks again.")
                    continue
                lines.append(f"project {project.id}: helper {name}: usage check failed ({seen}), state {STATE_NOT_KNOWN}; a sign in problem is not proven "
                             f"(repair if it is: {signin_repair(project, name)}).")
            else:
                lines.append(f"project {project.id}: helper {name}: not signed in" + (f" ({seen})" if seen else "")
                             + f" (repair: {signin_repair(project, name)}).")
    if waiting:  # G-0681e (e2e33 A3): one line; each of these checks runs once, after the project user, its login files and the seed exist (start order of a container: init steps first, then the checks that need them)
        lines.insert(0, f"project {project.id}: sign in check deferred for {', '.join(waiting)}: the project user does not exist yet "
                        "(each runs once, after the login files are installed).")
    return {"lines": lines, "signed": signed, "installed": installed, "unchecked": unchecked, "deferred": deferred,
            "panel": tuple(panel_helpers), "states": states}


SIGNIN_MARK_LINE = "Sign in check: %s is not signed in: its agents are not drawn until you sign in again"
SIGNIN_UNREAD_LINE = "project %s: Sign-in check: the agents file could not be read (%s), the probes run after the seed step"
SIGNIN_NOT_PLACED_LINE = "project %s: Sign-in check: the agents file is not placed yet (the seed step places it), the probes run after the seed step"  # G-0666c (e2e31 F2): the early check before the seed is not a fault
REFUSED_ENV = "UMWAYI_LOGIN_REFUSED"  # G-0666c: the container tells the driver which CLIs had their login files refused at the copy: `agy=symlink,grok=too_many` or `-`
SIGNIN_REFUSED_LINE = "project %s: Sign-in check: %s login files refused: %s (a copy fault, not a sign in problem; no sign in is asked of the owner for it)"
SIGNIN_OFF_LINE = "project %s: Sign-in check: %s switched off (not probed, not counted, no sign in is asked)"  # G-0713d (E39-18)
SIGNIN_ABSENT_LINE = "project %s: Sign-in check: %s not installed%s (not probed)"
HERMES_HASH_WORDS = " (installer hash changed)"  # G-0666c (e2e31 F7)


def refused_word(reasons) -> str:
    """G-0666c: `{cli: reason}` as `agy=symlink,grok=too_many` (CLI names and the fixed reason words only), or `-`."""
    return ",".join(f"{cli}={why}" for cli, why in sorted((reasons or {}).items()) if why in login_store.REASONS) or "-"


def refused_of(environ) -> dict:
    """The other way: the refused CLIs of the environment word, `{cli: reason}`. A bad piece is skipped."""
    found = {}
    for piece in ((environ or {}).get(REFUSED_ENV) or "").split(","):
        cli, _, why = piece.partition("=")
        if cli and why in login_store.REASONS:
            found[cli] = why
    return found


def hermes_hash_changed(path=None) -> bool:
    """G-0666c: True when the image build wrote that the Hermes installer's sha256 changed (deploy/imagecmds.py HERMES_HASH_MARK)."""
    from deploy import imagecmds
    try:
        with open(path or imagecmds.BUILD_INFO, encoding="utf-8", errors="replace") as f:
            return imagecmds.HERMES_HASH_MARK in f.read()
    except OSError:
        return False
SIGNIN_FIX_LINE = ("Sign in needed for: %s. Fix: open `modal shell deploy/modal_projects.py::login_shell` and run `python3 -m deploy.signin_assist`; "
                  "the next slice reads the sign ins and goes on by itself (docs/modal-deploy.md)")


def cause_line(project_id, cli, cause, detail, seconds=None) -> str:
    """G-0706g: the `Sign-in check` line of a CLI whose probe failed for a reason that is not a missing sign in: the exact issue, never `not signed in`."""
    from umwayi import failcause
    return f"project {project_id}: Sign-in check: " + failcause.line(cli, cause, detail, seconds)


def signin_lines(project, states, by_cli, out, refused=None, absent=(), said=None, causes=None) -> None:
    """G-0585: one `Sign-in check: NAME signed in|not signed in|not known` line for each CLI the slice looked at: a CLI in `states` (the exit code of its
    own status command, no output read) says signed in or not signed in; a CLI that has agents but no state (no status command, a late or refused
    answer) says not known. Names and fixed words only.

    G-0674b (e2e31 B3): `said` is `{cli: bool}` of the early pass, which already printed those lines in this slice. The late pass prints a CLI
    only when it adds a name or its answer changed, as a CI log shows a repeated step once."""
    from umwayi import signincheck
    refused = refused or {}
    for cli in sorted(set(states) | set(by_cli) | set(refused)):
        if said and cli not in refused and cli not in absent and isinstance(said.get(cli), bool) and states.get(cli) is said[cli]:
            continue
        if cli in refused:  # G-0666c (e2e31 F1): the copy was refused, so no probe can say anything about a sign in
            out(SIGNIN_REFUSED_LINE % (project.id, cli, refused[cli]))
            continue
        try:  # G-0713d (E39-18): a helper the owner switched off was said to sit out at the start; it is not probed, so the check says so once and not `not known`
            from umwayi import clienable
            if cli in clienable.CLIS and not clienable.is_on(cli) and cli not in states:
                out(SIGNIN_OFF_LINE % (project.id, cli))
                continue
        except Exception:  # noqa: BLE001
            pass
        if cli in absent:  # G-0666c (e2e31 B2): one word for a helper whose program is not in the image
            out(SIGNIN_ABSENT_LINE % (project.id, cli, HERMES_HASH_WORDS if cli == "hermes" and hermes_hash_changed() else ""))
            continue
        why = (causes or {}).get(cli)
        if why and why[0] not in ("signed_in_ok", "not_signed_in", "out_of_usage", "not_installed") and not cli.startswith("bedrock"):  # G-0706g: timeout, crash, model, network, rate limit, bare failure: its own line
            out(cause_line(project.id, cli, why[0], why[1], why[2]))
            continue
        if isinstance(states.get(cli), str):  # G-0655: a probe that answered 402: signed in, out of free usage
            back = f"resets {why[1]}" if why and why[0] == "out_of_usage" and why[1] else "no reset time given" if why and why[0] == "out_of_usage" else ""  # G-0706g: say when it comes back
            out(f"project {project.id}: Sign-in check: {cli} {states[cli]} (not a sign in problem"
                + (f"; {back}" if back else "") + "); its agents are not drawn until the usage comes back")
            continue
        if cli.startswith("bedrock") and cli not in states:  # G-0671 (e2e31 Q-1321): a Bedrock route is never probed, so say why and what to do
            out(f"project {project.id}: Sign-in check: {cli} not known (never probed by the project user: its credentials sit with the Bedrock credential "
                "proxy, and a model call is paid; the proxy lines show each real call, and no sign in is asked of the owner in a shadow slice)")  # G-0681e (e2e33 A4): no owner step
            continue
        word = signincheck.UNKNOWN if cli not in states else (signincheck.SIGNED if states[cli] else signincheck.NOT_SIGNED)
        out(f"project {project.id}: " + (signincheck.UNKNOWN_LINE % cli if word == signincheck.UNKNOWN else f"Sign-in check: {cli} {word}"))


SIGNIN_SLOW_S = 10  # a probe step shorter than this says nothing
SIGNIN_PROBE_THREADS = 4  # G-0672p (e2e28 B6: 93 s one after the other): the probes run at most this many at once, as a CI matrix bounds its parallel jobs
SIGNIN_TOOK_LINE = "project %s: Sign-in probes took %d s (at most %d at once; each is capped at %d s)."


def probe_all(probe, clis) -> list:
    """G-0672p: `probe(cli)` for each of `clis`, at most SIGNIN_PROBE_THREADS at once, the answers in the order of `clis`. A probe that fails
    answers None. A probe starts a CLI and reads its exit code only: the worker threads write no logbook (logbook._held_off allows the main
    thread only); the marks are written by the caller after all answers are in."""
    def one(cli):
        try:
            return probe(cli)
        except Exception:  # noqa: BLE001  a probe that fails says not known
            return None
    if len(clis) < 2:
        return [one(c) for c in clis]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(SIGNIN_PROBE_THREADS, len(clis))) as pool:
        return list(pool.map(one, clis))


def signin_probe_line(project_id, seconds) -> str:
    """G-0671 (e2e31 B6): one line with the time the sign in probes took, only when it was long. Numbers only; None for a bad number."""
    try:
        from deploy import signin_assist
        return SIGNIN_TOOK_LINE % (project_id, int(seconds), SIGNIN_PROBE_THREADS, int(signin_assist.PROBE_TIMEOUT_S)) if seconds >= SIGNIN_SLOW_S else ""
    except (TypeError, ValueError, ImportError, AttributeError):
        return ""


def _enterable(project) -> bool:
    """G-0681e (e2e33 A1): the working folder of a check or a probe is the project user's home (a folder it can enter), never the process folder of the
    container (`/root`), which the project user cannot enter. Emulates `docker run --workdir` / systemd `WorkingDirectory=`: a service names its own folder."""
    home = getattr(project, "home", None)
    return isinstance(home, str) and os.path.isdir(home)


def signin_probe(project, environ, which, runner=None, direct=False):
    """G-0601 (Q-1295): a function `cli -> True | False | None` that checks one CLI by the real probe of `deploy/signin_assist.py` (one tiny headless
    call, or `muse usage`), run as the project user with the status environment and a hard timeout of `signin_assist.PROBE_TIMEOUT_S` a CLI.
    Only on where the route probes are on (`probing_on`: a Modal container, or `UMWAYI_PROBE=1`), so a test or a Mac run starts nothing.
    None is not known. A Bedrock route is never probed (it would be a paid call). Names and fixed words only.
    G-0605: `direct` is the driver's call (it already runs as the project user): no `runuser`."""
    if not probing_on(environ):
        return None
    from deploy import signin_assist
    run_one = runner or subprocess.run

    def runner_as_user(argv, **kw):
        if "cwd" not in kw and _enterable(project):  # G-0681e (e2e33 A1): a probe that starts in `/root` fails for the project user ("Directory cannot be entered"), which says nothing about its sign in
            kw["cwd"] = project.home
        return run_one(list(argv) if direct else _found(as_user(project, list(argv))), **kw)

    refused = refused_of(environ)

    def probe(cli):
        if cli == "copilot" and (environ or {}).get(COPILOT_ENV) == "fail":
            return None  # G-0681e (e2e33 A1): the check of this slice failed, so a probe cannot say signed in in the same slice
        if cli == "copilot" and (environ or {}).get(COPILOT_ENV) == "files":
            return True  # Q-1883: the login files of this slice stand, and the probe of copilot is a model request (`signin_assist.STATUS_ARGV`): none is spent
        if cli.startswith("bedrock") or cli not in signin_assist.ORDER or cli in refused:  # G-0666c: a refused copy is not probed
            return None
        env = status_env(cli, environ or {}, project)
        env.update(signin_assist.PROBE_ENV)
        word = signin_assist.state_of(cli, project.home, env, runner_as_user, which, wait=time.sleep, causes=probe.causes)  # G-0706g: the cause is kept for the exact line
        if word == signin_assist.OUT_OF_USAGE:
            return word  # G-0655: not a sign in problem: `signin_marks` marks a usage limit, and no sign in notice goes out
        if cli == "claude" and direct and word == signin_assist.SIGNED:
            probe.gate_refused[cli] = gate_refused_names(project)  # N52 (e2e58): the probe has the token, the gate may not: the probe must say what the gate says
        return True if word == signin_assist.SIGNED else (False if word == signin_assist.NOT_SIGNED else None)
    probe.causes = {}  # G-0706g: `{cli: (cause, detail, seconds)}` of `umwayi/failcause.py`, read by `signin_lines`
    probe.gate_refused = {}  # N52: `{cli: [agent names whose gate login check says not signed in]}`, read by `signin_marks`
    return probe


def gate_refused_names(project) -> list:
    """N52 (e2e58: `helper claude: signed in` at the probe, `login: not signed in` at the gate for 2.4 s a run, every pass): the Claude Code agents of the root that the
    gate's own login check (`umwayi.agents.gate_login_refused`: the same command and environment) says are not signed in. [] when none, or when nothing can be read."""
    try:
        from pathlib import Path
        from umwayi import agents as agent_file
        return agent_file.gate_login_refused(Path(project.home) / "root")[0]
    except Exception:  # noqa: BLE001
        return []


COPILOT_CHECK_LINE = "Copilot check in this slice: exit %s, %d output lines, says not authenticated %s, login files copied %d"
COPILOT_FILES_LINE = "Copilot check in this slice: %d login file(s) found, no request was spent (the real check runs only when none is found)."  # Q-1883
COPILOT_FIRST_LINE =", first line: %s"
COPILOT_FIRST_MAX = 120
COPILOT_CHECK_S = 60
_NOT_AUTHENTICATED = re.compile(r"(?i)not authenticated")


COPILOT_ENV = "UMWAYI_COPILOT_CHECK"  # G-0681e (e2e33 A1): `fail` when the check of this slice did not exit 0, else `ok`; the sign in probe of the container and of the driver read it
COPILOT_DISAGREE_LINE = "project %s: Copilot: the check of this slice ended with exit %s, so Copilot is not known as signed in in this slice (one result for the check and the sign in verdict)"


class LoginFilesResult(tuple):
    """Q-1883: the result of the file check of the Copilot login: `(0, "", False)` like a good run, and `.files` holds how many non empty files were found.
    No request was spent for it."""
    files = 0


def copilot_login_files(project) -> int:
    """Q-1883: how many NON EMPTY files lie under the Copilot login paths of the project home (`snapshot.LOGIN_PATHS["copilot"]`). Only the existence and
    the size of a file are read, never its content, as a liveness probe that costs nothing (Kubernetes asks a process whether it lives, and does not run a
    request through the whole service). Never raises."""
    count = 0
    try:
        for rel in snapshot.LOGIN_PATHS.get("copilot", ()):
            for base, _dirs, names in os.walk(os.path.join(project.home, rel), followlinks=False):
                for name in names:
                    try:
                        st = os.lstat(os.path.join(base, name))
                    except OSError:
                        continue
                    if stat.S_ISREG(st.st_mode) and st.st_size > 0:
                        count += 1
    except Exception:  # noqa: BLE001
        return 0
    return count


def copilot_run(project, environ, which, runner=None):
    """G-0681e: the ONE run of `copilot -p hi --no-auto-update` of a slice, as `(code, text, timed)`, or None when it is skipped (probing off, copilot off,
    refused, absent) or cannot start. The check line and the sign in verdict both read this result.
    Q-1883 (e2e51: the run spent a model request every slice that the Spent line does not count): when non empty login files stand under the Copilot login
    paths, no run is made and the result is a `LoginFilesResult` (exit 0). Only a project with no login file runs the real check, once."""
    try:
        from umwayi import clienable
        from deploy import signin_assist
        if not probing_on(environ) or "copilot" in refused_of(environ) or not clienable.is_on("copilot", environ):
            return None
        path = (which or shutil.which)("copilot")
        if path is None:
            return None
        found = copilot_login_files(project)
        if found > 0:
            got = LoginFilesResult((0, "", False))
            got.files = found
            return got
        from umwayi import agents
        env = status_env("copilot", environ or {}, project)
        env.update(signin_assist.PROBE_ENV)
        base_run = runner or subprocess.run

        def run_one(argv, **kw):  # the same working folder as the sign in probe, so the two answers agree
            if "cwd" not in kw and _enterable(project):
                kw["cwd"] = project.home
            return base_run(argv, **kw)
        argv = _found(as_user(project, [path, "-p", "hi", "--no-auto-update"]))
        return signin_assist.run_status(argv, agents.route_env(env), run_one, timeout=COPILOT_CHECK_S)
    except Exception:  # noqa: BLE001
        return None


def copilot_word(result) -> str:
    """`ok` for exit 0, `fail` for anything else (a non zero exit, a timeout, no code); `` for no result."""
    if result is None:
        return ""
    if isinstance(result, LoginFilesResult):
        return "files"  # Q-1883: login files stand; no request was spent, so the sign in probe of copilot spends none either
    code, _text, timed = result
    return "ok" if code == 0 and not timed else "fail"


def copilot_check(project, environ, which, marked=(), runner=None, result=None) -> str:
    """G-0673t (Copilot judge: exit 3, 0 chars in a real slice while a root shell was signed in): one fact line of one `copilot -p hi
    --no-auto-update` run as the project user, run once per slice with a hard cap of `COPILOT_CHECK_S` s. Facts only: the exit code, the line
    count, a yes or no for the fixed phrase `not authenticated`, and how many files sit under the copilot login paths of the project home. No
    output text and no value is kept. "" when probing is off, copilot is off, refused, absent, or marked not signed in by `signin_marks`."""
    try:
        from deploy import signin_assist
        if result is None:
            result = copilot_run(project, environ, which, runner)
        if result is None:
            return ""
        if isinstance(result, LoginFilesResult):
            return COPILOT_FILES_LINE % result.files  # Q-1883: no request was spent
        code, text, timed = result
        files = sum(len(names) for rel in snapshot.LOGIN_PATHS.get("copilot", ()) for _b, _d, names in os.walk(os.path.join(project.home, rel)))
        shown = "timeout" if timed else ("none" if code is None else str(int(code)))
        said = "yes" if _NOT_AUTHENTICATED.search(text or "") else "no"
        line = COPILOT_CHECK_LINE % (shown, len((text or "").strip().splitlines()), said, files)
        head = scrub_head(text)  # G-0677r (e2e32: exit 1 with 1 output line, and the line showed no text): the first line, scrubbed (no email, no token), 120 characters at most
        return line + (COPILOT_FIRST_LINE % head[:COPILOT_FIRST_MAX] if head else "")
    except Exception:  # noqa: BLE001  a check that fails says nothing and never stops a slice
        return ""


def idle_store_paths(project) -> tuple:
    """Q-1884: the session store paths (`home/...`) of the helpers whose agents are all benched at the slice start: a live sign in mark, or every agent
    marked out of usage (`signinwatch.signed_out`, `out_of_usage`). Marks only; no program runs and no file of a login is opened. () when the agents
    file cannot be read. Never raises."""
    try:
        from deploy import signinwatch
        root = os.path.join(project.home, "root")
        by_cli = signinwatch.agents_by_cli(root)
        if not by_cli:
            return ()
        clis = set(signinwatch.signed_out(root, by_cli, home=project.home)) | set(signinwatch.out_of_usage(root, by_cli, home=project.home))
        return sessionstore.idle_prefixes(sorted(clis))
    except Exception:  # noqa: BLE001  a store that cannot tell who is benched saves as before
        return ()


SIGNIN_SINCE_FILE = ".umwayi/signin-since.json"  # {"since": {cli: epoch of the first slice that saw it not signed in}, "queued": {cli: epoch of its gap row}}
SIGNIN_GAP_S = 24 * 3600
SIGNIN_AGAIN_S = 7 * 24 * 3600  # a gap row closed with no renewed sign in is queued again after this long
LINE_SIGNIN_GAP = "Gap queued: %s for helper %s (reason config): not signed in for 24 hours (shadow mode, no user)."


def signin_gap(project, root, missing, now, out, chown=os.chown, owner=None) -> list:
    """G-0681b (e2e33: `muse login` told a person in a run with no user): in shadow mode a helper that stays not signed in over 24 hours,
    across slices, becomes one gap row for goal creation (cause word `config`, `gapfeed.SHADOW_CAUSES`), one row per helper at a time. A row
    that was closed with the helper still not signed in is queued again 7 days after it was queued (`SIGNIN_AGAIN_S`), same title. The
    helper is already benched by its `sign_in` mark for 24 hours (`roleseats.LOGIN_S`), so nothing is benched here. `missing` is the CLIs
    that are not signed in now; a CLI that is signed in loses its times. Returns the row ids queued. Never raises."""
    queued = []
    try:
        import json
        from pathlib import Path
        from umwayi import gapfeed, panelbackup, taskqueue
        if not panelbackup.shadow_on(root):
            return queued
        path = Path(root, SIGNIN_SINCE_FILE)
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        old = old if isinstance(old, dict) else {}

        def clean(key):
            got = old.get(key)
            return {k: v for k, v in (got if isinstance(got, dict) else {}).items() if k in missing and isinstance(v, (int, float))}
        seen, was = clean("since"), clean("queued")
        for cli in sorted(missing):
            seen.setdefault(cli, int(now))
            if now - seen[cli] < SIGNIN_GAP_S:
                continue
            text = "helper %s sign in%s: sign in again or bench it for good; its sign in stayed missing over 24 hours" % (cli, gapfeed.MARK)
            if len(text) > taskqueue.MAX_TITLE or "|" in text:
                continue
            if gapfeed.closed_gap(root, text) and now - was.get(cli, 0) < SIGNIN_AGAIN_S:
                continue
            if gapfeed.is_full(root) and taskqueue.find_open(root, "task", text) is None:
                continue
            from deploy import shadow
            row, added = taskqueue.add_row(Path(root), "task", text, "Plan this gap as a task. Answering this queue item starts nothing.",
                                           shadow.log_today(root, None), True)
            if added:
                was[cli] = int(now)
                out(LINE_SIGNIN_GAP % (row.id, cli))
                queued.append(row.id)
        new = {"since": seen, "queued": was}
        if new != old:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(new, sort_keys=True), encoding="utf-8")
            if owner:
                try:
                    chown(str(path), *owner)
                except OSError:
                    pass
    except Exception:  # noqa: BLE001  the slice goes on
        pass
    return queued


_ABOUT_HOURS = re.compile(r"in about (\d{1,4}) h")


def usage_hold_s(why) -> int:
    """E38-18: how long a helper that a probe read as out of free usage stays out of every draw. `why` is the `(cause, detail, seconds)` of
    `umwayi/failcause.py`: a detail `in about N h` gives N hours (at least an hour, at most seven days); no reset time gives a day."""
    m = _ABOUT_HOURS.fullmatch(str(why[1])) if isinstance(why, (tuple, list)) and len(why) > 1 else None
    return min(7 * 24, max(1, int(m.group(1)))) * 3600 if m else roleseats_day_s()


def roleseats_day_s() -> int:
    from umwayi import roleseats
    return roleseats.DAY_S


def signin_marks(project, states, out, load=None, chown=os.chown, now=None, probe=None, environ=None, direct=False, absent=(), said=None, early=False, told=None) -> list:
    """G-0578 (owner: the rotator checks for a missing sign in and does not assign it). `states` is the answer `signin_report` already
    got from each CLI's own status command (exit code only, no model call, no output read): False marks every agent of that CLI
    `sign_in` in the readiness record (`roleseats.mark_not_ready`), True removes a `sign_in` mark of those agents, a CLI that is
    missing from `states` (no status command, a late or refused answer) changes nothing. One line per marked CLI, names only.
    The record is written as root: the project user takes the folder and the file. Never raises; returns the marked CLI words.
    G-0605 (e2e28): the slice start here runs before the driver's seed step has placed agents.yaml, so `load` can fail: one fixed line says so
    (the exception class name only) and the driver calls this again with `direct=True` after the seed step (`Driver.signin_marks`): the
    driver already runs as the project user, so no chown.
    G-0681e (e2e33 A3): `early` is the container's call before the seed step. With no agents file placed yet it says nothing (the driver's call
    after the seed step says it all, once) and it leaves `told` empty; a call that said lines appends True to the list `told`."""
    marked = []
    shown = False
    refused = refused_of(environ)  # G-0666c (e2e31 F1): a CLI whose login copy was refused is neither marked nor asked of the owner
    states = {cli: state for cli, state in (states or {}).items() if cli not in refused}
    try:
        from pathlib import Path
        from umwayi import agents as agent_file, clienable, roleseats
        root = os.path.join(project.home, "root")
        loaded = load() if load is not None else agent_file.load(Path(root))
        by_cli = {}
        for agent in loaded:
            by_cli.setdefault(clienable.cli_of(agent.platform, getattr(agent, "provider", None)), []).append(agent.name)
        live = roleseats.not_ready(root, now=now, home=project.home)
        if probe is not None:  # G-0601 (Q-1295): every other working CLI is checked by one real probe, never one already in `states`
            from umwayi import clienable
            states = dict(states)
            due = [cli for cli in sorted(by_cli)
                   if not (cli in states or cli.startswith("bedrock") or not clienable.is_on(cli, environ))]  # a Bedrock route is never probed
            for cli, seen in zip(due, probe_all(probe, due)):
                if seen is not None:
                    states[cli] = seen
        gate_names = {}  # N52: the gate's answer beats the probe's: an agent the gate refuses is not signed in, whatever the probe's own call said
        gate_of = dict(getattr(probe, "gate_refused", None) or {})
        if direct and states.get("claude") is True and by_cli.get("claude") and "claude" not in gate_of:
            gate_of["claude"] = gate_refused_names(project)  # N54 (audit of n52): whatever the source of `claude=True` (the early states, the probe), the gate's own login check runs here, every slice
        for cli, names in gate_of.items():
            if names and states.get(cli) is True and by_cli.get(cli):
                states = dict(states)
                gate_names[cli] = set(names) & set(by_cli[cli])
                if gate_names[cli] >= set(by_cli[cli]):
                    states[cli] = False  # every agent of it: the CLI is not signed in as far as a run goes
                from umwayi import needsyou
                cause = any(agent_file.lacks_token_env(a, os.environ) for a in loaded if a.name in gate_names[cli])
                out(f"project {project.id}: " + needsyou.login_line(cause))  # N52: one line when the gate refuses a Claude login that the probe passed (N54: the cause first when it is a row without token_env)
        if not absent and "hermes" in by_cli and not os.path.isdir(HERMES_DIR):  # G-0666c: the driver's call names none; the same test as `hermes_handoff`
            absent = ("hermes",)
        signin_lines(project, states, by_cli, out, refused, absent, said, causes=getattr(probe, "causes", None))  # G-0585: the owner sees one line per checked CLI (G-0674b: not again what the early pass said)
        shown = True
        if told is not None:
            told.append(True)
        wrote = False
        for cli, state in states.items():
            if isinstance(state, str):  # G-0655: out of free usage (a 402): a usage limit mark, never a sign in mark or a notice
                hold = usage_hold_s(getattr(probe, "causes", None) and probe.causes.get(cli))  # E38-18: out for the reset hours it read, else for the day, never 10 minutes
                done = [roleseats.mark_not_ready(root, n, "usage_limit", now=now, cli=cli, home=project.home, hold_s=hold) for n in by_cli.get(cli, ())]
                if any(done):
                    wrote = True  # G-0686e (R1-01): the `Sign-in check` line of `signin_lines` says it, with the draw; one line, not two for each helper
            elif state is False and not clienable.is_on(cli, environ):
                continue  # G-0655: the owner switched this helper off: no mark, so no notice to sign in
            elif state is False:
                done = [roleseats.mark_not_ready(root, n, "sign_in", now=now, cli=cli, home=project.home) for n in by_cli.get(cli, ())]
                if any(done):
                    wrote = True
                    marked.append(cli)
                    out(SIGNIN_MARK_LINE % cli)
            elif state is True:
                for n in by_cli.get(cli, ()):
                    if n in gate_names.get(cli, ()):  # N52: the probe says signed in, the gate says no: this agent stays marked, and the draw reads it before the first ask
                        if roleseats.mark_not_ready(root, n, "sign_in", now=now, cli=cli, home=project.home):
                            wrote = True
                    elif live.get(n) == "sign_in" and roleseats.mark_ready(root, n):
                        wrote = True
        owner = None if direct else _user_ids(project)
        signin_gap(project, root, {c for c, st in states.items() if st is False and clienable.is_on(c, environ)}, now if now is not None else time.time(), out,
                   chown=chown, owner=owner)  # G-0681b
        if wrote and owner:  # the record was written as root (0600): the project user and umwayi read and write it
            for path in (os.path.join(root, ".umwayi"), os.path.join(root, roleseats.READY_FILE)):
                try:
                    chown(path, *owner)
                except OSError:
                    pass
    except Exception as err:  # noqa: BLE001  no readable agents file or record: no mark, the slice goes on
        if not shown and early and (isinstance(err, FileNotFoundError) or type(err).__name__ == "ConfigError"):
            return marked  # G-0681e (e2e33 A3): the seed step has not placed agents.yaml yet; the driver checks again after it and says the lines
        if not shown:
            signin_lines(project, states, {}, out, refused, absent, said)
            if isinstance(err, FileNotFoundError) or type(err).__name__ == "ConfigError":  # G-0666c (e2e31 F2): no agents file yet is a state, not a fault
                out(SIGNIN_NOT_PLACED_LINE % project.id)
            else:
                out(SIGNIN_UNREAD_LINE % (project.id, type(err).__name__))
    return marked


def signin_states_word(states) -> str:
    """G-0605: the early `states` as one environment word for the driver: `claude=1,codex=0` (names and booleans, never a secret), or `-` for none."""
    return ",".join(f"{cli}={'1' if state else '0'}" for cli, state in sorted((states or {}).items()) if isinstance(state, bool)) or "-"


def signin_states_of(word) -> dict:
    """The other way: the word of `signin_states_word` back to `{cli: bool}`. A bad piece is skipped."""
    found = {}
    for piece in (word or "").split(","):
        cli, _, flag = piece.partition("=")
        if cli and flag in ("0", "1"):
            found[cli] = flag == "1"
    return found


def sign_in_problem(report, files_on_volume=None) -> str | None:
    """The one rule for both sign-in gates (G-0310 point 7): the answer comes from the helpers' own status commands
    (`report["signed"]`), never from a login file being present. `files_on_volume` (None at the second gate) is only used
    by the first gate, before any file is copied, to skip the restore when nothing could change the answer: with no file to
    copy and no status success, the second gate would say the same. A file that is present but whose status fails is
    refused at the second gate."""
    if not report["installed"]:
        return HELPER_MISSING
    if report["signed"] >= 1:
        return None
    if files_on_volume:  # the status commands cannot be run on a file that is not in the home yet
        return None
    return NO_SIGN_IN



def _and(words) -> str:
    words = list(words)
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else "".join(words)


STATE_NOT_KNOWN = "not_known"  # G-0674a (F3, B1, X14): one word set for a panel helper that does not sit: not_known, not_signed_in, off (shadow.SEAT_WORDS names the others)


def sit_out_words(report, platforms, environ=None) -> dict:
    """G-0674a: {helper: word} for each panel helper that is not signed in and is not counted as unchecked: `off` when the owner switched its CLI
    off, `not_signed_in` for a clear no, `not_known` for no clear answer (a usage check that failed, a late or refused probe). Never raises."""
    found = {}
    try:
        states = report.get("states", {})
        for name in platforms:
            if not cli_on(name, environ):
                found[name] = "off"
            elif states.get(name) is False:
                found[name] = "not_signed_in"
            elif name not in states and name in HELPER_COMMANDS and name != "opencode":
                found[name] = STATE_NOT_KNOWN
    except Exception:  # noqa: BLE001
        return {}
    return found


def panel_short_line(project_id, signed: int, unchecked: int = 0, platforms=None, sits_out=None) -> str:
    """The panel needs one helper each of the platforms of the project's panel names (Q-1254; `platforms` from `panel_helpers_of`,
    the old three when None). A panel helper with no status command (OpenCode) is named as not checked: it is neither counted as
    signed in nor said to be out."""
    platforms = tuple(platforms) if platforms else PANEL_HELPERS
    off = sorted(n for n, w in (sits_out or {}).items() if w == "off")  # G-0713d (E39-18): a platform the owner switched off is not part of the sentence that asks for a helper of it
    if off:
        platforms = tuple(p for p in platforms if p not in off)
        sits_out = {n: w for n, w in sits_out.items() if w != "off"}
    need = f"the panel needs one helper each of {_and(platforms)}"
    if sits_out:  # G-0674a: the same words in every line that names a helper that does not sit (a log said usage check failed, not known and switched off for one helper)
        need += "; sitting out: " + ", ".join(f"{n} ({w})" for n, w in sorted(sits_out.items()))
    if unchecked:
        return (f"project {project_id}: {signed} of {len(platforms)} panel platforms signed in, {unchecked} not checkable (no status "
                f"command, so it is judged by its login files and by use): {need}.")
    if signed > 0:  # G-0619: e2e 28 said `will do nothing` and the panel then voted with the platforms that were signed in
        return (f"project {project_id}: {signed} of {len(platforms)} panel platforms signed in: {need}. It goes on with the platforms "
                "that are signed in; a platform that is not signed in sits out its seats.")
    return f"project {project_id}: {signed} of {len(platforms)} panel platforms signed in: {need} and will do nothing in this container."


def helper_problem(environ, which=None, project=None, run=None) -> str | None:
    """The start check of T-04: None, or the fixed word of why no AI helper can work here. It looks for a helper's
    command on the path and for that helper's own status command (`claude auth status`, `muse usage`). It reads
    exit codes only, never a value. umwayi's own gate still proves the sign-in when the helper starts.

    Without a project and a runner (older callers, tests) the Muse check runs nothing and Muse counts as not
    signed in."""
    import shutil
    which = which or shutil.which
    if project is None or run is None:
        if not any(which(name) for name in HELPER_COMMANDS):
            return HELPER_MISSING
        if not any(_signed_in(name, environ) for name in HELPER_COMMANDS if which(name)):
            return NO_SIGN_IN
        return None
    report = signin_report(project, environ, which, run)
    if not report["installed"]:
        return HELPER_MISSING
    if report["signed"] < 1:
        return NO_SIGN_IN
    return None


UNPINNED, CHANGED = "helper_unpinned", "helper_version_changed"
PIN_ENV, VERSIONS_ENV = "UMWAYI_HELPER_PIN", "UMWAYI_HELPER_VERSIONS"
# Amp's third number has ten digits. No \b: OpenCode prints "v2.3.0", and a word edge does not sit between "v" and "2".
# G-0619: a full stop after the number ends a sentence (`GitHub Copilot CLI 1.0.128.`), so it is not part of the number; only a dot and a digit is.
_VERSION = re.compile(r"(?<![\d.])(\d{1,6}\.\d{1,6}\.\d{1,12})(?!\d|\.\d)")


def _version_of(path: str) -> str:
    """What `PATH --version` prints as three numbers, or `unknown`. No model is started by a version flag."""
    import tempfile
    try:  # OpenCode makes a log folder under HOME before it prints anything, so HOME must be writable: a throw away folder
        with tempfile.TemporaryDirectory() as scratch:
            r = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace", timeout=30, check=False,
                               env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": scratch, "LANG": "C.UTF-8", "TMPDIR": scratch,
                                "XDG_CONFIG_HOME": scratch, "XDG_DATA_HOME": scratch, "XDG_CACHE_HOME": scratch, "XDG_STATE_HOME": scratch})
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    m = _VERSION.search(r.stdout or "") or _VERSION.search(r.stderr or "")  # some CLIs print the version on stderr
    return m.group(1) if r.returncode == 0 and m else "unknown"


VERSION_WORKERS = 8  # N35: at most this many `--version` calls at once


def imagecmds_listed() -> tuple:
    from deploy import imagecmds
    return imagecmds.ALWAYS_LISTED


def helper_versions(which=None, version_of=_version_of) -> dict:
    """The installed version of each AI helper that is on the path, by command name (G-0263). Read at every slice start
    and written to the logbook, so a later break can be traced to a version change."""
    import shutil
    which = which or shutil.which
    from deploy import imagecmds
    jobs = {name: path for name in HELPER_COMMANDS for path in [which(name)] if path}
    for word, command in imagecmds.EXTRA_VERSION_COMMANDS:  # G-0677u: Cursor, Grok and Hermes are helpers too
        path = which(command)
        if path and word not in jobs:
            jobs[word] = path
    if not jobs:
        return {}
    # N35 (Q-1940): the flags run side by side (13 in series took 12 s); each call keeps its own timeout, and the dict keeps the order of `jobs`
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(VERSION_WORKERS, len(jobs))) as pool:
        answers = list(pool.map(version_of, jobs.values()))
    return dict(zip(jobs, answers))


def pin_note(pin, versions: dict) -> str | None:
    """None when the pinned helper is installed at the pinned version. `helper_unpinned` when no version is pinned,
    `helper_version_changed` when the installed one is another version or cannot be read. Named at the start, never
    silent; it does not stop the slice (the owner's word: with no pin, deploy reads the registry)."""
    if not pin:
        return UNPINNED
    return None if versions.get(PINNED_COMMAND) == pin else CHANGED


def versions_text(versions: dict, listed=()) -> str:
    """`NAME VERSION, ...`; a name of `listed` that has no version reads `NAME not found` (G-0677u: Cursor and Grok are always named)."""
    got = {**{n: "not found" for n in listed}, **versions}
    return ", ".join(f"{name} {got[name]}" for name in sorted(got)) or "none"


PINNED_COMMAND = "claude"
PIN_TEXT = {
    UNPINNED: "no helper version is pinned (HELPER_VERSION in deploy/modal_projects.py is empty)",
    CHANGED: "the installed Claude Code is not the pinned version",
}
HELPER_TEXT = {
    HELPER_MISSING: "no AI helper is installed in this container (none of: " + ", ".join(HELPER_COMMANDS) + ")",
    NO_SIGN_IN: "no AI helper is signed in in this container (the Secret umwayi-cli-signin sets "
                + ", ".join(HELPER_VARS) + " from `claude setup-token`; Muse signs in once as the project's user; "
                "no API key is used anywhere, docs/modal-deploy.md)",
}


def as_user(project, argv) -> list:
    return ["runuser", "-u", project.user, "--", *argv]


# G-0404 (owner's yes 2026-12-21, option A): the image holds Hermes in one data root, owned by the build user. Hermes refuses a
# tree owned by another uid and keeps its dependency state under that root, so a slice hands the tree to the project user
# before anything starts. The sign in lives in the login folder (`.hermes`, a login path): its `auth.json` is copied into the
# data root here and copied back when the slice ends, because Hermes saves it by a rename, which would replace a link.
HERMES_DIR = "/opt/hermes"
HERMES_AUTH = "auth.json"
HERMES_LINE_HANDED = "project %s: Hermes: install handed to %s"
HERMES_LINE_ABSENT = "project %s: Hermes: not installed"
HERMES_LINE_FAILED = "project %s: Hermes: hand off failed (%s)"
# G-0408 (owner evidence 2026-12-21, from the vendor source at the pinned commit, read only): Hermes needs more than `auth.json`.
# `config.yaml` holds the provider and model the owner chose with `hermes model` (without it: "not connected to any AI
# provider"). `shared/nous_auth.json` is the Nous token store that `auth.json` mirrors (refresh tokens are single use, so a
# stale copy forces a new sign in). `state.db` and its `-wal` hold the sessions that `hermes --resume ID` reads, and
# `sessions/` holds transcripts. A WHITELIST: `.env` (it can hold an API key) and every other file are never copied.
HERMES_STATE_FILES = ("auth.json", "config.yaml", "shared/nous_auth.json", "state.db", "state.db-wal", "state.db-shm")
HERMES_SESSIONS = "sessions"
HERMES_SESSIONS_NEWEST = 40  # the login folder is capped (deploy/logins.py): keep only the newest transcripts
HERMES_FILE_CAP = 6 << 20  # one file over this is left out, so the login write back never refuses the whole folder (cap is 8 MiB)
HERMES_SESSIONS_BUDGET = 32 << 20  # bytes of transcripts copied in one direction
HERMES_LINE_PLACED = "project %s: Hermes: %d state files placed"


def _hermes_auth_paths(project) -> tuple:
    """(the copy in the login folder of the project home, the copy in the data root of the image)."""
    return (os.path.join(project.home, ".hermes", HERMES_AUTH), os.path.join(HERMES_DIR, "home", HERMES_AUTH))


def _hermes_plain(base, rel) -> bool:
    """True when `base/rel` is a regular file of at most HERMES_FILE_CAP bytes with no symlink on the way."""
    import stat as stat_mod
    path = os.path.join(base, rel)
    try:
        if not login_store._no_link_on_the_way(base, rel):
            return False
        st = os.lstat(path)
    except OSError:
        return False
    return stat_mod.S_ISREG(st.st_mode) and st.st_size <= HERMES_FILE_CAP


def _hermes_sessions(base) -> list:
    """Relative paths of the newest transcript files under `base/sessions` (plain files only, newest first, within the budget)."""
    folder = os.path.join(base, HERMES_SESSIONS)
    try:
        names = [n for n in os.listdir(folder) if _hermes_plain(base, f"{HERMES_SESSIONS}/{n}")]
        names.sort(key=lambda n: os.lstat(os.path.join(folder, n)).st_mtime, reverse=True)
    except OSError:
        return []
    kept, used = [], 0
    for n in names[:HERMES_SESSIONS_NEWEST]:
        size = os.lstat(os.path.join(folder, n)).st_size
        if used + size > HERMES_SESSIONS_BUDGET:
            break
        used += size
        kept.append(f"{HERMES_SESSIONS}/{n}")
    return kept


def _hermes_wanted(base) -> list:
    return [rel for rel in HERMES_STATE_FILES if _hermes_plain(base, rel)] + _hermes_sessions(base)


def _hermes_copy(src_base, dst_base, rel, *, only_changed=False) -> bool:
    """Copy one plain file, mode 600 (folders 700). With `only_changed`, a copy with the same bytes is left alone. True when copied."""
    import filecmp  # here, not at the top: the docs name the line of CHILD_TOKEN_NAMES (tests/test_g0379_guide_points.py)
    src, dst = os.path.join(src_base, rel), os.path.join(dst_base, rel)
    if only_changed and os.path.isfile(dst) and not os.path.islink(dst) and filecmp.cmp(src, dst, shallow=False):
        return False
    if os.path.islink(dst):
        os.unlink(dst)
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o600)
    return True


def _user_ids(project):
    """(uid, gid) of the project's user, or None when there is no such user (a test with a fake runner)."""
    try:
        import pwd
        found = pwd.getpwnam(project.user)
        return found.pw_uid, found.pw_gid
    except (KeyError, ImportError, TypeError):
        return None


def hermes_handoff(project, run=_run, out=print) -> str:
    """Hand `/opt/hermes` to the project user and put the owner's Hermes state (sign in, provider choice, sessions) into its data
    root. One fixed line, plus a count line when state files were placed. Returns `absent`, `handed` or `failed`. It never raises
    and never says what a file holds. A slice goes on after any answer."""
    try:
        if not os.path.isdir(HERMES_DIR):
            out(HERMES_LINE_ABSENT % project.id + (HERMES_HASH_WORDS if hermes_hash_changed() else ""))  # G-0666c: the build said why
            return "absent"
        problem = None
        placed = 0
        login = os.path.join(project.home, ".hermes")
        data = os.path.join(HERMES_DIR, "home")
        if os.path.isdir(login) and not os.path.islink(login):
            try:
                os.makedirs(data, exist_ok=True)
                for rel in _hermes_wanted(login):
                    placed += 1 if _hermes_copy(login, data, rel) else 0
            except OSError:
                problem = "login_copy"
        if run(["chown", "-R", f"{project.user}:{project.user}", HERMES_DIR]) != 0:
            problem = "chown"
        if problem:
            out(HERMES_LINE_FAILED % (project.id, problem))
            return "failed"
        if placed:
            out(HERMES_LINE_PLACED % (project.id, placed))
        out(HERMES_LINE_HANDED % (project.id, project.user))
        return "handed"
    except Exception:  # noqa: BLE001  a hand off that cannot run leaves Hermes as it was; the slice goes on
        out(HERMES_LINE_FAILED % (project.id, "error"))
        return "failed"


def hermes_keep(project) -> bool:
    """Copy the Hermes state that changed during the slice (refreshed sign in, config, sessions) from the data root back into the
    login folder of the home, where the write back collects it. Only when the login folder is there. Files are copied by bytes (a
    rename in Hermes would replace a link), the newest transcripts only, and transcripts that fall outside the newest set are
    removed from the login folder so it stays under the login caps. Never raises. Returns True when it copied anything."""
    try:
        login = os.path.join(project.home, ".hermes")
        data = os.path.join(HERMES_DIR, "home")
        if not (os.path.isdir(data) and os.path.isdir(login)) or os.path.islink(login):
            return False
        copied = False
        wanted = _hermes_wanted(data)
        for rel in wanted:
            try:  # G-0412: one file that cannot be copied never stops the rest (auth.json and shared/nous_auth.json go as a pair)
                copied = _hermes_copy(data, login, rel, only_changed=True) or copied
            except OSError:
                pass
        keep = {os.path.basename(rel) for rel in wanted if rel.startswith(HERMES_SESSIONS + "/")}
        old = os.path.join(login, HERMES_SESSIONS)
        if os.path.isdir(old) and not os.path.islink(old) and os.path.isdir(os.path.join(data, HERMES_SESSIONS)):
            for name in os.listdir(old):
                path = os.path.join(old, name)
                if name not in keep and os.path.isfile(path) and not os.path.islink(path):
                    os.unlink(path)
        return copied
    except (OSError, ValueError):
        return False


def mirror_flag(project, store) -> None:
    """The owner's stop flag on the Volume, copied into the project's home where the driver looks."""
    flag = os.path.join(project.home, driver.STOP_FLAG)
    try:
        if snapshot.stop_asked(store):
            open(flag, "a").close()
        elif os.path.exists(flag):
            os.unlink(flag)
        finish = os.path.join(project.home, driver.FINISH_FLAG)  # G-0723a: the same for the finish flag
        if snapshot.finish_asked(store):
            open(finish, "a").close()
            stamp = os.stat(os.path.join(store, snapshot.FINISH)).st_mtime  # the time the owner set the flag: the cap of finish mode counts from it, in every container
            os.utime(finish, (stamp, stamp))
        elif os.path.exists(finish):
            os.unlink(finish)
    except OSError:
        pass


def _save_on_term(project, store, live, out, commit) -> None:
    """H04 (Q-1831): a SIGTERM (Modal preemption): the changed files go to the Volume first, inside the 30 s of grace. Q-1806, Q-1849: a failure
    is said as one line with the type of the exception (it was passed over in silence); the end steps of the slice still run."""
    if not (TERM_SEEN.is_set() and live is not None):
        return
    try:
        got = live.on_term()
        snapshot.mark_cut(store)
        snapshot.release(store)  # the lease goes back before anything slow: a restart that finds it held would do nothing
        if got is not None:
            out(TERM_SAVED_LINE % (project.id, got, int(TERM_BUDGET_S)))
        else:
            out(TERM_NOT_SAVED_LINE % project.id)
        commit()
    except Exception as e:  # noqa: BLE001  the end steps of the slice still run
        try:
            out(TERM_FAILED_LINE % (project.id, type(e).__name__))
        except Exception:  # noqa: BLE001
            pass


CODE_LINE = "Code: commit %s of the uploaded tree (local checkout, dirty: %s)"  # n55 (N4)
CODE_UNKNOWN = "Code: commit unknown"
_RUN_COMMIT = re.compile(r"([0-9a-f]{7,40}) (yes|no)")


def code_line(run_commit="") -> str:
    """n55 (N4): the commit the run's code was uploaded from, from `run_commit` (`SHORTSHA yes|no`, given by `modal_projects.py` from the owner's
    checkout: `modal run` reads it when it runs, a deployed app carries the one of its deploy). Anything else is `Code: commit unknown`. Pure."""
    got = _RUN_COMMIT.fullmatch(str(run_commit).strip())
    return CODE_LINE % got.groups() if got else CODE_UNKNOWN


def run_slice(project, slice_s: int, store, *, run=_run, exists=user_exists, environ=None, commit=lambda: None,
              reload=None, now=time.time, out=print, which=None, pin="", version_of=_version_of, logins=None,
              save_logins=None, logins_commit=lambda: None, owner_of=None, chown=os.chown, capture=None,
              probe=None, session_runner=None, test_mode=False, proxy_starter=None, run_commit="") -> dict:
    """One slice. `logins` is the folder where the private Volume of sign ins is mounted (None: no sign in files, only
    the token variable). Only the folder of the project's owner is read (`project.owner`, a user id); with no owner, or
    no folder for it, no sign in file is copied and a CLI that needs one is not signed in. There is no fallback. `save_logins(payload)` keeps refreshed sign in files (default: write them into `logins`)."""
    environ = os.environ if environ is None else environ
    SLICE_TIMES.clear()  # G-0706d: the timings of the steps of one slice
    if out is print:  # G-0686e (R1-07, R3-15): the lines of the container carry the time and `[project]` like the driver's lines, in one form
        out = tagged_print(project.id)
        os.environ.setdefault("UMWAYI_LOG_TAG", project.id)  # the credential proxy (a child of this process) reads it, so its lines carry the same tag
    capture = _capture if capture is None and run is _run else capture
    try:
        from umwayi import clienable
        clienable.export(store, environ)  # G-0427: the owner's CLI flags become words of the environment: every probe and the driver child read them there
    except (TypeError, OSError, ValueError):
        pass  # a fake runner never gets the real capture
    result = {"project": project.id, "label": LABEL, "exit": None, "restored": None, "saved": None, "why": None}
    mode_prev = []  # G-0390: the process environment word of the session design before this slice set it (restored at the end)
    if not project.enabled:
        out(f"Ask me first: project {project.id} is not enabled in the projects file. Nothing was started. "
            "The owner enables the project in deploy/projects.json (one setting) before a slice runs.")
        return dict(result, exit=3, why="not_enabled")
    held_until = snapshot.lease_end(store)  # G-0715k (E41-18): a second container says the lease first and prints no boot block (it only reads here; `take_lease` below still takes it)
    if held_until is not None and held_until > int(now()):
        out(f"project {project.id}: another container holds the lease{lease_words(store, now())}. Nothing was done.")
        return dict(result, exit=0, why="lease_held")
    from umwayi import switches
    try:
        lim = limits_status(store, environ, persist=True)  # G-0399: the first slice that sees the pause keeps its day; the one where the days ran out keeps `off`
        first = switch_states(project, store, environ)
        only_first = snapshot.session_probe_only_asked(store)
    except (TypeError, OSError, ValueError):  # a store that cannot be read shows every switch off
        first, only_first, lim = {}, False, {"until": None, "ended": False}
    switch_said = set()  # G-0674b (F8): the switch lines of this pass, each said once
    switches.say_once(switch_said, out, switches.first_line(first, lim.get("until").isoformat() if lim.get("until") is not None else None))  # G-0379: the state of the switches is the FIRST line of every slice (G-0399: LIMITS PAUSED until DATE)
    if lim.get("ended"):  # G-0399: said once, on the slice where the pause ran out
        out(switches.LINE_LIMITS_ENDED % (switches.LIMITS_DAYS, project.id))
    if only_first:  # G-0379: the owner sees the most an only-this run can spend before it starts
        out(switches.expected_line(len(session_clis(environ)), *session_creates(project, environ)))
    fallback = {}  # the Claude fallback call is a real model call: at most one per slice, both reports share this
    panel_cmds = panel_helpers_of(project)  # Q-1254: the platforms of the project's own panel names
    report = signin_report(project, environ, which, run, capture, fallback=fallback, panel_helpers=panel_cmds)
    for line in report["lines"]:  # one line per helper, names only, before anything is restored or started
        out(line)
    out(code_line(run_commit))  # n55 (N4): which code this run holds
    # a deferred check says nothing yet, and with sign in files to install the OpenCode answer comes after the import
    held = report["deferred"] or bool(logins and report["unchecked"])
    if report["installed"] and report["signed"] < len(panel_cmds) and not held:
        out(panel_short_line(project.id, report["signed"], report["unchecked"], panel_cmds, sit_out_words(report, panel_cmds, environ)))
    # the owner's own folder, or none: a project never reads another user's folder, and has no fallback to the admin's
    login_base = login_store.owner_base(logins, getattr(project, "owner", None)) if logins else None
    on_volume = login_store.present(login_base) if logins else {}
    said_before = {}  # G-0660: what was said once, so the second login line is not a repeat
    final_report = report  # G-0578: the report after the login files are installed is the one the marks come from
    refused_logins = {}  # G-0666c: CLI -> the fixed reason word, for the login files the copy refused
    if logins:
        early = login_store.precheck(login_base)  # G-0666c (e2e31 F1): a CLI that the copy will refuse is not said to be present before it
        say_changed(out, said_before, "logins", login_store.line(project.id, {"present": [c for c, v in on_volume.items() if v and c not in early],
                                                                              "absent": [c for c, v in on_volume.items() if not v],
                                                                              "refused": [c for c in early], "reasons": early}))
        if login_base is None:
            out(f"project {project.id}: no owner is set for this project (the key `owner` of its entry in deploy/projects.json "
                "is missing, empty or not 16 lowercase hex characters), so no sign in file is copied from anyone.")
    # a sign in file is only in the home after the restore, so the check is repeated then (below)
    problem = sign_in_problem(report, any(on_volume.values()))
    if problem:  # said plainly, before anything is restored or started
        out(f"Ask me first: project {project.id} cannot start: {HELPER_TEXT[problem]}. Nothing was started.")
        return dict(result, exit=3, why=problem)
    versions = helper_versions(which, version_of)
    note = pin_note(pin, versions)
    result["helpers"], result["helper_note"] = versions_text(versions, imagecmds_listed()), note
    out(f"project {project.id}: helper versions: {result['helpers']}; pin: {pin or 'none'}.")
    if note:
        out(f"Heads up: project {project.id}: {PIN_TEXT[note]} ({note}). The slice goes on.")
    restarted = snapshot.was_cut(store, int(now()))  # H04 (Q-1832): read before the lease is taken
    if not snapshot.take_lease(store, int(now()), slice_s + 2 * MARGIN_S):
        out(f"project {project.id}: another container holds the lease{lease_words(store, now())}. Nothing was done.")
        return dict(result, exit=0, why="lease_held")
    snapshot.clear_cut(store)
    commit()
    started = now()
    done = threading.Event()
    live = None  # H04: the snapshots of the running slice, made once the driver is about to start
    TERM_SEEN.clear()
    previous = _on_term()
    try:
        if not os.path.isdir(os.path.join(project.home, "root")):
            result["restored"] = snapshot.restore(store, project.home)
            if result["restored"]:  # G-0724e: said once; after a preemption it tells what the restart took up
                out(restored_line(store, result["restored"], restarted))
        if not ensure_user(project, run, exists):
            return dict(result, exit=2, why="user_not_made")
        # G-0450: the helper session stores come back from the Volume AFTER the snapshot, so an old snapshot never rolls a session back
        kept_stores = {}  # G-0450: the signature of each session unit as last copied out; G-0642: `restore` fills it, so the first pass copies nothing back
        try:  # G-0714e (Q-1614): the old session files and snapshots of the Volume go before the restore (deploy/prune.py; UMWAYI_PRUNE=0 turns it off)
            from deploy import prune
            prune.run_store(store, project.home, out)
        except Exception:  # noqa: BLE001  housekeeping never stops a slice
            pass
        sessionstore.restore(store, project.home, _user_ids(project), chown, out, tag=project.id, seen=kept_stores)
        staged = seed.apply(store, project.home, (owner_of or _owner_of)(project), chown, out, project.id, restored=bool(result.get("restored")))  # n59
        if staged is not None:
            result["seed"] = staged
        if logins:
            installed = login_store.install(login_base, project.home, (owner_of or _owner_of)(project), chown, off=logins_off(environ))
            refused_logins = {c: installed["reasons"].get(c) for c in installed.get("refused", ())}  # G-0666c
            for c in refused_logins:
                on_volume[c] = False  # the helper count below must not call a CLI with refused login files working
            say_changed(out, said_before, "logins", login_store.line(project.id, installed))  # G-0660: not said twice with the same words
            imported = import_opencode(project, run, capture, out, which)
            if imported is not None:
                result["opencode_import"] = imported
            if imported == 0:
                warm_opencode_catalog(project, out, which)  # G-0438
            again = signin_report(project, environ, which, run, capture, fallback=fallback,
                                  opencode_ok=imported == 0 and bool(on_volume.get("opencode")), panel_helpers=panel_cmds)
            final_report = again
            said_lines = set(report["lines"])  # G-0686e (R1-01: six `installed, sign_in_unchecked` lines said twice): a line the first report said is not said again
            for text in again["lines"]:
                if text not in said_lines:
                    out(text)
            if held and again["signed"] < len(panel_cmds):  # the line that was held back, now with real counts
                out(panel_short_line(project.id, again["signed"], again["unchecked"], panel_cmds, sit_out_words(again, panel_cmds, environ)))
            if sign_in_problem(again) is not None:
                out(f"Ask me first: project {project.id} cannot start: {HELPER_TEXT[NO_SIGN_IN]}. Nothing was started.")
                return dict(result, exit=3, why=NO_SIGN_IN)
        if refused_logins:  # G-0666c: the probes (here and in the driver) leave these CLIs alone and say why
            environ = dict(environ or {})
            environ[REFUSED_ENV] = refused_word(refused_logins)
        probe_from = now()
        cop_result = copilot_run(project, environ, which)  # G-0681e (e2e33 A1): the one run of this slice, before the probes, so the verdict and the check line agree
        cop_word = copilot_word(cop_result)
        if cop_word:
            environ = dict(environ or {})
            environ[COPILOT_ENV] = cop_word
        early_told = []  # G-0681e (e2e33 A3): True once this early pass said its lines; with no agents file placed yet it says none and the driver says all of them after the seed step
        marked = signin_marks(project, final_report.get("states") or {}, out, chown=chown, probe=signin_probe(project, environ, which), environ=environ,
                              absent=tuple(c for c in ("hermes",) if not (which or shutil.which)(c)), early=True, told=early_told)  # G-0578: before the loops start, no model call
        took = signin_probe_line(project.id, now() - probe_from)  # G-0671 (e2e31 B6): 93 s of probes passed with no line; the time is said
        if took:
            out(took)
        cop = copilot_check(project, environ, which, marked, result=cop_result)  # G-0673t: one fact line, once per slice
        if cop:
            out(cop)
            if cop_word == "fail":
                out(COPILOT_DISAGREE_LINE % (project.id, "timeout" if cop_result[2] else cop_result[0]))
        if marked:  # G-0596: one fixed line says how to sign in, and that the next slice goes on by itself
            out(SIGNIN_FIX_LINE % ", ".join(marked))
        hermes_handoff(project, run, out)  # G-0404: before anything starts as the project user
        mirror_flag(project, store)
        env = child_environ(project, environ)
        if test_mode is True:  # G-0534: only the manual run (`once --test-mode`); the schedule never passes it
            from deploy import testmode
            env[testmode.ENV] = "1"
        if restarted:
            env[RESTARTED_ENV] = "1"  # the driver's ask clock line says a restart redid the slice
        env[VERSIONS_ENV], env[PIN_ENV] = result["helpers"], pin or "none"  # the driver writes them into the logbook
        for key, value in GIT_IDENTITY:
            run(as_user(project, ["git", "config", "--global", key, value]), env=env)
        driver_s = slice_s
        only = snapshot.session_probe_only_asked(store)
        states = switch_states(project, store, environ)  # G-0375: every step that spends requests is off until the owner turns it on
        from umwayi import switches
        for name in switches.NAMES:
            switches.say_once(switch_said, out, switches.line(name, states[name], project.id, len(session_clis(environ))))  # G-0674b (F8)
        mode_on = states.get(switches.MODE_NAME) is True  # G-0390 (Q-1146): the session design; per agent is the default, shared_sessions turns the shared one on
        if mode_on:
            out(switches.LINE_MODE_ON % project.id)
            environ = dict(environ or {})
            environ[switches.MODE_ENV] = "1"
            env[switches.MODE_ENV] = "1"
            mode_prev.append(os.environ.get(switches.MODE_ENV))  # the in process calls of the probe step read the process environment
            os.environ[switches.MODE_ENV] = "1"
        env[switches.LIMITS_ENV] = "1" if states.get(switches.LIMITS_NAME) else "0"  # G-0396: the driver child's Boot reads this word
        if states.get(switches.LIMITS_NAME) and lim.get("until") is not None:
            env[switches.LIMITS_UNTIL_ENV] = lim["until"].isoformat()  # G-0421: the last day, so the main goal pass can say it
        if states.get(switches.LIMITS_NAME):
            out(switches.LINE_LIMITS_ON % project.id)
        needs_on = states.get(switches.NEEDS_YOU_NAME) is not False  # G-0439: on by default
        env[switches.NEEDS_YOU_ENV] = "1" if needs_on else "0"  # the driver child reads this word (umwayi/needsyou.py enabled)
        out((switches.LINE_NEEDS_YOU_ON if needs_on else switches.LINE_NEEDS_YOU_OFF) % project.id)
        count_c, per_c = session_creates(project, environ)
        if per_c and count_c:  # G-0399 (Q-1152): the most new sessions this run can open, said before it starts
            out(switches.CREATES_LINE % count_c)
        out(gate_env_line(env))  # G-0399 (Q-1159): the names the Claude gate check would receive, never a value
        from umwayi import helpersession as _hs
        out(_hs.mode_line(os.path.join(project.home, "root"), environ))  # G-0390: one line, the mode and its record count
        if probing_on(environ):  # G-0605: the driver runs the marks and the probes again once agents.yaml is readable
            env[driver.SIGNIN_ENV] = signin_states_word(final_report.get("states"))
            env[driver.SIGNIN_SAID_ENV] = "1" if early_told else "0"  # G-0681e: the driver repeats nothing the early pass said
            env[REFUSED_ENV] = refused_word(refused_logins)
            if cop_word:
                env[COPILOT_ENV] = cop_word  # the driver's probe reads the same result
        env["UMWAYI_POOL"] = "0" if str(environ.get("UMWAYI_POOL", "")).strip() == "0" else "1"  # G-0715l: the driver runs one pool pass a slice
        env[driver.WARM_ENV] = "0" if os.environ.get("UMWAYI_OPENCODE_OWN_DB") == "0" else "1"  # G-0468: the driver warms each OpenCode agent's database after its seed step
        env["UMWAYI_SEED_GOAL"] = "1" if states["seed_goal"] else "0"  # the driver child reads these two (the seed steps)
        env["UMWAYI_SEED_QUEUE"] = "1" if states["seed_queue"] else "0"
        got = {}
        judge_on = switches.judge_is_on(environ, snapshot.switches_asked(store), only)  # G-0417: in an only-this run by itself, else by its flag
        if (logins or only) and (states["session_probe"] or states["model_rows"] or only or judge_on):  # G-0370: before the seed pushes and Boot (the driver)
            try:
                got = session_probe_step(project, on_volume, which or shutil.which, environ, out, slice_s, now=now,
                                         owner=(owner_of or _owner_of)(project), runner=session_runner, only=only,
                                         rows_on=states["model_rows"], sessions_on=states["session_probe"] or only, judge_on=judge_on)
                used = max(0, int(now() - started))
            except Exception:  # noqa: BLE001
                out(f"project {project.id}: session probe step failed, the slice goes on.")
                got, used = {}, 0
            driver_s = max(60, slice_s - used)
        env[switches.SPENT_ENV_SESSION] = str(int((got or {}).get("turns", 0) or 0))  # G-0376: what this slice measured; the driver prints the line
        env[switches.SPENT_ENV_ROWS] = str(int((got or {}).get("row_turns", 0) or 0))
        if only:
            snapshot.set_session_probe_only(store, False)
            out(switches.spent_line(env[switches.SPENT_ENV_SESSION], env[switches.SPENT_ENV_ROWS], 0, 0))  # no driver runs: the seed steps spent nothing
            if (got or {}).get("judge_turns"):  # G-0417: the judge probe turns, measured apart
                from deploy import judgeprobe
                out(judgeprobe.SPENT_LINE % int(got["judge_turns"]))
            if (got or {}).get("acp_turns"):  # G-0423: the ACP probe requests, measured apart
                from deploy import acpprobe
                out(acpprobe.SPENT_LINE % int(got["acp_turns"]))
            out(sessionprobe_only_line())
            result["exit"] = 0
            done.set()
            if logins:
                _note_refused(result, timed("sign in refresh", _end_logins, project, login_base, save_logins, logins_commit, out))
            result["saved"] = timed("snapshot", snapshot.save, project.home, store, log=out)
            if result["saved"] is None:
                result["why"], result["exit"] = "snapshot_not_saved", 2
            return result
        if logins and probing_on(environ):  # G-0355: probes of the signed in CLIs without a fresh record, then the count
            used = probe_step(project, on_volume, which or shutil.which, environ, out, slice_s, now=now,
                              owner=(owner_of or _owner_of)(project), probe=probe)
            driver_s = max(60, slice_s - int(used))  # the driver gets the slice that is left

        live = SliceSnapshots(project.home, store, snapshot_every_s(environ), out=out, kept=kept_stores)
        idle_units = idle_store_paths(project)  # Q-1884: units of a helper that is benched or out of usage are not copied again while the store holds them

        def keep_flag():
            while not done.wait(FLAG_EVERY_S):
                try:
                    if reload is not None:
                        reload()
                    mirror_flag(project, store)
                except Exception:  # noqa: BLE001  a Volume that cannot be read again leaves the flag as it was
                    pass
                try:  # G-0450: a store a helper run changed is copied out within a minute, so a killed slice loses at most one run
                    if timed("session store save", sessionstore.save_changed, store, project.home, kept_stores, out, tag=project.id, idle=idle_units):
                        commit()
                except Exception:  # noqa: BLE001
                    pass
                if live.due() and not done.is_set():
                    try:  # a snapshot of the running slice; one that cannot be written leaves the earlier ones whole
                        if live.save() is not None:
                            commit()
                    except Exception:  # noqa: BLE001
                        pass

        threading.Thread(target=keep_flag, daemon=True).start()
        argv = as_user(project, ["python3", "-B", "-m", "deploy.driver", "run", project.id, "--slice-seconds", str(driver_s)])
        try:
            with harness_proxy(login_base, environ, out, project.id, starter=proxy_starter, root=os.path.join(project.home, "root"), now=now, owner=(owner_of or _owner_of)(project)) as proxy_env:  # G-0560, G-0691b
                env.update(proxy_env)
                result["exit"] = run(argv, cwd=TOOL, env=env, timeout=slice_s + MARGIN_S)
        except subprocess.TimeoutExpired:
            result["exit"], result["why"] = 2, "driver_timeout"
        done.set()
        clean = result["exit"] == 0 and not result["why"]  # N35 (Q-1937): a driver that ended cleanly leaves the SIGTERM delta to cover a kill in the end steps
        try:  # G-0724e (E49-02): a snapshot BEFORE the long end steps, so a preemption inside them loses nothing of the slice
            if clean:
                out(LINE_BEFORE_END_SKIPPED % project.id)
            elif live.before_end() is not None:
                commit()
        except Exception:  # noqa: BLE001
            pass
        try:  # G-0450: the last copy of the session stores, whatever the snapshot does
            if timed("session store save", sessionstore.save_changed, store, project.home, kept_stores, out, force=True, tag=project.id, idle=idle_units):
                commit()
            sessionstore.say_totals(kept_stores, out, tag=project.id)  # G-0715k (E41-51): one totals line, after the slice end pass
        except Exception:  # noqa: BLE001
            pass
        if logins:  # the sign ins leave the home before the snapshot is written
            _note_refused(result, timed("sign in refresh", _end_logins, project, login_base, save_logins, logins_commit, out))
        skipped = snapshot.sessions_over_cap(project.home)  # G-0344 point 1: a session file over the cap is left out, and said
        if skipped:
            out(snapshot.SESSION_CAP_LINE % skipped)
        result["saved"] = timed("snapshot", snapshot.save, project.home, store, log=out, skip_sessions=sessionstore.covered_paths(project.home, store, kept_stores))  # N50 (Q-1938)
        if result["saved"] is None:
            result["why"] = result["why"] or "snapshot_not_saved"
            result["exit"] = result["exit"] or 2
        return result
    finally:
        done.set()
        _save_on_term(project, store, live, out, commit)
        if mode_prev:
            if mode_prev[0] is None:
                os.environ.pop("UMWAYI_SHARED_SESSIONS", None)
            else:
                os.environ["UMWAYI_SHARED_SESSIONS"] = mode_prev[0]
        if logins:  # whatever way the slice ended (an error, a kill signal), no copy stays in the home
            timed("sign in refresh", _end_logins, project, login_base, save_logins, logins_commit, out)
        _restore_term(previous)
        snapshot.release(store)
        commit()
        out(times_line(project.id, SLICE_TIMES))  # G-0706d (Q-1441, Q-1487): the seconds of the three container steps, one line after the driver ended
        out(f"project {result['project']} ({LABEL}): exit {result['exit']}, snapshot restored {result['restored']}, "
            f"saved {result['saved']}")


def _owner_of(project):
    """(uid, gid) of the project's user, or None when it cannot be read."""
    import pwd
    try:
        entry = pwd.getpwnam(project.user)
        return entry.pw_uid, entry.pw_gid
    except KeyError:
        return None


def _note_refused(result, refused) -> None:
    """G-0412: a refused count above 0 stays in the slice report (the key is absent when nothing was refused)."""
    if isinstance(refused, int) and refused > 0:
        result["sign_in_refused"] = max(refused, result.get("sign_in_refused", 0))


def logins_off(environ=None) -> tuple:
    """G-0553: the CLIs whose sign in files must not be copied into a slice because the owner has not switched the route on. Today only
    `bedrock` (a paid route, off by default: `umwayi/clienable.py`; the owner switches it on with `python3 -m deploy.container cli PROJECT enable bedrock`). G-0559: the two harness routes are on by default (owner order 2026-12-24), so the files copy by default; a word 0 for both and for `bedrock` returns `("bedrock",)`."""
    from umwayi import clienable
    on = clienable.is_on("bedrock", environ)  # G-0560: the two harness routes no longer get the files; they reach Bedrock through the credential proxy (harness_proxy)
    return () if on else ("bedrock",)


@__import__("contextlib").contextmanager  # G-0560: no new import line above (the docs pin line numbers of this file)
def harness_proxy(login_base, environ, out, project_id, starter=None, root=None, verdict=None, now=time.time, every=None, owner=None):
    """G-0560: while a Bedrock harness route (`bedrock-opencode`, `bedrock-aider`) is on and the project has a login folder, run the credential proxy
    (deploy/proxylaunch.py) around the driver. Yields the two environment words for the driver, or `{}` (switch off, no folder, or the proxy did not
    start: then every harness run is refused by umwayi with `Bedrock harness: no credential proxy, run refused`; the files are never handed over instead).
    The folder is the `.aws` folder of the project owner's login folder on the Volume, read by the proxy as root.
    G-0566: the proxy gets the slice and run call caps, and a thread (`watch_stop`) computes the 5 percent stop every 5 seconds and writes it into the
    stop file. `verdict` is a function with no argument that gives the stop line or None; with none, `stop_verdict` reads the ledger of `root`."""
    from umwayi import clienable
    if login_base is None or not any(clienable.is_on(cli, environ) for cli in ("bedrock-opencode", "bedrock-aider")):
        yield {}
        return
    from deploy import proxylaunch
    start = starter or proxylaunch.running
    manager = start(os.path.join(login_base, ".aws"), require_root=True, **({"owner": owner} if owner else {}))  # G-0691b: the token folder is the project user's alone
    try:
        info = manager.__enter__()
    except proxylaunch.ProxyUnavailable as e:
        out(f"project {project_id}: {e}. Harness runs on Bedrock are refused this slice.")
        yield {}
        return
    finished = threading.Event()
    try:
        out(f"project {project_id}: Bedrock credential proxy running (separated from the project user: {proxylaunch.separated()}; "
            + (f"call caps {info.get('slice_cap')} a slice, {info.get('run_cap')} a run)." if info.get('slice_cap') or info.get('run_cap') else "no call cap of its own: only the 5 percent stop and the upstream limit it)."))  # G-0706a (E37-17)
        if root is not None:
            out(f"project {project_id}: " + credit_start_line(root, now))  # G-0709p2 (G-0402 ask 3)
        if verdict is None and root is not None:
            base = ledger_spend(root, now)
            verdict = lambda: stop_verdict(root, info["usage_file"], base, now)  # noqa: E731
        if verdict is not None and info.get("stop_file"):
            threading.Thread(target=watch_stop, args=(info["stop_file"], verdict, finished, every, out), daemon=True).start()
        yield ({**info["env"], proxylaunch.proxyaccess.TOKENS_ENV: info["tokens_file"]} if info.get("tokens_file") else info["env"])  # G-0687e (R1-27): the run can read its own token total
    finally:
        finished.set()
        manager.__exit__(None, None, None)


STOP_EVERY_S = 5  # G-0566: how often the container computes the 5 percent stop while a slice runs


def watch_stop(stop_file, verdict, finished, every=None, out=None):
    """G-0566: until `finished` is set, wait `every` seconds (5), ask `verdict()` for the stop line and, when there is one, write it into the proxy stop
    file (mode 0600) and return it: the proxy then refuses every call. The line is never removed (the slice ends the proxy). A verdict that raises
    is skipped, because the `_reserve` check of agents.py still stops every new run. `finished.wait(seconds)` is the only clock, so a test passes a fake."""
    while not finished.wait(STOP_EVERY_S if every is None else every):
        try:
            line = verdict()
        except Exception:  # noqa: BLE001  a ledger that cannot be read this time is read again at the next turn
            continue
        if line:
            tmp = f"{stop_file}.{os.getpid()}.tmp"  # whole or not at all: the proxy never reads a half written line
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(str(line)[:300])
            os.replace(tmp, stop_file)
            if out is not None:
                out(f"Bedrock credential proxy: stop line written ({line})")
            return line
    return None


def _day(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now()))


def ledger_spend(root, now=time.time) -> int:
    """G-0566: the Bedrock UU of the ledger now (the baseline of a slice), or 0 when there is no reading or the ledger cannot be read."""
    from umwayi import bedrockgate, budget, credits
    try:
        got = credits.read(root).get(bedrockgate.PLATFORM)
        return bedrockgate.spent_uu_since(budget.read_ledger(root), got.read, budget.harness_names(root)) if got is not None else 0
    except Exception:  # noqa: BLE001
        return 0


def credit_start_line(root, now=time.time) -> str:
    """G-0709p2 (G-0402 ask 3): the Bedrock credits left in UU at slice start and the stop level in UU, read from credits.yaml and the ledger by the
    same `bedrockgate.status` the stop uses. Never raises: a root that cannot be read gives the no reading line."""
    from umwayi import bedrockgate, budget, credits
    try:
        got = bedrockgate.status(credits.read(root), budget.read_ledger(root), _day(now), budget.harness_names(root))
    except Exception:  # noqa: BLE001
        got = None
    return bedrockgate.start_line(got)


def stop_verdict(root, usage_file, baseline_uu, now=time.time):
    """G-0566: the 5 percent stop line or None, by the SAME function the `_reserve` check uses (`bedrockgate.check`), with the proxy spend added (the
    larger of the ledger's and the proxy's spend in this slice, see `bedrockgate.extra_uu`)."""
    from deploy import proxylaunch
    from umwayi import bedrockgate, budget, credits, units
    day = _day(now)
    try:
        readings = credits.read(root)
    except Exception:  # noqa: BLE001  a broken credits.yaml is no reading, as in agents.py
        readings = None
    used = bedrockgate.proxy_uu(proxylaunch.usage_by_model(usage_file), units.load(root, day).models)
    return bedrockgate.check(readings, budget.read_ledger(root), day, budget.harness_names(root), used, baseline_uu)


def _end_logins(project, base, save, commit, out) -> int:
    """Keep what a CLI refreshed, then delete every sign in copy from the home. Safe to call twice: the second call finds
    nothing to keep and nothing to delete. It never raises and never says what a file holds. Returns how many files were refused."""
    refused = 0
    try:
        hermes_keep(project)  # G-0404: a refreshed Hermes sign in joins the login folder before it is collected
        changed = login_store.collect(base, project.home) if base is not None else {}
        if changed:
            answer = (save or (lambda payload: login_store.write_back_reasons(base, payload)))(changed) or (0, 0)
            written, refused = answer[0], answer[1]
            named = list(answer[2]) if len(answer) > 2 and isinstance(answer[2], (list, tuple)) else []  # G-0412: the words of the write itself
            commit()
            out(f"project {project.id}: refreshed sign in files kept on the private Volume: {written}, refused: {refused}.")
            if refused:  # G-0409: which CLI and the fixed word, never a file name
                if not named:
                    try:
                        named = login_store.refusals(base, changed)
                    except Exception:  # noqa: BLE001  the naming is a help, never a reason to lose the line above
                        named = []
                out(f"project {project.id}: sign in files refused: " + (", ".join(named) if named else "not named (the write itself failed)") + ".")
    except Exception:  # noqa: BLE001  a refresh that cannot be kept means the owner signs in again; the copies still go
        out(f"project {project.id}: refreshed sign in files could not be kept on the private Volume.")
    login_store.remove(project.home)
    return refused if isinstance(refused, int) else 0


RESTARTED_ENV = "UMWAYI_RESTARTED"  # H04: "1" for the driver of a slice that follows a container that was stopped inside its slice (`askclock.RESTART_ENV` is the same name)
TERM_SEEN = threading.Event()  # H04: set by the SIGTERM handler, read by the end steps of `run_slice`
TERM_BUDGET_S = snapshot.DELTA_BUDGET_S
LINE_BEFORE_END_SKIPPED = ("project %s: no snapshot before the end steps, the driver ended cleanly; a kill in them is covered by the "
                           "SIGTERM delta, and the snapshot after them follows.")  # N35 (Q-1937)
TERM_SAVED_LINE = "project %s: SIGTERM: the files changed since snapshot %d were saved in the %d s of grace; a restart unpacks them on top of it."
TERM_NOT_SAVED_LINE = "project %s: SIGTERM: no changed files could be saved (no snapshot yet, or the Volume refused)."
TERM_FAILED_LINE = "project %s: SIGTERM: the save of the changed files stopped with %s."


def _on_term():
    """Turn a SIGTERM into SystemExit so the `finally` of the slice runs and the sign in copies are deleted. Only the
    main thread may set a handler; anywhere else nothing changes."""
    def handler(signum, frame):
        TERM_SEEN.set()
        raise SystemExit(128 + signum)
    try:
        return signal.signal(signal.SIGTERM, handler)
    except (ValueError, OSError):
        return None


def _restore_term(previous) -> None:
    if previous is not None:
        try:
            signal.signal(signal.SIGTERM, previous)
        except (ValueError, OSError):
            pass


LEASE_SHELL_WORDS = ("; an owner shell holds it (a terminal opened with the shell command): type exit twice in that terminal, "
                     "so the snapshot is written and the lease is given back")  # G-0717z (E44-01)
LEASE_SLICE_WORDS = ("; that is longer than a shell holds it, so it comes from a slice: a fresh shell opened after the slice ends "
                     "reads the Volume again")


def lease_words(store, now) -> str:
    """G-0386 (Q-1139): ` until YYYY-MM-DDTHH:MM:SSZ` from the number in the lease file, and, when that end is more than 4 hours
    away, the words that it comes from a slice. Empty when the number cannot be read. Fixed words and one time, nothing else."""
    try:
        end = snapshot.lease_end(store)
        if end is None:
            return ""
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))
        if snapshot.shell_holds(store):  # G-0717z (E44-01): the lease is the owner's shell, not a container
            return f" until {when}" + LEASE_SHELL_WORDS
        return f" until {when}" + (LEASE_SLICE_WORDS if end - int(now) > SHELL_LEASE_S else "")
    except Exception:  # noqa: BLE001  never raises: a store or a time that cannot be read gives the old message text
        return ""


SHELL_LEASE_S = 4 * 3600  # how long a session may hold the project: no slice starts meanwhile


def open_shell(project, store, *, run=_run, exists=user_exists, environ=None, commit=lambda: None, now=time.time,
               out=print, shell=("/bin/sh", "-l")) -> dict:
    """Q-m5: a terminal session in a project's root, for what only a person does (start the first goal, read a plan,
    approve it, answer a question). The same steps as a slice around a shell in place of the driver: the lease, the
    newest good snapshot, the project's user, then an interactive shell as that user in its root, with the terminal of
    whoever called this. When the shell ends, the next snapshot is written and the lease is given back, so the next
    slice goes on from what the person did. A project need not be enabled for this."""
    environ = os.environ if environ is None else environ
    result = {"project": project.id, "exit": None, "restored": None, "saved": None, "why": None}
    if not snapshot.take_lease(store, int(now()), SHELL_LEASE_S):
        out(f"project {project.id}: another container holds the lease{lease_words(store, now())}"
            + ("" if snapshot.shell_holds(store) else " (a slice is running)") + ". Try again when it has ended.")
        return dict(result, exit=3, why="lease_held")
    snapshot.mark_shell(store)  # G-0717z (E44-01): a slice that meets this lease says an owner shell holds it
    commit()
    try:
        if not os.path.isdir(os.path.join(project.home, "root")):
            result["restored"] = snapshot.restore(store, project.home)
        if not ensure_user(project, run, exists):
            return dict(result, exit=2, why="user_not_made")
        env = child_environ(project, environ)
        env["TERM"] = environ.get("TERM", "xterm")
        for key, value in GIT_IDENTITY:
            run(as_user(project, ["git", "config", "--global", key, value]), env=env)
        root = os.path.join(project.home, "root")
        out(f"project {project.id}: a shell as {project.user}. umwayi is: python3 -m umwayi --root {root} ... "
            "Type exit when you are done: the snapshot is written then.")
        result["exit"] = run(as_user(project, list(shell)), cwd=root if os.path.isdir(root) else project.home, env=env)
        result["saved"] = snapshot.save(project.home, store)
        if result["saved"] is None:
            result["why"], result["exit"] = "snapshot_not_saved", 2
        return result
    finally:
        snapshot.release(store)
        commit()
        out(f"project {result['project']}: shell ended, snapshot restored {result['restored']}, saved {result['saved']}. "
            "Wait for this container to end before the next slice: the Volume is committed then.")


def main(argv=None, out=print, **kw) -> int:
    """`python3 -m deploy.container shell PROJECT [--projects FILE] [--store DIR]`, run as root inside the container that
    `modal shell deploy/modal_projects.py::shell_project` opens."""
    import sys
    from deploy import projects as pj
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "session-probe-now":
        dry, again = "--dry-run" in argv, "--again" in argv
        rest = [a for a in argv if a not in ("--dry-run", "--again")]
        try:
            if len(rest) < 2 or len(rest) % 2:
                raise ValueError
            options = dict(zip(rest[2::2], rest[3::2]))
            if set(options) - {"--projects", "--store"}:
                raise ValueError
            project = pj.find(pj.load(options.get("--projects", pj.FILE)), rest[1])
        except (ValueError, pj.ProjectsError):
            out("usage: python3 -m deploy.container session-probe-now PROJECT [--dry-run] [--again] [--projects FILE] [--store DIR]")
            return 64
        return session_probe_now(project, options.get("--store", f"/vol/{project.id}"), dry_run=dry, out=out, again=again, **kw)["exit"]
    if argv and argv[0] == "cli":  # G-0427: the owner's switch of each CLI: list, enable, disable, reset
        try:
            tail = [a for a in argv[2:]]
            options = {}
            while len(tail) >= 2 and tail[-2] in ("--projects", "--store"):
                options[tail[-2]] = tail[-1]
                tail = tail[:-2]
            if len(argv) < 3:
                raise ValueError
            project = pj.find(pj.load(options.get("--projects", pj.FILE)), argv[1])
        except (ValueError, pj.ProjectsError):
            out("usage: python3 -m deploy.container cli PROJECT list | enable NAME | disable NAME | reset NAME [--projects FILE] [--store DIR]")
            return 64
        from umwayi import clienable
        return clienable.command(tail, options.get("--store", f"/vol/{project.id}"), project.id, environ=os.environ, out=out)
    if argv and argv[0] == "switch":
        try:
            if len(argv) < 4 or len(argv) % 2 or argv[3] not in ("on", "off"):
                raise ValueError
            options = dict(zip(argv[4::2], argv[5::2]))
            if set(options) - {"--projects", "--store"}:
                raise ValueError
            project = pj.find(pj.load(options.get("--projects", pj.FILE)), argv[1])
        except (ValueError, pj.ProjectsError):
            out("usage: python3 -m deploy.container switch PROJECT NAME on|off [--projects FILE] [--store DIR]; "
                "NAME is one of " + ", ".join(switches_names()))
            return 64
        return switch_set(project, options.get("--store", f"/vol/{project.id}"), argv[2], argv[3] == "on", out=out)["exit"]
    try:
        if len(argv) < 2 or argv[0] != "shell" or len(argv) % 2:
            raise ValueError
        options = dict(zip(argv[2::2], argv[3::2]))
        if set(options) - {"--projects", "--store"}:
            raise ValueError
        project = pj.find(pj.load(options.get("--projects", pj.FILE)), argv[1])
    except (ValueError, pj.ProjectsError):
        out("usage: python3 -m deploy.container shell PROJECT [--projects FILE] [--store DIR]")
        return 64
    r = open_shell(project, options.get("--store", f"/vol/{project.id}"), out=out, **kw)
    return r["exit"] if isinstance(r["exit"], int) else 2


PROBE_USER = "umwayi-probe"
# The login folder (a name in `snapshot.LOGIN_PATHS`) of each route CLI, and the route it is probed as in
# `umwayi/routetable.py`. Muse, OpenCode and Claude Code are seats of the switch, not free routes, so they are not here.
PROBE_ROUTES = {"codex": "codex", "copilot": "copilot", "kimi": "kimi", "amp": "amp", "droid": "droid", "vibe": "vibe",
                "agy": "antigravity"}
PROBE_SCRATCH_PREFIX = "probe-routes-"
# G-0315 point 7: a probe uses the owner's subscription requests and the budget governor does not count them. The cap is
# fixed by the sweep itself: at most MAX_ATTEMPTS models per route, each for at most TIMEOUT_S seconds. This line says so
# before anything is run, with those three numbers.
PROBE_NOT_COUNTED_LINE = ("probe_routes: this probe is NOT counted by the budget governor. It uses your subscription "
                          "requests: at most %d CLIs, each at most %d model tries of %d seconds")


def remove_old_scratch(work) -> int:
    """Delete every scratch folder of an earlier probe run in `work` (its copied logins first). Returns how many."""
    import shutil

    count = 0
    try:
        names = sorted(os.listdir(work))
    except OSError:
        return 0
    for name in names:
        if not name.startswith(PROBE_SCRATCH_PREFIX):
            continue
        path = os.path.join(work, name)
        if os.path.islink(path) or not os.path.isdir(path):
            continue
        login_store.remove(os.path.join(path, "home"))
        shutil.rmtree(path, ignore_errors=True)
        count += 1
    return count


def probe_routes(owner, logins_mount, work, run=subprocess.run, ensure=None, out=print, home_parent="/home",
                 environ=None) -> dict:
    """Q-0816: run the route sweep of `umwayi/routeprobe.py` inside this container for each route CLI whose sign in is
    in the owner's folder of the login Volume. The Volume is only read: the whitelisted folders are copied into a
    scratch home owned by a throw away user, the sweep runs as that user, and the copies are deleted before this returns.
    Prints one line per CLI (its name, ok or failed, the first working model name). Never prints a file name or content.
    After the routes it probes the three agent platforms the same way (`probe_platforms`: claude, muse, opencode), as the same
    user, in the same home. `environ` (default: this process's) is read for the one Claude Code token variable and nothing else.
    Returns `{"cli": {"ok": bool, "model": name or None}, ...}` or `{"error": fixed word}`."""
    import json
    import shutil
    import tempfile
    from umwayi import routeprobe

    base = login_store.owner_base(logins_mount, owner)
    if base is None:
        out("probe_routes: the project has no valid owner key (16 hex characters), so no login folder was read")
        return {"error": "no_owner"}
    removed = remove_old_scratch(work)  # G-0315 point 6: a killed run leaves its copies behind; the first step clears them
    if removed:
        out(f"probe_routes: removed {removed} old scratch folder(s) of an earlier run")
    out(PROBE_NOT_COUNTED_LINE % (len(PROBE_ROUTES), routeprobe.MAX_ATTEMPTS, int(routeprobe.TIMEOUT_S)))
    scratch = tempfile.mkdtemp(prefix=PROBE_SCRATCH_PREFIX, dir=work)
    # G-0324: `mkdtemp` makes it 0700 and root's, and the probe user's cwd lies inside it, so the user could not even walk to
    # it (droid: `stat failed with EACCES` on `.../cwd/.factory`). `x` for everyone lets it reach the folder it owns and
    # nothing else: nobody can list or read the scratch folder itself.
    os.chmod(scratch, 0o711)
    cwd = os.path.join(scratch, "cwd")
    home = None
    results = {}
    saved = {name: os.environ.get(name) for name in ("HOME", "TMPDIR")}
    heads = {}
    current = [None]
    try:
        os.makedirs(cwd, mode=0o700)
        if not (ensure or ensure_probe_user)(run):
            out("probe_routes: the probe user could not be made, nothing was run")
            return {"error": "no_user"}
        import pwd
        entry = pwd.getpwnam(PROBE_USER)
        owner_ids = (entry.pw_uid, entry.pw_gid)
        # The logins go into the real home of the passwd entry, so HOME and the passwd home are the same folder whatever
        # `runuser` does with the environment. It is emptied again below. A record that does not name the probe user's own
        # folder falls back to a folder inside the scratch one.
        entry_home = getattr(entry, "pw_dir", None)
        if isinstance(entry_home, str) and os.path.basename(entry_home) == PROBE_USER:
            home = entry_home
        else:
            home = os.path.join(scratch, "home")
        os.makedirs(home, mode=0o700, exist_ok=True)
        for folder in (home, cwd):
            os.chown(folder, *owner_ids)
        installed = login_store.install(base, home, owner_ids, os.chown, off=logins_off(environ))
        reasons = installed.get("reasons", {})
        os.environ["HOME"] = home
        os.environ["TMPDIR"] = cwd

        def as_probe_user(argv, **kw):
            kw["cwd"] = cwd  # the sweep's own scratch folder is root's; this one belongs to the probe user
            done = run(runuser_argv(PROBE_USER, argv), **kw)
            if current[0] not in heads:
                raw = getattr(done, "stdout", b"") or b""
                heads[current[0]] = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
            return done

        for cli, route in PROBE_ROUTES.items():
            if not cli_on(cli):  # G-0427: a CLI the owner switched off is not probed
                continue
            if cli not in installed["present"]:
                if cli in reasons:
                    out(f"probe_routes: {cli}: login folder refused ({reasons[cli]}), skipped")
                else:
                    out(f"probe_routes: {cli}: no login in the owner's folder, skipped")
                continue
            current[0] = cli
            reply = routeprobe.sweep(scratch, route, run=as_probe_user)
            model = None
            attempts = []
            try:
                with open(os.path.join(scratch, ".umwayi", "probes.json"), encoding="utf-8") as f:
                    sweep_record = json.load(f)["probes"][route]["sweep"]
                model = sweep_record["working_model"]
                attempts = sweep_record["attempts"]
            except (OSError, ValueError, KeyError, TypeError):
                model = None
            ok = reply.code == 0 and model is not None
            results[cli] = {"ok": ok, "model": model if ok else None}
            out(f"probe_routes: {cli}: {'ok' if ok else 'failed'}" + (f", working model {model}" if ok else ""))
            if not ok:
                # Why it failed (Q-0880): each try as the sweep recorded it (never an answer), and up to THREE masked lines of
                # what the first try printed (G-0328). A key shaped run and an e-mail address are removed, and a line that
                # was mostly secret is not shown.
                for at in attempts if isinstance(attempts, list) else []:
                    if isinstance(at, dict):
                        out(f"probe_routes: {cli}: attempt model={at.get('model')} exit={at.get('exit_code')} "
                            f"timed_out={at.get('timed_out')} shape={at.get('output_shape')} "
                            f"limit_signal={at.get('limit_signal_seen')} seconds={at.get('seconds')}")
                for n, head in enumerate(scrub_lines(heads.get(cli)), 1):
                    out(f'probe_routes: {cli}: output line {n}: "{head}"')
        results.update(probe_platforms(home, cwd, installed, run, out, environ if environ is not None else os.environ))
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        if home is not None:
            login_store.remove(home)
            if os.path.basename(home) == PROBE_USER:
                _empty_folder(home, parent=home_parent)  # the CLIs' own state too: this user is throw away, and the folder is its real home
        shutil.rmtree(scratch, ignore_errors=True)
    return results


# G-0355: the slice probes the signed in route CLIs that have no fresh probe record, and counts the helpers in use. The word
# `UMWAYI_PROBE` turns it off (`0`) or on (`1`); with no word it is on inside a Modal container (`MODAL_IS_REMOTE=1`) and off
# anywhere else, so a test or a Mac run never starts a probe by accident. A word, never a value.
PROBE_ENV = "UMWAYI_PROBE"
SLICE_PROBE_ROUTES = dict(PROBE_ROUTES, cursor="cursor", grok="grok", gemini="gemini", hermes="hermes")  # CLI name -> route; only those in the route table are used (the owner's switches are read by slice_routes)
PROBE_CWD = ".probe-cwd"  # a folder of the project user inside its home: a probe's working folder
COUNT_CLIS = tuple(dict.fromkeys(HELPER_COMMANDS + ("cursor", "grok", "gemini", "hermes")))  # G-0373: both are routes; the image installs neither


def probing_on(environ) -> bool:
    word = (environ or {}).get(PROBE_ENV)
    if word is not None:
        return word == "1"
    return (environ or {}).get("MODAL_IS_REMOTE") == "1"


def sessionprobe_on(environ) -> bool:
    from umwayi import sessionprobe
    return sessionprobe.on(environ)


def sessionprobe_only_line() -> str:
    from umwayi import sessionprobe
    return sessionprobe.ONLY_LINE


def probe_slice(project, on_volume, which, out, slice_s, now=time.time, runner=None, sweep=None, chown=os.chown,
                owner=None) -> int:
    """G-0355: probe, as the project user and in its home (where the sign ins are installed for this slice), each signed in
    route CLI that has no fresh record in the project's `.umwayi/probes.json`. At most PROBES_PER_SLICE of them, only while
    the slice has MIN_LEFT_S seconds left, and together at most a third of the slice. A probe uses the owner's subscription
    requests and the budget governor does not count it (said in one line before). One line per CLI: names and fixed words
    only, never an output text. A fault in one probe never stops the others or the slice. Returns the seconds used."""
    from umwayi import probecount, routeprobe, routetable

    root = os.path.join(project.home, "root")
    begun = now()
    if slice_s < probecount.MIN_LEFT_S:
        out(f"project {project.id}: probe skipped, under {probecount.MIN_LEFT_S} seconds of the slice are left.")
        return 0
    routes = {cli: route for cli, route in slice_routes().items()
              if routetable.get(route) is not None and on_volume.get(cli) and which(cli)}
    todo = probecount.due(root, list(routes.values()), now())
    if not todo:
        return 0
    cli_of = {route: cli for cli, route in routes.items()}
    out(PROBE_NOT_COUNTED_LINE % (len(todo), routeprobe.MAX_ATTEMPTS, int(routeprobe.TIMEOUT_S)))
    cwd = os.path.join(project.home, PROBE_CWD)
    os.makedirs(cwd, mode=0o700, exist_ok=True)
    if owner:
        chown(cwd, *owner)
    run_capped = runner or routeprobe.run_capped
    use_sweep = sweep or routeprobe.sweep

    def as_project(argv, **kw):
        env = dict(kw.get("env") or {}, HOME=project.home, USER=project.user, LOGNAME=project.user, TMPDIR=cwd)
        kw.update(cwd=cwd, env=env)
        return run_capped(as_user(project, argv), **kw)

    budget = slice_s // probecount.PROBE_SHARE
    try:
        for route in todo:
            if now() - begun >= budget:
                out(f"project {project.id}: probe stopped, a third of the slice is used.")
                break
            cli = cli_of[route]
            try:
                use_sweep(root, route, run=as_project)
                model = probecount.model_of(root, route, now())
                out(f"project {project.id}: probe {cli}: works (model {model})" if model is not None
                    else f"project {project.id}: probe {cli}: did not work ({probecount.why_not(root, route)})")
            except Exception:  # noqa: BLE001  one probe never stops the others
                out(f"project {project.id}: probe {cli}: did not work (fault)")
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
        if owner:  # the records were written as root: the project user keeps them
            for path in (os.path.join(root, ".umwayi"), os.path.join(root, ".umwayi", "probes.json")):
                try:
                    chown(path, *owner)
                except OSError:
                    pass
    return max(0, int(now() - begun))


LINE_MISSING = ("project %s: %s is not installed in this image: its agents are marked not_installed and no role draws them; the owner switch of %s is %s (%s); "
                "this step makes no gap row for it and the slice goes on without it.")


def helpers_in_use(project, on_volume, which, environ, out, now=None) -> None:
    """G-0355: one line grouping the helpers of this container into working (a recorded probe worked, or a seat helper that is
    signed in), signed in and not probed, and not signed in. A CLI with no status command (Antigravity, Droid) counts as
    working once its probe worked. Then, for each working route CLI the shuffle cannot use yet, one line saying what the
    owner still does. Names only."""
    from umwayi import probecount, routetable

    root = os.path.join(project.home, "root")
    installed = [cli for cli in count_clis(environ) if _session_program(cli, which)]  # G-0433: Cursor is the program `agent`
    route_of = {cli: route for cli, route in slice_routes(environ).items() if routetable.get(route) is not None}
    # G-0714e (Q-1612, e2e39: gemini was counted `not signed in` with no login line and no version line): a program the login line never names and no probe
    # recorded as working is named in the line and not counted as signed in or out
    unlisted = tuple(cli for cli in installed if on_volume and cli not in on_volume and not probecount.session_worked(root, cli, now)
                     and not (route_of.get(cli) and probecount.worked(root, route_of[cli], now)))
    installed = [cli for cli in installed if cli not in unlisted]
    signed = {cli for cli in installed if on_volume.get(cli)}
    if "claude" in installed and (environ or {}).get("CLAUDE_CODE_OAUTH_TOKEN") and token_allowed(project, environ):
        signed.add("claude")
    working, unprobed, out_ = probecount.groups(root, installed, route_of, signed, now)
    pending, limited = False, set()
    try:  # G-0647 (e2e29: droid was counted working and not signed in): a helper whose probe said not signed in is not working
        from deploy import signinwatch
        by_cli = signinwatch.agents_by_cli(root)
        names_from = by_cli or signinwatch.agents_by_cli(os.path.join(project.home, seed.STAGE_DIR))  # G-0681e (e2e33 A5): before the seed step the staged agents file names the agents of each helper, so the marks the last run left on the Volume can be read
        pending = not by_cli  # G-0655: no readable agents file yet (before the seed step): no mark can exist, so "0 not signed in" is not a check
        marked = set(signinwatch.signed_out(root, names_from, now=now, home=project.home))
        limited = set(signinwatch.out_of_usage(root, names_from, now=now, home=project.home)) - marked  # G-0681e (A5): the out of usage state of the last run is applied before the count
        working = tuple(c for c in working if c not in marked and c not in limited)
        unprobed = tuple(c for c in unprobed if c not in marked and c not in limited)
        out_ = tuple(dict.fromkeys(out_ + tuple(c for c in installed if c in marked)))
    except Exception:  # noqa: BLE001
        pass
    off = tuple(c for c in COUNT_CLIS if not cli_on(c, environ))
    missing = tuple(c for c in count_clis(environ) if c not in installed and c not in unlisted)
    try:  # G-0679a (RA7, RB10: e2e28 drew gemini, which the image had not installed, at the first draw): the agents of a missing CLI are marked, so no role draws them; the skip line is the draw's own
        from deploy import signinwatch as _sw
        from umwayi import roleseats
        by_missing = _sw.agents_by_cli(root) if missing else {}
        stamp = now if isinstance(now, (int, float)) and not isinstance(now, bool) else None
        for cli in missing:
            for agent in by_missing.get(cli, ()):
                roleseats.mark_not_ready(root, agent, "not_installed", now=stamp)
    except Exception:  # noqa: BLE001  a mark never breaks the count line
        pass
    said = probecount.line(project.id, working, unprobed, out_, off, missing, pending=pending, unlisted=unlisted)
    if limited:  # G-0681e (e2e33 A5): the helpers that the last run saw out of usage, named in the same line as the count
        said = said[:-1] + f", {len(limited)} out of usage ({', '.join(sorted(limited))})."
    if pending:  # G-0666c (e2e31 F12): printed before the sign in probes, so a login file still counts as working; the line says so
        said = said.replace("helpers in use:", "helpers in use (counted before the sign in probes, from login files):", 1)
    out(said)
    for cli in missing:  # G-0681e (e2e33 A13): one fixed line for a helper whose program the image lacks; this step makes no gap row, and says whether the owner switch is on
        from umwayi import clienable
        on_, source = clienable.state(cli, environ)
        out(LINE_MISSING % (project.id, cli, cli, "on" if on_ else "off", source))
    for cli in working:
        route = route_of.get(cli)
        if route is None:
            continue
        if not routetable.accepted(root, route):  # G-0383: a route is no agent platform, so an agent row cannot exist for it
            # G-0388: a built route platform has agent rows (docs/helper-sessions.md); a route that is only declared is refused at a start
            has_rows = "it can also sit in a panel, guide, tester or builder seat through an agent row (docs/helper-sessions.md)" \
                if routeplatform.is_built(route) else "it is not built as an agent platform yet, a start of it says `not built yet`"
            out(f"project {project.id}: to use {cli} in the shuffle, accept it: the owner types `accept {route}` in "
                f".umwayi/routes-accepted.txt, and it then takes a seat when a helper reaches a usage limit; {has_rows} "
                "(docs/modal-deploy.md).")


def probe_step(project, on_volume, which, environ, out, slice_s, now=time.time, owner=None, probe=None) -> int:
    """The slice's probe and count. Returns the seconds the probes used. Never raises."""
    try:
        used = (probe or probe_slice)(project, on_volume, which, out, slice_s, now=now, owner=owner) or 0
    except Exception:  # noqa: BLE001  a probe step that fails leaves the slice as it was
        out(f"project {project.id}: probe step failed, the slice goes on.")
        used = 0
    try:
        helpers_in_use(project, on_volume, which, environ, out)
    except Exception:  # noqa: BLE001
        out(f"project {project.id}: the helper count could not be made.")
    return used


# G-0370: the session probe. Every installed helper opens its ONE project session (resumes it when the project holds an id,
# creates it when not) and answers the probe prompt as that session's turn; the answer decides which helpers are used. Each
# newly created session that answered then gets the context and the code map as its next turn (`umwayi/orient.py`). A
# resumed session holds them already. Only Claude Code and Muse have a session flag in this repo (`helpersession.flags`);
# every other CLI is probed in a fresh turn and the line says so. The turns cost subscription requests the budget governor
# does not count.
SESSION_PLATFORM = {"claude": "claude-code", "muse": "muse"}  # CLI -> platform of helpersession; the others have no flag here
SESSION_CLIS = tuple(dict.fromkeys(HELPER_COMMANDS + ("cursor", "grok", "gemini", "hermes")))


def cli_on(cli, environ=None) -> bool:
    """G-0427 (owner, 2026-12-21): True when the owner has not switched this CLI off (umwayi/clienable.py; the slice puts the owner's flags into the environment)."""
    from umwayi import clienable
    return clienable.is_on(cli, environ)


def slice_routes(environ=None) -> dict:
    return {c: r for c, r in SLICE_PROBE_ROUTES.items() if cli_on(c, environ)}


def count_clis(environ=None) -> tuple:
    return tuple(c for c in COUNT_CLIS if cli_on(c, environ))


def session_clis(environ=None) -> tuple:
    return tuple(c for c in SESSION_CLIS if cli_on(c, environ))


def _session_program(cli, which):
    """The program of a CLI: its own name, else the command of its route (Cursor is the program `agent`)."""
    from umwayi import routetable
    found = which(cli)
    route = routetable.get(SLICE_PROBE_ROUTES.get(cli) or "")
    return found or (which(route.command) if route is not None else None)


def _session_argv(cli, found, prompt, sess):
    """The one turn command of a helper that has a session flag: Claude `-p PROMPT` with --session-id (create) or --resume,
    Muse `exec` with `--session-id ID` (muse_route.exec_argv)."""
    if cli == "claude":
        return [found, "-p", prompt] + list(sess.flags)
    return muse_route.exec_argv(1, prompt, found, session_id=sess.flags[-1] if sess.flags else None)  # G-0398: a first turn carries no id


def _agent_names(root, platform, cli):
    """The helper names (agents.yaml rows) of the platform, or the CLI word when the file names none."""
    try:
        from umwayi import agents
        names = list(dict.fromkeys(a.name for a in agents.load(root) if a.platform == platform))
    except Exception:  # noqa: BLE001
        names = []
    return names or [cli]


def _agent_workdir(root, platform, name):
    """The `workdir` of the agents.yaml row `name` of `platform` when it is a folder here, else None (the probe folder is used)."""
    try:
        from umwayi import agents
        for a in agents.load(root):
            if a.platform == platform and a.name == name:
                folder = getattr(a, "workdir", None)
                return folder if isinstance(folder, str) and os.path.isdir(folder) else None
    except Exception:  # noqa: BLE001  a file that cannot be read says nothing
        return None
    return None


def signin_check_step(project, on_volume, which, environ, out, run=None, now=time.time) -> dict:
    """G-0373 (F1 of the CLI audit): one line per installed CLI that has a read only status command in its own help
    (`umwayi/signincheck.py`): `Sign-in check: NAME signed in|not signed in|not known`. Runs as the project user with the status
    environment, a short time limit, no model turn. It is advisory: the pinned `signin_report` and the session probe decide, this
    only says what the CLI itself reports. Names and fixed words only. A fault gives `not known`. Returns {cli: state}."""
    from umwayi import signincheck
    from umwayi import routeprobe
    run_capped = run or routeprobe.run_capped
    states = {}
    for cli, tail in signincheck.COMMANDS.items():
        found = _session_program(cli, which)
        if not found or not (on_volume.get(cli) or cli == "opencode"):
            continue
        env = status_env(cli, environ or {}, project)
        code, text, timed, fault = None, "", False, ""
        try:
            # G-0378 (Q-1069): `_found` puts the path of `runuser` in front; the narrow PATH of a status command does not hold /usr/sbin
            done = run_capped(_found(as_user(project, [found, *tail])), cwd=project.home if os.path.isdir(project.home) else None,
                              env=env, stdin=subprocess.DEVNULL, timeout=STATUS_S)
            code = getattr(done, "returncode", None)
            raw = getattr(done, "stdout", b"") or b""
            text = (raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw))[:signincheck.MAX_TEXT]
        except subprocess.TimeoutExpired:
            timed = True
        except (OSError, subprocess.SubprocessError, ValueError) as err:
            fault = type(err).__name__
        states[cli] = signincheck.judge(cli, code, text, timed)
        why = turn_reason(code, timed, text, fault) if states[cli] == signincheck.UNKNOWN else ""
        out(f"project {project.id}: " + signincheck.line(cli, states[cli], why))
    return states


def model_rows_step(project, on_volume, which, out, root, day, left_s, turn, now=time.time, run=None, cwd=None, only=False,
                    explain=None, run_id=None) -> list:
    """G-0373 (M2 of the CLI audit): for a CLI with several models (`umwayi/modelrows.py`), probe each model alone in a fresh,
    read only turn with the CLI's own model flag, at most MAX_ROWS_PER_SLICE rows a slice and TRIES_PER_DAY a day per row, and
    only while `left_s` seconds are left. G-0374 (Q-1050): the caller gives the rows their OWN time share (the session probe's
    third no longer eats it) and the order is moved on by the day, so every row is reached over the days. A model that fails drops
    its row, never the CLI. The last line is the list of working rows with their free mark. `turn(cli, argv, loose=...)` is the
    session probe's turn; `explain(name)` prints why the last turn failed. Returns the working rows."""
    from umwayi import modelrows, sessionprobe
    started, worked, probed = now(), [], 0
    record = sessionprobe.load(root)
    pairs, programs = [], {}
    for cli in modelrows.ORDER:
        found = _session_program(cli, which)
        if not found or not (on_volume.get(cli) or cli == "opencode"):
            continue
        programs[cli] = found
        listing = None
        if cli == "opencode":
            try:
                done = (run or subprocess.run)(_found(as_user(project, [found, "models"])), cwd=cwd, stdin=subprocess.DEVNULL, timeout=STATUS_S,
                                               env=status_env(cli, {}, project))
                raw = getattr(done, "stdout", b"") or b""
                listing = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
            except (OSError, subprocess.SubprocessError, ValueError):
                listing = None
        pairs += [(cli, model) for model in modelrows.rows(cli, listing)]
    for cli, model in modelrows.interleave(pairs, day):  # G-0378 (Q-1071): the CLIs take turns, so every CLI gets rows first
        name = modelrows.row_name(cli, model)
        if name in modelrows.UNSUPPORTED:  # G-0380 (Q-1084): the account refused this model on a real run: no turn, no request
            out(f"project {project.id}: " + modelrows.SKIP_LINE % (name, modelrows.UNSUPPORTED_WHY))
            continue
        capped = not only and probed >= modelrows.MAX_ROWS_PER_SLICE  # an only-this run probes every row (the owner's go)
        if capped or now() - started >= left_s:
            out(f"project {project.id}: " + modelrows.SKIP_LINE % (name, modelrows.CAP_WHY if capped else modelrows.SHARE_WHY))
            continue
        why = sessionprobe.due(record, name, day, only)
        if why:
            out(f"project {project.id}: " + modelrows.SKIP_LINE % (name, why))
            if why == "worked today":
                worked.append(name)
            continue
        probed += 1
        ok, word = turn(cli, modelrows.turn_argv(cli, programs[cli], model, routeprobe_prompt()), loose=cli in modelrows.JSON_TURNS,
                        timeout=MODEL_ROW_S)
        sessionprobe.note(root, name, day, ok, run_id)
        if ok:
            worked.append(name)
            out(f"project {project.id}: " + modelrows.PROBE_LINE % (name, modelrows.mark(cli, model)))
        else:
            out(f"project {project.id}: " + modelrows.FAILED_LINE % (name, word))
            if explain is not None:
                explain(name, project.id)
    out(f"project {project.id}: " + modelrows.summary(worked))
    return worked


def routeprobe_prompt() -> str:
    from umwayi import routeprobe
    return routeprobe.PROMPT


def muse_places(cli, sess, agent_dir) -> list:
    """G-0380 (Q-1081): the `(word, folder)` pairs a session turn is tried in, in order. Muse refuses to resume a session outside
    the working folder it was created in, so the folder the record names (`cwd`: `agent` or `probe`) is the only one tried; a
    record without it (made before this) tries the agent's own workdir, then the probe folder. Any other CLI: one try, the probe
    folder, word None (no `cwd` is kept). A folder is None for the probe folder of the slice."""
    if cli != "muse":
        return [(None, None)]
    word = (getattr(sess, "record", None) or {}).get("cwd") if getattr(sess, "resume", None) else None
    if word == "probe":
        return [("probe", None)]
    if word == "agent" and agent_dir:
        return [("agent", agent_dir)]
    if getattr(sess, "resume", None) and agent_dir:
        return [("agent", agent_dir), ("probe", None)]  # an older record: the folder is not known, so both are tried
    return [("agent", agent_dir)] if agent_dir else [("probe", None)]


def session_probe_step(project, on_volume, which, environ, out, slice_s, now=time.time, owner=None, runner=None,
                       only=False, sweep=None, chown=os.chown, rows_on=False, sessions_on=True, judge_on=False) -> dict:
    """G-0370: see the block comment above. G-0375: the model rows run only when `rows_on` (their switch) or `only` (the owner's go). Covers EVERY installed, signed in helper (the three probes of a slice do not cap
    it): at most SESSION tries per helper and UTC day (`umwayi/sessionprobe.py`), at most a third of the slice in all. Names,
    fixed words and one size only in the lines. A fault in one helper never stops the others. Returns the counts."""
    import tempfile
    from types import SimpleNamespace
    from umwayi import clisession, codemap, helpersession, orient, probecount, routeprobe, routetable, sessionprobe, signincheck  # G-0383 (Q-1110): `failed` below needs signincheck; vibe and amp died on a NameError without it
    from umwayi.datarule import reads_user_text

    root = os.path.join(project.home, "root")
    begun, day = now(), sessionprobe.today(now())
    if only and sessionprobe.clear(root):  # owner 2026-12-20: until the probe works, an only-this run is never skipped by the day cap
        out(sessionprobe.CLEARED_LINE)
    run_id = uuid.uuid4().hex[:12]  # G-0377 (Q-1062): every turn of this run is ONE try of a helper
    counts = {"created": 0, "resumed": 0, "failed": 0, "no_flag": 0, "given": 0, "worked": [], "turns": 0, "row_turns": 0, "judge_turns": 0}  # G-0376: turns are measured
    cwd = os.path.join(project.home, PROBE_CWD)
    os.makedirs(cwd, mode=0o700, exist_ok=True)
    if owner:
        chown(cwd, *owner)
    run_capped = runner or routeprobe.run_capped
    env = child_environ(project, environ)
    token = bool((environ or {}).get("CLAUDE_CODE_OAUTH_TOKEN")) and token_allowed(project, environ)
    budget = slice_s // probecount.PROBE_SHARE  # the model rows keep this third (an only-this run gives them what is left)
    session_budget = slice_s * sessionprobe.ONLY_SHARE[0] // sessionprobe.ONLY_SHARE[1] if only else budget  # G-0405
    over = [False]  # G-0405: the probe time is used: every helper not yet asked gets one fixed line
    rows_phase = [False]  # the model rows run with their own timeouts: the probe turn cap is for the session turns only
    timed_out_cli = set()  # G-0405: a helper whose turn timed out gets no second turn in this run

    seen = [""]  # the text (at most MAX_OUT) of the last turn: only G-0372 reads it, to find an id, and never prints it
    last = [None, False, "", ""]  # G-0374: code, timed out and text of the last turn, for the one reason line of a failure

    def explain(name, project_id=None):
        """One line with the exit code and the one scrubbed line of the last failed turn (`turn_reason`), when there is one."""
        from umwayi import modelrows
        why = turn_reason(*last)
        if why:
            out(clisession.REASON_LINE % (name, why) if project_id is None else
                f"project {project_id}: " + modelrows.REASON_LINE % (name, why))

    def turn(cli, argv, loose=False, plain=False, timeout=None, workdir=None):
        """(ok, word) of one turn as the project user. The word is a fixed one, never an output text. `loose`: the answer is JSON,
        so the word `ready` anywhere counts (`clisession.loose_ok`). `plain`: a command that makes no model turn (amp threads
        new): only the exit code counts."""
        penv = dict(platform_env(cli if cli in PROBE_PLATFORMS else "", project.home, cwd, environ or {}), USER=project.user,
                    LOGNAME=project.user)
        if not rows_phase[0] and cli in timed_out_cli:  # G-0405: no second wait on a helper that did not answer in time
            last[:] = [None, True, "", ""]
            return False, "timed_out"
        counts["turns"] += 1  # G-0376: every turn the step runs is one request, measured here
        code, text, timed = None, "", False
        seen[0] = ""
        last[:] = [None, False, "", ""]
        limit = timeout or PLATFORM_S
        if not rows_phase[0]:
            limit = min(limit, sessionprobe.turn_seconds(cli))  # G-0405: one helper cannot use the probe time of the others
        try:
            done = run_capped(as_user(project, argv), cwd=workdir or cwd, env=penv, stdin=subprocess.DEVNULL, timeout=limit)
            code = getattr(done, "returncode", None)
            raw = getattr(done, "stdout", b"") or b""
            text = (raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw))[:routeprobe.MAX_OUT]
        except subprocess.TimeoutExpired:
            timed = True
            if not rows_phase[0]:
                timed_out_cli.add(cli)
        except (OSError, subprocess.SubprocessError, ValueError) as err:
            last[:] = [None, False, "", type(err).__name__]
            return False, "fault"
        seen[0] = text
        if plain:
            if code == 0 and not timed:
                return True, "ready"
        elif cli == "muse":  # G-0378 (Q-1074): muse prints a JSON event stream, its answer is the text of the completed run
            if clisession.muse_ok(code, timed, text):
                return True, "ready"
        elif cli in clisession.ANSWER_CLIS:  # G-0381: JSON that echoes the prompt: the reply field is what counts
            if clisession.answer_ok(cli, code, timed, text):
                return True, "ready"
        elif (clisession.loose_ok(code, timed, text) if loose else routeprobe.answered(code, timed, text)):
            return True, "ready"
        last[:] = [code, timed, text, ""]
        return False, "timed_out" if timed else clisession.fail_word(text)

    names_done = set()

    def names_diag(cli):
        """G-0383: once per run and CLI, the folder names of `clisession.NAMES_DIAG` after a failed resume."""
        if cli in names_done or cli not in clisession.NAMES_DIAG:
            return
        names_done.add(cli)
        for label, rel in clisession.NAMES_DIAG[cli]:
            line = names_line(label, os.path.join(project.home, rel))
            if line:
                out(line)

    signin_states = {}  # G-0380: the advisory sign-in states of this slice, to say when a headless turn contradicts them

    def failed(cli, name, word):
        """The failed line of a CLI flow; when its status command said signed in and the turn asked for a login, one fixed note."""
        out(sessionprobe.FAILED_LINE % (name, word))
        if word == "not_signed_in" and signin_states.get(cli) == signincheck.SIGNED:
            out(clisession.SIGNIN_CONFLICT_LINE % name)

    def give_orientation(cli, name, sess, argv_for, loose=False, workdir=None):
        """The next turn of a NEWLY created session: the context and the code map (`orient`), recorded when it answered."""
        if env.get(orient.ENV_OFF) == "0":
            out(sessionprobe.CREATED_BARE_LINE % (name, "orientation is off"))
            return
        helper = SimpleNamespace(name=name, model=None)
        text = orient.update_text(root, helper, False, build_map=codemap.build, environ=env)
        given, _ = turn(cli, argv_for(text), loose=loose, workdir=workdir)  # G-0380: Muse takes its next turn in the folder it was made in
        if given:
            try:
                sess.given = orient.fingerprints(root, codemap.build, orient.reads_user_text(root, name))  # G-0382: the record keeps hashes of what was given, so a refresh can be judged
            except Exception:  # noqa: BLE001
                sess.given = None
        if given and sess.note_oriented(len(text.encode("utf-8"))):
            counts["given"] += 1
            out(sessionprobe.CREATED_LINE % (name, len(text.encode("utf-8")) / 1024.0))
        else:
            out(sessionprobe.CREATED_BARE_LINE % (name, "the turn failed" if not given else "not recorded"))
            if not given:
                explain(name)

    def fresh_turn(cli, found, name):
        """The old way for a CLI whose session turn failed: one turn with no session word. (ok, word)."""
        route = SLICE_PROBE_ROUTES.get(cli)
        if cli == "opencode":
            return turn(cli, platform_argv("opencode", found, routeprobe.PROMPT))
        if route is not None and routetable.get(route) is not None:
            counts["turns"] += 1  # G-0376: the route sweep of a fresh turn is counted as one request
            (sweep or routeprobe.sweep)(root, route, run=lambda argv, **kw: run_capped(
                as_user(project, argv), **dict(kw, cwd=cwd, env=dict(kw.get("env") or {}, HOME=project.home,
                                                                    USER=project.user, TMPDIR=cwd))))
            ok = probecount.worked(root, route, now())
            return ok, "ready" if ok else probecount.why_not(root, route)
        return False, "no_answer"

    def cli_flow(cli, found, name):
        """G-0372: a CLI with a session shape of `umwayi/clisession.py`. Resume it when the record holds its id, else create it.
        A resume that did not answer is created again; a create whose session word was refused is probed in a fresh turn, so a
        wrong flag never takes a working helper out of the shuffle."""
        kind = clisession.KIND[cli]
        with helpersession.use(root, name, cli, wait_s=0, environ=env, home=project.home, cli=True) as sess:
            if sess is None or sess.busy or sess.fault:
                out(sessionprobe.SKIP_LINE % (name, "busy"))
                return
            loose = kind == clisession.READ or cli in clisession.JSON_TURNS
            kept = (sess.record or {}).get("cli_id")
            kept = kept if clisession.valid_id(kept, cli) else None
            resumed = bool(sess.resume) and (kind == clisession.GIVEN or kept is not None)

            def create():
                """(ok, word, id or None): the first turn of a new session."""
                sid = sess.id if kind == clisession.GIVEN else None
                pre = clisession.pre_argv(cli, found)
                if pre is not None:
                    pok, pword = turn(cli, pre, plain=True)
                    if not pok:
                        return False, pword, None
                    sid = clisession.read_id(cli, seen[0])
                ok_, word_ = turn(cli, clisession.turn_argv(cli, found, routeprobe.PROMPT, sid, False), loose=loose)
                if not ok_ and word_ == "no_answer" and cli in clisession.MINIMAL:
                    explain(name)  # G-0374: copilot, vibe and gemini retry with the session word alone (their other flags may be the fault)
                    ok_, word_ = turn(cli, clisession.turn_argv(cli, found, routeprobe.PROMPT, sid, False, minimal=True), loose=loose)
                if kind == clisession.READ and pre is None:
                    sid = clisession.read_id(cli, seen[0]) if ok_ else None
                return ok_, word_, sid

            sid, note = (sess.id if kind == clisession.GIVEN else kept), ""
            if resumed:
                ok, word = turn(cli, clisession.turn_argv(cli, found, routeprobe.PROMPT, sid, True), loose=loose)
                if ok:
                    sessionprobe.note(root, name, day, True, run_id)
                    sess.note_start()
                    counts["worked"].append(cli)
                    counts["resumed"] += 1
                    out(sessionprobe.RESUMED_LINE % name)
                    return
                if word != "no_answer" and (word != "not_signed_in" or clisession.resume_gives_up(word, last[2] if len(last) > 2 else "")):  # G-0411: a sign in word after a failed resume still gets one create turn
                    sessionprobe.note(root, name, day, False, run_id)
                    counts["failed"] += 1
                    failed(cli, name, word)
                    explain(name)
                    names_diag(cli)
                    return
                explain(name)
                names_diag(cli)
                note = "resumed"
            ok, word, sid = create()
            if not ok and word == "no_answer":
                explain(name)  # the reason of the refused session turn, before the fresh turn replaces it
                ok, word = fresh_turn(cli, found, name)
                sessionprobe.note(root, name, day, ok, run_id)
                if ok:
                    counts["no_flag"] += 1
                    counts["worked"].append(cli)
                    out(clisession.FLAG_REFUSED_LINE % (name, "works"))
                else:
                    counts["failed"] += 1
                    failed(cli, name, word)
                return
            sessionprobe.note(root, name, day, ok, run_id)
            if not ok:
                counts["failed"] += 1
                failed(cli, name, word)
                explain(name)
                return
            counts["worked"].append(cli)
            if kind == clisession.READ and sid is None:
                counts["no_flag"] += 1
                out(clisession.NOT_READABLE_LINE % (name, "works"))
                return
            sess.note_start(cli_id=sid if kind == clisession.READ else None, fresh=bool(note))
            counts["created"] += 1
            if note:
                out(clisession.RESUME_FAILED_LINE % (name, "works"))
            elif kind == clisession.READ:
                out(clisession.KEPT_LINE % name)
            give_orientation(cli, name, sess, lambda text: clisession.turn_argv(cli, found, text, sid, True), loose=loose)

    try:
        try:
            signin_states.update(signin_check_step(project, on_volume, which, environ, out, run=run_capped, now=now) or {})  # G-0373: advisory, never stops the slice
        except Exception:  # noqa: BLE001
            out(f"project {project.id}: sign in check step failed, the slice goes on.")
        cut = not sessions_on  # G-0375: the session switch is off (the rows may still run): no helper is asked
        if only and sessions_on:  # G-0382 (Q-1098): the real ceiling of this run, counted from the helper names of this project
            from umwayi import switches as _sw
            names = sum(len(_agent_names(root, SESSION_PLATFORM.get(c), c)) for c in session_clis(environ) if _session_program(c, which))
            out(_sw.CEILING_LINE % (_sw.TURNS_PER_HELPER * names, names, _sw.TURNS_PER_HELPER))
            out(_sw.REFRESH_LINE % (orient.REFRESH_TURNS, orient.REFRESH_DAYS))  # G-0383 (Q-1108)
        for cli in session_clis(environ):
            if cut:
                break
            found = _session_program(cli, which)
            if not found:
                continue
            if not (on_volume.get(cli) or (cli == "claude" and token)):
                continue
            platform = SESSION_PLATFORM.get(cli)
            for name in (_agent_names(root, platform, cli) if platform else [cli]):
                if not over[0] and now() - begun >= session_budget:
                    out(f"project {project.id}: session probe stopped, a third of the slice is used.")
                    over[0] = True  # G-0374: the model rows have their own share and still run
                if over[0]:
                    out(sessionprobe.OVER_LINE % name)  # G-0405: the helpers after the stop are named, never lost
                    continue
                why = sessionprobe.due(sessionprobe.load(root), name, day, only)
                if why:
                    out(sessionprobe.SKIP_LINE % (name, why))
                    continue
                try:
                    if platform is None and cli in clisession.SHAPES:
                        cli_flow(cli, found, name)
                        continue
                    if platform is None:
                        counts["no_flag"] += 1
                        route = SLICE_PROBE_ROUTES.get(cli)
                        if route is None or routetable.get(route) is None:
                            counts["no_flag"] -= 1
                            continue
                        ok, word = fresh_turn(cli, found, name)
                        sessionprobe.note(root, name, day, ok, run_id)
                        out(sessionprobe.NO_FLAG_LINE % (name, "works" if ok else word))
                        if ok:
                            counts["worked"].append(cli)
                        else:
                            counts["failed"] += 1
                        continue
                    with helpersession.use(root, name, platform, wait_s=0, environ=env, home=project.home) as sess:
                        if sess is None or sess.busy or sess.fault:
                            out(sessionprobe.SKIP_LINE % (name, "busy"))
                            continue
                        resumed = bool(sess.resume)
                        claude_before = helpersession.claude_session_names(project.home) if cli == "claude" and not resumed else None  # G-0398 (Q-1160)
                        role = helpersession.role_line(name, platform, duty=False)  # G-0382 (Q-1105): the one session is told the role every turn (a probe asks one word: no scribe duty)
                        # G-0378 (Q-1074) and G-0380 (Q-1081): muse resumes a session only in the workspace it was created in. The
                        # record keeps where (`cwd`); an older record without it tries the agent's own workdir, then the probe folder
                        used = None
                        for used, workdir in muse_places(cli, sess, _agent_workdir(root, platform, name) if cli == "muse" else None):
                            ok, word = turn(cli, _session_argv(cli, found, role + routeprobe.PROMPT, sess), workdir=workdir)
                            if ok or word != "no_answer":
                                break
                        if not ok and cli == "muse" and clisession.workspace_refused(last[2]):
                            # G-0381 (Q-1090) and G-0382 (Q-1102): the session the id names was made in a folder this run cannot use. The
                            # sixth run showed it is NOT only a record that resumes: no record is written for a helper that never
                            # worked, so the same computed id was tried as a new session and refused. Drop it either way: a new
                            # session (new generation, new id) in the agent's folder, one audit line with the reason.
                            out(clisession.MUSE_DROPPED_LINE % name)
                            out(clisession.MUSE_DROP_AUDIT % (name, "resume" if resumed else "create"))
                            sess.new_generation()
                            resumed = False
                            folder = _agent_workdir(root, platform, name)
                            used, workdir = ("agent", folder) if folder else ("probe", None)
                            ok, word = turn(cli, _session_argv(cli, found, role + routeprobe.PROMPT, sess), workdir=workdir)
                        if not ok and cli == "muse" and word == "no_answer":
                            # G-0374 (Q-1049): the session turn of Muse did not answer on Modal; its plain turn is the proven one
                            explain(name)
                            ok, word = turn(cli, platform_argv("muse", found, role + routeprobe.PROMPT),
                                            workdir=_agent_workdir(root, platform, name))  # G-0382: never a session in the probe folder
                            if ok:
                                sessionprobe.note(root, name, day, True, run_id)
                                counts["no_flag"] += 1
                                counts["worked"].append(cli)
                                out(clisession.FRESH_TURN_LINE % (name, "works"))
                                continue
                        sessionprobe.note(root, name, day, ok, run_id)
                        if not ok:
                            counts["failed"] += 1
                            out(sessionprobe.FAILED_LINE % (name, word))
                            explain(name)
                            continue
                        # G-0398 (Q-1160): the id is the one the CLI made, grabbed from its turn (Muse: its event stream, Claude Code: the
                        # name of the session file it wrote); a resumed session keeps the id it has
                        made_id = None if resumed else (muse_route.session_id(seen[0]) if cli == "muse"
                                                        else helpersession.new_claude_id(claude_before, project.home))
                        sess.note_start(cwd=used, cli_id=made_id)
                        counts["worked"].append(cli)
                        if resumed:
                            counts["resumed"] += 1
                            out(sessionprobe.RESUMED_LINE % name)
                            continue
                        counts["created"] += 1
                        if made_id is None:
                            out(helpersession.LINE_NO_ID % name)
                            continue
                        give_orientation(cli, name, sess, lambda text: _session_argv(
                            cli, found, text, SimpleNamespace(flags=helpersession.flags(platform, made_id, True), id=made_id)),
                            workdir=workdir if cli == "muse" else None)
                except Exception as exc:  # noqa: BLE001  one helper never stops the others
                    counts["failed"] += 1
                    out(sessionprobe.FAILED_LINE % (name, fault_word(exc)))  # G-0382 (Q-1103): the class only; G-0383: a NameError adds the missing name
        try:
            if not (rows_on or only):
                raise _RowsOff
            before_rows = counts["turns"]
            rows_phase[0] = True
            try:
                # G-0378 (Q-1071): an only-this run gives the rows the rest of the slice (less a minute), a normal run its own third
                keep_judge = slice_s // judgeprobe_share() if judge_on else 0  # G-0417: the judge probe keeps its share, so the rows cannot take all of it
                left = max(budget, slice_s - int(now() - begun) - 60 - keep_judge) if only else budget
                model_rows_step(project, on_volume, which, out, root, day, left, turn, now=now, run=run_capped,
                                cwd=cwd, only=only, explain=explain, run_id=run_id)  # G-0373 (M2) and G-0374: their own third of the slice
            finally:
                counts["row_turns"] = counts["turns"] - before_rows  # G-0376: the rows are counted apart from the session turns
                counts["turns"] = before_rows
        except _RowsOff:
            pass
        except Exception:  # noqa: BLE001
            out(f"project {project.id}: model rows step failed, the slice goes on.")
        if judge_on:  # G-0417: after the rows, in the share the slice kept for it
            try:
                judge_probe_phase(project, on_volume, which, out, slice_s, now, begun, counts, turn, seen, cwd, rows_phase, sessions_on, cwd_root=cwd, root=root)
            except Exception:  # noqa: BLE001
                out(f"project {project.id}: judge probe step failed, the slice goes on.")
        if only and switches_acp_on(environ):  # G-0423: after the judge probe: can OpenCode take a session back with session/load?
            try:
                acp_probe_phase(project, on_volume, which, out, slice_s, now, begun, counts, run_capped, cwd, penv_of=lambda: dict(
                    platform_env("opencode", project.home, cwd, environ or {}), USER=project.user, LOGNAME=project.user))
            except Exception:  # noqa: BLE001
                out(f"project {project.id}: ACP probe step failed, the slice goes on.")
        return counts
    finally:
        out(sessionprobe.summary(counts["created"], counts["resumed"], counts["failed"], counts["no_flag"], counts["given"]))
        shutil.rmtree(cwd, ignore_errors=True)
        if owner:  # the records were written as root: the project user keeps them
            for base, _dirs, files in os.walk(os.path.join(root, ".umwayi")):
                for path in [base] + [os.path.join(base, f) for f in files]:
                    try:
                        chown(path, *owner)
                    except OSError:
                        pass


def judgeprobe_share() -> int:
    from deploy import judgeprobe
    return judgeprobe.SHARE


def judge_probe_phase(project, on_volume, which, out, slice_s, now, begun, counts, turn, seen, cwd, rows_phase, sessions_on, cwd_root=None, root=None) -> dict:
    """G-0417: the judge probe of an only-this run (`deploy/judgeprobe.py`). One fresh turn per helper that can judge, as the project user,
    through the session probe's own `turn` (a plain turn: exit 0 answers). The helper's kept session is never read or written: no
    `helpersession` is used here. A helper whose session probe did not work is named and not asked. Requests are counted apart in
    `counts['judge_turns']`, so the session and row counts are as before."""
    from deploy import judgeprobe
    found_of = lambda cli: _session_program(cli, which)  # noqa: E731
    signed = lambda cli: bool(on_volume.get(cli) or cli == "opencode")  # noqa: E731
    present = [c for c in judgeprobe.JUDGES if cli_on(c) and found_of(c) and signed(c)]  # G-0427: a CLI the owner switched off is not asked
    worked = set(counts.get("worked") or ())
    unfit = [c for c in present if sessions_on and c not in worked]
    prompt = judgeprobe.build_prompt(cwd_root or cwd)

    def argv_of(cli, found, text):
        if cli in ("muse", "opencode"):
            return platform_argv(cli, found, text)
        from umwayi import clisession
        return clisession.turn_argv(cli, found, text, None, False)

    def ask(cli, argv):
        ok, word = turn(cli, argv, plain=True, timeout=judgeprobe.TURN_S)
        return ok, word, seen[0]

    before = counts["turns"]
    rows_phase[0] = True  # the turn cap of the session probe is for the session turns only; this probe has its own
    try:
        left = max(judgeprobe.TURN_S, slice_s - int(now() - begun) - 30)
        record = None
        if root is not None:  # G-0724c: the outcome per helper is kept for the slice, the draw of a read only seat reads it
            from umwayi import roleseats
            record = lambda cli, kind, word: roleseats.probe_note(root, cli, kind, word)  # noqa: E731
        got = judgeprobe.step(out, present, found_of, argv_of, ask, now, left, prompt, unfit=unfit, record=record)
    finally:
        counts["judge_turns"] = counts["turns"] - before
        counts["turns"] = before
    return got


def switches_acp_on(environ) -> bool:
    from umwayi import switches
    return switches.acp_is_on(environ, True)


def acp_probe_phase(project, on_volume, which, out, slice_s, now, begun, counts, run_capped, cwd, penv_of) -> dict:
    """G-0423: the ACP probe of an only-this run (`deploy/acpprobe.py`): `opencode acp` twice as the project user, `session/new` then
    `session/load` of its id. Two requests, counted in `counts['acp_turns']`. Skipped with one fixed line when there is no time left."""
    from deploy import acpprobe
    found = _session_program("opencode", which)
    if not cli_on("opencode"):  # G-0427: the owner switched OpenCode off
        out(acpprobe.LINE_SKIPPED % "switched_off")
        return {"requests": 0, "result": "skipped"}
    if slice_s - int(now() - begun) < acpprobe.TURN_S + 30:
        out(acpprobe.LINE_SKIPPED % "no_time")
        return {"requests": 0, "result": "skipped"}

    def run(argv, text):
        import tempfile
        with tempfile.TemporaryFile() as fh:
            fh.write(text.encode("utf-8"))
            fh.seek(0)
            try:
                done = run_capped(as_user(project, argv), cwd=cwd, env=penv_of(), stdin=fh, timeout=acpprobe.TURN_S)
            except subprocess.TimeoutExpired as exc:  # the program may keep running after it answered: what it printed still counts
                raw = getattr(exc, "output", b"") or b""
                got = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
                return (True, got) if acpprobe.answers(got) else (False, "timed_out")
            except (OSError, subprocess.SubprocessError, ValueError):
                return False, "fault"
        raw = getattr(done, "stdout", b"") or b""
        return True, (raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw))[:routeprobe_max_out()]

    got = acpprobe.step(out, found, run, cwd, ask_ok=True)
    counts["acp_turns"] = got["requests"]
    return got


def routeprobe_max_out() -> int:
    from umwayi import routeprobe
    return routeprobe.MAX_OUT


class _RowsOff(Exception):
    """The model rows switch is off: not an error, nothing was asked for."""


SESSION_PROBE_NEXT = ("project %s: the next slice runs the session probe alone: every helper resumes or creates its one "
                      "session and answers the probe, new sessions get the context and the code map, then the slice saves "
                      "and ends before the seed pushes, Boot and the goal loop. Leave this shell (exit), then run on your "
                      "machine: modal run deploy/modal_projects.py::once --project %s --slice-seconds 600")


def switches_names() -> tuple:
    from umwayi import switches
    return switches.ALL_NAMES  # G-0390: the spend switches and the session mode


def switch_set(project, store, name, on, *, out=print) -> dict:
    """G-0375: the owner's command to turn one spend switch on or off (a flag file next to the snapshots, like STOP)."""
    from umwayi import switches
    if name not in switches.ALL_NAMES:
        out(f"project {project.id}: no switch named {name}; the names are {', '.join(switches.ALL_NAMES)}.")
        return {"exit": 64, "why": "no_such_switch"}
    import datetime
    if not snapshot.set_switch(store, name, on, today=datetime.datetime.now(datetime.timezone.utc).date()):  # G-0399: limits_paused keeps the day it was set
        out(f"project {project.id}: the switch flag could not be written next to the snapshots.")
        return {"exit": 2, "why": "flag_not_written"}
    out(f"project {project.id}: switch {name} is now {'on' if on else 'off'}; it is read at the next slice.")
    return {"exit": 0, "why": None}


def session_creates(project, environ) -> tuple:
    """G-0399: (the number of agents in the root's agents.yaml, whether the session design is per agent). (0, per agent) when the file
    cannot be read yet (the seed places it after the clone), so a first run says nothing it does not know."""
    try:
        from umwayi import agents, helpersession
        per_agent = helpersession.mode(environ) == "per_agent"
        return len(agents.load(os.path.join(project.home, "root"))), per_agent
    except Exception:  # noqa: BLE001
        return 0, False


GATE_ENV_LINE = "Gate: claude child env names: %s; CLAUDE_CODE_OAUTH_TOKEN in them: %s"


def gate_env_line(env) -> str:
    """G-0399 (Q-1159): run 8 showed the gate refusing Claude as not signed in while the project user held the token. The Claude gate check
    runs `claude auth status` in `agents.claude_env(environment)`, which drops the credential names. This says, from the environment the
    driver child gets, which NAMES would reach that check and whether the token is among them. Names only, never a value."""
    try:
        from umwayi import agents
        names = sorted(agents.claude_env(dict(env or {})))
    except Exception:  # noqa: BLE001  a line about the gate never stops a slice
        return GATE_ENV_LINE % ("unknown", "unknown")
    return GATE_ENV_LINE % (", ".join(names) if names else "none", "yes" if "CLAUDE_CODE_OAUTH_TOKEN" in names else "no")


def switch_states(project, store, environ) -> dict:
    """G-0375: name -> True/False for the four spend switches of this slice."""
    from umwayi import switches
    flags = snapshot.switches_asked(store)
    states = {n: switches.is_on(n, environ, flags) for n in switches.NAMES}
    if switches.mode_is_on(environ, flags):  # G-0390: present only when shared_sessions is on
        states[switches.MODE_NAME] = True
    states[switches.NEEDS_YOU_NAME] = switches.needs_you_is_on(environ, snapshot.needs_you_word(store))  # G-0439: on unless the owner turned it off
    states[switches.LIMITS_NAME] = limits_status(store, environ)["paused"]  # G-0396: on unless the owner turned it off (G-0399: or its days ran out)
    return states


def limits_status(store, environ, *, persist=False) -> dict:
    """G-0399 (Q-1148): the pause of this slice from switches.limits_state, today in UTC. With `persist` the first slice that sees the
    pause with no day writes `on DAY` into the flag file, and the slice where its days ran out writes `off` (so the end is told once).
    A flag that cannot be written changes nothing else."""
    import datetime
    from umwayi import switches
    today = datetime.datetime.now(datetime.timezone.utc).date()
    state = switches.limits_state(environ, snapshot.limits_word(store), today)
    if persist and store is not None and os.path.isdir(store):  # a store that is not there is not made here (no snapshot, no lease)
        try:
            if state["set_day"] is not None and state["paused"] and str(environ.get(switches.LIMITS_ENV, "")).strip() != "1":
                snapshot.set_switch(store, switches.LIMITS_NAME, True, today=state["set_day"])
            elif state["ended"] and str(environ.get(switches.LIMITS_ENV, "")).strip() != "1":
                snapshot.set_switch(store, switches.LIMITS_NAME, False)
        except (TypeError, OSError, ValueError):
            pass
    return state


def session_probe_now(project, store, *, dry_run=False, environ=None, out=print, again=False) -> dict:
    """G-0370: the only-this flag. Puts SESSION_PROBE_ONLY next to the snapshots (the same place as the owner's STOP flag).
    The next slice does the session probe, clears the flag, saves and ends. Refuses when the session probe is off."""
    environ = os.environ if environ is None else environ
    if environ.get("UMWAYI_SESSION_PROBE") == "0":
        out(f"project {project.id}: the session probe is off here (UMWAYI_SESSION_PROBE=0), so nothing was asked for.")
        return {"exit": 3, "why": "probe_off"}
    if dry_run:
        flag = "already set" if snapshot.session_probe_only_asked(store) else "not set"
        out(f"project {project.id}: dry run, the SESSION_PROBE_ONLY flag is {flag}, nothing was changed. "
            + SESSION_PROBE_NEXT % (project.id, project.id))
        return {"exit": 0, "why": None, "dry_run": True}
    if not snapshot.set_session_probe_only(store, True, again=again):
        out(f"project {project.id}: the SESSION_PROBE_ONLY flag could not be written next to the snapshots.")
        return {"exit": 2, "why": "flag_not_written"}
    if again:
        out(f"project {project.id}: --again: the next slice also clears the day record, so every helper is probed again today.")
    out(SESSION_PROBE_NEXT % (project.id, project.id))
    return {"exit": 0, "why": None}


PLATFORM_S = 90  # seconds for one platform turn
MODEL_ROW_S = 40  # G-0377 (Q-1061): seconds for one model row turn, so a failing row costs little
PROBE_PLATFORMS = ("claude", "muse", "opencode")  # the agent platforms of `agents.PLATFORMS` that are signed in CLIs, not routes
OPENCODE_PROBE_MODEL = "opencode/big-pickle"  # the free model of agents.example.yaml (route 1, the signed out free tier)
ENV_BASE = ("PATH", "LANG", "TERM")


def platform_argv(name, found, prompt):
    """The one turn command of a platform probe, from each CLI's own `--help` on 2026-12-18 and, for Muse, from
    `umwayi/muse.py` (`exec_argv`, the same flags a run carries). Claude Code: `-p PROMPT --no-session-persistence` (the
    fallback call of `CLAUDE_FALLBACK`). Muse: `muse exec` with one model step and the shell, write and web tools off. OpenCode:
    `opencode run --standalone -m MODEL PROMPT`. Note: umwayi itself starts OpenCode only as `opencode acp` and Claude Code with
    `--permission-mode default --settings ...`; this probe tests the sign in and one answer, not the gate."""
    if name == "claude":
        return [found, CLAUDE_FALLBACK[0], prompt, CLAUDE_FALLBACK[2]]
    if name == "muse":
        return muse_route.exec_argv(1, prompt, found)
    if name == "opencode":
        return [found, "run", "--standalone", "-m", OPENCODE_PROBE_MODEL, prompt]
    raise ValueError("not a probe platform")


def platform_env(name, home, cwd, environ) -> dict:
    """The environment of one platform probe: PATH, LANG, TERM, HOME and TMPDIR only. Claude Code alone also gets the one
    subscription token variable of `HELPER_VARS`, so the token is never in the environment of another CLI."""
    env = {k: environ[k] for k in ENV_BASE if environ.get(k)}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env["HOME"] = home
    env["TMPDIR"] = cwd
    if name == "claude":
        for var in HELPER_VARS:
            if environ.get(var) and not muse_route.is_key_variable(var):
                env[var] = environ[var]
    return env


def probe_platforms(home, cwd, installed, run, out, environ, which=None) -> dict:
    """G-0328: one turn of Claude Code, Muse and OpenCode as the probe user, after the route sweep, in the same home. A platform
    is `ok` when the exit code is 0, nothing timed out and the word `ready` is in what it printed. Prints
    `probe_platforms: NAME: ok` or `failed` and, after a failure, the attempt and up to three masked lines of its output
    (the same allowlist as the routes). Muse needs its login file in the home; OpenCode needs its export file, which is loaded
    with `import_opencode` first and deleted; Claude Code needs the token variable in `environ`. Returns
    `{name: {"ok": bool}}` for the platforms that ran; a platform with no sign in is skipped with one fixed line."""
    import shutil
    from types import SimpleNamespace
    from umwayi import routeprobe

    which = which or shutil.which
    present = installed.get("present", []) if isinstance(installed, dict) else []
    fake = SimpleNamespace(id="probe", home=home, user=PROBE_USER)
    results = {}

    def run_as_probe(argv, env, **kw):
        return run(runuser_argv(PROBE_USER, argv), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=PLATFORM_S, **kw)

    def capture(argv, **kw):
        kw = {k: v for k, v in kw.items() if k not in ("stdout", "stderr")}
        done = run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        raw = getattr(done, "stdout", b"") or b""
        return getattr(done, "returncode", done), raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)

    for name in PROBE_PLATFORMS:
        found = which(name)
        if not found:
            out(f"probe_platforms: {name}: the command is not in the image, skipped")
            continue
        if name == "claude" and not environ.get(HELPER_VARS[0]):
            out(f"probe_platforms: {name}: no {HELPER_VARS[0]} in this container, skipped")
            continue
        if name == "muse" and "muse" not in present:
            out(f"probe_platforms: {name}: no login in the owner's folder, skipped")
            continue
        if name == "opencode":
            code = import_opencode(fake, run, capture, lambda text: out("probe_platforms: " + text), which=which)
            if code is None:
                out(f"probe_platforms: {name}: no export file in the owner's folder, skipped")
                continue
        started = time.monotonic()
        code, text, timed_out = None, "", False
        try:
            done = run_as_probe(platform_argv(name, found, routeprobe.PROMPT), platform_env(name, home, cwd, environ))
            code = getattr(done, "returncode", None)
            raw = getattr(done, "stdout", b"") or b""
            text = (raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw))[:routeprobe.MAX_OUT]
        except subprocess.TimeoutExpired as e:
            timed_out = True
            raw = e.stdout if isinstance(e.stdout, (bytes, bytearray)) else b""
            text = raw.decode("utf-8", "replace")[:routeprobe.MAX_OUT]
        except (OSError, subprocess.SubprocessError, ValueError):
            code = None
        seconds = round(time.monotonic() - started, 1)
        ok = routeprobe.answered(code, timed_out, text)
        model = OPENCODE_PROBE_MODEL if name == "opencode" else "default"
        results[name] = {"ok": ok}
        out(f"probe_platforms: {name}: " + (f"ok, model {model}" if ok else "failed"))
        if not ok:
            out(f"probe_platforms: {name}: attempt exit={code} timed_out={timed_out} seconds={seconds}")
            for n, head in enumerate(scrub_lines(text), 1):
                out(f'probe_platforms: {name}: output line {n}: "{head}"')
    return results


def _empty_folder(folder, parent="/home", passwd=None) -> None:
    """Delete what is inside the probe user's home and keep the folder. A symlink inside is unlinked, never followed.

    It does nothing at all (G-0327, the guide on PR 503) when the folder is itself a symlink, when its resolved path is not
    `parent/PROBE_USER`, or when it is the home of any other user in the passwd database. `rmtree` is the one call here that
    can do harm, so the three checks come before it."""
    import shutil
    try:
        if os.path.islink(folder):
            return
        resolved = os.path.realpath(folder)
        if resolved != os.path.join(os.path.realpath(parent), PROBE_USER):
            return
        if passwd is None:
            import pwd
            passwd = pwd.getpwall
        try:
            entries = list(passwd())
        except (OSError, KeyError, ValueError, TypeError):
            return  # a passwd database that cannot be read cannot show whose home this is: do nothing (G-0328)
        for entry in entries:
            if getattr(entry, "pw_name", None) != PROBE_USER and os.path.realpath(getattr(entry, "pw_dir", "") or "/nonexistent-home") == resolved:
                return
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                os.unlink(path)
        except OSError:
            pass


ROUTE_HELP_WORDS = ("--model", "-p", "--prompt", "-x", "--effort", "--reasoning-effort", "-r", "exec")
ROUTE_HELP_LINES = 6  # per CLI
HELP_S = 30


def route_help(run=subprocess.run, ensure=None, out=print) -> None:
    """G-0327 (the guide on PR 503): print, from INSIDE the image, the lines of `CLI --help` that show the options a route
    passes (`--model`, `-p`, `--prompt`, `-x`, `--effort`, `--reasoning-effort`, `-r`, `exec`), so a flag that drifted shows at once.
    Each help runs as the throw away user with a built from nothing environment and no login. Only lines that start with a
    dash or with `exec` and hold one of those words as a whole word are printed, each through `scrub_head` (G-0328), at most
    ROUTE_HELP_LINES per CLI. A CLI that is missing or does not answer prints one fixed line."""
    import shutil
    from umwayi import routetable
    found_runuser = runuser_path()
    out("route_help: runuser at " + (found_runuser if found_runuser != "runuser" else "not found"))  # G-0331: shown on every deploy
    if not (ensure or ensure_probe_user)(run):
        out("route_help: the probe user could not be made, nothing was run")
        return
    words = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(w) for w in ROUTE_HELP_WORDS) + r")(?![\w-])")
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "NO_COLOR": "1"}
    for cli, name in PROBE_ROUTES.items():
        command = routetable.get(name).command
        found = shutil.which(command)
        if not found:
            out(f"route_help: {cli}: the command is not in the image")
            continue
        try:
            done = run(runuser_argv(PROBE_USER, [found, "--help"]), env=env, cwd="/tmp", timeout=HELP_S,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except (OSError, subprocess.SubprocessError) as exc:  # the kind of fault, names only (G-0330)
            out(f"route_help: {cli}: the help did not answer: could not run: {fault_words(exc)}")
            continue
        raw = getattr(done, "stdout", b"") or b""
        text = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
        shown = 0
        for ln in text.splitlines():
            stripped = ln.strip()
            if (stripped.startswith("-") or stripped.startswith("exec")) and words.search(stripped):
                head = scrub_head(stripped)  # G-0328: the one function that guards every printed CLI line
                out(f"route_help: {cli}: {head}" if head else f"route_help: {cli}: a line was hidden by the scrub")
                shown += 1
                if shown >= ROUTE_HELP_LINES:
                    break
        if not shown:
            out(f"route_help: {cli}: no line of the help names a route option")


def ensure_probe_user(run=subprocess.run) -> bool:
    """The throw away user of `probe_routes`, made when it is missing. A fixed argument list."""
    if user_exists(PROBE_USER):
        return True
    # A real home it owns (G-0324): copilot and agy use the home of the passwd entry, and the first probe on Modal failed with
    # `mkdir '/home/umwayi-probe'` because `--no-create-home` left none.
    done = run(["useradd", "--create-home", "--shell", "/bin/sh", PROBE_USER], check=False)
    return getattr(done, "returncode", done) == 0


def probe(volume_dir: str, run=_run) -> dict:
    """T-01: what this container allows. Facts only; no project runs and nothing is kept."""
    import fcntl
    out = {"kernel": os.uname().release, "uid": os.getuid()}
    out["useradd"] = run(["useradd", "--create-home", "umwayi-probe"]) == 0
    out["runuser"] = run(runuser_argv("umwayi-probe", ["true"])) == 0
    if out["runuser"]:
        out["runuser_term"] = runuser_term_probe(PROBE_USER)["text"]  # G-0715g: does `runuser` pass SIGTERM on, and how soon does it kill the child
    for name, folder in (("flock_disk", "/tmp"), ("flock_volume", volume_dir)):
        path = os.path.join(folder, ".probe.lock")
        try:
            with open(path, "w") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.unlink(path)
            out[name] = True
        except OSError:
            out[name] = False
    for name, folder in (("flock_dir_disk", "/tmp"), ("flock_dir_volume", volume_dir)):  # umwayi also locks folders
        try:
            fd = os.open(folder, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                out[name] = True
            finally:
                os.close(fd)
        except OSError:
            out[name] = False
    path = os.path.join(volume_dir, ".probe.owner")
    try:
        open(path, "w").close()
        os.chown(path, 12345, 12345)
        os.chmod(path, 0o600)
        st = os.stat(path)
        out["volume_keeps_owner"] = (st.st_uid, st.st_mode & 0o777) == (12345, 0o600)
        os.unlink(path)
    except OSError:
        out["volume_keeps_owner"] = False
    return out


SLICE_TIMES = {}  # G-0706d (Q-1441, Q-1487): step name -> [seconds, times], filled by `timed` during one `run_slice`
_TIMES_LOCK = threading.Lock()


def timed(name, fn, *args, **kw):
    """G-0706d: call `fn` and add its seconds to `SLICE_TIMES[name]`, whatever way it ends (the session store save runs on a thread every minute and at the end)."""
    began = time.monotonic()
    try:
        return fn(*args, **kw)
    finally:
        with _TIMES_LOCK:
            row = SLICE_TIMES.setdefault(name, [0.0, 0])
            row[0] += time.monotonic() - began
            row[1] += 1


def snapshot_every_s(environ) -> float:
    """G-0724e: seconds between the snapshots of a running slice, from UMWAYI_SNAPSHOT_EVERY_MIN (minutes, may be a fraction). Unset, not a number or not above zero: the default."""
    try:
        minutes = float(str((environ or {}).get(SNAPSHOT_EVERY_ENV, "")).strip() or SNAPSHOT_EVERY_MIN)
    except ValueError:
        minutes = SNAPSHOT_EVERY_MIN
    return (minutes if minutes > 0 else SNAPSHOT_EVERY_MIN) * 60.0


def restored_line(store, n, restarted=False) -> str:
    """G-0724e: `Snapshot N restored; the slice before it was saved at <UTC time>.`"""
    at = snapshot.saved_at(store, n)
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)) if at else "a time that is not known"
    line = f"Snapshot {n} restored; the slice before it was saved at {when}."
    if snapshot.valid_delta(store, n):  # H04: the files saved at the SIGTERM of the container that was preempted
        line += " The files changed after it, saved when the container was stopped, were unpacked on top."
    if restarted:  # H04 (Q-1832): the container before this one was stopped inside its slice; this slice does that work again
        line += " The container before it was stopped inside its slice, so this restart redid that slice."
    return line


class SliceSnapshots:
    """G-0724e (Q-1806, E49-02): the snapshots of one running slice, by a clock (not a count of waits), under one lock so the interval save and the
    save before the end steps never write at once. It calls `snapshot.save`; there is no second saver."""

    def __init__(self, home, store, every_s, clock=None, out=None, kept=None):
        self.home, self.store, self.every_s, self.out = home, store, every_s, out
        self.kept = kept  # N50 (Q-1938): the session store's `seen` dict; the session folders it holds are not tarred again
        self.clock = clock or (lambda: _mono())
        self.last = self.clock()
        self.lock = threading.Lock()

    def due(self) -> bool:
        return self.clock() - self.last >= self.every_s

    def save(self):
        with self.lock:
            skip = sessionstore.covered_paths(self.home, self.store, self.kept) if self.kept is not None else ()
            n = timed("snapshot", snapshot.save, self.home, self.store, log=self.out, skip_sessions=skip)
            if n is not None:
                self.last = self.clock()
            return n

    def on_term(self):
        """H04 (Q-1831): the delta of the files changed since the newest snapshot, bounded by TERM_BUDGET_S (Modal's grace period is 30 s; the full save took 96 s).
        No lock: the delta writes its own files and never touches the snapshot an interval save is writing. The number of its base, or None."""
        return timed("snapshot delta", snapshot.save_delta, self.home, self.store, TERM_BUDGET_S)

    def before_end(self):
        """Save before the end steps unless one was written less than SNAPSHOT_MIN_GAP_S ago."""
        if self.clock() - self.last < SNAPSHOT_MIN_GAP_S:
            return None
        return self.save()


def times_line(project_id, times) -> str:
    """G-0706d: `project ID: container steps: session store save N s (K times), sign in refresh N s (K times), snapshot N s (K times).` Fixed words and numbers."""
    parts = [f"{name} {int(round(times[name][0]))} s ({times[name][1]} time{'' if times[name][1] == 1 else 's'})"
             for name in ("session store save", "sign in refresh", "snapshot") if name in times]
    return f"project {project_id}: container steps: " + (", ".join(parts) if parts else "none ran") + "."


if __name__ == "__main__":
    import sys
    sys.exit(main())
