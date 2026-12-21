"""G-0304 PR 2: three helpers at a time, and a swap when one runs out.

The owner's rule (2026-12-17): three helpers work at once. Claude Code is the constant seat and is never swapped
out. The other two seats are filled from a pool (OpenCode, Muse, and any route the owner accepted after a recorded
probe) and a seat whose helper reaches its limit is given to a fresh one. Any helper may build, guide or test.
Context never lives in one helper: the incoming helper gets the code map slice of the task plus the previous
helper's notes file, and nothing else.

State is one file, `.umwayi/routes.json`: when each helper is used up until, which helper sits in which seat, and
the last 50 switches with the answers of the user and of the project admin. Pure code: no CLI is started here, no
supervisor or driver calls it yet (a later pull request wires it, and that is an owner stop). A file that cannot
be read or has the wrong shape means only Claude Code is usable. No key or notes text is ever written to state.

G-0309: a limit is found by its message first. A non-zero exit with no limit message is recorded as `unknown` and
shown to the owner, and swaps the helper only when it repeats. Every change of the state holds one lock, so two
writers never lose a switch. A task that carries a user's text only seats helpers the data rule allows.
"""
from __future__ import annotations

import contextlib
import json
import re
from pathlib import Path

from umwayi import fsutil
from umwayi import routeplatform
from umwayi import routetable

CONSTANT = "claude-code"
SEATS = 3
BASE_POOL = ("opencode", "muse")  # the fixed order; accepted routes follow in sorted order
STATE_FILE = Path(".umwayi") / "routes.json"
NOTES_DIR = Path(".umwayi") / "handover"
MAX_STATE = 64 * 1024
MAX_SWITCHES = 50
LOCK_FILE = Path(".umwayi") / "routes.lock"
LOCK_WAIT_S = 10
UNKNOWN_SWAP_AT = 2  # an unknown stop swaps the helper on its second one in a row, never the first
MAX_NOTES = 8 * 1024
DEFAULT_RESET_S = 3600  # how long a helper stays out after a limit; the real reset rules are unverified
NAME_RE = re.compile(r"[a-z][a-z0-9-]{1,31}")
GENERIC_LIMITS = tuple(re.compile(p) for p in (r"(?i)rate.?limit", r"(?i)quota", r"(?i)too many requests",
                                                r"\b429\b", r"(?i)usage limit", r"(?i)resource.?exhausted"))
# a key shape is built from pieces, so no literal one sits in this file
_SECRET = re.compile("|".join((r"sk-[A-Za-z0-9]{16,}", r"gh[ps]_[A-Za-z0-9]{8,}", r"github_pat_[A-Za-z0-9]{6,}",
                               r"AKIA[A-Z0-9]{8,}", "-" * 5 + "BEGIN", "GOCSPX" r"-[A-Za-z0-9_-]{6,}")))
ROLES = ("builder", "guide", "tester")

LINE_LIMIT = "Switch: seat %d, helper %s reached its limit, helper %s takes over"
LINE_NONE = "Switch: seat %d, helper %s reached its limit, no fresh helper is left"
LINE_REFUSED_NOTES = "Hand over: the notes file holds a key shaped string or is too large, so no notes were passed."
LINE_NO_NOTES = "Hand over: the previous helper left no notes. The incoming helper starts from the code map alone."
LINE_UNKNOWN = "Unknown stop: seat %d, helper %s ended with code %d and no limit message, so it keeps its seat; a second one in a row swaps it"
LINE_BUSY = "Switch: the routes file is in use by another writer, so nothing was changed; try again"
LINE_MAP_FAILED = "Hand over: the code map could not be built, so no slice was passed and nobody sits in the seat yet."


def _blank() -> dict:
    return {"ok": True, "used_up": {}, "seats": [CONSTANT, None, None], "switches": [], "strikes": {}}


def _bad() -> dict:
    s = _blank()
    s["ok"] = False
    return s


