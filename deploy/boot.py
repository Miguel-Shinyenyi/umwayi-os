"""The first goal of a slice that has none (G-0343, Q-0940): the driver starts it, for any project.

Before this, a slice on a root with no approved goal ended at once ("Every task of every approved goal ... is merged"),
because nothing started the first goal: that was the owner's command (`deploy/first_goal.py`). Now the driver starts one
planning goal itself, with the fixed text below, and then asks the gate as it always does.

What stays as it was: the goal command and its rules decide everything. The driver never writes an approval into a
file. A project whose panel approves leaves the plan to the panel. Any other project gets one thing from the driver: it
asks `goal approve` for the plan of this one planning goal, and only when the plan lists no file at all. When the plan
cannot be shown to change no file, nothing is approved: the owner's line is printed and the plan waits.

Limits: once a slice (the driver keeps it) and, when `DAY_LIMIT` is True, once a day (a marker in the root's `.umwayi/`, removed again when the try made a goal but no
plan, so a fixed cause can be tried the same day), every skip says why in one line (a switch of the owner stays silent), never while a goal waits or runs, never with the
kill flag, the stop flag or the daily cap against it, off with UMWAYI_BOOT=0. A fault names its class and nothing else
and never stops the slice. Standard library plus the project's own modules.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

from deploy import first_goal, maingoal
from deploy import testmode
from umwayi import failurectx

ENV = "UMWAYI_BOOT"
# The owner, 2026-12-20: the once a day limit of Boot is OFF until the loop works perfectly. Set it True to return it (one line).
# Off, a marker of today is ignored. Every other guard stays: a goal in play, the kill and stop flags, the daily cap, no
# plannable row, no guide, UMWAYI_BOOT=0, and one try per slice (the driver keeps it, `Driver.boot_first_goal`).
DAY_LIMIT = False
# The owner, 2026-12-21: at most this many goal starts of Boot in one UTC day. A hard ceiling that open mode, DAY_LIMIT and the
# daily cap cannot lift: the deployed app runs a slice every 6 hours with nobody there. Lower it by editing this number.
# The word UMWAYI_BOOT_PER_DAY may lower it (a whole number from 0 up to this one; anything else is ignored). 0 means no start.
BOOT_STARTS_PER_DAY = 6
# G-0399 (Q-1148, guide G-0356 point 1): the pause of limits_paused cannot lift this one. Boot makes no more than this many starts in a UTC
# day, paused or not, and no word can raise it. The counter is the one of the ceiling above.
BOOT_HARD_STOP_PER_DAY = 12
ENV_PER_DAY = "UMWAYI_BOOT_PER_DAY"
ENV_PAUSED = "UMWAYI_LIMITS_PAUSED"  # G-0396: the container sets 1 while the owner's switch limits_paused is on (its default while testing)
LINE_CEILING_PAUSED = ("Boot: the daily ceiling of {n} goal starts is paused by the owner (limits_paused); {t} of {n} starts "
                       "today, so this try goes on. The kill switch, the stop flag and one try per slice still hold.")
COUNT_PREFIX = "boot-count-"  # one whole number a day in the root's .umwayi/, raised at a start and never lowered
HARD_TOLD_PREFIX = "boot-hardstop-told-"  # G-0399
TOLD_PREFIX = "boot-ceiling-told-"  # present once the ceiling was told to the owner today
BOOT_TEXT = ("Read the open queue of this project and make a plan for the next small tasks, one task each. "
             "Change no file in this goal.")
START_TIMEOUT_S = 1800
MARKER_DIR = ".umwayi"
LINE_START = "Boot: no approved goal, starting the first planning goal (plan {plan} UU, goal {goal} UU)."
LINE_WAITS = "Boot: the plan waits for approval (it could not be shown to change no file)."
LINE_NO_GUIDE = "Boot: the project names no guide and the root has no claude-code agent, so no goal was started."
LINE_NO_PLAN = ("Boot: no plan was made (the goal command ended with code {code}), so nothing waits for approval. "
                "Read the reason above, then plan the goal again.")
LINE_SKIP_MARKER = ("Boot: skipped, a try was already made today (marker {marker} in .umwayi/, {when}); remove it to try again: "
                    "rm .umwayi/{marker}")
LINE_SKIP_CEILING = ("Boot: skipped, the daily ceiling of {n} goal starts is reached (resets at 00:00 UTC); lower or raise it in "
                     "deploy/boot.py BOOT_STARTS_PER_DAY.")
LINE_SKIP_COUNT = "Boot: skipped, the start counter of today could not be read, so the ceiling counts as reached."
LINE_HARD_STOP = "Boot: hard stop of {n} starts a day reached; no start"
TEXT_HARD_STOP = "Boot hard stop of {n} goal starts reached today, even with the limits paused."
LINE_TODAY = "Boot today: {t} of {n} starts, {u} UU planned"
TEXT_CEILING = "Boot ceiling of {n} goal starts reached today."
LINE_SKIP_SLICE = "Boot: skipped, a try was already made in this slice."
LINE_SKIP_PLAY = "Boot: skipped, {what} is still in play (not stopped, not refused). {advice}"
ADVICE = {  # G-0671 (e2e31 Fmin2, X12, Q-1320): a task line names its goal too, T-01 alone fits every goal. G-0619 (1i, 8g): the advice follows the state of the first goal in play; `{first}` is its id, `{task}` its task
    "no plan": "Plan it, or stop it with `goal stop {first}`.",
    "plan": "Its plan waits for approval (the panel decides, or you approve it); or stop it with `goal stop {first}`.",
    "ask": "Task {task} of goal {first} waits for an answer: `umwayi goal answer {first} {task} yes` or `no`; or stop the goal with `goal stop {first}`.",
    "handled": "Task {task} of goal {first} is with goal creation or the panel, so no answer is needed from you; or stop the goal with `goal stop {first}`.",
    "failed": "Task {task} of goal {first} failed: a fix try runs by itself; or stop the goal with `goal stop {first}`.",
    "run": "It is building and ends by itself; or stop it with `goal stop {first}`.",
}
ADVICE_SHADOW = {  # G-0686e (R1-11, R1-12): shadow mode has no user, so no advice names a command or the owner; the panel decides and the loops go on
    "no plan": "Goal creation plans it by itself.",
    "plan": "Its plan waits for the panel's vote.",
    "ask": "Task {task} of goal {first} waits for the panel's answer.",
    "handled": "Task {task} of goal {first} is with goal creation or the panel.",
    "failed": "Task {task} of goal {first} failed: a fix try runs by itself.",
    "run": "It is building and ends by itself.",
}
LINE_SKIP_PLAIN = "Boot: skipped, a goal is still in play (not stopped, not refused)."
LINE_WAITING_PLAN = "Boot: goal {goal} waits for approval: {approve}"
LINE_OR_PANEL = ", or the panel approves it after {n} agreeing shadow rows."
LINE_OR_PANEL_NOW = ", or the panel approves it at its next vote."
LINE_WAITING_SHADOW = "Boot: goal {goal} waits for the panel vote (shadow mode, no user); no command is needed from you."  # G-0666b
LINE_SKIP_NOTHING = "Boot: skipped, the main goal has no plannable queue row."
LINE_SKIP_CAP = ("Boot: skipped, the daily cap leaves no room (spent {spent} UU, the first goal needs {need} UU, "
                 "the cap is {cap} UU).")
LINE_SKIP_SPEND = "Boot: skipped, the spend could not be read."
LINE_UNPLANNED = ("Boot: goal {goal} was made but has no plan, so it is left unplanned and today's marker is removed: "
                  "fix the cause above, run `goal stop {goal}`, and the next slice starts a new first goal.")
LINE_STOPPED = ("Boot: goal {goal} was made but has no plan, so Boot stopped it (`goal stop {goal}`) and removed today's marker; "
                "the start still counts. The next slice starts a new first goal.")
LINE_STOP_FAILED = ("Boot: goal {goal} has no plan and `goal stop {goal}` ended with code {code}, so it is left unplanned: "
                    "run `goal stop {goal}` yourself.")
LINE_FAILED = "Boot: it failed ({name}: {why}), the slice goes on."
WHY_MAX = 120


def _marker_when(marker) -> str:
    """`made at HH:MM:SSZ` from the second line of the marker, or `its time was not recorded` (an older marker holds the date
    only). Names and a time; never an error text."""
    try:
        lines = Path(marker).read_text(encoding="utf-8").splitlines()
        if len(lines) > 1 and lines[1].startswith("at ") and len(lines[1]) <= 12:
            return "made " + lines[1]
    except (OSError, UnicodeError):
        pass
    return "its time was not recorded"


def _why(exc) -> str:
    """The first line of the message of a fault, short and safe to print. G-0363 (guide G-0337 p3): it goes through the scribe
    filter (`umwayi.scribe.scrub_message`: key shaped runs, Bearer words, emails, secret-like names, foreign paths), so the slice
    log and the builder's lines scrub the same way; at most WHY_MAX characters. Empty text gives `no message`."""
    from umwayi import scribe
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    text = scribe.scrub_message(text, WHY_MAX)
    return text if text else "no message"


