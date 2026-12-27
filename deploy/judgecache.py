"""G-0640 (R8, e2e29 `G-M0114: 13 asks, 5 rejects of u-opencode scope`): a judge is not asked the same question twice in one slice.

Method copied from the Kubernetes API server and its admission controllers: a request is identified by what it carries (a hash of the
object and its resourceVersion), and a controller that already decided on that exact version does not decide again (level triggered
reconcile with a cache of the last observed state). Here the identity of an ask is the judge, the subject, the question, the plan
text and the fixed notes of the ask. A plan that changed has another hash, so it is asked again. A verdict stays in the cache for the
slice only: `.umwayi/judge-cache.json` (0600) holds the slice stamp of `deploy/judgeslice.py`, so a new slice starts it again.
The file keeps hashes, verdict words, the codes and the judge's one short sentence (as the private note of `deploy/judgeprime.py`
does); it is never printed. It also holds the lines said once per slice (what a judge was given) and the runs per subject.
Nothing here starts a program or reads the network."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

from deploy import judgeslice
from umwayi import fsutil, panel
from umwayi.errors import UmwayiError

FILE = ".umwayi/judge-cache.json"
MAX_VERDICTS = 300
MAX_SAID = 200
MAX_SUBJECTS = 200
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_LOCK = threading.RLock()  # G-0696b (S3-19): the asks of one pass are voted at the same time (`deploy/votepool.py`); read, change and write is one step
_REUSED = [0]  # answers taken from the cache by this program; read by `deploy/judgelog.py` and by the recheck loop


def key(agent, subject, question, data, note="", others=(), scope_note="") -> str:
    """The identity of one ask: the judge and everything the ask carries that is about the plan or the answer. Not part of it: the
    open goals block and the failure facts (they drift while the plan stays the same) and the nonce (it is new for every ask)."""
    body = "\x1f".join([str(agent), str(subject), str(question), (data if isinstance(data, str) else "\x1e".join(str(d) for d in (data or ()))), str(note or ""),
                        ",".join(str(o) for o in (others or ())), str(scope_note or "")])
    return hashlib.sha256(body.encode("utf-8", "replace")).hexdigest()[:32]


def plan_key(agent, subject, question, data) -> str:
    """G-0674a (F4, B8): the identity of the input alone: the judge, the subject, the question and the plan text, without the notes of a
    recheck. An accept stored under it is the judge's verdict on that plan and not on a note."""
    return "p:" + key(agent, subject, question, data)


def get_accept(root, k):
    """G-0674a: the accept (never a reject) a judge gave in this slice to this exact input (`plan_key`), or None. Counts one reuse. A reject, a
    silent judge and an unclear one are asked again: only a verdict that cannot change is kept (as a merge queue keeps a passed check for the
    same head commit)."""
    with _LOCK:  # G-0697b: the save and the restore of the count are one step (the lock is re-entrant, as `get` takes it too)
        before = _REUSED[0]
        got = get(root, k)
        _REUSED[0] = before  # the recheck loop counts replays of the same input; a note-only change is not one (G-0441)
        return got if got is not None and got.verdict == panel.ACCEPT else None


def _read(root) -> dict:
    stamp = ""
    try:
        stamp = judgeslice._read(root)["slice"]
        data = json.loads(fsutil.read_regular(Path(root) / FILE, 1024 * 1024).decode("utf-8"))
        if not isinstance(data, dict) or data.get("slice") != stamp:
            raise ValueError("another slice")
        return {"slice": stamp, "verdicts": dict(data.get("verdicts") or {}), "said": list(data.get("said") or []),
                "runs": dict(data.get("runs") or {})}
    except Exception:  # noqa: BLE001  no readable file is an empty cache
        return {"slice": stamp, "verdicts": {}, "said": [], "runs": {}}


