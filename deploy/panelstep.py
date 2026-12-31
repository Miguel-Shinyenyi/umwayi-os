"""Runs the panel's acting steps from the command line: draw the roles of a task, merge a pull request, and plan or answer for a goal, stopping at the first fault.

The panel's steps that act (G-0256, plan part B, P-02 and P-05 to P-08). Each one stops at the first thing that is not
exactly right, and says which.

    python3 -m deploy.panelstep draw ROOT GOAL TASK --panel A B C [D E F] [--seed HEX]
    python3 -m deploy.panelstep merge ROOT NUMBER --builder NAME --panel A B C [D E F] --goal G --task T [--shadow FILE] [--fix]
    python3 -m deploy.panelstep plan ROOT GOAL --builder NAME --panel A B C [D E F]
    python3 -m deploy.panelstep answer ROOT GOAL TASK --builder NAME --panel A B C [D E F]

`draw` picks the builder and the two judges of a task from a seed, writes the role entry to the root's logbook, and
prints the roles. It starts nothing.

`merge` is the only place in this repository that merges a pull request, and it does so only when every one of these
holds, in this order: the pull request's facts can be read; no changed file is on the never list; the head holds the
tip of main (Q-0469: `git rev-list --count HEAD..origin/main` is 0; else the step refuses and main is merged into the
branch first, and a kept vote counts for the new head only when the change against main is unchanged apart from the
merge); the checks are not
still running (while a check still runs and none has failed the step waits: it asks nothing and records no refusal);
both judges accept (after at most one second round); CI is green, there is no conflict, the logbook chain is whole and
the three agents differ; shadow mode has at least 20 matching rows for the pull request's class and none that needed a
fix; the rules
gate answers Yes to `goal_merge` for that class, with its entry written (the owner's Yes rule: without one the answer is
Ask me first and nothing merges); the owner was told and did not say stop inside the veto window (a file `STOP-MERGE`
in the root); the pull request's head is still the one that was judged. Any other outcome merges nothing: a fix goes
back to the builder, a split or a failed condition goes to the owner with one message.

`plan` and `answer` let the two judges vote on a goal's plan or on an Ask me first answer. They never approve or
answer: those commands need a person at a terminal (W9.R2.6), and this file does not get around that. On two accepts,
and a Yes of the gate for `panel_approve` or `panel_answer`, they print the command for the person to run.

Standard library only. The judges' text is read for one verdict line and nothing else.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from deploy import judgecache, judgeprime, judgeslice, notify, review, shadow
from umwayi import diligence, failurectx, kill, logbook, needsyou, panel, panelbackup, queuedecide, research, rolerotation, roleseats, rules, shadowresolve
from umwayi.errors import UmwayiError

VETO_FILE = "STOP-MERGE"
MERGED, REFUSED, WAITING = "merged", "not_merged", "waiting"
CHECKS_RUNNING = "checks_running"  # the word of a merge step that waits for the checks: asked nothing, recorded nothing
CLOSED = "closed"  # H-06: the pull request is CLOSED on GitHub: refused before any gate or judge; not counted against the day's asks


def _gh_head(root: str, number: int) -> str | None:
    p = subprocess.run(["gh", "pr", "view", str(number), "--json", "headRefOid", "--jq", ".headRefOid"], cwd=root,
                       capture_output=True, text=True, timeout=120, check=False)
    head = p.stdout.strip()
    return head if p.returncode == 0 and len(head) >= 40 and all(c in "0123456789abcdef" for c in head) else None


def _gh_merge(root: str, number: int, head: str) -> bool:
    """The one merge command. It names the head that was judged, so a pull request that moved is not merged."""
    p = subprocess.run(["gh", "pr", "merge", str(number), "--merge", "--match-head-commit", head], cwd=root,
                       capture_output=True, text=True, timeout=300, check=False)
    return p.returncode == 0


def _approve_command(goal: str) -> str:
    """G-0655: the whole `goal approve` command (one text, `umwayi/goal.py`), never cut off with `...`."""
    from umwayi import goal as gl
    return gl.APPROVE_COMMAND % goal


def draw(root, goal: str, task: str, names, seed=None, when=None, out=print) -> panel.Roles:
    """Draw the roles of one task and write the role entry before anything starts."""
    seed = seed or secrets.token_hex(16)
    if shadow.panel_problem(root, names):
        raise panel.PanelError(shadow.PANEL_TEXT)
    roles = panel.draw(seed, names, f"{goal} {task}")
    logbook.append(Path(root), panel.role_entry(shadow.log_today(root, when), goal, task, seed, roles))
    out(f"Panel roles for goal {goal} task {task}: builder {roles.builder}; judges {roles.judges[0]} and {roles.judges[1]}. "
        "The entry is in the logbook. Nothing was started.")
    out(f"To use them, a person approves with: umwayi goal approve {goal} --builder {roles.builder} --tester "
        f"{roles.judges[0]} --model M --effort E --task-budget-uu N --goal-budget-uu N")
    return roles


# Q-0590: the fixed reason words of a plan that waits for the owner. Every path in `plan` and `approve_voted`
# that sends a plan to the owner names one of these (or the never word itself, for a plan that names a never file)
# and one plain sentence, in the driver's log, the logbook entry and the message the owner sees. A test pins this
# tuple. The plan of G-0211 and G-0214 went to the owner with the bare line "the plan of goal G-NNNN goes to the
# owner" and no reason; only G-0221 named one ("names a file only the owner decides (budget)").
PLAN_OWNER_REASONS = ("shadow_not_enough", "approve_refused", "needs_person", "gate_asks", "judges_split",
                      "judge_silent", "judges_refuse")


LINE_PLAN_PANEL = "Panel: the plan of goal %s waits for the next panel vote (%s), no user in shadow mode. %s"  # G-0679a
LINE_ANSWER_PANEL = "Panel: goal %s task %s waits for the next panel vote, no user in shadow mode."  # G-0679a
WAIT_OWNER = "It waits for the owner."
WAIT_SHADOW = "The panel decides next."  # G-0713d (E39-43): shadow mode has no owner to wait for
SHADOW_NO_NOTICE = ("shadow_not_enough", "judge_silent", "judges_split")  # G-0666b: reasons the panel itself settles later; no message in shadow mode


def _plan_owner(root, goal, roles, first, second, round_n, why, sentence, when, out, environ, post, result, stopped=False) -> str:
    """One path that sends a plan to the owner (Q-0590): the driver's log, the logbook entry and the message the owner
    sees all name the fixed reason word and the plain sentence. `result` is the vote's word (`owner` for a plan the
    owner decides, `approve` for an accepted plan that still waits, `refuse`); the word rides in the logbook result as
    `word (why)`. Returns `result`."""
    if stopped:  # G-0488: the panel stops a refused plan; it does not go to the owner and its queue row stays open
        out(f"Panel: the judges refused the plan of goal {goal} ({why}), so the goal is stopped. {sentence}")
        shadow.log_vote(root, f"the plan of goal {goal}", roles, first, second, round_n, f"{result} ({why})", when)
        if _no_user(root):  # G-0679a (RC8): no user in shadow mode; goal creation reads the stopped goal as a gap row
            return result
        _tell(f"plan:{goal}", f"Panel: the judges refused the plan of goal {goal} ({why}), so the goal was stopped. "
                              f"Its queue row stays open. {sentence}", environ, post)
        return result
    if _no_user(root):  # G-0679a (RB18, RC7): no user in shadow mode; the plan waits for the panel's next vote, never for the owner
        out(LINE_PLAN_PANEL % (goal, why, sentence))
        shadow.log_vote(root, f"the plan of goal {goal}", roles, first, second, round_n, f"{result} ({why})", when)
        return result
    out(f"Panel: the plan of goal {goal} goes to the owner ({why}). {sentence}")
    shadow.log_vote(root, f"the plan of goal {goal}", roles, first, second, round_n, f"{result} ({why})", when)
    _tell(f"plan:{goal}", f"Panel: the plan of goal {goal} goes to you ({why}). {sentence}", environ, post)
    return result


def _plan_wait(root, goal, why, sentence, when, out, environ, post) -> str:
    """A retry of an accepted plan that still waits (Q-0590): no new vote is taken, so there is no new vote entry;
    the driver's log, one logbook note and the message the owner sees all name the fixed reason word. Returns
    "approve". A note that cannot be written never keeps the plan waiting longer."""
    out((LINE_PLAN_PANEL % (goal, why, sentence)) if _no_user(root) else f"Panel: the plan of goal {goal} waits for the owner ({why}). {sentence}")  # G-0679a
    try:
        logbook.append(Path(root), logbook.Entry(when, panel.SOURCE,
                                                 f"Panel plan wait for goal {goal} ({why}): {sentence}",
                                                 "no new vote was taken; the gates of the vote were tried again",
                                                 "Nothing was approved by this entry."))
    except Exception:  # noqa: BLE001
        pass
    if not _no_user(root):  # G-0666b, G-0679a: in shadow mode no plan notice goes out for any reason
        _tell(f"plan:{goal}", f"Panel: the plan of goal {goal} waits for you ({why}). {sentence}", environ, post)
    return "approve"


WAITS_UNCLEAR = "waits"  # G-0724b (Q-1809): the word of a vote that only says unclear while every check passed: no fix try, the vote is kept
FIX_WAITS = "fix_waits:"  # the word of a merge step whose fix try after two rejects could not start yet


BLOCKED = "blocked"  # a fix try that started, did not pass and left the task in review at the head that was rejected


GATE_NOT_LOGGED = "gate_not_logged"  # the merge ask's logbook entry could not be written: said plainly, not a refusal


def reject_codes(first, second) -> tuple:
    """(the reject words of the judges who rejected, how many of the two rejected). Fixed words only, never a judge's line."""
    rejected = [v for v in (first, second) if v is not None and v.verdict == panel.REJECT]
    return sorted({c for v in rejected for c in v.codes if c != "ok"}), len(rejected)


def reject_lines(first, second) -> list:
    """One {"codes", "line"} entry for each judge who rejected, in judge order (Q-0529). The codes are that judge's own
    fixed words; the line is that judge's own sentence, as `panel.parse_verdict` read it. A judge who accepted, or no
    judge at all, gives no entry."""
    out = []
    for v in (first, second):
        if v is not None and v.verdict == panel.REJECT and isinstance(v.line, str) and v.line:
            codes = sorted({c for c in v.codes if c != "ok"})
            if codes:
                out.append({"codes": codes, "line": v.line})
    return out


def fix_after_reject(root, goal: str, task: str, head: str, out=print, run_fix=None, *, number=None, codes=(), rejects=2,
                     lines=(), ci_of=None) -> str:
    """A reject of the panel: one fix try of the task on its own branch, started as the goal loop starts a CI fix try
    (the run lock, the repair lock looked at, the tamper check, the task still in review). Returns the state the try
    left, `not_started`, or `blocked` for a try that did not pass and left the task in review. The cap of three failed
    tries holds.

    With `number` and `codes` (Q-0316) the reject is first written to the task's event log as one `panel_reject` event:
    the pull request, the head, the judges' reject words and how many rejected. The fix packet reads the words from
    there, so the builder is told why in fixed sentences. With `lines` (Q-0529) each rejecting judge's own line is
    kept too, with its codes, so the fix try fixes what the judge named. A later call with no codes (a try that could
    not start before) uses the event that is already there.

    G-0720c (Q-1783, E47-02): with a `number`, the failed CI of the same head is read first (`ci_of`, default
    `goalci.panel_ci_failure`) and written as the one CI fix of that head, so the packet holds the failing tests and the judges'
    words together and the CI step starts no second try. A try that does not start gives that CI fix back."""
    from umwayi import goal as gl
    from umwayi import goalci
    from umwayi import goallog
    from umwayi import goalrun as gr
    from umwayi import goalstate as gs
    ctx = gl.make_ctx(root, out=out, err=out)
    codes = list(codes)
    lines = [dict(e) for e in lines] if goallog.panel_lines(list(lines)) else []
    try:
        if isinstance(number, int) and goallog.panel_codes(codes):
            # before the run lock: a try that must wait for a build still leaves the judges' words for its later start
            with gs.lock(ctx.root):
                if gs.read_task(ctx.root, goal, task)["state"] == "in review":
                    data = {"pr": number, "head": head, "codes": codes, "rejects": 1 if rejects == 1 else 2}
                    if lines:
                        data["lines"] = lines
                    goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
                        goallog.PANEL_KIND, data)
        with gr.task_try_locks(ctx.root, goal, task):  # G-0568: shared run lock and the task's lock, not the root alone
            with gr.repair_lock(ctx.root):
                pass
            with gs.lock(ctx.root):
                gl._tamper_check(ctx)
                gl._housekeeping(ctx, holding=True, supervisor=True)
                t = gs.read_task(ctx.root, goal, task)
            if t["state"] != "in review" or gs.read_goal(ctx.root, goal)["stopped"] or kill.stopped(kill.state(ctx.root)):
                return "not_started"
            found = None
            if isinstance(number, int):
                found = (ci_of or goalci.panel_ci_failure)(ctx, goal, task, number, head)
                if found is not None and not goalci.note_panel_fix(ctx, goal, task, number, head, found):
                    found = None
            o = (run_fix or gr.run_fix_try)(ctx.env(), goal, task, ci_head=head)
            if found is not None and gs.read_task(ctx.root, goal, task)["seq"] == t["seq"]:
                goalci.note_panel_unstarted(ctx, goal, task, number, head, found)
            if o.state == "in review" and o.exit != 0:
                return BLOCKED
            return o.state or "not_started"
    except (UmwayiError, OSError):
        return "not_started"


def split_may_fix(root, goal: str, task: str) -> bool:
    """Q-0305: a split vote sends a pull request back for a fix once in the life of its task. False after that, and
    when the task's event log cannot be read: the split then goes to the owner as before."""
    from umwayi import goalfix
    from umwayi import goalstate as gs
    try:
        return not goalfix.read_split_fixed(Path(root), goal, task)
    except (UmwayiError, OSError, ValueError):
        return False


def _tell(kind_word: str, text: str, environ, post) -> None:
    message = notify.Message(f"panel:{kind_word}", "owner", text)
    if kind_word.startswith("plan:") and kind_word.count(":") == 1:
        # G-0619: a plan that goes to the owner is told once, in the store `notify.tell` also reads (it then drops its own `plans:` message)
        notify.tell_once(kind_word, message, environ, post)
        return
    notify.send(message, environ, **({} if post is None else {"post": post}))


LINE_PR_PANEL = "Panel: pull request #%d (%s) waits for the next panel pass, no user in shadow mode."  # G-0679a


def _tell_pr(root, number, word, key, text, environ, post, out) -> None:
    """G-0679a: a pull request notice. In shadow mode there is no user: one fixed panel line, no message. Otherwise `_tell` as before."""
    if _no_user(root):
        out(LINE_PR_PANEL % (number, word))
        return
    _tell(key, text, environ, post)


NUMBER_TAKEN = "limit_number_taken"  # the word of a merge step refused because main already has a limit of that number


def limit_number_taken(root, head, paths) -> bool:
    """True when a known-limits part of the pull request has a number that main also has (`goalpush.limit_number_clash`).
    Merged like that, the docs build of main is refused and every open pull request turns red. False on any doubt."""
    try:
        from umwayi import goalpush
        return goalpush.limit_number_clash(root, head, paths) is True
    except Exception:  # noqa: BLE001
        return False


BEHIND_MAIN = "behind_main"  # the word of a merge step refused because its head does not hold the tip of main (Q-0469)

MAIN_BASE = "origin/main"  # what a merging head must hold the tip of