def ceiling(environ=None) -> int:
    """The starts a day Boot may make: the constant, lowered by UMWAYI_BOOT_PER_DAY when that is a whole number from 0 to the
    constant. A larger number, a word or an empty value is ignored: the word can only make Boot stricter."""
    if testmode.on(environ):  # G-0534: a manual test run only; the word UMWAYI_TEST_MODE=1
        return testmode.LIFTED
    try:
        raw = str((environ or {}).get(ENV_PER_DAY, "")).strip()
        if raw.isdigit() and int(raw) <= BOOT_STARTS_PER_DAY:
            return int(raw)
    except (TypeError, ValueError):
        pass
    return BOOT_STARTS_PER_DAY


def hard_stop(environ=None) -> int:
    """BOOT_HARD_STOP_PER_DAY, or the lifted ceiling in test mode (G-0534)."""
    return testmode.ceiling(BOOT_HARD_STOP_PER_DAY, environ)


def read_count(root, today):
    """The starts Boot made today: 0 when the file is not there, None when it is there and is not a whole number or cannot
    be read (the caller then counts the ceiling as reached)."""
    path = Path(root) / MARKER_DIR / f"{COUNT_PREFIX}{today}"
    if not path.exists():
        return 0
    try:
        text = path.read_text(encoding="ascii").strip()
        return int(text) if text.isdigit() else None
    except (OSError, UnicodeError, ValueError):
        return None


