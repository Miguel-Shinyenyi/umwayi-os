"""N-16 (Q-1901, guide G-0420 note 5): a task whose retry was granted never sits queued.

e2e53 G-M0191 T-01 waited over 10 hours. The panel said yes as a retry three times and the task was queued again and never built. A pick that skips
a task says one line at most, and a task that no lane draws gives no sign after that. This module counts, for each task with a granted retry, the
passes of the loop in a row that skipped it for the same reason. At `limit` passes (the fix try cap, `goalfix.MAX_TRIES`, which is the number of
yes answers a task gets) it says ONE cause line, `Goal G task T is queued but not started: <cause>`, and then:

- a cause that another run holds (`window`, `files`, `lock`, `order`) is a wait for live work: the line is all, the task goes on when that work ends;
- a cause that nothing will clear (`budget`, a start that began nothing with no filter naming a reason) sends the task to the owner as a queue row, through
  `goalstate.change_state` to `needs owner`, the one path `pr_closed` and `fix_cap` use. In shadow mode the panel answers that row.

The causes the start itself clears are not counted here: the pick adds a pending allowance before it reads the budget (`goal.settle_pending_allowance`).
Emulated: a Kubernetes pod that stays Pending past its scheduling timeout gets a `FailedScheduling` event naming the filters, then is failed, not left Pending.
Reads and writes only through the goal records. No network, no subprocess.
"""
from __future__ import annotations

from umwayi import goalstate as gs
from umwayi.errors import UmwayiError

LIVE = ("window", "files", "lock", "order")  # another run or goal holds it: said once, no row
GRANTED_REASONS = ("answered", "resumed", "root_current")  # the task was queued again by a yes, a free restart or the loop's own requeue
CAUSE_TEXT = {
    "window": "its goal already runs as many tasks as its window allows",
    "files": "its plan files overlap a task another run holds",
    "lock": "another run holds its task lock",
    "order": "an earlier goal that shares its files is not finished",
    "budget": "it would pass its task budget and no allowance can be added",
    "waiting": "the supervisor began no run and no filter names a reason",
}
OWNER_REASON = {"budget": "ask", "waiting": "unclear"}  # the `needs owner` reason word (goalpacket.REASONS)
LINE = "Goal %s task %s is queued but not started: %s."
LINE_OWNER = LINE[:-1] + " (%d passes in a row). It goes to the owner as queue row %s."


def granted(root, goal, task, t=None) -> bool:
    """True when a retry was granted to the task: it was queued again by a yes, a free restart or the loop's requeue, or it holds an allowance or the
    mark of one that is not added yet. Reads only; unreadable is False."""
    try:
        t = t or gs.read_task(root, goal, task)
        if t.get("state") != "queued":
            return False
        if t.get("reason") in GRANTED_REASONS or gs.ALLOWANCE_UU_KEY in t or gs.ALLOWANCE_AT_KEY in t:
            return True
        return (gs.goal_dir(root, goal) / f"{gs._task_id(task)}.allowance-pending.json").exists()
    except (UmwayiError, OSError, KeyError, TypeError):
        return False


def track(ctx, st, why: dict, limit: int) -> None:
    """One pass of the pick. `why` is {(goal, task): word} of the queued tasks the pick passed over. A task that is not skipped now is not
    counted, and its count is kept (it may be behind a task that started). Never raises."""
    try:
        for key, word in sorted(why.items()):
            if not granted(ctx.root, *key):
                st.never.pop(key, None)
                continue
            _count(ctx, st, key, word, limit)
    except Exception:  # noqa: BLE001  a help: the next pass looks again
        pass


def started(st, goal, task) -> None:
    """The task began a run: its count ends."""
    st.never.pop((goal, task), None)


def waited(ctx, st, goal, task, filters: str, limit: int) -> None:
    """The pick named the task and the supervisor began no run (`blocked_by` text in `filters`, empty when no filter holds it). Never raises."""
    try:
        word = "waiting"
        if filters:
            word = next((w for w in LIVE + ("budget",) if filters.startswith(w) or f", {w}" in filters), "lock")
        if granted(ctx.root, goal, task):
            _count(ctx, st, (goal, task), word, limit)
    except Exception:  # noqa: BLE001
        pass


def _count(ctx, st, key, word, limit) -> None:
    seen = st.never.get(key)
    if seen is None or seen[0] != word:
        seen = st.never[key] = [word, 0]
    seen[1] += 1
    if seen[1] != limit:
        return
    goal, task = key
    cause = CAUSE_TEXT.get(word, word)
    if word in LIVE:
        st.note_once(ctx, ("never", goal, task, word), LINE % (goal, task, cause))
        return
    t = gs.read_task(ctx.root, goal, task)
    if t["state"] != "queued":
        return
    new = gs.change_state(ctx.root, goal, task, "needs owner", OWNER_REASON.get(word, "unclear"), when=ctx.when, now=ctx.now,
                          recommendation=f"Task {task} was queued for {limit} passes and no lane drew it: {cause}. "
                                         "Read that cause, then answer yes to try again or no to stop it.")
    row = (new.get("approval") or {}).get("row")
    st.note_once(ctx, ("never", goal, task, word, "owner"), LINE_OWNER % (goal, task, cause, limit, row or "(none)"))
    st.never.pop(key, None)
