"""Muse try 7, grow tools: save the asks, start fresh, notice a root behind main.

Three small tools the real passes needed on the real root. Saving the
asks keeps every helper prompt and reply of a pass, so each accept or
deny of the panel can be checked later. Starting fresh backs the tree
and grow state up and resets them to the root node. The behind check
reads whether the root is behind its local origin/main ref before a
pass runs.

Pure helpers here, plus the recorder that writes the files. The
command wiring lives in new functions of deploy/maingoal.py. Standard
library and the sibling record modules only.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

_GIT_FLAGS = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C")


def _git_run(base: str, *words) -> tuple:
    """One local git call through the goal git spawn helper: (code, output bytes).
    GitError when git cannot be started or does not answer in time."""
    from umwayi import goalgit as _git
    return _git._spawn([*_GIT_FLAGS, base, *words])

MAX_SAVE_ASKS = 200  # asks of one pass kept in the save folder
MAX_SAVE_FILE = 200 * 1024  # bytes of one saved prompt or reply file
BACKUP_KEEP = 10  # backup stamps kept under .umwayi/backup
STATE_DIR = ".umwayi"
BACKUP_DIR = "backup"

SAVE_REFUSAL_PRIVATE = ("Main goal: --save-asks is refused: prompts of a root that "
                        "is not public may hold private code.")
FRESH_REFUSAL_BUSY = ("Main goal: --fresh is refused: the tree has leaves that "
                      "are queued or running.")
BUSY_STATES = ("queued", "running")


def _root_public(base, today) -> bool:
    """True when the owner marked the root public. Any doubt reads as not public."""
    try:
        from umwayi import units as _units
        return _units.load(Path(base), today).public is True
    except Exception:  # noqa: BLE001 any doubt reads as not public
        return False


def _excerpt_allowance(base):
    """The project excerpts key: False, True, a list of names, or None. Any doubt reads as absent."""
    try:
        from umwayi import anyproject
        return anyproject.excerpts(base)
    except Exception:  # noqa: BLE001 any doubt reads as absent
        return None


def save_asks_allowed(base, today) -> tuple:
    """(allowed, line) for --save-asks on this root. Allowed when the root is public
    or the project key excerpts is True. Fail closed: any doubt about either refuses
    with the fixed line."""
    try:
        public = _root_public(base, today)
    except Exception:  # noqa: BLE001 any doubt refuses
        public = False
    try:
        allow = _excerpt_allowance(base)
    except Exception:  # noqa: BLE001 any doubt refuses
        allow = None
    if public is True or allow is True:
        return True, None
    return False, SAVE_REFUSAL_PRIVATE


def _is_inside(path: Path, folder: Path) -> bool:
    """True when path is folder or under it."""
    try:
        path.relative_to(folder)
        return True
    except ValueError:
        return False


def check_save_dir(root, dirname) -> str | None:
    """The refusal line for this save folder, or None when it may be used.

    Refused when it is inside a .git folder, when it is under the root and git
    does not ignore it (a failing git call refuses too, so nothing tracked is
    ever written), or when it already holds entries. Missing folders pass: the
    recorder creates them."""
    base = Path(root).resolve()
    try:
        dest = Path(dirname).resolve() if Path(dirname).is_absolute() else (base / dirname).resolve()
    except Exception:  # noqa: BLE001 an unresolvable folder is refused
        return "Main goal: --save-asks is refused: DIR could not be resolved."
    if ".git" in dest.parts or _is_inside(dest, base / ".git"):
        return "Main goal: --save-asks is refused: DIR is inside .git."
    if _is_inside(dest, base) and dest != base:
        try:
            ignored = _git_run(str(base), "check-ignore", "-q", str(dest))[0] == 0
        except Exception:  # noqa: BLE001 a git call that cannot run refuses
            ignored = False
        if not ignored:
            return ("Main goal: --save-asks is refused: DIR is inside the "
                    "repository tracked files.")
    elif dest == base:
        return ("Main goal: --save-asks is refused: DIR is inside the "
                "repository tracked files.")
    try:
        if dest.exists():
            if not dest.is_dir():
                return "Main goal: --save-asks is refused: DIR is not a folder."
            if any(dest.iterdir()):
                return "Main goal: --save-asks is refused: DIR already holds files."
    except OSError:
        return "Main goal: --save-asks is refused: DIR could not be read."
    return None


FINALIZE_LINE = "Main goal: the index of the saved asks could not be written. The asks already saved stay in the folder."


def finalize_report(sink, out=print) -> None:
    """Finalize the sink and say so with one fixed line when the index could not be written, never silently."""
    try:
        sink.finalize()
    except Exception:  # noqa: BLE001 a failing sink never stops the pass, but it is not silent
        out(FINALIZE_LINE)
        return
    if getattr(sink, "failed", False):
        out(FINALIZE_LINE)


def _write_private(path: Path, data: bytes) -> None:
    """Write a file with mode 600: saved asks can hold project code and, on a bad day, a pasted secret."""
    try:
        path.unlink()  # a file we made before may be wider than 600: make it new, so the mode below is the mode
    except FileNotFoundError:
        pass
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # a umask only removes bits
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def _make_private_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)  # a new folder is 700; an existing one is left as it is


class SaveAsks:
    """The asks of one pass, written as numbered files plus an index.

    record(role, agent, prompt, reply) writes askN-prompt.txt and
    askN-reply.txt with the prompt byte for byte (no header comment)
    and returns N, or None past the ask cap. finalize() writes asks.json
    with N, role, agent, when, prompt chars and reply chars per ask."""

    def __init__(self, folder, when: str):
        self.folder = Path(folder)
        self.when = when
        self.entries = []
        self.failed = False
        try:
            _make_private_folder(self.folder)
        except OSError:
            self.failed = True

    def record(self, role, agent, prompt, reply) -> int | None:
        n = len(self.entries) + 1
        if n > MAX_SAVE_ASKS:
            return None
        prompt = prompt if isinstance(prompt, str) else ""
        reply = reply if isinstance(reply, str) else ""
        try:
            _make_private_folder(self.folder)
            _write_private(self.folder / ("ask%d-prompt.txt" % n), prompt.encode("utf-8")[:MAX_SAVE_FILE])
            _write_private(self.folder / ("ask%d-reply.txt" % n), reply.encode("utf-8")[:MAX_SAVE_FILE])
        except OSError:
            self.failed = True
            return None
        self.entries.append({"n": n, "role": role, "agent": agent, "when": self.when,
                             "prompt_chars": len(prompt), "reply_chars": len(reply)})
        return n

    def finalize(self) -> Path:
        path = self.folder / "asks.json"
        try:
            _make_private_folder(self.folder)
            _write_private(path, (json.dumps({"asks": self.entries}, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        except OSError:
            self.failed = True
        return path


def make_recording_ask(guide, judges, run, sink):
    """An ask(role, prompt) like treegrow.make_ask that also saves each ask.

    Guide roles go to the guide and judge roles alternate between the two
    judges, the same mapping the real pass uses. Every call is saved with
    its role, agent, prompt and reply, even a call whose helper raises."""
    names = list(judges)
    state = {"n": 0}

    def _ask(role, prompt):
        if role == "judge":
            agent = names[state["n"] % 2]
            state["n"] += 1
        else:
            agent = guide
        try:
            reply = run(agent, prompt)
        except Exception:
            sink.record(role, agent, prompt, "")
            raise
        sink.record(role, agent, prompt, reply if isinstance(reply, str) else "")
        return reply

    return _ask


def run_pass_recorded(root, guide, judges, max_asks=32, run=None, now=None,
                       proven_all=False, sink=None, when="", collect=None) -> dict:
    """The real grow pass with each ask saved. The same contract as
    treegrow.run_pass: a bad name set raises ValueError with the fixed
    refusal line. run(agent, prompt) is the helper path."""
    from umwayi import goalgrow, treegrow
    if not treegrow.distinct(guide, judges):
        raise ValueError(treegrow.REFUSAL)
    if not isinstance(max_asks, int) or isinstance(max_asks, bool) or max_asks < 1:
        raise ValueError("refused: the bound on asks is not usable.")
    base = Path(root)
    day = now
    if not isinstance(day, str) or not day:
        from datetime import date as _date
        day = _date.today().isoformat()
    ask = make_recording_ask(guide, list(judges), run, sink)
    try:
        return goalgrow.grow(base, ask, day, max_asks=max_asks,
                             judges=tuple(judges), proven_all=proven_all,
                             guide=guide, collect=collect)
    finally:
        finalize_report(sink)


def tree_busy_ids(record) -> list:
    """The ids of nodes whose state is queued or running, in record order."""
    busy = []
    try:
        nodes = record.get("nodes", []) if isinstance(record, dict) else []
    except Exception:  # noqa: BLE001 any doubt reads as no list
        return []
    for item in nodes or []:
        try:
            if isinstance(item, dict) and item.get("state") in BUSY_STATES:
                busy.append(item.get("id"))
        except Exception:  # noqa: BLE001 a node that cannot be read is skipped here
            continue
    return busy


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _prune_backups(backup: Path) -> None:
    """Keep the newest BACKUP_KEEP backup stamps, delete the older files."""
    try:
        files = [p for p in backup.iterdir() if p.is_file()]
    except OSError:
        return
    stamps = set()
    for path in files:
        name = path.name
        for tail in ("-goal-grow.json", "-goal-tree.json"):
            if name.endswith(tail):
                stamps.add(name[: -len(tail)])
    for stamp in sorted(stamps)[: -BACKUP_KEEP] if len(stamps) > BACKUP_KEEP else ():
        for tail in ("-goal-grow.json", "-goal-tree.json"):
            try:
                (backup / (stamp + tail)).unlink(missing_ok=True)
            except OSError:
                pass


def fresh_backup_and_reset(base, today, stamp=None) -> tuple:
    """Back the tree and grow state up, then reset the three things.

    Copies .umwayi/goal-grow.json and .umwayi/goal-tree.json to
    .umwayi/backup/<UTC stamp>-goal-grow.json and -goal-tree.json (missing
    files are skipped), keeps at most BACKUP_KEEP stamps, then clears the
    asked keys and the asked-today counter and resets the tree to its root
    node only. calls_today is never cleared. Returns (backup folder line,
    None), or (None, refusal line) when a node is queued or running, or
    (None, error line) when the tree cannot be read."""
    from umwayi import goaltree
    root = Path(base)
    try:
        record = goaltree.read(root)
    except Exception:  # noqa: BLE001 fail closed on an unreadable tree
        return None, FRESH_REFUSAL_BUSY
    if record is not None and tree_busy_ids(record):
        return None, FRESH_REFUSAL_BUSY
    backup = root / STATE_DIR / BACKUP_DIR
    try:
        backup.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return None, "Main goal: --fresh is refused: the backup folder could not be made (%s)." % type(error).__name__
    mark = stamp or _utc_stamp()
    try:
        for name in ("goal-grow.json", "goal-tree.json"):
            src = root / STATE_DIR / name
            if src.is_file() and not src.is_symlink():
                data = src.read_bytes()
                (backup / ("%s-%s" % (mark, name))).write_bytes(data)
                if (backup / ("%s-%s" % (mark, name))).read_bytes() != data:  # G-0684c: read back before anything is cleared
                    return None, "Main goal: --fresh is refused: the backup does not match (%s)." % name
    except OSError as error:
        return None, "Main goal: --fresh is refused: the backup could not be written (%s)." % type(error).__name__
    _prune_backups(backup)
    try:
        state_path = root / STATE_DIR / "goal-grow.json"
        state = {}
        if state_path.is_file() and not state_path.is_symlink():
            try:
                parsed = json.loads(state_path.read_bytes().decode("utf-8"))
                state = parsed if isinstance(parsed, dict) else {}
            except (ValueError, UnicodeDecodeError, OSError):
                state = {}
        state["asked_keys"] = []
        state["asked_today"] = 0
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_bytes((json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    except OSError as error:
        return None, "Main goal: --fresh is refused: the grow state could not be reset (%s)." % type(error).__name__
    if record is not None:
        try:
            roots = [item for item in record.get("nodes", []) if isinstance(item, dict) and item.get("parent") is None]
            record["nodes"] = roots
            goaltree.write(root, record)
        except Exception as error:  # noqa: BLE001 a tree that cannot be reset is refused
            return None, "Main goal: --fresh is refused: the tree could not be reset (%s)." % type(error).__name__
    return str(backup / mark), None


def behind_count(root) -> int | None:
    """How many commits HEAD is behind the local origin/main ref, or None.

    None reads as not behind: the root is not a git checkout, has no
    origin/main ref, the count is zero, or a git call fails. Local refs
    only: no network, no fetch. A root that cannot say it is behind
    still runs."""
    try:
        base = str(root)
        if _git_run(base, "rev-parse", "--verify", "--quiet", "origin/main")[0] != 0:
            return None
        code, raw = _git_run(base, "rev-list", "--count", "HEAD..origin/main")
        if code != 0:
            return None
        count = int(raw.decode("utf-8", "replace").strip())
        return count if count > 0 else None
    except Exception:  # noqa: BLE001 a git call that cannot run reads as not behind
        return None


BEHIND_UNKNOWN_LINE = ("Main goal: could not tell whether this root is behind origin/main (not a git checkout, "
                       "no origin/main ref, or a failing git call). The pass runs anyway.")


def behind_known(root) -> bool:
    """True when the root can say whether it is behind: a git checkout with an origin/main ref and a working count.
    False reads as unknown. The pass still runs when it is unknown (a project with no remote is a normal project),
    but the unknown line is printed so nobody takes silence for a clean answer."""
    try:
        base = str(root)
        if _git_run(base, "rev-parse", "--verify", "--quiet", "origin/main")[0] != 0:
            return False
        return _git_run(base, "rev-list", "--count", "HEAD..origin/main")[0] == 0
    except Exception:  # noqa: BLE001 a git call that cannot run reads as unknown
        return False


def behind_line(count: int) -> str:
    """The fixed behind line for this count."""
    return ("Main goal: this root is %d commit(s) behind origin/main. "
            "Update it first: git pull --ff-only origin main" % count)