def raise_count(root, today) -> bool:
    """One more start today. The file is written whole and renamed. Nothing in this module lowers it, and the removal of the
    day marker leaves it alone. False when it could not be written or read first."""
    count = read_count(root, today)
    if count is None:
        return False
    path = Path(root) / MARKER_DIR / f"{COUNT_PREFIX}{today}"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(f"{count + 1}\n", encoding="ascii")
        tmp.replace(path)
        return True
    except OSError:
        return False


def today_line(root, today, environ=None) -> str:
    """`Boot today: T of N starts, U UU planned`, printed at the start of every slice. An unreadable counter says so."""
    count = read_count(root, today)
    n = ceiling(environ)
    if count is None:
        return f"Boot today: the start counter could not be read, the ceiling is {n} starts"
    return LINE_TODAY.format(t=count, n=n, u=count * first_goal.PLAN_UU)


def _tell_owner(root, today, text, environ) -> None:
    """One notify a day when the ceiling is first met: a flag file keeps the second slice from sending it again. The text is
    fixed words and a number; the topic is never read here (deploy/notify.py keeps it)."""
    prefix = HARD_TOLD_PREFIX if text.startswith("Boot hard stop") else TOLD_PREFIX  # G-0399: the hard stop is told once a day too, on its own flag
    flag = Path(root) / MARKER_DIR / f"{prefix}{today}"
    if flag.exists():
        return
    try:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text(today + "\n", encoding="ascii")
        from deploy import notify
        notify.send(notify.Message(f"boot_ceiling:{today}", "owner", text), environ)
    except Exception:  # noqa: BLE001  a message about the ceiling never stops a slice
        pass


def start_argv(root: str, guide: str) -> list:
    """Same call as `first_goal.start_argv`, with the planning text of the driver."""
    argv = first_goal.start_argv(root, guide)
    return [BOOT_TEXT if a == first_goal.TEXT else a for a in argv]


def pick_guide(root, listed) -> str | None:
    """The first guide the project names, else the first claude-code agent of the root's agents.yaml."""
    for name in listed or ():
        if first_goal._NAME.fullmatch(str(name)):
            return str(name)
    from umwayi import agents
    for a in agents.load(Path(root)):
        if a.platform == "claude-code" and first_goal._NAME.fullmatch(a.name):
            return a.name
    return None