def _valid_name(name) -> bool:
    return isinstance(name, str) and (name == CONSTANT or NAME_RE.fullmatch(name) is not None)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def read_state(root) -> dict:
    """The state of this root. A missing file is the blank state. Anything unreadable or odd is `ok: False`,
    which leaves only Claude Code usable until the file is fixed or removed."""
    path = Path(root) / STATE_FILE
    if not path.exists() and not path.is_symlink():
        return _blank()
    try:
        data = json.loads(fsutil.read_regular(path, MAX_STATE).decode("utf-8"))
    except (OSError, ValueError, fsutil.TooBig):
        return _bad()
    if not isinstance(data, dict) or set(data) - {"used_up", "seats", "switches", "strikes"}:
        return _bad()
    used, seats, sw = data.get("used_up", {}), data.get("seats", [CONSTANT, None, None]), data.get("switches", [])
    strikes = data.get("strikes", {})
    if not isinstance(strikes, dict) or not all(_valid_name(k) and _is_int(v) and 0 < v < 1000 for k, v in strikes.items()):
        return _bad()
    if not isinstance(used, dict) or not all(_valid_name(k) and _is_int(v) for k, v in used.items()):
        return _bad()
    if (not isinstance(seats, list) or len(seats) != SEATS or seats[0] != CONSTANT
            or not all(s is None or _valid_name(s) for s in seats) or len(set(s for s in seats if s)) != len([s for s in seats if s])):
        return _bad()
    if not isinstance(sw, list) or len(sw) > MAX_SWITCHES or not all(_switch_ok(x) for x in sw):
        return _bad()
    return {"ok": True, "used_up": dict(used), "seats": list(seats), "switches": list(sw), "strikes": dict(strikes)}


def _switch_ok(x) -> bool:
    return (isinstance(x, dict) and _is_int(x.get("n")) and _is_int(x.get("seat")) and 1 <= x["seat"] < SEATS
            and _valid_name(x.get("from")) and (x.get("to") is None or _valid_name(x.get("to")))
            and _is_int(x.get("when")) and isinstance(x.get("kind"), str) and isinstance(x.get("answers", []), list))


def write_state(root, state: dict) -> None:
    """Write the state, private (mode 600), atomically. Only names, numbers and fixed words are written."""
    folder = Path(root) / STATE_FILE.parent
    folder.mkdir(parents=True, exist_ok=True)
    out = {"used_up": state["used_up"], "seats": state["seats"], "switches": state["switches"][-MAX_SWITCHES:],
           "strikes": {k: v for k, v in state.get("strikes", {}).items() if v > 0}}
    fsutil.atomic_write(Path(root) / STATE_FILE, (json.dumps(out, indent=1, sort_keys=True) + "\n").encode("utf-8"), 0o600)


class Busy(Exception):
    """The routes lock could not be taken in time."""


@contextlib.contextmanager
def held(root):
    """One writer at a time (G-0309 point 2): an advisory flock on `.umwayi/routes.lock`, held from the read to the
    write of every change, so two processes never lose each other's switch record. The operating system lets go of
    the lock when its holder dies, so there is no stale lock to clear. Raises Busy after LOCK_WAIT_S seconds."""
    try:
        with fsutil.file_lock(Path(root) / LOCK_FILE, LOCK_WAIT_S):
            yield
    except fsutil.TreeLocked:
        raise Busy() from None


def eligible(helper: str, user_text: bool = False, may_see=None) -> bool:
    """May this helper be seated for the task? A task with no user text takes any helper of the pool. A task that
    carries a user's chat or project text (G-0309 point 4) takes only a helper for which `may_see(helper)` is true:
    the data rule `deploy.accountwire.reads_user_text` is passed in as a function, because this package never imports
    `deploy`. With no rule given, or a rule that fails, no helper is eligible (fail closed). Claude Code's own seat is
    not asked: it is not seated here."""
    if not user_text:
        return True
    if not callable(may_see):
        return False
    try:
        return may_see(helper) is True
    except Exception:
        return False


def pool(root) -> tuple:
    """The helpers a seat may take, in the fixed order: the base pool, then the accepted and probed routes. A
    broken route table or state gives only the constant (which is never seated twice, so the pool is empty)."""
    if not routetable.names():
        return ()
    extra = tuple(n for n in routetable.names() if routetable.enabled(root, n) or trial_seat(root, n))
    return tuple(dict.fromkeys(BASE_POOL + extra))


def trial_seat(root, name) -> bool:
    """G-0391 (the owner, 2026-12-21: "accept them all in the shuffle"): a TRIAL route CLI the owner accepted takes a seat with no
    probe record. Its first failure is logged and swaps it out (`seats.builder_failed`). A built CLI still needs its probe."""
    route = routetable.get(name)
    return (route is not None and not route.modal_step and name in routeplatform.TRIAL and routeplatform.has_shape(name)
            and routetable.accepted(root, name))


def is_fresh(state: dict, helper: str, now: int) -> bool:
    return state["ok"] and state["used_up"].get(helper, 0) <= now


