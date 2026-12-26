"""G-0631: the panel's backup of what it changes (the owner in chat, 2026-12-25: in shadow mode there is no never list for the panel).

Before the panel applies a change that the never list used to hold back, it saves the original here, under
`<root>/.umwayi/panel-backups/YYYY-MM-DD/ID/`: `manifest.json` and `old/<relative path>`. One command puts it back
(`python3 -m umwayi panel revert ID`). A folder older than 30 days is deleted by `purge`, once per slice.
Pure functions: the clock and the root are given. No network, no subprocess.

Copied from proven systems: a revert commit names what it undoes (GitHub), a bounded revision history and a one command undo
(Kubernetes `rollout undo`, `revisionHistoryLimit`), a retention period with automatic deletion (database backups), a backup
file written before the state is changed (Terraform `.tfstate.backup`). A manifest with an id, one revert command, a sweep on
a schedule, and no change when the backup cannot be written (fail closed).

A secret file is never copied: the manifest holds its hash only, and its revert says `restore by hand`.
A revert restores bytes only when the file still holds what the change left (its hash after); else it refuses and says why.
"""
import hashlib
import json
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

FOLDER = ".umwayi/panel-backups"
KEEP_DAYS = 30
KINDS = ("file", "plan", "pr", "task")
_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}(-\d{1,3})?")
_SECRET = re.compile(r"(?i)(^|/)(\.env(\..*)?|.*\.pem|.*secret.*|.*token.*|.*credential.*)$")
HAND = "restore by hand"


class BackupError(Exception):
    """The backup could not be written or used. One plain line."""


READ_TRIES = 4  # G-0694e (S2-05, S1-10): a read that finds the main goal unreadable or empty (the file is being written) is tried again
READ_PAUSE_S = 0.05
_pause = time.sleep


def shadow_on(root) -> bool:
    """True when the root's main goal names `Shadow mode` as the current module (the owner's own shape, the same place the plan lane reads).
    G-0694e (e2e35: two asks that the log promised 6 h more were denied 23 min later, in one pass): the main goal is a personal file that a sync or
    an edit rewrites, and one read that met it half written said `not shadow`, which gave the panel no grace and denied every expired ask at once.
    An unreadable or empty file is read again a few times, as a reader of a file that is being replaced does, before it counts as `not shadow`.
    A missing file is `not shadow` at once (a project with no main goal)."""
    for n in range(READ_TRIES):
        try:
            text = Path(root, "main-goal.md").read_text(encoding="utf-8")
        except FileNotFoundError:
            return False
        except (OSError, UnicodeDecodeError):
            text = ""
        if text.strip() or n + 1 == READ_TRIES:
            break
        _pause(READ_PAUSE_S)
    return _shadow_text(text.splitlines())


def _shadow_text(lines) -> bool:
    for i, line in enumerate(lines):
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line, re.IGNORECASE) is None:
            continue
        for later in lines[i + 1:]:
            if re.match(r"\s*#{1,6}(\s|$)", later):
                return False
            name = later.strip().strip("`\"'")
            if name:
                return name.lower() == "shadow mode"
        return False
    return False


def is_secret(rel: str) -> bool:
    return _SECRET.search(rel) is not None


def _sha(data) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _plain(rel) -> str:
    if (not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or len(rel) > 400
            or any(p in ("", ".", "..") for p in rel.split("/"))):
        raise BackupError("a path is not a plain relative path")
    return rel


def read_old(root, rels) -> dict:
    """The current bytes of each relative path under root (None when the file is not there). Fails closed on an unreadable one."""
    out = {}
    for rel in rels:
        p = Path(root) / _plain(rel)
        try:
            out[rel] = p.read_bytes() if p.is_file() else None
        except OSError as e:
            raise BackupError(f"{rel} could not be read ({type(e).__name__})") from None
    return out


def _base(root) -> Path:
    return Path(root) / FOLDER


def revert_text(bid: str) -> str:
    return f"python3 -m umwayi panel revert {bid}"


def backup(root, kind: str, ref: str, files: dict, who: str, why: str, now: datetime) -> str:
    """Write the backup and return its id. `files` maps a relative path to its current bytes (None: the file does not exist yet).
    A plan, a pull request or a task is recorded with `ref` (and the file list, even when the panel edits no file itself).
    Raises BackupError when anything could not be written: the caller then does NOT apply the change."""
    if kind not in KINDS:
        raise BackupError("the kind of the backup is not known")
    if not isinstance(now, datetime):
        raise BackupError("the time of the backup is not known")
    stamp = now.strftime("%Y%m%d-%H%M%S")
    key = hashlib.sha256(f"{kind}|{ref}|{who}|{stamp}".encode()).hexdigest()[:8]
    day = _base(root) / now.strftime("%Y-%m-%d")
    try:
        entries = {}
        for rel, data in files.items():
            _plain(rel)
            entries[rel] = {"old_sha256": _sha(data), "after_sha256": None, "kept": False}
        bid, n = f"{stamp}-{key}", 0
        while (day / bid).exists():
            n += 1
            bid = f"{stamp}-{key}-{n}"
        folder = day / bid
        for rel, data in files.items():
            if data is None or is_secret(rel):
                continue  # a missing file has no bytes; a secret is never copied: the hash is all that is kept
            dest = folder / "old" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            entries[rel]["kept"] = True
        manifest = {"id": bid, "time": now.strftime("%Y-%m-%dT%H:%M:%S"), "who": str(who)[:200], "why": str(why)[:300], "kind": kind,
                    "ref": str(ref)[:200], "files": entries, "revert": revert_text(bid), "sealed": False}
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    except (OSError, TypeError, ValueError) as e:
        raise BackupError(f"the backup could not be written ({type(e).__name__})") from None
    return bid


