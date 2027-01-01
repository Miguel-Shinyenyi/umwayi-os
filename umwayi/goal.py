"""Implements the `umwayi goal` commands that start, show, approve, run, answer, publish, fix and stop a goal, as thin calls into the goal modules.

Goal orchestration (W9.8): the `umwayi goal` commands start, show, approve, run, status, answer, merged, stop, report,
publish (goal publish step 3: it calls `umwayi/goalpush.py`, the one place that pushes), fix --read (G-0017: it
prints the try 1 fix packet of `umwayi/goalfix.py` and writes nothing), fix --run (G-0047 T-03: one fix try of a
failed task, by `goalrun.run_fix_try`) and sync (it records merged pull requests and publishes the oldest task in review
through publish when no pull request is open).

The commands are thin. They read the arguments, check the terminal for the owner commands, call the guard of W19.1,
and then call `umwayi/goalstate.py` (the records) and `umwayi/goalrun.py` (the supervisor, the only code that starts a
process). Nothing here starts a second process, opens a network connection or runs git itself: every git question goes
through `goalrun` or, for the worktrees of a goal that `stop` ended, `goalworktree`, which ask `goalgit`. The one exec is
`loop` replacing itself with a new `goal loop` (G-0135).

Exit codes (W9.R3.2), never 1:
  start                      0 a plan was made and waits for approval; 2 No, a refused or invalid plan, an error;
                             3 Ask me first (the rules, the kill switch, the budget, the plan lock, the run lock of
                             `agent run`, the goal lock)
  show, status, report       0 printed; 2 an unexpected error
  approve, answer, merged,   0 done; 2 refused (expired, not a terminal, not the right state, a failed check;
  stop, accept-plan           nothing changed) or an unexpected error
  run                        0 the loop ended and no task failed or was stopped; 2 a task failed or was stopped, or an
                             error; 3 a task needs the owner, the kill switch is on, the budget or a lock refused
  loop                       0 the goal was stopped or is done (every task merged); 2 a task failed or was stopped, or an
                             error; 3 the kill switch, the guard, a rule or a budget said Ask me first; 64 usage
  loop all                   0 every task of every approved goal that is not stopped is merged; 2 only goals with a failed
                             or stopped task remain, or an error; 3 and 64 as loop
  publish                   0 the task branch was pushed (no pull request is opened); 2 No (a No rule, a task not in
                             review, a moved branch, another origin, a refused or failed push, an entry not written,
                             a merge tool that did not exit 0 on a branch behind origin/main);
                             3 Ask me first (no Yes rule, an Ask me first rule, the kill switch on or unknown, a merge
                             conflict that is not resolved)
  fix --read                 0 printed; 2 a task that is not failed or needs owner, a record that cannot be read, no
                             such goal; nothing is written in any case
  sync                       0 done, nothing to do, or a pull request is still open; 2 refused (no terminal, origin is
                             not the repo on GitHub, a publish that said No); 3 Ask me first (the kill switch, an answer
                             of GitHub that cannot be read, a publish that asked first); never merges or marks ready
  fix --run                  0 one fix try ran and ended passed or failed; 2 a task that is not failed (no try starts),
                             or a try that ended with no result; 3 the third failed try (fix_cap), or Ask me first
                             (the guard, the kill switch, a rule, the budget, the goal lock); 64 also both --read and --run
  next                       as start; also 2 when queue.md has no open task row (no goal is made)
  any                      64 usage or a config error (publish, sync: a bad goal id, task id or repo, a missing --repo)
A command with both a 2 and a 3 reason gives 2. A crash is 2 and prints no exception text.

Time: `time.time()` is read once per command and passed in; the date of an entry is the election clock (the latest of
the system date and the newest logbook date), so a clock set back never revives an approval.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import types
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from umwayi import agents, anyproject, budget, enforce, fsutil, goalbudget, goaldocs, goalgit as gg, goallog
from umwayi import goalclaim, goalpacket as gp, goalrun as gr, goalstate as gs
from umwayi import gapfeed, goalfix, goalpropose as gpr, needsyou, queuedecide, roundloop, saidmemo
from umwayi import goalwatch as gw, guidance, kill, logbook, rules, taskqueue, units
from umwayi import goalwhy, goalworktree, refusalnote, roleseats, routeplatform
from umwayi import scribe
from umwayi.errors import ConfigError, UmwayiError, UsageError

OK, NO, ASK, USAGE = 0, 2, 3, 64
RECORD_RETRY_S = 3  # G-0713c (E39-32): the wait before a plan that ended on `record` (the logbook lock) is run once more on the same goal
NOT_A_TERMINAL = ("This is an owner command: it needs a terminal on standard input and output, so it was refused "
                  "and nothing changed (exit 2).")
NOT_LOGGED = ("The panel's Yes to this action was not given: it could not be logged ({why}), so the rules answer "
              "Ask me first. Nothing changed (exit 2).")  # E38-16: before, this read as the terminal sentence above
QUIET_S = 5 * 60
_GOAL = re.compile(r"^G-[A-Z]?\d{4,}$")
_TASK = re.compile(r"^T-\d{2}$")
_BUDGET_ARG = re.compile(r"^(T-\d{2})=(\d{1,9})$")
_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
REPORT_MAX = 64 * 1024


class Refused(UmwayiError):
    """A refusal of an owner command or of `start`: exit 2, with a fixed sentence, nothing changed."""


class AskFirst(UmwayiError):
    """Ask me first: exit 3."""


REFUSAL_WORD = "refused"  # Auto-8: the fixed word of the one logbook entry of an answer or merge command that the
# panel ran (not a person) and that is refused or fails


def _note_panel_refusal(ctx, source, goal, task):
    """Auto-8: one logbook entry for an answer or merge command run by the panel (not a person) that is refused or
    fails: the fixed refusal word, the goal, the task, and nothing else (no helper text). Best effort: a logbook that
    cannot be written does not mask the refusal or failure itself."""
    try:
        _need_goal(goal)
        _need_task(task)
        logbook.append(ctx.root, logbook.Entry(ctx.when, source, f"{REFUSAL_WORD} {goal} {task}", "none", "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass


# ----------------------------------------------------------------------------------------------- the context


def _is_terminal():
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError, OSError):
        return False


@dataclass
class Ctx:
    """What a command reads from outside. A test replaces any piece. `now` is read once; `env` makes the supervisor's
    environment (goalrun.Env) for the commands that run it."""
    root: Path
    now: int
    out: object
    err: object
    tty: object = _is_terminal
    gate: object = None
    panel: object = None  # G-0256: `panel_approve` or `panel_answer` when the panel's two judges agreed (deploy/panelstep.py)
    env_kw: dict = field(default_factory=dict)

    @property
    def when(self):
        day = datetime.fromtimestamp(self.now, timezone.utc).strftime("%Y-%m-%d")
        return rules.election_clock(self.root, day)

    def env(self):
        # owner, 2026-12-13: the guide's check runs beside the tester. UMWAYI_REVIEW_BESIDE=0 puts it after, as before.
        kw = dict(out=self.out, review_beside=os.environ.get("UMWAYI_REVIEW_BESIDE", "1") != "0")
        if self.gate is not None:
            kw["gate"] = self.gate
        kw.update(self.env_kw)
        return gr.Env(self.root, **kw)

    def say(self, *lines):
        for line in lines:
            self.out(line)

    def warn(self, *lines):
        for line in lines:
            self.err(line)


def make_ctx(root, out=None, err=None, now=None, **kw):
    out = out or (lambda s: sys.stdout.write(s + "\n"))
    err = err or (lambda s: sys.stderr.write(s + "\n"))
    return Ctx(Path(os.path.realpath(root)), int(time.time() if now is None else now), out, err, **kw)


# ----------------------------------------------------------------------------------------------- shared steps


def _need_goal(goal):
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal)):
        raise UsageError("goal: a goal id is G- and four or more digits")
    return goal


def _need_task(task):
    if not (isinstance(task, str) and _TASK.fullmatch(task)):
        raise UsageError("goal: a task id is T- and two digits")
    return task


def _exists(ctx, goal):
    if goal not in gs.list_goals(ctx.root):
        raise Refused(f"There is no goal {goal} in this root. Nothing changed.")


def _owner(ctx, panel=None):
    """W9.R2.6 and W9-Q9: approve, answer and merged need a terminal on standard input and output.

    G-0256 (owner, 2026-12-12): `approve` and `answer` are also allowed with no terminal when the caller is the panel
    (`ctx.panel` names the action) and the owner's rules answer Yes to that action at this moment, with the entry
    written. With no such Yes rule the answer is Ask me first and the command is refused as before. `sync` never takes
    this way. `merged` takes it only as `panel_merged` and only with `--commit` (the owner, 2026-12-12, Q-0238): the
    command still refuses a commit that is not on the local main, so only a merge that really happened can be recorded."""
    if ctx.tty():
        return
    if panel is not None and ctx.panel == panel.get("type"):
        if _panel_yes(ctx, panel):
            return
        why = getattr(ctx, "panel_why", None)
        if why:
            raise Refused(NOT_LOGGED.format(why=why))
    raise Refused(NOT_A_TERMINAL)


def _panel_yes(ctx, action) -> bool:
    """True only for an exact Yes of the rules to the panel's action, no autonomy on it, and its logbook entry written."""
    import json
    if kill.stopped(kill.state(ctx.root)):  # the rules gate only records the switch; here it stops the panel
        return False
    try:
        decision, logged = rules.check_and_log(json.dumps(action), ctx.root / "rules.yaml", ctx.root, ctx.when,
                                               kill_state=kill.state(ctx.root))
    except UmwayiError:
        return False
    if logged is not True and decision.answer != rules.NO:  # a Yes that lost its entry became Ask me first (rules.check_and_log)
        ctx.panel_why = " ".join((decision.reason or "the entry was not written").split())[:200]
    return decision.answer == rules.YES and decision.autonomy is None and logged is True


def _guard(ctx):
    """W19.1: the guard runs before the command does anything else. Without a task record it checks guidance.yaml
    (a malformed file is 64, a missing file or a changed source is Ask me first)."""
    r = guidance.guard(ctx.root, None)
    if r.code != 0:
        raise AskFirst(" ".join(r.lines))


def _tamper_check(ctx):
    """The logbook is read with its tamper checks and the `umwayi goal` entries are parsed strictly (W9.R18.3). Either
    failing stops every goal command that writes, with exit 2."""
    logbook.read_checked_chain(ctx.root)
    gs.view(ctx.root)


def _housekeeping(ctx, holding=False, supervisor=False):
    """Before a writing command does its own work: repair the files from the logbook (W9.R13.5), deny what has expired
    (W9.R9.5), find a lost supervisor (W9.R19.5) and remove the worktree of a plan that was just denied.

    G-0063: a run holds the run lock, not the goal lock, so a task that is running while the run lock is held belongs to a live
    supervisor and is never marked lost. `supervisor=True` says the caller holds the run lock itself, so a running task is lost.

    G-0120: the run lock is probed only when a task is running, because the probe holds it for a moment and a task run that
    starts just then would be refused."""
    gs.repair(ctx.root, when=ctx.when, now=ctx.now)
    notes = []
    for goal, task in gs.deny_expired(ctx.root, when=ctx.when, now=ctx.now, notes=notes):
        if not task:
            gr.remove_plan_worktree(ctx.env(), goal)
    for line in notes:  # Q-1437: one named line per ask renewed once and per ask that ended after its renewal
        ctx.say(line)
    if supervisor or (gs.find_lost(ctx.root, holding=True) and gr.run_free(ctx.root)):
        lost = gs.mark_lost(ctx.root, when=ctx.when, now=ctx.now, holding=holding)
        for g, t, words in gs.LOST_MISMATCH:  # Q-1988: a lost task whose file and logbook disagree is left alone, and the line says so
            ctx.say(f"Goal {g} task {t} is left as it is: {words}.")
        taskqueue.add_lost(ctx.root, gs.stopped_of(ctx.root, lost), ctx.when)  # a task that goes on needs no row


def _per_day(ctx):
    return units.load(ctx.root, ctx.when).limits["per_day"]


def _per_run(ctx):
    return units.load(ctx.root, ctx.when).limits["per_run"]


# ----------------------------------------------------------------------------------------------- start and show


def plan_not_started_line(ctx, goal, word) -> str:
    """The warning for a planning run that did not start and asks. In shadow mode (G-0681b, N7-B4) there is no user to ask: the queue row stays
    and the next plan pass starts it again. Outside it the line is the old ask first line."""
    if _shadow_run(ctx):
        return f"The planning run of goal {goal} did not start ({word}). Nothing was planned; the queue row stays and the next plan pass tries again."
    return f"{rules.ASK}: the planning run of goal {goal} did not start ({word}). Nothing was planned."


def _unstarted_goal(ctx, text, guide, plan_budget_uu, guide_model, guide_effort):
    """G-0726c (Q-1822, E49-16, e2e49: the planning run of G-M0177 to G-M0184 `did not start (main_behind_origin)`, 8 goal ids for 4 rows):
    the goal id of an earlier `start` with this very text whose planning run never began, or None. Such a goal has its goal.json and nothing
    else (no plan, no refusal, no stop, no file of a run), the same guide, budget, model and effort. Its text is the row's, so a retry for
    the row plans it again and takes no new id, as a CI system retries the same job. The caller holds the plan lock, so no planning run is
    in flight. Reads only; an unreadable goal is not taken."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest() if isinstance(text, str) else None
    for name in sorted(gs.list_goals(ctx.root), key=gs.goal_key):
        try:
            g = gs.read_goal(ctx.root, name)
            files = {p.name for p in gs.goal_dir(ctx.root, name).iterdir()}
        except (UmwayiError, OSError):
            continue
        if (g.get("text_sha256") == digest and g.get("plan") is None and not g.get("approved") and not g.get("stopped") and not g.get("refused")
                and files <= {"goal.json"} and g.get("guide") == guide and g.get("plan_budget_uu") == plan_budget_uu
                and g.get("guide_model", "") == guide_model and g.get("guide_effort", "") == guide_effort):
            return name
    return None


def start(ctx, text, guide, plan_budget_uu, guide_model="", guide_effort=""):
    """`goal start TEXT --guide NAME --plan-budget-uu N`: make the goal and run the guide once (W9.R5.1 to W9.R5.4)."""
    if guide_model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,64}", guide_model):
        raise UsageError("goal start: --guide-model is a model word of 1 to 64 letters, digits and ._:/-")
    if guide_effort and guide_effort not in gp.EFFORTS:
        raise UsageError("goal start: --guide-effort is one of " + ", ".join(gp.EFFORTS))
    _guard(ctx)
    if kill.stopped(kill.state(ctx.root)):  # W9.R7.1: before anything is made
        raise AskFirst(f"{rules.ASK}: {kill.reason(kill.state(ctx.root))} Nothing was made or started.")
    if gr.worktrees_full(ctx.root) and not gr.free_worktrees(ctx.root) and gr.worktrees_full(ctx.root):  # G-0681a: no goal id is taken for a plan that cannot start
        raise AskFirst(f"{rules.ASK}: the planning run did not start (worktree_cap: eight worktrees exist and none could be given back). "
                       "No goal was made and no id was used.")
    if goalbudget.plan_budget_problem(plan_budget_uu, _per_run(ctx)):
        raise Refused(f"--plan-budget-uu must be a whole number from 1 to limits.per_run ({_per_run(ctx)} UU). "
                      "Nothing was made.")
    agents.find(agents.load(ctx.root), guide)  # a name that is not in agents.yaml is a usage error (64)
    if callable(text):  # `goal next`: the text is read only after the checks above have passed
        text = text()
    env = ctx.env()
    if gr.plan_wanted(ctx.root):  # Q-1991 (e2e65): the update of `main` needs the plan lock that this start would take; a planning start waits its turn
        raise gs.GoalLockBusy("the update of main waits for the plan lock, so no planning run starts now "
                              f"({gr.PLAN_WANT_REL}, at most {gr.RUN_WANT_MAX_S} s). Nothing was made.")
    with gr.plan_lock(ctx.root):  # G-0120: one planning run per root; a task run may go beside it
        with gr.waited_goal_lock(ctx.root, env.sleep):  # let go before the guide starts
            _tamper_check(ctx)
            _housekeeping(ctx, holding=True)
            goal = _unstarted_goal(ctx, text, guide, plan_budget_uu, guide_model, guide_effort)  # G-0726c (Q-1822): a goal whose planning run never began is tried again
            again = goal is not None
            try:
                if not again:
                    goal = gs.start_goal(ctx.root, text, guide, plan_budget_uu, when=ctx.when, now=ctx.now,
                                         guide_model=guide_model, guide_effort=guide_effort)
            except gs.RecordFailed:
                raise
            except gs.GoalError as e:
                raise Refused(f"{str(e).rstrip('.')}. Nothing was made.") from None
        if again:
            ctx.say(f"Goal {goal} is tried again: its planning run did not begin before, so no new goal id is used. The guide {guide} plans it now.")
        else:
            ctx.say(f"Goal {goal} made. The guide {guide} plans it now.")
        o = gr.run_plan(env, goal)
        if o.exit != OK and o.word == "record":
            # G-0713c (E39-32, e2e39 G-M0148: "planned" in 1 s, then `refused (record)`, the guide never asked, the goal id used): the logbook lock ended the plan
            # before it began. Once more, on the same goal, after a short wait; no new goal id is made for the same row.
            ctx.say(f"Goal {goal}: the plan could not write its record (logbook lock). It is tried once more on this goal, in this pass; no new goal is made.")
            try:
                gr.remove_plan_worktree(env, goal)
            except Exception:  # noqa: BLE001  a leftover worktree is a note, the retry goes on
                pass
            env.sleep(RECORD_RETRY_S)
            o = gr.run_plan(env, goal)
    if o.exit == OK and _panel_decides_plan(ctx, goal):  # G-0635: the wording follows the panel's state
        ctx.say(f"Goal {goal} has a plan that waits for the panel, which decides first. Read it with: umwayi goal show {goal}")
        _print_show(ctx, goal)
        return OK
    if o.exit == OK:
        ctx.say(f"Goal {goal} has a plan that waits for you. Read it with: umwayi goal show {goal}",
                f"Approve it with: umwayi goal approve {goal} --builder NAME --tester NAME --model M --effort E "
                "--task-budget-uu N --goal-budget-uu N")
        _print_show(ctx, goal)
        return OK
    word = o.word or "refused"
    try:
        g = gs.read_goal(ctx.root, goal)
        if g["refused"] and g["refused"] == word:
            word = _refused_words(g, ctx)  # W55b: a refused context entry says where and why
    except UmwayiError:
        pass
    if o.exit == ASK:
        ctx.warn(plan_not_started_line(ctx, goal, word))
    else:
        tail = "The goal stays without packets; start a new goal."
        try:
            if word.startswith("budget:") and (gs.goal_dir(ctx.root, goal) / gs.KEPT_PLAN_REL).exists():
                tail = (f"The kept plan waits; run umwayi goal accept-plan {goal} to put it up for approval at its cost.")
        except UmwayiError:
            pass
        try:
            g = gs.read_goal(ctx.root, goal)
            turns = (f" The guide used all {g[gs.REFUSED_REQUESTS_KEY]} of its turns."
                     if g.get(gs.REFUSED_MAX_TURNS_KEY) is True
                     and isinstance(g.get(gs.REFUSED_REQUESTS_KEY), int)
                     and not isinstance(g.get(gs.REFUSED_REQUESTS_KEY), bool) else "")
        except UmwayiError:
            turns = ""
        ctx.warn(f"No: the plan of goal {goal} was refused ({word}).{turns} {tail}")
        why = refusalnote.cause_of(ctx.root, goal)  # Q-1256, Q-1257: the agent, the platform and the cause, in one fixed form
        if not why and o.word == "unlogged" and getattr(o, "note", ""):  # G-0716r (E42-09, e2e42 G-M0163): the word alone hid a logbook failure
            from umwayi import scribe
            why = f"the rules check of the plan start could not be logged: {scribe.scrub_message(o.note)}"
        if why:
            ctx.warn(f"Refused plan of goal {goal}: {why}")
        try:  # G-0524: an unproven guide whose plan was refused is out as a guide for 4 hours; its round is not used up
            line = roleseats.mark_guide_out(ctx.root, gs.read_goal(ctx.root, goal).get("guide"), o.word or "refused")
            if line:
                ctx.say(line)
        except UmwayiError:
            pass
    return o.exit


_ROW_OF = re.compile(r"Plan the queue task (Q-[A-Z]?\d{4,}):")
_ALSO_OF = re.compile(r"Also answered by this goal: ((?:Q-[A-Z]?\d{4,}(?:, )?)+)")  # G-0715h (Q-1636, E40-09b)
ALSO_MAX = 3  # G-0715h: the rows that one goal answers besides its own row (the goal text is at most `gs.MAX_TEXT` characters)
_NAMED_PATH = re.compile(r"(?<![\w./-])((?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_.-]+\.(?:md|py|yaml|yml|json|txt|html|js|ts|sh))(?![\w/-])")


def named_paths(row) -> tuple:
    """G-0714d (E40-09, e2e40: two scan rows on docs/enforce-audit-design.md became goals G-M0154 and G-M0155 in 2 minutes): the repo paths a row
    names in its title and text, at most 6, in the order they appear. A path of the plain form `folder/name.ext` only; no file is read.
    G-0715h: moved here from `goalloop` so goal creation can group the rows of one file."""
    found = []
    for text in (getattr(row, "title", ""), getattr(row, "text", ""), getattr(row, "body", "")):
        for m in _NAMED_PATH.finditer(text if isinstance(text, str) else ""):
            if m.group(1) not in found:
                found.append(m.group(1))
    return tuple(found[:6])


def _row_goals(ctx) -> dict:
    """Queue row id -> the goals that `goal next` planned from it, oldest first (read from each goal's text). G-0715h (Q-1636): a goal that
    answers more rows (`Also answered by this goal: Q-a, Q-b`) is listed under each of them, so the second row of one file is in work, merged
    or refused with the goal of the first."""
    found = {}
    for name in gs.list_goals(ctx.root):
        try:
            g = gs.read_goal(ctx.root, name)
        except UmwayiError:
            continue
        text = g["text"] if isinstance(g.get("text"), str) else ""
        m = _ROW_OF.match(text)
        if m:
            found.setdefault(m.group(1), []).append((name, g))
            also = _ALSO_OF.search(text)
            for other in (re.findall(r"Q-[A-Z]?\d{4,}", also.group(1)) if also else ()):
                if other != m.group(1):
                    found.setdefault(other, []).append((name, g))
    return found


def also_rows(ctx, row, opened, planned, module=None) -> list:
    """G-0715h (Q-1636, E40-09b, e2e40: scan rows Q-M0097 and Q-M0120 both named docs/enforce-audit-design.md and became two goals, G-M0154 and
    G-M0155, two minutes apart): the other open scan rows that name a file this row names and have no goal yet, at most `ALSO_MAX`, oldest
    first. One goal answers them all. A merge queue does the same: it groups the changes that touch one thing into one build. A gap row, a
    question for the owner and a row of another module are never grouped; a gap row keeps its own twin rule (`_twin_in_work`). Reads only."""
    if gapfeed.MARK in row.title or gapfeed.BLOCKED_WORD in row.title:
        return []
    mine = set(named_paths(row))
    if not mine:
        return []
    out = []
    for other in opened:
        if other.id == row.id or len(out) >= ALSO_MAX:
            continue
        if gapfeed.MARK in other.title or gapfeed.BLOCKED_WORD in other.title or taskqueue.asks_the_owner(other.title):
            continue
        if module is not None and not _row_of_module(other, module):
            continue
        if planned.get(other.id):
            continue  # it has a goal already: it is in work, merged or on its own rounds
        if mine & set(named_paths(other)):
            out.append(other)
    return out


def _main_module(root) -> str | None:
    """Muse try 6, step 3 (Q-0554): the module the root's main goal names, if it names one.

    The first line that is not empty under the heading `## Current module` in `main-goal.md` (the heading matched
    without regard to case, the text up to the next heading) scopes planning to rows of that module (the plan lane
    plans only their rows). The name may be several words (for example `Shadow mode`). A missing or unreadable file,
    a missing heading, or an empty part means no module, so every row may be planned."""
    try:
        text = Path(root, "main-goal.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line, re.IGNORECASE) is None:
            continue
        for later in lines[i + 1:]:
            if re.match(r"\s*#{1,6}(\s|$)", later):
                return None
            name = later.strip().strip("`\"'")
            if name:
                return name
        return None
    return None


def _module_mark(module) -> str:
    """Muse try 6, step 3 (Q-0554): how a row title marks the module: the first word of the module name and a colon
    (for example `Shadow:` for `Shadow mode`)."""
    return f"{module.split()[0]}:"


def _gap_first(row) -> bool:
    """G-0694b (e2e35 S3-02): True for a row that goal creation takes before any other: a gap row, and the merged `gap_rows_blocked` row that every
    blocked waiter points to (it blocks others, so it goes first). Priority with the oldest first inside a kind, as a scheduler runs the item others wait on."""
    return gapfeed.MARK in row.title or gapfeed.BLOCKED_WORD in row.title


def _gap_task_done(ctx, row) -> str | None:
    """G-0706c (NEW-A-02, e2e37 lines 407 and 424: goals G-M0135 and G-M0136 were made for rows whose guide then found the work done): `merged` or
    `dropped` when the task that a gap row names (`G T parked as W` or `G T gap_rows_blocked`) is already merged or dropped, else None. No record
    of the task, or any doubt, is None (the parking of stale rows handles a goal that is gone). Reads only; never raises."""
    try:
        if gapfeed.MARK not in row.title and gapfeed.BLOCKED_WORD not in row.title:
            return None
        parts = row.title.split()
        if len(parts) < 3 or not (gapfeed._ID[0].match(parts[0]) and gapfeed._ID[1].match(parts[1])):
            return None
        t = gs.read_task(ctx.root, parts[0], parts[1])
        return "dropped" if t["dropped"] else "merged" if t["state"] == "merged" else None
    except Exception:  # noqa: BLE001
        return None


def _files_on_main(root, files) -> str | None:
    """The tip of `main` (12 characters) when every plain file in `files` is in that commit, else None. Reads git only; any doubt is None."""
    try:
        sha = gg.read_base(root)
        if not files:
            return None
        for f in files:
            if not gg.file_in_commit(root, sha, f):
                return None
        return sha
    except Exception:  # noqa: BLE001
        return None


def _task_work_on_main(root, goal, task, files) -> str | None:
    """N-43 (audit 5, B1): the tip of `main` (as `_files_on_main`) when every file in `files` has, on that tip, the same content as on the tip of the
    task's own branch (equal git blobs) and the branch changed at least one of them since its merge base with main, else None. A name on main is no
    proof for a file the task edits. A missing branch, blob or any git error is None."""
    try:
        sha = _files_on_main(root, files)
        if sha is None:
            return None
        branch = gg.task_branch(goal, task, gg._prefix(root))
        if not all(gg.same_on_branch_and_main(root, branch, sha, f) for f in files):
            return None
        # N44 (R2): equal content is proof only when the branch really changed a listed file (a squash merge); a branch that never touched them proves nothing.
        return sha if any(gg.branch_changed_file(root, branch, sha, f) for f in files) else None
    except Exception:  # noqa: BLE001
        return None


def _task_events(root, goal, task):
    """G-0710a: the events of the task's own log; an unreadable log reads as none."""
    try:
        return goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]
    except Exception:  # noqa: BLE001
        return []