def pick_fresh(root, state: dict, now: int, user_text: bool = False, may_see=None):
    """The next helper for a vacant or used up seat: first in pool order that is fresh, not seated and eligible for
    the task (see `eligible`). None if none."""
    if not state["ok"]:
        return None
    seated = set(s for s in state["seats"] if s)
    for h in pool(root):
        if h not in seated and is_fresh(state, h, now) and eligible(h, user_text, may_see):
            return h
    return None


def fill_seats(root, now: int, user_text: bool = False, may_see=None) -> dict:
    """The state with every vacant seat filled and every used up helper replaced, written back. With an unreadable
    state nothing is written and only Claude Code sits (seats 1 and 2 are None). For a task that carries a user's
    text a seated helper the rule refuses is taken out of its seat, so a free or training route never works on it.
    If another writer holds the lock the state is returned unchanged."""
    try:
        with held(root):
            state = read_state(root)
            if not state["ok"]:
                return state
            for i in range(1, SEATS):
                h = state["seats"][i]
                if h is not None and is_fresh(state, h, now) and eligible(h, user_text, may_see):
                    continue
                state["seats"][i] = None
                state["seats"][i] = pick_fresh(root, state, now, user_text, may_see)
            write_state(root, state)
            return state
    except Busy:
        return read_state(root)


def classify(helper: str, code: int, text: str) -> str | None:
    """None when the run was not cut by a limit (exit 0); "known" when a pattern of the route (or a generic one)
    matches; "unknown" for any other non-zero exit (a bad flag, a lost sign in, a crash). The message is read first:
    only a known limit swaps a helper at once (G-0309 point 1); an unknown stop is shown to the owner and swaps the
    helper only when it repeats. Claude Code is never classified: it is never swapped out."""
    if helper == CONSTANT or code == 0:
        return None
    text = text if isinstance(text, str) else ""
    route = routetable.get(helper)
    if route is not None:
        if code in route.limit_exit_codes or any(re.search(p, text) for p in route.limit_patterns):
            return "known"
    if any(p.search(text) for p in GENERIC_LIMITS):
        return "known"
    return "unknown"


def notice(seat: int, old: str, new) -> str:
    return (LINE_LIMIT % (seat, old, new)) if new else (LINE_NONE % (seat, old))


def on_run_end(root, seat: int, code: int, text: str, now: int, reset_s: int = DEFAULT_RESET_S,
               user_text: bool = False, may_see=None, swap_at: int = UNKNOWN_SWAP_AT) -> dict:
    """A helper in `seat` finished a run with `code` and `text`. Returns {"line", "switch"} (and "unknown" for a stop
    with no limit message).
      - exit 0: nothing happens (an earlier unknown stop of that helper is forgotten);
      - a known limit message: the helper is used up until now + reset_s, a fresh eligible helper takes the seat, the
        switch is recorded and its line returned;
      - any other non-zero exit (G-0309 point 1): recorded as an unknown stop and shown to the owner in the line,
        and the helper keeps its seat. A second unknown stop in a row swaps it, recorded with kind `unknown`.
    The text is read for patterns only and never stored. Seat 0 (Claude Code) is never swapped. The whole change
    runs under the routes lock; if it cannot be had the line says so and nothing changes."""
    if not _is_int(seat) or not 1 <= seat < SEATS:
        return {"line": None, "switch": None}
    code = code if _is_int(code) else -1
    try:
        with held(root):
            state = read_state(root)
            if not state["ok"]:
                return {"line": None, "switch": None}
            old = state["seats"][seat]
            kind = classify(old, code, text) if old else None
            if kind is None:
                if old and code == 0 and state["strikes"].pop(old, None) is not None:
                    write_state(root, state)
                return {"line": None, "switch": None}
            if kind == "unknown":
                count = state["strikes"].get(old, 0) + 1
                if count < swap_at:
                    state["strikes"][old] = count
                    write_state(root, state)
                    return {"line": LINE_UNKNOWN % (seat, old, code), "switch": None,
                            "unknown": {"seat": seat, "helper": old, "code": code, "count": count}}
            state["strikes"].pop(old, None)
            state["used_up"][old] = now + max(1, int(reset_s))
            state["seats"][seat] = None
            new = pick_fresh(root, state, now, user_text, may_see)
            state["seats"][seat] = new
            n = 1 + max((s["n"] for s in state["switches"]), default=0)
            rec = {"n": n, "seat": seat, "from": old, "to": new, "when": now, "kind": kind, "answers": []}
            state["switches"] = (state["switches"] + [rec])[-MAX_SWITCHES:]
            write_state(root, state)
            return {"line": notice(seat, old, new), "switch": rec}
    except Busy:
        return {"line": LINE_BUSY, "switch": None}