def settled_goal(root, name, g=None) -> bool:
    """G-0525: True for an approved goal that is not stopped and has nothing left that can move: every kept task is merged,
    failed or stopped (a halted goal, or a done one). A goal with a task that is queued, runs, is in review or needs the
    owner is in play. A goal that is not approved, or that cannot be read, is not settled. Gap rows (`gapfeed`) carry what
    a halted goal needs to goal creation, so it must not hold Boot. Reads only."""
    from umwayi import goalstate as gs
    try:
        g = g or gs.read_goal(Path(root), name)
        if not g.get("approved") or g.get("stopped"):
            return False
        states = [t["state"] for t in (gs.read_task(Path(root), name, i) for i in gs.list_tasks(Path(root), name))
                  if not t["dropped"]]
    except Exception:  # noqa: BLE001  closed: what cannot be read is in play
        return False
    return bool(states) and all(s in ("merged", "failed", "stopped") for s in states)


def no_goal_in_play(root) -> bool:
    """True when no goal is in play: none is approved, not stopped and unsettled (`settled_goal`; G-0525: a goal whose tasks are
    all merged, failed or stopped no longer holds Boot), and no goal that is not stopped and not refused waits for a plan or
    an approval."""
    from umwayi import goalstate as gs
    for name in gs.list_goals(Path(root)):
        g = gs.read_goal(Path(root), name)
        if g.get("stopped"):
            continue
        if g.get("approved"):
            if settled_goal(root, name, g):
                continue
            return False
        if not g.get("refused"):
            return False
    return True


def _words(agent):
    """(model, effort) of an agent as the approval takes them, or None. Never invented: a helper that picks its own model
    takes none; any other takes the model and the effort its own agents.yaml entry names."""
    from umwayi import goal as gl
    if agent.platform in gl.OWN_MODEL:
        return (None, None)
    if agent.model and agent.effort:
        return (agent.model, agent.effort)
    return None


def _pairs(root, guide):
    """The builder and tester pairs the driver may try, from the root's agents.yaml, without the guide."""
    from umwayi import agents
    usable = [(a.name, _words(a)) for a in agents.load(Path(root)) if a.name != guide and _words(a) is not None]
    return [(b, t) for b in usable for t in usable if t[0] != b[0]][:3]


def approve_planning(root, goal, guide, out) -> bool:
    """Ask `goal approve` as the panel does, with the roles of agents.yaml. The command asks the rules and refuses without
    their Yes. True when the goal is approved afterwards."""
    from deploy import panelstep
    from umwayi import goal as gl, goalstate as gs
    for (bname, (bmodel, beffort)), (tname, (tmodel, teffort)) in _pairs(root, guide):
        plan_uu = int(gs.read_goal(Path(root), goal)["plan_budget_uu"])
        ctx = panelstep._panel_ctx(root, lambda *a: None, "panel_approve")
        gl.dispatch(ctx, panelstep._Args(goal_command="approve", goal=goal, builder=bname, tester=tname, model=bmodel,
                                         effort=beffort, task_budget_uu=first_goal.TASK_UU,
                                         goal_budget_uu=first_goal.GOAL_UU if plan_uu <= first_goal.PLAN_UU else plan_uu,
                                         budget=(), keep=None, tester_model=tmodel or "", tester_effort=teffort or "",
                                         plan_hours=None, wait_hours=None, accept_proposed=None, turns=[]))
        if gs.read_goal(Path(root), goal).get("approved"):
            return True
    return False


def _plan_changes_no_file(root, goal) -> bool:
    """True only when the plan exists, has at least one task and lists no file for any task. Anything unclear is False."""
    from deploy import panelstep
    from umwayi import goal as gl, goalstate as gs
    if gs.read_goal(Path(root), goal).get("plan") is None:
        return False
    try:
        if not gl._packets(gl.make_ctx(root), goal):
            return False
        return panelstep._plan_files(root, goal) == []
    except Exception:  # noqa: BLE001  not shown is not approved
        return False


def _play_state(root, name, g):
    """G-0619: (state word of ADVICE, task id or "") of a goal in play. Read only; anything unreadable is `run`."""
    try:
        from umwayi import goalstate as gs
        if not g.get("approved"):
            return ("plan" if g.get("plan") is not None else "no plan"), ""
        found = {}
        for t in gs.list_tasks(Path(root), name):
            rec = gs.read_task(Path(root), name, t)
            st = rec.get("state")
            word = {"needs owner": "ask", "failed": "failed"}.get(st, "run")
            if word == "ask":  # G-0635: the loop says `Handled, no action for you` for a task whose gap row is with goal creation
                from umwayi import goal as gl
                if gl.handled_gap(Path(root), name, t, rec.get("reason")) is not None or gl.waiting_gap(Path(root), name, t, rec.get("reason")) is not None:
                    word = "handled"
            found.setdefault(word, t)
        for word in ("ask", "handled", "failed"):
            if word in found:
                return word, found[word]
    except Exception:  # noqa: BLE001  a line about a skip never breaks a skip
        pass
    return "run", ""


