"""G-0304 part 3: the one place where a run asks the switch for a helper and tells it how the run ended.

`routeswitch.py` holds the rules and the state (`.umwayi/routes.json`). This module is the seam between that and a
runner. It starts no program and imports no network library: the caller passes in a function that runs a helper and
returns `(exit_code, text)`, and the data rule as a function (`may_see(helper)`), because this package never imports
`deploy`. Nothing here waits for a person: a switch is shown to the user and to the project admin, their answers are
stored later with `answer`, and the next run does not depend on them.

What it adds to the switch:
  - seat 0 is Claude Code and is returned without reading any file, so a broken routes file never takes it away;
  - a task that carries a user's text asks the data rule (G-0309 point 4). If the switch has no such rule (an older
    `routeswitch.py`) the answer is no helper at all, never a free route (fail closed);
  - a run that raises, or returns an odd shape, counts as exit code -1 with no text (an unknown stop);
  - when a helper is swapped for another, the incoming helper gets the hand over (notes and code map slice), and a
    failing hand over leaves the seat empty with a fixed line instead of a crash;
  - one list of switches that still wait for an answer of the user or the admin (`waiting`).
No key, no run text and no notes are ever written by this module.
"""
from __future__ import annotations

from umwayi import routeswitch as rsw

CONSTANT = rsw.CONSTANT
LINE_NO_HELPER = "Seat %d: no helper is free for this task, so nothing was started."
LINE_NEEDS_RULE = ("Seat %d: this task carries a user's text and the data rule is not in place, so no helper "
                   "was seated.")
LINE_BAD_STATE = "Seat %d: the routes file cannot be read, so only Claude Code works until it is fixed or removed."
LINE_HAND_OVER_FAILED = "Hand over: it failed, so seat %d stays empty until the next run."
LINE_NOT_WRITTEN = "Switch: the routes file could not be written, so nothing was changed and the seats stay as they were."
MAX_TEXT = 64 * 1024  # how much of a run's output is read for a limit message; the rest is dropped


def _rule_known() -> bool:
    return callable(getattr(rsw, "eligible", None))


def _extra(user_text: bool, may_see) -> dict:
    """The data rule words for the switch, only when it takes them."""
    return {"user_text": bool(user_text), "may_see": may_see} if _rule_known() else {}


# G-0318: the seat a named helper works in when nothing was swapped: the base pool in its fixed order, one per seat.
HOME = {name: i + 1 for i, name in enumerate(rsw.BASE_POOL)}


def state_ok(root) -> bool:
    """True when the routes file of this root is absent (the blank state) or readable and whole."""
    return bool(rsw.read_state(root)["ok"])


def seat_for(root, name):
    """The seat a named helper works in: 0 for Claude Code, the seat that holds it now, else its home seat (the base
    pool in its fixed order), else None for a name that is no seat helper (it runs as named and is never reported).
    Reads the routes file only for a name that is not Claude Code."""
    if not isinstance(name, str):
        return None
    if name == CONSTANT:
        return 0
    state = rsw.read_state(root)
    if state["ok"]:
        for i in range(1, rsw.SEATS):
            if state["seats"][i] == name:
                return i
    return HOME.get(name)


def helper_for(root, seat: int, now: int, user_text: bool = False, may_see=None) -> dict:
    """Which helper sits in `seat` for this task: {"helper": name or None, "line": fixed line or None}.

    Seat 0 is Claude Code, always, without a file read. For seats 1 and 2 the switch fills every vacant or used up
    seat, and the helper is the one now in the seat. A task with a user's text under a switch that has no data rule
    seats nobody (fail closed). An unreadable routes file seats nobody."""
    if seat == 0:
        return {"helper": CONSTANT, "line": None}
    if not isinstance(seat, int) or isinstance(seat, bool) or not 1 <= seat < rsw.SEATS:
        return {"helper": None, "line": LINE_NO_HELPER % -1}
    if user_text and not _rule_known():
        return {"helper": None, "line": LINE_NEEDS_RULE % seat}
    state = rsw.fill_seats(root, now, **_extra(user_text, may_see))
    if not state.get("ok"):
        return {"helper": None, "line": LINE_BAD_STATE % seat}
    helper = state["seats"][seat]
    return {"helper": helper, "line": None if helper else LINE_NO_HELPER % seat}


