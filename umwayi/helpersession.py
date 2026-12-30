"""One session per helper and per project (the owner, 2026-12-18, queue Q-0901).

A helper does not start a new session on every task: it keeps one, which remembers the earlier tasks, and resumes it. The
scope is the helper (the agent name of agents.yaml) and the project (never shared across projects or users). It holds for
every role the helper takes, because every role starts through `umwayi agent run NAME` (`agents.run_agent`).

What this file does, with no subprocess, no network and no model call:

  * `helper_session_id(project_key, agent_name, generation)`: a stable UUID from a SHA-256 of the three. No path, no user
    name and no secret goes in it.
  * `project_key(root, environ)`: `UMWAYI_PROJECT` when the deploy gives one, else a hash of the real path of the root.
  * a record file `.umwayi/sessions/NAME.json` (names only: agent, platform, project, generation, started, count). A corrupt
    or unreadable record reads as no record. A write that fails is ignored. Never an error that stops a task.
  * `use(...)`: a lock per helper session (flock, released in a finally; a dead holder frees it by itself), a bounded
    wait, and then the flags for the platform. There is exactly ONE session per helper and project, never a second one
    (the owner, 2026-12-18). A helper whose lock is held by another role is busy: `redirect_names` lists the other helpers
    of the row that the role may go to instead, and when none is free the run is skipped with a fixed line.

Flags are the platforms' own, read from their `--help` on 2026-12-18: Claude Code `--session-id UUID` creates and
`--resume UUID` resumes; Muse `exec --session-id UUID` ("Use a specific session id", the same id every start); Kiro
`chat --resume` ("Resume the most recent conversation from this directory"). Every helper is ASSUMED to resume until a real
run shows it cannot (the owner, 2026-12-18): `NO_RESUME` lists the platforms a recorded fact shows cannot. That list has no entry yet.
OpenCode runs as `opencode acp`, whose help shows no session flag; the other CLIs have no run path here yet.
G-0674a: an OpenCode agent keeps its session another way: over ACP `session/load` of the id in `umwayi/opencodesession.py` (no `opencode run --session` is started anywhere), so it is not in PLATFORMS and `deploy/judgeprime.session_state` reads that id.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path

from umwayi import routeplatform, routetable
from umwayi.datarule import reads_user_text

STATE_DIR = ".umwayi/sessions"
ENV_PROJECT = "UMWAYI_PROJECT"
WAIT_S = 600  # how long a start waits for the helper's session when another process holds it
POLL_S = 1.0
LINE_LOST = "Session: not found, started a new one."
LINE_SESSION_NEW = "Session: %s new, orientation full (%.1f KB)"
LINE_SESSION_RESUMED = "Session: %s resumed, no orientation needed"
LINE_SESSION_NONE = "Session: %s has no session here, short orientation"
LINE_SESSION_NEW_BARE = "Session: %s new, orientation not given"


LINE_ORIENT_GIVEN = "Session: %s context and code map given (%s)"
LINE_ORIENT_NOT_DUE = "Session: %s context and code map not due"


def start_line(agent_name, sess, omode, osize):
    """G-0364: the one fixed line that says what a start did about its session and orientation, so a slice log shows it
    (a successful orientation printed nothing before). Names and a size in KB only. Never raises."""
    try:
        if sess is None or omode == "short":
            return LINE_SESSION_NONE % agent_name
        reason = getattr(sess, "reason", None)  # G-0382: set by `orient.for_start`: new, changed, goal changed, periodic or not due
        if omode in ("full", "refresh") and reason in ("new", "changed", "goal changed", "periodic"):
            return LINE_ORIENT_GIVEN % (agent_name, reason)
        if omode is None and reason == "not due":
            return LINE_ORIENT_NOT_DUE % agent_name
        if omode == "full":
            return LINE_SESSION_NEW % (agent_name, osize / 1024.0)
        if getattr(sess, "resume", False):
            return LINE_SESSION_RESUMED % agent_name
        return LINE_SESSION_NEW_BARE % agent_name
    except Exception:
        return None


LINE_SKIPPED = "Session: helper busy and no other helper free, the run was not started."
LINE_LOCK_FAULT = "Session: the lock could not be taken, the run was not started."
LINE_REDIRECT = "Session: helper %s is busy with another role, so helper %s took this run."
PLATFORMS = ("claude-code", "muse", "kiro") + routeplatform.BUILT + routeplatform.TRIAL  # G-0387: a BUILT route platform has one shared session record too
CLI_PLATFORMS = ("opencode", "codex", "copilot", "kimi", "amp", "droid", "vibe", "agy", "cursor", "grok")  # G-0372: the session probe's CLIs (`use(cli=True)` only)
NO_RESUME = ()  # platforms a real run showed cannot resume (empty: every helper is assumed to). An entry needs a recorded fact
ENV_OFF = "UMWAYI_SESSIONS"  # `0` turns every helper session off (the tests of the old argv shapes use it); unset is on
ENV_SEATS = "UMWAYI_SEATS"  # the container sets it: the busy redirect works only with seats, as the builder seats do
_KEYS = ("agent", "platform", "project", "generation", "started", "count")
PRIMED_KEY = "judge_primed"  # G-0446: the day a judge's primer turn was given in this session (deploy/judgeprime.py)


def project_key(root, environ=None) -> str:
    """A stable name of the project: the deploy's project word, else a hash of the real path of the root. Never a user name."""
    env = os.environ if environ is None else environ
    word = env.get(ENV_PROJECT)
    if isinstance(word, str) and word and len(word) <= 64 and word.isprintable() and "\x00" not in word:
        return word
    real = os.path.realpath(str(root))
    return "root-" + hashlib.sha256(real.encode("utf-8", "replace")).hexdigest()[:16]