def skip_play_line(seen, shadow=False) -> str:
    """G-0619: the skip line of a goal in play, with the advice of its state. G-0686e: `shadow` uses the advice that names no command."""
    how = seen[2] if len(seen) > 2 and seen[2] else ("run", "")
    table = ADVICE_SHADOW if shadow is True else ADVICE
    return LINE_SKIP_PLAY.format(what=seen[0], advice=table.get(how[0], table["run"]).format(first=seen[1], task=how[1]))


def in_play_describe(root) -> str | None:
    """A short phrase naming the goals that are not stopped and not refused, and whether each has a plan or an approval, or
    None when none can be read. Names only. Used for the skip line."""
    try:
        from umwayi import goalstate as gs
        parts, first, how = [], None, None
        for name in gs.list_goals(Path(root)):
            g = gs.read_goal(Path(root), name)
            if g.get("stopped") or g.get("refused") or settled_goal(root, name, g):
                continue
            if first is None:
                first, how = name, _play_state(root, name, g)
            state = "approved" if g.get("approved") else ("has a plan that waits for approval" if g.get("plan") is not None
                                                          else "has no plan")
            parts.append(f"goal {name} ({state})")
        return (", ".join(parts[:3]), first, how) if parts else None
    except Exception:  # noqa: BLE001  a line about a skip never breaks a skip
        return None


def waiting_plan_of(root) -> str | None:
    """The first goal that is not stopped, not refused and not approved, and has a plan, or None. Read only (G-0383, Q-1114):
    a plan that waits keeps Boot from starting anything, so the slice says which one and how it is approved."""
    try:
        from umwayi import goalstate as gs
        for name in gs.list_goals(Path(root)):
            g = gs.read_goal(Path(root), name)
            if g.get("stopped") or g.get("refused") or g.get("approved"):
                continue
            if g.get("plan") is not None:
                return name
    except Exception:  # noqa: BLE001  a line about a skip never breaks a skip
        return None
    return None


def _shadow_on(root) -> bool:
    """G-0666b: True when the root's current module is Shadow mode. Closed: an unreadable file is False."""
    try:
        from umwayi import panelbackup
        return panelbackup.shadow_on(root) is True
    except Exception:  # noqa: BLE001
        return False


def waiting_line(goal, panel_approves=False, rows_needed=None, shadow=False) -> str:
    """The one line for a plan that waits: the goal id, the same approve line Boot prints for a new plan, and, for a project
    whose panel approves, how many agreeing shadow rows it still needs. It approves nothing.
    G-0666b (owner, 2026-12-25: shadow mode has no user): with `shadow` True no command is printed, the panel decides."""
    if shadow is True:
        return LINE_WAITING_SHADOW.format(goal=goal)
    line = LINE_WAITING_PLAN.format(goal=goal, approve=first_goal.approve_line(goal))
    if panel_approves and isinstance(rows_needed, int) and not isinstance(rows_needed, bool):
        return line + (LINE_OR_PANEL.format(n=rows_needed) if rows_needed > 0 else LINE_OR_PANEL_NOW)
    return line


