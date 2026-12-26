"""G-0655 (C4): what the loops of one run have already said, kept in one small file so a second PROCESS can see it.

The loops of a project are separate processes (build-1, build-2, plan-1 are children of one driver). The change-only memory of
`goalloop` lived in each process, so every loop printed the owner list, the handled list and the halted line in full, and a
string `hash` is salted per process, so a digest could never be compared across processes. As CI log folding keeps one
state for the job and not one per step, this file is the one memory of the run. Its id is the parent process id: the
loops of one driver share it, a new driver run starts clean. Entries older than `KEEP_S` are dropped.

Ids, digests and times only. A file that cannot be read or written is no memory: the caller then uses its own dict (a
test, a project with no goals folder). Reads and writes never raise."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from umwayi import fsutil

FILE = ".said.json"
LOCK = ".said.lock"
KEEP_S = 7200
LOCK_WAIT_S = 3


def digest(items) -> str:
    """A digest that is the same in every process (the built in `hash` is not)."""
    return hashlib.sha256("\n".join(str(i) for i in items).encode("utf-8")).hexdigest()[:20]


ENV_RUN = "UMWAYI_SLICE_ID"


def run_id() -> str:
    """G-0667: the id the driver sets in the environment of its children (the loops and the review lane share it); else the parent pid."""
    word = "".join(c for c in str(os.environ.get(ENV_RUN, ""))[:40] if c.isalnum() or c in "-_.")
    return word or str(os.getppid())


def _folder(root):
    folder = Path(root) / ".umwayi" / "goals"
    return folder if folder.is_dir() and not folder.is_symlink() else None


def _read(path, run):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("run") != run or not isinstance(data.get("memo"), dict):
        return {}
    return data["memo"]


def get(root, key, run=None):
    """The value last put for `key` in this run, or None."""
    folder = _folder(root)
    if folder is None:
        return None
    return _read(folder / FILE, run or run_id()).get(key)


def put(root, key, value, now, run=None) -> bool:
    """Remember `value` (a JSON list whose second item is a time) for `key`. False when the file cannot be written."""
    folder = _folder(root)
    if folder is None:
        return False
    run = run or run_id()
    try:
        with fsutil.file_lock(folder / LOCK, wait_s=LOCK_WAIT_S):
            memo = {k: v for k, v in _read(folder / FILE, run).items()
                    if isinstance(v, list) and len(v) > 1 and isinstance(v[1], (int, float)) and now - v[1] < KEEP_S}
            memo[key] = value
            fsutil.atomic_write(folder / FILE, json.dumps({"run": run, "memo": memo}).encode("utf-8"))
    except Exception:  # noqa: BLE001  a memory that fails is no memory; nothing here may stop a loop
        return False
    return True


def exchange(root, key, decide, now, run=None):
    """G-0671 (B21): read `key`, call `decide(old)` and write what it returns, under ONE lock, so two loops that meet at the same
    second cannot both read the old value (one said "unchanged", the other the full list). As a CI cache key is claimed with one
    atomic write, the first process to arrive claims the print. Returns (True, old) when the file was used, else (False, None);
    the caller then uses its own dict. `decide` returns the new value, or None to write nothing."""
    folder = _folder(root)
    if folder is None:
        return False, None
    run = run or run_id()
    try:
        with fsutil.file_lock(folder / LOCK, wait_s=LOCK_WAIT_S):
            memo = {k: v for k, v in _read(folder / FILE, run).items()
                    if isinstance(v, list) and len(v) > 1 and isinstance(v[1], (int, float)) and now - v[1] < KEEP_S}
            old = memo.get(key)
            new = decide(old)
            if new is not None:
                memo[key] = list(new)
                fsutil.atomic_write(folder / FILE, json.dumps({"run": run, "memo": memo}).encode("utf-8"))
    except Exception:  # noqa: BLE001  a memory that fails is no memory
        return False, None
    return True, old


REPEAT_AFTER_S = 1800  # G-0686e: a line that stays the same is said again after this long, with the count of the lines left out
_LOCAL: dict = {}  # (root, run, key) -> [digest, last time, left out, said at]: the memory of a process when the file cannot be used


def gate(root, key, text, now, run=None, again_s=REPEAT_AFTER_S):
    """G-0686e (e2e34: `Order: goal X waits for goal Y` nine times, the budget line at every start): the line to print for `key`, or None.
    The first line and a line whose words changed are printed. The same words again are left out and counted; after `again_s` seconds the
    line is printed again with ` (the same line was left out N times)`. The check and the write happen under one lock (`exchange`), so two
    loops that meet at the same second do not both print. A root with no memory file keeps the count in this process. Never raises."""
    d = digest([text])
    got = {}

    def decide(old):
        same = isinstance(old, list) and len(old) == 4 and old[0] == d
        if same and now - old[3] < again_s:
            got["text"] = None
            return [d, now, int(old[2]) + 1, old[3]]
        got["text"] = text + (f" (the same line was left out {int(old[2])} times)" if same and old[2] else "")
        return [d, now, 0, now]

    try:
        used, _old = exchange(root, key, decide, now, run)
    except Exception:  # noqa: BLE001
        used = False
    if used:
        return got.get("text", text)
    slot = (str(root), run or run_id(), key)
    got.clear()
    new = decide(_LOCAL.get(slot))
    _LOCAL[slot] = new
    return got.get("text", text)


def once(root, key, text, now, environ=None):
    """G-0686e: `gate` inside a driver slice (`UMWAYI_SLICE_ID` is set), else `text` as it is, so a plain run keeps its bytes. Never raises."""
    try:
        if not (environ if environ is not None else os.environ).get(ENV_RUN):
            return text
        return gate(root, key, text, now)
    except Exception:  # noqa: BLE001
        return text


def drop(root, key, now, run=None) -> None:
    """Forget `key` (the block it names is empty now, so the next one is said in full)."""
    if get(root, key, run) is not None:
        put(root, key, [None, 0], now, run)