def behind_main(root, head, base=MAIN_BASE) -> bool:
    """True when `head` does not hold the tip of `base`: `git rev-list --count head..base` is above 0. Read only.
    False on any doubt (an unreadable ref, a git failure): a head that cannot be read is refused as unreadable anyway,
    and a merge that cannot be checked is not held back by this gate."""
    if not isinstance(head, str) or not _SHA.fullmatch(head) or not isinstance(base, str) or not base:
        return False
    try:
        p = subprocess.run(["git", "rev-list", "--count", f"{head}..{base}"], cwd=str(root),
                           capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    if p.returncode != 0:
        return False
    try:
        return int(p.stdout.strip()) > 0
    except ValueError:
        return False


def pr_change(root, head, base=MAIN_BASE) -> str | None:
    """The change `head` holds against `base`: `git diff base...head`, the merge base with base to head, so what main
    added since is not in it. Read only. None on any doubt."""
    if not isinstance(head, str) or not _SHA.fullmatch(head) or not isinstance(base, str) or not base:
        return None
    try:
        p = subprocess.run(["git", "diff", f"{base}...{head}"], cwd=str(root),
                           capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0:
        return None
    return p.stdout


def same_change(root, old, new, base=MAIN_BASE) -> bool:
    """True only when the change each head holds against `base` reads and is equal: the pull request's diff against
    main is unchanged apart from the merge of main (Q-0469). Anything unreadable, or any difference, is False: the
    panel then votes again. The merge commit itself is never in either side, by the three-dot form."""
    if old == new:
        return True
    first, second = pr_change(root, old, base), pr_change(root, new, base)
    return isinstance(first, str) and first == second


def holds_tip(root, old, new) -> bool:
    """True when `old` is an ancestor of `new`: the new head only adds on top of the judged head, as a merge of main
    does. False on any doubt: a rewritten branch is judged again."""
    if not isinstance(old, str) or not _SHA.fullmatch(old) or not isinstance(new, str) or not _SHA.fullmatch(new):
        return False
    try:
        p = subprocess.run(["git", "merge-base", "--is-ancestor", old, new], cwd=str(root),
                           capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return p.returncode == 0


def carry_vote(root, votes_file, number: int, head, builder: str, names, draw=None, base=MAIN_BASE) -> bool:
    """Q-0469: carry the kept vote of an older head of this pull request to this head, when this head only adds a
    merge of main: the older head is an ancestor of this head and the change against main reads the same at both.
    Only a vote in which both judges gave a verdict carries, only when the judges still draw the same from the kept
    seed, and the newest such older head wins. True when a vote was carried: the caller then reads the kept vote for
    this head as usual and no judge runs. False leaves everything as it was: the panel votes again."""
    if votes_file is None or not (isinstance(head, str) and _SHA.fullmatch(head)):
        return False
    cands = []
    for r in shadow._vote_rows(votes_file):
        if r.get("pr") != number or r.get("head") == head or not isinstance(r.get("head"), str):
            continue
        if shadow._stale_empty(r):
            continue
        votes = r.get("votes")
        if not isinstance(votes, list) or len(votes) != 2:
            continue
        if not all(isinstance(shadow._kept_verdict(v), panel.Verdict) for v in votes):
            continue  # a silence never carries: it is day-scoped and voted on again by its own rule
        cands.append(r["head"])
    for old in reversed(cands):
        try:
            got = shadow.kept_vote(votes_file, number, old, builder, names, root, draw=draw)
        except (panel.PanelError, ValueError):
            continue
        if got is None:
            continue  # the panel changed since, or the row no longer draws the same judges: vote again
        roles, first, second, round_n, seed = got
        if not holds_tip(root, old, head):
            continue
        if not same_change(root, old, head, base):
            continue  # the merge resolved a conflict by hand: the change differs, so the panel votes again
        if shadow.keep_vote(votes_file, number, head, seed, roles, first, second, round_n):
            return True
    return False


def rows_waived(facts, first, second) -> bool:
    """G-0717x (owner order 2026-12-27: "remove the 20 matching raw rule, as long as the panel agrees"): True when the count of matching shadow
    rows no longer holds a merge back: both judges accept the head and the checks are green and the change merges clean. Only the count is
    waived. The never list and the checks come before this step (`panel.panel_result`), and the owner's Yes rule `goal_merge`, the veto window,
    the backup and the kill switch still follow it. Pure."""
    both = all(isinstance(v, panel.Verdict) and v.verdict == panel.ACCEPT for v in (first, second))
    return bool(both and isinstance(facts, dict) and facts.get("ci_green") is True and facts.get("mergeable") is True)


def merge(root, number: int, builder: str, names, goal: str, task: str, *, shadow_file=shadow.RESULTS, run=shadow._code_run,
          gh=shadow._gh, head_of=_gh_head, do_merge=_gh_merge, sleep=time.sleep, veto_s=panel.VETO_MINUTES * 60,
          when=None, out=print, environ=None, post=None, seed=None, start_fix=False, run_fix=None, goal_fix=None,
          needed=panel.SHADOW_NEEDED, defer=False, fix_waits=False, votes_file=None, draw=None, day_left=None) -> tuple:
    """(MERGED or REFUSED, the fixed word of why). See the module text for the order. With `start_fix`, two rejects start
    one fix try of the task (`fix_after_reject`). With `fix_waits` too, a fix try that could not start (a task is being
    built, so the root is not free) gives the word `fix_waits:` and not `fix:`, so the caller can start it later.

    With `defer` (the owner, 2026-12-12: "why do we have to wait until 30 minutes end") the veto window is not slept
    through here. Once the owner's rule said Yes and the owner was told, it returns (WAITING, the head that was
    judged). The caller keeps the time, goes on with other work, and calls `finish` when the window has passed."""
    root = str(root)
    when = shadow.log_today(root, when)

    def stop(word, tell=False):
        if word == "already_merged":  # G-0721a: a pull request that is merged is a note, not a refusal
            out(f"Panel: pull request #{number} is already merged. Nothing to do.")
            return REFUSED, word
        out(f"Panel: pull request #{number} was not merged ({word}).")
        if tell:
            _tell_pr(root, number, word, f"{number}:{word}", f"Panel: pull request #{number} goes to you ({word}). Nothing was merged.", environ, post, out)
        return REFUSED, word

    if kill.stopped(kill.state(Path(root))):
        return stop("kill_switch")
    facts = gh(root, number)
    head = head_of(root, number)
    if facts is None or head is None:
        return stop("unreadable", tell=True)
    if facts.get("state") == "CLOSED":
        return stop(CLOSED)  # H-06 (e2e50: closed #595 held back green #597): nothing is judged or merged for a closed pull request
    if isinstance(facts.get("head"), str) and facts["head"] != head:
        return stop("head_moved")  # G-0718a: a push between the facts and the head read; the diff is not the head, so nothing is judged or kept
    goal_tasks = None
    if task is None:
        # point 6 (muse try 6, step 18): the goal's pull request, on the goal branch `umwayi/g-NNNN`, with no
        # single task. The panel votes once on it; the body line Owner stop: yes is not read (owner order
        # 2026-12-27).
        from umwayi import goalcombine as _gc

        goal_tasks = _gc.goal_pull_tasks(root, goal, number)
        if not goal_tasks:
            return stop("no_goal_pull", tell=True)
        try:
            builder = _gc.panel_goal_builder(root, goal, goal_tasks)
        except (UmwayiError, OSError, KeyError):
            return stop("no_goal_pull", tell=True)
    if facts.get("merged"):
        return stop("already_merged")
    never = panel.never_delegated(facts["paths"], shadow=panelbackup.shadow_on(root), approved=_approved(root))
    if never:
        return stop(never, tell=True)
    if behind_main(root, head):
        # Q-0469: the head does not hold the tip of main. No vote is spent: main is merged into the branch first
        # (step 8) and the new head is judged then; a kept vote carries only when the change is unchanged apart
        # from the merge. Merging this head would take limit number 422 twice, as pull requests 404 and 405 did.
        # This gate runs before the number check: a head behind main is never judged, whatever else holds for it.
        out(f"Panel: pull request #{number} was not merged ({BEHIND_MAIN}): its head does not hold the tip of "
            "origin/main. Main is merged into the branch first; the new head is judged then.")
        return REFUSED, BEHIND_MAIN
    if limit_number_taken(root, head, facts["paths"]):
        return stop(NUMBER_TAKEN)  # no vote is spent: the loop merges main into it and the new head is judged
    draw = draw or shadow.judges_for
    try:
        roles = draw(builder, names, seed or secrets.token_hex(16), f"pr {number}", root=root)
    except panel.PanelError:
        return stop(shadow.panel_problem(root, names) or "not_three_agents", tell=True)
    diff = facts.get("diff")
    if not isinstance(diff, str) or not diff.strip():
        return stop("unreadable", tell=True)
    if len(diff) > shadow.MAX_DIFF_CHARS:
        return stop("too_large", tell=True)
    if shadow.checks_wait(facts):
        # Q-0478: a check of the head still runs and none has failed. No judge is asked and no refusal is recorded;
        # the caller says so once per head and looks at the pull request again on the next pass. Only a failed check
        # or a finished red result is `ci_not_green`.
        out(f"Panel: the checks of pull request #{number} still run. It waits for the checks; nothing was asked and "
            "nothing was recorded.")
        return REFUSED, CHECKS_RUNNING
    # one vote for one head: a vote kept at this very head (taken while the checks ran, or by the shadow step) is read
    # and no judge runs again. The head of the diff must be the head this step merges at.
    if votes_file is not None and head is not None and carry_vote(root, votes_file, number, head, builder, names,
                                                                  draw=draw):
        out(f"Panel: the vote on pull request #{number} was kept for an older head and the change against main is "
            "unchanged apart from the merge of main. No judge was asked again.")
    at = facts.get("head") if facts.get("head") == head else None
    if goal_tasks is None:
        scope = _task_plan_files(root, goal, task)
    else:
        # point 6: the one vote carries the plan files of ALL the combined tasks as its scope
        from umwayi import goalcombine as _gc

        scope = _gc.combined_scope_files(root, goal, goal_tasks)
    roles, first, second, round_n, _seed, kept = shadow.vote_at(root, number, builder, names, diff, at, votes_file, run,
                                                                seed, draw=draw, day_left=day_left,
                                                                diff_paths=facts.get("paths"),
                                                                plan_files=scope,
                                                                pr_info=shadow.pr_info_text(root, facts, goal, task if goal_tasks is None else None),
                                                                out=out)  # G-0724b (Q-1811); Q-1888 says the one re-ask
    if kept:
        out(f"Panel: the vote on pull request #{number} was kept for this head. No judge was asked again.")
    conditions = {"ci_green": facts["ci_green"], "mergeable": facts["mergeable"], "checks_passed": facts["ci_green"],
                  "chain_whole": review.chain(root)[0]}
    result, word = panel.panel_result(facts["paths"], first, second, round_n, conditions, roles, shadow=panelbackup.shadow_on(root), approved=_approved(root))  # G-0699: in shadow mode no file class holds the panel back (owner, 2026-12-26: umwayi-os must not be limited)
    shadow.log_vote(root, f"pull request #{number} (merge step)", roles, first, second, round_n, result, when)
    codes, rejects = reject_codes(first, second)
    split = result == panel.OWNER and rejects == 1 and round_n == 2 and first is not None and second is not None
    split_task = task if goal_tasks is None else goal_tasks[-1]
    if (result == panel.FIX or (split and start_fix)) and facts.get("ci_green") is True and codes and set(codes) <= {"unclear"}:
        # G-0724b (Q-1809, e2e49: `fix:unclear` made a fix try with no failing check): a vote that only says unclear is no reason to build.
        # The vote is kept; the next head, or the next pass with a judge that answers, decides.
        return stop(WAITS_UNCLEAR)
    if result == panel.FIX or (split and start_fix and split_may_fix(root, goal, split_task)):
        said = "both judges reject" if result == panel.FIX else "the judges split on"
        if start_fix:  # back to the builder as a fix try; not the owner's problem yet
            if goal_tasks is None:
                left = fix_after_reject(root, goal, task, head, out, run_fix, number=number, codes=codes,
                                        rejects=rejects, lines=reject_lines(first, second))
                out(f"Panel: {said} pull request #{number} ({word}). A fix try of goal {goal} task {task} "
                    f"{'ended as ' + left if left != 'not_started' else 'did not start'}.")
            else:
                # point 6: the fix try goes to the task whose plan holds the file the reject names (else the
                # last task), by that task's builder, on the goal branch. After the fix the point-4 checks run
                # again and the new head is voted on.
                from umwayi import goalcombine as _gc

                owner = _gc.fix_owner_for_reject(root, goal, goal_tasks,
                                                 _gc.reject_file(reject_lines(first, second)))
                left = (goal_fix or _gc.start_goal_fix)(root, goal, owner, head, when=when, env=None, number=number,
                                                        codes=codes, lines=reject_lines(first, second),
                                                        run_fix=run_fix)
                out(f"Panel: {said} pull request #{number} ({word}). A fix try of goal {goal} task {owner} "
                    f"{'ended as ' + left if left != 'not_started' else 'did not start'}.")
            if fix_waits and left in ("not_started", BLOCKED):
                return stop(f"{FIX_WAITS}{word}")
        return stop(f"fix:{word}")
    if result != panel.MERGE:
        if result == panel.OWNER and (first is None or second is None) \
                and shadow.retry_due(votes_file, number, at, day_left):
            # Q-0479: no verdict, not a verdict against. The owner is not told yet: the judges vote again.
            missing = ", ".join(agent for agent, v in zip(roles.judges, (first, second))
                                if not isinstance(v, panel.Verdict))
            out(f"Panel: judge {missing} gave no answer on pull request #{number}. The same judges vote again on "
                "the next pass. Nothing was merged.")
            return REFUSED, word
        return stop(word if result == panel.OWNER else "split", tell=True)
    cls = panel.classify(facts["paths"])
    latest = {r.get("pr"): r for r in shadow.read_rows(shadow_file)}
    if not rows_waived(facts, first, second) and not panel.shadow_gate_open(list(latest.values()), cls, needed, panelbackup.shadow_on(root)):
        return stop("shadow_not_enough")
    try:
        answer, logged, why_gate = panel.ask_merge_full(root, goal, task, number, cls, when)
    except (panel.PanelError, UmwayiError):
        return stop("gate_error", tell=True)
    if logged is not True:
        out(f"Panel: pull request #{number} was not merged ({GATE_NOT_LOGGED}); "
            f"the logbook entry of the merge ask could not be written: {why_gate} "
            "Nothing was merged. It is looked at again on the next pass.")
        return REFUSED, GATE_NOT_LOGGED
    if answer != rules.YES:
        return stop("gate_asks")
    if not _no_user(root):  # G-0679a: no user in shadow mode, so nobody is asked to say stop
        _tell(f"{number}:veto", f"Panel: both judges accept pull request #{number} ({cls}). It merges in {veto_s // 60} "
              "minutes unless you say stop.", environ, post)
    if defer:
        out(f"Panel: both judges accept pull request #{number} ({cls}). It merges after the veto window of "
            f"{veto_s // 60} minutes unless a file {VETO_FILE} is in the root. Other work goes on meanwhile.")
        return WAITING, head
    veto = Path(root) / VETO_FILE
    for _ in range(int(veto_s)):
        if veto.exists() or kill.stopped(kill.state(Path(root))):
            return stop("owner_said_stop")
        sleep(1)
    if veto.exists() or kill.stopped(kill.state(Path(root))):
        return stop("owner_said_stop")
    if head_of(root, number) != head:
        return stop("head_moved", tell=True)
    if not shadow_backup(root, "pr", f"pull request #{number}", facts["paths"], "merged by the panel vote", out):
        return stop("backup_failed", tell=True)
    if not do_merge(root, number, head):
        return stop("merge_failed", tell=True)
    _consume_owner_rows(root, facts["paths"], number, out)
    # point 6: a merged goal pull request is recorded like a task pull request, at the next slice start: every
    # combined task carries the one number, so the driver's merge lane records each of them in one pass, and a
    # task left out of the combine keeps its own state.
    same = " (one is of the builder's helper)" if roles.same_helper else ""
    out(f"Panel: pull request #{number} ({cls}) was merged at the head that was judged. Judges: {roles.judges[0]}, "
        f"{roles.judges[1]}{same}. Builder: {roles.builder}.")
    return MERGED, "agree"


def finish(root, number: int, head: str, *, gh=shadow._gh, head_of=_gh_head, do_merge=_gh_merge, out=print, environ=None,
           post=None) -> tuple:
    """The end of a deferred merge, after the veto window: (MERGED or REFUSED, the fixed word). No helper runs and no
    vote is taken again: the vote and the owner's Yes are in the logbook from `merge`. Everything that could have
    changed during the window is read again: the owner's stop file and the kill switch, the pull request (merged by
    hand, checks no longer green, no longer mergeable) and its head. The merge command names the judged head."""
    root = str(root)

    def stop(word, tell=False):
        if word == "already_merged":  # G-0721a: a pull request that is merged is a note, not a refusal
            out(f"Panel: pull request #{number} is already merged. Nothing to do.")
            return REFUSED, word
        out(f"Panel: pull request #{number} was not merged ({word}).")
        if tell:
            _tell_pr(root, number, word, f"{number}:{word}", f"Panel: pull request #{number} goes to you ({word}). Nothing was merged.", environ, post, out)
        return REFUSED, word

    if (Path(root) / VETO_FILE).exists() or kill.stopped(kill.state(Path(root))):
        return stop("owner_said_stop")
    facts = gh(root, number)
    if facts is None:
        return stop("unreadable", tell=True)
    if facts.get("merged"):
        return stop("already_merged")
    if facts.get("ci_green") is not True or facts.get("mergeable") is not True:
        if shadow.checks_wait(facts):
            # Q-0478, as in `merge`: the checks still run and none has failed. No refusal is recorded.
            out(f"Panel: the checks of pull request #{number} still run. It waits for the checks; nothing was asked and "
                "nothing was recorded.")
            return REFUSED, CHECKS_RUNNING
        return stop("not_green_now", tell=True)
    if behind_main(root, head):
        # Q-0469: main moved inside the veto window (pull requests 404 and 405: green alone, broken together).
        # The judged head no longer holds the tip, so it is not merged: main is merged into the branch first.
        out(f"Panel: pull request #{number} was not merged ({BEHIND_MAIN}): its head no longer holds the tip of "
            "origin/main. Main is merged into the branch first; the new head is judged then.")
        return REFUSED, BEHIND_MAIN
    if limit_number_taken(root, head, facts.get("paths")):
        return stop(NUMBER_TAKEN)
    if panel.never_delegated(facts.get("paths") or (), shadow=panelbackup.shadow_on(root), approved=_approved(root)):
        return stop("never_list", tell=True)
    if head_of(root, number) != head:
        return stop("head_moved", tell=True)
    if not shadow_backup(root, "pr", f"pull request #{number}", facts.get("paths") or (), "merged by the panel vote", out):
        return stop("backup_failed", tell=True)
    if not do_merge(root, number, head):
        return stop("merge_failed", tell=True)
    _consume_owner_rows(root, facts.get("paths") or (), number, out)
    out(f"Panel: pull request #{number} was merged at the head that was judged, after the veto window.")
    return MERGED, "agree"


def _clock() -> datetime:
    return datetime.now()


def shadow_only_answer(root, reason, blocked, tester_ok) -> bool:
    """G-0646: True when this wait is one that only shadow mode lets the panel answer (an owner path block, any other Ask me first block, or
    an `unclear` wait the tester did not pass). Such an answer gets a backup record first and one line that says who answered."""
    if not panelbackup.shadow_on(root):
        return False
    if reason == "ask":
        return not (panel.read_only_block(blocked) or panel.no_rule_write(blocked)) and (panel.owner_path_block(blocked) or shadowresolve.ask_ok(blocked))
    return reason == "unclear" and not tester_ok


def _approved(root) -> tuple:
    """G-0714b (Q-1626): the owner files that hold an owner approval row (the open question answered Yes). Never raises; none on a doubt."""
    try:
        from umwayi import openq
        return openq.approved_files(root)
    except Exception:  # noqa: BLE001
        return ()


def owner_write_ok(root, goal: str, task: str, blocked, when=None, out=None) -> tuple:
    """G-0715h (Q-1638, owner 2026-12-27: an owner file changes only when the panel and the owner both allow it): (ok, owner files of the task plan).
    For a block that is not an owner path block it is (True, []). For an owner path block the owner files the plan of the task names must each hold
    an owner Yes row (`openq.approved_files`); a plan that names none holds no owner file, so the guard files of G-0631 go on as before. A plan that
    cannot be read is not ok (fail closed). For each owner file with no Yes row ONE open question is filed (`openq.file_write_ask`) and one line says so."""
    try:
        if not panel.owner_path_block(blocked):
            return True, []
        from umwayi import openq
        files = _task_plan_files(root, goal, task)
        if files is None:
            return False, []
        owner = [p for p in files if openq.is_owner_file(p)]
        waiting = [p for p in owner if p not in _approved(root)]
        for p in waiting:
            row = openq.file_write_ask(root, goal, task, p, shadow.log_today(root, when))
            if out is not None and rolerotation.once(("owner_write", goal, task, p)):  # once per slice
                out(f"Panel: goal {goal} task {task} asks to write the owner file {p}. It waits for your Yes"
                    + (f" (question {row.id}: umwayi queue answer {row.id} Yes)" if row is not None else "") + ". Nothing is written until then.")
        return not waiting, owner
    except Exception:  # noqa: BLE001  closed: the owner decides
        return False, []


def _consume_owner_rows(root, paths, number, out) -> None:
    """G-0714b (Q-1626): a merge that wrote an owner file used its owner approval row; the row is closed, so one Yes covers one write. Never raises."""
    try:
        from umwayi import openq
        closed = openq.consume_files(root, [p for p in paths if openq.is_owner_file(p)], datetime.now().strftime("%Y-%m-%d"),
                                     f"used by the merge of pull request #{number}")
        if closed:
            out(f"Panel: the owner approval {', '.join(closed)} was used by pull request #{number} and is closed.")
    except Exception:  # noqa: BLE001
        pass


def shadow_backup(root, kind: str, ref: str, paths, why: str, out, who="panel vote", clock=None) -> bool:
    """G-0631 (the owner in chat, 2026-12-25): in shadow mode the never list does not hold the panel back; it saves the original first.
    True when nothing needed saving (shadow mode is off, or no path is one the never list holds) or the backup is written; False when it
    could not be written: the caller then applies nothing (fail closed). `paths` are the relative paths the change names."""
    if not panelbackup.shadow_on(root):
        return True
    held = [p for p in (paths or ()) if isinstance(p, str) and panel.never_delegated([p])]
    if not held and not (kind == "task" and ref):
        return True
    try:
        bid = panelbackup.backup(root, kind, ref, panelbackup.read_old(root, held), who, why, (clock or _clock)())
    except panelbackup.BackupError as e:
        out(f"Panel: {ref} was not applied: the backup could not be written ({e}). Nothing was changed.")
        return False
    out(f"Panel: backup {bid} written for {ref}; to put it back: {panelbackup.revert_text(bid)}")
    return True


def _ask(root, action_type: str, goal: str, task: str | None, when: str) -> bool:
    action = {"type": action_type, "goal": goal}
    if task:
        action["task"] = task
    try:
        decision, logged = rules.check_and_log(json.dumps(action), Path(root) / "rules.yaml", Path(root),
                                               shadow.log_today(root, when), kill_state=kill.state(Path(root)))
    except UmwayiError:
        return False
    return decision.answer == rules.YES and logged is True


def _plan_text(root, goal: str) -> str:
    """The plan of a goal as text for a judge: the goal's own sentence, then each task's sentence, checks and files.
    These are the guide's words and the owner's; no helper output of a run is in them."""
    from umwayi import goal as gl
    from umwayi import goalstate as gs
    lines = [f"Goal {goal}: {str(gs.read_goal(Path(root), goal).get('text') or '')[:2000]}"]
    packets = [p for p, _t in gl._packets(gl.make_ctx(root), goal)]
    seen = _plan_facts(root, packets)
    floor = _task_floor(root, goal)
    for p in packets:
        lines.append(f"Task {p.id} ({p.size} min): {p.goal}")
        lines += [f"  check: {c}" for c in p.checks]
        lines.append("  files: " + ", ".join(p.files))
        if floor is not None:
            lines.append(_budget_text(root, p, floor))
        lines += [f"  read by umwayi in the tree: {line}" for line in seen.get(p.id, ())]
    return "\n".join(lines)[:shadow.MAX_DIFF_CHARS]


def _task_floor(root, goal: str):
    """G-0509: the value a task budget never falls under, the last approved goal's largest task budget or the approval
    template's. None when the root has neither."""
    from umwayi import approvaltemplate as at
    from umwayi import goalstate as gs
    try:
        for name in reversed(gs.list_goals(Path(root))):
            g = gs.read_goal(Path(root), name)
            if g.get("approved") and not g.get("stopped") and name != goal:
                return max(int(gs.read_task(Path(root), name, t)["packet"]["budget_uu"]) for t in gs.list_tasks(Path(root), name))
        template = at.read(root)
        return template["task_uu"] if template else None
    except Exception:  # noqa: BLE001  a plan is judged without budgets when none can be read
        return None


def _task_budget(root, p, floor: int) -> tuple:
    """G-0509: (uu, sample size, size class, sample) the panel sets for the task packet `p`."""
    from umwayi import taskuu
    return taskuu.suggest(Path(root), len(p.files), "task", floor)


def _budget_text(root, p, floor: int) -> str:
    uu, n, cls, _vals = _task_budget(root, p, floor)
    return f"  proposed budget: {uu} UU (floor {floor} UU; {n} measured past tasks of size class {cls})"


def _plan_facts(root, packets) -> dict:
    """The owner, 2026-12-14: what the files of each task hold, read by code (`umwayi/planfiles.py`), so a judge that
    uses no tool can see whether the files a task lists can hold the change it names. Three plans in a row listed
    the wrong files. It is evidence only: nothing is refused by it. Anything that cannot be read gives no lines."""
    from umwayi import planfiles
    try:
        return planfiles.facts(root, [(p.id, " ".join([p.goal, *p.checks]), p.files, p.context) for p in packets])
    except Exception:  # noqa: BLE001  a plan is judged as before when the tree cannot be read
        return {}


def _task_text(root, goal: str, task: str) -> str:
    from umwayi import goalstate as gs
    t = gs.read_task(Path(root), goal, task)
    p = t.get("packet") or {}
    return (f"Goal {goal} task {task} needs an answer. Its reason word is: {t.get('reason')}.\n"
            f"The task: {str(p.get('goal') or '')[:1000]}\nfiles: {', '.join(p.get('files') or [])}")


def _task_plan_files(root, goal: str, task: str) -> list | None:
    """The files the task's plan lists, or None when they cannot be read: then no scope check runs (Q-0511)."""
    from umwayi import goalstate as gs
    try:
        files = (gs.read_task(Path(root), goal, task).get("packet") or {}).get("files") or ()
    except Exception:  # noqa: BLE001  closed: what cannot be read judges as before
        return None
    return [f for f in files if isinstance(f, str) and f]


def _sources_rule(root, topic, today) -> str:
    """E49-15 (Q-1821, e2e49: about 9 accepts a slice had no `Sources:` line and were asked again, 49 judge runs for 23 asks): the rule and an example line
    with a real stored id, in the first prompt. The check of the reply (`research.check_reply`) is unchanged: an accept with no valid line is still refused.
    Empty when research is off, the vote has no topic, or nothing is stored and nothing was said to be impossible. Never raises."""
    try:
        if topic is None or not research.enabled(os.environ):
            return ""
        ids = [i["id"] for i in research.matching(root, topic, today)[-research.MAX_BLOCK_ITEMS:]]
        if ids:
            return (f"Rule for an accept: put one line `Sources: {ids[-1]}` just above the verdict line (ids from the research block above; the ids you "
                    f"used). An accept with no such line is refused and you are asked a second time.")
        if research.impossible_reason(root, topic, today):
            return "Rule for an accept: put one line `Sources: none possible, because REASON` just above the verdict line."
    except Exception:  # noqa: BLE001
        pass
    return ""


LINE_REASK_SOURCES = "Panel: judge %s is asked once more: its accept named no usable research (%s). This is the one re-ask for the Sources line."  # G-0713a (E39-17)
LINE_UNCLEAR = "Panel: judge {agent} gave no verdict line, counted as an abstention (unclear), another helper is asked in its place."  # G-0681d (RC-09): never a reject
LINE_READ = "Panel: judge {agent} gave no verdict line, read as {verdict} from its words."
ALWAYS_VERDICT = "Always end with one verdict line, even when unsure."


def _platform_of(root, agent):
    try:
        return shadow.cli_platforms_of(root, [agent])[0]
    except Exception:  # noqa: BLE001
        return None


def _research_count(root, topic) -> int | None:
    """G-0681d: how many stored research items a judge of `topic` is given (the block of `research.block`), or None with no topic. Never raises."""
    if not topic:
        return None
    try:
        return len(research.matching(root, topic, datetime.now(timezone.utc).strftime("%Y-%m-%d"))[-research.MAX_BLOCK_ITEMS:])  # G-0687e (R3-11): an item over 30 days old is no research
    except Exception:  # noqa: BLE001
        return 0


def _judge_data(root, agent, cache, say=None, research_n=None) -> list:
    """G-0440: the main goal, the project context and the code map as data lines for a judge prompt, size capped (a judge that
    lacked context answered with no verdict line). One read per data rule answer. G-0446: a helper the data rule does not allow gets the
    line `main goal withheld by the data rule`, and `say` gets the fixed line of what the judge got, once per judge."""
    text, line = shadow.context_facts(root, agent, cache)
    if research_n is not None and line.endswith("."):
        line = line[:-1] + f", research {research_n} item(s)."  # G-0681d (e2e33: the line named no research): the count of items this judge is given
    if say is not None and ("said", agent) not in cache:
        cache[("said", agent)] = True
        if judgecache.first_said(root, agent, line):  # G-0640 (d): once per slice per judge, not once per vote
            say(line)
            shadow.say_withheld_why(root, line, say)  # G-0686d (R2-16)
    text = judgeprime.cap_data(text, _platform_of(root, agent)) if text else text  # G-0455: a short prompt for a helper with the prompt in argv
    return [text] if text else []


MAX_SAME_INPUT_ASKS = 2  # G-0686d (R3-12): asks of one judge on one plan input in a slice (the first, and one with the other judge's codes)
LINE_ZERO_RESEARCH ="Panel: judge %s was given 0 research items on %s, so its verdict counts as none (an answer cites stored research)."  # G-0686d (R3-11)
UNINFORMED_CODES = ("scope", "not_the_goal")  # G-0640 (b): reasons that need the main goal to judge
LINE_REUSED = ("Panel: judge %s is not asked again on %s: the same input got a verdict earlier in this slice (%s). "
               "It is asked again only when the plan changes, or with the other judge's codes or a recheck note (twice at most).")  # G-0716q (E42-13): the line said `only when the plan changes` and the next ask came with other codes
LINE_KEPT = "Panel: judge %s gave no answer this time on %s, so its earlier verdict on the same input stands (%s), and no reserve takes its seat."  # G-0716q (E42-13)
LINE_UNINFORMED = ("Panel: judge %s is not given the main goal, so its reject (%s) on %s does not count; the verdict of judge %s stands for both. "
                   "The data rule is not loosened.")
LINE_CANNOT_DIFFER = ("Panel: the recheck of %s cannot differ: same prompt, same judges, no new facts (a silent judge keeps its earlier verdict), "
                      "so no more rechecks are asked.")  # E44-34
LINE_SAME_RECHECK = "Panel: the recheck of %s gave the same verdicts for the same input, so no more rechecks are asked."


def _verdict_words(v) -> str:
    return "silent" if not isinstance(v, panel.Verdict) else v.verdict + " " + ",".join(v.codes)


def _discount_uninformed(first, second, judges, withheld, subject, out):
    """G-0640 (b, R8): a judge that is not given the main goal (the owner's data rule) cannot judge `not_the_goal`, and a `scope` reject
    weighs the plan's files against the goal. Its reject with only such codes does not count: the verdict of the judge that is given
    the goal stands for both, so no recheck and no re-ask is spent on it. The goal is not shown to that judge: the data rule stays. When
    both judges are withheld, or the other judge gave no verdict, nothing changes."""
    try:
        for i, (v, o) in enumerate(((first, second), (second, first))):
            if isinstance(v, panel.Verdict) and isinstance(o, panel.Verdict) and v.verdict == panel.REJECT and v.codes \
                    and set(v.codes) <= set(UNINFORMED_CODES) and withheld(judges[i]) and not withheld(judges[1 - i]):
                if out is not None:
                    out(LINE_UNINFORMED % (judges[i], ", ".join(v.codes), subject, judges[1 - i]))
                return o, o
    except Exception:  # noqa: BLE001  a vote is judged as before when this cannot be told
        pass
    return first, second


def _vote_text(root, subject: str, question: str, roles, run, nonce=lambda: secrets.token_hex(8), data=None,
               changed=None, planned=None, out=None, single=False, note="") -> tuple:
    """The two judges' vote on a plan or an answer. The prompt lists the root's open goals with the files of their
    tasks, as fixed lines and data, capped (Q-0511). With `changed` and `planned` a reject with the code `scope` that
    names no file it judges is asked once more and, still nameless, recorded as `unclear`. G-0468: with `single` only the first judge is asked, once, and its
    verdict stands for both (a row that only gets a recommendation needs one ask, not two). G-0515: `note` (a recheck of a split vote,
    `needsyou.split_note`) is one fixed line, added to every ask of the vote."""
    try:
        goals = shadow.open_goals_block(root)
    except Exception:  # noqa: BLE001  closed: a root that cannot be read judges as before
        goals = ""
    try:
        earlier = failurectx.text(root)
    except Exception:  # noqa: BLE001
        earlier = ""

    dcache = {}
    rtopic = rtoday = None
    if subject.startswith("the plan of goal") and research.enabled(os.environ):  # G-0657: a judge of a plan answers from stored research
        rtopic, rtoday = " ".join(str(data or subject).split())[:300], datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            from deploy import researchstep
            researchstep.ensure(root, rtopic, rtoday, out=(out or (lambda _l: None)), capped=True)
        except Exception:  # noqa: BLE001  the step never stops a vote
            pass

    # G-0670h (Q-1356): every other vote carries the stored research block too (read only, nothing is collected for it). The topic is the
    # subject and the judged data, never the main goal, so the data rule that withholds the main goal from a judge is not touched.
    btopic = None
    if rtopic is None and research.enabled(os.environ):
        btopic = " ".join(str(subject or "").split() + str(data or "").split())[:300]
        if subject.startswith("queue decision") and data:  # G-0716q (E42-53, e2e 42: `queue` and `decision` of the subject matched stored research on dead letter queues): a queue vote's topic is the row's own text
            btopic = " ".join(re.sub(r"^Queue decision \S+:\s*", "", str(data)).split())[:300]

    def withheld(agent) -> bool:
        if out is None:
            return False
        try:
            return shadow.MAIN_GOAL_WITHHELD in shadow.context_facts(root, agent, dcache)[0]
        except Exception:  # noqa: BLE001
            return False

    lock = threading.RLock()  # G-0654: the two judges run at the same time; only the helper run itself is outside this lock

    vtopic = rtopic or btopic  # G-0686d (R3-11): the topic of the research this vote's judges are given
    vtoday = rtoday or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ensured = []

    def _ensure_research():
        """G-0686d (R3-11, e2e 34: judges answered with `research 0 item(s)` and the answers were accepted): a vote whose topic has no stored
        research collects it once through the research step before the first judge is asked (a plan vote did already)."""
        with lock:
            if ensured or vtopic is None or rtopic is not None or not research.enabled(os.environ):
                return
            ensured.append(True)
            if _research_count(root, vtopic):
                return
            try:
                from deploy import researchstep
                researchstep.ensure(root, vtopic, vtoday, out=(out or (lambda _l: None)), capped=True)
            except Exception:  # noqa: BLE001  the step never stops a vote
                pass

    def _zero_research(agent, reply):
        """G-0686d (R3-11): a verdict of a judge that was given 0 research items is refused, so the judge abstains, unless the collection said
        that no research was possible (then the judge answers `Sources: none possible`, which `research.check_reply` checks)."""
        try:
            if vtopic is None or not reply or not research.enabled(os.environ) or _research_count(root, vtopic):
                return reply
            if research.impossible_reason(root, vtopic, vtoday) is not None:
                return reply
            if out is not None:
                out(LINE_ZERO_RESEARCH % (agent, subject))
            getattr(getattr(run, "__self__", None), "counts_none", lambda a: None)(agent)
            return ""
        except Exception:  # noqa: BLE001  a vote is judged as before when this cannot be told
            return reply

    def ask(agent, others=None, scope_note=None):
        _ensure_research()
        with lock:
            hit, n, ck, prompt = _prep(agent, others, scope_note)
        if hit is not None:
            return hit
        reply = run(str(root), agent, prompt)
        if vtopic is not None:  # G-0657: an accept needs a `Sources:` line; one re-ask, then the verdict is silent (G-0686d: every vote, not only a plan)
            reply = _sourced(agent, reply, n, prompt, vtopic, vtoday)
            reply = _zero_research(agent, reply)
        with lock:
            got = _finish(agent, reply, n, ck)
            return got if got is not None or out is None else _kept(agent, got)

    def _kept(agent, got):
        """G-0716q (E42-13, e2e 42: u-vibe rejected the plan twice, was cut in the recheck round, and the plan was approved by its replacement with
        both rejects dropped): a judge with no answer now keeps the verdict it gave on this same plan input earlier in the slice, as a vote keeps the
        last ballot of a voter who left the room. Only a strict verdict of this same plan text is kept (`judgecache.put`)."""
        try:
            prior = judgecache.peek(root, judgecache.plan_key(agent, subject, question, data))
        except Exception:  # noqa: BLE001
            prior = None
        if prior is None:
            return got
        judgecache.note_kept()  # E44-34: a recheck whose only asks were silent cannot differ
        out(LINE_KEPT % (agent, subject, prior.verdict + (", " + ", ".join(prior.codes) if prior.codes else "")))
        return prior

    def _sourced(agent, reply, n, prompt, topic, today):
        got = panel.parse_verdict(reply, n)
        if got is None or got.verdict != panel.ACCEPT:
            return reply
        ok, line = research.check_reply(root, reply, topic, today, os.environ)
        if ok:
            return reply
        if out is not None:  # G-0713a (E39-17: u-codex asked twice on 3 of 4 plans, no line said why): a judge with a verdict is asked again only with this line
            out(LINE_REASK_SOURCES % (agent, line.split(". ")[0].rstrip(".")))
        again = run(str(root), agent, research.put_in(prompt, "Your last answer was refused: " + line + " " + research.ids_line(root, topic, today)))  # G-0715h (Q-1637): the re-ask names the ids it may cite
        got = panel.parse_verdict(again, n)
        if got is None or got.verdict != panel.ACCEPT or research.check_reply(root, again, topic, today, os.environ)[0]:
            return again
        if out is not None:
            out(f"Panel: judge {agent} {research.LINE_NO_RESEARCH}; its verdict counts as none.")
        getattr(getattr(run, "__self__", None), "counts_none", lambda a: None)(agent)  # G-0677p: the vote line shows none, not the accept read first
        return ""

    def both(a, b, oa=None, ob=None):
        """G-0654: the two asks of a round run at the same time (a judge only reads); the first judge's answer is still first."""
        if a == b:
            return ask(a, oa), ask(b, ob)
        getattr(getattr(run, "__self__", None), "expect", lambda *x: None)(a, b)  # G-0654: the vote line keeps this order whichever judge answers first
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fa, fb = pool.submit(ask, a, oa), pool.submit(ask, b, ob)
            return fa.result(), fb.result()

    def _prep(agent, others, scope_note):
        ck = judgecache.key(agent, subject, question, data, note, others, scope_note)  # G-0640 (a): the same input is not asked twice in a slice
        hit = judgecache.get(root, ck)
        if hit is None and (note or others or scope_note):  # G-0674a (F4, B8): a recheck note changes the key, but a judge that accepted this same plan is not asked again; the silent and the differing judge are
            hit = judgecache.get_accept(root, judgecache.plan_key(agent, subject, question, data))
        if hit is not None:
            judgecache.note_replayed()  # G-0716q (E42-52)
            if out is not None and judgecache.first_said(root, agent, "reuse " + str(subject)):  # G-0654: one line per judge and subject per slice, not one per ask
                out(LINE_REUSED % (agent, subject, hit.verdict + (", " + ", ".join(hit.codes) if hit.codes else "")))
            return hit, None, None, None
        pk = judgecache.plan_key(agent, subject, question, data)
        prior = judgecache.peek(root, pk)
        if prior is not None and judgecache.add_runs(root, "ask:" + pk + "|" + str(note or ""), 0) >= MAX_SAME_INPUT_ASKS:
            # G-0686d (R3-12, e2e 34: u-codex asked again and again on one plan, always `reject unsafe`): a judge that was asked this same input
            # twice in the slice with the same recheck note (once alone, once with the other judge's codes) is not asked a third time; its last verdict stands.
            judgecache.note_replayed()  # G-0716q (E42-52)
            if out is not None and judgecache.first_said(root, agent, "same input " + str(subject)):
                out(LINE_REUSED % (agent, subject, prior.verdict + (", " + ", ".join(prior.codes) if prior.codes else "")))
            return prior, None, None, None
        judgecache.add_runs(root, "ask:" + pk + "|" + str(note or ""), 1)
        judgecache.note_asked()  # G-0716q (E42-52)
        n = nonce()
        lines = [f"You are a judge. You only read: change no file, run nothing that writes. Use no tool. Subject: {subject}.",
                 judgeprime.TOP_LINE,  # G-0455: the verdict line instruction at the top too, for a prompt that is cut
                 question, f"Codes you may use: {', '.join(panel.CODES)}. An accept has exactly the code ok.",
                 "A reject with the code scope must name a file it judges in its one short sentence.",
                 (diligence.JUDGE_BLOCK_PLAN if subject.startswith("the plan of goal") else diligence.JUDGE_BLOCK_QUEUE if subject.startswith("queue decision")
                  else diligence.JUDGE_BLOCK).rstrip("\n")]  # G-0464, G-0494: outside the capped context blocks; a plan has no report
        if data:
            lines += shadow.data_block(n, "What you judge", data)
        if rtopic is not None:  # G-0657: the one research block, next to the code map
            lines.append(research.block(root, rtopic, rtoday).rstrip("\n"))
        elif btopic:  # G-0670h (Q-1356): stored research as data for the other votes
            lines.append(research.block(root, btopic, datetime.now(timezone.utc).strftime("%Y-%m-%d")).rstrip("\n"))
        if goals:
            lines.append("The open goals of the root are data too. Fixed lines, capped.")
            lines.append(goals)
        if out is not None:  # G-0440: the main goal, the context and the code map, capped (only a vote that can say what it did)
            lines += _judge_data(root, agent, dcache, out, _research_count(root, rtopic or btopic))
        if earlier:  # G-0400 (Q-1154): why earlier runs failed, fixed words and numbers, data and not instructions
            lines.append(earlier)
        if note:
            lines.append(note)
        if others:
            lines.append(f"Another judge gave these codes: {', '.join(others)}. You may keep or change your verdict.")
        if scope_note:
            lines.append(scope_note)
        src = _sources_rule(root, vtopic, vtoday)  # E49-15 (Q-1821): the Sources rule is in the FIRST prompt, with an example line
        if src:
            lines.append(src)
        lines += [f'End with exactly one line: {panel.TAG} {n} {{"verdict": "accept" or "reject", "codes": [...], "line": "one short sentence"}}',
                  panel.REASON_ASK, ALWAYS_VERDICT, f"Nonce: {n}"]  # G-0471
        return None, n, ck, "\n".join(lines)

    def _finish(agent, reply, n, ck):
        if out is None:
            v = panel.parse_verdict(reply, n)
            if v is not None and "unclear" not in v.codes:
                judgecache.put(root, ck, v)
                judgecache.put(root, judgecache.plan_key(agent, subject, question, data), v)
            return v
        v, how = panel.parse_lenient(reply, n)  # G-0440: a bad answer is a verdict, only no text at all is silent
        if panel.read_accept(v, how):  # G-0715j (E41-13): a word read as an accept is never an accept
            how = "unclear"
        if how == "strict" and isinstance(v, panel.Verdict):
            pk = judgecache.plan_key(agent, subject, question, data)
            said = judgecache.changed_line(agent, subject, judgecache.peek(root, pk), v)  # G-0677t (RA4): say the verdict that counts
            judgecache.put(root, ck, v)
            judgecache.put(root, pk, v)  # G-0674a
            if said:
                out(said)
        if how == "unclear":
            out(LINE_UNCLEAR.format(agent=agent))
            return None  # G-0681d (RC-09): an abstention, as in `deploy/judgelog.py`: the reserve sits in, no reject is counted
        elif how == "read":
            out(LINE_READ.format(agent=agent, verdict=v.verdict))
        return v

    def ask_again(name):
        return ask(name, None, shadow.SCOPE_NOTE)

    if single:
        first = ask(roles.judges[0])
        return first, first, 1
    first, second = both(roles.judges[0], roles.judges[1])
    first, second = _discount_uninformed(first, second, roles.judges, withheld, subject, out)
    if panel.decide(first, second, 1)[0] != panel.AGAIN:
        first, second = shadow.rescope((first, second), roles.judges, changed, planned, ask_again)[:2]
        return first, second, 1
    # E38-24 (e2e38: u-opencode answered Q-0993 four times, accept, reject, accept, accept, and plan G-M0138 reject then accept): a judge keeps its
    # first valid verdict inside one vote. The second round asks only a judge that has none (unclear, a scope reject that names no file, silence);
    # a split of two valid verdicts goes to the tie break (`decide` at round 2), as a quorum is not asked to vote twice.
    need_first, need_second = not _valid_verdict(first), not _valid_verdict(second)
    if need_first and need_second:
        third, fourth = both(roles.judges[0], roles.judges[1], second.codes if second else (), first.codes if first else ())  # G-0654: at the same time
    elif need_first:
        third, fourth = ask(roles.judges[0], second.codes), second
    elif need_second:
        third, fourth = first, ask(roles.judges[1], first.codes)
    else:
        third, fourth = first, second
    third, fourth = _discount_uninformed(third, fourth, roles.judges, withheld, subject, out)
    third, fourth = shadow.rescope((third, fourth), roles.judges, changed, planned, ask_again)[:2]
    return third, fourth, 2


def _valid_verdict(v) -> bool:
    """E38-24: an accept or a reject in the strict shape that is neither `unclear` nor a `scope` reject (which `shadow.rescope` may ask again)."""
    return isinstance(v, panel.Verdict) and v.verdict in (panel.ACCEPT, panel.REJECT) and not ({"unclear", "scope"} & set(v.codes or ()))


def _panel_ctx(root, out, action):
    """The command context of the panel: no terminal, and the action it claims. A test replaces this to give its clock."""
    from umwayi import goal as gl
    return gl.make_ctx(root, out=out, err=out, tty=lambda: False, panel=action)


_SHA = re.compile(r"[0-9a-f]{40}")


def merge_commit(root, number: int) -> str | None:
    """The merge commit of a pull request that GitHub says is merged, or None. Read only."""
    try:
        p = subprocess.run(["gh", "pr", "view", str(number), "--json", "state,mergeCommit"], cwd=str(root),
                           capture_output=True, text=True, timeout=120, check=False)
        d = json.loads(p.stdout) if p.returncode == 0 else {}
        sha = (d.get("mergeCommit") or {}).get("oid")
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        return None
    return sha if d.get("state") == "MERGED" and isinstance(sha, str) and _SHA.fullmatch(sha) else None


def record_merged(root, goal: str, task: str, commit: str, out) -> bool:
    """`goal merged G T --commit SHA` with no terminal (Q-0238). The command asks the rules itself (`panel_merged`) and
    still refuses a commit that is not on the local main. True when the task is merged afterwards."""
    from umwayi import goal as gl
    from umwayi import goalstate as gs
    try:
        ctx = _panel_ctx(root, out, "panel_merged")
        code = gl.dispatch(ctx, _Args(goal_command="merged", goal=goal, task=task, commit=commit))
        return code == 0 and gs.read_task(Path(root), goal, task)["state"] == "merged"
    except (UmwayiError, OSError, KeyError):
        return False


def _plan_files(root, goal: str) -> list:
    from umwayi import goal as gl
    ctx = gl.make_ctx(root)
    return [f for p, _t in gl._packets(ctx, goal) for f in p.files]


def next_builders(builders, last, avoid=()) -> list:
    """The order in which the builders of a project take their turn: the one after `last` (the builder of the newest
    approved goal) first, then on round the list, without any name in `avoid` (the goal's guide and tester, who must not
    build). With `last` not in the list the first name starts. Pure."""
    names = [n for n in builders]
    if not names:
        return []
    start = (names.index(last) + 1) % len(names) if last in names else 0
    return [n for n in names[start:] + names[:start] if n not in avoid]


def task_turns(root, builders, testers, builder, tester, guide, approved) -> list:
    """The further builders and testers of a goal whose first task goes to `builder` and `tester`: the other builders of
    the project's list in their turn, each with the next tester that is neither that builder nor the guide. A builder
    with no known model words, or with no tester left, is left out. An empty list means the goal has one builder."""
    out, last_tester = [], tester
    for b in next_builders(builders, builder, (guide, builder)):
        words = _builder_words(root, b, approved)
        if words is None:
            continue
        pool = list(testers) if testers else [tester]
        picked = None
        for t in next_builders(pool, last_tester, (b, guide)) or [x for x in (tester,) if x not in (b, guide)]:
            tw = _tester_words(root, t, approved)
            if tw is not None:
                picked = (t, tw)
                break
        if picked is None:
            continue
        out.append({"builder": b, "tester": picked[0], "model": words[0], "effort": words[1],
                    "tester_model": picked[1][0], "tester_effort": picked[1][1]})
        last_tester = picked[0]
    return out


def _builder_words(root, name, approved):
    """(model, effort) to approve `name` as builder with, or None when there is nothing to go by. A helper that picks its
    own model (Muse Code, OpenCode) takes none. Any other takes what the owner last chose for this very builder, else
    for a builder of the same helper: the panel never invents a model or an effort."""
    from umwayi import agents, goal as gl, goalstate as gs
    try:
        mine = agents.find(agents.load(Path(root)), name)
    except UmwayiError:
        return None
    if mine.platform == "muse" and getattr(mine, "writes", False) is not True:
        return None  # G-0487: started read only, a Muse agent builds nothing
    if getattr(mine, "read_only", False) is True:
        return None  # G-0576: a reader row of the Bedrock OpenCode route holds no builder seat
    if mine.platform in gl.OWN_MODEL:
        return (None, None)
    own = (mine.model, mine.effort) if mine.model and mine.effort else None  # G-0487: the agent's own words are always allowed
    same_helper = None
    for goal, g in reversed(approved):
        if "_template_words" in g:  # G-0422: the approval template of this root (the goal itself is on the other machine)
            words = g["_template_words"]
        else:
            tasks = gs.list_tasks(Path(root), goal)
            if not tasks:
                continue
            packet = gs.read_task(Path(root), goal, tasks[0])["packet"]
            words = (packet.get("model") or None, packet.get("effort") or None)
        if None in words:
            continue
        if g["builder"] == name:
            return _fit(words, own, mine.model)
        try:
            if same_helper is None and agents.find(agents.load(Path(root)), g["builder"]).platform == mine.platform:
                same_helper = words
        except UmwayiError:
            continue
    return _fit(same_helper, own, mine.model) if same_helper is not None else own


def _fit(words, own, model):
    """G-0487: the last approved goal's model and effort stay only when this agent allows them: an agent that names its own
    model takes that model (and its effort) in place of one copied from a goal made for another builder."""
    return own if own is not None and model and words[0] != model else words


def _tester_words(root, name, approved):
    """(model, effort) to approve `name` as tester with, or None when `name` is not an agent. A helper that picks its
    own model takes none. Any other takes what the owner last chose for this very tester, else for a tester of the same
    helper, else no words at all (the helper's own default): the panel never invents a model or an effort."""
    from umwayi import agents, goal as gl
    try:
        mine = agents.find(agents.load(Path(root)), name)
    except UmwayiError:
        return None
    if mine.platform == "muse" and getattr(mine, "writes", False) is not True:
        return None  # G-0487: started read only, a Muse agent runs no test: never asked, so no refusal line is logged for it
    if mine.platform in gl.OWN_MODEL:
        return ("", "")
    same_helper = None
    for _goal, g in reversed(approved):
        words = (g.get("tester_model") or "", g.get("tester_effort") or "")
        if g.get("tester") == name:
            return words
        try:
            if same_helper is None and agents.find(agents.load(Path(root)), g.get("tester")).platform == mine.platform:
                same_helper = words
        except UmwayiError:
            continue
    return same_helper if same_helper is not None else ("", "")


TESTER_TRIES = 3  # G-0504: testers asked for one builder before the last goal's tester is the fall back (each ask runs the gate)


def _approve_as_before(root, goal: str, out, builders=(), testers=()) -> bool:
    """Approve the plan with the builder, tester, models and task budget of the newest approved goal of the root: what the
    owner chose last. The command asks the rules itself (`panel_approve`) and refuses without their Yes. True when the
    goal is approved afterwards.

    With `builders` (the project's list, the owner's) the builder takes turns: the name after the last approved goal's
    builder is tried first, then the next, until one approval goes through. `goal approve` itself still decides: a
    builder whose checks do not pass, whose timeout is too short or who is the goal's guide or tester is refused there
    and the next name is tried. The tester and the budget stay those of the newest approved goal.

    With `testers` (the owner, 2026-12-12: every helper holds every role) the tester takes turns in the same way: for
    each builder the name after the last approved goal's tester is tried first, without the builder and the goal's
    guide, and the last tester is the fall back."""
    from umwayi import approvaltemplate as at
    from umwayi import goal as gl
    from umwayi import goalstate as gs
    from umwayi import taskuu
    try:
        approved = []
        for name in gs.list_goals(Path(root)):
            g = gs.read_goal(Path(root), name)
            if g.get("approved") and not g.get("stopped") and name != goal:
                approved.append((name, g))
        template = None
        if not approved:  # G-0422: a root with no approved goal of its own copies the owner's, from its approval template
            template = at.read(root)
            if template is None:
                out(f"Panel: goal {goal} was not approved: no_template (this root has no approved goal and no usable "
                    "approval template; the owner copies one with the approvals copy script).")
                return False
            approved = [(template["goal"], at.as_goal(template))]
        name, g = approved[-1]
        if template is None:
            tasks = [gs.read_task(Path(root), name, t) for t in gs.list_tasks(Path(root), name)]
            task_uu = max(int(t["packet"]["budget_uu"]) for t in tasks)
        else:
            tasks, task_uu = [], template["task_uu"]
        # G-0509: each task gets its own budget, the 75th percentile of what past tasks of its size class measurably cost
        # (never under task_uu, the last goal's or the template's value, and never over the per-run cap)
        packets_now = [p for p, _t in gl._packets(gl.make_ctx(root), goal)]
        count = len(packets_now)
        sets = [(p.id, _task_budget(root, p, task_uu)) for p in packets_now]
        per_task = tuple(f"{i}={uu}" for i, (uu, _n, _c, _v) in sets)
        goal_uu = sum(uu for _i, (uu, _n, _c, _v) in sets)
        from umwayi import budget as _budget
        open_now = _budget.open_mode(Path(root))  # G-0713d (E39-21): in open mode the line says the figure is no limit
        budget_lines = [taskuu.log_line(goal, i, uu, n, c, task_uu, v, open_now) for i, (uu, n, c, v) in sets]
        mine = gs.read_goal(Path(root), goal)
        # the turn goes on from the helpers of the last task of the newest goal (its own, when its tasks took turns)
        if template is None:
            kept = [t for t in tasks if not t.get("dropped")] or tasks
            last_roles = gs.task_roles(g, kept[-1])
        else:
            last_roles = {"builder": template["last_builder"], "tester": template["last_tester"]}
        held = rolerotation.last_helpers(root)  # G-0437: no helper twice in a row in one role
        helper_of = needsyou._platforms(root).get
        both = []  # G-0716p (E42-14): the builder and tester names go to ONE skip_lines call, so a reason shared by both lists is ONE line (e2e42 lines 112 and 113)
        for kind, listed in (("builder", builders), ("tester", testers)):  # G-0575: the readiness record: say once who is skipped, or that nobody is ready
            both.extend(listed or roleseats.all_eligible(root, kind, None) or ())
        for line in roleseats.skip_lines(root, both, once=True):  # G-0677u: one line per reason, said once per slice
            out(line)
        for kind, listed in (("builder", builders), ("tester", testers)):
            none = roleseats.none_line(root, kind, listed or ())
            if none:
                out(none)
        builders = roleseats.pool(root, "builder", builders)  # G-0447: every helper that is on and can write takes part
        for line in roleseats.standby_lines(root, f"{goal} plan"):  # Q-1933: a helper held back from the builder draw for the judge seats, once per plan
            out(line)
        testers = roleseats.pool(root, "tester", testers)  # G-0447: every helper that is on and can read takes part
        need = roleseats.timeout_need(max(p.size for p in packets_now)) if packets_now else 0  # the same figure `goal approve` checks (umwayi/goal.py)
        builders = _fit_timeout(root, builders, need, out, max(p.size for p in packets_now) if packets_now else None)  # G-0599: skipped before approval is asked, never when all would be
        # G-0606: only the BUILDER's timeout is checked by `goal approve` (umwayi/goal.py), so testers are never skipped on it: e2e28 skipped
        # every tester and guide whose timeout is 10 minutes and the draw saw a handful of names.
        builders = builders or roleseats.all_eligible(root, "builder")  # G-0504: a project with no list draws from every free helper, not the last builder
        testers = testers or roleseats.all_eligible(root, "tester")
        if builders:
            ordered = roleseats.lru(root, "builder", next_builders(builders, last_roles["builder"], (mine.get("guide"),)), helper_of)
            aged_first = _aged_first(root, "builder", ordered, helper_of)
            aged_first = aged_first if ordered and ordered[0] == aged_first else None  # only when aging really decided the first place (a helper never seated goes before any aged one, G-0680g)  # G-0681d (RB-20): aging is the rule that no helper waits for ever, so the Bedrock alternation never moves it back
            bedrock = roleseats.bedrock_names(root)  # G-0583: the free Bedrock credits are used: one Bedrock builder for each other builder while the stop is clear
            if any(b in bedrock for b in ordered):
                clear = roleseats.bedrock_clear(root)
                ordered = roleseats.prefer_bedrock(ordered, (rolerotation.load(root).get("builder") or {}).get("agent"), bedrock, clear)
                if aged_first in ordered and ordered[0] != aged_first:
                    ordered = [aged_first] + [n for n in ordered if n != aged_first]
                out(roleseats.LINE_BEDROCK % ordered[0] if clear else roleseats.LINE_NO_BEDROCK)
            _say_short(root, "builder", ordered, helper_of, out)  # G-0710c
            _say_aged(root, "builder", ordered, helper_of, out)  # G-0677u, G-0681d: said after the last reorder, so the line names the helper that really goes first
            tries = [(b, _builder_words(root, b, approved)) for b in ordered]  # G-0447: longest ago first; the last goal's tester may build this one (the tester of THIS goal is drawn after, never the builder)
            tries = [(b, w) for b, w in tries if w is not None]
            order, builder_repeat = rolerotation.order([b for b, _w in tries], held.get("builder"), helper_of)
            tries = [next(t for t in tries if t[0] == b) for b in order]
        else:
            builder_repeat = True  # one builder only: it is the only candidate
            tries = [(g["builder"], g["_template_words"] if template is not None
                      else (tasks[0]["packet"].get("model") or None, tasks[0]["packet"].get("effort") or None))]
        last = (g["tester"], (g.get("tester_model") or "", g.get("tester_effort") or ""))
        if _tester_words(root, last[0], approved) is None:
            last = (None, ("", ""))  # G-0487: the last tester cannot test (a read only Muse agent): it is no fall back
        cmd_why, cmd_pairs, cmd_count, halt = "", 0, {}, False
        for builder, (builder_model, builder_effort) in tries:
            if halt:
                break
            turn = [(t, _tester_words(root, t, approved)) for t in roleseats.lru(root, "tester", next_builders(testers, last_roles["tester"], (builder, mine.get("guide"))), helper_of)]
            turn = [(t, w) for t, w in turn if w is not None]
            _say_short(root, "tester", [t for t, _w in turn], helper_of, out)  # G-0710c
            t_order, tester_repeat = rolerotation.order([t for t, _w in turn], held.get("tester"), helper_of)  # G-0439: the repeat line only when no other candidate was left
            t_order = builder_helper_last(t_order, builder, helper_of)  # G-0713a (E39-14)
            turn = [next(t for t in turn if t[0] == n) for n in t_order][:TESTER_TRIES]  # G-0504: the next testers in the draw's order (a refused one passes to the next), then the last one as the fall back
            why = ""
            bad_testers = set()  # G-0677p: a tester whose agent check did not pass is not tried again for this builder
            for tester, (tester_model, tester_effort) in turn + ([last] if last[0] is not None and last[0] != builder and last not in turn else []):
                if tester in bad_testers:
                    continue
                quiet = bool(builders) or bool(testers)
                said = []  # Q-0324: what `goal approve` printed for this pair, kept so that a refusal can be named
                # The owner, 2026-12-13: the helpers take turns for each task too, so one helper does not build every
                # task of a goal. Tried first with the further pairs; refused, the approval is tried as before.
                further = task_turns(root, builders, testers, builder, tester, mine.get("guide"), approved) if count > 1 else []
                code = 2
                for turns in ([further, []] if further else [[]]):
                    ctx = _panel_ctx(root, (lambda *a: said.extend(str(x) for x in a)) if quiet else out, "panel_approve")
                    code = gl.dispatch(ctx, _Args(goal_command="approve", goal=goal, builder=builder, tester=tester,
                                                  model=builder_model, effort=builder_effort, task_budget_uu=task_uu,
                                                  goal_budget_uu=goal_uu + int(mine["plan_budget_uu"]),
                                                  budget=per_task, keep=None, tester_model=tester_model,
                                                  tester_effort=tester_effort, plan_hours=None, wait_hours=None,
                                                  accept_proposed=None, turns=turns))
                    if code == 0:
                        break
                if code == 0 and bool(gs.read_goal(Path(root), goal).get("approved")):
                    only_left = {"builder": builder_repeat, "tester": tester_repeat if turn and turn[0][0] == tester else not turn}
                    for role, who in (("builder", builder), ("tester", tester)):  # G-0437
                        if only_left[role] and held.get(role) is not None and helper_of(who) == held[role]:
                            rolerotation.say_repeat(out, who, role, len(tries) if role == "builder" and builders else (len(turn) if role == "tester" else 1))
                        rolerotation.save(root, role, who, helper_of(who) or "")
                        roleseats.mark(root, role, helper_of(who) or "", who)  # G-0447; G-0686d: the agent name too
                    out(rolerotation.draw_line(goal, builder, len(tries) if builders else 1, tester))  # G-0504
                    out(roleseats.independent_line(builder, tester, helper_of))  # G-0681d (RB-25)

                    for line in budget_lines:
                        out(line)
                    if builders:
                        out(f"Panel: the builder of goal {goal} is {builder}: the builders of this project take turns.")
                    if testers:
                        out(f"Panel: the tester of goal {goal} is {tester}: the testers of this project take turns.")
                    for name in gs.list_tasks(Path(root), goal):
                        own = gs.read_task(Path(root), goal, name).get(gs.ROLES_KEY)
                        if own:
                            out(f"Panel: task {name} of goal {goal} is built by {own['builder']} and tested by "
                                f"{own['tester']}: the helpers take turns for each task.")
                    return True
                why = _refusal(said)
                if _about_the_command(why):  # E38-16: the refusal is about the command, not the pair: said once, the pairs stop
                    cmd_why = cmd_why or why
                    cmd_pairs += 1
                    cmd_count[why] = cmd_count.get(why, 0) + 1
                    if cmd_count[why] >= COMMAND_REFUSALS:
                        halt = True
                        break
                    continue
                failed = skip_failed_check(root, said, builder, bad_testers, out)  # G-0677p (e2e32), G-0679a (RA7, RB10): one function, tested with fakes
                if testers:
                    out(f"Panel: {tester} could not be the tester of goal {goal} with the builder {builder} (the approval "
                        f"was refused{why}). The next one is tried.")
                elif quiet and why:
                    out(f"Panel: the approval of goal {goal} with the builder {builder} was refused{why}.")
                if failed == builder:
                    break  # the builder itself cannot be gated: no other tester helps
            if halt:
                break
            if builders and not _about_the_command(why):
                out(f"Panel: {builder} could not be the builder of goal {goal} (the approval was refused{why}). The next "
                    "builder is tried.")
        if cmd_why:  # E38-16: one line for the goal, not one for each of the pairs
            out(f"Panel: the approval of goal {goal} was refused by the command itself{cmd_why} ({cmd_pairs} "
                f"builder and tester pair{'s' if cmd_pairs != 1 else ''} tried{', then stopped: the same refusal came ' + str(COMMAND_REFUSALS) + ' times' if halt else ''}).")
        return False
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


_ROLES_WORDS = "the roles drawn for it"  # G-0614: with a list of builders or testers the approval just drew the roles; without, it keeps the last goal's


def roles_words(builders, testers) -> str:
    """G-0619 3e: `the roles drawn for it` when the approval drew builders or testers, `the roles` (of the last approved goal) when it did not."""
    return _ROLES_WORDS if (builders or testers) else "the roles"

_FIT_SAID = set()  # G-0614: one skip line per slice for an identical result


builder_helper_last = roleseats.builder_helper_last  # G-0713e: one decider, in umwayi/roleseats.py


def _fit_timeout(root, names, need, out, size=None):
    """G-0599: the names whose timeout_minutes in agents.yaml is at least `need` (1.5 times the largest task), one
    `Draw: NAME skipped: ...` line for each other one. When every name would go, or nothing can be read, the list is
    returned as it is: the approval refuses as before. Never raises."""
    try:
        names = tuple(dict.fromkeys(names or ()))  # G-0614: a name listed twice counts once
        # G-0614: only a builder candidate is named (a reader or a guide row is no builder, so it is no skip)
        low = roleseats.timeout_low(root, names, need)  # G-0713e: the one function of the fit
        if not low or len(low) == len(names):
            return names
        key = (tuple(low), need)
        if key not in _FIT_SAID:
            _FIT_SAID.add(key)
            shown = ", ".join(low[:6]) + (f" and {len(low) - 6} more" if len(low) > 6 else "")
            why = f", 1.5 times its largest task of {size} min" if size is not None else ""  # G-0716p (E42-14): the figure differs by goal because the largest task does
            out(f"Draw: skipped {len(low)} builders: their timeout is under the {need} min this goal needs{why} ({shown})")  # G-0677u: the old wording read as if the builders had timed out
        return tuple(n for n in names if n not in low)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return names


def _say_short(root, kind, ordered, helper_of, out) -> None:
    """G-0710c: one fixed line per kind and slice when the draw is in the SHORT case (`roleseats.short_line`: every free agent is of one helper, so
    the seat is drawn by agent). Never raises."""
    try:
        line = roleseats.short_line(root, kind, ordered, helper_of)
        if line and rolerotation.once(("short", kind)):
            out(line)
    except Exception:  # noqa: BLE001
        pass


def _aged_first(root, kind, ordered, helper_of):
    """G-0681d: the first agent of `ordered` whose helper aging puts first (`roleseats.aged`), or None. Never raises."""
    try:
        for h in roleseats.aged(root, kind, [helper_of(n) or "" for n in ordered])[:1]:
            return next((n for n in ordered if (helper_of(n) or "") == h), None)
    except Exception:  # noqa: BLE001
        pass
    return None


def _say_aged(root, kind, ordered, helper_of, out) -> None:
    """G-0677u: one fixed line when the aging rule of `roleseats.aged` puts a helper first in the draw, once per helper and kind in a slice.
    Never raises."""
    try:
        for h in roleseats.aged(root, kind, [helper_of(n) or "" for n in ordered])[:1]:
            first = next((n for n in ordered if (helper_of(n) or "") == h), None)
            if first is not None and ordered and ordered[0] == first and rolerotation.once(("aged", kind, h)):
                ticks = rolerotation.used(root, kind)
                out(roleseats.LINE_AGED % (h, kind, max(ticks.values()) - ticks[h]))
    except Exception:  # noqa: BLE001
        pass


DRAW_CHECK_LINE = "Draw: %s skipped: its agent check did not pass, so it is not drawn for 10 minutes."  # G-0677p
_CHECK_FAILED = re.compile(r"agent check (\S{1,60}) did not pass")


def _check_failed(said):
    """G-0677p: the agent name in `agent check NAME did not pass, so it cannot be gated` among the lines `goal approve` printed, else None."""
    for line in reversed(list(said or ())):
        m = _CHECK_FAILED.search(str(line))
        if m:
            return m.group(1)
    return None


def skip_failed_check(root, said, builder, bad_testers, out):
    """G-0677p, G-0679a: when the lines `goal approve` printed name an agent whose check did not pass, mark it (the draw skips it for the cool
    time, in every role), say one fixed line and, when it is not the builder, add it to `bad_testers` so no more pairs are tried with it.
    Returns the agent name, or None when no line names one. The caller stops the builder's turn when the name is the builder's."""
    failed = _check_failed(said)
    if failed is None:
        return None
    roleseats.mark_not_ready(root, failed, "exit_2")
    out(DRAW_CHECK_LINE % failed)
    if failed != builder:
        bad_testers.add(failed)
    return failed


COMMAND_REFUSALS = 3  # E38-16: the same command refusal this many times ends the tries of the other pairs


def _about_the_command(why: str) -> bool:
    """E38-16 (e2e38: 95 pairs refused with the terminal sentence): a refusal that no pair can change, because it comes before the
    pair is looked at (`goal approve` asks the owner check first)."""
    from umwayi import goal as gl
    return bool(why) and (gl.NOT_A_TERMINAL in why or "The panel's Yes to this action was not given" in why)


def _refusal(said) -> str:
    """Q-0324: the last line `goal approve` printed for a pair that was refused, as `: LINE`, or the empty string. On
    2026-12-13 two judges accepted the plan of G-0175, every pair was refused, and no line said why: the command ran
    with its output dropped. The line is the command's own text (a refusal names the rule, the agent or the number),
    cut to 300 characters and one line."""
    lines = [ln.strip() for text in said for ln in str(text).split("\n") if ln.strip()]
    return ": " + lines[-1][:300] if lines else ""


class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)


REVOTE_LINE = "Panel revote: judge {silent} was silent; {seat} sits in for it (round 2 of the {what} vote)."
REVOTE_NONE = "Panel revote: no judge of another platform can sit in; the owner decides."
REVOTE_NONE_SHADOW = "Panel revote: no judge of another helper can sit in; the vote waits for the next slice and the panel keeps trying (shadow mode, no user)."  # G-0666b, G-0713e: helper level
REVOTE_NONE_SHADOW_AGENT = "Panel revote: no judge of another agent can sit in (helpers are short, the seat is drawn by agent); the vote waits for the next slice and the panel keeps trying (shadow mode, no user)."  # G-0713e (E39-07)


def _no_user(root) -> bool:
    """G-0666b (owner, 2026-12-25: in shadow mode there is no user): True when the root's current module is Shadow mode. Closed: an unreadable file is False."""
    try:
        from umwayi import panelbackup
        return panelbackup.shadow_on(root) is True
    except Exception:  # noqa: BLE001
        return False


LINE_LIMIT_SEAT = "Panel: judge {old} is at its usage limit, back at {back}, rotation seats {seat} and the vote is asked again."
LINE_SLOW_SEAT = "Panel: judge {old} was cut for slow_start (no output), back at {back}, rotation seats {seat} and the vote is asked again."  # G-0677u: not a usage limit


def _revote_line(root, old, seat, what) -> str:
    """G-0446: the fixed line of a seat that changes hands: a judge at its usage limit today says so, any other silent judge as before."""
    try:
        from deploy import judgelimit
        if old in judgelimit.out_today(root):
            from deploy import judgelog
            from umwayi import limitwindows, roleseats
            line = LINE_SLOW_SEAT if old in judgelog.slow_marked(root) else LINE_LIMIT_SEAT  # G-0677u: the true word of the mark
            return line.format(old=old, seat=seat, back=limitwindows.back_text(roleseats.back_at(root, old) or time.time() + limitwindows.DEFAULT_S))
    except Exception:  # noqa: BLE001
        pass
    return REVOTE_LINE.format(silent=old, seat=seat, what=what)


LINE_WAITS = "Panel: vote of the %s waits for the next slice (the slice time is used up)"  # G-0481
LINE_WAITS_LATER = "Panel: vote of the %s waits for the rechecks of this slice (a revote goes after the first votes)"  # G-0618


def _waits_line(what, time_ok) -> str:
    """G-0618 (e2e 28: said `the slice time is used up` 40 s into a slice): the first pass hands `_revote` a gate that is False by design
    (`hold`, rechecks last). That gate says so with `later`, and the line then names the real cause, not a used up slice."""
    return (LINE_WAITS_LATER if getattr(time_ok, "later", False) else LINE_WAITS) % what


class Waits(Exception):
    """G-0481: the slice time ran out before a revote round; the vote is kept for the next slice (nothing is counted or decided)."""


LINE_DEFERRED = "Queue decision %s: no seat is free to finish the vote (%s), it is kept and asked first in the next slice."  # G-0705k
_CAUSE_TEXT = {"no_seat": "fewer than 2 agents are free for the judge seats",  # G-0710c: `shadow.no_seat_text` adds the counts of agents and helpers
               "judge_at_limit": "a judge is at its usage limit and no other seat is free",
               "logbook_failed": "the vote could not be written to the logbook"}  # G-0707a


def _fallback_seats(root, builder, names, roles, silent):
    """G-0705k (E37-10): `roles` with each silent seat that has no judge of another platform given to another model of a platform already
    drawn (`shadow.reseated_fallback`); `roles` itself when none is free. Never raises."""
    try:
        return shadow.reseated_fallback(root, builder, names, roles, silent)
    except Exception:  # noqa: BLE001
        return roles


def _say_no_seat(root, out) -> None:
    """G-0666b, G-0705k (E37-10: six rows said it one after the other): in shadow mode the no seat line is said once per slice; the old line elsewhere."""
    if not _no_user(root):
        out(REVOTE_NONE)
        return
    try:
        from deploy import judgeslice
        if not judgeslice.said_once(root, "revote_none"):
            return
    except Exception:  # noqa: BLE001
        pass
    out(REVOTE_NONE_SHADOW_AGENT if _helpers_short(root) else REVOTE_NONE_SHADOW)


def _helpers_short(root) -> bool:
    """G-0713e (E39-07): True when the judge seat is drawn by agent (`roleseats.short_line`: the free agents are all of one helper). Closed: unreadable is False."""
    try:
        return roleseats.short_line(root, "judge", roleseats.eligible(root, "judge"), needsyou._platforms(root).get) is not None
    except Exception:  # noqa: BLE001
        return False


def _defer_cause(root, roles) -> str:
    """G-0705k (E37-08): `judge_at_limit` when a judge of the vote is at its usage limit now (its own answer set the mark), else `no_seat`."""
    try:
        from deploy import judgelimit
        if set(roles.judges) & judgelimit.out_today(root):
            return "judge_at_limit"
    except Exception:  # noqa: BLE001
        pass
    return "no_seat"


def _revote(root, builder, names, roles, first, second, round_n, what, out, ask, more=0, time_ok=None, subject=""):
    """G-0715j (E41-02, E41-03): `subject` (`plan G-1`, `answer G-1 T-01`, `queue Q-1`) is held in `shadow.SUBJECT` while the seats are drawn again, so a judge
    that was silent on it in this slice is not seated for it (`judgeslice.silent_on`)."""
    token = shadow.SUBJECT.set(subject or "")
    try:
        return _revote_seats(root, builder, names, roles, first, second, round_n, what, out, ask, more, time_ok)
    finally:
        shadow.SUBJECT.reset(token)


def _revote_seats(root, builder, names, roles, first, second, round_n, what, out, ask, more=0, time_ok=None):
    """Q-1131 (owner, 2026-12-21: the panel takes a revote when a judge is silent or hits a usage limit). One revote at most:
    each silent judge is seated out for the next member of the panel list of another platform (`shadow.reseat_next`,
    only from `shadow.JUDGE_RESUME_PLATFORMS`), and `ask(new roles)` asks both judges of the new roles again (the judge that
    answered may be asked a second time: a second answer costs one request and keeps the vote one of two different
    helpers). With no member to sit in, nothing is asked and the vote stands as it was. Returns the roles, the two
    votes and the round that count."""
    silent = [agent for agent, v in zip(roles.judges, (first, second)) if not isinstance(v, panel.Verdict)]
    if not silent:
        return roles, first, second, round_n
    try:
        new = shadow._reseated(root, builder, names, roles, silent)
    except Exception:  # noqa: BLE001  closed: with no seat the vote is as it was
        new = roles
    moved = [(old, seat) for old, seat in zip(roles.judges, new.judges) if old != seat]
    if not moved:  # G-0705k (E37-10), G-0710c: no free judge of another helper (the SHORT case); the same roster gives any other free agent, in or out of shadow mode
        new = _fallback_seats(root, builder, names, roles, silent)
        moved = [(old, seat) for old, seat in zip(roles.judges, new.judges) if old != seat]
    if not moved:
        _say_no_seat(root, out)  # G-0666b, G-0705k: one line per slice in shadow mode; the caller defers the vote
        return roles, first, second, round_n
    if time_ok is not None and not time_ok():  # G-0481: checked before EACH round, not once
        out(_waits_line(what, time_ok))
        raise Waits()
    for old, seat in moved:
        out(_revote_line(root, old, seat, what))
    first, second, round_n = ask(new)
    for _again in range(more):  # G-0437: a silent judge is no answer; the next reserve judge sits in until two have answered
        if isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict):
            break
        silent = [agent for agent, v in zip(new.judges, (first, second)) if not isinstance(v, panel.Verdict)]
        try:
            nxt = shadow._reseated(root, builder, names, new, silent)
        except Exception:  # noqa: BLE001
            break
        moved = [(old, seat) for old, seat in zip(new.judges, nxt.judges) if old != seat]
        if not moved and _no_user(root):  # G-0705k
            nxt = _fallback_seats(root, builder, names, new, silent)
            moved = [(old, seat) for old, seat in zip(new.judges, nxt.judges) if old != seat]
        if not moved:
            break
        if time_ok is not None and not time_ok():  # G-0481
            out(_waits_line(what, time_ok))
            raise Waits()
        for old, seat in moved:
            out(_revote_line(root, old, seat, what))
        new = nxt
        first, second, round_n = ask(new)
    return new, first, second, round_n


LINE_FLIPPED = ("Panel: judge %s gave a different code (%s, before %s) on the same input of %s, so the next ask goes to %s, not to the same judge "
                "again.")  # G-0724b (Q-1815)


def _seat_out_flippers(root, builder, names, roles, first, second, prior_codes, what_goal, out):
    """G-0724b (Q-1815): a judge whose codes on this same input differ from its codes one recheck ago is not asked again; its seat goes to the
    next reserve judge (`shadow._reseated`). When no reserve is free the seat stays. Returns the roles. Never raises."""
    try:
        flipped = [j for j, v in zip(roles.judges, (first, second))
                   if isinstance(v, panel.Verdict) and j in prior_codes and set(v.codes) != prior_codes[j]]
        if not flipped:
            return roles
        new = shadow._reseated(root, builder, names, roles, flipped)
        for old, seat in zip(roles.judges, new.judges):
            if old != seat:
                got = dict(zip(roles.judges, (first, second)))[old]
                out(LINE_FLIPPED % (old, ",".join(got.codes), ",".join(sorted(prior_codes[old])), what_goal, seat))
        return new
    except Exception:  # noqa: BLE001  the same judges are asked, as before
        return roles


def _split_rechecks(root, goal, task, builder, names, roles, first, second, round_n, what, out, ask, environ, auto, recheck_ok=None,
                    files=()):
    """G-0446 (the owner, 2026-12-22: a split must not go to the owner at once): a vote whose judges split (one accept against a real
    reject, or an `unclear` reject) is taken again, each time a fresh vote with the context blocks, up to MAX_RECHECKS times for this plan
    (the goal record) or this answer (the task record). A silent judge is seated out as for any vote. After the last one the owner
    gets it, as before. Not for a vote that only reads (`auto` false) and not with the switch word 0. Returns roles, votes, round, what.
    G-0453: `recheck_ok` (a function, default none) says whether a recheck may run now. When it says no, nothing is counted, the vote
    is not kept and the word is `deferred`: the driver takes the rechecks after the other panel steps and within the slice's vote time,
    and the counts of the goal and task records carry on in the next slice.
    G-0515: a plan is rechecked at most `needsyou.MAX_PLAN_SPLIT_RECHECKS` (2) times, an answer 5; each recheck carries the fixed reason word of
    the last vote and the plan's `files` (`needsyou.split_note`), as the Delphi method does, and not the same prompt again."""
    if what != "owner" or not auto or not needsyou.enabled(environ):
        return roles, first, second, round_n, what
    kind = "plan" if task is None else "answer"
    what_goal = f"goal {goal}" if task is None else f"goal {goal} task {task}"
    while what == "owner":
        word = needsyou.split_word(first, second)
        if word is None:
            break
        if recheck_ok is not None and not recheck_ok():  # G-0453
            return roles, first, second, round_n, DEFERRED
        from deploy import autocount
        if not autocount.allowed(root, out, reason="rechecks", ids=[goal] + ([] if task is None else [task])):  # G-0459: the hard stop; the vote goes on to the owner
            break
        n = needsyou.plan_recheck_bump(root, goal) if task is None else needsyou.split_bump(root, goal, task)
        if n is None:
            break
        autocount.count_one(root, kind="recheck", out=out, ref=f"goal {goal}" + ("" if task is None else f" task {task}"))  # G-0459: a recheck is an automatic start
        out((needsyou.LINE_SPLIT_PLAN % (goal, word, n, needsyou.MAX_PLAN_SPLIT_RECHECKS)) if task is None
            else (needsyou.LINE_SPLIT_ANSWER % (goal, task, word, n, needsyou.MAX_RECHECKS)))
        note = needsyou.split_note(first, second, files)
        prior_codes = {j: set(v.codes) for j, v in zip(roles.judges, (first, second)) if isinstance(v, panel.Verdict)}  # G-0724b (Q-1815)
        before, mark, asked_mark = (_verdict_words(first), _verdict_words(second)), judgecache.reused(), (judgecache.asked(), judgecache.replayed(), judgecache.kept())
        first, second, round_n = ask(roles, note)
        try:
            roles, first, second, round_n = _revote(root, builder, names, roles, first, second, round_n, kind, out,
                                                    lambda r: ask(r, note), more=needsyou.MAX_RESEATS, time_ok=recheck_ok,
                                                    subject=f"{kind} {goal}" + ("" if task is None else f" {task}"))
        except Waits:  # G-0481
            return roles, first, second, round_n, DEFERRED
        what = panel.decide_plan(first, second, round_n)
        if what == "owner":  # G-0724b (Q-1815, e2e49: u-bedrock-opencode-gptoss120b flipped unclear/scope on one input over 5 asks)
            roles = _seat_out_flippers(root, builder, names, roles, first, second, prior_codes, what_goal, out)
        silent = judgecache.kept() - asked_mark[2]  # E44-34: asks of this recheck that came back silent (the earlier verdict was kept)
        if (what == "owner" and silent and before == (_verdict_words(first), _verdict_words(second))
                and judgecache.take_asked(asked_mark[0]) == silent and judgecache.replayed() + silent > asked_mark[1]):
            out(LINE_CANNOT_DIFFER % what_goal)  # every ask was silent or replayed and the words are the same: another recheck is the same prompt again
            break
        if what == "owner" and (judgecache.take_reused(mark) >= 2 or (judgecache.replayed() > asked_mark[1] and judgecache.take_asked(asked_mark[0]) == 0)) and before == (_verdict_words(first), _verdict_words(second)):  # G-0716q (E42-52): also when answers were replayed from stored verdicts (the accepted plan key, the cap of asks on one input: no counted reuse) and no judge was really asked
            # G-0640 (a): both judges gave back the verdict they gave to the same input: another recheck would only repeat it (early stop of
            # an ensemble vote once the outcome cannot change); the split goes on as an exhausted split, with the rechecks used so far
            out(LINE_SAME_RECHECK % what_goal)
            break
    return roles, first, second, round_n, what


DEFERRED = "deferred"  # G-0453: a split vote whose rechecks wait for later in the tick or for the next slice

LINE_VOTE_DEFERRED = "Panel: the vote on %s has no free judge seat (%s); it is kept and asked first in the next slice."  # G-0705k (E37-18)


def seat_or_defer(root, ref, builder, names, seed, key, out):
    """G-0705k (E37-18, e2e37 10:59:33: `a vote of one plan ended with a fault (PanelWait)`; the plan then waited with nothing retrying it): the roles of
    a plan or answer vote. `judges_for` as before. In shadow mode (no user) a PanelError, PanelWait too, falls back to two free seats of the same
    roster (`shadow.judges_fallback`); with fewer than two free the vote is kept (`shadow.defer_vote`, key `ref`, cause `no_seat`), one line says
    so and None is returned: the caller answers `DEFERRED`. Outside shadow mode the error rises as before (the PanelWait text pins hold)."""
    try:
        roles = shadow.judges_for(builder, names, seed, key, root=root)
    except panel.PanelError:
        if not _no_user(root):
            raise
        try:
            roles = shadow.judges_fallback(root, builder, names, key, out)
        except panel.PanelError as e:
            if shadow.defer_vote(root, ref, "no_seat"):
                out(LINE_VOTE_DEFERRED % (key, shadow.no_seat_text(root, builder, names)))  # G-0710c: agents and helpers counted
                return None
            raise e
    shadow.undefer_vote(root, ref)
    return roles


LINE_DAY_HELD = "Needs you: the day ceiling of {n} goal starts is reached ({t} today), so this step goes to the owner."
LINE_DAY_PAUSED = "Needs you: the day ceiling of {n} goal starts is counted, not enforced (limits paused); {t} of {n} today, so this step goes on."


def _day_gate(root, environ, out, count_it=False, ref=None, say=None, reason="answers", ids=(), held_out=None) -> bool:
    """G-0439: True when a replan or an automatic answer may go on. It reuses the day ceiling of Boot (`boot.ceiling`, `boot.read_count`,
    `boot.BOOT_HARD_STOP_PER_DAY`) and its pause (`goalgrow.limits_pause`, the word `UMWAYI_LIMITS_PAUSED`), as every other loop step does:
    while the limits are paused the ceiling is counted and printed, not enforced; else a count at or over the ceiling, or a counter that
    cannot be read, stops the step. The hard stop of Boot is never lifted. `count_it` (a replan is a goal start) counts one more today."""
    import datetime
    from deploy import autocount, boot
    from umwayi import goalgrow
    if not autocount.allowed(root, out, environ=environ, reason=reason, ids=ids, held_out=held_out):  # G-0459, G-0537: the hard stop, never lifted by the pause; said once per slice
        return False
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    count, top = boot.read_count(root, today), boot.ceiling(environ)
    if count is None or count >= boot.hard_stop(environ):
        out(LINE_DAY_HELD.format(n=top, t="?" if count is None else count))
        return False
    if count >= top:
        if goalgrow.limits_pause(environ, today) is None:
            out(LINE_DAY_HELD.format(n=top, t=count))
            return False
        out(LINE_DAY_PAUSED.format(n=top, t=count))
    if count_it:
        boot.raise_count(root, today)
        autocount.count_one(root, kind="replan", out=say, ref=ref)  # G-0459: a replan is an automatic start
    return True


LINE_NO_REPLAN = ("Panel: the plan of goal {goal} is refused and is not made again today, because the day ceiling of automatic starts "
                  "is reached. The refusal stands; the count starts again at 00:00 UTC.")


def _replan_step(root, goal: str, first, second, auto, environ, out, *, words=None, files=(), precheck=False, suggested=()):
    """G-0437 (owner, 2026-12-22): both seated judges refused the plan with a reason word. For a goal planned from a queue row, with
    rounds left (`needsyou.MAX_PLAN_ROUNDS`, the first plan is round 1), the reasons and the refused task sentences are written
    into the goal record and the fixed round line is printed: returns `replan` (the driver stops the goal, `goal next` plans the
    row again with the reasons as data). After the last round it says so, writes the round and returns None (the owner decides,
    as before). None also for anything else, the switch word 0 and the kill switch.
    G-0500: with `precheck` the reasons are `words` (`files_omitted`) and `files` names the omitted files: no judge was asked. It is a
    plan round like any other, but after the last round nothing is given up here: None, and the vote goes ahead."""
    if not (auto and needsyou.enabled(environ)):
        return None
    try:
        from umwayi import goal as gl
        ctx = gl.make_ctx(root)
        text = gl.gs.read_goal(Path(root), goal).get("text") or ""
        m = gl._ROW_OF.match(text)
        words = dict(words) if precheck else needsyou.reason_counts(first, second)
        if m is None or not words or kill.stopped(kill.state(Path(root))):
            return None
        quiet = []  # G-0488: a refusal needs no start; only the replan does, so the hard stop line is not printed for the refusal
        if not _day_gate(root, environ, quiet.append, reason="plans", ids=[goal], held_out=out):  # G-0492: only looks; G-0537: the hard stop line is not quiet; the replan is counted below, once it really goes
            if not precheck:
                out(LINE_NO_REPLAN.format(goal=goal))
            return None
        n = len(gl._row_goals(ctx).get(m.group(1), [])) or 1
        titles = needsyou.plan_titles(root, goal)
        if n >= needsyou.MAX_PLAN_ROUNDS:
            if precheck:
                return None
            needsyou.note_refused(root, goal, needsyou.MAX_PLAN_ROUNDS, words, titles)
            out(needsyou.LINE_GIVEN_UP % (needsyou.MAX_PLAN_ROUNDS, goal))
            return None
        if not needsyou.note_refused(root, goal, n, words, titles, files, suggested):
            return None
        _day_gate(root, environ, quiet.append, count_it=True, ref=f"goal {goal}", say=out)  # G-0492: the one count of this replan, after the last way out
        for line in quiet:  # G-0494: the line of a paused limit says the count is not enforced; the owner testing needs it in the log
            if "counted, not enforced" in line:
                out(line)
                break
        if precheck:
            out(needsyou.LINE_PRECHECK % goal)
        out(needsyou.round_line(n, goal, words))
        return "replan"
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def _precheck_step(root, goal: str, auto, environ, out):
    """G-0500: the pre-vote check. umwayi reads the tree before the judges are asked (`planfiles.facts`): when it names a file that
    holds a name of a task (`The task's words match the name X, which is defined in F`) and no file of the task covers it, the plan
    goes back to the guide at once with the exact files (`planfiles.omitted`), as a plan round that costs no judge ask. A guide that
    says in its Goal why the task only reads the file is not blocked for good: G-0541: after `planfiles.MAX_PRE_ROUNDS` such refusals of
    the row, whatever files they named, the vote goes ahead (a set that changed each round had kept the old same-set rule from ever
    matching: Modal run e2e18 reached round 4). The second refusal carries `suggested_files`. Returns `replan` or None (vote as before; also for a tree that cannot be read)."""
    if not (auto and needsyou.enabled(environ)):
        return None
    try:
        from umwayi import goal as gl
        from umwayi import planfiles
        packets = [p for p, _t in gl._packets(gl.make_ctx(root), goal)]
        found = planfiles.omitted([(p.id, " ".join([p.goal, *p.checks]), p.files, p.context) for p in packets], root=root)
        if not found:
            return None
        files = [f"{f} ({name})" for f, name in found]
        ctx = gl.make_ctx(root)
        m = gl._ROW_OF.match(gl.gs.read_goal(Path(root), goal).get("text") or "")
        earlier = []  # G-0541: the files of each earlier pre-vote refusal of this row, whatever set it named
        if m is not None:
            for name, g in gl._row_goals(ctx).get(m.group(1), []):
                if name != goal and (g.get(gl.gs.REASONS_KEY) or {}).get("files"):
                    earlier.append(g[gl.gs.REASONS_KEY]["files"])
        if len(earlier) >= planfiles.MAX_PRE_ROUNDS:
            return None
        suggested = []
        if earlier:  # G-0541: from the second refusal umwayi adds the missing paths to the Files line it suggests: ids and paths only
            suggested = planfiles.suggested_files([f for p in packets for f in p.files], [f for f, _n in found],
                                                  [e.split(" (")[0] for fs in earlier for e in fs])
        return _replan_step(root, goal, None, None, auto, environ, out, words={"files_omitted": 1}, files=files, precheck=True, suggested=suggested)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def sit_out(root, names, builder, also=()) -> list:
    """G-0538: the panel names without the agents of the helper of each name in `also` (other authors of the same work), the builder itself
    kept. When what is left is no panel (`shadow.panel_problem`), all names stay: the draw then leaves out the builder's helper only."""
    names = list(names)
    if not also:
        return names
    drop = {p for p in shadow.platforms_of(root, [a for a in also if isinstance(a, str)]) if p is not None}
    plats = shadow.platforms_of(root, names)
    kept = [n for n, p in zip(names, plats) if n == builder or p not in drop]
    return kept if shadow.panel_problem(root, kept) is None else names


# G-0550: the question of a plan vote, one text for the vote and for the Bedrock bench (deploy/bedrock_bench.py)
PLAN_QUESTION = (
    "Accept only when each task is small, has a check that can fail, names its files, and "
    "no task touches a file only the owner decides. Lines that start with read by umwayi "
    "in the tree are facts about the files, read by code: reject with the code scope when "
    "the files a task lists cannot hold the change it names, and name that file in your "
    "line. Lines that start with proposed budget are the UU limit the panel will set for the "
    "task, from measured spend: reject with the code scope when one is absurd for the "
    "task.")


def plan(root, goal: str, builder: str, names, *, also=(), **kw) -> str:
    """N47 (Q-1963, e2e58: u-guide, whose own plan it was, was drawn as a judge by the short case draw): the guide and every agent of `also` are the
    authors of this vote. They are held in `shadow.AUTHORS` for the whole vote, so no draw (judges, fallback, reserve, reseat) seats one of them, even
    when `sit_out` kept all names because no other panel was left. The vote itself is `plan_vote`."""
    token = shadow.AUTHORS.set(frozenset(a for a in (builder, *tuple(also or ())) if isinstance(a, str)))
    try:
        return plan_vote(root, goal, builder, names, also=also, **kw)
    finally:
        shadow.AUTHORS.reset(token)


def plan_vote(root, goal: str, builder: str, names, *, run=shadow._agent_run, when=None, out=print, environ=None, post=None,
              seed=None, shadow_file=None, auto=False, approve=_approve_as_before, needed=panel.SHADOW_NEEDED,
              builders=(), testers=(), recheck_ok=None, also=()) -> str:
    """The judges' vote on a goal's plan: `approve`, `refuse`, or `owner`. With `shadow_file` the vote is one pending
    shadow row. It approves nothing itself unless `auto`: then two accepts approve the plan with no terminal when the
    plan names no file of the never list, shadow mode has 20 matching plan rows, and the owner's rules answer Yes to
    `panel_approve` (asked by `goal approve` itself). `builder` is the agent that is not to judge: the plan's guide.
    Every path that sends the plan to the owner names one fixed reason word and one plain sentence (Q-0590, see
    `PLAN_OWNER_REASONS`), in the driver's log, the logbook entry and the message the owner sees.
    G-0538: `builder` is the agent that really made the plan; `also` names the guide of the goal record when a guide swapped at its usage limit
    (G-0532) took the plan over. The helper of each of them sits out, so neither judges the plan (`sit_out`)."""
    when = shadow.log_today(root, when)
    used_seed = seed or secrets.token_hex(16)
    names = sit_out(root, names, builder, also)
    roles = seat_or_defer(root, f"plan-{goal}", builder, names, used_seed, f"plan {goal}", out)  # G-0705k (E37-18)
    if roles is None:
        return DEFERRED
    if shadow.seats_line(roles):
        out(shadow.seats_line(roles))
        for text in shadow.rotation_lines(roles, once=True):  # G-0437
            if rolerotation.once(("seat", text)):  # G-0614: once per slice
                out(text)
    try:
        data = _plan_text(root, goal)
    except (UmwayiError, OSError, KeyError, TypeError, AttributeError):
        data = None
    try:
        planned = _plan_files(root, goal)
    except (UmwayiError, OSError, KeyError, TypeError):
        planned = None
    again = _precheck_step(root, goal, auto, environ, out)  # G-0500: a file umwayi names as missing costs no judge ask
    if again:
        return again

    def ask(r, note=""):
        return _vote_text(root, f"the plan of goal {goal}", PLAN_QUESTION, r, run, data=data, changed=planned, planned=[], out=out, note=note)
    first, second, round_n = ask(roles)
    try:
        roles, first, second, round_n = _revote(root, builder, names, roles, first, second, round_n, "plan", out, ask,
                                                more=needsyou.MAX_RESEATS if auto and needsyou.enabled(environ) else 0, time_ok=recheck_ok, subject=f"plan {goal}")
    except Waits:  # G-0481: the slice time ran out between rounds: no row, no word to the owner, the vote comes again
        return DEFERRED
    what = panel.decide_plan(first, second, round_n)
    if what == "owner" and auto and needsyou.enabled(environ) and isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict) \
            and first.verdict != second.verdict:
        # G-0715j (E41-20, Q-1665: a 1-1 split was rechecked twice and replanned with the reserve idle; a merge queue and a Raft vote break a tie with the
        # third voter before they retry): the idle reserve of the draw is asked ONCE; two against one decides. G-0709p2: two judges of one helper and one
        # model keep a split a wait (`_tiebreak` leaves them alone); G-0710c: a reserve of another model may break a split.
        before = roles
        roles, first, second = _tiebreak(roles, first, second, goal, lambda r: _vote_text(root, f"the plan of goal {goal}", PLAN_QUESTION, r, run, data=data,
                                                                                            changed=planned, planned=[], out=out, single=True, note="")[0], out, LINE_TIEBREAK_PLAN)
        if roles is before:
            out(LINE_TIEBREAK_NONE % goal)
        what = panel.decide_plan(first, second, round_n)
    roles, first, second, round_n, what = _split_rechecks(root, goal, None, builder, names, roles, first, second, round_n, what,
                                                          out, ask, environ, auto, recheck_ok, files=planned or ())  # G-0446
    if what == DEFERRED:  # G-0453: no row, no word to the owner: the recheck comes later
        return DEFERRED
    if what == "owner" and auto and needsyou.split_word(first, second) not in (None, "unclear"):
        # G-0515: a split that stays after its 2 rechecks goes back for a new plan round with the reject word, as a refusal does.
        # A reject with no reason of its own (`unclear`) gives the guide nothing to fix: it goes to the owner as before (G-0440)
        again = _replan_step(root, goal, first, second, auto, environ, out)
        if again:
            if shadow_file is not None:
                shadow.append_row(shadow_file, dict(panel.vote_row("plan", goal, None, panel.OWNER, None, roles=roles, first=first,
                                                                  second=second, round_n=round_n), word="judges_split", seed=used_seed))
            return again
    panel_result = {"approve": panel.MERGE, "refuse": panel.FIX}.get(what, panel.OWNER)

    def keep(word):
        if shadow_file is not None:
            shadow.append_row(shadow_file, dict(panel.vote_row("plan", goal, None, panel_result, None,
                                                              roles=roles, first=first, second=second,
                                                              round_n=round_n), word=word, seed=used_seed))

    if what == "approve" and auto:
        try:
            never = panel.never_delegated(_plan_files(root, goal), shadow=panelbackup.shadow_on(root), approved=_approved(root))
        except (UmwayiError, OSError, KeyError, TypeError):
            never = "path_unclear"
        if never:
            keep(never)
            return _plan_owner(root, goal, roles, first, second, round_n, never,
                               f"It names a file only the owner decides ({never}).", when, out, environ, post,
                               "owner")
        rows = panel.settled(shadow.read_rows(shadow_file)) if shadow_file is not None else []
        if not panel.shadow_gate_open(rows, "plan", needed, panelbackup.shadow_on(root)):
            keep("shadow_not_enough")
            return _plan_owner(root, goal, roles, first, second, round_n, "shadow_not_enough",
                               "Both judges accept, but " + panel.gate_words(rows, "plan", needed) + ", so it waits for the owner.", when, out, environ, post, "approve")
        if not shadow_backup(root, "plan", f"the plan of goal {goal}", _plan_files(root, goal), "plan approved by the panel vote", out):
            keep("backup_failed")
            return _plan_owner(root, goal, roles, first, second, round_n, "backup_failed",
                               "Both judges accept, but the backup of the files the plan names could not be written, so nothing was approved.",
                               when, out, environ, post, "approve")
        if (approve(root, goal, out, **({"builders": tuple(builders)} if builders else {}),
                    **({"testers": tuple(testers)} if testers else {}))):
            keep("agree")
            shadow.log_vote(root, f"the plan of goal {goal}", roles, first, second, round_n, what, when)
            out(f"Panel: both judges accept the plan of goal {goal}, and it is approved with {roles_words(builders, testers)}"
                " and budget of the last approved goal.")
            return "approved"
        keep("approve_refused")
        return _plan_owner(root, goal, roles, first, second, round_n, "approve_refused",
                           "Both judges accept, but it was not approved (the lines above say why: no Yes rule for "
                           "panel_approve, no_template, or the approval was refused). "
                           + (WAIT_SHADOW if panelbackup.shadow_on(root) else WAIT_OWNER), when, out, environ, post, "approve")
    if what == "approve" and _ask(root, "panel_approve", goal, None, when):
        keep("needs_person")
        return _plan_owner(root, goal, roles, first, second, round_n, "needs_person",
                           f"Both judges accept and the rules allow it. A person runs: {_approve_command(goal)}",
                           when, out, environ, post, "approve")
    if what == "refuse":
        keep("judges_refuse")
        again = _replan_step(root, goal, first, second, auto, environ, out)  # G-0437: not the owner's while rounds are left
        if again:
            return again
        return _plan_owner(root, goal, roles, first, second, round_n, "judges_refuse",
                           "Both judges refuse the plan. Start a new goal with a better text.",
                           when, out, environ, post, "refuse", stopped=bool(auto))
    if what == "approve":
        keep("gate_asks")
        return _plan_owner(root, goal, roles, first, second, round_n, "gate_asks",
                           "Both judges accept, but the rules do not say Yes to panel_approve. The owner decides.",
                           when, out, environ, post, "owner")
    silent = [agent for agent, v in zip(roles.judges, (first, second)) if not isinstance(v, panel.Verdict)]
    if silent:
        named = f"Judge {silent[0]} gave no answer." if len(silent) == 1 else "Both judges gave no answer."
        if auto and needsyou.enabled(environ) and not kill.stopped(kill.state(Path(root))):
            # G-0437 (owner, 2026-12-22): a silent judge is not a response, not a refusal and not the owner's: the vote waits
            out(f"Panel: the vote on the plan of goal {goal} waits. {named} It is asked again at the next slice.")
            return "wait"
        keep("judge_silent")
        return _plan_owner(root, goal, roles, first, second, round_n, "judge_silent",
                           f"{named} The owner decides.", when, out, environ, post, "owner")
    codes, _rejects = reject_codes(first, second)
    keep("judges_split")
    return _plan_owner(root, goal, roles, first, second, round_n, "judges_split",
                       f"The judges split ({', '.join(codes) if codes else 'no codes'}). The owner decides.",
                       when, out, environ, post, "owner")