def after_run(root, seat: int, code, text, now: int, reset_s: int = rsw.DEFAULT_RESET_S, task: str = "",
              files=(), user_text: bool = False, may_see=None, record=None) -> dict:
    """The run in `seat` ended with `code` and `text`. Returns {"line", "switch", "unknown", "handover"}.

    `line` is the fixed line to show (a switch, an unknown stop, a busy file), or None. `switch` is the record when a
    helper was swapped. `handover` is the hand over for the incoming helper (or None): its `ok` is False when it could
    not be built, and then the seat was left vacant. The text is read for limit messages only, capped at MAX_TEXT
    characters and never stored. Seat 0 is never swapped."""
    code = code if isinstance(code, int) and not isinstance(code, bool) else -1
    text = text[:MAX_TEXT] if isinstance(text, str) else ""
    try:
        got = rsw.on_run_end(root, seat, code, text, now, reset_s, **_extra(user_text, may_see))
    except (OSError, ValueError):  # a write that failed leaves the old file whole (atomic write): say so, go on
        return {"line": LINE_NOT_WRITTEN, "switch": None, "unknown": None, "handover": None}
    out = {"line": got.get("line"), "switch": got.get("switch"), "unknown": got.get("unknown"), "handover": None}
    rec = out["switch"]
    if rec and rec.get("to"):
        out["handover"] = _hand_over(root, seat, task or "task", rec["from"], files, record)
        if not out["handover"].get("ok", True):
            out["line"] = "%s %s" % (out["line"], out["handover"]["line"])
    return out


def _hand_over(root, seat: int, task: str, from_helper: str, files, record) -> dict:
    """The hand over for the incoming helper. A switch without `handover` (an older routeswitch) builds the notes
    only; any failure is a fixed line and an empty seat."""
    try:
        if callable(getattr(rsw, "handover", None)):
            return rsw.handover(root, seat, task, from_helper, files, record)
        got = rsw.handover_notes(root, task, from_helper, files, record)
        got["ok"] = True
        return got
    except Exception:
        _empty(root, seat)
        return {"ok": False, "line": LINE_HAND_OVER_FAILED % seat, "notes": "", "slice": "", "seat_empty": True}


def _empty(root, seat: int) -> None:
    """Leave `seat` empty after a hand over that failed. Best effort: a file that cannot be read or written stays."""
    try:
        state = rsw.read_state(root)
        if state["ok"] and 1 <= seat < rsw.SEATS:
            state["seats"][seat] = None
            rsw.write_state(root, state)
    except (OSError, ValueError):
        pass


def run_in_seat(root, seat: int, run, now: int, task: str = "", files=(), user_text: bool = False, may_see=None,
                reset_s: int = rsw.DEFAULT_RESET_S, record=None) -> dict:
    """Seat a helper, run it with `run(helper) -> (exit_code, text)`, and tell the switch how it ended.

    Returns {"helper", "code", "lines", "switch", "handover"}. `lines` are the fixed lines in the order they
    happened. When no helper is seated, `run` is not called and `helper` is None. A `run` that raises or returns
    anything but a pair counts as exit code -1 with no text. Nothing here waits for an answer to a switch."""
    chosen = helper_for(root, seat, now, user_text, may_see)
    lines = [chosen["line"]] if chosen["line"] else []
    if chosen["helper"] is None:
        return {"helper": None, "code": None, "lines": lines, "switch": None, "handover": None}
    try:
        code, text = run(chosen["helper"])
    except Exception:
        code, text = -1, ""
    ended = after_run(root, seat, code, text, now, reset_s, task, files, user_text, may_see, record)
    if ended["line"]:
        lines.append(ended["line"])
    return {"helper": chosen["helper"], "code": code, "lines": lines, "switch": ended["switch"],
            "handover": ended["handover"]}


def waiting(root, by: str) -> list:
    """The switches that `by` ("user" or "admin") has not answered yet, newest first, with fixed fields only:
    n, seat, from, to, kind, when. Shown in the app. An unreadable file shows none."""
    if by not in ("user", "admin"):
        return []
    state = rsw.read_state(root)
    if not state["ok"]:
        return []
    out = [{k: s[k] for k in ("n", "seat", "from", "to", "kind", "when")}
           for s in state["switches"] if not any(a.get("by") == by for a in s.get("answers", []))]
    return list(reversed(out))


def answer(root, n: int, by: str, agree: bool, now: int) -> dict:
    """The user's or the admin's answer to switch n, stored as fixed words by the switch."""
    return rsw.answer(root, n, by, agree, now)