def _write(root, rec) -> bool:
    try:
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        rec = dict(rec, verdicts=dict(list(rec["verdicts"].items())[-MAX_VERDICTS:]), said=rec["said"][-MAX_SAID:],
                   runs=dict(list(rec["runs"].items())[-MAX_SUBJECTS:]))
        fsutil.atomic_write(path, (json.dumps(rec, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError, TypeError):
        return False


def _usable(root) -> bool:
    return isinstance(root, (str, bytes)) or hasattr(root, "__fspath__")


def get(root, k):
    """The verdict an earlier ask of this slice got for this exact input, as a `panel.Verdict`, or None. Counts one reuse."""
    if not _usable(root):
        return None
    got = _read(root)["verdicts"].get(k)
    try:
        if isinstance(got, list) and len(got) == 3 and got[0] in (panel.ACCEPT, panel.REJECT):
            codes = tuple(c for c in got[1] if c in panel.CODES)
            with _LOCK:  # G-0697b
                _REUSED[0] += 1
            return panel.Verdict(got[0], codes, str(got[2])[:300])
    except (TypeError, ValueError):
        pass
    return None


def peek(root, k):
    """G-0677t: the verdict stored under `k` as a `panel.Verdict`, or None. Counts no reuse (the log reads it before a changed verdict
    replaces it)."""
    with _LOCK:  # G-0697b: as `get_accept`
        before = _REUSED[0]
        got = get(root, k)
        _REUSED[0] = before
        return got


def changed_line(agent, subject, before, after) -> str:
    """G-0677t (RA4, e2e32 `reject, docs_missing` then `accept, ok` on one plan): the one fixed line for a judge that gave another verdict on
    the same plan after a recheck (the recheck note is part of the key, so it is a new ask by design, as a merge queue runs the checks again
    when the queue entry changes). It names the verdict that counts: the latest one. Empty when nothing changed."""
    if before is None or after is None or (before.verdict, before.codes) == (after.verdict, after.codes):
        return ""
    words = lambda v: v.verdict + (" " + ", ".join(v.codes) if v.codes else "")  # noqa: E731
    return (f"Panel: judge {agent} changed its verdict on {subject} after the recheck, from {words(before)} to {words(after)}; "
            f"the {after.verdict} counts, the earlier answer does not.")


def put(root, k, verdict) -> bool:
    """Keep a real verdict (an accept or a reject the judge gave in the strict shape) for the rest of the slice."""
    if not _usable(root) or not isinstance(verdict, panel.Verdict) or verdict.verdict not in (panel.ACCEPT, panel.REJECT):
        return False
    with _LOCK:
        rec = _read(root)
        rec["verdicts"][k] = [verdict.verdict, list(verdict.codes), str(verdict.line or "")[:300]]
        return _write(root, rec)


def reused() -> int:
    """How many answers this program took from the cache so far."""
    return _REUSED[0]


_ASKED = [0]  # G-0716q (E42-52): judge asks this program really started (a replay from the cache is not one)
_REPLAYED = [0]  # G-0716q: asks answered from a stored verdict by any path (the exact key, the accepted plan key, the cap of asks on one input)


def note_asked() -> None:
    """G-0716q: one judge ask was really started."""
    with _LOCK:
        _ASKED[0] += 1


def note_replayed() -> None:
    """G-0716q: one ask was answered from a stored verdict. `reused()` counts only the exact key hits."""
    with _LOCK:
        _REPLAYED[0] += 1


_KEPT = [0]  # Q-1769/E44-34: asks that came back silent, so the judge's earlier verdict on the same input was kept


def note_kept() -> None:
    """E44-34: one really started ask was silent and the earlier verdict stands (no new fact came in)."""
    with _LOCK:
        _KEPT[0] += 1


def kept() -> int:
    return _KEPT[0]


def replayed() -> int:
    return _REPLAYED[0]


def asked() -> int:
    """How many judge asks this program started so far."""
    return _ASKED[0]


def take_asked(since=0) -> int:
    """The judge asks started after the count `since` (a value `asked()` gave earlier)."""
    return _ASKED[0] - since


def take_reused(since=0) -> int:
    """The reuses after the count `since` (a value `reused()` gave earlier)."""
    return _REUSED[0] - since


def first_said(root, agent, line) -> bool:
    """True the first time this slice that `line` is said for `agent`, and records it (G-0640 d: `has context yes, code map yes` once per
    slice per judge; a changed line is a new fact and is said). With a root that cannot be used: True (always said)."""
    if not _usable(root) or not isinstance(agent, str) or not _NAME.fullmatch(agent):
        return True
    with _LOCK:
        rec = _read(root)
        mark = agent + " " + hashlib.sha256(str(line).encode("utf-8", "replace")).hexdigest()[:12]
        if mark in rec["said"]:
            return False
        rec["said"].append(mark)
        _write(root, rec)
        return True


def add_runs(root, subject, n) -> int:
    """Add `n` judge runs to the slice count of `subject` and return the total (G-0640 f). A root that cannot be used gives `n`."""
    if not _usable(root) or not isinstance(subject, str) or not subject:
        return n
    with _LOCK:
        rec = _read(root)
        total = int(rec["runs"].get(subject[:120], 0)) + n
        rec["runs"][subject[:120]] = total
        _write(root, rec)
        return total