def plan_verdict_line(root, goal: str, what) -> str:
    """G-0653 (e2e 30: `goes to the owner (shadow_not_enough)` and then `Panel plan G: approve.`, opposite words 2 s apart): the one line the
    driver says after a plan vote. `approve` with the plan approved reads `approve, approved`; `approve` with the plan still waiting reads
    `judges accept, not approved, goes to the owner` (the line above names the reason word). Every other word reads as before."""
    if what == "approved":
        return f"Panel plan {goal}: approve, approved."
    if what == "approve":
        try:
            from umwayi import goalstate as gs
            if gs.read_goal(Path(root), goal).get("approved"):
                return f"Panel plan {goal}: approve, approved."
        except Exception:  # noqa: BLE001
            pass
        if _no_user(root):  # G-0679a
            return f"Panel plan {goal}: judges accept, not approved, waits for the next panel vote (the reason word is in the line above)."
        return f"Panel plan {goal}: judges accept, not approved, goes to the owner (the reason word is in the line above)."
    return f"Panel plan {goal}: {what}."


def approve_voted(root, goal: str, *, shadow_file, out=print, approve=_approve_as_before, needed=panel.SHADOW_NEEDED,
                  builders=(), testers=(), environ=None, post=None) -> str:
    """A plan both judges accepted and that was not approved then (a write that failed, a lock that was held): the
    approval is tried again with no new vote. The same gates as in `plan`: the never list, the matching shadow rows and
    the owner's Yes rule, which `goal approve` asks itself. `approved`, or `approve` when it still waits. Each path
    that still waits names its fixed reason word (Q-0590) in the driver's log, one logbook note and the message the
    owner sees; no new vote means no new vote entry."""
    when = shadow.log_today(root)
    try:
        never = panel.never_delegated(_plan_files(root, goal), shadow=panelbackup.shadow_on(root), approved=_approved(root))
    except (UmwayiError, OSError, KeyError, TypeError):
        never = "path_unclear"
    if never:
        return _plan_wait(root, goal, never, f"It names a file only the owner decides ({never}).", when, out,
                          environ, post)
    rows = panel.settled(shadow.read_rows(shadow_file))
    if not panel.shadow_gate_open(rows, "plan", needed, panelbackup.shadow_on(root)):
        return _plan_wait(root, goal, "shadow_not_enough",
                          "Both judges accepted, but " + panel.gate_words(rows, "plan", needed) + ".", when, out,
                          environ, post)
    if not shadow_backup(root, "plan", f"the plan of goal {goal}", _plan_files(root, goal), "plan approved by the panel vote", out):
        return _plan_wait(root, goal, "backup_failed", "The backup of the files the plan names could not be written, so nothing was approved.",
                          when, out, environ, post)
    if approve(root, goal, out, **({"builders": tuple(builders)} if builders else {}),
               **({"testers": tuple(testers)} if testers else {})):
        out(f"Panel: the plan of goal {goal}, which both judges accepted before, is approved now with {roles_words(builders, testers)} and "
            "budget of the last approved goal. No new vote was taken.")
        return "approved"
    return _plan_wait(root, goal, "approve_refused",
                      "Both judges accepted, but it was not approved (no Yes rule for panel_approve, no_template, or "
                      "the approval was refused).", when, out, environ, post)