def answer(root, n: int, by: str, agree: bool, now: int) -> dict:
    """Record that the user or the project admin agrees or disagrees with switch n. `by` is "user" or "admin"; each
    gives one answer per switch, the last one wins. Returns {"ok": bool}. Only the fixed words are stored."""
    if by not in ("user", "admin") or not isinstance(agree, bool) or not _is_int(n):
        return {"ok": False}
    try:
        with held(root):
            state = read_state(root)
            if not state["ok"]:
                return {"ok": False}
            for rec in state["switches"]:
                if rec["n"] == n:
                    rec["answers"] = [a for a in rec["answers"] if a.get("by") != by] + [
                        {"by": by, "agree": agree, "when": int(now)}]
                    write_state(root, state)
                    return {"ok": True}
            return {"ok": False}
    except Busy:
        return {"ok": False}


def scratch_name(task: str, n: int) -> str:
    """The path name (under .umwayi) of a fresh scratch copy for a start-over. The old copy is never deleted."""
    safe = re.sub(r"[^A-Za-z0-9-]", "-", str(task))[:40]
    return str(Path(".umwayi") / "scratch" / ("%s-restart-%d" % (safe, int(n))))


def _has_key(text: str) -> bool:
    """A key shape in the text, also when the key is split over lines or padded with spaces or backslashes (G-0309
    point 5): the text is searched as it is and with every space, line break and backslash taken out."""
    return _SECRET.search(text) is not None or _SECRET.search(re.sub(r"[\s\\]+", "", text)) is not None


def handover_notes(root, task: str, from_helper: str, files, record=None) -> dict:
    """What the incoming helper gets: the previous helper's notes file and the code map slice of the task's files.

    The notes file is `.umwayi/handover/<task>.md`, written by the helper that leaves. It is capped at 8 KiB (exactly
    8 KiB passes, one byte more is refused) and refused whole when it holds a key shaped string. The slice comes from
    the code map (`record`, or a fresh map of the root). Nothing else of the previous helper is carried: not its name
    beyond the line, not its memory.
    Returns {"ok", "line", "notes", "slice", "restart_name"}. `ok` is False when the code map could not be built or
    sliced (G-0309 point 3): the line then says so, the slice is empty and the seat must be left empty (`handover`
    does that). The incoming helper decides to build on the notes or to start over from a clean scratch copy
    (`restart_name`, a fresh path, never a deletion of the old one)."""
    from umwayi import codemap, codeslice
    notes, line = "", LINE_NO_NOTES
    safe = re.sub(r"[^A-Za-z0-9-]", "-", str(task))[:40]
    path = Path(root) / NOTES_DIR / (safe + ".md")
    try:
        if path.exists():
            raw = fsutil.read_regular(path, MAX_NOTES)
            text = raw.decode("utf-8", "replace")
            if _has_key(text):
                line = LINE_REFUSED_NOTES
            else:
                notes, line = text, "Hand over: notes of helper %s for task %s, then the code map. Build on them, or start over in %s." % (
                    from_helper, task, scratch_name(task, 1))
    except (OSError, fsutil.TooBig):
        line = LINE_REFUSED_NOTES
    try:
        rec = record if isinstance(record, dict) else codemap.build(root)
        folders = [f for f in files if isinstance(f, str)]
        text, _left = codeslice.slice_text(rec, folders)
    except Exception:  # a map that cannot be built is a fixed line and an empty seat, never a crash
        return {"ok": False, "line": LINE_MAP_FAILED, "notes": "", "slice": "", "restart_name": scratch_name(task, 1)}
    return {"ok": True, "line": line, "notes": notes, "slice": text, "restart_name": scratch_name(task, 1)}


def handover(root, seat: int, task: str, from_helper: str, files, record=None) -> dict:
    """`handover_notes` for the incoming helper of `seat`. When the code map failed the seat is left empty (written
    under the routes lock) so no helper starts without its slice; the result then has `seat_empty: True`."""
    out = handover_notes(root, task, from_helper, files, record)
    out["seat_empty"] = False
    if not out["ok"] and _is_int(seat) and 1 <= seat < SEATS:
        try:
            with held(root):
                state = read_state(root)
                if state["ok"]:
                    state["seats"][seat] = None
                    write_state(root, state)
                    out["seat_empty"] = True
        except Busy:
            pass
    return out