def folder_word(folder) -> str:
    """G-0454: a short hash of a working folder (no path is kept in a record)."""
    return hashlib.sha256(str(folder).encode("utf-8")).hexdigest()[:16]


def helper_session_id(project, agent_name: str, generation: int = 0) -> str:
    """The same project, helper and generation always give the same UUID; any other gives another."""
    text = "\0".join(("umwayi-helper-session", str(project), str(agent_name), str(int(generation))))
    return str(uuid.UUID(hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]))


SHARED_PLATFORMS = PLATFORMS  # G-0382 (Q-1105, the owner 2026-12-20): every helper CLI has exactly ONE session per project, whatever the agent names
SHARED_PREFIX = "shared-"
SCRIBE_LINE = ("While you work in this role, keep notes on what you build and keep the code map current as you go.")  # fixed text, in every turn


ENV_SHARED = "UMWAYI_SHARED_SESSIONS"  # G-0390 (Q-1146): `1` turns the shared design on; no word turns it off (the flag file decides, then per agent)
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MODE_SHARED, MODE_PER_AGENT = "shared", "per_agent"
LINE_MODE = {MODE_SHARED: "Session mode: shared (one session per CLI; shared_sessions is on), %d record(s) of this mode",
             MODE_PER_AGENT: "Session mode: per_agent (own session per agent name; shared_sessions is off), %d record(s) of this mode"}


class SessionNameError(ValueError):
    """G-0390: an agent name that cannot be a record name in per agent mode. Nothing is started for it."""


def shared(environ=None) -> bool:
    """G-0390 (Q-1146, the owner 2026-12-21): both session designs are built in. PER AGENT is the DEFAULT: every agent name has its own
    session, its own id, its own context and code map. SHARED (G-0382): one session per helper CLI and project. The owner switches
    with `python3 -m deploy.container switch PROJECT shared_sessions on|off`; the container passes the state on in this
    environment word. Only the word `1` is on."""
    for env in ((os.environ,) if environ is None else (environ, os.environ)):  # a given environment first, then the process's own
        if str(env.get(ENV_SHARED, "")).strip() == "1":
            return True
    return False


def per_agent(environ=None) -> bool:
    return not shared(environ)


def mode(environ=None) -> str:
    return MODE_SHARED if shared(environ) else MODE_PER_AGENT


