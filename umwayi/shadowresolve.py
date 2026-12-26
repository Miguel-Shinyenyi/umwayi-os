"""G-0646: shadow mode needs no user (the owner in chat, 2026-12-25: "if something can be solved by automation, do it; the panel makes the
change and keeps a backup, 30 days").

Every wait that the owner list used to hold is sorted here into one of two kinds: the panel resolves it in shadow mode (with a backup from
`panelbackup` before any change, and one log line that says who decided), or it needs the user (`STILL_USER`, the table that
`docs/panel.md` repeats). Pure functions and one small closer. No network, no subprocess, no deploy import.

Copied from proven systems: a merge queue and an on-call escalation policy resolve what a rule allows by themselves and page a person only
for the classes listed as human only (PagerDuty escalation, GitHub merge queue); Kubernetes garbage collection closes a stale object with a
record of what it removed.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# What still needs the user in shadow mode. (class, why). The first word is the key a test checks against the docs table.
STILL_USER = (
    ("money", "money outside the US$120 Bedrock credits (a rule answers No)"),
    ("sign_in", "a real account sign in"),
    ("secret", "a secret or a key"),
    ("push_main", "a push to main"),
    ("publish", "publishing outside the repository"),
    ("destroy", "destroying data or a repository"),
)

# The Ask me first rules of tool use that the panel may answer once. A rule id that is not in this shape (publish-ask, stdio-ask-deploy,
# schedule-install-ask, an unlisted id) is a named action and stays with the user.
_ASK_RULE = re.compile(r"(?:[a-z]+-)?ask-(?:write|shell|web|agent)")
_ASK_PLAIN = ("none", "owner-path")


def ask_ok(blocked) -> bool:
    """True for the fixed words of a block where the answer was Ask me first (never No) and the rule is none, the owner path rule or a
    tool ask rule. A No rule (money, push to main, publish, secrets, destroy) is never answered."""
    if not isinstance(blocked, dict) or blocked.get("answer") != "Ask me first":
        return False
    rule = blocked.get("rule")
    return isinstance(rule, str) and (rule in _ASK_PLAIN or _ASK_RULE.fullmatch(rule) is not None)


def unmatched_ask(blocked) -> bool:
    """R1-03 (e2e34: sed, unlink, git and python3 calls of builders on platforms with no entry in rules.yaml ended fix tries): True for a block
    where NO rule matched (`rule` is `none`, never `owner-path` or a rule id: those are named actions or guard files) and the answer was the
    default Ask me first. The call never ran. A rule can say Yes to it only when the owner writes one; until then, in shadow mode, the try is
    not counted and the next try draws a builder of a platform that has rules. Fixed words only."""
    return ask_ok(blocked) and blocked.get("rule") == "none"


def unclear_ok(earlier, unanimous) -> bool:
    """An `unclear` wait the tester did not pass is answered once when both judges said accept."""
    return earlier == 0 and unanimous is True


# G-0653 (owner, 2026-12-25: "shadow mode should not require the user at all"): a wait that the panel cannot answer by a vote (a second wait, a
# tester that did not pass, an ask the panel already voted on) is not sent to the owner. It goes to the fix path: a gap row for goal creation, which
# plans the missing step. Only these reasons, and only when no rule said No and no owner cause is on the task.
GAP_WAITS = ("ask", "unclear")
LINE_TO_FIX = ("Panel (shadow mode, no user): goal %s task %s, reason %s, goes to the fix path (%s), not to the owner; "
               "gap row %s is with goal creation (round %d of %d).")
LINE_STAYS = "Panel (shadow mode, no user): goal %s task %s, reason %s, stays with the user: %s."


def gap_wait_ok(reason, blocked) -> bool:
    """True for a wait of `GAP_WAITS` that the fix path may take: not an ask where a rule said No or where the rule is a named action (publish,
    money, push). Those stay with the user (`STILL_USER`)."""
    if reason == "unclear":
        return True
    if reason != "ask":
        return False
    if blocked is None:
        return True
    return isinstance(blocked, dict) and blocked.get("answer") != "No" and ask_ok(blocked)


def unclear_retry_ok(earlier, verdicts) -> bool:
    """G-0653: an `unclear` wait whose recorded checks were ALL unclear gets one more tester, on another route, once (`earlier` 0)."""
    return earlier == 0 and len(verdicts) > 0 and all(v == "unclear" for v in verdicts)


# Queue words that are rules about the project and its guards, not a named action. In shadow mode a row with only these is answered by two
# matching judges with a backup of queue.md. Every other word of `queuedecide.NEVER` (secret, key, token, password, money, public, post,
# publish, delete, destroy) stays a recommendation.
SOFT_QUEUE_WORDS = ("security", "rules.yaml", "guard", "never-panel")


def queue_soft(word) -> bool:
    return word in SOFT_QUEUE_WORDS


LINE_ANSWER_BY = "Panel (shadow mode, no user): goal %s task %s, reason %s, was answered %s by the panel; the owner was not asked."
LINE_QUEUE_BY = "Panel (shadow mode, no user): queue decision %s was decided by two judges with backup %s."
LINE_GOAL_CLOSED = ("Panel (shadow mode, no user): goal %s was closed by the panel (task %s is %s (%s) for %d h, a queue row or no repair "
                    "exists); backup %s; put it back with: %s")

STALE_HOURS = 24  # G-0677r (RC9): one day, the age at which `gapfeed.OLD_ROW_S` parks a gap row; 72 h left G-M0011, 0024, 0025, 0044, 0055 on the owner list for a whole run


def _age_s(path, now):
    try:
        return now - os.stat(path).st_mtime
    except OSError:
        return 0


def close_stale_goals(root, now, when, shadow_on, out, backup, seal, feed=None, hours=STALE_HOURS, age_of=None) -> list:
    """Close each approved goal that is halted by a failed or stopped task, with nothing queued or running or waiting, and that did not
    change for `hours` hours. `feed(goal, task_record)` gives the failed task its queue row first (a repair path). `backup(goal, files)`
    returns a backup id or raises; the goal is closed only after it. `seal(bid, files)` records the bytes after. The closing is
    `goalstate.stop_goal`, the same call the owner's stop makes, with the reason `supervisor`. Returns the closed goal ids. Never raises."""
    if shadow_on is not True:
        return []
    from umwayi import goalstate as gs
    from umwayi import panelbackup
    closed = []
    try:
        goals = gs.list_goals(root)
    except Exception:  # noqa: BLE001  closed
        return closed
    for goal in goals:
        try:
            g = gs.read_goal(root, goal)
            if not g["approved"] or g["stopped"]:
                continue
            tasks = [gs.read_task(root, goal, t) for t in gs.list_tasks(root, goal)]
            tasks = [t for t in tasks if not t["dropped"]]
            if any(t["state"] in ("queued", "running", "needs owner", "in review") for t in tasks):
                continue
            bad = next((t for t in tasks if t["state"] in ("failed", "stopped")), None)
            if bad is None:
                continue
            base = Path(gs.goal_dir(root, goal)).resolve()
            files = [base / "goal.json"] + sorted(base.glob("T-??.json"))
            newest = min(((age_of or _age_s)(f, now) for f in files), default=0)  # the youngest file: the goal changed this long ago
            if newest < hours * 3600:
                continue
            if feed is not None:
                feed(goal, bad)
            rels = [str(Path(f).relative_to(Path(root).resolve())) for f in files if Path(f).is_file()]
            bid = backup(goal, rels)
            if not gs.stop_goal(root, goal, "supervisor", when=when, now=now):
                continue
            seal(bid, panelbackup.read_old(root, rels))
            out(LINE_GOAL_CLOSED % (goal, bad["id"], bad["state"], bad["reason"], int(newest // 3600), bid, panelbackup.revert_text(bid)))
            closed.append(goal)
        except Exception:  # noqa: BLE001  one goal never stops the others
            continue
    return closed