def close_satisfied(ctx, goal, task) -> bool:
    """G-0706c (NEW-C-06, e2e37 lines 160 to 166: G-M0083 got a 168 s builder run for a task the earlier run had found already satisfied, and the goal
    was not closed): a `failed` task whose last cause is `already_done` (a build that changed nothing, every file the task lists there, every check that
    umwayi can run passing) is re-checked against `main` with git alone: when every plain file the task lists is in the tip of `main`, the task is
    recorded `merged (observed)` with that commit and no builder runs, as a task whose pull request was merged after it failed (`failed` to `merged`,
    Q-0592). G-0710a (E38-03): the reason word of the task may be any but a tester or check failure, no failed check may be recorded, and the files may
    be on the tip of main only (a task branch alone is no merge). Returns True when the task was closed. Anything unreadable is False and the fix try starts as before. Never raises."""
    try:
        t = gs.read_task(ctx.root, goal, task)
        if t["state"] != "failed" or t["dropped"]:
            return False
        tv = gs.view(ctx.root).get(goal)
        if tv is None or tv.tasks.get(task) is None or tv.tasks[task].cause != "already_done":
            return False
        packet = gp.packet_from_dict(t["packet"])
        # G-0710a (E38-03): an already_done try of a task that failed a tester or check keeps that reason (`failed (tests)`), so the reason is
        # no longer `empty`. The task closes unless a check failure is recorded: the reason word, or a check the tester called fail or unclear
        if t["reason"] in gr.UNTRUSTED_REASONS or goalfix.bad_checks(_task_events(ctx.root, goal, task), len(packet.checks)):
            return False
        own = tuple(_project_own(ctx.root, goal, task))
        files = [f for f in packet.files if isinstance(f, str) and f and f not in own]
        if not files or any(f.endswith("/") for f in files):
            return False  # a folder entry or nothing listed cannot be proved by name
        sha = _files_on_main(ctx.root, files)  # G-0710a: main only; files on the task branch alone are no merge, so that task keeps its counted try
        if sha is None:
            return False
        lock = _locked(ctx)
        try:
            gs.change_state(ctx.root, goal, task, "merged", "observed", when=ctx.when, now=ctx.now, commit=sha)
        finally:
            lock.__exit__(None, None, None)
        ctx.say(f"Goal {goal} task {task}: the task is already satisfied on main (every file it lists is in commit {sha[:12]}), so it is closed as merged "
                "(observed) and no builder runs.")
        try:
            gr.cleanup_merged(ctx.env(), goal, task, "observed")
        except Exception:  # noqa: BLE001  the tree is cleaned up later
            pass
        return True
    except gs.RecordFailed:
        raise
    except Exception:  # noqa: BLE001  any doubt keeps the fix try
        return False


def _row_of_module(row, module) -> bool:
    """Muse try 6, step 3 (Q-0554): True when the queue row is of the module: its title starts with the first word
    of the module name and a colon, without regard to case (`Shadow: ...` for `Shadow mode`), or its title or
    recommendation holds the whole module name, without regard to case. Nothing else matches."""
    lowered = module.lower()
    title = (row.title or "")
    if gapfeed.MARK in title or gapfeed.BLOCKED_WORD in title:
        return True  # G-0506: a gap of a task (`gapfeed`) names no module, and is of every module: a module must not hide it from goal creation. G-0694b (e2e35 S3-02): the merged `gap_rows_blocked` row is one too, or Q-M0204 never moved
    rec = (row.recommendation or "")
    if title.lower().startswith(_module_mark(module).lower()):
        return True
    return lowered in title.lower() or lowered in rec.lower()


def _split_goals(ctx, goals):
    """G-0524: (counted, free). `free` holds the refused plans of a guide whose platform has no proven plan
    (`roleseats.GUIDE_PROVEN`), at most ROUNDS of them per row: they do not use up a goal creation round, the next guide plans
    the row again. `counted` holds every other goal."""
    try:
        plat = {a.name: a.platform for a in agents.load(ctx.root)}
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return goals, []
    spare, kept, free = roundloop.ROUNDS, [], []
    for name, g in goals:
        if spare > 0 and is_ghost(ctx, g):  # G-0681c: a start that made no plan (no worktree free) is no round
            spare -= 1
            free.append((name, g))
            continue
        if spare > 0 and g.get("refused") and roleseats.round_free(plat.get(g.get("guide")), g["refused"]):
            spare -= 1
            free.append((name, g))
            continue
        kept.append((name, g))
    return kept, free


GHOST_AGE_S = 300  # G-0681c: a goal with no plan that is older than this has no planning run in it any more (a run ends in minutes, `goal next` holds the plan lock)


def is_ghost(ctx, g) -> bool:
    """G-0681c (e2e33: five gap rows sat at `round 1 of 6` for a whole slice; every planning start ended `worktree_cap` and left a goal with no
    plan). True for a goal that has no plan, no refusal, no approval and no stop, made at least GHOST_AGE_S ago: its planning run did not
    start or died, so it was not a plan that was judged. It uses no goal creation round (bounded: at most ROUNDS per row, see `_split_goals`),
    and it is not progress of the row. Method of a work queue retry: a failed attempt that never ran is not an attempt. Reads only."""
    try:
        if g.get("approved") or g.get("refused") or g.get("stopped") or g.get("plan") is not None:
            return False
        now = getattr(ctx, "now", None)
        return int(now if now is not None else time.time()) - int(g.get("created")) >= GHOST_AGE_S
    except (TypeError, ValueError):
        return False


def _counted_goals(ctx, goals):
    """The goals of a row that use up a goal creation round (G-0524: `_split_goals`)."""
    return _split_goals(ctx, goals)[0]


def handled_gap(root, goal, task, reason):
    """G-0527 (Q-1239, owner: automation first): (row id, round, cap) when the gap row of a task that needs the owner is open, so
    the panel and goal creation deal with it; None when nobody but the owner can act (no feedable word, an owner only cause, no open row). The round is
    the one the row is in: the plan in work, else the next one. Reads only; never raises."""
    try:
        shadowed = isinstance(reason, str) and gapfeed.shadow_cause(root, goal, task, reason)  # G-0677r: config and leftover causes are gap rows in shadow mode
        if not (isinstance(reason, str) and (shadowed or gapfeed.feedable(reason))):
            return None
        from umwayi import panelbackup
        if not shadowed and needsyou.owner_cause(root, goal, task, reason, shadow=panelbackup.shadow_on(root)) is not None:
            return None  # G-0533: `ask`, `unclear` and `leftover` are shared reason words; the cause of the task decides, an owner only cause is never hidden
        row = taskqueue.find_open(root, "task", gapfeed.title(goal, task, reason))
        if row is None:
            return None
        ctx = types.SimpleNamespace(root=root)
        goals = _row_goals(ctx).get(row.id, [])
        counted = len(_counted_goals(ctx, goals))
        words = [("refused" if g["refused"] else _goal_word(ctx, name)) for name, g in goals]
        in_work = bool(goals) and any(w not in ("refused", "stopped") for w in words)
        return row.id, min(roundloop.ROUNDS, max(1, counted if in_work else counted + 1)), roundloop.ROUNDS
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None


APPROVE_COMMAND = ("umwayi goal approve %s --builder NAME --tester NAME --model M --effort E "
                   "--task-budget-uu N --goal-budget-uu N")  # G-0655: the whole command, never cut off with "..."
HANDLED = "handled: gap row %s (round %d of %d)"
EXPIRED_WORD = "gap_rounds_used"
LINE_EXPIRED = "Gap row %s closed by the panel (%s): all %d rounds of goal creation are used. A waiting task may take its place."
HANDLED_WAIT = {
    gapfeed.FULL: "waits for a free gap row (%d of %d open, held by %s)",
    gapfeed.CLOSED: "waits for the panel to retry it on a new main tip (%d of %d rechecks used)",
    gapfeed.NO_ROW: "waits for the panel to write its gap row again (%d of %d rechecks used)",
}


WAIT_BEHIND = "waits behind older %s, which is fed first"


def _full_text(root, goal, task, word):
    """G-0705h (E37-02): the wait sentence of a task that waits for a free gap row. When the table is not full, the cause is an older wait
    (head of line), and the sentence names it; `0 of 5 open, held by none` never stands beside a refusal. G-0706c: one sentence for every line
    (`gapfeed.wait_clause`), also the next pass when nothing refuses."""
    return gapfeed.wait_clause(root, goal, task, word)


def waiting_gap(root, goal, task, reason, environ=None):
    """G-0556: the sentence of a wait the panel took but that has no open gap row yet (`gapfeed.panel_wait`), else None. Fixed words and
    numbers only: `waits for a free gap row (5 of 5 open)`. Reads only; never raises."""
    try:
        got = gapfeed.panel_wait(root, goal, task, reason, environ)
        if got is None:
            return None
        if got[0] == gapfeed.FULL:
            return _full_text(root, goal, task, reason)
        return HANDLED_WAIT[got[0]] % (needsyou.recheck_count(root, goal, task, reason) or 0, needsyou.MAX_RECHECKS)
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None


def failed_wait(root, goal, task, state, reason):
    """G-0674b (e2e31 B20): the sentence of a wait for a free gap row of a FAILED task (a halted goal), else None. `gapfeed.feed_failed`
    records that wait under the word `failed_REASON` when all gap rows are open, so the lookup uses that word, not the task's reason. The
    task is then the panel's, not a line for the owner. Reads only; never raises."""
    try:
        if state != "failed" or reason not in gapfeed.FAILED_REASONS:
            return None
        got = gapfeed.failed_wait(root, goal, task, "failed_" + reason)
        if got is None or got[0] != gapfeed.FULL:
            return None
        return _full_text(root, goal, task, "failed_" + reason)
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None


SHADOW_FAILED = "the panel holds it (shadow mode, no user): %s"


def shadow_failed(root, goal, task, state, reason):
    """G-0677r (RC9): in shadow mode no failed task sits on the owner list: the sentence of who holds it, else None (not shadow mode, or not failed).
    Its gap row is open (`gapfeed.feed_failed`), or the row waits for a free slot or the next slice, when the loop feeds it again. Reads only;
    never raises."""
    try:
        if state == "stopped" and gapfeed.shadow_on_root(root):  # G-0705g (E37-04): a stopped task is the panel's too: its leaf is refined or split, or a replan row is filed
            if str(reason).split()[:1] in (["kill"], ["kill_switch"]):  # G-0706c: the task reason is `kill`, the cause word of the same stop is `kill_switch`
                return None  # the kill switch is the owner's
            from umwayi import treesync
            leaf = treesync.leaf_of_goal(root, goal)
            if leaf is not None:
                return SHADOW_FAILED % ("leaf %s goes back to goal creation, which refines or splits it" % leaf)
            row = treesync.replan_row(root, goal, task, reason)
            return SHADOW_FAILED % (("replan row %s is with goal creation" % row.id) if row is not None
                                    else "its replan row is filed on the next tree pass")
        if state != "failed" or not gapfeed.shadow_on_root(root):
            return None
        for word in ("failed_" + str(reason), "fix_cap"):
            row = taskqueue.find_open(root, "task", gapfeed.title(goal, task, word))
            if row is not None:
                return SHADOW_FAILED % ("gap row %s is with goal creation" % row.id)
        return SHADOW_FAILED % "its gap row is queued in the next slice, or when a slot frees"
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None


def _panel_decides_plan(ctx, goal) -> bool:
    """G-0635: True when the panel is on and has not sent the plan of `goal` to the owner (`goalloop._panel_decides`, the one rule
    the loop and its owner list use). Reads only; never raises."""
    try:
        from umwayi import goalloop
        return bool(goalloop._panel_decides(ctx, goal))
    except Exception:  # noqa: BLE001  a notice never fails for this
        return False


def gap_blocked(root, goal, task, reason, environ=None):
    """G-0635: True when the panel's own rule calls the wait blocked: the gap rows are full and the panel has passed over it
    `gapfeed.MAX_FULL_PASSES` times (deploy/panelstep.py says `Blocked, the panel cannot free it` at that count). One rule for
    the label of the panel step and of the loop. Reads only; never raises."""
    try:
        got = gapfeed.panel_wait(root, goal, task, reason, environ)
        return bool(got) and got[0] == gapfeed.FULL and got[1] >= gapfeed.MAX_FULL_PASSES
    except Exception:  # noqa: BLE001  a notice never fails for this
        return False


PARKED_WORDS = (("needs owner", "fix_cap"), ("failed", "scope"))  # G-0563: how a task of a goal from a gap row parks (fix_cap, failed_scope)


def _parked_goal(ctx, name) -> bool:
    """G-0563 (G-0567 keeps the gap row open for one replan): True when every kept task of the goal is parked as `fix_cap` (needs owner)
    or `failed_scope` (failed, reason scope), and there is at least one. Any record that cannot be read is False."""
    try:
        tasks = [gs.read_task(ctx.root, name, t) for t in gs.list_tasks(ctx.root, name)]
    except UmwayiError:
        return False
    kept = [t for t in tasks if not t["dropped"]]
    return bool(kept) and all((t["state"], t["reason"]) in PARKED_WORDS for t in kept)


def _row_words(ctx, goals):
    """The word of each goal planned from one row: `refused`, the goal's status, or `parked` for the FIRST goal whose tasks all parked
    (it may be planned again once). A second parked goal keeps its status word, so the row stays in work: never a third goal."""
    words, parked = [], 0
    for name, g in goals:
        if g["refused"]:
            words.append("refused")
        elif is_ghost(ctx, g):
            words.append("ghost")  # G-0681c: no plan ever ran: the row may be planned again
        elif _parked_goal(ctx, name) and parked == 0:
            parked += 1
            words.append("parked")
        else:
            words.append(_goal_word(ctx, name))
    return words


REPLAN_WORDS = ("refused", "stopped", "parked", "ghost")
CYCLE_WORD = "gap_wait_cycle"
LINE_CYCLE = "Gap row %s closed by the panel (%s): every task of its own goal waits for a free gap row, so it could never free one."


def _wait_cycle(root, row) -> bool:
    """G-M0137 (wait-for cycle, as a database deadlock detector finds one): True when the row holds a slot of a full gap cap and every kept task
    of the goal the row names is recorded as waiting for a free gap row (`gapfeed.FULL`) and is not running. There must be at least one kept
    task. Anything unreadable is False. Never raises."""
    try:
        if not gapfeed.is_full(root) or row.id not in [r.id for r in gapfeed.held_rows(root)]:
            return False
        origin = row.title.partition(" ")[0]
        waiting = {tuple(k.split(" ", 2)[:2]) for k, v in gapfeed.waits(root).items() if v.get("word") == gapfeed.FULL}
        kept = [(t, gs.read_task(root, origin, t)) for t in gs.list_tasks(root, origin)]
        kept = [(t, rec) for t, rec in kept if not rec["dropped"]]
        return bool(kept) and all((origin, t) in waiting and rec["state"] in ("needs owner", "failed") for t, rec in kept)
    except Exception:  # noqa: BLE001
        return False


def expire_gap_row(root, when, say=None):
    """G-0556 (dead letter): close the OLDEST open gap row whose rounds of goal creation are all used (6 plans counted) and that no goal of
    it still works on, with the fixed word `gap_rounds_used`, so a full cap cannot hold the waiting tasks for ever. `goal next` closes such a
    row itself when it reaches it; this is for the slice where it does not. Returns the row id, or None. Never raises."""
    try:
        ctx = types.SimpleNamespace(root=root)
        planned = _row_goals(ctx)
        for row in taskqueue.open_tasks(root):
            if gapfeed.MARK not in row.title:
                continue
            goals = planned.get(row.id, [])
            if _wait_cycle(root, row):  # G-M0137: its own goal waits for a free row, which only this row could free
                taskqueue.close(root, row.id, when, reason=CYCLE_WORD)
                if say is not None:
                    say(LINE_CYCLE % (row.id, CYCLE_WORD))
                return row.id
            if any(w not in REPLAN_WORDS for w in _row_words(ctx, goals)):
                continue
            counted = len(_counted_goals(ctx, goals))
            if roundloop.decide(counted, roundloop.ROUNDS) != roundloop.DISCARD:
                continue
            taskqueue.close(root, row.id, when, reason=EXPIRED_WORD)
            if say is not None:
                say(LINE_EXPIRED % (row.id, EXPIRED_WORD, roundloop.ROUNDS))
            return row.id
    except Exception:  # noqa: BLE001
        pass
    return None


STALLED_WORD = "gap_goals_stopped"
LINE_STALLED = "Gap row %s closed by the panel (%s): no goal of it still works on it. A waiting task may take its place."


def free_stalled_row(root, when, say=None):
    """G-M0138: close the OLDEST open gap row that has at least one goal planned from it and whose goals are all refused,
    stopped, parked, ghost or halted (no goal of it still works on it), with the fixed word `gap_goals_stopped`, so a full
    cap cannot hold the waiting tasks for ever. A row whose goal still plans, runs or has merged is never closed. A row with
    no goal at all is left alone. Returns the row id, or None. Never raises."""
    try:
        ctx = types.SimpleNamespace(root=root)
        planned = _row_goals(ctx)
        for row in taskqueue.open_tasks(root):
            if gapfeed.MARK not in row.title:
                continue
            goals = planned.get(row.id, [])
            if not goals:
                continue  # a row with no goal at all is left alone
            words = _row_words(ctx, goals)
            if any(w not in REPLAN_WORDS and not _goal_halted(ctx, name) for (name, g), w in zip(goals, words)):
                continue
            taskqueue.close(root, row.id, when, reason=STALLED_WORD)
            if say is not None:
                say(LINE_STALLED % (row.id, STALLED_WORD))
            return row.id
    except Exception:  # noqa: BLE001
        pass
    return None


def _goal_halted(ctx, name) -> bool:
    """G-0666d: True for an approved goal that is not stopped whose kept tasks all wait on a person or ended badly (failed, stopped, needs
    owner): nothing of it can start. An unreadable record is False."""
    try:
        g = gs.read_goal(ctx.root, name)
        if not g["approved"] or g["stopped"]:
            return False
        kept = [t for t in (gs.read_task(ctx.root, name, i) for i in gs.list_tasks(ctx.root, name)) if not t["dropped"]]
    except (UmwayiError, OSError, KeyError):
        return False
    return bool(kept) and all(t["state"] in ("failed", "stopped", "needs owner") for t in kept)


def _stale_state(ctx, row, goals, total=0):
    """G-0666d: (park word, state text) of an open gap row that no goal works on, or None when a goal of it waits, runs or is merged. The
    state text is fixed words and ids; it changes when anything of the row moves (a plan, a refusal, the task, the goal) and, for a row
    nobody planned yet, when goal creation planned any row (`total` goals): a plan lane that works is progress, not a stall."""
    words = _row_words(ctx, goals)
    bits = [] if any(w != "ghost" for w in words) else [f"planned {total}"]
    own = len(bits)  # G-0686b: the bits after this index are the row's own; "planned N" (plans made for other rows) is not
    for (name, g), w in zip(goals, words):
        if w not in REPLAN_WORDS and not _goal_halted(ctx, name):
            return None
        if w != "ghost":  # G-0681c: a start that made no plan is no change of the row (a new ghost must not reset its rounds)
            bits.append(f"{name}:{'halted' if w not in REPLAN_WORDS else w}")
    origin, _sep, rest = row.title.partition(" ")
    task = rest.split(" ", 1)[0]
    word = "gap_no_progress"
    try:
        og = gs.read_goal(ctx.root, origin)
        if _goal_halted(ctx, origin) or og.get("stopped"):
            word = "gap_goal_halted"
        t = gs.read_task(ctx.root, origin, task)
        bits.append(f"{origin} {task} {t['state']} {t['reason']}")
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        word = "gap_goal_missing"
        bits.append(f"{origin} missing")
    if any(b.endswith(":halted") for b in bits) and word == "gap_no_progress":
        word = "gap_goal_halted"
    return word, "; ".join(bits), "; ".join(bits[own:])


_WAIT_SAID: dict = {}  # (root) -> the in-review tasks last named; N25: the waiting line is said once for each change


def _in_review(ctx) -> list:
    """N25 (Q-1910 task A): [(goal, task)] of the tasks in review of goals that are not stopped. N38 (e2e57: G-M0206 T-01 was in review from an
    earlier run, no pull request was open, and the gap rows waited with no count up to the cap): a task counts only while a pull request of it is
    open now. The list is one `goalpr.open_heads` read for the call. A task with no recorded number whose branch is not an open head, or whose
    number is not open, is left out, and one line says so once for the task. A list that cannot be read, a repo that is not on GitHub or a
    logbook that is busy keeps today's count, so the wait is never lost on an error. A Kubernetes Lease holder counts only while its renewTime
    is fresh. Never raises."""
    try:
        found = [(g, t) for g, v in sorted(gs.view(ctx.root).items()) if not v.stopped
                 for t, tv in sorted(v.tasks.items()) if tv.state == "in review"]
    except Exception:  # noqa: BLE001
        return []
    if not found:
        return []
    try:
        from umwayi import goalpr, goalpush
        repo = goalpush.origin_repo(ctx.root)
        heads = goalpr.open_heads(repo) if repo else None
        if heads is None:
            return found
        kept, dropped = goalpr.split_by_open_pr(ctx.root, found, heads)  # N39: the one filter, shared with roleseats.standby_need
        for g, t in dropped:
            key = (str(ctx.root), g, t)
            if key not in _NOPR_SAID:
                _NOPR_SAID[key] = True
                ctx.say(gapfeed.LINE_NO_PR % (g, t))
        return kept
    except Exception:  # noqa: BLE001  a doubt keeps the count
        return found


_NOPR_SAID: dict = {}  # (root, goal, task) -> True; N38: the "no open pull request" line is said once for the task