def _find(root, bid: str):
    if not isinstance(bid, str) or _ID.fullmatch(bid) is None:
        raise BackupError("the backup id is not valid")
    for day in sorted(_base(root).glob("*")):
        if (day / bid / "manifest.json").is_file():
            return day / bid
    raise BackupError(f"no backup {bid}")


def _manifest(folder: Path) -> dict:
    try:
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BackupError(f"the manifest could not be read ({type(e).__name__})") from None


def seal(root, bid: str, after: dict) -> None:
    """Record what each file holds after the change (`after`: relative path to bytes, None when the file is gone). A revert needs it."""
    folder = _find(root, bid)
    m = _manifest(folder)
    for rel, data in after.items():
        if rel in m["files"]:
            m["files"][rel]["after_sha256"] = _sha(data)
    m["sealed"] = True
    try:
        (folder / "manifest.json").write_text(json.dumps(m, indent=1, sort_keys=True), encoding="utf-8")
    except OSError as e:
        raise BackupError(f"the manifest could not be written ({type(e).__name__})") from None


def seal_changed(root) -> list:
    """Seal every unsealed backup whose files now differ from the old bytes (the change was applied and pulled), with the bytes that
    stand now. A backup with no file is sealed at once (nothing to put back). One that still holds the old bytes stays open: its
    change has not landed yet. Copied from Terraform, which records the state after an apply, not before it. Returns the sealed ids.
    Never raises: a manifest that cannot be read or written is skipped and tried again at the next pull."""
    done = []
    for day in sorted(_base(root).glob("*")):
        for folder in sorted(p for p in day.glob("*") if (p / "manifest.json").is_file()):
            try:
                m = _manifest(folder)
                if m.get("sealed"):
                    continue
                files = m.get("files", {})
                now = read_old(root, list(files))
                if files and all(_sha(now[r]) == e["old_sha256"] for r, e in files.items()):
                    continue
                seal(root, m["id"], now)
                done.append(m["id"])
            except (BackupError, KeyError, TypeError):
                continue
    return done


def revert(root, bid: str) -> list:
    """Put the old bytes back. Refuses (BackupError, with the why) when the change was not sealed, when a file changed again after the
    change, or when a file was never copied (a secret): then it says `restore by hand`. Checks every file first, so it changes all or none."""
    folder = _find(root, bid)
    m = _manifest(folder)
    if not m.get("sealed"):
        raise BackupError(f"backup {bid} holds no record of the state after the change, so a revert would be a guess: {HAND} from {folder.name}/old")
    plan = []
    for rel, e in sorted(m["files"].items()):
        target = Path(root) / _plain(rel)
        if is_secret(rel):
            raise BackupError(f"{rel} is a secret and was never copied: {HAND}")
        now_sha = _sha(target.read_bytes()) if target.is_file() else None
        if now_sha != e["after_sha256"]:
            raise BackupError(f"{rel} was changed again after the change, so it is not put back: {HAND} from {folder.name}/old")
        if e["old_sha256"] is not None and not e.get("kept"):
            raise BackupError(f"{rel} holds no copy: {HAND}")
        plan.append((target, e))
    done = []
    for target, e in plan:
        if e["old_sha256"] is None:
            if target.exists():
                target.unlink()
        else:
            old = (folder / "old" / target.relative_to(root)).read_bytes()
            if _sha(old) != e["old_sha256"]:
                raise BackupError(f"the copy of {target.name} does not match its hash: {HAND}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(old)
        done.append(str(target.relative_to(root)))
    return done


def listing(root) -> list:
    """One dict per backup (id, time, kind, who, why, ref, files, sealed, revert), oldest first."""
    out = []
    for day in sorted(_base(root).glob("*")):
        for folder in sorted(p for p in day.glob("*") if (p / "manifest.json").is_file()):
            try:
                m = _manifest(folder)
            except BackupError:
                continue
            out.append({k: m.get(k) for k in ("id", "time", "kind", "who", "why", "ref", "sealed", "revert")} | {"files": len(m.get("files", {}))})
    return out


def purge(root, now: datetime, days: int = KEEP_DAYS) -> int:
    """Delete the day folders under the backup folder that are older than `days` days; return how many backups went. Only that folder."""
    base = _base(root)
    if not base.is_dir():
        return 0
    cut = (now - timedelta(days=days)).date()
    count = 0
    for day in sorted(base.glob("*")):
        try:
            when = datetime.strptime(day.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if when < cut and day.is_dir() and not day.is_symlink():
            count += sum(1 for p in day.iterdir() if p.is_dir())
            shutil.rmtree(day, ignore_errors=True)
    return count
