"""G-0703c: a goal that stopped is refined, not only vetted again.

Owner decision 2026-12-26: a stopped goal can be refined into something acceptable in the project through the goal creation loop
as long as the judges agree. The leaf of a stopped goal is `back` in the tree with the stop word. The grow pass asks the guide
once for a REFINED leaf (smaller, or changed) that knows the stop reason. The refined text then goes through the same vet and
the same two judge vote as any leaf. Two accepts keep it; anything else drops it, and the re-vet count in `deploy/maingoal.py`
closes the leaf as stuck after BACK_REVETS. The stopped goal itself is never touched: a refined leaf is a new queue row and so a
new goal.

Pure text helpers: the standard library only.
"""

from __future__ import annotations

import re

NOT_REFINED = ("conflict",)  # a merge conflict is no stop of the goal: the leaf text is fine, so it is only vetted again
TITLE_MAX = 100
AIM_MAX = 600
REFINE_LINE = ("Reply with these lines only: `Title: <short title>`, `Aim: <one or two sentences>` and, if the checks must change, "
               "`Checks: <check one>;<check two>`. Make the goal smaller or change it so that two judges would accept it. "
               "Do not repeat the part that made it stop.")

_FIELD = re.compile(r"^\s*(Title|Aim|Checks)\s*:\s*(.+?)\s*$", re.IGNORECASE)


def wants_refine(node) -> bool:
    """True for a back leaf whose stop word says its goal halted (not a conflict)."""
    if not isinstance(node, dict) or node.get("state") != "back":
        return False
    reason = node.get("reason")
    words = reason.split() if isinstance(reason, str) else []
    return bool(words) and words[0] not in NOT_REFINED


SIZE_REASONS = ("scope", "budget", "timeout", "stalled", "looping")  # G-0706e (E36-14): a goal that stopped for these did not fit in one run


def size_stop(node) -> bool:
    """G-0706e (E36-14): True for a back leaf whose goal stopped for a size reason (files outside the task, budget, time, stalled or looping
    work): the leaf is too wide for one goal, so the guide splits it before any refine is asked."""
    if not wants_refine(node):
        return False
    return str(node.get("reason")).split()[0] in SIZE_REASONS


def prompt(node) -> str:
    """The one refine question: the leaf, why its goal stopped, and the reply lines."""
    title = " ".join(str(node.get("title") or "?").split())
    aim = " ".join(str(node.get("aim") or "?").split())
    area = node.get("area")
    claims = ", ".join(c for c in area if isinstance(c, str)) if isinstance(area, list) else ""
    reason = " ".join(str(node.get("reason") or "stopped").split())
    lines = ["The goal made from this leaf stopped, so it must be refined. The leaf is:",
             "Title: %s" % title,
             "Aim: %s" % aim,
             "Areas: %s" % (claims or "?"),
             "The goal stopped because: %s" % reason,
             REFINE_LINE]
    return "\n".join(lines)


def parse(reply, old_title="", old_aim=""):
    """(title, aim, checks or None) from a reply, or None when unreadable or unchanged."""
    if not isinstance(reply, str):
        return None
    got = {}
    for line in reply.replace("\r", "\n").split("\n"):
        found = _FIELD.match(line)
        if found and found.group(1).lower() not in got:
            got[found.group(1).lower()] = " ".join(found.group(2).split())
    title, aim = got.get("title", ""), got.get("aim", "")
    if not title or not aim or len(title) > TITLE_MAX or len(aim) > AIM_MAX:
        return None
    if title == " ".join(str(old_title).split()) and aim == " ".join(str(old_aim).split()):
        return None  # nothing was refined
    return title, aim, got.get("checks")