def session_name(agent_name, platform=None, environ=None) -> str:
    """G-0382 (Q-1105) and G-0390 (Q-1146): the name of the record, lock and id of an agent's session, in ONE place. Per agent mode (the
    default): the agent's own name for every platform, which must be a clean name for a platform that could be shared (else
    SessionNameError). Shared mode: one record per helper CLI and project for the platforms of SHARED_PLATFORMS (the role is told in
    every turn: `role_line`), else one per agent name. Records of the other mode are never read again by this one and never
    deleted, so switching back resumes them."""
    if platform in SHARED_PLATFORMS and shared(environ):
        return SHARED_PREFIX + platform
    name = str(agent_name)
    if platform in SHARED_PLATFORMS and NAME_RE.fullmatch(name) is None:
        raise SessionNameError("the agent name cannot be a session record name")
    return name


def records_in_mode(root, environ=None) -> int:
    """How many session records of the current mode exist in the root (names only, no read of a record). Shared mode counts the
    `shared-*` records; per agent mode counts every other record (an OpenCode record has its agent name in both modes)."""
    try:
        names = [x.name[:-5] for x in _dir(root).iterdir() if x.is_file() and x.name.endswith(".json") and "." not in x.name[:-5]]  # G-0450: a ledger or an OpenCode id file (NAME.ledger.json) is no record
    except OSError:
        return 0
    if per_agent(environ):
        return sum(1 for n in names if not n.startswith(SHARED_PREFIX))
    return sum(1 for n in names if n.startswith(SHARED_PREFIX))


def mode_line(root, environ=None) -> str:
    """G-0390: the one fixed line of a slice that names the session mode and how many records the root has in it."""
    return LINE_MODE[mode(environ)] % records_in_mode(root, environ)