def _answer_for(root, goal: str, task: str, word: str, out) -> bool:
    """`goal answer` with no terminal, as the panel. The command asks the rules itself (`panel_answer`)."""
    from umwayi import goal as gl
    from umwayi import goalstate as gs
    try:
        ctx = _panel_ctx(root, out, "panel_answer")
        code = gl.dispatch(ctx, _Args(goal_command="answer", goal=goal, task=task, answer=word))
        return code == 0 and gs.read_task(Path(root), goal, task)["state"] != "needs owner"
    except (UmwayiError, OSError, KeyError):
        return False


def tester_all_passed(root, goal: str, task: str) -> bool:
    """True when the task's recorded tester verdicts all passed (Q-0530, G-0191 T-03, G-0209 T-02): every `check_result`
    event after the tester's last start says `pass`, and there is at least one. Seen live: such a wait went to the
    owner twice, although the tester had passed every check and only the guide was unclear. A fail, an unclear, no
    verdict at all, and anything that cannot be read are False: the owner looks."""
    from umwayi import fsutil, goallog
    from umwayi import goalstate as gs
    try:
        data = fsutil.read_regular(gs.events_path(Path(root), goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1)
        events, _skipped = goallog.read(data)
    except Exception:  # noqa: BLE001  closed: what cannot be read is not all passed
        return False
    last = -1
    for i, e in enumerate(events):
        if e["kind"] == "started" and e["data"].get("role") == "tester":
            last = i
    verdicts = [e["data"].get("verdict") for e in events[last + 1:] if e["kind"] == "check_result"]
    return len(verdicts) > 0 and all(v == "pass" for v in verdicts)


def tester_verdicts(root, goal: str, task: str) -> list:
    """G-0653: the verdict words of the task's `check_result` events after the tester's last start, oldest first. Unreadable: an empty list."""
    from umwayi import fsutil, goallog
    from umwayi import goalstate as gs
    try:
        data = fsutil.read_regular(gs.events_path(Path(root), goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1)
        events, _skipped = goallog.read(data)
    except Exception:  # noqa: BLE001  closed
        return []
    last = -1
    for i, e in enumerate(events):
        if e["kind"] == "started" and e["data"].get("role") == "tester":
            last = i
    return [e["data"].get("verdict") for e in events[last + 1:] if e["kind"] == "check_result"]


def plain_leftover(root, goal: str, task: str) -> bool:
    """True when nothing of the task is left over but its own branch: no folder, no registered worktree, no unlisted
    folder, no full cap, no other task's name (`goalgit.leftover`). Seen live on 2026-12-14 (G-0191 T-02, G-0194 T-02):
    such a wait went to the owner four times, and yes was the only answer that made sense. Anything else that is
    found, and anything that cannot be read, is False: the owner looks."""
    from umwayi import goalgit
    try:
        found = goalgit.leftover(root, goal, task)
        return all(kind == "task-branch" for kind, _what in found)
    except Exception:  # noqa: BLE001  closed: what cannot be told is not plain
        return False


def _needs_you_step(root, goal: str, task: str, reason, builders, environ, plain, out=None) -> tuple:
    """G-0437: (cause, detail) of the one safe extra step for this wait, or (None, None). `worktree_leftover` with a clean worktree
    (detail None); `fix_cap` with a helper fault in the last exit classes and a next builder (detail: its name). Once per task and
    cause. Fixed words and names only; a switch word 0 or anything unreadable gives (None, None)."""
    if not needsyou.enabled(environ):
        return None, None
    if reason == panel.PLAIN_REASON and not plain and needsyou.recheck_left(root, goal, task, reason) \
            and needsyou.clean_leftover(root, goal, task):
        return needsyou.LEFTOVER, None
    if reason == "fix_cap" and needsyou.recheck_left(root, goal, task, reason) \
            and needsyou.infra_failure(root, goal, task):
        name = needsyou.next_builder(root, goal, task, builders, environ)
        if name:
            return needsyou.FIX_CAP, name
        if out is not None and (said := needsyou.no_builder_line(root, goal, task, builders, environ)):  # G-0536: why nobody was found
            out(said)
    if (reason == "unclear" and panelbackup.shadow_on(root) and needsyou.TESTER_RETRY not in _auto_words(root, goal, task)
            and shadowresolve.unclear_retry_ok(0, tester_verdicts(root, goal, task))):  # G-0653: all checks unclear: one more tester, another route
        name = needsyou.next_tester(root, goal, task, builders, environ)
        if name:
            return needsyou.TESTER_RETRY, name
    return None, None


def _auto_words(root, goal: str, task: str) -> list:
    """The causes the panel already answered for this task (`goalstate.AUTO_KEY`). Unreadable: an empty list."""
    try:
        from umwayi import goalstate as gs
        return list(gs.read_task(Path(root), goal, task).get(gs.AUTO_KEY) or [])
    except Exception:  # noqa: BLE001
        return []


GAP_REASONS = ("fix_cap", "leftover")  # G-0545: the waits whose table row is a gap row for goal creation
HANDED = "handed_to_goal_creation"
WAITING = "gap_slots_full"  # G-0666d: the wait is held (`gapfeed.take`) but its gap row is not open: the cap is full, or the row is rewritten


def hand_word(root, goal: str, task: str) -> str:
    """G-0666d (e2e31, B24: eight goals were said to be `handed_to_goal_creation` and none had a gap row): the word for a wait that the
    panel took. HANDED only when the gap row of the wait is open (`goal.handled_gap`), else WAITING. Never raises."""
    try:
        from umwayi import goal as gl, goalstate as gs
        if gs.read_task(Path(root), goal, task).get("state") == "merged":
            return "closed_as_merged"  # N-40: the closed pull request step found the files on main
        reason = reason_of(root, goal, task)
        return HANDED if gl.handled_gap(Path(root), goal, task, reason) is not None else WAITING
    except Exception:  # noqa: BLE001  no answer is the weaker word
        return WAITING
LINE_LEFT = "Panel: %s %s reason %s is left to the owner: %s"
LINE_LEFT_SHADOW = "Panel (shadow mode, no user): goal %s task %s reason %s waits for the panel's next pass: %s"  # G-0681b: no user to leave it to


def left_line(root, goal, task, reason, why) -> str:
    """G-0681b (e2e33: `left to the owner: owner_cause` in a run with no user): the line for a wait the panel did not answer in this pass. In shadow
    mode nobody is left to; the wait stays with the panel (its gap row or its next vote). Elsewhere the line is as it was."""
    try:
        if panelbackup.shadow_on(root):
            return LINE_LEFT_SHADOW % (goal, task, reason, why)
    except Exception:  # noqa: BLE001  closed: the old line
        pass
    return LINE_LEFT % (goal, task, reason, why)
LINE_HANDED = "Answered by the panel, nothing for you: goal %s task %s cause %s: gap row %s is with goal creation (round %d of %d); this is a rule answer, not a panel vote"  # G-0686d (R1-24); G-0689b: `_cited` adds the research ids, or the plain words that none is needed


def _cited(root, goal, kind="answer") -> str:
    """G-0689b (R1-24): the words a rule answer line ends with: the stored research ids of the goal's topic, or `Rule: no research needed (rule ID)`."""
    from deploy import autocount
    return autocount.cite(root, f"goal {goal}", kind)
LINE_FULL = "Handled, no action for you: goal %s task %s %s"  # G-0706c: the last words are `gapfeed.wait_clause`
LINE_BLOCKED_BEHIND = ("Blocked, the panel cannot free it: goal %s task %s %s (%d passes). An older wait that is not taken again for %d s is skipped. "
                       "Said again only when the cause changes.")
LINE_BLOCKED = ("Blocked, the panel cannot free it: goal %s task %s waits for a gap row held by %s (%d of %d open, %d passes). "
                "A held row that shows no progress for %d passes is parked and its slot goes to the oldest waiter. Said again only when the holders change.")
LINE_NEW_TIP = "Handled, no action for you: goal %s task %s waits for a new main tip before the panel retries it (%d of %d rechecks used)"
LINE_ROW_AGAIN = "Handled, no action for you: goal %s task %s: its gap row was not written, the panel tries again next slice (%d of %d rechecks used)"
LINE_RETRY = "Answered by the panel, nothing for you: goal %s task %s cause %s: yes as a retry, its gap row was closed (main tip %s); this is a rule answer, not a panel vote"  # G-0686d (R1-24)
LINE_NO = "Answered by the panel, nothing for you: goal %s task %s cause %s: no, its gap row was closed and %d rechecks are used; the task is stopped and its goal is halted; this is a rule answer, not a panel vote"  # G-0686d (R1-24)


def _hand_to_goal_creation(root, goal: str, task: str, reason: str, when, out):
    """G-0545: after a yes or no of both judges on a `fix_cap` or `leftover` wait that no swap or clean up answers: make sure the gap row
    of the wait is open (`gapfeed`, fed once with the real cause: the same title never twice), then say so. The task stays `needs owner`
    and shows as handled (`goal.handled_gap`). Returns None when the row is open, else a fixed word that says why not
    (`gap_row_closed`, `gap_rows_full`, `no_gap_row`, `owner_cause`). Never raises."""
    try:
        from umwayi import gapfeed, goal as gl
        if gapfeed.cap_held(root, goal, task):
            return "waits"  # G-0687d: a task held by the worktree cap files no gap row; the loop's sweep queues it again
        if needsyou.owner_cause(root, goal, task, reason, shadow=panelbackup.shadow_on(root)) is not None or not gapfeed.feedable(reason):
            return "owner_cause"
        if gl.handled_gap(Path(root), goal, task, reason) is None:
            if reason == "fix_cap":
                gapfeed.feed_failed(Path(root), goal, task, reason, True, when)
            else:
                gapfeed.feed(Path(root), goal, task, reason, (("cause", {"word": reason}),) if reason in shadowresolve.GAP_WAITS else (), when)
        got = gl.handled_gap(Path(root), goal, task, reason)
        if got is None:
            return gapfeed.diagnose(Path(root), goal, task, reason) or gapfeed.NO_ROW  # G-0556: one place says why there is no open row
        out(LINE_HANDED % (goal, task, reason, got[0], got[1], got[2]) + _cited(root, goal))
        try:
            logbook.append(root, logbook.Entry(shadow.log_today(root, when), "umwayi panel", "handed %s %s %s" % (goal, task, reason),
                                               "both judges said the same", "nothing"))
        except Exception:  # noqa: BLE001 the entry is visibility only
            pass
        return None
    except Exception:  # noqa: BLE001  closed: the owner keeps it
        return "no_gap_row"


def _main_tip(root) -> str:
    """The commit of `main` in the root (12 characters), or `unknown` when git cannot say. Read only."""
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        try:
            p = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=str(root), capture_output=True, text=True, timeout=20, check=False)
            if p.returncode == 0 and re.fullmatch(r"[0-9a-f]{40,64}", p.stdout.strip()):
                return p.stdout.strip()[:12]
        except (OSError, subprocess.SubprocessError):
            continue
    return "unknown"


def _gap_answer(root, goal, task, reason, word, when, out, give, environ, judges, vote_ok) -> str:
    """G-0556: give the answer `word` (yes as a retry, no as the end) for a wait whose gap row cannot be fed, with the gates of every automatic
    answer: the owner's rule `panel_answer` (the rule does not ask for the word, `goal answer` asks again with it), the day ceiling, and
    the shadow rows of the vote. Returns `answered_yes`, `answered_no`, or the fixed word of the gate that said no."""
    if not vote_ok:
        return "too_few_rows"
    if not _day_gate(root, environ, out, ids=[goal, task]):
        return "day_gate"
    if not _yes_rule(root, "panel_answer", goal, task):
        return "no_yes_rule"
    from umwayi import gapfeed
    if word == "yes" and reason == "fix_cap":  # G-0714c (E40-04: G-M0143 T-01 got a retry after two runs of tries that all ended already_done): held, one gap row, no retry
        same = gapfeed.repeat_hold(Path(root), goal, task)
        if same:
            gapfeed.feed_same_cause(Path(root), goal, task, same, when)
            return gapfeed.SAME_CAUSE
    if word == "yes":
        gapfeed.take(Path(root), goal, task, reason, gapfeed.CLOSED, _main_tip(root))  # the tip is marked first: a failed try is not repeated at once
    if not _give_after(root, goal, task, word, out, give, (None, None), when, judges):
        return "answer_not_given"
    from deploy import autocount
    autocount.count_one(root, kind="answer", out=out, ref=f"goal {goal} task {task}")  # G-0459
    if word == "yes":
        _count_recheck(root, goal, task, reason, word, (None, None), out)
        out(LINE_RETRY % (goal, task, reason, gapfeed.tip_of(Path(root), goal, task, reason)) + _cited(root, goal))
    else:
        gapfeed.drop(Path(root), goal, task, reason)
        out(LINE_NO % (goal, task, reason, needsyou.MAX_RECHECKS) + _cited(root, goal))
    try:
        logbook.append(root, logbook.Entry(shadow.log_today(root, when), "umwayi panel", "answered %s %s %s %s" % (goal, task, reason, word),
                                           "gap row closed", "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass
    return "answered_" + word


def _ended(root, goal, task, reason, result: str) -> str:
    """G-0556: an answer that was not given (a closed gate) drops the record of the wait, so the owner list shows it with the real word."""
    if not result.startswith("answered_"):
        from umwayi import gapfeed
        gapfeed.drop(root, goal, task, reason)
    return result


def serve_waiters(root, when, out) -> int:
    """G-0686b (e2e34 R3-03: after a park the line still said `4 of 5 open ... when a slot frees`, because the freed slot is kept for the OLDEST waiting
    task and that task was not the one this call served): right after a row is parked or closed, hand the freed slots to the waiting tasks in the
    order of their wait, oldest first (the order of `gapfeed.older_waiter`), in this pass. A ticket queue serves the next ticket when a window opens.
    Returns how many were handed. Bounded by MAX_OPEN. Never raises."""
    handed = 0
    try:
        from umwayi import gapfeed
        r = Path(root)
        for _i in range(gapfeed.MAX_OPEN):
            if gapfeed.is_full(r):
                break
            queue = sorted(((got["since"], key) for key, got in gapfeed.waits(r).items()
                            if got.get("word") == gapfeed.FULL and isinstance(got.get("since"), int)))
            progressed = False
            for _since, key in queue:
                parts = key.split(" ", 2)
                if len(parts) != 3 or parts[2] not in GAP_REASONS:  # a `failed_` wait is the loop's own record (`gapfeed.failed_wait`), not served here
                    continue
                if reason_of(root, parts[0], parts[1]) != parts[2]:
                    gapfeed.drop(r, *parts)  # the task left this wait: its record goes
                    continue
                if gapfeed.older_waiter(r, parts[0], parts[1], parts[2]):
                    continue
                if _hand_to_goal_creation(root, parts[0], parts[1], parts[2], when, out) is None:
                    gapfeed.drop(r, *parts)
                    handed += 1
                    progressed = True
                break
            if not progressed:
                break
    except Exception:  # noqa: BLE001  a help: each wait is still served by its own pass
        pass
    return handed


def _settle_gap(root, goal: str, task: str, reason: str, when, out, give=_answer_for, environ=None, judges=(), vote_ok=True) -> str:
    """G-0556 (owner, 2026-12-24: the user of a built project talks only to the chat): no wait of `fix_cap` or `leftover` ends as a human
    step because its gap row cannot be fed. Returns `handed` (the row is open), `waits` (the panel holds the wait and says so), `answered_yes`,
    `answered_no`, or the real word of why the owner keeps it (`owner_cause`, or the word of a closed gate).
    * the cap of open gap rows is full: the wait is handed, counted, and fed as soon as a row frees (every pass calls this again); after
      MAX_FULL_PASSES passes the oldest row whose rounds are all used is closed (`goal.expire_gap_row`), then the row is fed.
    * the row of the same title was closed: yes as a retry, once per new main tip, and each retry is one of MAX_RECHECKS; then no.
    * the row could not be written: tried again next pass, each pass one of MAX_RECHECKS; then no."""
    from umwayi import gapfeed, goal as gl
    left = _hand_to_goal_creation(root, goal, task, reason, when, out)
    if left is None:
        gapfeed.drop(Path(root), goal, task, reason)
        return "handed"
    if left == "owner_cause":
        return left
    r = Path(root)
    if left == gapfeed.FULL:
        n = gapfeed.take(r, goal, task, reason, left)
        if n is None:
            return left
        gl.free_held_rows(gl.make_ctx(r, out=out))  # G-0641: a row whose plan was made or refused is freed with no plan, then the row is fed
        serve_waiters(root, when, out)  # G-0686b (R3-03): a slot a park freed goes to the oldest waiter in this same pass
        left = _hand_to_goal_creation(root, goal, task, reason, when, out)
        if left is None:
            gapfeed.drop(r, goal, task, reason)
            return "handed"
        if left == gapfeed.FULL and n >= gapfeed.MAX_FULL_PASSES:
            if gl.free_stalled_row(r, shadow.log_today(root, when), out) is not None:  # G-M0138: a stalled row whose goals are all stopped is freed
                left = _hand_to_goal_creation(root, goal, task, reason, when, out)
                if left is None:
                    gapfeed.drop(r, goal, task, reason)
                    return "handed"
            if left == gapfeed.FULL and gl.expire_gap_row(r, shadow.log_today(root, when), out) is not None:
                left = _hand_to_goal_creation(root, goal, task, reason, when, out)
                if left is None:
                    gapfeed.drop(r, goal, task, reason)
                    return "handed"
        if left == gapfeed.FULL:
            if n >= gapfeed.MAX_FULL_PASSES:  # G-0616: the dead letter found no row to close: say plainly who holds the slots
                clause = gapfeed.wait_clause(r, goal, task, reason)  # G-0706c (E37-02): the true cause, never `held by none` beside a refusal
                if gapfeed.said_change(r, f"blocked {goal} {task}", clause + "|" + gapfeed.holders(r)):  # G-0686b (R3-14): once per goal and change of the holders, not each pass
                    if not clause.startswith("waits for a free gap row"):  # no full table: an older wait (or the next pass) is the cause
                        out(LINE_BLOCKED_BEHIND % (goal, task, clause, n, gapfeed.WAIT_STALE_S))
                    else:
                        out(LINE_BLOCKED % (goal, task, gapfeed.holders(r), gapfeed.open_count(r), gapfeed.MAX_OPEN, n, gapfeed.PASSES_BEFORE_PARK))
                gapfeed.feed_blocked(r, goal, task, when)  # G-0641: every gap becomes a queue task row
            elif judgeslice.said_once(r, f"full {goal} {task}"):  # G-0667: once per goal in a slice (e2e 31 said it about 70 times)
                out(LINE_FULL % (goal, task, gapfeed.wait_clause(r, goal, task, reason)))
            return "waits"
    if left not in (gapfeed.CLOSED, gapfeed.NO_ROW) or not needsyou.recheckable(reason):
        return left
    if not needsyou.recheck_left(r, goal, task, reason):
        return _ended(r, goal, task, reason, _gap_answer(root, goal, task, reason, "no", when, out, give, environ, judges, vote_ok))
    if left == gapfeed.NO_ROW:
        n = needsyou.bump(r, goal, task, reason)
        if n is None or gapfeed.take(r, goal, task, reason, left) is None:
            return left
        out(LINE_ROW_AGAIN % (goal, task, n, needsyou.MAX_RECHECKS))
        return "waits"
    tip = _main_tip(root)
    if tip != "unknown" and gapfeed.tip_of(r, goal, task, reason) == tip:
        if gapfeed.take(r, goal, task, reason, left) is None:
            return left
        out(LINE_NEW_TIP % (goal, task, needsyou.recheck_count(r, goal, task, reason) or 0, needsyou.MAX_RECHECKS))
        return "waits"
    return _ended(r, goal, task, reason, _gap_answer(root, goal, task, reason, "yes", when, out, give, environ, judges, vote_ok))


WHY_STALE = "the root is behind origin/main: the loop queues it again once the root is current"
WHY_LOCK = "the run lock was busy: the panel retries it"
RETRY_WHYS = (WHY_STALE, WHY_LOCK)  # G-0696b (S3-14, e2e35 line 1667): waits that the loop or the panel starts again by itself; they are not left to the owner


def split_whys(whys) -> tuple:
    """G-0696b: (the lines the loop or the panel starts again by itself, the lines left to the owner), each line `GOAL TASK why`. Order kept."""
    again = [w for w in whys if str(w).endswith(RETRY_WHYS)]
    return again, [w for w in whys if w not in again]


def owner_why_of(root, goal: str, task: str) -> str:
    """G-0610: the plain why a voted wait stays with the owner, read from the task's record. Never raises; names only."""
    try:
        from umwayi import goalstate as gs
        rec = gs.read_task(Path(root), goal, task)
        if rec.get("reason") in panel.ANSWER_REASONS:  # G-0686b (R3-13, guard file `panel.py` stays as it is): a retry is the panel's and the loop's
            return WHY_STALE if rec.get("reason") == "stale" else WHY_LOCK
        return panel.owner_why(rec.get("reason"), rec.get("blocked"), 0, tester_all_passed(root, goal, task))
    except Exception:  # noqa: BLE001  a line about a skip never breaks a slice
        return "the owner decides"


def with_goal_creation(root, goal: str, task: str) -> bool:
    """G-0666b (e2e 31: `left to the owner: the fix cap is reached` for goals that the same slice said were with goal creation): True when the
    gap row of this wait is open or the panel took the wait and holds it (`goal.handled_gap`, `goal.waiting_gap`). Then it is not left to
    the owner. Closed: any fault says False (the wait is listed as before). Reads only."""
    try:
        from umwayi import goal as gl, goalstate as gs
        reason = gs.read_task(Path(root), goal, task).get("reason")
        return gl.handled_gap(Path(root), goal, task, reason) is not None or gl.waiting_gap(Path(root), goal, task, reason) is not None
    except Exception:  # noqa: BLE001
        return False


LINE_NO_JUDGE = "Panel: goal %s task %s reason %s stays with the owner: %s. No judge was asked, a vote cannot change that."


def reason_of(root, goal: str, task: str) -> str:
    """The reason word of a waiting task, `unknown` when it cannot be read. Names only."""
    try:
        from umwayi import goalstate as gs
        r = gs.read_task(Path(root), goal, task).get("reason")
        return r if isinstance(r, str) else "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _shadow_cause_gap(root, goal: str, task: str, reason, when, out):
    """G-0681b (e2e33: `config` waits G-M0120 and G-M0122 stayed with the owner, `No judge was asked`): in shadow mode a wait of the reason
    `config` or `leftover` whose cause is in `needsyou.SHADOW_ROUTED` is a gap row for goal creation (`gapfeed.feed`, the same title never
    twice). The row allows nothing: no allow flag is set and no worktree is removed by it. Returns None when this does not apply, else
    `(handed|waits, why)`. Never raises."""
    try:
        from umwayi import gapfeed, goal as gl, goalstate as gs
        if not gapfeed.shadow_cause(root, goal, task, reason):
            return None
        if gl.handled_gap(Path(root), goal, task, reason) is None:
            cause = gs.view(root)[goal].tasks[task].cause
            gapfeed.feed(Path(root), goal, task, reason, (("cause", {"word": cause}),), shadow.log_today(root, when))
        if (row := gl.handled_gap(Path(root), goal, task, reason)) is not None:
            return "handed", "its gap row %s is open (round %d of %d)" % row
        return "waits", "its gap row waits for a free slot"
    except Exception:  # noqa: BLE001  closed: the old path decides
        return None


_CLOSED_SAID: set = set()  # N-40: the lines of the closed pull request step already said by this process, one for each task and word


def _closed_say(root, goal, task, word, text, out) -> None:
    key = (str(root), goal, task, word)
    if key not in _CLOSED_SAID:
        _CLOSED_SAID.add(key)
        out(text)


def _closed_pr(root, goal: str, task: str, when, out):
    """N-40 (owner: "this is a bug, this PR was closed ages ago"; e2e50: PR 595 of G-M0171 T-01 was closed on 2026-12-28 and every slice said `stays
    with the owner: the owner decides`): in shadow mode a task parked as `needs owner` (pr_closed) has no person to decide. The panel first reads main
    with git alone: when every plain file the task lists has on the tip of main the same content as on the closed task branch (N-43, audit 5 B1: a name on
    main is no proof for an edited file), or the task's own record says already_done (as `goal.close_satisfied`), the task is recorded merged
    (`record_merged`, the rules of `panel_merged` apply). Else it is a gap row for goal creation (`_shadow_cause_gap`, the same title never twice, so
    one handling for each task). A stopped goal, a dropped task or an unreadable record is not touched: None, and the old line stands. One line for
    each task and process. Returns None, or `(word, why)` as `shadow_fix` does. Never raises."""
    try:
        from umwayi import goal as gl, goalpacket as gp, goalpr, goalstate as gs
        rec = gs.read_task(Path(root), goal, task)
        if rec.get("dropped") or rec.get("state") != "needs owner" or rec.get("reason") != "pr_closed" or gs.read_goal(Path(root), goal).get("stopped"):
            return None
        number = goalpr.own_number(Path(root), goal, task)
        name = f"Closed PR #{number}" if number else "Closed PR"
        own = tuple(gl._project_own(Path(root), goal, task))
        files = [f for f in gp.packet_from_dict(rec["packet"]).files if isinstance(f, str) and f and f not in own]
        sha = None if not files or any(f.endswith("/") for f in files) else gl._task_work_on_main(Path(root), goal, task, files)
        if sha is None and files and not any(f.endswith("/") for f in files):
            tv = gs.view(Path(root)).get(goal)
            if tv is not None and tv.tasks.get(task) is not None and tv.tasks[task].cause == "already_done":
                sha = gl._files_on_main(Path(root), files)  # N-43: the task's own record says already_done, as `goal.close_satisfied` reads it
        if sha is not None and record_merged(root, goal, task, sha, out):
            _closed_say(root, goal, task, "merged", f"{name}: goal {goal} task {task} is closed as merged, the work it lists is on main (commit {sha[:12]}).", out)
            return "answered_yes", "the work it lists is on main"
        got = _shadow_cause_gap(root, goal, task, "pr_closed", when, out)
        if got is None:
            return None
        row = gl.handled_gap(Path(root), goal, task, "pr_closed")
        _closed_say(root, goal, task, got[0], (f"{name}: goal {goal} task {task} is handed to goal creation (gap row {row[0]}, round {row[1]} of {row[2]})."
                                              if row else f"{name}: goal {goal} task {task} waits for a free gap row of goal creation."), out)
        return got
    except Exception:  # noqa: BLE001  closed: the old path decides
        return None


def shadow_fix(root, goal: str, task: str, *, voted: bool, auto=False, environ=None, when=None, out=print, give=_answer_for, rows=(),
               needed=panel.SHADOW_NEEDED):
    """G-0653 (the owner, 2026-12-25: shadow mode needs no user): in shadow mode an `ask` or `unclear` wait that the panel can not answer by a
    vote (it was voted already and still waits, or `owner_only` says no vote can answer it) goes to the fix path, a gap row for goal creation
    (`_settle_gap`), and not to the owner. A rule that said No, a named action and an owner cause stay with the user (`shadowresolve.STILL_USER`).
    Returns None when this does not apply, `(word, why)` with word `handed` (the row is open, said once), `waits`, `answered_yes`, `answered_no`,
    or `user` with the one plain reason. Never raises."""
    try:
        if not (auto and needsyou.enabled(environ) and panelbackup.shadow_on(root)):
            return None
        from umwayi import goal as gl, goalstate as gs
        rec = gs.read_task(Path(root), goal, task)
        reason, blocked = rec.get("reason"), rec.get("blocked")
        if reason == "pr_closed":
            return _closed_pr(root, goal, task, when, out)  # N-40
        if reason not in shadowresolve.GAP_WAITS:
            return _shadow_cause_gap(root, goal, task, reason, when, out)
        if not voted and owner_only(root, goal, task, auto=auto, environ=environ, rows=rows, needed=needed) is None:
            return None  # a vote could still answer it: the judges are asked first
        if not shadowresolve.gap_wait_ok(reason, blocked):
            if isinstance(blocked, dict) and blocked.get("answer") == "No":  # G-0671 (B26): the wait stays as it is; the gap is one queue task row
                from umwayi import gapfeed
                gapfeed.feed_rule_block(Path(root), goal, task, shadow.log_today(root, when))
                return "waits", "a rule says No to a tool that is not a read; the block is queued as a task row (G-0681b)"
            return "user", panel.owner_why(reason, blocked, 0, tester_all_passed(root, goal, task))
        if gl.handled_gap(Path(root), goal, task, reason) is not None:
            return "handed", "its gap row is open"
        got = _settle_gap(root, goal, task, reason, shadow.log_today(root, when), out, give, environ, (), True)
        if got == "handed" and (row := gl.handled_gap(Path(root), goal, task, reason)) is not None:
            out(shadowresolve.LINE_TO_FIX % (goal, task, reason, "voted and still waiting" if voted else "no vote can answer it", *row))
        if got in ("handed", "waits", "answered_yes", "answered_no"):
            return got, "the fix path"
        return "user", got
    except Exception:  # noqa: BLE001  closed: the old path decides
        return None


def owner_only(root, goal: str, task: str, *, auto=False, environ=None, rows=(), needed=panel.SHADOW_NEEDED) -> tuple:
    """G-0618 (e2e 28: both judges said accept on `ask` waits and the panel then said `left to the owner: not_a_panel_reason`, five times):
    (reason, why) when the panel can never answer this wait, so a judge run on it is spent for nothing, else None. It reads the same fields
    as `panel.may_answer` and takes the most open case (`plain`, `swap`, first vote), so a wait that any vote could still answer is not
    skipped. It skips only for the automatic panel, and only once the shadow rows for turning it on are enough (`rows`): before that the
    vote is evidence, so it is asked. `fix_cap` and `leftover` go to goal creation after a vote and are never skipped. Never raises."""
    try:
        if not auto or not needsyou.enabled(environ):
            return None
        from umwayi import goalstate as gs
        rec = gs.read_task(Path(root), goal, task)
        reason, blocked = rec.get("reason"), rec.get("blocked")
        if reason in GAP_REASONS or not isinstance(reason, str):
            return None
        if panel.may_answer(reason, blocked, 0, True, tester_all_passed(root, goal, task), swap=True, shadow=panelbackup.shadow_on(root),
                            unanimous=True, retest=True, owner_ok=True):  # G-0653; G-0715h: the most open case, the owner's Yes may come: the most open case, both judges accept, a retest tester may be found
            return None
        if not panel.shadow_gate_open(panel.settled(list(rows)), "answer", needed, panelbackup.shadow_on(root)):
            return None
        return reason, panel.owner_why(reason, blocked, 0, tester_all_passed(root, goal, task))
    except Exception:  # noqa: BLE001  closed: the judges are asked as before
        return None


def hand_voted(root, goal: str, task: str, row, when=None, out=print, environ=None, give=_answer_for) -> bool:
    """G-0545: a `fix_cap` or `leftover` wait whose vote row was kept (both judges agreed, nothing was done, as in e2e18) is handed to goal
    creation in the next slice with no new vote, once its gap row is not open. G-0556: and when the row cannot be fed, `_settle_gap` holds,
    retries or ends the wait. True when the wait is handed, held or answered by this call; else one line with the REAL word of why not
    (`gap_row_closed`, `gap_rows_full`, `no_gap_row`, `owner_cause`, or a closed gate). A vote that did not agree, a switch word 0, a reason of
    another kind or an owner cause do nothing."""
    try:
        from umwayi import goal as gl, goalstate as gs
        if not (needsyou.enabled(environ) and isinstance(row, dict) and row.get("panel") in (panel.MERGE, panel.FIX)):
            return False
        reason = gs.read_task(Path(root), goal, task).get("reason")
        if reason not in GAP_REASONS or gl.handled_gap(Path(root), goal, task, reason) is not None:
            return False
        got = _settle_gap(root, goal, task, reason, shadow.log_today(root, when), out, give, environ)
        if got in ("handed", "waits", "answered_yes", "answered_no"):
            return True
        out(left_line(root, goal, task, reason, got))
    except Exception:  # noqa: BLE001  closed
        pass
    return False


def _gap_used_up(root, goal: str, task: str, when, out, give, environ):
    """G-0556: the word `answered_no` when the task's reason is a gap reason, its gap row is closed or was never written, and its rechecks
    are used (`_settle_gap` gave no); the other words of `_settle_gap` when it says a closed gate; None when this does not apply."""
    try:
        from umwayi import gapfeed, goalstate as gs
        reason = gs.read_task(Path(root), goal, task).get("reason")
        if reason not in GAP_REASONS or needsyou.recheck_left(root, goal, task, reason) or needsyou.recheck_count(root, goal, task, reason) is None:
            return None
        if needsyou.owner_cause(root, goal, task, reason, shadow=panelbackup.shadow_on(root)) is not None or not gapfeed.feedable(reason):
            return None
        if gapfeed.diagnose(Path(root), goal, task, reason) not in (gapfeed.CLOSED, gapfeed.NO_ROW):
            return None
        got = _settle_gap(root, goal, task, reason, when, out, give, environ)
        if got == "answered_no":
            return got
        out(left_line(root, goal, task, reason, got))
        return "owner"
    except Exception:  # noqa: BLE001  closed: the old path decides
        return None


LINE_CHAIN_END = ("Chain end: goal %s task %s cause %s used its %d panel answers, so the panel answers no (G-0700a, shadow mode): the task is stopped, "
                  "its goal is halted, and nobody waits for it. Goal creation plans the work again from its gap row.")


def chain_end_due(root, goal: str, task: str, environ=None) -> bool:
    """G-0706b (E37-23, e2e37 line 750: `Panel answers not taken: ... gap_slots_full` for 7 tasks whose fix cap chain had ended, and `Chain end` never
    ran): True when `_chain_end` would answer this wait: shadow mode, a recheckable reason whose automatic answers are used, and a cause the panel
    may answer. Such an answer writes no gap row and asks no judge, so a full set of gap slots and a kept vote row must not hold it back. Reads only;
    never raises."""
    try:
        from umwayi import goalstate as gs
        if not (needsyou.enabled(environ) and _no_user(root)):
            return False
        reason = gs.read_task(Path(root), goal, task).get("reason")
        return bool(needsyou.recheckable(reason) and not needsyou.recheck_left(root, goal, task, reason)
                    and needsyou.recheck_count(root, goal, task, reason) is not None
                    and needsyou.owner_cause(root, goal, task, reason, shadow=True) is None)
    except Exception:  # noqa: BLE001
        return False


def _chain_end(root, goal: str, task: str, when, out, give, environ):
    """G-0700a (owner order 2026-12-26: umwayi-os must not be limited to do its work; shadow mode, the panel stands in for the owner): in shadow mode a
    wait whose automatic answers are used (`needsyou.recheck_limit`) is not handed to a person. The panel gives ONE last named answer, no, with the
    gates of every automatic answer (the owner's rule `panel_answer`, the day ceiling), and one fixed line. A cause that is the owner's (money, keys,
    guard files, a closed pull request) stays the owner's. Outside shadow mode this returns None and `_rechecks_used` hands the wait over as before.
    Method of a Kubernetes Job (`backoffLimit`): the retries end in a terminal state, never in a wait for a human. Returns `answered_no` or None."""
    try:
        from umwayi import goalstate as gs
        if not _no_user(root):
            return None
        reason = gs.read_task(Path(root), goal, task).get("reason")
        if not needsyou.recheckable(reason) or needsyou.recheck_left(root, goal, task, reason) or needsyou.recheck_count(root, goal, task, reason) is None:
            return None
        if needsyou.owner_cause(root, goal, task, reason, shadow=True) is not None:
            return None
        if not (_day_gate(root, environ, out, ids=[goal, task]) and _yes_rule(root, "panel_answer", goal, task)):
            return None
        if not give(root, goal, task, "no", out):
            return None
        from umwayi import gapfeed
        gapfeed.drop(Path(root), goal, task, reason)
        out(LINE_CHAIN_END % (goal, task, reason, needsyou.recheck_limit(root, reason)) + _cited(root, goal))
        try:
            logbook.append(root, logbook.Entry(shadow.log_today(root, when), "umwayi panel", "answered %s %s %s no" % (goal, task, reason),
                                               "chain end, rechecks used", "nothing"))
        except Exception:  # noqa: BLE001 the entry is visibility only
            pass
        return "answered_no"
    except Exception:  # noqa: BLE001  closed: the old path hands it over
        return None


def _rechecks_used(root, goal: str, task: str, out) -> bool:
    """G-0441: True (and one line said) when this task's reason is one the panel rechecks and it already used all of its
    MAX_RECHECKS. Any other reason, or one with rechecks left, is False. The caller sends it to the owner with no vote."""
    from umwayi import goalstate as gs
    try:
        reason = gs.read_task(Path(root), goal, task).get("reason")
    except (UmwayiError, OSError, KeyError, AttributeError):
        return False
    if not needsyou.recheckable(reason) or needsyou.recheck_left(root, goal, task, reason):
        return False
    out(needsyou.LINE_RECHECKED % (goal, task, reason, needsyou.MAX_RECHECKS))
    return True


def _count_recheck(root, goal: str, task: str, reason, word: str, step, out) -> None:
    """G-0441: after an automatic answer, count it and say which recheck it was. A reason that is not rechecked says nothing."""
    if not needsyou.recheckable(reason):
        return
    n = needsyou.bump(root, goal, task, reason)
    if n is not None:
        action = ({needsyou.LEFTOVER: needsyou.ACT_REMOVE}.get(step[0]) or ("tester %s, yes" % step[1] if step[0] == needsyou.TESTER_RETRY else None)
                  or ("builder %s, yes" % step[1] if step[0] else None))
        out(needsyou.LINE_RECHECK % (n, needsyou.MAX_RECHECKS, goal, task, reason, action or ("answered " + word)) + _cited(root, goal, "recheck"))  # G-0689b (R1-24)


def _give_after(root, goal: str, task: str, word: str, out, give, step, when, judges=()) -> bool:
    """G-0437: the step of `_needs_you_step` (the worktree removed, or the builder changed), then the answer `give` makes. The cause is
    marked first, so a failed try is not repeated by itself. One fixed line and one logbook entry say what the panel did."""
    cause, detail = step
    if cause is None or word != "yes":
        return give(root, goal, task, word, out)
    from umwayi import goalstate as gs
    if cause == needsyou.LEFTOVER:
        if not (needsyou.mark(root, goal, task, cause) and needsyou.remove_clean(root, goal, task)):
            return False
        action = needsyou.ACT_REMOVE
    elif cause == needsyou.TESTER_RETRY:  # G-0653
        old = gs.task_roles(gs.read_goal(Path(root), goal), gs.read_task(Path(root), goal, task)).get("tester")
        if not (needsyou.mark(root, goal, task, cause) and needsyou.swap_tester(root, goal, task, detail)):
            return False
        action = needsyou.ACT_TESTER % (detail, old)
    else:
        old = gs.builder_of(Path(root), goal, task)
        if not (needsyou.mark(root, goal, task, cause) and needsyou.swap_builder(root, goal, task, detail)):
            return False
        action = needsyou.ACT_SWAP % (detail, old)
    if not give(root, goal, task, word, out):
        return False
    out(needsyou.LINE_ANSWERED % (goal, task, cause, action) + _cited(root, goal))  # G-0689b (R1-24)
    try:
        named = ("judges %s and %s both said accept" % tuple(judges[:2])) if len(judges) >= 2 else "none"  # G-0463: the entry names the two judges
        logbook.append(root, logbook.Entry(shadow.log_today(root, when), "umwayi panel", "answered %s %s %s" % (goal, task, cause),
                                           named, "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass
    return True


def _yes_rule(root, action_type, goal, task) -> bool:
    """True when the owner's rules answer Yes to the action, read only (nothing is logged)."""
    try:
        d = rules.check(json.dumps({"type": action_type, "goal": goal, "task": task}), Path(root) / "rules.yaml")
    except UmwayiError:
        return False
    return d.answer == rules.YES


def answer(root, goal: str, task: str, builder: str, names, *, run=shadow._agent_run, when=None, out=print, environ=None,
           post=None, seed=None, shadow_file=None, auto=False, give=_answer_for, needed=panel.SHADOW_NEEDED, builders=(), recheck_ok=None) -> str:
    """The judges' vote on a task that needs an answer: `yes`, `no`, or `owner`. With `shadow_file` the vote is one
    pending shadow row. It answers nothing itself unless `auto`: then it answers with no terminal only for a task whose
    reason is one of `panel.ANSWER_REASONS` (a retry: busy, stale), with 20 matching answer rows in shadow mode and a
    Yes of the owner's rules to `panel_answer`. Q-0317: also, once for a task, for the reason `ask` when a rule said No
    to a command that only reads (`panel.may_answer`); the answer starts the task again and the rule still says No.
    The owner, 2026-12-14: also, once for a task, for the reason `leftover` when nothing is left over but the task's own
    branch (`plain_leftover`). Q-0530: also, once for a task, for the reason `unclear` when the tester's recorded
    verdicts all passed (`tester_all_passed`).
    G-0437 (the owner, 2026-12-22): also, once for a task and cause (`umwayi/needsyou.py`), a `leftover` wait whose worktree is clean
    (the worktree is removed, the branch stays, then yes), and a `fix_cap` wait whose last tries ended in a helper fault (an exit class
    of `needsyou.INFRA`): the task gets the next working builder of `builders` and then yes. A dirty worktree, a failed check and every
    cause of the owner's list stay with the owner.
    Any other reason (another rule, a budget, a guard file, a config) always goes to the owner."""
    when = shadow.log_today(root, when)
    if auto and needsyou.enabled(environ) and (ended := _gap_used_up(root, goal, task, when, out, give, environ)) is not None:
        return ended  # G-0556: the retries of a closed or unwritten gap row are used: the panel answers no, it does not hand the task to a person
    if auto and needsyou.enabled(environ) and (ended := _chain_end(root, goal, task, when, out, give, environ)) is not None:
        return ended  # G-0700a: shadow mode, the rechecks are used: the chain ends by a named answer, not by a person
    if auto and needsyou.enabled(environ) and _rechecks_used(root, goal, task, out):  # G-0441: 5 rechecks went by, no more votes
        return "owner"
    roles = seat_or_defer(root, f"answer-{goal}-{task}", builder, names, seed or secrets.token_hex(16), f"answer {goal} {task}", out)  # G-0705k (E37-18)
    if roles is None:
        return DEFERRED
    if shadow.seats_line(roles):
        out(shadow.seats_line(roles))
        for text in shadow.rotation_lines(roles, once=True):  # G-0437
            if rolerotation.once(("seat", text)):  # G-0614: once per slice
                out(text)
    try:
        data = _task_text(root, goal, task)
    except (UmwayiError, OSError, KeyError, TypeError, AttributeError):
        data = None
    files = _task_plan_files(root, goal, task)
    def ask(r, note=""):
        return _vote_text(root, f"goal {goal} task {task}, which waits for an answer",
                          "Accept means the answer yes is safe and inside the task; reject means no. Reject "
                          "anything about rules, budgets, secrets, workflows or publishing outside the repo.",
                          r, run, data=data, changed=files, planned=[], out=out, note=note)
    first, second, round_n = ask(roles)
    try:
        roles, first, second, round_n = _revote(root, builder, names, roles, first, second, round_n, "answer", out, ask, time_ok=recheck_ok, subject=f"answer {goal} {task}")
    except Waits:  # G-0481
        return DEFERRED
    what = panel.decide_plan(first, second, round_n)
    roles, first, second, round_n, what = _split_rechecks(root, goal, task, builder, names, roles, first, second, round_n, what,
                                                          out, ask, environ, auto, recheck_ok)  # G-0446
    if what == DEFERRED:  # G-0453
        return DEFERRED
    if shadow_file is not None:
        shadow.append_row(shadow_file, panel.vote_row("answer", goal, task, {"approve": panel.MERGE, "refuse": panel.FIX}.get(what, panel.OWNER), None,
                                                      roles=roles, first=first, second=second, round_n=round_n))
    logged = shadow.log_vote(root, f"the answer for goal {goal} task {task}", roles, first, second, round_n, what, when)
    if auto and what in ("approve", "refuse"):
        from umwayi import goalstate as gs
        try:
            record = gs.read_task(Path(root), goal, task)
            reason, blocked = record["reason"], record.get("blocked")
        except (UmwayiError, OSError, KeyError, AttributeError):
            reason, blocked = None, None
        every = shadow.read_rows(shadow_file) if shadow_file is not None else []
        rows = panel.settled(every)
        # Q-0317: the votes this task had before this one (its own row was written above)
        earlier = max(0, sum(1 for r in every if isinstance(r, dict) and r.get("id") == f"answer:{goal}:{task}") - 1)
        word = "yes" if what == "approve" else "no"
        plain = reason == panel.PLAIN_REASON and plain_leftover(root, goal, task)
        tester_ok = reason == "unclear" and tester_all_passed(root, goal, task)
        step = _needs_you_step(root, goal, task, reason, builders, environ, plain, out)  # G-0437
        plain = plain or step[0] == needsyou.LEFTOVER
        again = needsyou.enabled(environ) and needsyou.recheckable(reason) and needsyou.recheck_left(root, goal, task, reason)
        earlier = 0 if again else earlier  # G-0441: up to 5 rechecks per task and reason, each one a fresh vote
        # G-0463: three more closed doors. The word 0 of UMWAYI_NEEDS_YOU_PANEL stops every automatic answer (the older retries too); the cause
        # of the wait, not only its reason word, must not be the owner's; and the vote must be in the logbook, naming the judges.
        shut = None if needsyou.enabled(environ) else "the switch word 0 is on"
        shut = shut or (("the cause is the owner's (%s)" % c) if (c := needsyou.owner_cause(root, goal, task, reason, shadow=panelbackup.shadow_on(root))) else None)  # G-0658: the same shadow reading as the hand over, or the retest of G-0653 is shut here
        shut = shut or (None if logged else "the vote could not be written to the logbook")
        if shut:
            out(left_line(root, goal, task, reason or "unknown", shut))
            return word
        word_why = None
        owner_ok, owner_files = owner_write_ok(root, goal, task, blocked, when, out) if reason == "ask" and word == "yes" else (False, [])  # G-0715h (Q-1638)
        if not panel.may_answer(reason, blocked, earlier, plain, tester_ok, swap=step[0] == needsyou.FIX_CAP,
                                unanimous=getattr(first, "verdict", None) == panel.ACCEPT == getattr(second, "verdict", None),
                                shadow=panelbackup.shadow_on(root),
                                retest=step[0] == needsyou.TESTER_RETRY and word == "yes", owner_ok=owner_ok):  # G-0620, G-0631, G-0653, G-0715h
            word_why = "not_a_panel_reason"
        elif not panel.shadow_gate_open(rows, "answer", needed, panelbackup.shadow_on(root)):
            word_why = "too_few_rows"
        elif needsyou.enabled(environ) and not _day_gate(root, environ, out, ids=[goal, task]):  # G-0439
            word_why = "day_gate"
        elif not _yes_rule(root, "panel_answer", goal, task):  # G-0542: the one cause, named
            word_why = "no_yes_rule"
        elif (shadow_only_answer(root, reason, blocked, tester_ok)
              and not shadow_backup(root, "task", f"goal {goal} task {task}", owner_files, "wait answered by the panel vote, no user", out)):
            word_why = "backup_failed"  # G-0631: fail closed, nothing is answered
        elif not _give_after(root, goal, task, word, out, give, step, when, roles.judges):
            word_why = "answer_not_given"
        if word_why is None:
            if owner_files:  # G-0715h (Q-1638): one Yes of the owner covers one write; the row is closed once the panel answered
                from umwayi import openq
                openq.consume_files(root, owner_files, when, f"used by the answer of goal {goal} task {task}")
            _count_recheck(root, goal, task, reason, word, step, out)
            if needsyou.enabled(environ):
                from deploy import autocount
                autocount.count_one(root, kind="answer", out=out, ref=f"goal {goal} task {task}")  # G-0459: an automatic answer is an automatic start
            out(f"Panel: both judges say {word} for goal {goal} task {task} ({reason}), and it is answered.")
            if shadow_only_answer(root, reason, blocked, tester_ok):
                out(shadowresolve.LINE_ANSWER_BY % (goal, task, reason, word))  # G-0646: who answered
            return "answered_" + word
        if word_why == "not_a_panel_reason" and reason in GAP_REASONS:
            # G-0545: the table (docs/panel.md, Stuck tasks and who answers) says a `fix_cap` or `leftover` wait that no builder swap or
            # clean up answers goes to goal creation as a gap row. Both judges said so: the panel does it now, in this slice.
            left = _settle_gap(root, goal, task, reason, when, out, give, environ, roles.judges, panel.shadow_gate_open(rows, "answer", needed, panelbackup.shadow_on(root)))
            if left == "handed":
                return HANDED
            if left == "waits":
                return WAITING  # G-0666d (B24): no gap row is open yet, so the word `handed_to_goal_creation` would be false
            if left in ("answered_yes", "answered_no"):
                return left
            word_why = left
        if word_why == "not_a_panel_reason":  # G-0610: the plain why, on its own line so the fixed line stays as it was
            out(f"Panel: goal {goal} task {task} stays with the owner: {panel.owner_why(reason, blocked, earlier, tester_ok)}.")
        out(left_line(root, goal, task, reason or "unknown", word_why))
        return word
    if what == "approve" and _ask(root, "panel_answer", goal, task, when):
        out(f"Panel: both judges say yes for goal {goal} task {task} and the rules allow it. A person runs: umwayi goal "
            f"answer {goal} {task} yes")
        return "yes"
    if what == "refuse":
        out(f"Panel: both judges say no for goal {goal} task {task}. A person runs: umwayi goal answer {goal} {task} no")
        return "no"
    if _no_user(root):  # G-0679a (RC7, RC8): no user in shadow mode; the wait is the panel's, so no line names the owner and no notice goes out
        out(LINE_ANSWER_PANEL % (goal, task))
        return "owner"
    out(f"Panel: goal {goal} task {task} goes to the owner.")
    _tell(f"answer:{goal}:{task}", f"Panel: goal {goal} task {task} waits for your answer.", environ, post)
    return "owner"


def _queue_allowed(root, when):
    """The owner's Yes to the action `queue_answer` (the rule `umwayi queue answer` asks of a caller with no terminal), as a function of the row id."""
    from umwayi import cli
    return lambda row_id: cli._queue_answer_rule(Path(root), row_id, shadow.log_today(root, when))


LINE_SILENT_WAITS = "Queue decision %s: a judge gave no verdict, so no recheck is counted; the row waits for the next slice."  # G-0679a
LINE_GUARD_OWNER = "Queue decision %s: both judges rejected it for a guard file (reason guard_file), so it goes to the owner at once; no recheck is asked."  # G-0717z (E44-18, E44-32)


def both_guard_file(first, second) -> bool:
    """G-0717z (E44-18, E44-32, e2e44: queue rows that touch guard files cost 20 to 51 judge runs before `owner decides`): True when both judges rejected and the
    reason of each, as `verdictwhy.reason_word` reads it, is `guard_file`. Such a row is the owner's whatever a recheck would say. Pure; a missing verdict is False."""
    from umwayi import verdictwhy
    return all(isinstance(v, panel.Verdict) and v.verdict == panel.REJECT and verdictwhy.reason_word(v.reason) == "guard_file" for v in (first, second))


LINE_SAME_INPUT = "Queue decision %s: the judges split and the input is the same as in the first vote of this slice, so no recheck is counted; it waits for a change."
LINE_TIEBREAK = "Queue decision %s: the judges split; reserve judge %s broke the tie with judge %s."


LINE_TIEBREAK_PLAN = "Plan of goal %s: the judges split; reserve judge %s broke the tie with judge %s, so the plan is not made again for a split."  # G-0715j (E41-20)
LINE_TIEBREAK_NONE = "Plan of goal %s: the judges split and no reserve judge could break the tie."  # G-0715j (E41-20)


LINE_QUEUE_UNCLEAR = "Panel: judge %s gave a reply with no verdict line on queue decision %s; it is asked once more. Still unclear, the seat counts as no verdict, never as a reject."


def _queue_unclear(roles, first, second, rid, ask_one, out):
    """G-0724b (Q-1809, Q-1812): `shadow.settle_unclear` repairs the seats of a pull request vote only. A queue decision whose reply had no verdict
    line was read as a reject with the code unclear, and two such seats ANSWERED the row with `rejected`. Now such a seat is asked once more alone
    (`ask_one`, with the note); a seat that stays unclear becomes None (no verdict), so the row waits and nothing is answered from it. Pure apart
    from the asks. Returns (first, second)."""
    seats = [first, second]
    for pos, judge in enumerate(roles.judges):
        if not shadow.unclear_only(seats[pos]):
            continue
        out(LINE_QUEUE_UNCLEAR % (judge, rid))
        try:
            got = ask_one(panel.Roles(roles.builder, (judge, judge), False, None))
        except panel.PanelError:
            got = None
        seats[pos] = got if isinstance(got, panel.Verdict) and not shadow.unclear_only(got) else None
    return seats[0], seats[1]


def _tiebreak(roles, first, second, rid, ask_one, out, line=None):
    """G-0654 (read2 N8): two real verdicts that differ go to the reserve judge, the third seat of the draw, once. Two against one decides;
    this is a majority of three, as a quorum does, and not a recheck. With no reserve (or a silent one) nothing changes.
    Returns (roles, first, second) where the pair is the two judges that agree."""
    reserve = getattr(roles, "reserve", None)
    if getattr(roles, "same_platform", False):  # G-0709p2 (G-0402 ask 4), G-0710c: two judges of one helper and one model need both yes; no third voice turns a split into a yes
        return roles, first, second
    if not reserve or reserve in roles.judges or not isinstance(first, panel.Verdict) or not isinstance(second, panel.Verdict) \
            or first.verdict == second.verdict:
        return roles, first, second
    third = ask_one(panel.Roles(roles.builder, (reserve, reserve), False, None))
    if not isinstance(third, panel.Verdict):
        return roles, first, second
    for judge, v in zip(roles.judges, (first, second)):
        if v.verdict == third.verdict:
            out((line or LINE_TIEBREAK) % (rid, reserve, judge))
            return panel.Roles(roles.builder, (judge, reserve), roles.same_helper, None), v, third
    return roles, first, second


QUEUE_QUESTION = ("Accept means the recommendation is right and safe for this project, given the main goal, the context and the code map. "
                  "Reject means it is not. If the row is about an old goal that is no longer open, reject and write the word stale in "
                  "your one short sentence.")


def merged_pulls(root, limit=30) -> list:
    """(number, body) of the newest merged pull requests, read through gh. Q-1255: when gh gives nothing, the merge commits of git
    (`Merge pull request #N`, subject and body) are read instead. Unreadable: an empty list."""
    try:
        p = subprocess.run(["gh", "pr", "list", "--state", "merged", "--limit", str(limit), "--json", "number,body"], cwd=str(root),
                           capture_output=True, text=True, timeout=120, check=False)
        data = json.loads(p.stdout) if p.returncode == 0 else []
        got = [(d["number"], d.get("body") or "") for d in data if isinstance(d, dict) and isinstance(d.get("number"), int)]
    except (OSError, ValueError, subprocess.SubprocessError, TypeError):
        got = []
    if got:
        return got
    try:
        p = subprocess.run(["git", "log", "--first-parent", "--merges", "-n", str(limit), "--format=%x1e%H%x1f%cn%x1f%ce%x1f%s%x1f%b"],
                           cwd=str(root), capture_output=True, text=True, timeout=60, check=False)
        return parse_merge_log(p.stdout if p.returncode == 0 else "")
    except (OSError, subprocess.SubprocessError):
        return []


# G-0567 (Q-1265): the git log stand in reads data, never orders. Only a merge commit on the FIRST PARENT line of main, made by the GitHub merge
# identity (committer email noreply@github.com: the repo has no constant of its own for the owner's merge identity, so this is the one the merge
# button writes), with a subject of exactly this shape counts. A commit of a side branch, a commit with one parent and any other committer is
# ignored even when its subject says `Merge pull request #N`.
MERGE_IDENTITY_EMAIL = "noreply@github.com"
MERGE_SUBJECT = re.compile(r"^Merge pull request #([0-9]{1,7}) from [A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+$")


def parse_merge_log(text) -> list:
    """(number, body) of the merge commits of `git log --first-parent --merges --format=%x1e%H%x1f%cn%x1f%ce%x1f%s%x1f%b`. The subject is
    data, matched by `MERGE_SUBJECT` only; the committer must be `MERGE_IDENTITY_EMAIL`. The body of an accepted merge commit is the text
    `queuedecide.named_rows` reads; the message of any other commit never is."""
    found = []
    for chunk in (text.split("\x1e") if isinstance(text, str) else []):
        parts = chunk.split("\x1f", 4)
        if len(parts) != 5 or not re.fullmatch(r"[0-9a-f]{40}", parts[0].strip()):
            continue
        _sha, _name, email, subject, body = parts
        m = MERGE_SUBJECT.fullmatch(subject.strip())
        if m and email.strip().lower() == MERGE_IDENTITY_EMAIL:
            found.append((int(m.group(1)), body))
    return found


GUARD_TITLE = re.compile(r"Guard: change to (\S{1,200}) for task (G-[A-Z]?\d{4,})-(T-\d{2}) needs the owner")
LINE_GUARD_CLOSED = "Guard decision %s closed: no change found for goal %s task %s"
GUARD_CLOSE_REASON = "guard_no_change"


def _branch_files(root, goal: str, task: str):
    """G-0556: the files the task branch changes against main, or None when the branch cannot be found. Read only (git diff --name-only)."""
    from umwayi import goalgit
    try:
        branch = goalgit.task_branch(goal, task)
        for base in ("refs/remotes/origin/main", "refs/heads/main"):
            p = subprocess.run(["git", "diff", "--name-only", f"{base}...refs/heads/{branch}"], cwd=str(root), capture_output=True, text=True,
                               timeout=60, check=False)
            if p.returncode == 0:
                return [x for x in p.stdout.split("\n") if x]
    except (OSError, ValueError, subprocess.SubprocessError, UmwayiError):
        pass
    return None


def close_stale_guards(root, when, out, files=None) -> list:
    """G-0556 (owner, 2026-12-24, Q-M0034 of e2e19: a guard decision reached the owner after 5 rechecks although the goal had no task file and no
    branch held a change under the guarded path): an open decision row `Guard: change to PATH for task G-T needs the owner` is closed with the
    fixed word `guard_no_change` and one line when its goal or task cannot be found, its task branch cannot be found, or the branch diff holds no
    file under the guarded path. A real change under that path stays the owner's. A goal whose plan still waits is left: the file is only named
    in the plan. `files(root, goal, task)` is the diff reader (a test gives its own). Returns the closed row ids. Never raises."""
    from umwayi import goalstate as gs, taskqueue
    closed = []
    try:
        for row in taskqueue.list_rows(Path(root), status="open", kind="decision"):
            m = GUARD_TITLE.fullmatch(row.title)
            if not m:
                continue
            path, goal, task = m.groups()
            try:
                g = gs.read_goal(Path(root), goal) if goal in gs.list_goals(Path(root)) else None
                if g is not None and g.get("plan") is not None and not (g.get("approved") or g.get("refused") or g.get("stopped")):
                    continue
                found = g is not None and task in gs.list_tasks(Path(root), goal)
                changed = (files or _branch_files)(root, goal, task) if found else None
            except (UmwayiError, OSError, KeyError, TypeError):
                continue
            prefix = path if path.endswith("/") else path + "/"
            if changed is not None and any(c == path or c.startswith(prefix) for c in changed):
                continue  # a real change under the guarded path: the owner's
            taskqueue.close(Path(root), row.id, when, reason=GUARD_CLOSE_REASON)
            out(LINE_GUARD_CLOSED % (row.id, goal, task))
            closed.append(row.id)
    except Exception:  # noqa: BLE001
        pass
    return closed


def close_by_merge(root, when, out, pulls=None) -> list:
    """G-0544: a merged pull request that carries `Closes queue rows: Q-NNNN` closes those rows that are still open. Never raises."""
    closed = []
    try:
        for number, body in (merged_pulls(root) if pulls is None else pulls):
            closed += queuedecide.close_built(root, number, body, when, out)
    except Exception:  # noqa: BLE001
        pass
    return closed


def _queue_backup(root, row):
    """G-0646: the backup of queue.md before the panel answers a row whose words are rules about the project. The id, or None."""
    from umwayi import taskqueue
    try:
        bid = panelbackup.backup(root, "file", f"queue row {row.id}", panelbackup.read_old(root, [taskqueue.QUEUE_NAME]), "panel vote",
                                 "queue decision answered by two judges, no user", _clock())
    except panelbackup.BackupError:
        return None
    return bid


def queue_decisions(root, builder: str, names, *, run=shadow._agent_run, when=None, out=print, environ=None, seed=None,
                    auto=False, allowed=None, limit=None, time_ok=None, hard_ok=None, skipped=None, pulls=None) -> list:
    """G-0441 (owner, 2026-12-22): the judges vote on up to `limit` open decision rows of the queue, ALL of them. Each prompt holds the
    row's words and recommendation, and the main goal, the project context and the code map as data (`_vote_text`); two judges, a silent
    judge never counts (a reserve judge sits in), a reply with text and no verdict line is an abstention (G-0681d), like a silent one. With `auto` and the owner's
    Yes to `queue_answer`, two matching verdicts answer the row (`queuedecide.settle`); both naming `stale` close it. A row of
    `queuedecide.NEVER` gets the same loop but only a logged recommendation. A split or failed vote is one recheck of at most 5. The switch
    word 0 turns it off. Returns the words of the rows taken.
    G-0455: with `time_ok` (the step's share of the reserved end of the slice) the batch is time based: rows are taken until the share is used up,
    at least MIN_ROWS_PER_SLICE (3) and at most MAX_ROWS_PER_SLICE (12); `hard_ok` (the slice's own end not passed) still stops the first three. With no
    clock the old count of 3 holds (`limit` sets another)."""
    if not (auto and queuedecide.enabled(environ)):
        return []
    from deploy import autocount
    done = []
    if allowed is None:
        allowed = _queue_allowed(root, when)
    queuedecide.close_allowed_starts(root, shadow.log_today(root, when), out)  # G-0516: a start row the rules now allow is closed before any vote
    close_stale_guards(root, shadow.log_today(root, when), out)  # G-0556: a guard row with no change behind it never reaches the owner
    close_by_merge(root, shadow.log_today(root, when), out, pulls=pulls)  # G-0544: a row a merged pull request named is closed before any vote
    for line in queuedecide.owner_lines(root):
        out(line)
    timed = time_ok is not None
    take = limit if limit is not None else (queuedecide.MAX_ROWS_PER_SLICE if timed else queuedecide.MAX_ROWS_PER_TICK)
    rows = queuedecide.candidates(root, take)
    kept = shadow.deferred(root) if panelbackup.shadow_on(root) is True else {}
    if kept:  # G-0705k (E37-10): a vote no seat could finish is asked FIRST in the next slice (a scheduler requeues at the head, not the tail)
        every = queuedecide.candidates(root, 10 ** 6)
        rows = ([r for r in every if r.id in kept] + [r for r in every if r.id not in kept])[:max(0, take)]
    for n, row in enumerate(rows):
        def left(word, n=n):  # G-0538: each row that waits for the next slice says why, once
            for r in rows[n:]:
                if skipped is not None:
                    skipped(r.id, word)
        if timed and n >= queuedecide.MIN_ROWS_PER_SLICE and not time_ok():  # G-0453: the vote time of the slice is used up, the rest waits
            why = getattr(time_ok, "why", None)  # G-0721c: the gate says which condition failed: `pull_first` or `vote_time`
            word = why() if callable(why) else "vote_time"
            left(word)
            if word == "pull_first" and panelbackup.shadow_on(root) is True:  # a row passed over for a pull request is asked first in the next round
                for r in rows[n:]:
                    shadow.defer_vote(root, r.id, "pull_first")
            break
        if timed and hard_ok is not None and not hard_ok():  # G-0455: never past the slice's own end
            left("slice_end")
            break
        if not autocount.allowed(root, out, reason="queue", ids=[r.id for r in rows[n:]]):  # G-0469: the hard stop of 12 a UTC day holds for queue rows too; the rest waits for the owner
            left("hard_stop")
            break
        try:
            try:
                getattr(getattr(run, "__self__", None), "next_vote", lambda: None)()  # G-0706b (E37-12): a new row is a new vote; the judges that were out for the last row are asked again
            except Exception:  # noqa: BLE001
                pass
            try:
                roles = shadow.judges_for(builder, names, seed or secrets.token_hex(16), f"queue {row.id}", root=root)
            except panel.PanelError:
                if panelbackup.shadow_on(root) is not True:
                    raise
                roles = shadow.judges_fallback(root, builder, names, f"queue {row.id}", out)  # G-0705k (E37-15): two seats of the same roster; PanelError again when fewer than two are free
            text = f"Queue decision {row.id}: {row.title}\nRecommendation of the guide: {row.recommendation}"

            only = queuedecide.kept_word(row, panelbackup.shadow_on(root)) is not None  # G-0468, G-0646: a row that only gets a recommendation costs one judge ask

            def ask(r, row=row, text=text, only=only):
                return _vote_text(root, f"queue decision {row.id}", QUEUE_QUESTION, r, run, data=text, changed=None, planned=[], out=out,
                                  single=only)
            def ask_note(r, row=row, text=text):
                return _vote_text(root, f"queue decision {row.id}", QUEUE_QUESTION, r, run, data=text, changed=None, planned=[], out=out,
                                  single=True, note=shadow.UNCLEAR_NOTE_QUEUE)[0]
            mark = judgecache.reused()
            first, second, round_n = ask(roles)
            if not only:
                try:
                    roles, first, second, round_n = _revote(root, builder, names, roles, first, second, round_n, "queue", out, ask,
                                                            more=needsyou.MAX_RESEATS if panelbackup.shadow_on(root) is True else 0,  # G-0706b (E37-12): in shadow mode a silent seat is replaced again, from the same roster, until two judges answer
                                                            time_ok=hard_ok if timed else None, subject=f"queue {row.id}")
                except Waits:  # G-0481: the slice time ran out between rounds: this row and the rest wait for the next slice
                    left("vote_time")
                    break
                first, second = _queue_unclear(roles, first, second, row.id, ask_note, out)  # G-0724b (Q-1809, Q-1812): a seat with no verdict line is asked once more, as for a pull request
                if queuedecide.meaning(first, second) is None:  # G-0654: a split is broken by the reserve judge (the third seat), not by a re-ask
                    roles, first, second = _tiebreak(
                        roles, first, second, row.id,
                        lambda r, row=row, text=text: _vote_text(root, f"queue decision {row.id}", QUEUE_QUESTION, r, run, data=text, changed=None,
                                                                 planned=[], out=out, single=True)[0], out)
                if queuedecide.meaning(first, second) is None and isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict) \
                        and judgecache.take_reused(mark) >= 2:
                    # G-0654: both verdicts are replays of this slice (same input): a recheck would count a round for nothing. The row waits
                    # for a change (its text, or the next slice); no round is counted and nothing is logged again.
                    if judgecache.first_said(root, row.id, "same input"):
                        out(LINE_SAME_INPUT % row.id)
                    done.append("waits")
                    continue
            if not (isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict)):
                # G-0679a (RB24, F4: e2e28 counted "recheck 1 of 5" to 5 for a judge that stayed silent): a silent judge is no vote, so no round is
                # counted; the row waits for the next slice with one fixed line (the way a scheduler requeues a job without spending a retry)
                if panelbackup.shadow_on(root) is True:  # G-0705k (E37-10): shadow mode never ends in no verdict; the row is kept for the head of the next slice
                    cause = _defer_cause(root, roles)
                    if shadow.defer_vote(root, row.id, cause):
                        out(LINE_DEFERRED % (row.id, _CAUSE_TEXT[cause]))
                        done.append("waits")
                        continue
                out(LINE_SILENT_WAITS % row.id)
                done.append("waits")
                continue
            if row.id in kept:
                shadow.undefer_vote(root, row.id)  # G-0705k: the vote got two verdicts
            said = queuedecide.meaning(first, second) or ("silent" if not (isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict)) else "split")  # G-0670i (F4, B8): a judge that gave no answer is `silent`, not a split; G-0463: the vote is in the logbook, naming the two judges, before any answer
            if not shadow.log_vote(root, f"queue decision {row.id}", roles, first, second, round_n, said, when):
                if panelbackup.shadow_on(root) is True and shadow.defer_vote(root, row.id, "logbook_failed"):  # G-0707a: shadow mode has no owner; the row is retried first next slice
                    out(LINE_DEFERRED % (row.id, _CAUSE_TEXT["logbook_failed"]))
                    done.append("waits")
                    continue
                out(queuedecide.LINE_OWNER % (row.id, "the vote could not be written to the logbook"))
                done.append("owner")
                continue
            if both_guard_file(first, second):  # G-0717z (E44-18, E44-32): two judges agree it is a guard file row: the owner's, at once, with no recheck
                out(LINE_GUARD_OWNER % row.id)
                done.append("owner")
                continue
            done.append(queuedecide.settle(root, row, first, second, roles.judges, shadow.log_today(root, when), out, allowed,
                                           shadow=panelbackup.shadow_on(root), backup=lambda r: _queue_backup(root, r)))  # G-0646
            if done[-1] in ("answered", "closed", "recheck"):
                autocount.count_one(root, kind="queue", out=out, ref=f"row {row.id} ({done[-1]})")  # G-0654: what was counted; G-0469: every queue answer, close and recheck is an automatic start
        except (panel.PanelError, UmwayiError, OSError):
            if panelbackup.shadow_on(root) is True and shadow.defer_vote(root, row.id, "no_seat"):  # G-0705k (E37-15): in shadow mode there is no owner; the row waits at the head of the next slice
                out(LINE_DEFERRED % (row.id, shadow.no_seat_text(root, builder, names)))  # G-0710c
                done.append("waits")
                continue
            out(queuedecide.LINE_OWNER % (row.id, "no panel could be seated"))
            done.append("owner")
    return done


def main(argv=None, out=shadow._stamped_print, **kw) -> int:  # G-0681d (N7-C5): the lines of a panel step run as a program carry the time
    argv = sys.argv[1:] if argv is None else list(argv)

    def opt(name, n=1):
        i = argv.index(name)
        return argv[i + 1] if n == 1 else argv[i + 1:i + 1 + n]

    try:
        cmd, root = argv[0], argv[1]
        if not Path(root).is_dir():
            raise ValueError
        names = shadow.names_after(argv)
        if cmd == "draw":
            draw(root, argv[2], argv[3], names, opt("--seed") if "--seed" in argv else None, out=out)
            return 0
        if cmd == "merge":
            result, _word = merge(root, int(argv[2]), opt("--builder"), names, opt("--goal"), opt("--task"),
                                  shadow_file=opt("--shadow") if "--shadow" in argv else shadow.RESULTS, out=out,
                                  start_fix="--fix" in argv, **kw)
            return 0 if result == MERGED else 3
        if cmd == "plan":
            return 0 if plan(root, argv[2], opt("--builder"), names, out=out, **kw) == "approve" else 3
        if cmd == "answer":
            return 0 if answer(root, argv[2], argv[3], opt("--builder"), names, out=out, **kw) in ("yes", "no") else 3
        raise ValueError
    except (ValueError, IndexError, panel.PanelError, UmwayiError):
        out("usage: python3 -m deploy.panelstep draw|merge|plan|answer ROOT ... --panel A B C [D E F] (see the module text)")
        return 64


if __name__ == "__main__":
    sys.exit(main())