def park_stale_rows(ctx) -> list:
    """G-0666d (e2e31 deadlock: five gap rows held every slot for the whole slice). A gap row that no goal works on (no plan waits, runs or is
    merged; the goal it was planned from is halted, stopped or gone; or nobody planned it) and whose state did not change for
    `gapfeed.ROUNDS_BEFORE_PARK` rounds (`gapfeed.ROUND_S` s each) is parked like a dead letter: closed with a fixed word (`gapfeed.PARK_WORDS`),
    one line said, its slot free. Nothing is deleted: the closed row stays listed and is never fed again, and its waiting task goes back
    to the panel's own retry (`panelstep._settle_gap`, bounded by MAX_RECHECKS). Returns the ids parked. Never raises."""
    parked = []
    try:
        planned = _row_goals(ctx)
        total = sum(1 for v in planned.values() for _n, g in v if g.get("plan") is not None)  # G-0681c: plans made, not starts
        gaps = [r for r in taskqueue.open_tasks(ctx.root) if gapfeed.MARK in r.title]
        states = {r.id: _stale_state(ctx, r, planned.get(r.id, []), total) for r in gaps}
        order = sorted((r for r in gaps if states[r.id] is not None), key=lambda r: -gapfeed.blocked_by(ctx.root, r.title))  # the pick order of `_next_row`
        front = {r.id for r in order[:gapfeed.DELIVER_WINDOW]}
        waiting = _in_review(ctx)
        if not waiting:
            gapfeed.wait_clear(ctx.root)  # N-27: the next wait starts its cap again
        if waiting and front:
            key = tuple(waiting)
            over, minutes = gapfeed.wait_over(ctx.root, [list(w) for w in waiting], ctx.now)
            names = ", ".join(f"{g} {t}" for g, t in waiting[:3])
            if over:  # N-27: the wait is over its cap: it counts for no row from now, one line says so for the wait
                waiting = []
                if _WAIT_SAID.get(str(ctx.root)) != ("cap",) + key:
                    _WAIT_SAID[str(ctx.root)] = ("cap",) + key
                    ctx.say(gapfeed.LINE_WAIT_CAP % (names, len(key), minutes, gapfeed.WAIT_CAP_S // 60))
            elif _WAIT_SAID.get(str(ctx.root)) != key:
                _WAIT_SAID[str(ctx.root)] = key
                ctx.say(gapfeed.LINE_WAITS % (names, len(waiting)))
        for row in gaps:
            state = states[row.id]
            if state is None:
                gapfeed.stale_clear(ctx.root, row.id)  # G-0681c: a row that works has renewed its lease
                continue
            if row.id not in front:
                gapfeed.stale_clear(ctx.root, row.id)  # G-0694b (S3-03): goal creation has not reached this row, so it has not failed to progress: no pass counts yet
                continue
            if waiting:
                gapfeed.stale_wait(ctx.root, row.id, ctx.now)  # N25 (Q-1910): a pass that waits for checks or the one PR slot is not counted
                continue
            rounds = gapfeed.stale_rounds(ctx.root, row.id, state[1], ctx.now, state[2])  # G-0686b: rounds, or passes of the row's own state
            if rounds < gapfeed.ROUNDS_BEFORE_PARK:
                continue
            minutes, passes = gapfeed.stale_age(ctx.root, row.id, ctx.now)  # R1-17: the line says time and passes, not "3 rounds"
            try:
                taskqueue.close(ctx.root, row.id, ctx.when, reason=state[0])
            except (UmwayiError, OSError):
                continue
            parked.append(row.id)
            gapfeed.parked_note(ctx.root, row.id, state[0])  # Q-1877: queue.md keeps no reason, so the word is kept for the release
            ctx.say(gapfeed.LINE_PARKED % (row.id, state[0], minutes, passes))
        gapfeed.stale_forget(ctx.root, {r.id for r in taskqueue.open_tasks(ctx.root)})
    except Exception:  # noqa: BLE001  the sweep is a help
        pass
    return parked


def release_parked_rows(ctx) -> list:
    """Q-1877 (e2e51: gap rows parked `gap_goal_halted` stayed closed after their goal had a task running again, while the failed task of
    the row waited for a gap row that was never fed). A row parked with `gap_goal_halted` goes back to open, once, when the goal it names
    is no longer failed (approved, not stopped, not all tasks ended badly) and the task it names still waits (failed or needs owner). A dead letter queue does
    the same on redrive: the item returns when its cause is gone. Returns the ids released. Never raises."""
    released = []
    try:
        ids = gapfeed.parked_releasable(ctx.root)
        if not ids or len(taskqueue.open_tasks(ctx.root)) >= gapfeed.MAX_OPEN:
            return released
        for row in taskqueue.list_rows(ctx.root, "closed", "task"):
            if row.id not in ids or gapfeed.MARK not in row.title or row.answer:
                continue
            if len(taskqueue.open_tasks(ctx.root)) + len(released) >= gapfeed.MAX_OPEN:
                break
            pair = _row_task(row)
            if pair is None:
                continue
            origin, task = pair
            try:
                if _goal_halted(ctx, origin) or gs.read_task(ctx.root, origin, task)["state"] not in ("failed", "needs owner"):
                    continue
                g = gs.read_goal(ctx.root, origin)
                if not g["approved"] or g["stopped"]:
                    continue
                taskqueue.reopen(ctx.root, row.id, ctx.when, reason="goal no longer failed")
            except (UmwayiError, OSError, KeyError, TypeError, ValueError):
                continue
            gapfeed.parked_released(ctx.root, row.id)
            released.append(row.id)
            ctx.say(gapfeed.LINE_RELEASED % (row.id, origin, task))
    except Exception:  # noqa: BLE001  the sweep is a help
        pass
    return released


def _row_task(row):
    """(goal, task) a gap row names in its title, or None."""
    head = row.title.partition(gapfeed.MARK)[0].split()
    if len(head) == 2 and gapfeed._ID[0].match(head[0]) and gapfeed._ID[1].match(head[1]):
        return head[0], head[1]
    return None


def _row_building(ctx, goals) -> bool:
    """True when a goal planned from a gap row has an approved plan and a task that runs or waits in review: work is under way, so the row's age
    does not park it. Reads only; an unreadable record is False."""
    for name, _g in goals:
        try:
            g = gs.read_goal(ctx.root, name)
            if not g["approved"] or g["stopped"]:
                continue
            if any(gs.read_task(ctx.root, name, t)["state"] in ("running", "in review") for t in gs.list_tasks(ctx.root, name)):
                return True
        except (UmwayiError, OSError, KeyError):
            continue
    return False


def park_aged_rows(ctx) -> list:
    """G-0711b (E38-53, e2e38: five gap rows held the cap for 30 minutes and more, six failed goals waited for a row, the plans of the rows were not
    approved before the slice ended): a gap row waits at most `gapfeed.ROW_SLICES` slices (`gapfeed.row_slice_seconds`), or until the task it names
    is merged. Then it is closed with `gap_row_aged` or `gap_task_merged`, one line is said, and its slot is free. Like a Kubernetes pod with
    `activeDeadlineSeconds`: the deadline is of the whole life, not of the last change. A row whose goal has a task running or in review is
    kept. Nothing is deleted. Returns the ids parked. Never raises."""
    parked = []
    try:
        planned = _row_goals(ctx)
        limit = gapfeed.ROW_SLICES * gapfeed.row_slice_seconds()
        for row in [r for r in taskqueue.open_tasks(ctx.root) if gapfeed.MARK in r.title or gapfeed.BLOCKED_WORD in r.title]:
            age = gapfeed.row_age(ctx.root, row.id, ctx.now)
            word = gapfeed.MERGED_WORD if _gap_task_done(ctx, row) else None  # G-M0170: merged or dropped, parked-as row or `gap_rows_blocked` row
            if word is None and gapfeed.MARK in row.title and age >= limit and not _row_building(ctx, planned.get(row.id, [])):
                word = gapfeed.AGED_WORD
            if word is None:
                continue
            try:
                taskqueue.close(ctx.root, row.id, ctx.when, reason=word)
            except (UmwayiError, OSError):
                continue
            parked.append(row.id)
            ctx.say(gapfeed.LINE_AGED % (row.id, word, age // 60, limit // 60))
        gapfeed.row_age_forget(ctx.root, {r.id for r in taskqueue.open_tasks(ctx.root)})
    except Exception:  # noqa: BLE001  the sweep is a help
        pass
    return parked


def _twin_in_work(ctx, row, planned, others):
    """G-0666d (e2e31: goals G-M0126 and G-M0127 were planned for two rows with the same cause and the same files). The id of the other open
    gap row that has the same cause word and the same files in the packet of its task, and a goal of it that waits or runs, else None. A row
    whose task or files cannot be read has no key and no twin. Reads only."""
    def key(r):
        if gapfeed.BLOCKED_WORD in r.title:  # G-0706c (E37-21, e2e37: G-M0134, G-M0138, G-M0139 for Q-M0204, Q-M0260, Q-M0261): every `gap_rows_blocked` row asks for the one same
            return (gapfeed.BLOCKED_WORD, ())  # act (free a held gap row), so rows of that word are one jam and one goal, whatever task each names
        if gapfeed.MARK not in r.title:
            return None
        head, _s, tail = r.title.partition(gapfeed.MARK)
        parts = head.split()
        word = tail.split(":", 1)[0].strip()
        if len(parts) != 2 or not word:
            return None
        try:
            files = tuple(sorted(gp.packet_from_dict(gs.read_task(ctx.root, parts[0], parts[1])["packet"]).files))
        except Exception:  # noqa: BLE001
            return None
        return (word, files) if files else None
    mine = key(row)
    if mine is None:
        return None
    for other in others:
        if other.id == row.id or key(other) != mine:
            continue
        if any(w not in REPLAN_WORDS for w in _row_words(ctx, planned.get(other.id, []))):
            return other.id
    return None


def _file_holder(ctx, row, planned, opened):
    """G-0713c (E39-31, e2e39: the third ask made G-M0149 and G-M0150 as NEW goals on `umwayi/gapfeed.py`, a file that four open goals held; no plan can add a
    task to an open goal, so the new goal only waited behind them): for a gap row, `(goal, files)` of the first OPEN goal (a task queued, running or in
    review, or a plan made in this pass for another gap row and not refused) that changes a file the stuck task of the row changes, the goal of the
    stuck task itself left out, else None. The row is held until that goal merges or parks (the loop's overlap rule orders goals by file, so a second goal
    on the same file would only wait). Reads only; a row or a task that cannot be read has no holder."""
    try:
        named = _row_task(row)
        if named is None:
            return None
        from umwayi import goalfiles
        mine = goalfiles.counted(set(gp.packet_from_dict(gs.read_task(ctx.root, *named)["packet"]).files))
        if not mine:
            return None
        found = goalfiles.plan_overlap_of(ctx.root, named[0], mine, gs.view(ctx.root))
        if found:
            return found[0]
        for other in opened:  # a goal planned in this pass from another gap row: its plan is not approved yet, so it has no task and the view does not see it
            if other.id == row.id or gapfeed.MARK not in other.title:
                continue
            for name, g in planned.get(other.id, []):
                if name == named[0] or g.get("refused") or g.get("stopped") or _goal_word(ctx, name) in ("merged", "stopped"):
                    continue
                theirs = goalfiles.counted({f for p, _t in _packets(ctx, name) for f in p.files}) or set()
                hit = goalfiles.overlap(sorted(mine), theirs) or goalfiles.overlap(sorted(theirs), mine)
                if hit:
                    return name, hit[:3]
        return None
    except Exception:  # noqa: BLE001  a holder that cannot be read holds nothing
        return None


_HOLD_SAID: dict = {}  # (root, row, goal) -> said: one line per row and holder


ROW_ORDER_LINE = "Goal creation: row pick order: %s. Rule: gap rows first, the row that holds most tasks first, then the oldest."
_ROW_ORDER_SAID: set = set()  # (root, ids) said in this process: a changed order is said again, the same one once
MAX_ROW_ORDER = 8


def _say_row_order(ctx, rows, blocking, sweep) -> None:
    """G-0674a (C7, e2e 31: old fix_cap rows were picked in an order nothing said): one fixed line with the first rows in the order `_next_row`
    takes them and, for a gap row, the number of tasks that wait behind it. Said once for each order; never for a sweep or fewer than two rows."""
    try:
        if sweep or len(rows) < 2:
            return
        ids = tuple(r.id for r in rows[:MAX_ROW_ORDER])
        if (str(ctx.root), ids) in _ROW_ORDER_SAID:
            return
        _ROW_ORDER_SAID.add((str(ctx.root), ids))
        shown = [f"{r.id} (gap, {blocking.get(r.id, 0)} waiting)" if gapfeed.MARK in r.title else r.id for r in rows[:MAX_ROW_ORDER]]
        ctx.say(ROW_ORDER_LINE % (", ".join(shown) + (f" and {len(rows) - MAX_ROW_ORDER} more" if len(rows) > MAX_ROW_ORDER else "")))
    except Exception:  # noqa: BLE001  a line never stops the pick
        pass


def _next_row(ctx, sweep=False):
    """The open task row `goal next` plans from, or None (the owner, 2026-12-12: no duplicate work, and no row planned
    over and over). Oldest first. A gap row that asks the owner to decide (`taskqueue.asks_the_owner`) goes round goal
    creation like any other row when the ask can be answered from the repo (G-0506, `_ask_answerable`); a row that stays the
    owner's (never-panel) is passed over, and an ask row not answered in the last round is closed with `owner_ask_unanswered`. A row that is not of the module the root's
    main goal names (muse try 6, step 3) is passed over too. For each other row the goals already planned
    from it are looked at:

    * a goal of it is merged, or its guide answered `covered` (the repository already does it): the row is closed
      through the queue writer, with the goal named as the reason, and the next row is looked at;
    * a goal of it still waits, is approved or runs: the row is in work and is passed over;
    * G-0563: the first goal of a gap row whose tasks all parked as fix_cap or failed_scope counts as refused: the row is planned
      once more; a second such goal keeps the row in work, so no third goal comes from it;
    * goals of it were refused or stopped before any approval (G-0503, `roundloop`): the row is planned again, the reason of the
      earlier plan carried in the goal text, and `Goal creation: row Q round N of 6` is said; after the last round the row is
      closed and `Goal creation: row Q discarded after N rounds (reason WORD)` is said.

    G-0641 (R9): the gap rows (a task waits for each) are looked at first, so a held slot is planned or freed before any other row. With
    `sweep` nothing is planned and nothing is said but the closing lines: the rows that are done, already on main or out of rounds are
    closed, and None is returned (`free_held_rows`)."""
    planned = _row_goals(ctx)
    asks = 0
    module = _main_module(ctx.root)
    off_module = 0
    opened = taskqueue.open_tasks(ctx.root)
    blocking = {r.id: gapfeed.blocked_by(ctx.root, r.title) for r in opened if _gap_first(r)}  # G-0652: the row that holds most tasks first
    rows = sorted(opened, key=lambda r: (not _gap_first(r), -blocking.get(r.id, 0)))  # stable: the oldest first within each kind and count
    _say_row_order(ctx, rows, blocking, sweep)  # G-0674a (C7)
    held = _BATCH_SKIP.get(str(ctx.root), ())  # G-0678: rows the pass batch left for a later pass (they share a file with a row taken)
    for row in rows:
        if row.id in held and not sweep:
            continue
        gone = _gap_task_done(ctx, row)  # G-0706c (NEW-A-02): the task the gap row is about is merged or dropped: no plan, no guide run
        if gone is not None:
            try:
                taskqueue.close(ctx.root, row.id, ctx.when, reason=f"the task of this gap is {gone}, so nothing is left to plan")
                ctx.say(f"Queue row {row.id} is closed: its task is {gone}. No plan was made.")
            except (UmwayiError, OSError):
                ctx.say(f"Queue row {row.id} is about a task that is {gone}, but could not be closed. It is passed over.")
            continue
        if sweep and gapfeed.MARK not in row.title:
            continue
        if module is not None and not _row_of_module(row, module):
            off_module += 1  # muse try 6, step 3: not of the module the main goal names: nothing to plan from
            continue
        ask_row = taskqueue.asks_the_owner(row.title)
        if ask_row and not _ask_answerable(row):
            asks += 1  # a question that stays the owner's (never-panel): nothing to plan from, the panel only recommends
            continue
        goals = planned.get(row.id, [])
        done = next((name for name, g in goals if g["refused"] == gp.COVERED or _goal_word(ctx, name) == "merged"), None)
        if done is not None:
            covered = any(g["refused"] == gp.COVERED for name, g in goals if name == done)
            own = next((m.group(1) for name, g in goals if name == done and (m := _ROW_OF.match(str(g.get("text") or "")))), row.id)  # G-0715h (Q-1636)
            how = "planned from this row" if own == row.id else f"planned together with row {own} (the same file)"
            try:
                taskqueue.close(ctx.root, row.id, ctx.when, reason=(f"the guide of goal {done} found that the repository already does it"
                                                                    if covered else f"goal {done}, {how}, is merged"))
                ctx.say(f"Queue row {row.id} is closed: " + (f"goal {done} found it already done." if covered else f"goal {done} is merged."))
            except (UmwayiError, OSError):
                ctx.say(f"Queue row {row.id} is done (goal {done}) but could not be closed. It is passed over.")
            continue
        met = _already_on_main(ctx, row)  # Q-1301: the tests and names the row asks for are already in the tree: no plan, no model run
        if met:
            try:
                taskqueue.close(ctx.root, row.id, ctx.when, reason=f"already on main: {met}")
                ctx.say(f"Queue row {row.id} is closed: already on main ({met}). No plan was made.")
            except (UmwayiError, OSError):
                ctx.say(f"Queue row {row.id} looks already on main ({met}) but could not be closed. It is passed over.")
            continue
        words = _row_words(ctx, goals)  # G-0563: a goal that ran and parked (fix_cap, failed_scope) is planned again once
        if any(w not in REPLAN_WORDS for w in words):
            continue  # a goal of this row waits for approval, is approved or runs: the row is in work
        # G-0506: one cap for every kind of stop: 6 plans in all (`gs.MAX_PLAN_ROUNDS` is the same number); then the row is discarded
        cap = roundloop.ROUNDS
        counted, free = _split_goals(ctx, goals)  # G-0524: a refused plan of an unproven guide is not a round
        if roundloop.decide(len(counted), cap) == roundloop.DISCARD:
            _discard_row(ctx, row, len(counted), roundloop.ASK_WORD if ask_row else roundloop.reason_word(counted[-1][1]))
            continue
        if _same_refusal_twice(ctx, counted):  # Q-1294: no existing park store, so the row is closed after 2 identical refusals, not 6
            _discard_row(ctx, row, len(counted), roundloop.SAME_WORD)
            continue
        if _owner_file_twice(ctx, counted):  # Q-1301: two protected or ruled refusals in a row, whatever the files
            _discard_row(ctx, row, len(counted), roundloop.OWNER_FILE_WORD,
                         refusalnote.owner_file(refusalnote.cause_of(ctx.root, counted[-1][0])))
            continue
        if sweep:
            continue
        twin = _twin_in_work(ctx, row, planned, opened) if gapfeed.MARK in row.title or gapfeed.BLOCKED_WORD in row.title else None  # G-0706c: blocked rows too
        if twin is not None:  # G-0666d (B32): one goal per cause and files; this row is planned when the other goal is done
            key = (str(ctx.root), row.id, twin)
            if key not in _TWIN_SAID:
                _TWIN_SAID[key] = True
                ctx.say(f"Goal creation: row {row.id} waits: row {twin} has the same cause and the same files, and a goal of it is in work.")
            continue
        holder = _file_holder(ctx, row, planned, opened) if gapfeed.MARK in row.title else None  # G-0713c (E39-31)
        if holder is not None:
            key = (str(ctx.root), row.id, holder[0])
            if key not in _HOLD_SAID:
                _HOLD_SAID[key] = True
                ctx.say(f"Goal creation: row {row.id} waits: goal {holder[0]} still changes {', '.join(holder[1])}, which the stuck task of this row changes. "
                        "No second goal is made on that file; the row is planned when that goal merges or parks.")
            continue
        if counted and _round_waits(ctx, row, counted, cap):  # G-0652: no round 2 seconds after a refusal with nothing changed
            continue
        if free and free[-1][0] == goals[-1][0] and free[-1][1].get("refused"):  # G-0527: the newest plan was refused by an unproven guide and uses no round: said once, as it is new
            name, g = free[-1]
            ctx.say(roundloop.free_line(row.id, len(counted) + 1, cap, name, g.get("guide"), g["refused"], refusalnote.cause_of(ctx.root, name)))  # Q-1256
        if counted:  # G-0652: the cause of the last refusal in words, so a round says why it is made
            why = refusalnote.cause_of(ctx.root, counted[-1][0]) or _REFUSED_WORDS.get(counted[-1][1].get("refused"), "")
            if why:
                ctx.say(f"Goal creation: row {row.id} is planned again because plan {len(counted)} was refused: {why}.")
        if gapfeed.MARK in row.title and sum(1 for r in opened if gapfeed.MARK in r.title) > 1 and (str(ctx.root), row.id, len(counted)) not in _PICK_SAID:
            _PICK_SAID[(str(ctx.root), row.id, len(counted))] = True  # C7 (e2e31): why this gap row and not an older one
            ctx.say(f"Goal creation: row {row.id} is picked first among {sum(1 for r in opened if gapfeed.MARK in r.title)} gap rows: "
                    f"it holds {blocking.get(row.id, 0)} task(s). The row that holds the most goes first, then the oldest.")
        ctx.say(roundloop.round_line(row.id, len(counted), cap))
        if asks:
            ctx.say(f"{asks} older queue row(s) ask you to decide about a gap and were passed over: nothing is planned from them.")
        _say_off_module(ctx, off_module, module)
        return row
    if sweep:
        return None
    if asks:
        ctx.say(f"{asks} open queue row(s) ask you to decide about a gap: nothing is planned from them.")
    _say_off_module(ctx, off_module, module)
    return None


_BATCH_SKIP: dict = {}  # G-0678: root -> row ids that `goalloop._fill_ready` leaves out of `_next_row` for one fill (set and cleared there)
_PICK_SAID: dict = {}  # (root, row, plans) -> said: the pick line comes once per round
_TWIN_SAID: dict = {}  # (root, row, twin) -> said: one line per pair
_ROUND_SAID: dict = {}  # (root, row, plans) -> said: the wait line comes once per round, as a controller logs a state change
_REFUSED_WORDS = {"builder": "the guide made no plan that could be built", "context": "the guide had too little context",
                  "unclear": "the plan did not say what to build or how to check it"}


def _round_waits(ctx, row, counted, cap) -> bool:
    """G-0652 (e2e30: round 2 began 16 s after a refusal): True when the newest counted plan of the row was made less than
    `roundloop.ROUND_WAIT_S` seconds ago, so the next round waits. The row keeps its place; a later pass plans it. Method of a
    controller work queue with a rate limited retry. A record without a time never waits."""
    try:
        made = int(counted[-1][1].get("created"))
    except (TypeError, ValueError):
        return False
    left = roundloop.ROUND_WAIT_S - (ctx.now - made)
    if left <= 0:
        return False
    key = (str(ctx.root), row.id, len(counted))
    if key not in _ROUND_SAID:
        _ROUND_SAID[key] = True
        ctx.say(f"Goal creation: row {row.id} round {len(counted) + 1} of {cap} waits {left} s: the last plan was made "
                f"{ctx.now - made} s ago and nothing changed since.")
    return True


def free_held_rows(ctx) -> None:
    """G-0641 (R9, e2e29): close the gap rows that goal creation has finished with, with no plan made: a goal of the row is merged or found
    it done, the row is already on main, or its rounds are used (the same closing as `_next_row`). The plan lane and the panel call it
    where planning waits (five plans wait for the owner, a plan waits for the panel), so a row whose plan was made or refused no longer
    holds a slot for a task that waits. Never raises."""
    try:
        _next_row(ctx, sweep=True)
    except Exception:  # noqa: BLE001  the sweep is a help; planning goes on as before
        pass
    release_parked_rows(ctx)  # Q-1877: a row parked while its goal was halted comes back when the goal is no longer failed
    park_stale_rows(ctx)  # G-0666d: a row with no change for ROUNDS_BEFORE_PARK rounds frees its slot (dead letter)
    park_aged_rows(ctx)  # G-0711b (E38-53): and a row that waited ROW_SLICES slices, or whose task merged


def _already_on_main(ctx, row) -> str:
    """Q-1301: `planfiles.already_done` for the text of a row; a tree that cannot be read gives no answer (the row is planned as before)."""
    from umwayi import planfiles
    try:
        return planfiles.already_done(ctx.root, f"{row.title} {row.recommendation or ''}")
    except Exception:  # noqa: BLE001
        return ""


_OFF_SAID: dict = {}  # (root, module) -> the count last said; Q-1301: a pass that finds the same count says nothing more (one line per change, as a controller logs a state change)


def _say_off_module(ctx, off_module, module):
    """The off-module line, said again only when the count changed since it was last said in this process."""
    if not off_module:
        return
    key = (str(ctx.root), module)
    if _OFF_SAID.get(key) == off_module:
        return
    _OFF_SAID[key] = off_module
    ctx.say(f"{off_module} open queue row(s) are not of module {module}: nothing is planned from them. "
            f"A row is marked for the module when its title starts with \"{_module_mark(module)}\". " + RETITLE_HINT)


RETITLE_HINT = "To plan one, retitle it with that prefix; umwayi does not edit the rows of queue.md by itself."  # G-0706c (NEW-A-03, e2e37: `no open queue task row of module Shadow mode is left to plan` beside 412 untitled rows)


def off_module_count(ctx, module) -> int:
    """G-0706c (NEW-A-03): how many open rows are not of the module (untitled rows never join it), so the loop's `no row is left to plan` line names
    them. Reads only; never raises."""
    try:
        return sum(1 for r in taskqueue.open_tasks(ctx.root) if not _row_of_module(r, module))
    except Exception:  # noqa: BLE001
        return 0


def _owner_file_twice(ctx, counted) -> bool:
    """Q-1301: True when the last two counted plans of a row were both refused as `protected` or `ruled`, for ANY file or entry. The plan
    names a new owner file each round (`.github/`, then `tools/pr_open.py`), so the same-cause test never meets; the row needs an owner file."""
    if len(counted) < 2:
        return False
    return all(g.get("refused") in refusalnote.PARK_WORDS for _n, g in counted[-2:])


def _same_refusal_twice(ctx, counted) -> bool:
    """Q-1294: True when the last two counted plans of a row were refused as `protected` or `ruled` for the same file or entry."""
    if len(counted) < 2:
        return False
    last = counted[-2:]
    if any(g.get("refused") not in refusalnote.PARK_WORDS for _n, g in last) or last[0][1]["refused"] != last[1][1]["refused"]:
        return False
    return refusalnote.same_cause(refusalnote.cause_of(ctx.root, last[0][0]), refusalnote.cause_of(ctx.root, last[1][0]))


_CAUSE_OF = re.compile(r"Cause: ([a-z0-9_]{1,40})\.")


def _ask_answerable(row) -> bool:
    """G-0506 (owner order): a row that asks the owner to decide goes round goal creation when the ask can be answered from the repo.
    It cannot when the panel's own queue path keeps it with the owner (`queuedecide.never_word`: money, keys, public acts, rules,
    guards) or when the cause the row names is a never-panel cause of `needsyou.TABLE`. Those stay a recommendation to the owner."""
    if queuedecide.never_word(row) is not None:
        return False
    m = _CAUSE_OF.search(row.recommendation or "")
    return not (m and m.group(1) in needsyou.TABLE and needsyou.never_panel(m.group(1)))


def _discard_row(ctx, row, plans, word, owner_file=""):
    """G-0503: the row went round goal creation `plans` times and no plan was accepted: close it with a fixed reason and say so.
    Q-1301: `owner_file` is the file or entry the newest refusal named; the row then says it needs that owner file."""
    try:
        taskqueue.close(ctx.root, row.id, ctx.when, reason=roundloop.close_line(row.id, plans, word))  # G-0511: this is the one logbook line
        ctx.say(roundloop.discard_line(row.id, plans, word))
        if owner_file:
            ctx.say(roundloop.owner_file_line(row.id, owner_file))
    except (UmwayiError, OSError):
        ctx.say(f"Queue row {row.id} went round goal creation {plans} times but could not be closed. It is passed over.")


ROW_RULE = " Plan only what this row states. Quote the row's own words in the plan and solve that problem, not a nearby one."  # G-0668 (B33, e2e 31 G-M0124)


GAP_RULE = (" This row is a stuck task. The plan must name that task and make it pass, or close it when it is already done. "
            "A plan that only rewords the text of the gap rows or of the loop does not solve it.")  # G-0711b (E38-30, e2e38: five such plans)


def _next_text(ctx):
    """The goal text of `goal next`: the row `_next_row` chooses, by its id, its title and its recommendation (the
    guide needs what the row says, not only its title)."""
    row = _next_row(ctx)
    if row is None:
        raise Refused("queue.md has no open task row. Nothing was made.")
    ctx.say(f"Planning from queue row {row.id}.")
    text = f"Plan the queue task {row.id}: {row.title}"
    try:  # G-0715h (Q-1636): the rows that name the same file are answered by this one goal, each said once
        together = also_rows(ctx, row, taskqueue.open_tasks(ctx.root), _row_goals(ctx), _main_module(ctx.root))
    except Exception:  # noqa: BLE001  a help: with a fault the row is planned alone, as before
        together = []
    if together:
        text += (f" Also answered by this goal: {', '.join(r.id for r in together)}. Their words: "
                 + " | ".join(f"{r.id}: {' '.join(r.title.split())[:100]}" for r in together) + ".")
        shared = ", ".join(sorted(set(named_paths(row)) & {p for r in together for p in named_paths(r)}))
        for r in together:
            ctx.say(f"Goal creation: row {r.id} is answered as part of the goal planned from row {row.id}: both name {shared}. One goal, no second goal on that file.")
    more = " ".join((row.recommendation or "").split())
    rule = ROW_RULE + (GAP_RULE if gapfeed.MARK in row.title else "")  # G-0711b (E38-30)
    if more:
        text = (text + ". What the row says: " + more)[:gs.MAX_TEXT - len(rule)] + rule  # G-0668 (B33)
    if taskqueue.asks_the_owner(row.title):  # G-0506: the row is a question; the answer is a plan for the gap
        text = (text[:gs.MAX_TEXT - len(roundloop.ASK_BLOCK)] + roundloop.ASK_BLOCK)[:gs.MAX_TEXT]
    try:  # G-0437: the judges' reasons of the newest refused plan of this row, as data after the row's own words
        earlier = [g for _n, g in _row_goals(ctx).get(row.id, []) if g.get(gs.REASONS_KEY)]
        if earlier:
            block = needsyou.replan_block(earlier[-1])
            text = (text[:gs.MAX_TEXT - max(700, len(block))] + block)[:gs.MAX_TEXT]
        else:  # G-0503: no recorded reasons: say how the newest earlier plan ended
            before = _row_goals(ctx).get(row.id, [])
            if before:
                text = (text[:gs.MAX_TEXT - 300] + roundloop.carry_block(len(_counted_goals(ctx, before)), before[-1][1]))[:gs.MAX_TEXT]
    except UmwayiError:
        pass
    if not text.isprintable():
        text = "".join(c if c.isprintable() else " " for c in text)
    return text


def next_goal(ctx, guide, plan_budget_uu, guide_model="", guide_effort=""):
    """`goal next --guide NAME --plan-budget-uu N`: `start`, with the goal text taken from the oldest open task row of
    queue.md. The guard, the kill switch, the plan budget and the guide are checked first, exactly as `start` does, and
    with no open task row nothing is made (exit 2). The plan waits for the owner: nothing is approved or started."""
    return start(ctx, lambda: _next_text(ctx), guide, plan_budget_uu, guide_model, guide_effort)


def _packets(ctx, goal):
    """The packets of a goal: the task files once approved, plan.json before."""
    tasks = gs.list_tasks(ctx.root, goal)
    if tasks:
        out = []
        for task in tasks:
            t = gs.read_task(ctx.root, goal, task)
            out.append((gp.packet_from_dict(t["packet"]), t))
        return out
    path = gs.goal_dir(ctx.root, goal) / "plan.json"
    if not path.exists():
        return []
    raw = gs._read_json(path, gs.MAX_TASK_FILE, "plan")
    return [(gp.packet_from_dict(p), None) for p in raw.get("tasks", [])]


PROPOSAL_HINT = "To see proposed budgets, add --builder NAME --tester NAME --model M --effort E."
_PROPOSAL_ID = re.compile(r"[0-9a-f]{8}")


def _proposal(ctx, goal, builder, tester, model, effort, tester_model="", tester_effort=""):
    """W54: the system's proposal for the packets of a goal and these roles (read only, starts nothing)."""
    g = gs.read_goal(ctx.root, goal)
    if not gp.roles_ok(g["guide"], builder, tester):
        raise Refused("The tester and the guide must not be the builder. Nothing changed.")
    b, t = _agent(ctx, builder, "builder"), _agent(ctx, tester, "tester")
    if b.platform in OWN_MODEL:  # W9.13: the model is the agent's, and there is no effort
        model, effort = _opencode_words(b, model, effort, "builder")
    else:
        _model_ok(b.platform, model, effort, "builder")
        if not model or not effort:
            raise Refused("The builder needs --model and --effort. Nothing changed.")
    _model_ok(t.platform, tester_model, tester_effort, "tester")
    packets = [p for p, _t in _packets(ctx, goal)]
    return gpr.for_goal(ctx.root, ctx.when, goal, packets, builder, tester, model, effort, tester_model, tester_effort)


def _mode_lines(ctx, goal, roles):
    """One `enforcement for ROLE NAME: ...` line for each agent that has a part in the goal (R2.3: not one line for all)."""
    seen, lines = set(), []
    for role, name in roles:
        if name and (role, name) not in seen:
            seen.add((role, name))
            text = enforce.mode_text(ctx.root, agent=name, goal=goal, today=ctx.when)
            lines.append(text.replace("enforcement:", f"enforcement for {role} {name}:", 1))
    return lines


def _project_own(root, goal, task):
    """The own files of one task for the project at root, by right.

    The default is today's two, so this repository shows byte for byte
    what it always did. Never raises for a file doubt."""
    try:
        return anyproject.own_files_for(root, goal, task)
    except Exception:  # noqa: BLE001  any doubt keeps today's two
        return gp.own_files(goal, task)


def _tree_lines(root, packets):
    """The owner, 2026-12-14: what the files of each task hold, read by code (`umwayi/planfiles.py`), the same lines
    the judges of a plan get (`deploy/panelstep.py`). Reading only: a tree that cannot be read prints nothing extra."""
    from umwayi import planfiles
    try:
        return planfiles.facts(root, [(p.id, " ".join([p.goal, *p.checks]), p.files, p.context) for p in packets])
    except Exception:  # noqa: BLE001  a plan is shown as before when the tree cannot be read
        return {}


UNSET_PROPOSED = {"model": "chosen at approval (the builder's draw)", "effort": "chosen at approval (the builder's draw)",
                  "budget": "set at approval (the task budget)"}


def _unset(field, state) -> str:
    """G-0706c (E37-14, NEW-A-12, e2e37: `model not set effort not set budget not set` on every new plan): a plan that waits is not approved, and the guide
    does not choose a model, an effort or a budget: the approval does (the panel in shadow mode, from the builder draw). The line says where each one
    comes from. A task that is approved or running keeps the plain `not set`."""
    return UNSET_PROPOSED.get(field, "not set") if state == "proposed" else "not set"


def _redrawn_lines(t):
    """Q-1923: one line for a task whose start drew a role again: `Seats: builder now u-new (drawn at approval u-old); ...`. Nothing for a task that kept its seats."""
    try:
        seen = (t or {}).get(gs.REDRAWN_KEY) or {}
        parts = [f"{r} now {seen[r][1]} (drawn at approval {seen[r][0]})" for r in gs.REDRAWN_ROLES if r in seen]
        return ["    Seats: " + "; ".join(parts)] if parts else []
    except (TypeError, IndexError, KeyError):
        return []


def _print_show(ctx, goal, proposal=None, builder=None, tester=None):
    g = gs.read_goal(ctx.root, goal)
    if g["approved"]:
        builder, tester = g["builder"], g["tester"]
    ctx.say(*_mode_lines(ctx, goal, [("guide", g["guide"]), ("builder", builder), ("tester", tester)]))
    word = _goal_word(ctx, goal)
    if g["refused"] and word == "refused":
        word = f"refused ({_refused_words(g, ctx)})"  # the reason, as goal status gives it
    ctx.say(f"Goal {goal}: {word}. Guide {g['guide']}. Plan budget {g['plan_budget_uu']} UU."
            + (f" Builder {g['builder']}, tester {g['tester']}, goal budget {g['goal_budget_uu']} UU." if g["approved"] else ""))
    per_task, tail = gpr.lines(proposal) if proposal is not None else ({}, "")
    packets = [p for p, _t in _packets(ctx, goal)]
    seen = _tree_lines(ctx.root, packets) if not g["approved"] else {}
    for p, t in _packets(ctx, goal):
        state = ("dropped" if t["dropped"] else t["state"]) if t else "proposed"
        own = _project_own(ctx.root, goal, p.id)
        ctx.say(f"  {p.id}  {state}  {p.size} min  model {p.model or _unset('model', state)}  effort {p.effort or _unset('effort', state)}  "  # G-0655: "not set", a word that says what it is
                f"budget {str(p.budget_uu) + ' UU' if p.budget_uu is not None else _unset('budget', state)}",
                f"    Goal: {p.goal}")
        for i, c in enumerate(p.checks, 1):
            ctx.say(f"    Check {i}: {c}")
        for line in _redrawn_lines(t):  # Q-1923: the seat drawn at the approval and the seat the start drew
            ctx.say(line)
        if len(own) == 2:
            by_right = " (the last two by right)"
        elif own:
            by_right = f" (the last {len(own)} by right)"
        else:
            by_right = ""
        ctx.say("    Files: " + ", ".join(list(p.files) + list(own)) + by_right,
                "    Context: " + (", ".join(p.context) if p.context else "(none)"))
        for line in seen.get(p.id, ()) if t is None else ():  # a plan that waits: what umwayi read, as judges see it
            ctx.say(f"    read by umwayi in the tree: {line}")
        if proposal is not None:
            ctx.say(per_task[p.id])
    if proposal is not None:
        ctx.say(tail)
        if g["approved"]:
            ctx.say("  The plan is approved: this proposal is information only. Nothing applies it, and no approved "
                    "budget changes.")
    elif g["plan"] is not None and not _shadow_run(ctx):  # G-0668 (B39): in shadow mode no user adds roles, the panel does
        ctx.say(PROPOSAL_HINT)
    if not g["approved"] and packets:  # G-0687b (R2-23): the plan step names a goal that shares a file with this plan
        from umwayi import goalfiles  # late: goalfiles reads goalrun, which imports this module through goalci
        for other, files in goalfiles.plan_overlap(ctx.root, goal)[:3]:
            ctx.say(goalfiles.plan_share_line(goal, other, files))


def show(ctx, goal, builder=None, tester=None, model=None, effort=None, tester_model="", tester_effort=""):
    """`goal show G [--builder NAME --tester NAME --model M --effort E]`: the packets, and with the roles the
    proposed budgets and the proposal id (W54). Reads only: no lock, no write, no process."""
    _need_goal(goal)
    _exists(ctx, goal)
    proposal = None
    if any(x is not None for x in (builder, tester, model, effort)):
        if builder is not None and tester is not None:
            b = _agent(ctx, builder, "builder")
            if b.platform in OWN_MODEL:  # W9.13: the model is the agent's, and there is no effort
                model, effort = _opencode_words(b, model or "", effort or "", "builder")
        if None in (builder, tester, model, effort):
            raise UsageError("goal show: a proposal needs --builder, --tester, --model and --effort together")
        proposal = _proposal(ctx, goal, builder, tester, model, effort, tester_model or "", tester_effort or "")
    _print_show(ctx, goal, proposal, builder, tester)
    return OK


# ----------------------------------------------------------------------------------------------- approve


def _agent(ctx, name, what):
    try:
        return agents.find(agents.load(ctx.root), name)
    except UsageError:
        raise Refused(f"The {what} {name} is not an agent of agents.yaml. Nothing changed.") from None


OWN_MODEL = ("opencode", "muse") + routeplatform.BUILT + routeplatform.TRIAL  # platforms whose model is not chosen through umwayi, and that take no effort (G-0387: a built route CLI)
MUSE_MODEL = "muse"  # the model word recorded for a Muse builder: Muse Code picks its own model


def _opencode_words(agent, model, effort, who):
    """W9.13 (R9): a role on OpenCode takes no effort from umwayi and no model of its own: the model is the agent's, from
    agents.yaml. A --model that differs, or any effort, is refused. Returns (model, effort) as they are recorded.
    A role on Muse Code is the same with the fixed word `muse` for the model, and a Muse builder must be a writing agent
    (`writes: true` in agents.yaml): one that is started read only can build nothing."""
    if agent.platform == "muse":
        if effort:
            raise Refused(f"The {who} runs on Muse Code, which takes no effort from umwayi. Nothing changed.")
        if model and model != MUSE_MODEL:
            raise Refused(f"The {who} runs on Muse Code, which picks its own model; --model must be {MUSE_MODEL} or left out. "
                          "Nothing changed.")
        if who == "builder" and getattr(agent, "writes", False) is not True:
            raise Refused(f"The {who} {agent.name} is a Muse agent that is started read only, so it cannot build. Set "
                          "writes: true for it in agents.yaml. Nothing changed.")
        return MUSE_MODEL, ""
    if effort:
        raise Refused(f"The {who} runs on OpenCode, which takes no effort from umwayi. Nothing changed.")
    # G-0487: a route CLI with no `model:` in agents.yaml runs on its own default model; the packet still needs a model word, so it
    # records `default` (2026-12-22 run: u-copilot-build was refused for "the model, the effort or a budget" for this reason alone).
    own = agent.model or (agents.ROUTE_DEFAULT_MODEL if agent.platform in routeplatform.BUILT + routeplatform.TRIAL else None)
    if model and model != own:
        raise Refused(f"The {who} runs the model of agents.yaml ({own}); --model must be that model or left out. "
                      "Nothing changed.")
    return own, ""


def _model_ok(platform, model, effort, who):
    if (model or effort) and platform not in gr.PLATFORM_OPTIONS:
        raise Refused(f"The {who} runs on {platform}, which takes no model or effort from umwayi yet. Nothing changed.")
    if model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,64}", model):
        raise Refused(f"The model word of the {who} is not one umwayi accepts. Nothing changed.")
    if effort and effort not in gp.EFFORTS:
        raise Refused(f"The effort of the {who} must be one of " + ", ".join(gp.EFFORTS) + ". Nothing changed.")


def _parse_budgets(items):
    out = {}
    for item in items or ():
        m = _BUDGET_ARG.fullmatch(item or "")
        if not m or m.group(1) in out:
            raise UsageError("goal approve: --budget is T-NN=N, once per task")
        out[m.group(1)] = int(m.group(2))
    return out


def _pair_checked(ctx, guide, builder, tester, model, effort, tester_model, tester_effort):
    """One builder and tester of an approval, checked: (the builder's agent, the tester's agent, the model and the effort
    as they are recorded). Refused, with nothing changed, when a check does not pass."""
    if not gp.roles_ok(guide, builder, tester):
        raise Refused("The tester and the guide must not be the builder. Nothing changed.")
    b, t = _agent(ctx, builder, "builder"), _agent(ctx, tester, "tester")
    _agent(ctx, guide, "guide")
    if getattr(b, "read_only", False) is True:  # G-0576: a reader row of the Bedrock OpenCode route holds no builder seat
        raise Refused(f"The builder {b.name} {agents.READ_ONLY_BUILDER_LINE}. Nothing changed.")
    # A Muse agent without `writes: true` runs with its shell off (umwayi/muse.py READ_ONLY_FLAGS): as a tester it can
    # run no test, so every check ends unclear and the task waits for the owner (G-0171 T-01, 2026-12-13). Refused
    # here, as a read only Muse builder already is, so the owner and the panel both take another tester.
    if t.platform == "muse" and getattr(t, "writes", False) is not True:
        raise Refused(f"The tester {t.name} is a Muse agent that is started read only, so it cannot run a test. Set "
                      "writes: true for it in agents.yaml, or name another tester. Nothing changed.")
    if b.platform in OWN_MODEL:  # W9.13: the model is the agent's, and there is no effort
        model, effort = _opencode_words(b, model, effort, "builder")
    else:
        if model is None or effort is None:
            raise UsageError("goal approve: --model and --effort are needed for this builder")
        _model_ok(b.platform, model, effort, "builder")
        if not model or not effort:
            raise Refused("The builder needs --model and --effort. Nothing changed.")
    _model_ok(t.platform, tester_model, tester_effort, "tester")
    for name in (builder, tester):
        r = (ctx.gate or gr._gate)(ctx.root, name, None)
        if getattr(r, "code", 2) != 0:
            raise Refused(f"agent check {name} did not pass, so it cannot be gated. Nothing changed.")
    return b, t, model, effort


APPROVE_LOCK_S = 10  # G-0677q: how long `goal approve` waits for the goal lock before it refuses (a busy lock is a wait)
APPROVE_LOCK_POLL_S = 0.5  # the first wait; each next wait doubles up to APPROVE_LOCK_CAP_S, with jitter
APPROVE_LOCK_CAP_S = 5.0


def lock_backoff(attempt, rand=None):
    """G-0677q (auditor RB-lock): the wait before take number `attempt` + 2 of a busy lock: exponential from APPROVE_LOCK_POLL_S, cap
    APPROVE_LOCK_CAP_S, with jitter (half fixed, half random) so callers that wait together do not take the lock in step. The idea of
    the retry schedulers (Buildkite, Kubernetes Jobs): back off, never hammer."""
    import random
    base = min(APPROVE_LOCK_CAP_S, APPROVE_LOCK_POLL_S * (2 ** attempt))
    return base / 2 + (rand() if rand else random.random()) * base / 2


def _approve_locked(ctx, sleep=None, rand=None):
    """The goal lock for `goal approve`, waited for up to APPROVE_LOCK_S seconds with backoff and jitter. The loop and another
    approval hold the lock for a moment at a time, so a try at once lost to them and the panel counted a candidate
    as failed (e2e32: seven in one goal). The same fixed Refused line as before when the wait runs out."""
    if sleep is None:
        try:
            sleep = ctx.env().sleep
        except Exception:  # noqa: BLE001  no environment: plain sleep
            sleep = time.sleep
    waited, attempt = 0.0, 0
    while True:
        try:
            lock = gs.lock(ctx.root)
            lock.__enter__()
            return lock
        except gs.GoalLockBusy:
            if waited >= APPROVE_LOCK_S:
                raise Refused("Another umwayi goal command holds the goal lock. Nothing changed.") from None
            step = min(lock_backoff(attempt, rand), APPROVE_LOCK_S - waited)
            sleep(step)
            waited += step
            attempt += 1


def approve(ctx, goal, builder, tester, model, effort, task_budget_uu, goal_budget_uu, budgets=(), keep=None,
            tester_model="", tester_effort="", plan_hours=None, wait_hours=None, accept_proposed=None, turns=None):
    """The owner's approval of a plan (W9.R5.5, W9.R5.6). Refused (2, nothing changed) unless every check passes.
    `turns` (the panel's approval only, never a word of the command line): the next builders and testers, each a dict
    of builder, tester, model, effort, tester_model, tester_effort. The kept tasks take the pairs in turn, the first
    task the named builder and tester, so one helper does not build every task of a goal.
    With `accept_proposed` (W54) the proposal is made again and must have that id; its numbers fill what the owner did
    not give."""
    _need_goal(goal)
    if accept_proposed is not None and not _PROPOSAL_ID.fullmatch(accept_proposed):
        raise UsageError("goal approve: --accept-proposed is the proposal id that goal show printed (8 hex digits)")
    if accept_proposed is None and (task_budget_uu is None or goal_budget_uu is None):
        raise UsageError("goal approve: --task-budget-uu and --goal-budget-uu are needed, or --accept-proposed ID")
    per_task_override = _parse_budgets(budgets)
    for k in keep or ():
        _need_task(k)
    _owner(ctx, {"type": "panel_approve", "goal": goal})
    _guard(ctx)
    _exists(ctx, goal)
    lock = _approve_locked(ctx)  # G-0677q: a busy lock is a wait, not a failed candidate
    try:
        _tamper_check(ctx)
        _housekeeping(ctx, holding=True)
        g = gs.read_goal(ctx.root, goal)
        if g["plan"] is None or g["approved"] or g["stopped"]:
            raise Refused(f"Goal {goal} has no plan that waits for approval. Nothing changed.")
        if gs.plan_now(ctx.root, g, ctx.now) >= g["plan"]["deadline"]:
            raise Refused("This approval timed out and was denied. Nothing changed.")
        guide = g["guide"]
        b, t, model, effort = _pair_checked(ctx, guide, builder, tester, model, effort, tester_model, tester_effort)
        r = (ctx.gate or gr._gate)(ctx.root, guide, None)
        if getattr(r, "code", 2) != 0:
            raise Refused(f"agent check {guide} did not pass, so it cannot be gated. Nothing changed.")
        # The helpers take turns for each task (the owner, 2026-12-13): each further pair is checked as the first one is.
        pairs = [{"builder": builder, "tester": tester, "model": model, "effort": effort, "tester_model": tester_model,
                  "tester_effort": tester_effort, "agent": b}]
        for turn in turns or ():
            tb, _tt, tm, te = _pair_checked(ctx, guide, turn["builder"], turn["tester"], turn.get("model"), turn.get("effort"),
                                            turn.get("tester_model") or "", turn.get("tester_effort") or "")
            pairs.append({"builder": turn["builder"], "tester": turn["tester"], "model": tm, "effort": te,
                          "tester_model": turn.get("tester_model") or "", "tester_effort": turn.get("tester_effort") or "",
                          "agent": tb})
        if not gr.GIT.root_ok(ctx.root):
            raise Refused("The root is not a git work tree with a local main branch. Nothing changed.")
        packets = [p for p, _t in _packets(ctx, goal)]
        kept = [p for p in packets if keep is None or p.id in keep]
        if keep is not None and len(kept) != len(set(keep)):
            raise Refused("--keep must name tasks of the plan. Nothing changed.")
        if not kept:
            raise Refused("No task would be kept. Nothing changed.")
        need = roleseats.timeout_need(max(p.size for p in kept))
        if b.timeout_minutes < need:
            raise Refused(f"The builder's timeout_minutes in agents.yaml is {b.timeout_minutes}; the largest task "
                          f"needs at least {need} (1.5 times its size). Nothing changed.")
        task_turns = {}
        for i, p in enumerate(kept):
            pair = pairs[i % len(pairs)]
            if pair is pairs[0]:
                continue
            if pair["agent"].timeout_minutes < roleseats.timeout_need(p.size):
                raise Refused(f"The builder {pair['builder']} has a timeout_minutes in agents.yaml of "
                              f"{pair['agent'].timeout_minutes}; task {p.id} needs at least {roleseats.timeout_need(p.size)} "
                              "(1.5 times its size). Nothing changed.")
            task_turns[p.id] = {k: v for k, v in pair.items() if k != "agent"}
        if any(k not in [p.id for p in kept] for k in per_task_override):
            raise Refused("--budget names a task that is not kept. Nothing changed.")
        accepted, accepted_goal, proposal = [], None, None
        if accept_proposed is not None:
            proposal = _proposal(ctx, goal, builder, tester, model, effort, tester_model, tester_effort)
            if proposal.id != accept_proposed:
                raise Refused("The proposal changed since you read it (its id is not the one you gave). Run goal show "
                              "again. Nothing changed.")
            props = proposal.by_task()
            missing = [p.id for p in kept if p.id not in per_task_override and task_budget_uu is None
                       and props[p.id].no_history]
            if missing:
                raise Refused("No history for " + ", ".join(missing) + ": give a number with --budget T-NN=N or "
                              "--task-budget-uu. Nothing changed.")
        per_task = {}
        for p in kept:
            if p.id in per_task_override:
                per_task[p.id] = per_task_override[p.id]
            elif task_budget_uu is not None:
                per_task[p.id] = task_budget_uu
            else:
                per_task[p.id] = proposal.by_task()[p.id].total
                accepted.append((p.id, per_task[p.id]))
        if goal_budget_uu is None:
            goal_budget_uu = accepted_goal = sum(per_task.values()) + g["plan_budget_uu"]
        if proposal is not None:  # W54, open question 3 of the design: a warning, never a refusal
            for p in kept:
                floor = gpr.kiro_floor(proposal.by_task()[p.id])
                if per_task[p.id] < floor:
                    ctx.warn(f"Warning: task {p.id} has {per_task[p.id]} UU, less than the {floor} UU its runs on a "
                             "platform read by runs need; such a run is refused at its start.")
        if goalbudget.approval_problem(per_task, goal_budget_uu, _per_day(ctx), g["plan_budget_uu"]):
            raise Refused("Every task needs a budget from 1 UU to limits.per_day, and the goal budget must cover the "
                          "task budgets and the planning budget. Nothing changed.")
        for v, what in ((plan_hours, "--plan-hours"), (wait_hours, "--wait-hours")):
            if v is not None and not 1 <= v <= 168:
                raise Refused(f"{what} must be 1 to 168. Nothing changed.")
        ctx.say(f"Approving goal {goal}: {len(kept)} tasks, {len(packets) - len(kept)} dropped. Guide {guide}, builder "
                f"{builder}, tester {tester}. Model {model}, effort {effort}.",
                "  Task budgets: " + ", ".join(f"{p.id} {per_task[p.id]} UU" for p in kept)
                + f". Goal budget {goal_budget_uu} UU (the planning run's {g['plan_budget_uu']} UU is inside it).",
                *(f"  Task {i}: builder {w['builder']}, tester {w['tester']} (the helpers take turns)."
                  for i, w in task_turns.items()),
                *_mode_lines(ctx, goal, [("guide", guide), ("builder", builder), ("tester", tester)]))
        if wait_hours is not None or plan_hours is not None:
            g2 = dict(g)
            if wait_hours is not None:
                g2["wait_hours"] = wait_hours
            if plan_hours is not None:
                g2["plan_hours"] = plan_hours
            gs.write_goal(ctx.root, goal, g2)
        try:
            from umwayi import goalcombine as _gc  # late: only the approval needs the publish mode
            mode = _gc.GOAL if _gc.want_combined(len(kept), ctx.root) else _gc.TASK
            gs.approve_plan(ctx.root, goal, builder=builder, tester=tester, guide=guide, model=model, effort=effort,
                            task_budget_uu=next(iter(per_task.values())), goal_budget_uu=goal_budget_uu, budgets=per_task,
                            keep=None if keep is None else [p.id for p in kept], tester_model=tester_model,
                            tester_effort=tester_effort, per_day=_per_day(ctx), when=ctx.when, now=ctx.now,
                            accepted=gs.accepted_items(accepted, accepted_goal), turns=task_turns, pr_mode=mode)
        except gs.RecordFailed:
            raise
        except gs.GoalError as e:
            raise Refused(f"{str(e).rstrip('.')}. Nothing changed.") from None
    finally:
        lock.__exit__(None, None, None)
    gr.remove_plan_worktree(ctx.env(), goal)
    if b.platform == t.platform and (tester_model or "") == (model or "") and tester_model:
        ctx.warn(f"Warning: the builder and the tester share the platform {b.platform} and the model {model}, so their "
                 "independence is weak.")
    if accepted or accepted_goal is not None:
        ctx.say("Taken from the proposal: " + gs.accepted_items(accepted, accepted_goal) + " UU. These are now your "
                "numbers and the hard caps; nothing raises them.")
    ctx.say(f"Approved goal {goal}: {len(kept)} tasks queued, {len(packets) - len(kept)} dropped. Nothing was started.",
            f"Publish mode: one pull request per {'goal' if mode == 'goal' else 'task'}.",
            f"Run the first task with: umwayi goal run {goal}")
    late = _late_approval()
    if late:
        ctx.say(late)
    return OK


def _late_approval():
    """G-0636: the late approval line of a loop that knows its seconds left (the loop's own process), else nothing."""
    from umwayi import goalloop  # late: goalloop imports this module
    return goalloop.late_approval_text(goalloop._build_left())


def accept_plan(ctx, goal):
    """`goal accept-plan G`: the owner takes a kept over budget plan at its measured cost, so it waits for approval.

    Needs a terminal. Refused (2, nothing changed) when the goal has no kept plan, already has a plan, is approved or
    stopped, or its kept file cannot be read. On success plan.json holds the kept tasks, the plan budget equals the cost,
    the refusal is cleared, one queue row waits and one logbook entry names the goal, the cost and the old plan budget.
    Starts nothing."""
    _need_goal(goal)
    _owner(ctx)
    _guard(ctx)
    _exists(ctx, goal)
    before = gs.read_goal(ctx.root, goal)
    cost, old = before.get(gs.PLAN_SPENT_KEY), before.get("plan_budget_uu")
    lock = _locked(ctx)
    try:
        _tamper_check(ctx)
        _housekeeping(ctx, holding=True)
        try:
            gs.accept_kept_plan(ctx.root, goal, when=ctx.when, now=ctx.now)
        except gs.RecordFailed:
            raise
        except gs.GoalError as e:
            raise Refused(f"{str(e).rstrip('.')}. Nothing changed.") from None
    finally:
        lock.__exit__(None, None, None)
    ctx.say(f"Goal {goal} kept plan accepted at cost {cost} UU (old plan budget {old} UU). It waits for approval.",
            f"Read it with: umwayi goal show {goal}",
            f"Approve it with: umwayi goal approve {goal} --builder NAME --tester NAME --model M --effort E "
            "--task-budget-uu N --goal-budget-uu N")
    _print_show(ctx, goal)
    return OK


# ----------------------------------------------------------------------------------------------- run


def run(ctx, goal):
    """`goal run G`: the supervisor runs the next task whose turn has come (W9.R6.6), then the report (W9.R20.2)."""
    _need_goal(goal)
    _guard(ctx)
    _exists(ctx, goal)
    o = _run_one(ctx, goal)
    skipped = set()
    current = goal
    while _refillable(o):  # G-0052 T-02: a task ended in review, so look for the next one
        if _ready_count(ctx) >= 1:
            break  # one task beyond the open pull request is ready
        pick = _next_runnable(ctx, current, skipped)
        if pick is None:
            break
        current, task = pick
        ctx.say(f"Refill: goal {current} task {task} starts next.")
        # G-0563: name the task only when the first startable one is not the one the refill chose
        o = _run_one(ctx, current, task if task != gr.next_queued(ctx.root, current) else None)
    return o.exit


def loop(ctx, goal, wait_seconds=60):
    """`goal loop G [--wait-seconds N]` (G-0052 T-03): passes that observe merges, publish a ready task when the slot is free and
    run the next runnable task, until the goal is stopped, the kill switch is on, the goal is done or a task fails. It waits only
    at owner gates. `goal loop all` (G-0076) does the same over every approved goal that is not stopped, and a failed task halts
    only its own goal. The steps are in `umwayi/goalloop.py`. Exit 0, 2, 3 or 64, never 1. When the loop ends to restart
    (G-0135, `main` moved), the command names itself and exits 3; it starts no process."""
    from umwayi import goalloop  # late: the other goal commands load nothing of the loop

    every = goal == goalloop.ALL
    if not every:
        _need_goal(goal)
    goalloop.check_wait(wait_seconds)
    _guard(ctx)
    if not every:
        _exists(ctx, goal)
    code = goalloop.run_loop(ctx, goal, wait_seconds)
    return _loop_again(ctx, goal, wait_seconds) if code == goalloop.RESTART else code


def _loop_again(ctx, goal, wait_seconds):
    """G-0135: `main` moved. The command starts no process (only the run of a helper does), so it names the command and
    answers Ask me first: whoever started the loop starts it again."""
    ctx.say(f"Start it with: umwayi goal loop {goal} --wait-seconds {wait_seconds}")
    return ASK


def _run_one(ctx, goal, task=None):
    """One supervised run of the next task of `goal` (G-0563: of `task` when the caller names it), then the owner line, the report and the auto publish."""
    env = ctx.env()
    try:
        o = gr.supervise(env, goal, task) if task else gr.supervise(env, goal)
    except gs.GoalLockBusy as e:
        raise AskFirst(str(e)) from None
    if o.state == "needs owner":
        t = _waiting_task(ctx, goal)
        if t is not None:
            a = t["approval"]
            lines = _needs_you_lines(ctx, goal, t, gw.approval_sentence(_approval(goal, t), max(env.now(), a["asked"])) if a else "")
            if _shadow_run(ctx):  # G-0686e (R2-07): the panel's line for one wait, said once for the same cause
                lines = tuple(x for x in (_said_once(ctx, f"needs:{goal}:{t['id']}:{t['reason']}", line) for line in lines) if x)
            ctx.say(*lines)  # G-0635: `ctx.now` is the time the pass began, before the run wrote `asked`
    if not (o.word == "waiting" and o.state != "needs owner"):  # G-0635: a run that began nothing has no report to dump
        _print_report(ctx, goal, write=True, short=_shadow_run(ctx))  # G-0655: in shadow mode three lines, the file has the rest
    auto_publish(ctx, goal)
    return o


def _refillable(o):
    """True only when a task just ended in review. A failed, stopped or needs-owner task, a refusal, and a run that started
    nothing (`waiting`, `all_merged`) end the refill."""
    return o.exit == OK and o.state == "in review" and o.word not in ("waiting", "all_merged")


def _ready_count(ctx):
    """Tasks in review, of any goal that is not stopped, with no draft pull request in the logbook. A logbook view that cannot
    be read counts as one ready task, so nothing more starts."""
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return 1
    n = 0
    for goal, view in views.items():
        if view.stopped:
            continue
        n += sum(1 for task, tv in view.tasks.items() if tv.state == "in review" and not _published(ctx, goal, task))
    return n


def _next_runnable(ctx, first, skipped, halted=(), why=None):
    """(goal, task) of the next queued task that may start: the goal just run first, then the others in order (with `first`
    None, every goal in order). A goal that is not approved, is stopped or is in `halted` is skipped. A task whose task budget
    or goal budget would be passed is not started: one line names that budget, once, and the search goes on."""
    goals = ([first] if first else []) + [g for g in gs.list_goals(ctx.root) if g != first]
    order = None
    for goal in goals:
        if goal in halted:
            continue
        try:
            g = gs.read_goal(ctx.root, goal)
            if not g["approved"] or g["stopped"]:
                continue
            candidates = gr.queued_candidates(ctx.root, goal)
        except UmwayiError:
            continue
        if candidates:  # C3: a goal waits for the unfinished goal whose files it reads, so modules are built from the core up
            from umwayi import goalfiles  # G-0672: here and not at the top, goalfiles reads goalrun, which imports this module through goalci
            if order is None:
                beside = {}  # N25 (Q-1910): goals that only read a doc or test another goal changes start beside it
                order = goalfiles.order_map(ctx.root, skipped=beside)
            if goal not in order and goal in beside and (goal, "beside") not in skipped:
                skipped.add((goal, "beside"))
                said = _said_once(ctx, f"beside:{goal}", goalfiles.beside_line(goal, *beside[goal]))
                if said:
                    ctx.say(said)
            if goal in order:
                if why is not None:  # N-16: every candidate of this goal is passed over for the order
                    why.update({(goal, c): "order" for c in candidates})
                if (goal, "order") not in skipped:
                    skipped.add((goal, "order"))
                    said = _said_once(ctx, f"order:{goal}", goalfiles.order_line(goal, *order[goal]))  # G-0686e (R2-22): once for each pair, again only when it changes
                    if said:
                        ctx.say(said)
                continue
        for task in candidates:
            # G-0563: the first queued task that is free (no other run holds its task lock) and may start past the
            # earlier ones (`start_past`, already true for each candidate); the later ones of the goal are tried in turn
            if not gs.task_free(ctx.root, goal, task):
                if why is not None:
                    why[(goal, task)] = "lock"
                if (goal, task, "lock") not in skipped:  # G-0615: say why the pick passed it, once per loop run
                    skipped.add((goal, task, "lock"))
                    ctx.say(f"Refill: goal {goal} task {task} is passed over: another run holds its task lock.")
                continue  # (G-0256) another goal run holds this task
            settle_pending_allowance(ctx, goal, task)  # Q-1901, N-16: before the budget is read, so a spent task budget does not hide a `not added yet` allowance the start adds itself
            which = gr.budget_block(ctx.root, goal, task)
            if which is None and gr.task_budget_spent(ctx.root, goal, task):
                # G-0666a (e2e 31): open mode lets a budget pass, but a task with nothing left stops at once for budget. Every loop of the
                # slice reads the same record, so none of them picks it: the task waits for the panel's allowance, as a failed unit waits for a reset.
                which = "task"
            if which is None:
                return goal, task
            if why is not None:
                why[(goal, task)] = "budget"
            if (goal, task) not in skipped:
                skipped.add((goal, task))
                ctx.say(f"Refill: goal {goal} task {task} is not started, it would pass its {which} budget.")
    return None


_PUBLISHED_ADDED = re.compile(r"Goal (G-[A-Z]?[0-9]{4,6}) task (T-[0-9]{2,4}): draft pull request attempt ended")


def _published_set(ctx):
    """Scan 10 (Q-0376): every (goal, task) `_published` is True for, from ONE checked read of the logbook, or None when
    it cannot be read. The loop asked `_published` once for each task in review, several times in a pass, and each ask
    read and checked the whole logbook. Nothing is kept between calls: each call is a fresh, tamper checked read."""
    try:
        entries = logbook.read_checked(ctx.root)
    except (UmwayiError, OSError):
        return None
    found = set()
    for e in entries:
        m = _PUBLISHED_ADDED.fullmatch(e.added) if "Opened as a draft: 1" in e.checked else None
        if m:
            found.add((m.group(1), m.group(2)))
    return found


def _published(ctx, goal, task) -> bool:
    """True when the logbook says a draft pull request of this task was opened (the second entry of umwayi/goalpr.py)."""
    want = f"Goal {goal} task {task}: draft pull request attempt ended"
    try:
        entries = logbook.read_checked(ctx.root)
    except (UmwayiError, OSError):
        return False
    return any(e.added == want and "Opened as a draft: 1" in e.checked for e in entries)


def auto_publish(ctx, goal, only=None):
    """After `goal run`: every task of the goal that is in review and not yet published is published as `goal publish` would do it
    (push and a DRAFT pull request), with no command from the owner (owner, 2026-12-08). Only when `origin` is one GitHub repo; the push
    still asks the rules (`goal_publish`), so with no Yes rule nothing is pushed and one line says why. Never merges or marks ready.
    It does not change the exit code of `goal run`: the task is in review either way. With `only` (a task id) no other task is tried.
    Returns {task: the word of its push, or None when no push ran or the push went through}: the goal loop starts one fix
    try for a task whose word is in PUBLISH_CONFLICT_WORDS (Q-0543)."""
    from umwayi import goalcombine, goalpush, goalsync  # late, as in publish
    words = {}
    try:  # the same record the push trusts: the tamper checked logbook view, not the task file
        view = gs.view(ctx.root).get(goal)
    except UmwayiError:
        return words
    if view is None or view.stopped:
        return words
    try:
        combined = goalcombine.is_combined(gs.read_goal(ctx.root, goal))
    except UmwayiError:
        combined = False
    if combined:  # step 18: a combined goal's tasks wait for the goal; no task is published alone
        ctx.say(f"Goal {goal} combines into one pull request: its tasks in review wait for the goal.")
        return words
    tasks = sorted(task for task, tv in view.tasks.items() if tv.state == "in review" and only in (None, task))
    if not tasks:
        return words
    repo = goalpush.origin_repo(ctx.root)
    if repo is None:
        return words  # no GitHub origin: a local root has nothing to publish to
    for task in tasks:
        if _published(ctx, goal, task):
            continue
        with goalsync.publish_claim(ctx.root, goal, task) as mine:  # G-0686c (R3-06): one publisher per task; the second stays quiet
            if not mine or _published(ctx, goal, task):  # held by another loop, or it finished between the first look and the claim
                continue
            ctx.say(f"Auto publish: goal {goal} task {task} is in review; publishing it to {repo}.")
            try:
                with goalsync.publishing(ctx.root):  # G-0135: as `publish` holds it for each task
                    words[task] = _publish_checked(ctx, goal, task, repo, False)[1]
            except UmwayiError as e:
                ctx.warn(f"Auto publish of goal {goal} task {task} stopped: {str(e).rstrip('.')}. Nothing more was tried.")
    return words


def _waiting_task(ctx, goal):
    for task in gs.list_tasks(ctx.root, goal):
        t = gs.read_task(ctx.root, goal, task)
        if t["state"] == "needs owner":
            return t
    return None


def _approval(goal, t):
    a = t["approval"]
    return gw.Approval("needs-owner", goal, t["id"], a["asked"], a["deadline"])


# ----------------------------------------------------------------------------------------------- answer, merged, stop


def _locked(ctx):
    try:
        lock = gs.lock(ctx.root)
        lock.__enter__()
    except gs.GoalLockBusy:
        raise Refused("Another umwayi goal command holds the goal lock. Nothing changed.") from None
    return lock


ANSWER_LOCK_S = 30  # Q-0629: how long `goal answer` waits for the goal lock, polling, before it refuses
ANSWER_LOCK_POLL_S = 0.5  # the wait between two takes; 60 takes make the 30 seconds above


def _answer_locked(ctx, sleep=time.sleep):
    """The goal lock for `goal answer`, waited for up to `ANSWER_LOCK_S` seconds. The loop holds the lock while
    it looks at a task, so an answer at once would always lose to it. Raises `Refused` with one fixed line when
    the wait runs out. It stays an owner command: the terminal check runs before this wait."""
    tries = int(ANSWER_LOCK_S / ANSWER_LOCK_POLL_S)
    for attempt in range(tries):
        try:
            lock = gs.lock(ctx.root)
            lock.__enter__()
            return lock
        except gs.GoalLockBusy:
            if attempt + 1 >= tries:
                raise Refused("Goal answer waited 30 seconds for the goal lock. Nothing changed.") from None
            sleep(ANSWER_LOCK_POLL_S)


def answer(ctx, goal, task, word):
    """The owner's answer to a task that needs them (W9.R9.6). It is not a Yes to the rules.

    Auto-8: when the panel ran it (not a person) and it is refused or fails, one logbook entry says so."""
    try:
        return _answer(ctx, goal, task, word)
    except (UmwayiError, OSError):
        if ctx.panel == "panel_answer" and not ctx.tty():
            _note_panel_refusal(ctx, "umwayi goal answer", goal, task)
        raise


def _panel_renews(ctx) -> bool:
    """G-0666a (e2e 31: the panel said `yes as a retry` for a task with 500 UU spent of 120 UU that had its one allowance, and the next start
    stopped at once): a yes the panel gives, in open budget mode, renews the allowance. A supervisor that restarts a service on purpose resets
    its backoff counter first (systemd `Restart=` with `StartLimitIntervalSec`): the fix landed, so the retry gets a full budget, not the
    leftovers of the failed tries. A person's yes keeps the one allowance. The goal budget still caps it (`left`), and a goal budget of
    nothing still refuses."""
    return ctx.panel == "panel_answer" and budget.open_mode(ctx.root)


OWN_LEFTOVER_KINDS = ("folder", "registration", "task-branch")  # what the start of the task clears itself (`goalrun._Run.clear_own_leftover`, `park_leftover_branch`)


def _cannot_start_now(ctx, goal, task, at_start=False):
    """G-0681f: a fixed word when the task would stop at once at its start (the worktree cap is met, or a worktree, branch or folder of it is left over and
    there is no resume point), else None. Reads only; a read that fails says None, so the allowance is granted as before.
    Q-1901 (e2e53 G-M0191 T-01: three yes answers, each `not added yet (leftover)`, and the task never built): `at_start` is True when the
    loop is about to start the task. The start clears the task's own folder, registration and branch itself, so only another kind of leftover (or
    the cap) still stops it then."""
    try:
        found = gg.leftover(ctx.root, goal, task)
        if any(kind == "cap" for kind, _text in found):
            return "worktree_cap"
        if at_start:
            found = [f for f in found if f[0] not in OWN_LEFTOVER_KINDS]
        if found and gr.resume_point(ctx.root, goal, task) is None:
            return "leftover"
    except Exception:  # noqa: BLE001
        return None
    return None


def _pending_path(ctx, goal, task):
    return gs.goal_dir(ctx.root, goal) / f"{gs._task_id(task)}.allowance-pending.json"


def _pending_note(ctx, goal, task, on, renew=False) -> bool:
    """Q-1446 (e2e36: `not added yet` was said and the later grant said nothing about it): a small file beside the task file marks the
    `not added yet` line of this goal and task. `on` True writes it (Q-1901: with whether the panel's yes was a renewal, so the start that adds it later keeps that), False removes it and returns whether
    it was there. Never raises."""
    try:
        path = _pending_path(ctx, goal, task)
        if on:
            fsutil.atomic_write(path, json.dumps({"pending": True, "renew": bool(renew)}).encode("utf-8") + b"\n", 0o600)
            return True
        found = path.exists()
        if found:
            path.unlink()
        return found
    except Exception:  # noqa: BLE001  a note about a note never stops an answer
        return False


LINE_ADDED_AFTER = "Allowance: goal %s task %s: the allowance that was not added yet is added now, because the task can start."


def _grant_allowance(ctx, goal, task, prev_reason=None, renew=None, at_start=False):
    """Muse try 7, budget: the one allowance of a task answered yes with its budget spent.

    When spent is at or over the task budget and the task never got one, the task budget becomes spent plus the
    original budget, so the rerun has the full original budget again. The packet sha is renewed with it on purpose,
    so the next start does not see a changed packet. The grant is capped by what the goal budget has left. No grant
    when the task waited as pr_closed (its pull request was closed) or the goal is stopped by the owner; fix_cap and
    budget stops grant as before. Returns the extra printed lines. The grant line names the goal, the task, the UU
    added and the goal budget left, and the same entry is kept in the goal record, since the logbook words are a
    closed list. Runs inside the answer lock, after the requeue; its own errors stay unwrapped, because the answer
    already changed the state."""
    if prev_reason == "pr_closed":
        return []
    t = gs.read_task(ctx.root, goal, task)
    budget = t["packet"].get("budget_uu")
    spent = int(t.get("spent_uu") or 0)
    if not (isinstance(budget, int) and not isinstance(budget, bool)):
        return []
    if spent < budget:
        return []
    renews = _panel_renews(ctx) if renew is None else renew
    if (gs.ALLOWANCE_UU_KEY in t or gs.ALLOWANCE_AT_KEY in t) and not renews:
        day = t.get(gs.ALLOWANCE_AT_KEY, "")
        return [f"The task already got its one allowance on {day}. Raise its budget in the goal instead."]
    g = gs.read_goal(ctx.root, goal)
    if g.get("stopped") == "owner":
        return []
    why = _cannot_start_now(ctx, goal, task, at_start)
    if why:  # G-0681f (e2e33 C3: 120 UU added to tasks that then died at once as leftover): the allowance is one per task, so it waits for a start that can happen
        _pending_note(ctx, goal, task, True, renews)  # Q-1446: the grant that follows says so once; Q-1901: the next start adds it
        return [f"Allowance: goal {goal} task {task}: not added yet, the task cannot start now ({why}). It is added at the next start, once the task can start."]
    goal_budget = g.get("goal_budget_uu")
    left = (goal_budget - _spent(ctx, goal)) if (isinstance(goal_budget, int) and not isinstance(goal_budget, bool)) else 0
    prior = t.get(gs.ALLOWANCE_UU_KEY)
    base = prior if isinstance(prior, int) and not isinstance(prior, bool) and prior >= 1 else budget  # G-0666a: a renewal is as large as the first allowance, not the raised budget
    if left <= 0 and renews:
        left = base  # G-0666a: open mode does not hold a run to the goal budget either, so the panel's retry is not refused for it
    if left <= 0:
        return ["The goal budget is spent too."]
    added = min(base, left)
    packet = dict(t["packet"], budget_uu=spent + added)
    sha = gp.packet_from_dict(packet).sha256()
    gs.write_task(ctx.root, goal, task, dict(t, packet=packet, sha256=sha,
                                            **{gs.ALLOWANCE_UU_KEY: added, gs.ALLOWANCE_AT_KEY: ctx.when}))
    write_failed = False
    try:
        gg = gs.read_goal(ctx.root, goal)
        prev_list = list(gg.get(gs.ALLOWANCES_KEY, []) or [])
        prev_list.append({"task": task, "uu": added, "left": left, "day": ctx.when})
        gs.write_goal(ctx.root, goal, dict(gg, **{gs.ALLOWANCES_KEY: prev_list}))
    except Exception:  # noqa: BLE001 the task grant stands; a goal record that cannot be written does not undo it
        write_failed = True
    grant_line = f"Allowance: goal {goal} task {task}: {added} UU added, goal budget left {left} UU."
    if _pending_note(ctx, goal, task, False):  # Q-1446: said once, for the same goal and task
        grant_line = LINE_ADDED_AFTER % (goal, task) + " " + grant_line[len("Allowance: "):]
    if write_failed:
        return [grant_line, "Allowance: the goal record could not be written, so the grant is not recorded there."]
    if added < budget:
        return [f"The goal budget has only {left} UU left, so the allowance is {left} UU.", grant_line]
    return [grant_line]


def settle_pending_allowance(ctx, goal, task) -> bool:
    """Q-1901 (e2e53 G-M0191 T-01 waited over 10 hours: the panel said yes three times, each yes said `not added yet (leftover)`, and the line promised
    "the next yes" that nobody gives for a task that is queued): a start that finds the mark of a `not added yet` line (`T-NN.allowance-pending.json`)
    adds the allowance now, once, when nothing but what the start clears itself still stops it (`_cannot_start_now` with `at_start`). Run by the
    pick of the loop (`_next_runnable`) for the task it picked, under the goal lock as a yes is. The grant removes the mark, so a second start adds
    nothing. A task with no mark, a task that is not queued, and any read or write that fails do nothing: the pick goes on as before. True when the
    allowance was added."""
    try:
        path = _pending_path(ctx, goal, task)
        if not path.exists():
            return False
        t = gs.read_task(ctx.root, goal, task)
        if t.get("state") != "queued" or _cannot_start_now(ctx, goal, task, at_start=True):
            return False
        try:
            renew = bool(json.loads(path.read_text(encoding="utf-8")).get("renew"))
        except (OSError, ValueError, AttributeError):
            renew = False
        lock = gs.lock(ctx.root)
        lock.__enter__()  # one try: a busy goal lock leaves the mark for the next pick, the pick never waits for it
        try:
            lines = _grant_allowance(ctx, goal, task, renew=renew, at_start=True)
            _pending_note(ctx, goal, task, False)  # a grant that added nothing (no room, owner stop) must not be tried at every pick
        finally:
            lock.__exit__(None, None, None)
        if lines:
            ctx.say(*lines)
        return any("UU added" in line for line in lines)
    except Exception:  # noqa: BLE001  the pick never stops for a note about an allowance
        return False


LINE_NO_ROOM = ("Goal %s task %s: nothing is left of the task budget and no allowance was added, so a rerun would stop at once. "
                "It is not started; it waits for the panel's allowance.")  # G-0687c (R2-10)


LINE_NO_ROOM_REFUSED = ("Goal %s task %s: nothing is left of the task budget and this yes can add no allowance (%s), so a rerun would stop at once. "
                        "The yes is refused and nothing changed.")  # G-0689b (R2-10): read before the answer is written


def _room_for_yes(ctx, goal, task):
    """G-0689b (R2-10, e2e34 lines 445-461: a yes queued a rerun that stopped at once for budget): in open budget mode the task's spent UU
    are at or over its budget, and `_grant_allowance` would add nothing (the task waited as `pr_closed`, or the owner stopped the goal),
    so the panel's yes is refused with one line before any state is written. A task whose allowance waits for a start that can happen
    (`_cannot_start_now`) is left to the grant. Reads only; a read that fails lets the yes through, as before."""
    try:
        if not gr.task_budget_spent(ctx.root, goal, task) or _cannot_start_now(ctx, goal, task):
            return
        t = gs.read_task(ctx.root, goal, task)
        if t.get("state") == "needs owner" and t.get("reason") == "pr_closed":
            why = "its pull request was closed"
        elif gs.read_goal(ctx.root, goal).get("stopped") == "owner":
            why = "the owner stopped the goal"
        else:
            return
    except Exception:  # noqa: BLE001
        return
    raise Refused(LINE_NO_ROOM_REFUSED % (goal, task, why))


def _free_for_yes(ctx, goal, task):
    """G-0686c (R3-05, e2e34 lines 593, 630, 639, 720, 747): the panel's yes on a task whose start meets the worktree cap restarted nothing:
    the task ended as `worktree_cap` at once, or the allowance was held back, and the loop said "queued again" for a start that could not
    happen. Before the yes is written the sweep gives back the worktrees nobody works on (`goalrun.free_worktrees`, as the start does).
    When the cap is still met, the yes is refused with one line and nothing changes: the panel asks again after the next sweep. Only for the
    panel's yes; a person's yes keeps its text. G-0689b (R2-10): the same refusal when the task has nothing left of its budget and the yes
    can add no allowance (`_room_for_yes`), read before any state changes."""
    _room_for_yes(ctx, goal, task)
    if _cannot_start_now(ctx, goal, task) != "worktree_cap":
        return
    try:
        freed = gr.free_worktrees(ctx.root)
    except (UmwayiError, ValueError, OSError):
        freed = []
    if freed:
        shown = _said_once(ctx, "worktree_sweep", "sweep")  # G-0696a (S3-16): one sweep line for the slice while its words stay the same
        if shown:
            ctx.say(gr.WORKTREE_SWEEP_LINE.format(n=len(freed)) + shown[len("sweep"):])
    if _cannot_start_now(ctx, goal, task) == "worktree_cap":
        raise Refused(f"Goal {goal} task {task}: eight worktrees exist and none could be given back, so a yes would start nothing. "
                      "Nothing changed; the answer is asked again once a worktree is free.")


def _answer(ctx, goal, task, word):
    """The answer itself; `answer` above only adds the panel refusal entry."""
    _need_goal(goal)
    _need_task(task)
    if word not in ("yes", "no"):
        raise UsageError("goal answer: the answer is yes or no")
    _owner(ctx, {"type": "panel_answer", "goal": goal, "task": task, "answer": word})
    _exists(ctx, goal)
    if word == "yes" and ctx.panel == "panel_answer" and _shadow_run(ctx):
        _free_for_yes(ctx, goal, task)
    lock = _answer_locked(ctx, ctx.env().sleep)
    try:
        _tamper_check(ctx)
        gs.repair(ctx.root, when=ctx.when, now=ctx.now)
        try:
            _t0 = gs.read_task(ctx.root, goal, task)
            _r0 = _t0.get("reason") if isinstance(_t0, dict) and _t0.get("state") == "needs owner" else None
            prev_reason = _r0 if isinstance(_r0, str) else None
        except Exception:  # noqa: BLE001 closed: an unreadable task grants by the spent rule alone
            prev_reason = None
        try:
            gs.answer_approval(ctx.root, goal, task, word, when=ctx.when, now=ctx.now, panel=ctx.panel == "panel_answer")  # G-0646
        except gs.RecordFailed:
            raise
        except gs.GoalError as e:
            raise Refused(f"{str(e).rstrip('.')}. Nothing changed.") from None
        allowance_note = _grant_allowance(ctx, goal, task, prev_reason) if word == "yes" else []
    finally:
        lock.__exit__(None, None, None)
    if word == "yes":
        queued = f"Goal {goal} task {task} is queued again. Answering starts nothing: run it with umwayi goal run {goal}."
        if _shadow_run(ctx):  # G-0681b: no user runs a command; the loop starts the queued task by itself
            queued = f"Goal {goal} task {task} is queued again (shadow mode, no user): the loop starts it by itself."
        t = gs.read_task(ctx.root, goal, task)
        pending = any("not added yet" in n for n in allowance_note)  # G-0686e (R2-11): the allowance comes at the start, so the rerun lines say neither "added once" nor "stops at once"
        if _shadow_run(ctx):  # G-0686e (R1-12, R2-11): no person reads the steps; one line for the queue and one for the allowance
            only = list(allowance_note) or [x for x in (_allowance_line(t),) if x]
            if word == "yes" and not pending and gr.task_budget_spent(ctx.root, goal, task):  # G-0687c (R2-10): the allowance could not be added, so the pick passes the task over (`_next_runnable`); say it
                only.append(LINE_NO_ROOM % (goal, task))
            ctx.say(queued, *only)
            return OK
        if gr.resume_point(ctx.root, goal, task) is not None:  # G-0091
            ctx.say(queued, *resume_lines(t, pending), *allowance_note)
        elif gr.answered_cap_point(ctx.root, goal, task) is not None:  # muse try 5, step 10: yes after the fix
            # tries ran out, with work on its branch: the next start goes on from that branch (no builder runs),
            # so the rerun lines and the leftover warning do not apply
            ctx.say(queued, *resume_lines(t, pending), *allowance_note)
        else:
            # muse try 6, step 14: yes after the fix tries ran out, with the branch left and no worktree. A branch
            # with work is made into a worktree again and goes on from its kept commit, so the rerun lines and the
            # leftover warning do not apply; a branch with no work is made into a worktree again too and the task
            # builds from the start in it, so the rerun lines apply but no warning does. Fix 2 adds the refused kind:
            # a branch at a base main does not hold is renamed aside to a kept name and the task builds from the
            # start, so the rerun lines and the kept-branch line apply but no warning does.
            orphan = gr.answered_orphan_point(ctx.root, goal, task)
            if orphan is not None and orphan[0] == "work":
                ctx.say(queued, *resume_lines(t, pending), *allowance_note)
            elif orphan is not None and orphan[0] == "refused":
                ctx.say(queued, *rerun_lines(t, pending), *allowance_note,
                        "The task's branch sits at a base main does not hold, so the next start renames the branch "
                        "aside to a kept name (umwayi/kept/<goal>-<task>-<N>, never deleted) and builds from the "
                        "start on a fresh branch from main.")
            elif orphan is not None:
                ctx.say(queued, *rerun_lines(t, pending), *allowance_note,
                        "The task's branch holds no work, so the next start makes its worktree again from the "
                        "branch and builds from the start in it.")
            else:
                try:
                    leftover = gg.leftover(ctx.root, goal, task)
                except (UmwayiError, ValueError, OSError):
                    leftover = None
                # G-0686e: shadow mode returned above (the start clears its own leftover, `goalrun.clear_own_leftover`; one line, no command for a person)
                if leftover is not None and len(leftover) == 1 and leftover[0][0] == "task-branch":
                    ctx.say(queued, *rerun_lines(t, pending), *allowance_note,
                            f"If the branch {leftover[0][1]} is still there, the next start stops as leftover until "
                            f"you remove it with git branch -d {leftover[0][1]}.")
                else:
                    ctx.say(queued, *rerun_lines(t, pending), *allowance_note,
                            "If the task's worktree or branch is still there, the next start stops as leftover until you remove it "
                            "with git worktree remove.")
    else:
        ctx.say(f"Goal {goal} task {task} is stopped. Its worktree stays until you remove it.")
    return OK


def _allowance_line(t):
    """Muse try 7, budget: the one line that names the task's allowance, or None when it has none."""
    added = t.get(gs.ALLOWANCE_UU_KEY)
    budget = t["packet"].get("budget_uu")
    if not (isinstance(added, int) and not isinstance(added, bool) and added >= 1):
        return None
    if not (isinstance(budget, int) and not isinstance(budget, bool)):
        return None
    return (f"Allowance: {added} UU added once, so the rerun has {budget} UU. "
            "(the budget is raised once per task)")


def rerun_lines(t, pending=False):
    """B2 of the self-build blockers: what yes means for a task, said before it runs. Yes runs the task again from its packet: the builder
    starts over, then the tester and the check. The task budget is not reset by a rerun, so the UU left is said here, from the task file.
    G-0686e: `pending` is True when the answer said the allowance is not added yet (the task cannot start now); the lines then do not name an
    earlier allowance or say that the next start stops at once."""
    line = None if pending else _allowance_line(t)
    return ["Yes means run it again: the builder starts the task over from its packet, then the tester and the guide's check.",
            *([line] if line is not None else []), *_budget_lines(t, pending)]


def resume_lines(t, pending=False):
    """G-0091: what yes means for a stale task whose commit is kept (`goalrun.resume_point`). `pending` as in `rerun_lines`."""
    line = None if pending else _allowance_line(t)
    return ["Yes means go on from the kept commit: umwayi merges main into the task branch, then the tester and the guide's "
            "check run. No builder runs.", *([line] if line is not None else []), *_budget_lines(t, pending)]


def _budget_lines(t, pending=False):
    budget = t["packet"].get("budget_uu")
    spent = int(t.get("spent_uu") or 0)
    lines = []
    if isinstance(budget, int) and not isinstance(budget, bool):
        left = max(budget - spent, 0)
        lines.append(f"Budget of the rerun: {left} of {budget} UU left ({spent} UU already spent on this task; a rerun does not reset it).")
        if left == 0 and not pending:
            lines.append("Nothing is left of the task budget, so the next start stops at once for budget.")
    return lines


def merged(ctx, goal, task, commit=None, by=None, words=None):
    """The owner's declaration that a task is merged (W9.R17.3): the commit must exist and be on the local main.

    M0030: `by` (a fixed word) and `words` (one short printable line) are an optional owner chat yes; both are kept in
    the state entry and the task event.

    Auto-8: when the panel ran it (not a person) and it is refused or fails, one logbook entry says so."""
    try:
        return _merged(ctx, goal, task, commit, by, words)
    except (UmwayiError, OSError):
        if ctx.panel == "panel_merged" and not ctx.tty():
            _note_panel_refusal(ctx, "umwayi goal merged", goal, task)
        raise


def _scrub_words(words: str) -> str:
    """G-0489: the owner's words with the same scrub as the judge reasons (`panel.scrub_reason`) after the message scrub of
    the scribe (`scribe.scrub_message`, which also takes the secret like names and Bearer words). Keys, emails and
    `password=...` assignments become placeholders. The caller checks the length after this."""
    from umwayi import panel, scribe
    return panel.scrub_reason(scribe.scrub_message(words, limit=10 * goallog.CHAT_WORDS_MAX), cap=10 * goallog.CHAT_WORDS_MAX)


def _claim_ok(ctx, by):
    """G-0489 (guide G-0367 point 1): the words of a merge claim are tied to the caller (the body line `Owner stop: yes` is not read
    any more, owner order 2026-12-27; the claim is checked here instead): `--by panel` only on the panel path (`ctx.panel == panel_merged`, no terminal, the rules
    Yes already checked), and `--by owner` only at a terminal. The words are a claim, not a proof."""
    if by is None:
        return
    on_panel_path = ctx.panel == "panel_merged" and not ctx.tty()
    if by == "panel" and not on_panel_path:
        raise Refused("--by panel is only for the panel path under the owner's rule for merges. Nothing changed.")
    if by == "owner" and on_panel_path:
        raise Refused("--by owner needs the owner at a terminal, not the panel. Nothing changed.")


def _merged(ctx, goal, task, commit=None, by=None, words=None):
    """The declaration itself; `merged` above only adds the panel refusal entry."""
    _need_goal(goal)
    _need_task(task)
    if (by is None) != (words is None):
        raise UsageError("goal merged: --by and --words go together")
    if by is not None and not goallog.chat_by(by):
        raise UsageError("goal merged: --by is one of " + ", ".join(goallog.CHAT_BY))
    scrubbed = False
    if words is not None:
        if not isinstance(words, str) or not words.isprintable():
            raise UsageError(f"goal merged: --words is one printable line of 1 to {goallog.CHAT_WORDS_MAX} characters")
        clean = _scrub_words(words)  # G-0489: before any write, so a key typed in the words never reaches the logbook
        scrubbed = clean != words
        words = clean
        if not goallog.chat_words(words):
            raise UsageError(f"goal merged: --words is one printable line of 1 to {goallog.CHAT_WORDS_MAX} characters")
    if commit is not None and not _SHA.fullmatch(commit):
        raise UsageError("goal merged: --commit is 40 or 64 lower case hex characters")
    _owner(ctx, {"type": "panel_merged", "goal": goal, "task": task, "commit": commit} if commit is not None else None)
    _claim_ok(ctx, by)
    _exists(ctx, goal)
    lock = _locked(ctx)
    try:
        _tamper_check(ctx)
        _housekeeping(ctx, holding=True)
        t = gs.read_task(ctx.root, goal, task)
        waiting = t["state"] == "needs owner" and commit is not None  # Q-0446: merged while it waited for the owner
        failed = t["state"] == "failed" and commit is not None  # Q-0592: its own pull request was merged after it failed
        if t["state"] != "in review" and not waiting and not failed:
            raise Refused(f"Goal {goal} task {task} is not in review. Nothing changed.")
        sha = commit or t["tip"]
        problem = gr.declared_merge_problem(ctx.env(), sha)
        if problem is not None:
            raise Refused("That commit is not on the local main (update main first, or name the merge commit with "
                          "--commit). Nothing changed.")
        try:
            if waiting:
                gs.merged_while_waiting(ctx.root, goal, task, sha, when=ctx.when, now=ctx.now, by=by, words=words)
            else:
                gs.change_state(ctx.root, goal, task, "merged", "declared", when=ctx.when, now=ctx.now, commit=sha,
                                by=by, words=words)
        except gs.GoalError as e:
            raise Refused(f"{str(e).rstrip('.')}. Nothing changed.") from None
        cleaned = gr.cleanup_merged(ctx.env(), goal, task, "declared")
    finally:
        lock.__exit__(None, None, None)
    ctx.say(f"Goal {goal} task {task} is merged (declared, commit {sha[:12]}).")
    if scrubbed:
        ctx.say("The words held a key or a secret like word, so they were scrubbed before they were written.")
    if cleaned == "kept":
        ctx.say("Its worktree was kept (it is not clean, or git refused). Remove it with git worktree remove.")
    return OK


def stop(ctx, goal):
    """`goal stop G` (W9.R16.3): open to everyone, because it only makes things safer. It does not wait for the goal
    lock: a running supervisor sees the stop within a second and stops its child. Idempotent."""
    _need_goal(goal)
    _exists(ctx, goal)
    _tamper_check(ctx)
    changed = gs.stop_goal(ctx.root, goal, "owner", when=ctx.when, now=ctx.now, queued_too=True)
    gr.remove_plan_worktree(ctx.env(), goal)
    goalclaim.release(ctx.root, goal)  # G-0352: a stopped goal gives its claim back (a failed delete is ignored)
    if gs.lock_free(ctx.root) and gr.run_free(ctx.root):
        gs.mark_lost(ctx.root, when=ctx.when, now=ctx.now)
    ctx.say(f"Goal {goal} is stopped." if changed else f"Goal {goal} was already stopped. Nothing changed.")
    removed, kept = goalworktree.stop_cleanup(ctx.root, goal)  # after mark_lost: a lost task is no longer `running`
    for task in removed:
        ctx.say(f"The worktree of task {task} was removed. Its branch stays.")
    for path in kept:
        ctx.say(f"Worktree kept: {path}")
    return OK


# ----------------------------------------------------------------------------------------------- status


def _events(ctx, goal, task):
    p = gs.events_path(ctx.root, goal, task)
    if not p.exists():
        return [], []
    try:
        return goallog.read(fsutil.read_regular(p, goallog.MAX_LOG + goallog.MAX_LINE + 1))
    except OSError:
        return [], []


def _at(ev):
    try:
        return int(datetime.strptime(ev["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (KeyError, ValueError, TypeError):
        return None


def _age(ctx, t):
    if t is None or t > ctx.now:
        return None
    return ctx.now - t


def _event_words(ev):
    """umwayi's own words for an event (W9.R11.5): counts, a signature, a verdict word. Never a helper's text."""
    k, d = ev["kind"], ev["data"]
    if k == "output":
        return f"output: {d['lines']} lines"
    if k == "error":
        return f"error: signature {d['sig'][:8]}"
    if k == "check_result":
        return f"check_result: check {d['n']} {d['verdict']}"
    if k == "fingerprint":
        return f"fingerprint changed ({d['files']} files)"
    if k == "state":
        return f"state: {d['from']} to {d['to']} ({d['reason']})"
    if k == "started":
        return f"started: {d['role']} {d['agent']}"
    if k == "stopped":
        return f"stopped: {d['reason']}"
    if k == "skipped":
        return f"skipped: a bad log line ({d['reason']})"
    if k == "worktree":
        return f"worktree {d['action']}"
    return k


def _pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def _goal_word(ctx, goal):
    try:
        return gr.goal_status(ctx.root, goal)
    except UmwayiError:
        return "unknown"


def _state_word(ctx, goal):
    """G-0713d (E39-34): the goal state of the report header. In shadow mode a `waiting` goal waits for a task that the panel answers, so the word says
    it is answered by the panel and that nothing is asked of the user (the line of `_needs_you_lines` says the same). Elsewhere the plain word."""
    word = _goal_word(ctx, goal)
    return word + " (answered by the panel, nothing is asked of you)" if word == "waiting" and _shadow_run(ctx) else word


CONFIG_UNREADABLE_NOTE = "umwayi.json cannot be read, so every path counts as private"


def _private_note(ctx, c):
    """For a context entry refused as `private`: why, when the cause is the root and not the guide. A root whose config cannot
    be read has every path private (it fails closed), so any context file the guide names is refused."""
    if ctx is None or c.get("why") != "private":
        return ""
    from umwayi import config
    try:
        config.load_config(ctx.root)
    except UmwayiError:
        return "; " + CONFIG_UNREADABLE_NOTE
    return ""


def _refused_words(g, ctx=None):
    """`unclear`, or for a refused context entry `context: task 1, entry 2, private` (W55b), or for a context over the
    size limit `context: task 2, 250 KB of context, limit 200 KB`, or for a protected path
    `protected: task 1, docs-parts/` (the protected list's own entry): never the plan's own path. With `ctx`, a `private`
    refusal in a root whose `umwayi.json` cannot be read says so. For `builder`, the last Ask me first of the guide run
    when it had one (G-0095): `builder: last Ask me first: action type tool_bash, command word git`. For `budget`, the
    cost and the plan budget in UU: `budget: spent 23 UU of 20 UU plan budget`."""
    if g.get("refused") == "budget":
        spent = g.get(gs.PLAN_SPENT_KEY)
        budget = g.get("plan_budget_uu")
        if isinstance(spent, int) and not isinstance(spent, bool) and isinstance(budget, int) \
                and not isinstance(budget, bool):
            return f"budget: spent {spent} UU of {budget} UU plan budget"
        return "budget"
    a = g.get(gs.REFUSED_ASK_KEY)
    if a:
        return f"{g['refused']}: {gs.refused_ask_words(a)}{gs.refused_run_words(g)}"
    if g.get("refused") == "builder":
        extra = gs.refused_run_words(g)
        return f"builder: {extra[2:]}" if extra else "builder"
    c = g.get(gs.REFUSED_CONTEXT_KEY)
    if c:
        return f"{g['refused']}: {gs.refused_context_words(c)}{_private_note(ctx, c)}"
    s = g.get(gs.REFUSED_SIZE_KEY)
    if s:
        return f"{g['refused']}: {gs.refused_size_words(s)}"
    h = g.get(gs.REFUSED_SHAPE_KEY)
    if h:
        return f"{g['refused']}: {gs.refused_shape_words(h)}"
    p = g.get(gs.REFUSED_PROTECTED_KEY)
    return f"{g['refused']}: {gs.refused_protected_words(p)}" if p else g["refused"]


def _spent(ctx, goal):
    g = gs.read_goal(ctx.root, goal)
    total = gs.plan_used_uu(g)  # W55a: the measured spend of the planning run, also for a refused plan
    for task in gs.list_tasks(ctx.root, goal):
        total += int(gs.read_task(ctx.root, goal, task).get("spent_uu") or 0)
    return total


def _docs_line(ctx):
    if not (ctx.root / goaldocs.STATUS_DIR).is_dir():
        return None  # a root without docs parts has no shared docs to build (W9-Q12)
    try:
        r = goaldocs.check(ctx.root)
    except UmwayiError:
        return "Docs: the parts cannot be read (run umwayi goal docs check)"
    if r.code == 0:
        return None
    try:
        names = [n for n in goaldocs.list_names(ctx.root / goaldocs.LIMITS_DIR)
                 if not n.startswith(goaldocs.RESERVED_PREFIX)]
        unnumbered = sum(1 for n in names
                         if not re.search(rb"(?m)^number: ", (ctx.root / goaldocs.LIMITS_DIR / n).read_bytes()))
    except OSError:
        unnumbered = 0
    return (f"Docs: {unnumbered} parts not yet built" if unnumbered else
            "Docs: the shared files are not current (run umwayi goal docs build)")


def _buffer_lines(ctx, goal, review):
    """The ready buffer (G-0052): `Ready: N` counts the tasks in review with no draft pull request in the logbook, and
    `Queue low` says that none is ready while a published task is still in review (its pull request is open, not merged).
    Nothing is printed for a goal with no task in review. Reads the logbook only; no network call."""
    if not review:
        return []
    published = [t for t in review if _published(ctx, goal, t)]
    ready = len(review) - len(published)
    lines = [f"  Ready: {ready} {'task' if ready == 1 else 'tasks'} in review, not yet published."]
    if ready == 0 and published:
        lines.append(f"  Queue low: no task is ready and a published pull request is still open ({', '.join(published)}).")
    return lines


def status_lines(ctx, only=None):
    """The status text of W9.R11.1, in its order: what waits for the owner, the task and its state, the last real event
    and its age, the supervisor line after it, the child's line, the spend, the skipped lines. Reads, never writes."""
    goals = [only] if only else gs.list_goals(ctx.root)
    lines, waiting = [], []
    behind = set()
    try:
        behind = set(gs.behind(ctx.root))
    except UmwayiError:
        lines.append("The logbook could not be read with its checks, so this status comes from the files alone.")
    for goal in goals:
        g = gs.read_goal(ctx.root, goal)
        if g["plan"] and g["plan"]["answer"] is None and not g["approved"] and not g["stopped"]:
            a = gw.Approval("plan", goal, "", g["plan"]["asked"], g["plan"]["deadline"])
            if gs.plan_now(ctx.root, g, ctx.now) >= g["plan"]["deadline"]:  # B3: an expired plan is not shown as waiting (G-0010 expired unseen)
                waiting += [f"  Goal {goal} has a plan that EXPIRED unanswered at {_minute_utc(g['plan']['deadline'])}. It can no "
                            f"longer be approved: plan the goal again with umwayi goal start."]
            elif _panel_decides_plan(ctx, goal):  # G-0635: one wording for the panel's state; no approve command for a plan the panel decides
                waiting += [f"  Goal {goal} has a plan that waits for the panel, which decides first. {gw.approval_sentence(a, ctx.now)}"]
            else:
                waiting += [f"  Goal {goal} has a plan that waits for you. {gw.approval_sentence(a, ctx.now)} "
                            f"Approve before {_minute_utc(g['plan']['deadline'])}.",
                            f"  Approve with: {APPROVE_COMMAND % goal}   (read it first: umwayi goal show {goal})"]
        for task in gs.list_tasks(ctx.root, goal):
            t = gs.read_task(ctx.root, goal, task)
            if t["state"] == "needs owner" and t["approval"]:
                waiting += [f"  Goal {goal} task {task} needs you ({t['reason']}). "
                            f"{gw.approval_sentence(_approval(goal, t), ctx.now)}"]
                if t.get(gs.BLOCKED_KEY):  # W56: what the builder asked and which rule answered
                    waiting.append(f"  Blocked: {gs.block_sentence(t[gs.BLOCKED_KEY], *_builder_words(ctx, g))}. Add a Yes rule for it, or answer no.")
                waiting.append(f"  Answer with: umwayi goal answer {goal} {task} yes   (or no)")
    if waiting:
        lines += ["Waiting for you"] + waiting
    supervisor_alive = not (gs.lock_free(ctx.root) and gr.run_free(ctx.root))  # a run holds the run lock (G-0063)
    for goal in goals:
        g = gs.read_goal(ctx.root, goal)
        tasks = [gs.read_task(ctx.root, goal, t) for t in gs.list_tasks(ctx.root, goal)]
        kept = [t for t in tasks if not t["dropped"]]
        n_merged = sum(1 for t in kept if t["state"] == "merged")
        n_review = sum(1 for t in kept if t["state"] == "in review")
        lines.append(f"Goal {goal}  {_goal_word(ctx, goal)}  ({n_merged} of {len(kept)} tasks merged, {n_review} in review)")
        if g["refused"]:
            lines.append(f"  The plan was refused ({_refused_words(g, ctx)}).")
        if g["stopped"] == "unanswered":  # B3: say why a goal with a plan and no task stopped
            lines.append("  The plan expired unanswered (7 days). Plan the goal again with umwayi goal start.")
        idle = gp.idle_line(goal, [(t["id"], t["state"]) for t in kept]) if g["approved"] and not g["stopped"] else None
        if idle:  # W60: idle while tasks remain, or a task that waits for the owner; read only
            lines.append("  " + idle)
        lines += _buffer_lines(ctx, goal, [t["id"] for t in kept if t["state"] == "in review"])
        for t in kept:
            if t["state"] in ("merged", "queued"):
                continue
            lines += _task_lines(ctx, goal, g, t, supervisor_alive)
            if (goal, t["id"]) in behind:
                lines.append("  The task file is behind the logbook; the logbook's state is the true one.")
        lines.append(f"  Spent: {_spent(ctx, goal)} of {g['goal_budget_uu'] or g['plan_budget_uu']} UU on the goal.")
    d = _docs_line(ctx)
    if d:
        lines.append(d)
    if not goals:
        lines.append("No goals.")
    lines.append(enforce.status_line(ctx.root, ctx.when))  # W78.R3: last, so what waits for the owner stays first
    return lines


CAUSE_STATES = ("failed", "needs owner")  # the states whose entry names its cause word


def _unclear_checks(events):
    """The numbers of the checks the tester called unclear in its last run, from the check_result events (G-0013). Only
    the number and the verdict word of an event are read, never evidence. Sorted, without repeats."""
    last = 0
    for i, e in enumerate(events):
        if e["kind"] == "started" and e["data"].get("role") == "tester":
            last = i
    out = set()
    for e in events[last:]:
        d = e["data"]
        if e["kind"] == "check_result" and d.get("verdict") == "unclear" and isinstance(d.get("n"), int) \
                and not isinstance(d.get("n"), bool):
            out.add(d["n"])
    return sorted(out)


def _unclear_line(cause, events):
    """`Unclear checks: 1, 7` for a task whose cause is check_unclear, else None. Numbers only."""
    if cause != "check_unclear":
        return None
    numbers = _unclear_checks(events)
    return "Unclear checks: " + (", ".join(str(n) for n in numbers) if numbers else "none recorded")


GUIDE_CAUSES = ("guide_unclear", "guide_rejected")  # the causes that show the guide's why line (G-0014)


def _guide_line(cause, events):
    """`Guide: unclear (why: tests; checks 2, 5)` for a task whose cause is the guide's unclear or reject, from the last
    guide_check event after the last check run, else None. Fixed words and numbers only, never the guide's reason."""
    if cause not in GUIDE_CAUSES:
        return None
    found = None
    for e in events:
        if e["kind"] == "started" and e["data"].get("role") == "check":
            found = None
        elif e["kind"] == "guide_check":
            found = e["data"]
    if not found or found.get("verdict") not in ("unclear", "reject"):
        return None
    why = found.get("why") if found.get("why") in gp.CHECK_WHYS else goallog.NO_WHY
    numbers = sorted(n for n in found.get("checks") or () if isinstance(n, int) and not isinstance(n, bool))
    return f"Guide: {found['verdict']} (why: {why}" + (f"; checks {', '.join(str(n) for n in numbers)}" if numbers else "") + ")"


def _fix_tries_line(t, events):
    """`Fix tries: 2 (1 failed, 1 passed). The cap is 3 failed tries.` for a task that has had fix tries (G-0047 T-03),
    or for a task stopped at the cap `Fix tries: 3 (3 failed, 0 passed). Cause fix_cap: ...`. None for a task with no
    fix try. Counts from the `fix_try` events only, never their text."""
    results = goalfix.try_results(events)
    if not results:
        return None
    failed = results.count("failed")
    line = f"Fix tries: {len(results)} ({failed} failed, {len(results) - failed} passed)."
    if t["state"] == "needs owner" and t["reason"] == goalfix.CAP_CAUSE:
        return (f"{line} Cause {goalfix.CAP_CAUSE}: the cap of {goalfix.MAX_TRIES} failed tries is reached, so umwayi "
                "tries no more.")
    return f"{line} The cap is {goalfix.MAX_TRIES} failed tries."


def _why_text(root, goal, task) -> str:
    """The text of the owner's why file of a task for `refusalnote.exit_causes`, which keeps only umwayi's own lines. Empty when unreadable."""
    try:
        return fsutil.read_regular(goalwhy.path(root, goal, task), goalwhy.MAX_BYTES + 1).decode("utf-8", "replace")
    except (OSError, UmwayiError, ValueError):
        return ""


def _causes(ctx):
    """{(goal, task): the cause word of its failed or needs owner entry} from the tamper checked logbook (W55a, G-0013).
    A logbook that cannot be read gives none: the cause is shown only when the record holds it."""
    cached = getattr(ctx, "_w55a_causes", None)
    if cached is not None:
        return cached
    try:
        found = {(goal, task): tv.cause for goal, v in gs.view(ctx.root).items() for task, tv in v.tasks.items()
                 if tv.cause and tv.state in CAUSE_STATES}
    except UmwayiError:
        found = {}
    ctx._w55a_causes = found  # read once per command: the logbook does not change while status or report reads it
    return found


def _task_lines(ctx, goal, g, t, supervisor_alive):
    events, skipped = _events(ctx, goal, t["id"])
    started = [e for e in events if e["kind"] == "started"]
    role = started[-1]["data"]["role"] if started else "builder"
    agent = started[-1]["data"]["agent"] if started else gs.task_roles(g, t)["builder"]
    head = f"  Task {t['id']}  {t['state']}"
    if t["state"] == "running":
        age = _age(ctx, _at(started[-1])) if started else None
        head += f"  {role} {agent}  started {gw.ago(age)}"
    cause = None
    if t["state"] != "running" and t["reason"]:
        cause = _causes(ctx).get((goal, t["id"])) if t["state"] in CAUSE_STATES else None
        # a blocked task's Blocked line below names its cause already (W56), so its head stays as it was
        shown = None if t["state"] == "needs owner" and t.get(gs.BLOCKED_KEY) else cause
        head += f" ({t['reason']}: {shown})" if shown else f" ({t['reason']})"
    out = [head]
    if t["state"] == "needs owner" and t.get(gs.BLOCKED_KEY):
        out.append(f"  Blocked: {gs.block_sentence(t[gs.BLOCKED_KEY], *_builder_words(ctx, gs.read_goal(ctx.root, goal)))}.")
    unclear = _unclear_line(cause, events)
    if unclear:
        out.append("  " + unclear)
    guide = _guide_line(cause, events)
    if guide:
        out.append("  " + guide)
    if goalwhy.there(ctx.root, goal, t["id"]):
        out.append(f"  Why, in the helper's words (yours only): {goalwhy.shown(goal, t['id'])}")
    fixed = _fix_tries_line(t, events)
    if fixed:
        out.append("  " + fixed)
    real =[e for e in events if goallog.is_real(e)]
    if real:
        last = real[-1]
        age = _age(ctx, _at(last))
        line = f"  Last event: {_event_words(last)}, {gw.ago(age)}"
        if t["state"] == "running" and (age is None or age > QUIET_S):
            quiet = "age unknown" if age is None else f"{age // 60} min"
            line += f"   QUIET for {quiet}"
            if age is not None and age >= gw.STALL_SECONDS:
                line += "   STALLED soon"
        out.append(line)
    else:
        age = _age(ctx, _at(started[-1])) if started else None
        out.append(f"  Last event: none yet (task started {gw.ago(age)})" if started else "  Last event: none yet")
    if t["state"] == "running":
        polls = [e for e in events if e["kind"] == "poll"]
        if supervisor_alive:
            pa = _age(ctx, _at(polls[-1])) if polls else None
            sup = f"Supervisor: alive (last poll {gw.ago(pa)})" if polls else "Supervisor: alive"
        else:
            sup = "Supervisor: lost"
        pid = started[-1]["data"]["pid"] if started else 0
        child = f"{role.capitalize()}: running (pid is alive)" if _pid_alive(pid) else f"{role.capitalize()}: not running"
        out.append(f"  {sup}. {child}.")
    budget = t["packet"].get("budget_uu")
    out.append(f"  Spent: {int(t.get('spent_uu') or 0)} of {budget} UU on this task.")
    out.append(f"  Skipped log lines: {len(skipped)}")
    if t["state"] == "in review":
        out.append(f"  In review: branch {t['branch']}, tip {t['tip'][:12]}. "
                   + _who_merges(ctx, "Merge it yourself; umwayi never merges."))  # G-0686c (R3-01)
    return out


def status(ctx, goal=None):
    if goal is not None:
        _need_goal(goal)
        _exists(ctx, goal)
    for line in status_lines(ctx, goal):
        ctx.say(line)
    return OK


# ----------------------------------------------------------------------------------------------- report


def _open_mode(ctx) -> bool:
    """Muse try 6, step 19 (Q-0616): True when the owner's units.yaml turns the budget mode open. An unreadable or
    invalid file is not open: the lines read as today (capped)."""
    try:
        return not budget.limited(units.load(ctx.root, ctx.when))
    except ConfigError:
        return False


def _open_spend_line(kind: str, spent_uu: int, budget_uu) -> str:
    """Muse try 6, step 19: the spend line in open mode: the spend over the fixed budget, plainly, marked not
    enforced. Without a budget the capped line stands with the mode named."""
    if not budget_uu:
        return f"- Spent: {spent_uu} UU; open mode (not enforced)"
    if spent_uu > budget_uu:
        return (f"- Spent: {spent_uu} UU, {spent_uu - budget_uu} UU over the {budget_uu} UU of the {kind} "
                "budget; open mode")
    return f"- Spent: {spent_uu} UU of {budget_uu} UU; open mode (not enforced)"


def overrun_text(goal: str, task: str, spent_uu: int, budget_uu: int) -> str:
    """G-0484 (guide review G-0365, point 1): the one fixed line for a task that spent more than its budget."""
    return f"Budget: task {task} of {goal} spent {spent_uu} UU of {budget_uu} UU (over by {spent_uu - budget_uu})"


def _overrun_line(is_open: bool, goal: str, task: str, spent_uu: int, budget_uu) -> list:
    """G-0484: the overrun line, last in the task's part of the report, in open mode only and only when the task spent
    more than its budget. In capped mode a task stops at its UU, so the line never shows there."""
    if is_open and isinstance(budget_uu, int) and budget_uu > 0 and spent_uu > budget_uu:
        return [overrun_text(goal, task, spent_uu, budget_uu)]
    return []


FINISHED_STATES = ("in review", "merged", "failed", "stopped", "needs owner")


def task_budget_line(task: str, spent_uu: int, budget_uu: int) -> str:
    """G-0497 (guide review G-0368, point 1): `Task T-01: budget 120 UU, spent 143 UU (119 percent)`, whole percent rounded down."""
    return f"Task {task}: budget {budget_uu} UU, spent {spent_uu} UU ({spent_uu * 100 // budget_uu} percent)"


def budget_advice(over) -> list:
    """G-0497: ONE advisory line when two or more tasks ended over their budget, with the median of their spend. It states
    a measured number only; it never writes a limit anywhere and never touches units.yaml. `over` is the list of spends."""
    if len(over) < 2:
        return []
    s = sorted(over)
    n = len(s)
    median = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) // 2
    return [f"Budget advice: {n} tasks ran over; the panel sets the limit from the measured spend; the owner may override; the measured median spend of the over tasks "
            f"is {median} UU"]


def _open_plan_line(used_uu: int, budget_uu, refused, refused_words: str) -> str:
    """Muse try 6, step 19: the planning-run line in open mode, with the refusal words when the plan was refused."""
    if budget_uu and used_uu > budget_uu:
        base = (f"- Planning run: {used_uu} UU, {used_uu - budget_uu} UU over the {budget_uu} UU of the plan "
                "budget; open mode")
    else:
        base = f"- Planning run: {used_uu} UU of its budget of {budget_uu} UU; open mode (not enforced)"
    return base + (f", the plan was refused ({refused_words})" if refused else "")


def _ran_word(drawn, ran) -> str:
    """E38-21: the drawn agent of a role, and the agent that ran last when a swap or a redraw changed it: `u-hermes-build (ran: u-vibe-build)`."""
    word = drawn or "(none)"
    return word + (f" (ran: {ran})" if ran and ran != drawn else "")


def _last_ran(ctx, goal) -> dict:
    """E38-21 (e2e38: `State: failed. Guide u-guide, builder u-hermes-build, tester u-vibe` for a goal whose builder was swapped to u-vibe-build and
    whose tester was redrawn to u-codex): the agent of the newest started run of each role over the tasks of the goal, from the run log. {} on any doubt."""
    last = {}
    try:
        for task in gs.list_tasks(ctx.root, goal):
            for e in _events(ctx, goal, task)[0]:
                d = e.get("data") if e.get("kind") == "started" else None
                if isinstance(d, dict) and d.get("role") in ("builder", "tester") and isinstance(d.get("agent"), str):
                    last[d["role"]] = d["agent"]
    except (OSError, KeyError, TypeError, ValueError):
        return {}
    return last


def report_lines(ctx, goal):
    """The report of W9.R20.1: per task the state and reason, the runs (role and agent), the minutes, the UU, the files
    changed, the branch and tip, the tester's verdict words, the guide's word, the skipped lines; for the goal the
    spend, what needs the owner, what waits to be merged and the docs parts. No helper output, diff or file content."""
    g = gs.read_goal(ctx.root, goal)
    lines = [f"# Report of goal {goal}", "",
             f"Goal ({g['length']} characters, the owner's text): {g['text']}", "",
             f"State: {_state_word(ctx, goal)}. Guide {g['guide']}, builder {_ran_word(g['builder'], (_last_ran(ctx, goal) or {}).get('builder'))}, "
             f"tester {_ran_word(g['tester'], (_last_ran(ctx, goal) or {}).get('tester'))}.", ""]
    needs, review, causes = [], [], _causes(ctx)
    bases = _start_bases(ctx, goal)
    is_open = _open_mode(ctx)  # G-0484: read once; the overrun line below is for open mode only
    any_run = False  # G-0619: true once a task of the goal has a started run
    over = []  # G-0497: the spend of each finished task that ended over its budget
    for task in gs.list_tasks(ctx.root, goal):
        t = gs.read_task(ctx.root, goal, task)
        p = gp.packet_from_dict(t["packet"])
        if t["dropped"]:
            lines += [f"## {task}: dropped at approval", ""]
            continue
        events, skipped = _events(ctx, goal, task)
        runs = [e["data"] for e in events if e["kind"] == "started"]
        any_run = any_run or bool(runs)
        times = [x for x in (_at(e) for e in events) if x is not None]
        minutes = (max(times) - min(times)) // 60 if times else 0
        verdicts = [(e["data"]["n"], e["data"]["verdict"]) for e in events if e["kind"] == "check_result"]
        guide_word = {"in review": "accept", "merged": "accept"}.get(t["state"]) or (
            {"rejected": "reject", "unclear": "unclear"}.get(t["reason"]) if len(runs) >= 3 else None)
        lines += [f"## {task}: {t['state']}" + (f" ({t['reason']})" if t["reason"] else ""), "",
                  f"- Goal: {p.goal}"]
        cause = causes.get((goal, task)) if t["state"] in CAUSE_STATES else None
        if cause:
            lines.append(f"- Cause: {cause}")
            if cause == "already_done":
                lines.append(f"- {gp.ALREADY_DONE_SENTENCE}")  # G-0648
            why_words = refusalnote.exit_causes(_why_text(ctx.root, goal, task)) if str(cause).startswith(("agent_exit", "builder_exit", "tester_exit", "check_exit")) else []
            if why_words:
                lines.append(f"- Exit cause: {why_words[-1]}")  # G-0574: why umwayi gave the helper run exit 2, a fixed word
        unclear = _unclear_line(cause, events)
        if unclear:
            lines.append("- " + unclear)
        guide = _guide_line(cause, events)
        if guide:
            lines.append("- " + guide)
        if goalwhy.there(ctx.root, goal, task):
            lines.append(f"- Why, in the helper's words (yours only): {goalwhy.shown(goal, task)}")
        if t["state"] == "needs owner" and t.get(gs.BLOCKED_KEY):
            lines.append(f"- Blocked: {gs.block_sentence(t[gs.BLOCKED_KEY], *_builder_words(ctx, gs.read_goal(ctx.root, goal)))}")
        lines += [f"- Check {i}: {c}" for i, c in enumerate(p.checks, 1)]
        spent_now = int(t.get("spent_uu") or 0)
        task_budget = []
        if t["state"] in FINISHED_STATES and isinstance(p.budget_uu, int) and p.budget_uu > 0:
            task_budget = ["- " + task_budget_line(task, spent_now, p.budget_uu)]
            if spent_now > p.budget_uu:
                over.append(spent_now)
        lines += [f"- Runs: " + (", ".join(f"{r['role']} {r['agent']} (cap {r['cap_uu']} UU)" for r in runs) or "none"),
                  f"- Minutes: {minutes}", _spent_line(runs, int(t.get('spent_uu') or 0), p.budget_uu, bool(_unmeasured_line(t))),
                  *task_budget,
                  *_measured_line(t),
                  *_unmeasured_line(t),
                  _branch_line(t, runs),
                  *_worktree_line(ctx, goal, t, runs),
                  *_uncommitted_line(ctx, goal, t, runs),
                  f"- Files changed: {_files_changed(ctx, goal, task, bases.get(task) or t['base'])}",
                  *(["- Flag: status part written by umwayi, not the helper"]
                    if any(e["kind"] == goallog.STATUS_BY_UMWAYI_KIND for e in events) else []),
                  "- The tester's verdicts: " + (", ".join(f"{n} {v}" for n, v in verdicts) or "none"),
                  f"- The guide's word: {guide_word or 'none'}",
                  f"- Skipped log lines: {len(skipped)}",
                  *_overrun_line(is_open, goal, task, int(t.get("spent_uu") or 0), p.budget_uu), ""]
        if t["state"] == "needs owner":
            needs.append(f"{task} ({t['reason']})")
        if t["state"] == "in review":
            review.append(f"{task} (branch {t['branch']}, tip {t['tip'][:12]})")
    left = (g["goal_budget_uu"] - _spent(ctx, goal)) if g["goal_budget_uu"] else 0
    spent_line = f"- Spent: {_spent(ctx, goal)} UU, left {max(0, left)} UU of {g['goal_budget_uu']} UU"
    plan_line = (f"- Planning run: {gs.plan_used_uu(g)} UU of its budget of {g['plan_budget_uu']} UU"
                 + (f", the plan was refused ({_refused_words(g, ctx)})" if g["refused"] else ""))
    if _open_mode(ctx):  # Muse try 6, step 19: the spend over the fixed budget, plainly, marked not enforced
        spent_line = _open_spend_line("goal", _spent(ctx, goal), g["goal_budget_uu"])
        plan_line = _open_plan_line(gs.plan_used_uu(g), g["plan_budget_uu"], g["refused"], _refused_words(g, ctx))
    lines += ["## The goal", "", spent_line, plan_line, *(refusalnote.report_line(ctx.root, goal) if g["refused"] else []),
              "- Needs you: " + (", ".join(needs) or "nothing"),
              "- Waiting for your merge: " + (", ".join(review) or "nothing")]
    d = _docs_line(ctx)
    lines.append("- " + (d or ("Docs: current" if any_run else "Docs: not checked, no task of this goal has run")))  # G-0619 4h
    lines += [*budget_advice(over)]
    lines += ["", "This is a draft for you. It holds no diff, no file content and no output of a helper."
              + ("" if any_run else " No task has run yet, so it holds no run either.")]
    return lines


def _spent_line(runs, spent_uu, budget_uu, declared=False):
    """G-0615: a task with no builder run says so. The planning run is not a builder run: its spend is on the goal lines.
    G-0655: with `declared` (a role reads `unmeasured`) the figure is the counted total of the declared caps, and says so."""
    if any(r.get("role") == "builder" for r in runs):
        return f"- Spent: {spent_uu} of {budget_uu} UU" + (" (counted from declared run caps, not measured)" if declared else "")
    return f"- Spent: no builder run yet ({spent_uu} of {budget_uu} UU counted on this task; the planning run is under The goal)"


def _measured_line(t):
    """G-0474: `- Spent per role: builder 90 UU, tester 40 UU, check unmeasured` from the task file's measured spend, read only.
    Nothing when the task file keeps none. The planning run and the guide's judging runs are not in it, and no spend per run
    is kept: the event log has the cap of each run (`started`), not its spend."""
    m = t.get(gs.MEASURED_KEY)
    if not isinstance(m, dict) or not m:
        return []
    return ["- Spent per role: " + ", ".join(f"{r} {m[r]} UU" if isinstance(m[r], int) else f"{r} unmeasured"
                                             for r in gs.MEASURED_ROLES if r in m)]


def _unmeasured_line(t):
    """G-0645: why a role reads `unmeasured`, from the rule that sets it (`goalrun.measured_record`): one of its runs has no
    `measured` settle in the ledger. Nothing when every kept role is a number."""
    m = t.get(gs.MEASURED_KEY)
    gone = [r for r in gs.MEASURED_ROLES if isinstance(m, dict) and r in m and not isinstance(m[r], int)]
    if not gone:
        return []
    return [f"- Unmeasured: {', '.join(gone)}: the ledger holds no measured settle for at least one run of that role "
            "(a run cut by its usage limit settles later or as declared), so no per role figure is kept; the Spent line is the counted total"]


def _branch_line(t, runs):
    """The branch and tip of a task (R1 of F1): kept after a failure, not only after a review. `(none)` says why when a
    builder ran."""
    if t["branch"] and t["tip"]:
        kept = " (kept, not merged)" if t["state"] in ("failed", "stopped", "needs owner") else ""
        return f"- Branch: {t['branch']}, tip {t['tip'][:12]}{kept}"
    ran = any(r.get("role") == "builder" for r in runs)
    return "- Branch: (none), tip (none)" + (" (no commit was recorded)" if ran else "")


def _worktree_line(ctx, goal, t, runs):
    """Where the builder worked, computed from the ids and never from helper text. Only for a task whose builder ran."""
    if not any(r.get("role") == "builder" for r in runs):
        return []
    try:
        path = gr.GIT.worktree_path(ctx.root, goal, t["id"])
    except (UmwayiError, ValueError):
        return []
    if not os.path.isdir(path):
        return [f"- Worktree: {path} (removed)"]
    return [f"- Worktree: {path} ({_worktree_rule(t['state'])})"]


def _uncommitted_line(ctx, goal, t, runs):
    """G-0645: a task with no recorded commit whose builder ran: say what the worktree holds. A diff handed over to the next
    helper is not dropped: its files stay in the worktree, uncommitted, until a helper commits them. Empty when a commit exists."""
    if (t["branch"] and t["tip"]) or not any(r.get("role") == "builder" for r in runs):
        return []
    try:
        path = gr.GIT.worktree_path(ctx.root, goal, t["id"])
        if not os.path.isdir(path):
            return []
        waiting = [rel for _code, rel in gr.GIT.status(ctx.root, path)]
    except (UmwayiError, ValueError, OSError):
        return []
    if not waiting:
        return ["- Uncommitted: nothing is left in the worktree, so no change of any helper was kept"]
    return [f"- Uncommitted: {len(waiting)} file(s) stay in the worktree, not committed ({', '.join(waiting[:5])}"
            + (", ..." if len(waiting) > 5 else "") + "); a diff handed to the next helper is not dropped, but no helper committed it, so it is in no branch and counts as Files changed 0"]


def _worktree_rule(state):
    """What happens to a kept worktree, true to the code (F1 open question 3): umwayi removes a task's worktree only when
    no builder started and it is clean at its base, or after the task is merged and the tree is clean. A failed, stopped
    or needs-owner task keeps it until the owner removes it."""
    if state in ("failed", "stopped", "needs owner"):
        return "exists, kept until you remove it with git worktree remove"
    if state == "in review":
        return "exists, umwayi removes it after the merge if the tree is clean"
    return "exists"


def _start_bases(ctx, goal):
    """{task: the base its branch was made from}: the base of its last start in the logbook that was not a fix try. A fix
    try records the branch head it began at as the task's base, which would leave out the work before it. A logbook that
    cannot be read gives none."""
    try:
        records = [gs.parse_entry(e) for e in logbook.read_checked(ctx.root) if e.source == gs.SOURCE]
    except (UmwayiError, OSError):
        return {}
    return {r.task: r.base for r in records
            if r.kind == "state" and r.goal == goal and r.new == "running" and r.base and not r.fix_try}


def _files_changed(ctx, goal, task, base):
    """The number of files the pull request of the task changes against main, asked at the root, so it needs no
    worktree and no state. The start is the fork point of the task branch from the local main when git names one
    whose diff to the tip is smaller than the base's: the fork point is newer than the base whenever main moved and
    was merged in, and the base would count main's own newer files too (muse try 6, step 17). The base itself is the
    start when git names no fork point, when the fork point is the tip (the branch is already merged, so nothing
    differs from there), or when the base's own diff is the smaller one (a stacked task whose base is the first
    task's tip counts only its own files, and a fix try that moved the record base keeps its count). `not counted`
    with no base, no branch, or no answer from git."""
    if not base:
        return "not counted"
    try:
        branch = gp.branch_name(goal, task)
        tip = gr.GIT.branch_tip(ctx.root, branch)
        if tip is None:
            return "not counted"
        start = gg.fork_point(ctx.root, branch)
        if start is None or start == tip:
            start = base
        elif start != base and len(gr.GIT.changed_between(ctx.root, start, tip)) > len(
                gr.GIT.changed_between(ctx.root, base, tip)):
            start = base
        return str(len(gr.GIT.changed_between(ctx.root, start, tip)))
    except (UmwayiError, ValueError):
        return "not counted"


REPORT_SHORT_WHERE = "The full report (every line, the kept worktree and branch) is in .umwayi/goals/%s/report.md; `umwayi goal report %s` prints it."


def _needs_you_lines(ctx, goal, t, sentence):
    """G-0658 (e2e30 read2 N15): the lines of a task that needs an answer. In shadow mode there is no user: the panel answers it, so no
    countdown to a denial and no command for a user. Elsewhere the lines are as they were."""
    if _shadow_run(ctx):
        return (f"Goal {goal} task {t['id']} ({t['reason']}) is answered by the panel. Nothing is asked of you.",)
    return (f"Goal {goal} task {t['id']} needs you ({t['reason']}). " + sentence,
            f"Answer with: umwayi goal answer {goal} {t['id']} yes   (or no)")


LINE_CAP_SHADOW = ("%s failed (%s). Fix tries: %d (%d failed). The cap of %d failed tries is reached (cause fix_cap), so this task builds no "
                   "more by itself. The panel files it as a gap row for goal creation, or starts it again at most twice on a fresh builder "
                   "(shadow mode, no user). No person is asked.")  # G-0686b (R1-25, R2-03, R2-05)


PANEL_MERGES = "The panel merges it after CI and the checks pass."  # G-0686c (R3-01, R3-02): the words of a goal pull request in shadow mode


def _who_merges(ctx, owner_text: str) -> str:
    """G-0686c (R3-01): the closing words of a line about a pull request. In shadow mode nobody reads the log and the panel stands in
    for the owner under the owner's rule for merges (`--by panel`, `_claim_ok`), so the line says that; with an owner it keeps its text."""
    return PANEL_MERGES if _shadow_run(ctx) else owner_text


def _said_once(ctx, key, text):
    """G-0686e: `text`, or None when the same words were said under `key` in this slice (`saidmemo.once`); a plain run says it every time."""
    return saidmemo.once(ctx.root, key, text, getattr(ctx, "now", None))  # a ctx without `now` (a fake, a plain call) says it every time


def _shadow_run(ctx) -> bool:
    """G-0655: True when the root's current module is shadow mode (no user reads the log; the panel reads the report file)."""
    try:
        from umwayi import panelbackup
        return bool(panelbackup.shadow_on(ctx.root))
    except Exception:  # noqa: BLE001  a root with no main goal is not shadow mode
        return False


def short_report(lines, goal):
    """G-0655: three lines for the log: the title, the state line and where the full file is. The file keeps every line."""
    state = next((line for line in lines if line.startswith("State:")), "")
    return [lines[0] if lines else f"# Report of goal {goal}", state, REPORT_SHORT_WHERE % (goal, goal)]


def _print_report(ctx, goal, write=True, short=False):
    lines = report_lines(ctx, goal)
    if write:
        data = ("\n".join(lines) + "\n").encode("utf-8")
        if len(data) <= REPORT_MAX:
            fsutil.atomic_write(gs.goal_dir(ctx.root, goal) / "report.md", data, 0o600)
    if short:
        short_lines = short_report(lines, goal)
        # G-0686e (R2-32, R1-12): a goal that ends a run in 11 s again and again printed the same three lines each time; once for each state
        if _said_once(ctx, f"report:{goal}", "\n".join(short_lines)) is None:
            return
        lines = short_lines
    for line in lines:
        ctx.say(line)


def report(ctx, goal):
    _need_goal(goal)
    _exists(ctx, goal)
    _print_report(ctx, goal, write=True)
    return OK


# ----------------------------------------------------------------------------------------------- fix (read only)


FIX_READ_ONLY = "Read only: nothing was written, no helper was started and no state changed."


def fix(ctx, goal, task):
    """`goal fix G T --read`: print the try 1 fix packet of a failed or needs-owner task (umwayi/goalfix.py). Read only:
    no lock, no write, no process. 0 printed; 2 a task in another state or a record that cannot be read; 64 usage.
    Only fixed words, numbers and the packet are printed, never log text, a diff or helper output."""
    _need_goal(goal)
    _need_task(task)
    _exists(ctx, goal)
    try:
        out = goalfix.read_fix(ctx.root, goal, task, try_n=1)
    except ValueError as e:
        if str(e) == "state":
            raise Refused(f"Task {task} of goal {goal} is not failed or needs owner, so it has no fix packet. "
                          "Nothing changed.") from None
        raise Refused(f"The record of task {task} of goal {goal} is not one a fix packet can be made from. "
                      "Nothing changed.") from None
    except gs.GoalError as e:
        raise Refused(f"The record of task {task} of goal {goal} cannot be read ({str(e).rstrip('.')}). "
                      "Nothing changed.") from None
    p, f = out["packet"], out["fix"]
    ctx.say(f"Fix of task {task} of goal {goal}, try {f['try_n']} of {goalfix.MAX_TRIES}.",
            f"State: {f['state']} (reason: {f['reason']}).",
            f"Branch: {f['branch'] or '(none)'}, tip {f['tip'][:12] or '(none)'}.",
            "Failed checks: " + (", ".join(str(n) for n in f["checks"]) or "none recorded") + ".",
            *([f"Failure: {f['failure']}"] if f.get("failure") else []),
            f"Goal: {p['goal']}")
    for i, c in enumerate(p["checks"], 1):
        ctx.say(f"Check {i}: {c}")
    ctx.say("Files: " + (", ".join(p["files"]) or "(none)"),
            "Context: " + (", ".join(p["context"]) or "(none)"),
            f"Size {p['size']} min, model {p['model'] or 'not set'}, effort {p['effort'] or 'not set'}, "
            f"budget {str(p['budget_uu']) + ' UU' if p['budget_uu'] is not None else 'not set'}.",
            FIX_READ_ONLY)
    return OK


# ----------------------------------------------------------------------------------------------- fix --run (one try)


def _fix_needs_failed(ctx, goal, task):
    """`goal fix --run` starts a try only for a task that is `failed` (G-0047 T-03). Read only; a refusal is exit 2."""
    try:
        t = gs.read_task(ctx.root, goal, task)
    except gs.GoalError as e:
        raise Refused(f"The record of task {task} of goal {goal} cannot be read ({str(e).rstrip('.')}). No fix try was "
                      "started. Nothing changed.") from None
    if t["dropped"] or (t["state"] != "failed" and not goalfix.holds_work(t)):  # an answered task with work on its branch
        state = "dropped" if t["dropped"] else t["state"]
        raise Refused(f"Task {task} of goal {goal} is {state}, not failed, so no fix try was started. Nothing changed.")
    return t


def _fix_results(ctx, goal, task):
    return goalfix.try_results(_events(ctx, goal, task)[0])


FIX_WHY_REASONS = ("tests", "scope", "builder", "tester")


def _fix_why(head, o):
    """G-0537: the line after `Fix try N ... failed (WORD)`, as a tuple of 0 or 1 line, so the slice log says WHICH check failed (the
    owner cannot read the Volume). With the failed check known (`o.note`, scrubbed in goalrun): `HEAD: check K failed: TEXT; its output
    ended: LAST`. For the cause `check_failed` or the reason words tests, scope, builder and tester with no check known: the existing
    cause and reason words. Fixed words only otherwise; helper text is never printed raw."""
    if o.note:
        return (f"{head}: {o.note}",)
    if o.word == "check_failed" or o.reason in FIX_WHY_REASONS:
        return (f"{head}: ended with the cause {o.word or 'unknown'} and the reason {o.reason or 'none'}; no single failed check is "
                "known.",)
    return ()


def _builder_words(ctx, g):
    """G-0619: (builder name, platform) of goal record `g` for a Blocked line; (None, None) when they cannot be read."""
    try:
        name = g["builder"]
        return name, agents.find(agents.load(ctx.root), name).platform
    except (UmwayiError, OSError, AttributeError, KeyError, TypeError, ValueError):
        return None, None


def _fix_builder_words(ctx, goal, events, n):
    """R1-04: (builder name, platform) of fix try `n`: the `builder` its `fix_try` event names (a change of helper), else the goal's own builder.
    (None, None) when neither can be read."""
    name = None
    for e in events or ():
        d = e.get("data") if isinstance(e, dict) and e.get("kind") == goalfix.FIX_TRY_KIND else None
        if isinstance(d, dict) and d.get("try_n") == n and isinstance(d.get("builder"), str):
            name = d["builder"]
    if name is None:
        try:
            return _builder_words(ctx, gs.read_goal(ctx.root, goal))
        except (gs.GoalError, OSError):
            return None, None
    try:
        return name, agents.find(agents.load(ctx.root), name).platform
    except (UmwayiError, OSError, AttributeError, KeyError, TypeError, ValueError):
        return name, None


def _fix_blocked_line(head, events, n, who=(None, None), shadow=False):
    """G-0542: the line after a fix try that failed with the cause `tool_blocked_by_rule`: WHICH kind of call the rules gate refused and by
    WHICH rule, so the slice log says it (the owner cannot read the Volume). Only the fixed words the block record keeps: the action type,
    for a shell call the command word, the rule id or `none`. Never helper text. A tuple of 0 or 1 line."""
    last = [(c, i) for k, c, i in goalfix.earlier_failures(events, n + 1) if k == n]
    if not last or last[-1][0] != "tool_blocked_by_rule" or not isinstance(last[-1][1], dict):
        return ()
    b = last[-1][1]
    what = scribe.scrub_message(b["type"] + (f" ({b['command']})" if "command" in b else f" (tool {b['tool']})" if "tool" in b else ""), 80)
    name, platform = who if isinstance(who, tuple) and len(who) == 2 else (None, None)
    by = f" for builder {name} (platform {platform})" if name and platform else f" for builder {name}" if name else ""  # R1-04: whose call it was
    if b["rule"] in ("none", None, ""):  # G-0616: no rule matched; the default of the rules is to ask
        if shadow:  # R1-04: no rule BLOCKED it; the default ask did, and nobody can answer it in shadow mode
            return (f"{head}: a tool was blocked: {what}{by}: no rule of that platform matches the call, so the default {rules.ASK} applied "
                    "and no person is there to answer; the call never ran. The builder is out for the slice and the next try draws another.",)
        return (f"{head}: a tool was blocked: {what}{by}: no rule matched, so the default {rules.ASK} applies; the builder was told.",)
    if goalfix.is_chain_block(b):  # G-0705a (E37-06): name the allowed form, not only that the builder was told
        return (f"{head}: a tool was blocked: {what} by rule {b['rule']}{by}: the builder was told the allowed form, one command per call with no cd, "
                "no pipe and no &&.",)
    return (f"{head}: a tool was blocked: {what} by rule {b['rule']}{by}: the builder was told.",)  # G-0696a (S2-04): the named form names the builder too


def fix_run(ctx, goal, task):
    """`goal fix G T --run`: one fix try of a failed task (docs/goal-fix-loop-design.md, part 2), by the supervisor's
    `run_fix_try` under the goal lock. The W9 rule changes for fix tries only: nothing retries by itself, and each try
    is one command of the owner. 0 the try ran and ended passed (in review) or failed; 3 the try was the third failed
    one (needs owner, cause fix_cap), or it could not start for an Ask me first reason (the guard, the kill switch, a
    rule, the budget, the goal lock); 2 a task that is not failed (nothing starts), or a try that ended for another
    reason without a result; 64 usage. Fixed words and numbers only."""
    _need_goal(goal)
    _need_task(task)
    _exists(ctx, goal)
    _fix_needs_failed(ctx, goal, task)  # before the guard: a task that is not failed is 2 and nothing is asked
    _guard(ctx)
    env = ctx.env()
    try:
        lock = gr.task_try_locks(ctx.root, goal, task)  # G-0568: the shared run lock and the task's own lock for the whole try; the goal lock only for the checks and each record write
        lock.__enter__()
    except gs.GoalLockBusy as e:
        raise AskFirst(f"{str(e).rstrip('.')}. No fix try was started.") from None
    try:
        try:
            with gr.waited_goal_lock(ctx.root, env.sleep):  # G-0120: a planning run holds it for a moment at a time
                _tamper_check(ctx)
                _housekeeping(ctx, holding=True, supervisor=True)
                _fix_needs_failed(ctx, goal, task)
        except gs.GoalLockBusy as e:
            raise AskFirst(f"{str(e).rstrip('.')}. No fix try was started.") from None
        before = _fix_results(ctx, goal, task)
        o = gr.run_fix_try(env, goal, task)
        after = _fix_results(ctx, goal, task)
    finally:
        lock.__exit__(None, None, None)
    counted = len(after) == len(before) + 1 and after[:len(before)] == before
    failed = after.count("failed")
    head = f"Fix try {len(after)} of task {task} of goal {goal}"
    why = _fix_why(head, o)  # G-0537
    if counted:
        evs = _events(ctx, goal, task)[0]
        why = why + _fix_blocked_line(head, evs, len(after), _fix_builder_words(ctx, goal, evs, len(after)), _shadow_run(ctx))  # G-0542, R1-04
    if counted and after[-1] == "passed":
        t = gs.read_task(ctx.root, goal, task)
        ctx.say(f"{head} passed: the task is in review again on branch {t['branch']}, tip {t['tip'][:12]}. "
                + _who_merges(ctx, "Merge it yourself; umwayi never merges."),  # G-0686c (R3-01)
                f"Fix tries: {len(after)} ({failed} failed). The cap is {goalfix.MAX_TRIES} failed tries.")
        return OK
    if counted and o.state == "needs owner" and o.reason == goalfix.CAP_CAUSE:
        own = goalfix.last_cause(_events(ctx, goal, task)[0])  # the try's own cause, not the cap that hides it
        if _shadow_run(ctx):  # G-0686b (R1-25, R2-03): no person in shadow mode; the task goes back to goal creation as a gap row, bounded
            ctx.warn(LINE_CAP_SHADOW % (head, own or o.word, len(after), failed, goalfix.MAX_TRIES), *why)
            return ASK
        who = "the task needs you (cause fix_cap)"  # G-0686e (R1-11): the shadow case returned above
        ctx.warn(f"{head} failed ({own or o.word}). Fix tries: {len(after)} ({failed} failed). The cap of {goalfix.MAX_TRIES} "
                 f"failed tries is reached, so {who} and umwayi tries no more.", *why)
        return ASK
    if counted:
        if _shadow_run(ctx):  # R3-04: no person is there to run a command; the next try starts by itself
            ctx.say(f"{head} failed ({o.word}). Fix tries: {len(after)} ({failed} failed). The cap is {goalfix.MAX_TRIES} "
                    "failed tries.", *why,
                    "The next try starts by itself (shadow mode, no user); its packet is kept for the builder.")  # G-0687: no command for a person
            return OK
        nxt = (f"The next fix try starts by itself (shadow mode, no user); the packet is in `umwayi goal fix {goal} {task} --read`."  # G-0686e (R1-12): no command for a person
               if _shadow_run(ctx) else
               f"Read it with: umwayi goal fix {goal} {task} --read. Run one more try with: umwayi goal fix {goal} {task} "
               "--run")
        ctx.say(f"{head} failed ({o.word}). Fix tries: {len(after)} ({failed} failed). The cap is {goalfix.MAX_TRIES} "
                "failed tries.", *why, nxt)
        return OK
    code = o.exit if o.exit in (NO, ASK) else NO
    if o.word in ("worktree_cap", "worktree_cap_wait") and _shadow_run(ctx):  # G-0703d (coordinator, with G-0703b Q-1434): shadow mode parks a fix try at the cap as the first run does
        ctx.warn(f"Fix try of task {task} of goal {goal} was NOT counted ({o.word}: eight task worktrees exist and none could be given back). "
                 f"The task waits for a free worktree and starts again in the next slice (shadow mode, no user). Fix tries: {len(after)} ({failed} failed).")
        return OK
    if o.word == "worktree_cap":  # G-0679c, G-0681a: the try swept before it said this, so nothing could be given back: no promise of a cleanup
        raise AskFirst(f"Fix try of task {task} of goal {goal} was NOT counted (worktree_cap: eight task worktrees exist and none could be "
                       f"given back, every one is being worked on). Fix tries: {len(after)} ({failed} failed)")
    lead = rules.ASK if code == ASK else "No"
    if _shadow_run(ctx):  # G-0681b: no user to ask; and say plainly that no try was used
        ctx.warn(f"Fix try of task {task} of goal {goal} was NOT counted ({o.word or 'refused'}). It starts again by itself. Fix tries: {len(after)} ({failed} failed).")
        return code
    ctx.warn(f"{lead}: no fix try of task {task} of goal {goal} was counted ({o.word or 'refused'}). "
             f"Fix tries: {len(after)} ({failed} failed).")
    return code


# ----------------------------------------------------------------------------------------------- the dispatcher


COMMANDS = ("start", "show", "approve", "accept-plan", "run", "loop", "status", "answer", "merged", "stop", "report", "publish", "fix", "sync")


# ----------------------------------------------------------------------------------------------- publish


_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
PUBLISH_NO_PR = "No pull request was opened and nothing was merged."
# The fixed words of umwayi/goalpush.py and what each means here. `name` is a usage error and is not in this table.
_PUBLISH = {
    "kill": (ASK, "the kill switch is on or cannot be read, so nothing was pushed"),
    "ask": (ASK, "no Yes rule for goal_publish on this repo, so nothing was pushed"),
    "no": (NO, "a No rule refuses goal_publish on this repo, so nothing was pushed"),
    "state": (NO, "the task is not in review on its branch, or its goal is stopped, so nothing was pushed"),
    "moved": (NO, "the task branch is not at the reviewed tip, so nothing was pushed"),
    "origin": (NO, "origin is not this repo, or has more than one push URL, so nothing was pushed"),
    "unlogged": (NO, "a logbook entry could not be written, so nothing was pushed"),
    "failed": (NO, "the push ran and git did not report success"),
    "unrecorded": (NO, "the push ran but its second logbook entry could not be written"),
    "worktree": (NO, "the task branch is behind origin/main and its worktree is missing, not clean or not at the reviewed "
                     "tip, so the merge tool did not run and nothing was pushed"),
    "merge_failed": (NO, "the task branch is behind origin/main and the merge tool did not exit 0, so nothing was pushed: "
                         "run python -m tools.merge_main in the task's worktree yourself"),
    "merge_moved": (NO, "after the merge tool the task branch lost the reviewed tip or still lacks origin/main, so nothing "
                        "was pushed"),
    "conflict": (ASK, "merging origin/main conflicts, and umwayi resolves only a conflict where both sides only add lines, "
                      "so nothing was pushed: resolve it in the task's worktree yourself"),
    "conflict_no_check": (ASK, "both sides of the conflict only add lines, but the task has no check that is a python3 -m "
                               "unittest sentence, so nothing was pushed: resolve it in the task's worktree yourself"),
    "conflict_check": (ASK, "both sides of the conflict were kept, but the task's own check did not pass, so the merge was "
                            "aborted and nothing was pushed: resolve it in the task's worktree yourself"),
    "tests_record": (NO, "origin/main was merged on the local task branch, but the task file cannot be read or does not fit "
                         "its hash, so its tests are not known and nothing was pushed"),
    "tests_failed": (NO, "the task's tests failed after origin/main was merged, so nothing was pushed and the task is failed "
                         "with one more failed fix try: read it with umwayi goal fix GOAL TASK --read, then run a try with "
                         "umwayi goal fix GOAL TASK --run"),
    "tests_capped": (ASK, "the task's tests failed after origin/main was merged, so nothing was pushed: that was the last "
                          "failed fix try of the cap, so the task needs you (fix_cap)"),
    "tests_unrecorded": (NO, "the task's tests failed after origin/main was merged, so nothing was pushed, but the failure "
                             "could not be recorded on the task"),
}
PUBLISH_CONFLICT_WORDS = ("conflict", "conflict_no_check", "conflict_check")  # Q-0543: the push said the merge of
# origin/main conflicts and goalconflict could not resolve it; the goal loop starts one fix try before the owner is asked


# Why `goalpush.number_pr` did not write the pull request number, by its fixed word. It only warns.
_NUMBER_WHY = {
    "kill": "the kill switch is on or cannot be read",
    "state": "the task is not in review on its branch, or its goal is stopped",
    "moved": "the task branch no longer holds the expected commits",
    "dirty": "the task's worktree has a change",
    "worktree": "the task's worktree could not be made or used",
    "no": "a No rule refuses goal_publish on this repo",
    "ask": "no Yes rule for goal_publish on this repo",
    "unlogged": "a logbook entry could not be written",
    "tool_failed": "the number tool did not exit 0",
    "commit_failed": "git did not make the commit",
    "path": "the number tool changed another file",
    "origin": "origin is not this repo, or has more than one push URL",
    "failed": "the push ran and git did not report success",
    "unrecorded": "the push ran but its second logbook entry could not be written",
}


def publish(ctx, goal, task, repo, own_only=False):
    """`goal publish G T --repo OWNER/NAME`: push the branch of one task in review (umwayi/goalpush.py), then open it as a DRAFT
    pull request with the owner's gh login (umwayi/goalpr.py, B4). Usage is checked first (64); the push and the pull request each check
    the kill switch, the state and the rules. A task branch behind origin/main first gets the repo's merge tool in its worktree
    (goalpush, G-0043 T-02); a tool exit other than 0 pushes nothing and opens no pull request, except that on exit 3 a conflict
    where both sides only add lines is resolved and checked first (goalconflict, G-0069 T-02). After the merge the task's test
    files run (G-0087); a failure pushes nothing and makes the task a failed fix try (exit 2, or 3 at the cap). A fixed task (the logbook holds
    an earlier draft pull request of it, G-0056) pushes its branch as a fast-forward, does not wait for its own open pull request,
    reopens its own closed one and opens no new one; a different open pull request still gives Ask me first. Nothing is merged or
    marked ready. `own_only` (G-0090, the goal loop) pushes only to the task's own open pull request: with anything else nothing
    is pushed, so no pull request is opened or reopened."""
    from umwayi import goalsync  # late, as the push

    _need_goal(goal)
    _need_task(task)
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)) or repo.endswith(".git"):
        raise UsageError("goal publish: --repo is OWNER/NAME, for example owner/project")
    with goalsync.publishing(ctx.root):  # G-0135: an idle loop does not move main meanwhile
        return _publish_checked(ctx, goal, task, repo, own_only)[0]


_OUTSIDE_SAID = {}  # N-21 (Q-1902): (root, goal, task) -> (holder, the outside list) of the last wait line said, so one open pull request is said once


def root_key(ctx):
    return getattr(ctx, "root", "")


def _publish_checked(ctx, goal, task, repo, own_only):
    """`publish` after its usage checks. Returns (code, the word of the push, or None when no push ran)."""
    from umwayi import goalpr, goalpush  # late: the other goal commands load nothing of the push

    goalpr.memo_end()  # Q-0376: a publish never decides on a list that was read earlier in the pass
    shapes_ok = bool(goalpush._GOAL.fullmatch(goal) and goalpush._TASK.fullmatch(task))  # a bad shape is the push's usage error, no git
    own, own_state = None, None  # G-0056: a fixed task already has its pull request; its new tip goes there
    if shapes_ok and goalpr._origin_on_github(ctx.root, repo):  # one pull request at a time (owner, 2026-12-08): wait while any is open
        own = goalpr.own_number(ctx.root, goal, task)
        split = goalpr.open_split(repo)  # one fresh answer: umwayi's own open pull requests, and those from outside
        busy, outside_open = (None, ()) if split is None else split
        if busy is None:
            ctx.warn(f"{rules.ASK}: goal {goal} task {task}: the open pull requests of {repo} could not be read, so nothing was "
                     f"pushed: umwayi-os opens one pull request at a time. {PUBLISH_NO_PR}")
            return ASK, None
        # the task's own open pull request does not make it wait. Q-0355: with `open_pull_requests` above 1 in
        # umwayi.json, a pull request of another goal does not either, up to that number (`goalpr.slot`)
        # the owner, 2026-12-14: one pull request at a time, the outside builder's and umwayi's together. A task whose
        # own pull request is open already opens nothing new, so its fix is pushed whatever else is open
        outside = outside_open if own is None or own not in busy else ()
        free, holder, _why = goalpr.slot(ctx.root, repo, goal, own=() if own is None else (own,), busy=busy, outside=outside)
        if free:
            _OUTSIDE_SAID.pop((str(root_key(ctx)), goal, task), None)  # N-21 (Q-1902): the slot is free, so a later wait says its line again
        if not free and _why == "outside":
            seen = (holder, tuple(outside_open))  # N-21 (Q-1902: the same line five times in one slice): said once for the same open list; the publish is still tried each pass
            if _OUTSIDE_SAID.get((str(root_key(ctx)), goal, task)) != seen:
                _OUTSIDE_SAID[(str(root_key(ctx)), goal, task)] = seen
                ctx.warn(f"{rules.ASK}: goal {goal} task {task} waits: pull request #{holder} from outside is open on {repo}, and "
                         f"one pull request is open at a time, umwayi's and the outside builder's together. Nothing was pushed. "
                         f"Publish again after it is merged or closed. {PUBLISH_NO_PR}")
            return ASK, None
        if not free:
            ctx.warn(f"{rules.ASK}: goal {goal} task {task} waits: pull request #{holder} is open on {repo}, and "
                     f"{goalpr.slot_words(ctx.root)}. Nothing was pushed. Publish again after it is merged or closed. {PUBLISH_NO_PR}")
            return ASK, None
        if own is not None:
            own_state = "OPEN" if own in busy else goalpr.pr_state(repo, own)
            if own_state not in ("OPEN", "CLOSED"):
                ctx.warn(f"{rules.ASK}: goal {goal} task {task}: its pull request #{own} on {repo} is not open or closed (merged, or "
                         f"its state could not be read), so nothing was pushed. {PUBLISH_NO_PR}")
                return ASK, None
    if own_only and own_state != "OPEN":
        ctx.warn(f"{rules.ASK}: goal {goal} task {task}: its own open pull request on {repo} was not found, so nothing was "
                 f"pushed. {PUBLISH_NO_PR}")
        return ASK, None
    word = goalpush.push(ctx.root, goal, task, repo, when=ctx.when)
    branch = gp.branch_name(goal, task)
    if word == goalpush.PUSHED and own_state is not None:
        ctx.say(f"Goal {goal} task {task}: pushed branch {branch} to {repo} as a fast-forward.")
        if own_state == "CLOSED":
            done = goalpr.reopen(ctx.root, goal, task, repo, own, when=ctx.when)
            if done != "reopened":
                ctx.warn(f"No: goal {goal} task {task}: the branch is pushed, but pull request #{own} was not reopened ({done}). "
                         "Reopen it yourself, or fix the cause and run goal publish again.")
                return NO, word
            ctx.say(f"Reopened pull request #{own} on {repo}; no new one was opened. Nothing was merged or marked ready.")
        else:
            ctx.say(f"Pull request #{own} on {repo} is open and has the new tip; no new one was opened. Nothing was merged or "
                    "marked ready.")
        return OK, word
    if word == goalpush.PUSHED:
        ctx.say(f"Goal {goal} task {task}: pushed branch {branch} to {repo}.")
        try:  # what the pull request text needs; a record that cannot be read gives counts of none, and open_draft decides
            t = gs.read_task(ctx.root, goal, task)
            events, _skipped = _events(ctx, goal, task)
            verdicts = tuple((e["data"]["n"], e["data"]["verdict"]) for e in events if e["kind"] == "check_result")
            files = _files_changed(ctx, goal, task, _start_bases(ctx, goal).get(task) or t["base"])
        except UmwayiError:
            verdicts, files = (), "not counted"
        pr, number = goalpr.open_draft(ctx.root, goal, task, repo, when=ctx.when, verdicts=verdicts,
                                       files=int(files) if files.isdigit() else 0)
        if pr == goalpr.OPENED:
            ctx.say(f"Opened draft pull request #{number} on {repo}. Nothing was merged or marked ready yet; "
                    + _who_merges(ctx, "only you merge it."))  # G-0686c (R3-01)
            num = goalpush.number_pr(ctx.root, goal, task, repo, number, when=ctx.when)  # the number goes into the status part, no hand step
            if num == "numbered":
                ctx.say(f"Wrote the number {number} into the status part of task {task} and pushed it as a fast-forward of {branch}.")
            elif num != "nothing":
                ctx.warn(f"Goal {goal} task {task}: the number {number} was not written into its status part ({num}: "
                         f"{_NUMBER_WHY.get(num, 'refused')}). Run python -m tools.pr_number --pr {number} in a worktree of "
                         f"{branch}, commit and push it.")
            return OK, word
        if pr == "local":
            ctx.say(f"origin is not on GitHub, so no pull request was opened. {PUBLISH_NO_PR}")
            return OK, word
        if pr == "failed" or (pr == "unrecorded" and number is None):  # gh ran with no number; the pull request may still be there
            found = goalpr.branch_open_numbers(repo, branch)
            number = found[-1] if found else None
        if number is not None and pr == "failed":
            ctx.say(f"Pull request #{number} is open on {repo} for {branch}, although gh did not report that it opened it. "
                    "Nothing was merged or marked ready yet; " + _who_merges(ctx, "only you merge it."))  # G-0686c (R3-01)
            return OK, word
        if number is not None:  # unrecorded
            ctx.warn(f"No: goal {goal} task {task}: pull request #{number} is open on {repo} for {branch}, but the logbook entry "
                     "of the attempt could not be written (unrecorded). Nothing was merged or marked ready yet; "
                     + _who_merges(ctx, "only you merge it."))  # G-0686c (R3-01)
            return NO, word
        ctx.warn(f"No: goal {goal} task {task}: the branch is pushed, but no draft pull request was opened ({pr}). "
                 "Open it yourself with gh pr create --draft, or fix the cause and run goal publish again.")
        return NO, word
    if word == "name":
        raise UsageError("goal publish: the goal id, the task id or the repo is not in its fixed shape")
    code, why = _PUBLISH.get(word, (NO, "the push was refused"))
    why = why.replace("GOAL TASK", f"{goal} {task}")
    lead = rules.ASK if code == ASK else "No"
    ended = ""
    if word == "merge_failed":  # G-0434: the fixed phrase of how the tool ended says which of the causes it was
        from umwayi import goalpush
        ended = f" How it ended: {goalpush.merge_class()}."
    ctx.warn(f"{lead}: goal {goal} task {task}: {why} ({word}).{ended} {PUBLISH_NO_PR}")
    return code, word


# ----------------------------------------------------------------------------------------------- sync


SYNC_NEVER = "Nothing was merged or marked ready."


def _review_order(ctx):
    """{(goal, task): the place in the logbook of its last move to `in review`}. A smaller number is older."""
    order = {}
    for i, e in enumerate(logbook.read_checked(ctx.root)):
        if e.source != gs.SOURCE:
            continue
        r = gs.parse_entry(e)
        if r.kind == "state" and r.new == "in review":
            order[(r.goal, r.task)] = i
    return order


def _sync_merged(ctx, goalpr, repo):
    """Step 1 of sync, under the goal lock: every task in review whose branch has a merged pull request on `repo` is recorded
    merged (reason observed), as `goal merged` records it. Returns True when a merged answer could not be read."""
    unknown = False
    lock = _locked(ctx)
    try:
        _tamper_check(ctx)
        _housekeeping(ctx, holding=True)
        views = gs.view(ctx.root)
        for goal in sorted(views):
            for task, tv in sorted(views[goal].tasks.items()):
                branch = gp.branch_name(goal, task)
                if tv.state != "in review" or tv.branch != branch:
                    continue
                found = goalpr.merged_prs(repo, branch)
                if found is None:
                    unknown = True
                    ctx.warn(f"{rules.ASK}: goal {goal} task {task}: the merged pull requests of {branch} on {repo} could not be "
                             "read, so it stays in review.")
                    continue
                if not found:
                    continue
                number, oid = found[-1]
                t = gs.read_task(ctx.root, goal, task)
                sha = oid or t["tip"]
                try:
                    gs.change_state(ctx.root, goal, task, "merged", "observed", when=ctx.when, now=ctx.now, commit=sha)
                except gs.RecordFailed:
                    raise
                except gs.GoalError as e:
                    raise Refused(f"{str(e).rstrip('.')}. Goal {goal} task {task} stays in review.") from None
                cleaned = gr.cleanup_merged(ctx.env(), goal, task, "observed")
                kept = " Its worktree was kept; remove it with git worktree remove." if cleaned == "kept" else ""
                ctx.say(f"Goal {goal} task {task} is merged (observed: pull request #{number} on {repo}, commit {sha[:12]}).{kept}")
    finally:
        lock.__exit__(None, None, None)
    return unknown


def _oldest_unpublished(ctx):
    """The oldest task in review of a goal that is not stopped and has no opened draft pull request, as (goal, task), or None."""
    views = gs.view(ctx.root)
    order = _review_order(ctx)
    waiting = [(order.get((goal, task), -1), goal, task) for goal, v in views.items() if not v.stopped
               for task, tv in v.tasks.items() if tv.state == "in review" and tv.branch == gp.branch_name(goal, task)
               and not _published(ctx, goal, task)]
    return min(waiting)[1:] if waiting else None


def sync(ctx, repo):
    """`goal sync --repo OWNER/NAME` (an owner command, it needs a terminal): record every task in review whose branch has a merged
    pull request on the repo as merged (observed), then, when no pull request of the repo is open, publish the oldest task in review
    that has no opened draft through `publish`. One line per action. It reads GitHub only through umwayi/goalpr.py and never merges
    or marks a pull request ready.

    0 done (also: nothing to do, or a pull request is still open); 2 refused (no terminal, origin is not this repo on GitHub, a record
    that cannot change, a publish that said No); 3 Ask me first (the kill switch, an answer of GitHub that cannot be read, a publish
    that asked first); 64 usage."""
    from umwayi import goalpr  # late, as in publish

    if not (isinstance(repo, str) and _REPO.fullmatch(repo)) or repo.endswith(".git"):
        raise UsageError("goal sync: --repo is OWNER/NAME, for example owner/project")
    _owner(ctx)
    switch = kill.state(ctx.root)
    if kill.stopped(switch):
        raise AskFirst(f"{rules.ASK}: {kill.reason(switch)} Nothing was recorded or published. {SYNC_NEVER}")
    if not goalpr._origin_on_github(ctx.root, repo):
        raise Refused(f"origin is not {repo} on GitHub, so nothing was read, recorded or published. {SYNC_NEVER}")
    if _sync_merged(ctx, goalpr, repo):
        ctx.warn(f"{rules.ASK}: goal sync published nothing, because a merged answer could not be read. {SYNC_NEVER}")
        return ASK
    goalpr.memo_end()  # Q-0376: as every publish, on a fresh list
    busy = goalpr.open_numbers(repo)
    if busy is None:
        ctx.warn(f"{rules.ASK}: the open pull requests of {repo} could not be read, so nothing was published. {SYNC_NEVER}")
        return ASK
    if len(busy) >= goalpr.open_limit(ctx.root):  # Q-0355: below the limit the publish itself looks at the goal
        ctx.say(f"Goal sync waits: pull request #{busy[0]} is open on {repo}, and {goalpr.slot_words(ctx.root)}. "
                f"Nothing was published. {SYNC_NEVER}")
        return OK
    pick = _oldest_unpublished(ctx)
    if pick is None:
        ctx.say(f"Goal sync: no task in review waits to be published on {repo}. {SYNC_NEVER}")
        return OK
    goal, task = pick
    said, warned = [], []
    sub = Ctx(ctx.root, ctx.now, said.append, warned.append, tty=ctx.tty, gate=ctx.gate, env_kw=ctx.env_kw)
    code = publish(sub, goal, task, repo)
    words = " ".join(said + warned)
    line = f"Goal sync published goal {goal} task {task}, the oldest in review: {words}"
    (ctx.say if code == OK else ctx.warn)(line)
    return code


# ----------------------------------------------------------------------------------------------- the goal map (W37)
#
# One read-only document for the goal map page (docs/goal-map.md), shared by `umwayi goal map` and the route
# `GET /v1/goal-map` of `umwayi serve`. It reads the goal files, the task event logs, the kill switch, the logbook with its
# checks and the supervisor lock as a file (never by locking it). It writes nothing, starts no process and holds no path,
# command text, file content or event data: titles are labels cut to 80 characters with secret-shaped words hidden, and
# the text of an event is a fixed label for its kind.

MAP_VERSION = 1
MAP_TITLE = 80
MAP_EVENTS = 40
MAP_HIDDEN = "[hidden]"
MAP_ROLES = ("builder", "tester", "guide")
MAP_EVENT_TEXT = {
    "state": "state changed", "started": "a helper started", "output": "the helper wrote output",
    "error": "the helper hit an error", "fingerprint": "the work tree changed",
    "approval_requested": "the owner was asked", "approval_renewed": "the ask was renewed once", "approval_answered": "the owner answered",
    "check_result": "a check gave its verdict", "skipped": "a log line was skipped", "stopped": "the task was stopped",
    "worktree": "a worktree was made or removed",
}
MAP_NOTES = {
    "logbook": "The logbook did not pass its check, so every state is shown as unknown.",
    "goals": "The goal folder could not be read, so no goal is shown. This is not the same as no goal.",
    "goal": "The goal file could not be read, so the goal state is unknown.",
    "task": "A task file could not be read, so that task is shown as unknown.",
    "skipped": "Some event log lines could not be read and were left out.",
    "supervisor": "The supervisor lock could not be read, so the supervisor is unknown.",
    "kill": "The kill switch could not be read, so it is shown as unknown.",
}
_MAP_NUMBER_OK = re.compile(r"^[(]?\d{1,5}[).,;:!?]*$")
_MAP_WORD_OK = re.compile(r"^[A-Za-z(\[\"'][A-Za-z'().,;:!?\"\]-]*$")


def map_label(text):
    """A title as a label: one line, cut to 80 characters, and every word that could be a path, a command flag, a key or a
    secret is replaced by [hidden]: a word with a digit (a plain number of up to five digits is kept), a slash, or a sign
    such as = or $; a word that starts with -; a word of 8 or more letters with no small letter; a word longer than 24
    characters."""
    if not isinstance(text, str):
        return ""
    words = []
    for w in text.split():
        bare = w.strip("().,;:!?\"'")
        number = bare.isdigit() and len(bare) <= 5 and _MAP_NUMBER_OK.fullmatch(w)
        bad = not number and (not _MAP_WORD_OK.fullmatch(w) or w.startswith("-") or len(w) > 24
                              or (len(bare) >= 8 and bare.upper() == bare and any(c.isalpha() for c in bare)))
        words.append(MAP_HIDDEN if bad else w)
    out = " ".join(words)
    return out if len(out) <= MAP_TITLE else out[:MAP_TITLE - 3].rstrip() + "..."


def _minute_utc(epoch):
    """A deadline for the owner, to the minute: `2026-12-15 02:33 UTC` (B3)."""
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _map_iso(epoch):
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _map_lock_holder(root):
    """(alive, pid_known), or None when it cannot be told. Reads `.umwayi/goal.run.lock` (held by a run for its whole time, G-0063)
    and `.umwayi/goal.lock` (held for a record write) the same way: with lstat and the kernel's table of file locks (/proc/locks),
    never taking a lock, so it cannot block a supervisor. A best guess: a holder is a process that holds a flock on one file now."""
    found = [_map_flock_holder(Path(root) / rel) for rel in (gr.RUN_LOCK_REL, gs.LOCK_REL)]
    if any(f is None for f in found):
        return None
    return any(f[0] for f in found), any(f[1] for f in found)


def _map_flock_holder(p):
    """(alive, pid_known) for one lock file, or None when it cannot be told."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False, False
    except OSError:
        return None
    if not os.path.isfile(p) or os.path.islink(p):
        return None
    want_dev = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}"
    try:
        with open("/proc/locks", encoding="ascii", errors="replace") as f:
            lines = f.read(1 << 20).splitlines()
    except OSError:
        return None
    for line in lines:
        parts = line.split()
        if "->" in parts or len(parts) < 6 or parts[1] != "FLOCK":
            continue
        dev, _, ino = parts[5].rpartition(":")
        if ino == str(st.st_ino) and dev.lower() == want_dev:
            return True, parts[4].isdigit()
    return False, False


def _map_events(root, goal, task):
    p = gs.events_path(root, goal, task)
    if not p.exists():
        return [], 0
    try:
        events, skipped = goallog.read(fsutil.read_regular(p, goallog.MAX_LOG + goallog.MAX_LINE + 1))
    except OSError:
        return [], 1
    return events, len(skipped)


def _map_age(now, ev):
    t = _at(ev) if ev else None
    return None if t is None or t > now else now - t


def map_data(root, now):
    """The goal map document of docs/goal-map.md. Read-only; every failure to read is a note and an unknown, never a guess."""
    root = Path(root)
    notes = []

    def note(key):
        if MAP_NOTES[key] not in notes:
            notes.append(MAP_NOTES[key])

    try:
        ks = kill.state(root)
    except Exception:
        ks = kill.UNKNOWN
    if ks not in (kill.ON, kill.OFF):
        ks = kill.UNKNOWN
        note("kill")
    trusted = True
    try:
        logbook.read_checked_chain(root)
        gs.view(root)
    except UmwayiError:
        trusted = False
        note("logbook")
    holder = _map_lock_holder(root)
    if holder is None:
        note("supervisor")
    alive, pid_known = holder if holder is not None else (False, False)
    doc = {"version": MAP_VERSION, "now": _map_iso(now), "kill_switch": ks, "goal": None,
           "supervisor": {"alive": alive, "pid_known": pid_known, "last_event_age_s": None,
                          "state": "unknown" if holder is None else ("alive" if alive else "idle")},
           "tasks": [], "events": [], "notes": notes}
    try:
        goals = gs.list_goals(root)
    except UmwayiError:
        note("goals")
        return doc
    if not goals:
        return doc
    goal = max(goals, key=gs.goal_key)
    try:
        g = gs.read_goal(root, goal)
    except UmwayiError:
        g = None
        note("goal")
    try:
        task_ids = gs.list_tasks(root, goal)
    except UmwayiError:
        task_ids = []
        note("goal")
    tasks, events, newest, skipped = [], [], None, 0
    used, reserved, readable = 0, 0, g is not None
    running = []
    for tid in task_ids:
        try:
            t = gs.read_task(root, goal, tid)
        except UmwayiError:
            note("task")
            readable = False
            tasks.append({"id": tid, "title": "unreadable", "state": "unknown", "role_now": "none", "worktree": None,
                          "age_s": None, "needs_owner_reason": None, "pr": None})
            continue
        if t["dropped"]:
            continue
        evs, bad = _map_events(root, goal, tid)
        skipped += bad
        for e in evs:
            at = _at(e)
            if at is not None and at <= now and (newest is None or at > newest):
                newest = at
            if goallog.is_real(e) and e["kind"] in MAP_EVENT_TEXT:
                events.append((e["at"], tid, e["n"], e["kind"]))
        started = [e for e in evs if e["kind"] == "started"]
        states = [e for e in evs if e["kind"] == "state"]
        state = t["state"] if trusted else "unknown"
        role = "none"
        if state == "running":  # the builder runs first; a later run names its role in its started event (as status reads it)
            role = started[-1]["data"]["role"] if started else "builder"
            role = role if role in MAP_ROLES else "none"
            reserved += int(started[-1]["data"]["cap_uu"]) if started else 0
        if state == "running":
            running.append(tid)
        used += int(t.get("spent_uu") or 0)
        reason = t["reason"] if state == "needs owner" and t["reason"] in gp.REASONS["needs owner"] else None
        tasks.append({"id": tid, "title": map_label(t["packet"]["goal"]), "state": state, "role_now": role,
                      "worktree": {"branch": gg.task_branch(goal, tid), "clean": None} if t["branch"] else None,
                      "age_s": _map_age(now, states[-1] if states else None), "needs_owner_reason": reason, "pr": None})
    if skipped:
        note("skipped")
    events.sort()
    doc["events"] = [{"t": at, "kind": kind, "task": tid, "text": MAP_EVENT_TEXT[kind]}
                     for at, tid, _n, kind in events[-MAP_EVENTS:]]
    doc["tasks"] = tasks
    sup = doc["supervisor"]
    if holder is not None and not alive and not running:  # G-0120: a planning run holds the plan lock, not the run lock
        planning = _map_flock_holder(root / gr.PLAN_LOCK_REL)
        if planning and planning[0]:
            alive, pid_known = planning
            sup.update(alive=alive, pid_known=pid_known, state="alive")
    sup["last_event_age_s"] = None if newest is None else now - newest
    if holder is not None:
        if alive:
            sup["state"] = f"watching {running[0]}" if running else "alive"
        elif running and trusted:
            sup["state"] = "lost"
    if g is None:
        doc["goal"] = {"id": goal, "title": "unreadable", "state": "unknown", "budget": None,
                       "needs_owner": any(x["state"] == "needs owner" for x in tasks)}
        return doc
    try:
        gstate = gr.goal_status(root, goal) if trusted else "unknown"
    except UmwayiError:
        gstate = "unknown"
    if readable:
        plan_used = gs.plan_used_uu(g)
        cap = g["goal_budget_uu"] or g["plan_budget_uu"]
        budget = {"used_uu": plan_used + used, "reserved_uu": reserved, "cap_uu": int(cap) if cap else None}
    else:
        budget = None
    plan_waits = bool(g["plan"]) and g["plan"]["answer"] is None and not g["approved"] and not g["stopped"]
    doc["goal"] = {"id": goal, "title": map_label(g["text"]), "state": gstate, "budget": budget,
                   "needs_owner": plan_waits or any(x["state"] == "needs owner" for x in tasks)}
    return doc


def map_now():
    """The time of a goal map, in whole seconds. The route and the command both take it from here."""
    return int(time.time())


def goal_map(ctx):
    """`umwayi goal map`: the goal map document as JSON, the same as `GET /v1/goal-map` sends. Read-only, always 0."""
    import json

    ctx.say(json.dumps(map_data(ctx.root, ctx.now), indent=1, ensure_ascii=True))
    return OK


def dispatch(ctx, args):
    """Run one command from the parsed arguments and return its exit code. Every error fails closed."""
    c = args.goal_command
    try:
        if c == "start":
            return start(ctx, args.text, args.guide, args.plan_budget_uu, args.guide_model or "", args.guide_effort or "")
        if c == "next":
            return next_goal(ctx, args.guide, args.plan_budget_uu, args.guide_model or "", args.guide_effort or "")
        if c == "show":
            return show(ctx, args.goal, getattr(args, "builder", None), getattr(args, "tester", None),
                        getattr(args, "model", None), getattr(args, "effort", None),
                        getattr(args, "tester_model", None) or "", getattr(args, "tester_effort", None) or "")
        if c == "approve":
            return approve(ctx, args.goal, args.builder, args.tester, args.model, args.effort, args.task_budget_uu,
                           args.goal_budget_uu, args.budget, args.keep, args.tester_model or "",
                           args.tester_effort or "", args.plan_hours, args.wait_hours,
                           getattr(args, "accept_proposed", None), getattr(args, "turns", None))
        if c == "accept-plan":
            return accept_plan(ctx, args.goal)
        if c == "run":
            return run(ctx, args.goal)
        if c == "loop":
            wait = getattr(args, "wait_seconds", None)
            return loop(ctx, args.goal, 60 if wait is None else wait)
        if c == "status":
            return status(ctx, args.goal)
        if c == "answer":
            return answer(ctx, args.goal, args.task, args.answer)
        if c == "merged":
            return merged(ctx, args.goal, args.task, args.commit, getattr(args, "by", None), getattr(args, "words", None))
        if c == "stop":
            return stop(ctx, args.goal)
        if c == "report":
            return report(ctx, args.goal)
        if c == "map":
            return goal_map(ctx)
        if c == "publish":
            return publish(ctx, args.goal, args.task, args.repo)
        if c == "sync":
            return sync(ctx, args.repo)
        if c == "fix":
            read, run_ = getattr(args, "read", False) is True, getattr(args, "run", False) is True
            if read and run_:
                raise UsageError("goal fix: give --read or --run, not both")
            if run_:
                return fix_run(ctx, args.goal, args.task)
            if not read:
                raise UsageError("goal fix: --read or --run is needed")
            return fix(ctx, args.goal, args.task)
        raise UsageError("goal: unknown command")
    except (UsageError, ConfigError, guidance.GuidanceError) as e:
        ctx.warn(f"umwayi: error: {e}")
        return USAGE
    except AskFirst as e:
        ctx.warn(str(e) if str(e).startswith(rules.ASK) else f"{rules.ASK}: {e}")
        return ASK
    except guidance.AskFirst as e:
        ctx.warn(f"{rules.ASK}: {e}")
        return ASK
    except gs.GoalLockBusy as e:
        ctx.warn(f"{rules.ASK}: {e}")
        return ASK if c in ("start", "next", "run") else NO
    except Refused as e:
        ctx.warn(f"No: {e}")
        return NO
    except gs.RecordFailed:
        ctx.warn(gs.RECORD_FAILED)
        return NO
    except UmwayiError as e:
        ctx.warn(f"umwayi: {e}")
        return NO
    # Anything else is a crash: the command line turns it into exit 2 with the error's type and never its text.
