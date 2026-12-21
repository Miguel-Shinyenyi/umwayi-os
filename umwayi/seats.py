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

import re

from umwayi import routeswitch as rsw
from umwayi.datarule import reads_user_text  # noqa: F401  the one data rule (G-0332); the name is kept for patching in tests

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


def redirect_row(root, now) -> list:
    """The helpers a busy role may be sent to, as platform names in the fixed order: Claude Code first, then the pool, each
    pool helper only while it is not at a usage limit. The busy helper redirect (`umwayi/helpersession.py`) takes this row
    from the goal loop (`UMWAYI_ROW`), so that module never reads the routes file itself. A bad or absent routes file gives
    Claude Code only, a fault gives an empty row. Never raises. `redirect_row_checked` also says the fault."""
    return redirect_row_checked(root, now)[0]


def redirect_row_checked(root, now):
    """`(row, line)`: the row of `redirect_row` and, when a real fault made it empty, one fixed line naming the class of the
    exception (G-0328 point 3); None otherwise. Never raises."""
    try:
        state = rsw.read_state(root)
        row = [CONSTANT]
        if state.get("ok"):
            row += [h for h in rsw.pool(root) if isinstance(h, str) and rsw.is_fresh(state, h, int(now))]
        return row, None
    except Exception as exc:  # noqa: BLE001 - the row is a help for a busy helper, a fault gives no other helper
        return [], fault_line(LINE_ROW_FAULT, "all", exc)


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


# ----------------------------------------------------------------------------------------- the builders (G-0332)
# The owner, 2026-12-18: seat the builders at the `umwayi agent run NAME` launch of `umwayi/goalrun.py`. The goal loop calls
# the two functions below only when the environment word `UMWAYI_SEATS=1` is set (the container sets it, `deploy/container.py`
# `child_environ`); with no word nothing here is called and a builder starts exactly as before. A swap is a different AGENT of
# agents.yaml (its own platform, gate and budget follow), chosen from the builders some approved goal of the root already
# names; a helper of another platform is only seated when the data rule allows it to see a user's text.
LINE_BUILDER_STATE = "Seat %d: the routes file cannot be read, so the builder ran as named and no switch was made."
LINE_BUILDER_NONE = "Seat %d: no other helper is free, so the builder ran as named."
LINE_BUILDER_NO_AGENT = "Seat %d: helper %s holds the seat but no known builder uses it, so the builder ran as named."
LINE_BUILDER_DATA = "Seat %d: helper %s may not be sent a user's text, so the builder ran as named."
LINE_BUILDER_SEATED = "Seat %d: platform %s is at its limit, so builder %s takes over (helper %s)."
# G-0328 points 3 and 4: a fault line names the seat (its number, else the platform, `?` only when unknown) and the CLASS of the
# exception, never its text (the text may hold a path or a value). `fault_line` fills a template; the class is always last.
LINE_BUILDER_FAULT = "Seat %s: the seat state could not be used, so the builder ran as named and no switch was made (%s)."
LINE_BUILDER_LIMIT_FAULT = "Seat %s: a usage limit could not be recorded, so nothing was changed and the seats stay as they were (%s)."
LINE_ROW_FAULT = "Seat %s: the free helpers could not be read, so no other helper is offered to a busy role (%s)."
LIMIT_TEXT = "usage limit reached"  # one fixed phrase that the switch reads as a limit; nothing else is ever passed


_WORD = re.compile(r"[A-Za-z0-9_.-]{1,40}")


def seat_label(root, platform) -> str:
    """The name of a seat for a fault line: its number when it is known, else the platform name, else `?`. Never raises."""
    try:
        seat = seat_for(root, platform)
        if isinstance(seat, int) and not isinstance(seat, bool):
            return str(seat)
    except Exception:  # noqa: BLE001
        pass
    return platform if isinstance(platform, str) and _WORD.fullmatch(platform) else "?"


def fault_line(template, label, exc) -> str:
    """`template` with the seat `label` and the class name of `exc` (a plain word, never the message). Never raises."""
    name = type(exc).__name__ if exc is not None else "Error"
    return template % (label if isinstance(label, str) and (label == "?" or _WORD.fullmatch(label)) else "?",
                       name if _WORD.fullmatch(name) else "Error")


def builder_choice(root, agent, platform, by_platform, now, may_see=None) -> dict:
    """The guide on PR 508 (G-0327 point 1): any fault in the choice, such as a state file that parses but holds the wrong
    shape, gives the builder as named with one fixed line, and never raises into the goal loop. The rules are in
    `_builder_choice` below."""
    try:
        return _builder_choice(root, agent, platform, by_platform, now, may_see)
    except Exception as exc:  # noqa: BLE001  the seat code never stops a builder
        return {"agent": agent, "line": fault_line(LINE_BUILDER_FAULT, seat_label(root, platform), exc)}