def step(*, root, project_id, guides, panel_approves, daily_cap_uu, spent_uu, today, environ, kill_stopped, stop_asked,
         out, log, run, approve=None, plan_ok=None, plannable=None, no_goal=None, guide_of=None, goals_of=None,
         waiting_plan=None, rows_needed=None, open_mode=None, tell=None, stop=None) -> bool:
    """One try at the first goal. True when a goal was started. Every seam has a real default; a test passes fakes."""
    try:
        if str(environ.get(ENV, "")).strip() == "0" or kill_stopped or stop_asked:
            return False
        count, top = read_count(root, today), ceiling(environ)
        paused = str(environ.get(ENV_PAUSED, "")).strip() == "1"  # G-0396: counted and printed, not enforced, while the owner tests
        hard = hard_stop(environ)
        if count is not None and count >= hard:  # G-0399: the pause cannot lift this one
            out(LINE_HARD_STOP.format(n=hard))
            (tell or _tell_owner)(root, today, TEXT_HARD_STOP.format(n=hard), environ)
            return False
        if count is not None and count >= top and paused:
            out(LINE_CEILING_PAUSED.format(n=top, t=count))
        elif count is None or count >= top:  # G-0386: the hard ceiling comes before every other skip; open mode cannot lift it
            out(LINE_SKIP_COUNT if count is None else LINE_SKIP_CEILING.format(n=top))
            (tell or _tell_owner)(root, today, TEXT_CEILING.format(n=top), environ)
            return False
        marker = Path(root) / MARKER_DIR / f"boot-{today}"
        if DAY_LIMIT and marker.exists():  # G-0384: the owner turned the day limit off; the marker is still written
            out(LINE_SKIP_MARKER.format(marker=marker.name, when=_marker_when(marker)))
            return False
        if not (no_goal or no_goal_in_play)(root):
            seen = in_play_describe(root)
            out(skip_play_line(seen, shadow=_shadow_on(root)) if seen else LINE_SKIP_PLAIN)
            waits = (waiting_plan or waiting_plan_of)(root)
            if waits:  # G-0383 (Q-1114): a plan that waits is said again each slice, with its approve line; nothing is approved
                out(waiting_line(waits, panel_approves, rows_needed, shadow=_shadow_on(root)))
            return False
        if (plannable or maingoal.plannable)(root) <= 0:
            out(LINE_SKIP_NOTHING)
            return False
        if spent_uu is None:  # a missing spend is not a free pass, in open mode too: nothing is known, so nothing starts
            out(LINE_SKIP_SPEND)
            return False
        if not (testmode.on(environ) or (open_mode or _open_mode)(root)) and spent_uu + first_goal.TOTAL_UU > daily_cap_uu:  # G-0384: follows open mode as over_cap does
            out(LINE_SKIP_CAP.format(spent=spent_uu, need=first_goal.TOTAL_UU, cap=daily_cap_uu))
            return False
        guide = (guide_of or pick_guide)(root, guides)
        if guide is None:
            out(LINE_NO_GUIDE)
            return False
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(today + "\n" + time.strftime("at %H:%M:%SZ", time.gmtime()) + "\n", encoding="utf-8")
        if not raise_count(root, today):  # counted before the start, so a start whose plan fails still counts
            out(LINE_SKIP_COUNT)
            return False
        out(LINE_START.format(plan=first_goal.PLAN_UU, goal=first_goal.GOAL_UU))
        before = set((goals_of or _goals)(root))
        code = run(start_argv(str(root), guide))
        added = [g for g in (goals_of or _goals)(root) if g not in before]
        goal = added[-1] if added else None
        out(f"Boot: the goal command ended with code {code}" + (f", goal {goal}." if goal else "."))
        if goal is not None and code != 0:  # the planning run did not start or ended early: there is no plan to approve
            out(LINE_NO_PLAN.format(code=code))
            try:  # the try failed before a plan: it must not block a retry the same day, once the cause is fixed
                marker.unlink()
            except OSError:
                pass
            if stop is None:
                out(LINE_UNPLANNED.format(goal=goal))
            else:  # G-0397 (Q-1137): Boot stops its own goal when no plan was made: `goal stop` only makes things safer
                stopped = stop(first_goal.start_argv(str(root), "x")[:5] + ["goal", "stop", goal])
                out(LINE_STOPPED.format(goal=goal) if stopped == 0 else LINE_STOP_FAILED.format(goal=goal, code=stopped))
            failurectx.note(root, "boot_stop", goal=goal, cls="no_plan", code=code)  # G-0400 (Q-1154)
            return True
        if goal is None or panel_approves:
            return goal is not None  # the panel approves, as it does for every plan of this project
        if (plan_ok or _plan_changes_no_file)(root, goal) and (approve or approve_planning)(root, goal, guide, out):
            log(f"Boot: goal {goal} approved by the driver, planning only, no file changed",
                "the plan listed no file for any task and `goal approve` answered through the owner's rules",
                "Nothing else was changed by this entry.")
            out(f"Boot: goal {goal} approved by the driver, planning only, no file changed.")
        else:
            out(LINE_WAITS)
            out(f"Boot: approve it yourself: {first_goal.approve_line(goal)}")
        return True
    except Exception as e:  # noqa: BLE001  the first goal never stops a slice
        out(LINE_FAILED.format(name=type(e).__name__, why=_why(e)))
        return False


def _open_mode(root) -> bool:
    """True when the root's units.yaml turns open mode on, the call `Driver.over_cap` makes. Unreadable is closed."""
    from umwayi import budget
    return budget.open_mode(root)


def _goals(root):
    from umwayi import goalstate as gs
    return list(gs.list_goals(Path(root)))
