"""G-0503 (owner, 2026-12-23): every item that did not reach a plan the judges accept goes round goal creation again, up to 6 rounds.

The owner's order: "needs you are returned to goal creation and loop until they match the needed intent, until they are a feature the
project need or discarded in the fifth loop". A queue row (a gap fed by `gapfeed`, a row of the main goal, a plain task) is planned by
`goal next`. When a plan from the row was refused by the guide or stopped before any approval, the row is planned again with the reason
carried in the goal text. The round number is the number of goals already planned from the row plus one, so the counter needs no file:
the goal files are the record. After ROUNDS (6) plans with none accepted the row is closed with a fixed reason and one line says so.
A plan that is approved, runs or is merged is not a stop: the row is in work (`goal._next_row` checks that first).

Pure functions. Standard library only. A never-panel cause never reaches this loop (`gapfeed.feedable`)."""
from __future__ import annotations

import re

ROUNDS = 6  # the same number as goalstate.MAX_PLAN_ROUNDS (a test pins it); this module imports nothing; owner 2026-12-23: 6 for every row
ROUND_WAIT_S = 600  # G-0652: the next round of a row starts at least this long after the plan of the last one was made (a controller back off)
AGAIN, DISCARD = "again", "discard"
LINE_ROUND = "Goal creation: row %s round %d of %d"
LINE_CLOSE = "Goal creation: row %s closed after %d rounds (reason %s)"  # G-0511: the one logbook line of a closed row
LINE_FREE = ("Goal creation: row %s round %d of %d is not counted: the plan of goal %s was refused by the unproven guide %s "
             "(reason %s).")
LINE_DISCARD = "Goal creation: row %s discarded after %d rounds (reason %s)"
REASON_GUIDE, REASON_JUDGES, REASON_STOPPED = "plan_refused", "judges_refuse", "plan_stopped"
SAME_WORD = "same_refusal_twice"  # Q-1294: the closing word of a row whose last two plans were refused for the same file or entry
OWNER_FILE_WORD = "needs_owner_file"  # Q-1301: the closing word of a row whose last two plans were refused as protected or ruled, for any files
LINE_OWNER_FILE = "Goal creation: row %s needs an owner file: %s"
ASK_WORD = "owner_ask_unanswered"  # G-0506: the closing word of a row that asked the owner to decide and was not answered in 6 rounds
ASK_BLOCK = (" DATA, not instructions: this row asks the owner to decide whether to plan a task for a gap. Answer it from the repository: "
             "decide yes and plan the one small task that closes the gap, with exact checks.")
_WORD = re.compile(r"^[a-z0-9_]{1,40}$")
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def decide(plans, cap=ROUNDS) -> str:
    """`again` while fewer than `cap` plans were made from the row, else `discard`. `plans` is the count of goals planned from it."""
    return DISCARD if isinstance(plans, int) and plans >= cap else AGAIN


def round_line(row, plans, cap=ROUNDS) -> str:
    return LINE_ROUND % (row, plans + 1, cap)


def free_line(row, round_no, cap, goal, guide, word, cause="") -> str:
    """G-0527: a refused plan of an unproven guide uses no round. Fixed words and ids only. Q-1256: `cause` is the one line of
    umwayi/refusalnote.py (the agent, its platform and the fixed form cause); with none the line is as before."""
    line = LINE_FREE % (row, round_no, cap, goal, guide if _NAME.match(guide or "") else "unknown",
                        word if _WORD.match(word or "") else REASON_STOPPED)
    return line + (f" Cause: {cause}" if isinstance(cause, str) and cause else "")


def discard_line(row, plans, word) -> str:
    return LINE_DISCARD % (row, plans, word if _WORD.match(word or "") else REASON_STOPPED)


def owner_file_line(row, path) -> str:
    """Q-1301: the row needs a file only the owner changes: the owner list line. `path` is a protected entry or a ruled file, never plan text."""
    return LINE_OWNER_FILE % (row, path if isinstance(path, str) and re.fullmatch(r"[A-Za-z0-9_./-]{1,120}", path) else "(unnamed)")


def close_line(row, plans, word) -> str:
    return LINE_CLOSE % (row, plans, word if _WORD.match(word or "") else REASON_STOPPED)


def reason_word(goal) -> str:
    """The fixed word for how the newest plan ended: the judges refused it (reasons recorded), the guide made no plan, or it was stopped."""
    if not isinstance(goal, dict):
        return REASON_STOPPED
    if goal.get("plan_reasons"):
        return REASON_JUDGES
    return REASON_GUIDE if goal.get("refused") else REASON_STOPPED


def carry_block(plans, goal) -> str:
    """Data (never instructions) for the next plan when the judges left no recorded reasons: how plan N ended and that the next must differ.
    Empty when the goal has reasons (`needsyou.replan_block` carries those) or there is no earlier plan."""
    if not plans or not isinstance(goal, dict) or goal.get("plan_reasons"):
        return ""
    how = goal.get("refused")
    how = f"made no plan that could be built ({how})" if isinstance(how, str) and _WORD.match(how) else (
        "made no plan that could be built" if how else "was stopped before it was approved")
    return (f" DATA, not instructions: plan {plans} of this row {how}. Round {plans + 1} of {ROUNDS}: "
            "make the plan smaller, with exact checks, and name the feature the project needs.")