def _builder_choice(root, agent, platform, by_platform, now, may_see=None) -> dict:
    """Which agent builds, when the named builder `agent` (of `platform`) is asked for: {"agent", "line"}.

    `by_platform` maps a platform to the known builder agent of that platform. The answer is `agent` itself (no line) for
    Claude Code, for a platform that holds no seat, and when the seat still holds the same helper; it is `agent` with one fixed
    line when nothing can be swapped (the routes file cannot be read, no helper is free, no known builder uses the helper, or
    the data rule says the helper may not see a user's text: fail closed to the builder as named, which is what ran before). Only
    when another helper holds the seat and a known builder of its platform may see the text is that builder returned, with
    a line. The text of a builder's task is project text, so the data rule is always asked (`may_see(agent_name)`, default
    `reads_user_text`). Never raises on a bad state: the routes file is read through the switch."""
    as_named = {"agent": agent, "line": None}
    seat = seat_for(root, platform)
    if seat is None or seat == 0:
        return as_named
    if not state_ok(root):
        return {"agent": agent, "line": LINE_BUILDER_STATE % seat}
    got = helper_for(root, seat, now)
    helper = got["helper"]
    if helper is None:
        return {"agent": agent, "line": LINE_BUILDER_NONE % seat}
    if helper == platform:
        return as_named
    target = by_platform.get(helper)
    if not target:
        return {"agent": agent, "line": LINE_BUILDER_NO_AGENT % (seat, helper)}
    ask = may_see or (lambda name: reads_user_text(root, name))
    try:
        allowed = bool(ask(target))
    except Exception:
        allowed = False
    if not allowed:
        return {"agent": agent, "line": LINE_BUILDER_DATA % (seat, helper)}
    return {"agent": target, "line": LINE_BUILDER_SEATED % (seat, platform, target, helper)}


def builder_limited(root, platform, now, reset_s: int = rsw.DEFAULT_RESET_S) -> dict:
    """The guide on PR 508 (G-0327 point 1): the whole body is guarded. A malformed state, a seat that cannot be indexed or any
    other fault gives `{"line": LINE_BUILDER_LIMIT_FAULT}` and never raises into the goal loop. The rules are in
    `_builder_limited` below."""
    try:
        return _builder_limited(root, platform, now, reset_s)
    except Exception as exc:  # noqa: BLE001  the seat code never stops a builder
        return {"line": fault_line(LINE_BUILDER_LIMIT_FAULT, seat_label(root, platform), exc)}


def _builder_limited(root, platform, now, reset_s: int = rsw.DEFAULT_RESET_S) -> dict:
    """A builder of `platform` stopped at its usage limit (the goal loop saw the limit line, `umwayi/usagepause.py`). Mark
    the helper that holds that platform's seat as used up, so the NEXT builder start gets a fresh one. Returns {"line"}: a
    fixed line or None. Seat 0 and a platform with no seat change nothing. The run that stopped is paused and started again
    by the loop as before; the swap shows at its next start. Only the fixed phrase is read; no run text is passed in."""
    seat = seat_for(root, platform)
    if seat is None or seat == 0:
        return {"line": None}
    state = rsw.read_state(root)
    if not state["ok"] or state["seats"][seat] != platform:  # the seat already holds another helper: nothing of it ran
        return {"line": None}
    try:
        got = rsw.on_run_end(root, seat, 1, LIMIT_TEXT, int(now), reset_s)
    except (OSError, ValueError):
        return {"line": LINE_NOT_WRITTEN}
    return {"line": got.get("line")}


LINE_ALL_FAILED = "Ask me first: seat %d, helper %s failed and no other helper is free, so nothing more was started for this seat."
LINE_BUILDER_FAILED = "Seat %d: helper %s failed with no limit message, so it is shuffled out and the next start gets another helper."


def builder_failed(root, platform, now, reset_s: int = rsw.DEFAULT_RESET_S) -> dict:
    """G-0391 (the owner, 2026-12-21: "the failure triggers the shuffle and a redo"): a builder of `platform` ended with an error and no
    usage limit message. Unlike a stop the seat code only counts, the first failure swaps the helper (`swap_at=1`), and the helper stays
    used up for `reset_s`. Returns {"line"} and never raises into the goal loop."""
    try:
        seat = seat_for(root, platform)
        if seat is None or seat == 0:
            return {"line": None}
        state = rsw.read_state(root)
        if not state["ok"] or state["seats"][seat] != platform:
            return {"line": None}
        got = rsw.on_run_end(root, seat, 1, "", int(now), reset_s, swap_at=1)
        rec = got.get("switch")
        if rec and not rec.get("to"):
            return {"line": LINE_ALL_FAILED % (seat, platform)}
        return {"line": (LINE_BUILDER_FAILED % (seat, platform)) if rec else got.get("line")}
    except Exception as exc:  # noqa: BLE001  the seat code never stops a builder
        return {"line": fault_line(LINE_BUILDER_LIMIT_FAULT, seat_label(root, platform), exc)}