def role_line(agent_name, platform=None, duty=True) -> str:
    """G-0382 (Q-1105): the fixed first lines of every turn of the one session of a helper CLI: `Role: NAME` (the role this turn takes),
    then the fixed scribe duty (`SCRIBE_LINE`; the scribe is no second agent: the session takes the notes and keeps the code map
    in the same turn). `duty=False` gives the role line alone (a probe turn that only asks for one word). Empty for a platform that
    has no shared session. Only a clean agent name goes in."""
    ok = isinstance(agent_name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", agent_name) is not None
    if platform not in SHARED_PLATFORMS or not ok:
        return ""
    return "Role: %s\n%s\n\n" % (agent_name, SCRIBE_LINE if duty else "") if duty else "Role: %s\n\n" % agent_name


def applies(platform: str, session) -> bool:
    """Whether a helper of `platform` with the agent's `session` value takes part. `session: false` is the owner's opt out.
    Every platform of PLATFORMS takes part unless it says false (every helper is assumed to resume)."""
    if os.environ.get(ENV_OFF) == "0":
        return False
    return session is not False and platform in PLATFORMS


def _dir(root) -> Path:
    return Path(root) / STATE_DIR


def _record_path(root, agent_name: str) -> Path:
    return _dir(root) / (str(agent_name) + ".json")


def read_record(root, agent_name: str):
    """The record of this helper, or None when there is none, it cannot be read or it is not what this file wrote."""
    try:
        data = json.loads(_record_path(root, agent_name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or any(k not in data for k in _KEYS):
        return None
    if not isinstance(data["generation"], int) or isinstance(data["generation"], bool) or data["generation"] < 0:
        return None
    if not isinstance(data["count"], int) or isinstance(data["count"], bool) or data["count"] < 0:
        return None
    return data


CWD_WORDS = ("agent", "probe")  # G-0380: where a session was made: the agent's own workdir, or the probe folder of the project user


def _write_record(root, agent_name: str, record: dict) -> bool:
    try:
        folder = _dir(root)
        folder.mkdir(parents=True, exist_ok=True)
        path = _record_path(root, agent_name)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _stale_path(root, agent_name: str) -> Path:
    return _dir(root) / (str(agent_name) + ".stale")


def mark_stale(root, agent_name: str, platform=None) -> bool:
    """Say that the helper's session no longer holds the latest orientation (a main goal update could not reach it). A marker
    file, so a run that is busy at the time and rewrites the record afterwards cannot bring the old state back. The next real
    start of the helper then gets the full orientation. Names nothing but the date. False when it could not be written."""
    try:
        _dir(root).mkdir(parents=True, exist_ok=True)
        _stale_path(root, session_name(agent_name, platform)).write_text(time.strftime("%Y-%m-%d", time.gmtime()), encoding="utf-8")
        return True
    except OSError:
        return False


def is_stale(root, agent_name: str, platform=None) -> bool:
    try:
        return _stale_path(root, session_name(agent_name, platform)).is_file()
    except OSError:
        return False


CORRUPT_FOLDERS = {"copilot": ".copilot/session-state"}  # G-0717z: where a helper CLI keeps one folder per session id (names only; a platform not listed has no folder to move)
LINE_REPAIRED = "Session: %s was damaged (session_corrupt), moved aside as %s; the next run starts a new session."
LINE_BUSY = "Session: %s was open elsewhere (session_busy); the record moved to a new generation, so the next run starts a fresh session."  # N52 (e2e58 G3)
LINE_REPAIR_NONE = "Session: %s was damaged (session_corrupt); no record of it was found, so the next run starts a new session."
LINE_BUSY_NONE = "Session: %s was open elsewhere (session_busy); no record of it was found, so the next run starts a new session."  # N54: a busy session with no record is not damaged


def _inside_session_folder(base: Path, folder: str, name: str) -> bool:
    """G-0718a: True when `base/folder/name` is a real folder (no link) whose parent is the platform's own session directory, itself no link, and
    that directory lies under `base`. `name` is one plain name: no separator, no `..`, no leading dot. Nothing outside the session directory can be
    renamed. Pure reads."""
    try:
        if not isinstance(name, str) or not name or name in (".", "..") or name.startswith(".") or "/" in name or "\\" in name or "\0" in name:
            return False
        parent = base / folder
        for part in [parent, *[p for p in parent.parents if p != p.parent and base in p.parents]]:
            if part.is_symlink():
                return False  # a link anywhere between the home and the session directory
        src = parent / name
        if src.is_symlink() or not src.is_dir():
            return False
        return src.resolve().parent == parent.resolve() and base.resolve() in parent.resolve().parents
    except (OSError, ValueError):
        return False


def _aside(path: Path, today: str) -> Path | None:
    """Rename `path` to `NAME.aside-DATE` (then `-2`, `-3`) beside it. Never overwrites, never deletes. None when it cannot be moved."""
    for n in range(1, 50):
        target = path.with_name(f"{path.name}.aside-{today}" + ("" if n == 1 else f"-{n}"))
        if target.exists() or target.is_symlink():
            continue
        try:
            os.rename(path, target)
            return target
        except OSError:
            return None
    return None


def repair_corrupt(root, agent_name: str, platform=None, home=None, today=None, busy=False) -> str:
    """G-0717z (E44-17, repeat of E42-12 and E42-56: u-copilot `Session ... was found but could not be loaded`, never mended): after a run that ended on
    `session_corrupt`, the session is not tried again. The helper's record moves to the next generation (a new id, no resume, count 0), and the
    session folder the old id names under the CLI's own folder (`CORRUPT_FOLDERS`) is renamed to `ID.aside-DATE` beside it. Nothing is deleted. Returns
    the one line to print, "" when the platform has no session here. Never raises."""
    try:
        key = session_name(agent_name, platform)
        record = read_record(root, key)
        day = today or time.strftime("%Y-%m-%d", time.gmtime())
        if record is None:
            return (LINE_BUSY_NONE if busy else LINE_REPAIR_NONE) % key
        generation = record["generation"]
        old = record.get("cli_id") if isinstance(record.get("cli_id"), str) and _UUID_RE.fullmatch(record.get("cli_id") or "") \
            else helper_session_id(record["project"], key, generation)
        moved = ""
        folder = None if busy else CORRUPT_FOLDERS.get(str(platform or record.get("platform")))  # N52: a session open elsewhere is not damaged: its folder stays where it is
        base = Path(home) if home is not None else Path(os.environ.get("HOME") or Path.home())
        if folder and _inside_session_folder(base, folder, old):  # G-0718a (guide G-0412 note 5): one folder, in the named platform's session directory only
            src = base / folder / old
            target = _aside(src, day)
            moved = f"{target.name} (the old name was {old})" if target else ""
        fresh = {k: record[k] for k in _KEYS if k in record}
        fresh["generation"], fresh["count"] = generation + 1, 0
        if not _write_record(root, key, fresh):
            return (LINE_BUSY_NONE if busy else LINE_REPAIR_NONE) % key
        if busy:
            return LINE_BUSY % key
        return LINE_REPAIRED % (key, moved or "the record only; the CLI's folder was not found")
    except Exception:  # noqa: BLE001
        return ""


def set_oriented(root, agent_name: str, size: int, platform=None, given=None) -> bool:
    """Write `oriented` (the date and the size, nothing else) into the record and clear the stale marker. False when there is no
    record to write into or it could not be written."""
    agent_name = session_name(agent_name, platform)
    record = read_record(root, agent_name)
    if record is None:
        return False
    record["oriented"] = {"date": time.strftime("%Y-%m-%d", time.gmtime()), "bytes": int(size)}
    if isinstance(given, dict):  # G-0382: what was given, as hashes (names and numbers only), and the turn count of that moment
        for word in ("context", "map", "goal"):
            if isinstance(given.get(word), str) and re.fullmatch(r"[0-9a-f]{16}", given[word]):
                record["oriented"][word] = given[word]
        record["oriented"]["turns"] = int(record.get("count", 0))
    done = _write_record(root, agent_name, record)
    if done:
        try:
            _stale_path(root, agent_name).unlink()
        except OSError:
            pass
    return done


def set_judge_primed(root, agent_name: str, day: str) -> bool:
    """G-0446: write `judge_primed` (a day, nothing else) into the record. False when there is no record or it cannot be written."""
    record = read_record(root, agent_name)
    if record is None or not (isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
        return False
    record[PRIMED_KEY] = day
    return _write_record(root, agent_name, record)


def claude_session_exists(session_id: str, home) -> bool:
    """Whether Claude Code's own store holds this session: a file named ID.jsonl under HOME/.claude/projects/*/. Only the
    name is looked at, never a content. A lost store reads as no session."""
    try:
        base = Path(home) / ".claude" / "projects"
        return any((folder / (session_id + ".jsonl")).is_file() for folder in base.iterdir() if folder.is_dir())
    except OSError:
        return False


FOLDER_PLATFORMS = ("claude-code", "muse", "copilot", "vibe")  # G-0724c (E49-07): vibe too, a resumed session keeps the folder it was made in (its tester said `the folder is not a Git repository`). G-0670j (Q-1344): copilot resumes only in the folder its session was made in. G-0454, G-0466: a resumed session is bound to the folder it was made in: one session per agent per folder
OWN_ID_PLATFORMS = ("claude-code", "muse")  # G-0398 (Q-1160): the CLI makes these ids too; umwayi grabs them from the CLI (they were derived by a hash before)
LINE_NO_ID = "Session: %s printed no id, the next start creates a session again."
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")


def flags(platform: str, session_id, resume: bool) -> list:
    """The platform's own session words, G-0398 (Q-1160, owner 2026-12-21: "you are not the one creating the session id, the CLI does
    that, all you do is grab it and save it"): a first turn of Claude Code or Muse carries NO id word, the id the CLI made is read
    from the run (Muse: its event stream, Claude Code: the name of the session file it wrote) and kept as `cli_id`. A later turn
    resumes it: Claude Code `--resume ID`, Muse `exec --session-id ID` (its own resume word, the Mac test of 2026-12-21). Kiro has no
    way to set an id, so its later starts pass `--resume` (the most recent conversation of the directory); any other platform adds
    nothing."""
    if platform == "claude-code":
        return ["--resume", session_id] if resume and session_id else []
    if platform == "muse":
        return ["--session-id", session_id] if resume and session_id else []
    if platform == "kiro":
        return ["--resume"] if resume else []
    return []


def claude_session_names(home) -> set:
    """The names (never a content) of the session files Claude Code holds under HOME/.claude/projects/*/, as ids. A lost store gives no names."""
    try:
        base = Path(home) / ".claude" / "projects"
        return {p.stem for folder in base.iterdir() if folder.is_dir() for p in folder.glob("*.jsonl") if _UUID_RE.fullmatch(p.stem)}
    except OSError:
        return set()


def new_claude_id(before, home):
    """The one session id Claude Code made since `before` (the set of `claude_session_names` taken before the run), or None when no
    session or more than one new one appeared (two runs overlapped: nothing is guessed). The id is the CLI's own file name."""
    new = claude_session_names(home) - set(before or ())
    return next(iter(new)) if len(new) == 1 else None


class Session:
    """The helper's session for one run. `flags` go into the argv, `line` (or None) is one fixed line for the result."""

    def __init__(self, root, agent_name, platform, project, generation, session_id, resume, line, record, locked):
        self.root, self.agent_name, self.platform = root, agent_name, platform
        self.project, self.generation, self.id = project, generation, session_id
        self.resume, self.line, self.record, self.locked = resume, line, record, locked
        self.fault = False
        self.busy = not locked  # another role holds this helper's one session
        self.flags = flags(platform, session_id, resume) if locked else []

    @property
    def key(self) -> str:
        """G-0382: the record, lock and id name of this session: the one name every agent of the helper CLI has."""
        return getattr(self, "_key", None) or session_name(self.agent_name, self.platform)

    foreign = False  # G-0454: this run works in another folder than the one the Muse session was made in; it makes a session of its own and leaves the record alone

    def note_start(self, cli_id=None, fresh=False, cwd=None, folder=None) -> bool:
        """Write down that the session exists now. Only the holder of the lock writes. False when it could not be written.
        G-0372: `cli_id` is the id a CLI printed (the CLIs that cannot be given one), kept as `cli_id`; `fresh` drops an old one.
        G-0380 (Q-1081): `cwd` is one of `CWD_WORDS`, the working folder the session was created in (Muse resumes a session only
        in the folder it was made in); an older word stays when none is given."""
        if not self.locked or self.foreign:
            return False
        old = self.record or {}
        started = old.get("started") or time.strftime("%Y-%m-%d", time.gmtime())
        count = (old.get("count", 0) if old.get("generation") == self.generation else 0) + 1
        record = {"agent": self.key, "platform": self.platform, "project": self.project,
                  "generation": self.generation, "started": started, "count": count}
        if old.get("generation") == self.generation and isinstance(old.get("oriented"), dict) and not fresh:
            record["oriented"] = old["oriented"]
        if old.get("generation") == self.generation and isinstance(old.get(PRIMED_KEY), str) and not fresh:
            record[PRIMED_KEY] = old[PRIMED_KEY]
        kept = cli_id or (None if fresh or old.get("generation") != self.generation else old.get("cli_id"))
        if isinstance(kept, str) and kept:
            record["cli_id"] = kept
        where = cwd if cwd in CWD_WORDS else (None if fresh or old.get("generation") != self.generation else old.get("cwd"))
        if where in CWD_WORDS:
            record["cwd"] = where
        if self.platform in FOLDER_PLATFORMS:  # G-0454, G-0466: the folder the session was made in, as a hash (Muse and Claude Code resume a session only in that folder)
            word = folder_word(folder) if folder else (None if fresh or old.get("generation") != self.generation else old.get("folder"))
            if word:
                record["folder"] = word
        return _write_record(self.root, self.key, record)

    def made_elsewhere(self, folder=None, own=None) -> bool:
        """G-0398 (Q-1156): True for a Muse session the record says was made in the probe folder. Muse resumes a session only in the
        folder it was made in, and an agent run always works in its own workdir, so such a run creates a session of its own.
        G-0454: also true when `folder` (the folder of this run, a goal worktree for a task builder) is not the folder the session was
        made in (`folder` of the record; `own`, the agent's own workdir, when the record names none)."""
        if not (self.platform in FOLDER_PLATFORMS and bool(self.resume)):
            return False
        if self.platform == "muse" and (self.record or {}).get("cwd") == "probe":
            return True
        made = (self.record or {}).get("folder") or (folder_word(own) if own else None)
        return bool(folder and made and folder_word(folder) != made)

    def create_here(self, foreign=False) -> None:
        """Forget the id of a session made elsewhere: this start creates one (no resume word); `note_start` then keeps the new id.
        G-0454: `foreign` (another folder) leaves the record of the agent's own session untouched."""
        self.resume, self.flags = False, []
        self.foreign = bool(foreign)

    def new_generation(self) -> bool:
        """G-0381 (Q-1090): drop this helper's session and start a new one: the next generation, so a new id (`helper_session_id`),
        no resume, and `note_start` writes a record with a count of 1 and no `oriented`, `cli_id` or `cwd` of the old one. Only the
        holder of the lock may. False when it does not hold it."""
        if not self.locked:
            return False
        self.generation += 1
        self.id = helper_session_id(self.project, self.key, self.generation)
        self.resume = False
        self.flags = flags(self.platform, self.id, False)
        return True

    def oriented(self) -> bool:
        """Whether the record says this session was given the orientation (`umwayi/orient.py`) and still exists."""
        return bool(self.resume and isinstance((self.record or {}).get("oriented"), dict) and not is_stale(self.root, self.key))

    def note_oriented(self, size: int) -> bool:
        """Add `oriented` (the date and the size of the text, nothing else) to the record. Only the lock holder writes, and only
        after note_start wrote the record of a run that started."""
        if not self.locked or self.foreign:
            return False
        return set_oriented(self.root, self.key, size, given=getattr(self, "given", None))


class use:
    """`with use(root, name, platform, session=...) as s:` holds the lock of the helper's session for the run, then frees it.

    `s` is a `Session`, or None when the platform does not take part. Waits at most `wait_s` (poll `poll_s`, through the
    injectable `sleep` and `clock`, never a busy loop). When the lock is still held, `s.busy` is True, `s.flags` is empty
    and `s.note_start()` writes nothing: the caller must not start this helper (no second session)."""

    def __init__(self, root, agent_name, platform, session=None, environ=None, home=None, wait_s=WAIT_S, poll_s=POLL_S,
                 sleep=time.sleep, clock=time.monotonic, cli=False):
        self.args = (root, agent_name, platform, session, environ, home, wait_s, poll_s, sleep, clock)
        self.cli = bool(cli)  # G-0372: the session probe of a CLI of CLI_PLATFORMS, which is no agent platform
        self.fd = None
        self.fault = False  # the lock file could not be opened: nothing is started (G-0328 point 1)

    def __enter__(self):
        root, name, platform, session, environ, home, wait_s, poll_s, sleep, clock = self.args
        group = routetable.lock_group_of(platform)
        if group and not self.cli and os.environ.get(ENV_OFF) != "0" and session is not False:
            return self._group_only(root, group, name, platform, environ, wait_s, poll_s, sleep, clock)
        cli_ok = self.cli and platform in CLI_PLATFORMS and os.environ.get(ENV_OFF) != "0" and session is not False
        if not cli_ok and (platform not in PLATFORMS or not applies(platform, session)):
            return None
        project = project_key(root, environ)
        # G-0372: a probe of a route of a lock group (cursor, grok) keeps its record and holds the group's one lock
        # G-0382: one record, lock and id for every agent of a helper CLI. The one session serves one turn at a time: a turn that finds
        # it locked waits for the lock (`wait_s`), then is busy. There is never a second session.
        try:
            key = session_name(name, platform, environ)
        except SessionNameError:  # G-0390: per agent mode and a name that cannot be a record: nothing is started for it
            bad = Session(root, name, platform, project, 0, helper_session_id(project, "refused", 0), False, None, None, False)
            bad.fault = True
            return bad
        locked = self._lock(root, "group-" + group if self.cli and group else key, wait_s, poll_s, sleep, clock)
        record = read_record(root, key) if locked else None
        generation = record["generation"] if record and record.get("project") == project else 0
        sid = helper_session_id(project, key, generation)
        if not locked:
            held = Session(root, name, platform, project, generation, sid, False, None, None, False)
            held._key = key
            held.fault = self.fault
            return held
        line, resume = None, False
        if record and record.get("project") == project and record.get("count", 0) > 0:
            if platform in OWN_ID_PLATFORMS:
                # G-0398: the id is the one the CLI made. No id kept (an older record, or a run that printed none) means create.
                kept = record.get("cli_id") if record.get("generation") == generation else None
                if isinstance(kept, str) and _UUID_RE.fullmatch(kept):
                    if platform == "claude-code":
                        where = Path(home) if home is not None else Path(os.environ.get("HOME") or Path.home())
                        if claude_session_exists(kept, where):
                            resume, sid = True, kept
                        else:
                            line = LINE_LOST
                    else:
                        resume, sid = True, kept
            else:
                resume = True
        made = Session(root, name, platform, project, generation, sid, resume, line, record, True)
        made._key = key
        return made

    def _group_only(self, root, group, name, platform, environ, wait_s, poll_s, sleep, clock):
        """G-0345: a route of a lock group (cursor and grok share `agent-host`) takes the group's one lock and no session
        words: it holds no session record, so it adds no flags. A second member of the group is busy while one runs."""
        locked = self._lock(root, "group-" + group, wait_s, poll_s, sleep, clock)
        project = project_key(root, environ)
        sess = Session(root, name, platform, project, 0, helper_session_id(project, name, 0), False, None, None, locked)
        sess.fault = self.fault
        return sess

    def _lock(self, root, name, wait_s, poll_s, sleep, clock) -> bool:
        try:
            _dir(root).mkdir(parents=True, exist_ok=True)
            fd = os.open(str(_dir(root) / (str(name) + ".lock")), os.O_RDWR | os.O_CREAT, 0o666)  # the umask decides, as for every state file
        except OSError:
            self.fault = True  # the lock cannot be taken, so two roles could share the session: the run is not started
            return False
        deadline = clock() + max(0, wait_s)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.fd = fd
                return True
            except OSError:
                if clock() >= deadline:
                    os.close(fd)
                    return False
                sleep(poll_s)

    def __exit__(self, *exc):
        fd, self.fd = self.fd, None
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
        return False


ENV_ROW = "UMWAYI_ROW"  # the goal loop sets it at each helper start: the platforms a busy role may go to, comma separated, in order


def row_from_environ(environ=None) -> list:
    """The row of platform names in `UMWAYI_ROW`, or [] when it is not set or holds nothing usable. Never raises."""
    try:
        text = (os.environ if environ is None else environ).get(ENV_ROW, "")
        return [x for x in (t.strip() for t in str(text).split(",")) if x and len(x) <= 64]
    except Exception:  # noqa: BLE001
        return []


def redirect_names(root, all_agents, agent, now, may_see=None, taken=(), row=None) -> list:
    """The agents a role may go to when the helper `agent` is busy: the next helpers of the row (Claude Code, then the pool, in
    a fixed order; the row is made by the goal loop from the seats module, already without helpers at a usage limit and
    given as `row` or in `UMWAYI_ROW`) that have an agent of the same kind (`writes` alike) in agents.yaml, that the data
    rule allows (`reads_user_text`, asked for every one) and that are not in `taken`. With no row nobody is listed, so the
    role waits and is then skipped. Never raises. This is a busy helper redirect, not a usage limit swap."""
    try:
        helpers = list(row) if row is not None else row_from_environ()
        ask = may_see or (lambda n: reads_user_text(root, n))
        out = []
        for helper in helpers:
            for other in all_agents:
                if (other.platform == helper and other.name != agent.name and other.name not in taken
                        and bool(other.writes) == bool(agent.writes) and other.name not in out and ask(other.name)):
                    out.append(other.name)
                    break
        return out
    except Exception:
        return []
