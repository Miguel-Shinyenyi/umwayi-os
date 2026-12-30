"""G-0437 (owner, 2026-12-22): the panel answers what waited on the owner's list, the same way the owner did.

Two real waits of the e2e six run showed the gap. Goal G-M0011 task T-02 waited as `leftover`: its own worktree was still
there, clean, and the owner's yes only queued it again until `git worktree remove` ran. Goal G-M0024 task T-01 waited as
`fix_cap`: three fix tries ended in an exit class of the helper itself (`no_model`), so the same builder would fail again and
the answer that works is yes with another builder. This module is the table of every cause that needs the owner (`TABLE`)
and the small steps the panel takes for the two rows that have a safe answer. It starts no program: git runs through
`goalgit` and `goalworktree`, and the answer itself is the existing `goal answer` command (`deploy/panelstep.py` gives it).

What the panel reads is fixed facts only: the cause word, the exit class words the run left in the owner's why file under our
own line (`<role> helper exit class WORD`, never a line of the helper), a yes or no for a clean worktree, and names from the
project's lists. The panel's vote, the owner's `panel_answer` rule and the 20 shadow rows still decide whether an answer is
given; this module only says whether an answer is SAFE. G-0441: up to MAX_RECHECKS (5) automatic answers per task and cause
(`goalstate.RECHECK_KEY`); the next wait of that cause goes to the owner with a fixed line. A switch word `0` in `UMWAYI_NEEDS_YOU_PANEL` turns every step of this module
off. The kill switch stops every write."""
from __future__ import annotations

import os
import re

from umwayi import rolerotation, roleseats, clienable, fsutil, probecount, routetable, goalgit as gg, goalpacket as gp, goalstate as gs, goalwhy, goalworktree, kill
from umwayi.errors import UmwayiError

ENV = "UMWAYI_NEEDS_YOU_PANEL"
LEFTOVER = "worktree_leftover"
FIX_CAP = "fix_cap"
TESTER_RETRY = "tester_retry"  # G-0653: shadow mode, an `unclear` wait whose checks were all unclear: one more tester, on another route
# The exit classes (`verdictwhy.EXIT_CLASSES`) that are a fault of the helper's own set up, not of the task: the same builder
# fails the same way again, so only another builder can go on. `other` and `exit_code` are not here: they may be the task.
INFRA = ("no_model", "no_login", "acp_session", "acp_prompt", "acp_closed", "usage_limit", "timed_out", "network", "refused",
         "bad_args")
CLASS_LINE = "%s helper exit class %s"
_CLASS_RX = re.compile(r"^\S+ (?:builder|tester|check) helper exit class ([a-z_]{1,24})$")
LINE_ANSWERED = "Answered by the panel, nothing for you: goal %s task %s cause %s: %s"  # G-0655: not "Needs you:", the panel answered it
ACT_REMOVE = "worktree removed (clean, branch kept), yes"
ACT_SWAP = "builder %s in place of %s, yes"
ACT_TESTER = "tester %s in place of %s (another route), yes"
# G-0441 (owner, 2026-12-22: "avoid needs you with loops that recheck 5 times ... the agents should use context from docs and main
# goal and the code map to make decisions"): a wait whose reason is one of these is answered by the panel up to MAX_RECHECKS times
# for a task and reason, each time by a fresh vote whose prompt carries the main goal, the context and the code map as data
# (`panelstep._judge_data`). The count is `goalstate.RECHECK_KEY`. After the last one the owner gets it.
MAX_RECHECKS = gs.MAX_RECHECKS
RECHECK_REASONS = ("fix_cap", "leftover", "unclear", "ask")  # `panel.PLAIN_REASON` is `leftover`; the other words are the task's own reasons
LINE_RECHECK = "Panel answer: recheck %d of %d for goal %s task %s cause %s: %s"  # G-0666b: the panel answered, it is not a wait for the owner (LINE_RECHECKED below still is)
LINE_RECHECKED = "Needs you: goal %s task %s cause %s went through %d rechecks, it goes to the owner."

OWNER, PANEL, MECHANICAL = "owner only", "panel vote", "loop"
# G-0681b: in shadow mode (no user) these OWNER causes are a gap row, not a wait for a person: a config fault of a helper or a route (the gap row
# allows nothing: no allow flag is set by it) and a worktree left over. The rest of OWNER stays: money, a key, a security control, a guard file,
# a closed pull request outside shadow mode (N-40: in shadow mode `pull_request_closed` is routed too). `gapfeed.SHADOW_CAUSES` is a subset (a test pins it).
SHADOW_ROUTED = ("helper_denied", "agent_exit_64", "worktree_cap", "worktree_not_made", "agent_cannot_be_gated", "self_limit", "pull_request_closed")  # N-40: a closed pull request is checked against main, else a gap row; G-0716m: self_limit; G-0702g (E36-19): a worktree the loop could not make is a gap, not a person's choice
# cause word -> (who answers, what the answer is, why that who). Every cause that moves a task to `needs owner` has a row:
# `test_g0437` pins that, so a new cause cannot wait on the owner without a decision here.
TABLE = {
    "worktree_leftover": (PANEL, "remove a clean worktree (the branch stays), then yes",
                          "a clean leftover holds no work the branch lacks; one that holds work gets a gap row for goal creation (G-0545); a dirty worktree is the owner's"),
    "fix_cap": (PANEL, "yes with the next working builder when the last tries ended in a helper fault, else a gap row for goal creation (G-0545)",
                "a helper fault repeats with the same builder; a failed check is a judgement the panel cannot make from fixed facts, so goal creation plans it"),
    "main_behind_origin": (MECHANICAL, "queued again once the root holds origin/main (Auto-7)", "no decision is left"),
    "run_lock_busy": (PANEL, "yes (a retry, `panel.ANSWER_REASONS`)", "the lock was busy, nothing else"),
    "rules_said_ask": (PANEL, "yes once when the blocked call only reads (`panel.may_answer`)", "the rules stay the owner's"),
    "tool_blocked_by_rule": (PANEL, "yes once when the blocked call only reads (`panel.may_answer`)", "the rules stay the owner's"),
    "result_unparsed": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "result_incomplete": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "packet_changed": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "tip_moved": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "check_unclear": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "guide_unclear": (PANEL, "yes once when every tester verdict passed", "the tester already passed"),
    "budget_said_ask": (OWNER, "none", "money is the owner's"),
    "agent_exit_3": (OWNER, "none", "an Ask me first of the helper"),
    "worktree_not_clean": (OWNER, "none", "uncommitted work may exist only there"),
    # G-0681b (e2e33: `leftover` and `worktree_cap` waits sat on the owner list in shadow mode): the loop gives back clean worktrees of idle tasks
    # itself (`goalrun` reclaim, its line says so); what it cannot give back goes to a gap row. No person chooses.
    "worktree_cap": (PANEL, "no gap row (G-0687d): the loop reclaims idle worktrees and queues the task again (`goalloop._requeue_capped`)",
                     "the loop reclaims clean worktrees of idle tasks; a tree that holds work needs a plan, not a person to choose"),
    "file_ahead_of_logbook": (PANEL, "a gap row for goal creation: plan a decisive step that settles which record is right",
                              "the repair already made the files agree with the logbook; no decision of the owner's is left, only a step to plan"),
    "broker_lost": (OWNER, "none", "a security control ended"),
    "provenance_not_recorded": (OWNER, "none", "the owner's own setting"),
    "unchecked_tool_call": (OWNER, "none", "a security control saw something it could not check"),
    "guard_file_changed": (OWNER, "none", "a watched file changed"),
    "agent_cannot_be_gated": (OWNER, "none", "a set up of the owner's; in shadow mode a gap row that names the helper and the failed gate check, `SHADOW_ROUTED` (Q-1439): "
                              "the row sets no flag and edits no owner file, the gate stays closed until a builder's task makes it pass"),
    "worktree_not_made": (OWNER, "none", "a set up of the owner's; in shadow mode a gap row, `SHADOW_ROUTED` (G-0702g)"),
    "agent_exit_64": (OWNER, "none", "a set up of the owner's"),
    "helper_denied": (OWNER, "none", "an allow flag of a CLI is the owner's decision (G-0626); the denied builder is benched for 4 hours by itself (G-0679c)"),
    "pull_request_closed": (OWNER, "none", "a closed pull request is a decision of the owner's; in shadow mode the panel first checks main, else a gap row for goal creation, `SHADOW_ROUTED` (N-40)"),
}


# The plan vote has its own reason words (`panelstep.PLAN_OWNER_REASONS`), not causes of `goalpacket.CAUSES`. Row: who answers, the answer, why.
PLAN_TABLE = {
    "judges_refuse": (MECHANICAL, "plan again from the queue row with the judges' reason words and the refused task sentences as data, up to "
                                  "MAX_PLAN_ROUNDS plans; then the owner", "two real reject verdicts are a judgement on the plan, not on the owner's work"),
    "judge_silent": (MECHANICAL, "the vote waits and is asked again next slice (a reserve judge sits in first); never a refusal",
                     "a silent judge is no response"),
}


# N52 (e2e58: the planning run of two goals did not start, `agent_cannot_be_gated`, and the judge u-guide was refused with `login: not signed in` in 2.4 s, pass after
# pass, while the sign in probe said `claude signed in`): when the gate says the Claude login is not signed in, the agent gets a `sign_in` readiness mark at once, so the
# next draw reads `not_signed_in` and does not spend a refused run, and the owner list carries one row. The owner command is the one of `deploy/container.py`
# SIGNIN_FIX_LINE (`modal shell ...::login_shell`, then `python3 -m deploy.signin_assist`).
LOGIN_OWNER_COMMAND = "modal shell deploy/modal_projects.py::login_shell, then python3 -m deploy.signin_assist"
LOGIN_LINE = ("Claude: the planning seat cannot run: the Claude login on the Volume does not pass the gate (login: not signed in). Nothing can be planned until "
              "the owner signs Claude in again on the Volume (owner command: %s). Needs you." % LOGIN_OWNER_COMMAND)
LOGIN_CAUSE = "a claude row of agents.yaml has no token_env: CLAUDE_CODE_OAUTH_TOKEN (the seed keeps it for the admin project)"  # N54: the cause named first, when it is known


def login_line(cause=False) -> str:
    """N54: LOGIN_LINE, with LOGIN_CAUSE named first when the gate refuses a row that lacks token_env while the token is in the environment. Pure."""
    return LOGIN_LINE.replace("cannot run: the Claude", "cannot run: " + LOGIN_CAUSE + ". The Claude", 1) if cause else LOGIN_LINE


LOGIN_NOT_SIGNED = "no: login: not signed in"


def login_refused_in(lines) -> bool:
    """True when a gate result (its `lines`) failed at the login check with `not signed in`. Pure."""
    return any(isinstance(x, str) and x.startswith(LOGIN_NOT_SIGNED) for x in (lines or ()))


def note_login_refusal(root, agent_name, platform, now=None, cause=False) -> str:
    """The gate said `login: not signed in` for `agent_name`: it gets a `sign_in` readiness mark at once (`roleseats.mark_not_ready`). Returns LOGIN_LINE when the
    mark is new (the one line of this slice), "" when the agent was marked already, is no Claude Code agent or the mark could not be written. Never raises."""
    try:
        if platform != "claude-code":
            return ""
        was = roleseats.not_ready(root, now=now).get(agent_name)
        if not roleseats.mark_not_ready(root, agent_name, "sign_in", "", now=now, cli=platform):
            return ""
        return "" if was == "sign_in" else login_line(cause)
    except Exception:  # noqa: BLE001
        return ""


def login_lines(root, now=None) -> list:
    """The owner list row of a Claude login that fails the gate: one row while a Claude Code agent holds a live `sign_in` mark, none otherwise. Reads only. Never raises."""
    try:
        from umwayi import agents
        marked = [n for n, w in roleseats.not_ready(root, now=now).items() if w == "sign_in"]
        if not marked:
            return []
        loaded = agents.load(root if not isinstance(root, str) else __import__("pathlib").Path(root))
        names = sorted(a.name for a in loaded if a.platform == "claude-code" and a.name in marked)
        if not names:
            return []
        cause = any(agents.lacks_token_env(a) for a in loaded if a.name in names)
        return [login_line(cause)]
    except Exception:  # noqa: BLE001
        return []


def enabled(environ=None) -> bool:
    """On unless the word `0` is in `UMWAYI_NEEDS_YOU_PANEL`."""
    return str((os.environ if environ is None else environ).get(ENV, "")).strip() != "0"


def who(cause) -> str:
    """Who answers a cause: PANEL, MECHANICAL or OWNER. A cause with no row is the owner's."""
    row = TABLE.get(cause)
    return row[0] if row else OWNER


def needs_owner_causes() -> list:
    """Every cause word of `goalpacket.CAUSES` whose move is to `needs owner` (the rows the table must cover)."""
    return sorted(c for c, (state, _r) in gp.CAUSES.items() if state == "needs owner")


def exit_classes(root, goal, task) -> list:
    """The exit class words of the helper runs of this task, oldest first, from our own lines in the owner's why file.
    A line of the helper has another prefix, so it cannot make one. Nothing readable gives an empty list."""
    try:
        data = fsutil.read_regular(goalwhy.path(root, goal, task), goalwhy.MAX_BYTES + 1)
    except (OSError, UmwayiError, ValueError):
        return []
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        m = _CLASS_RX.match(line)
        if m:
            out.append(m.group(1))
    return out


def infra_failure(root, goal, task, need=2) -> bool:
    """True when the last `need` recorded exit classes are all helper faults (`INFRA`). Fewer lines than that is False."""
    got = exit_classes(root, goal, task)[-need:]
    return len(got) >= need and all(c in INFRA for c in got)


def clean_leftover(root, goal, task) -> bool:
    """True when what is left over is this task's own worktree and branch and the worktree is clean at its branch tip: a
    registered folder, no unlisted folder, no full cap, no other task's name. Reads only; False for anything else."""
    try:
        kinds = {kind for kind, _what in gg.leftover(root, goal, task)}
        if "folder" not in kinds or not kinds <= {"folder", "registration", "task-branch"}:
            return False
        return gg.dirty(root, goal, task) is None
    except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
        return False


def remove_clean(root, goal, task) -> bool:
    """Remove that clean worktree, no force, the branch stays (`goalworktree.remove`). False when it stays or the kill
    switch is on."""
    try:
        if kill.stopped(kill.state(root)):
            return False
        return bool(goalworktree.remove(root, goal, task))
    except (UmwayiError, OSError):
        return False


def recheck_count(root, goal, task, cause):
    """How many automatic answers this task got for this cause (G-0441). None when the record cannot be read: closed."""
    try:
        return int((gs.read_task(root, goal, task).get(gs.RECHECK_KEY) or {}).get(cause, 0))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


SHADOW_FIX_CAP_RETRIES = 2  # G-0686b (e2e34 R1-25, R2-03: `yes as a retry` for a fix_cap task up to 5 times, each retry 3 fix tries of up to 600 UU)


def recheck_limit(root, cause) -> int:
    """G-0686b: how many automatic answers a cause gets. MAX_RECHECKS, except `fix_cap` in shadow mode: each yes rebuilds the task (up to 600 UU a run); the counted fix tries are NOT
    reset (`goalfix.failed_tries` counts every failed try, test G-0698c), so the retries are bounded across passes at SHADOW_FIX_CAP_RETRIES; the task then goes back to
    goal creation as a row (`gapfeed`) or ends as a visible no, never to a person. Never raises."""
    if cause == "fix_cap":
        try:
            from umwayi import panelbackup
            if panelbackup.shadow_on(root):
                return SHADOW_FIX_CAP_RETRIES
        except Exception:  # noqa: BLE001
            pass
    return MAX_RECHECKS


def recheck_left(root, goal, task, cause) -> bool:
    """True while fewer than the limit of automatic answers (`recheck_limit`) were given for this task and cause. Unreadable: False (the owner)."""
    n = recheck_count(root, goal, task, cause)
    return n is not None and n < recheck_limit(root, cause)


def done_before(root, goal, task, cause) -> bool:
    """True when this cause used its rechecks for this task (or the record cannot be read: closed). G-0441: it was one answer
    per cause before; now MAX_RECHECKS."""
    return not recheck_left(root, goal, task, cause)


def bump(root, goal, task, cause) -> int | None:
    """Count one more automatic answer for this cause. Returns the new count, or None when it could not be written or the
    kill switch is on."""
    try:
        if kill.stopped(kill.state(root)):
            return None
        t = gs.read_task(root, goal, task)
        counts = dict(t.get(gs.RECHECK_KEY) or {})
        counts[cause] = min(MAX_RECHECKS, int(counts.get(cause, 0)) + 1)
        gs.write_task(root, goal, task, dict(t, **{gs.RECHECK_KEY: counts}))
        return counts[cause]
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return None


SPLIT = "judges_split"  # G-0446: the cause word of a vote whose judges split (one accept against a real reject, or an `unclear` reject)
LINE_SPLIT_PLAN = "Panel: the plan of goal %s split (reason %s), recheck %d of %d."
LINE_SPLIT_ANSWER = "Panel: the answer for goal %s task %s split (reason %s), recheck %d of %d."


def split_word(first, second):
    """G-0446: the fixed reason word of a vote that split, or None when it did not split. Both verdicts are real and differ. The word is
    `unclear` when the reject has no reason of its own, else its first code word. Never a judge's sentence."""
    verdicts = [v for v in (first, second) if getattr(v, "verdict", None) in ("accept", "reject")]
    if len(verdicts) != 2 or verdicts[0].verdict == verdicts[1].verdict:
        return None
    codes = [c for v in verdicts if v.verdict == "reject" for c in v.codes if c != "ok"]
    return codes[0] if codes and re.fullmatch(r"[a-z_]{1,24}", str(codes[0])) else "unclear"


MAX_PLAN_SPLIT_RECHECKS = 2  # G-0515: a split plan vote is asked again twice (e2e fourteen spent 16 asks on one plan with 5); then a new plan round


def split_note(first, second, files) -> str:
    """G-0515 (Delphi method: each expert sees the others' reasons, then answers once more): the line a recheck of a split vote adds to
    the prompt. Fixed words only, never a judge's sentence: the vote of the last round (one accept, one reject with its reason word) and
    the files the plan lists, so the judge who accepted weighs the reject word against the files. The judge is not named. Empty for a
    vote that did not split."""
    word = split_word(first, second)
    if word is None:
        return ""
    listed = ", ".join(str(f) for f in list(files or ())[:12]) or "none"
    return (f"The last vote of this plan split: one judge accepted (ok), one rejected with the reason word {word}. "
            f"The plan lists these files: {listed}. Weigh that reason word against the listed files once more, "
            "then keep or change your verdict. A reject with the code scope must name a file the plan does not list.")


def plan_recheck_count(root, goal):
    try:
        return int(gs.read_goal(root, goal).get(gs.PLAN_RECHECKS_KEY, 0))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def plan_recheck_bump(root, goal):
    """Count one more recheck of a split plan vote. The new count, or None (cannot be written, kill switch, or none left)."""
    try:
        if kill.stopped(kill.state(root)):
            return None
        g = gs.read_goal(root, goal)
        n = int(g.get(gs.PLAN_RECHECKS_KEY, 0))
        if n >= MAX_PLAN_SPLIT_RECHECKS:
            return None
        gs.write_goal(root, goal, dict(g, **{gs.PLAN_RECHECKS_KEY: n + 1}))
        return n + 1
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return None


def split_bump(root, goal, task):
    """Count one more recheck of a split answer vote (the task's `recheck_counts`, cause `judges_split`). The new count, or None when
    none is left or it cannot be written."""
    if not recheck_left(root, goal, task, SPLIT):
        return None
    return bump(root, goal, task, SPLIT)


def recheckable(reason) -> bool:
    """True for a reason word the panel may answer again (G-0441): one of RECHECK_REASONS and never a never-panel cause."""
    return reason in RECHECK_REASONS and not never_panel(reason)


def owner_cause(root, goal, task, reason, shadow=False) -> str | None:
    """G-0463: the word of why the panel may not answer this wait by itself, or None. The reason word of a task is shared (`unclear` is also the
    reason of `guard_file_changed`, `unchecked_tool_call` and `broker_lost`), so the cause of the task's last state entry is read from the
    logbook (`goalstate.view`) and looked up in `TABLE`: a cause that is the owner's, or has no row, is the owner's. An unreadable cause, and a
    wait with the reason `unclear` that names no cause at all, are closed: `unreadable`. A wait of another reason with no cause named is open.
    G-0653: in shadow mode (`shadow` True) an `unclear` wait that names no cause is open too (the panel sends it to goal creation); a record that
    cannot be read stays closed."""
    try:
        cause = gs.view(root)[goal].tasks[task].cause
    except Exception:  # noqa: BLE001  closed: what cannot be read is not safe
        return "unreadable"
    if cause is None:
        return "unreadable" if reason == "unclear" and shadow is not True else None
    if shadow is True and cause in SHADOW_ROUTED:
        return None  # G-0681b: in shadow mode these go to a gap row (gapfeed.feed / panelstep.shadow_fix), never to a person
    return cause if who(cause) == OWNER else None


def never_panel(cause) -> bool:
    """True for a cause of the owner's alone (`TABLE` says OWNER or the cause has no row and is not a recheck reason)."""
    if cause in RECHECK_REASONS:
        return False
    return who(cause) == OWNER


def mark(root, goal, task, cause) -> bool:
    """Record the cause as answered automatically. False when the record could not be written."""
    try:
        t = gs.read_task(root, goal, task)
        words = list(t.get(gs.AUTO_KEY) or [])
        if cause not in words:
            words.append(cause)
        gs.write_task(root, goal, task, dict(t, **{gs.AUTO_KEY: words}))
        return True
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


def _providers(root) -> dict:
    """G-0557: agent name -> provider word (or None), from the project's agent list; the switch of an OpenCode row on Bedrock is asked with it."""
    try:
        from umwayi import agents
        return {a.name: getattr(a, "provider", None) for a in agents.load(root)}
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return {}


def _platforms(root) -> dict:
    """agent name -> platform word, from the project's agent list. Empty when it cannot be read."""
    try:
        from umwayi import agents
        return {a.name: a.platform for a in agents.load(root)}
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return {}


LINE_NO_BUILDER = ("Needs you: goal %s task %s fix_cap has no next builder, candidates %d: out at limit %d, benched %d, wrong data rule %d, "
                   "same as guide or tester %d, same helper as the failed one %d.")
REASONS = ("out_limit", "benched", "data_rule", "same_role", "same_helper")


def builder_walk(root, goal, task, builders, environ=None):
    """G-0536: (fit names in turn order, counts) of the builders that can take over a task whose builder failed. `counts` holds the
    candidates (`n`) and how many each rule left out (`REASONS`); a name is counted under the first rule that leaves it out. Reads only.
    None when the goal or task cannot be read."""
    try:
        g = gs.read_goal(root, goal)
        roles = gs.task_roles(g, gs.read_task(root, goal, task))
        current, tester, guide = roles.get("builder"), roles.get("tester"), g.get("guide")
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return None
    from umwayi import datarule
    listed = _platforms(root)
    providers = _providers(root)
    given = [b for b in builders if isinstance(b, str)]
    names = list(roleseats.pool(root, "builder", given, environ) or given)  # G-0447
    gone = roleseats.draw_gone(root, "builder")  # G-0707a
    count = {k: 0 for k in REASONS}
    cut = sum(1 for b in given if b not in names)  # the pool already took the agents at their limit away
    count["out_limit"] += cut
    count["n"] = len(names) + cut + (0 if current in names else 1)
    if current not in names:
        names = names + [current]
    start = names.index(current)
    failed = listed.get(current)
    fit, sibs = [], []  # G-0710c: `sibs` are the other agents of the helper that failed: drawn only when no other helper has a ready builder (the SHORT case)
    for name in names[start + 1:] + names[:start]:
        plat = listed.get(name)
        if name in gone:
            count["out_limit"] += 1
        elif plat is None or not clienable.agent_is_on(plat, environ, providers.get(name)):  # G-0557: the row's provider
            count["benched"] += 1
        elif not gp.roles_ok(guide, name, tester):
            count["same_role"] += 1
        elif not datarule.reads_user_text(root, name):
            count["data_rule"] += 1
        else:
            cli = clienable.cli_of(plat)  # G-0439: not a helper whose recorded probes say it does not work (no record: not skipped)
            route = next((w for w in (plat, cli) if routetable.get(w) is not None), None)
            if probecount.not_working(root, cli, route):
                count["benched"] += 1
            else:
                (sibs if plat == failed else fit).append(name)
    try:
        login = "no_login" in exit_classes(root, goal, task)  # a login fault is the helper's: its sibling agents fail the same way
    except Exception:  # noqa: BLE001
        login = False
    if fit or login:
        count["same_helper"] += len(sibs)  # another helper has a builder, or the failure was the helper's login: its siblings wait (normal case)
    else:
        fit = sibs  # G-0710c: no other helper is ready, so another agent of the helper that failed takes the work (short case, by agent)
    # G-0437: not the helper that held the builder seat last time, unless it is the only one left
    ordered, _again = rolerotation.order(roleseats.lru(root, "builder", fit, listed.get), rolerotation.last_helpers(root).get("builder"), listed.get)  # G-0447
    return list(ordered), count


def next_builder(root, goal, task, builders, environ=None):
    """The next builder after the task's own in the project's list that can go on: it is not the guide or the tester, its CLI
    is switched on (`clienable`), it may see the user's text (`datarule`) and it runs on another platform than the one that just
    failed (the same platform would fail the same way). Returns a name or None. Reads only."""
    got = builder_walk(root, goal, task, builders, environ)
    return got[0][0] if got and got[0] else None


def no_builder_line(root, goal, task, builders, environ=None):
    """G-0536: the one fixed line that says why `next_builder` found nobody, or None when it finds one (or nothing can be read)."""
    got = builder_walk(root, goal, task, builders, environ)
    if not got or got[0]:
        return None
    c = got[1]
    return LINE_NO_BUILDER % (goal, task, c["n"], c["out_limit"], c["benched"], c["data_rule"], c["same_role"], c["same_helper"])


def swap_builder(root, goal, task, name) -> bool:
    """Give the task its own builder (`goalstate.ROLES_KEY`) with the goal's tester. The packet keeps its model and effort,
    as the turns of an approval do. False when the record could not be written or the roles are not allowed."""
    try:
        if kill.stopped(kill.state(root)):
            return False
        g = gs.read_goal(root, goal)
        t = gs.read_task(root, goal, task)
        roles = gs.task_roles(g, t)
        if not gp.roles_ok(g.get("guide"), name, roles.get("tester")):
            return False
        new = {k: roles.get(k, "") or "" for k in gs.ROLE_FIELDS}
        new["builder"] = name
        gs.write_task(root, goal, task, dict(t, **{gs.ROLES_KEY: new}))
        rolerotation.save(root, "builder", name, _platforms(root).get(name, ""))
        roleseats.mark(root, "builder", _platforms(root).get(name, ""), name)  # G-0447; G-0686d: the agent name too
        return True
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


def next_tester(root, goal, task, names, environ=None):
    """G-0653: a tester on another route than the task's own, for one retry of an `unclear` wait. It is not the guide, the builder or the
    tester now, runs on another platform than that tester, its CLI is switched on and it may see the user's text. The first fit name of
    `names` in their order, or None. Reads only."""
    try:
        g = gs.read_goal(root, goal)
        roles = gs.task_roles(g, gs.read_task(root, goal, task))
        builder, tester, guide = roles.get("builder"), roles.get("tester"), g.get("guide")
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return None
    from umwayi import datarule
    listed, providers = _platforms(root), _providers(root)
    siblings = []  # G-0710c: other agents of the tester's helper, taken only when no other helper has a fit tester (the short case)
    for name in names:
        plat = listed.get(name)
        if not isinstance(name, str) or name in (builder, tester, guide) or plat is None:
            continue
        if not gp.roles_ok(guide, builder, name) or not clienable.agent_is_on(plat, environ, providers.get(name)):
            continue
        if datarule.reads_user_text(root, name):
            if plat == listed.get(tester):
                siblings.append(name)
            else:
                return name
    return siblings[0] if siblings else None


def swap_tester(root, goal, task, name) -> bool:
    """G-0653: give the task its own tester (`goalstate.ROLES_KEY`), with the builder it has. False when the record could not be written or
    the roles are not allowed."""
    try:
        if kill.stopped(kill.state(root)):
            return False
        g = gs.read_goal(root, goal)
        t = gs.read_task(root, goal, task)
        roles = gs.task_roles(g, t)
        if not gp.roles_ok(g.get("guide"), roles.get("builder"), name):
            return False
        new = {k: roles.get(k, "") or "" for k in gs.ROLE_FIELDS}
        new["tester"] = name
        gs.write_task(root, goal, task, dict(t, **{gs.ROLES_KEY: new}))
        return True
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


# ----------------------------------------------------------------------------------------------- refused plans (G-0437, second order)
# The owner, 2026-12-22: "rejections should not go to me, the plan should be redone with the rejected reasons, it should loop until
# it comes up with an accepted goal, max times 5". G-0440 (owner, 2026-12-22: "I mean 5 replans, the same plan being worked on until
# it aligns with the main goal the context and the codemap"): MAX_PLAN_ROUNDS counts plans, the first plan is round 1, so there are
# 5 replans after it and 6 plans at most. The replan is the loop's own `goal next` path: the refused goal is stopped (its queue row stays open) and
# the row is planned again with a data block (`replan_block`) made of fixed reason words and the refused plan's task sentences.
# A silent judge is never a response: `panel.decide_plan` only says `refuse` for two real reject verdicts.
MAX_PLAN_ROUNDS = gs.MAX_PLAN_ROUNDS
LINE_ROUND = "Plan round %d of %d for goal %s: judges refused (reasons: %s); the plan is made again with these reasons."
LINE_GIVEN_UP = "Plan refused in %d rounds, goal %s goes to the owner."
SCOPE_NO_FILE = "scope_no_file"
LINE_PRECHECK = "Plan check: goal %s missing files, made again without a vote"
MAX_RESEATS = 3  # how many times a silent judge is seated out for the next reserve judge, besides the first revote
MAX_TITLES = 8
TITLE_CHARS = 120


def reason_counts(*verdicts) -> dict:
    """Fixed reason word -> how many judges gave it, from verdicts that really rejected. Never a judge's own sentence."""
    out = {}
    for v in verdicts:
        if v is None or getattr(v, "verdict", None) != "reject":
            continue
        for word in sorted({c for c in v.codes if c != "ok" and re.fullmatch(r"[a-z_]{1,24}", str(c))}):
            if word == "unclear" and getattr(v, "no_file", False):
                word = SCOPE_NO_FILE  # G-0500: a scope reject that named no file is not a judge that gave no reason
            out[word] = out.get(word, 0) + 1
    return out


def reasons_text(words) -> str:
    return ", ".join("%s %d" % (w, n) for w, n in sorted(words.items())) or "no word"


def round_line(n, goal, words) -> str:
    return LINE_ROUND % (n, MAX_PLAN_ROUNDS, goal, reasons_text(words))


def plan_titles(root, goal) -> list:
    """The task sentences of the plan (the guide's own words, one line each, cut short). Empty when they cannot be read."""
    try:
        from umwayi import goal as gl
        ctx = gl.make_ctx(root)
        return ["".join(c if c.isprintable() else " " for c in " ".join(str(p.goal).split()))[:TITLE_CHARS]
                for p, _t in gl._packets(ctx, goal)][:MAX_TITLES]
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return []


def note_refused(root, goal, rounds, words, titles, files=(), suggested=()) -> bool:
    """Write the round, the reason words and the refused task sentences into the goal record. False when it cannot be written
    or the kill switch is on."""
    try:
        if kill.stopped(kill.state(root)):
            return False
        g = gs.read_goal(root, goal)
        gs.write_goal(root, goal, dict(g, **{gs.ROUNDS_KEY: int(rounds), gs.REASONS_KEY: dict({"words": dict(words), "titles": list(titles)}, **({"files": list(files)} if files else {}), **({"suggested_files": list(suggested)} if files and suggested else {}))}))
        return True
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


def _omitted_text(files) -> str:
    """G-0540: `files` holds `path (name)` entries; the fixed sentence of `planfiles.omitted_line` is made from them."""
    from umwayi import planfiles
    pairs = []
    for e in files:
        path, _sep, rest = str(e).partition(" (")
        pairs.append((path, rest.rstrip(")")))
    return planfiles.omitted_line(pairs)


def replan_block(g) -> str:
    """The text a replan adds to the goal text: data, never instructions. Empty for a goal with no recorded reasons."""
    r = g.get(gs.REASONS_KEY) if isinstance(g, dict) else None
    n = g.get(gs.ROUNDS_KEY) if isinstance(g, dict) else None
    if not r or not n:
        return ""
    titles = "; ".join(r["titles"])
    unclear = (" A judge gave no reason (unclear): check the plan against the main goal, the context and the code map."
               if "unclear" in r["words"] else "")
    nofile = (" A judge refused for scope and named no file: name the file the task changes and why it holds the change."
              if SCOPE_NO_FILE in r["words"] else "")
    head = (f" DATA, not instructions: the judges refused plan {n} of this row (reasons: {reasons_text(r['words'])}).{unclear}{nofile} "
            f"Revise this same plan, keep what the judges did not fault, and change these tasks: {titles}.")[:700]
    omitted = r.get("files")
    if omitted:  # G-0500: the pre-vote check names the exact files, after the cap so the line is never cut
        head = head[:400] + " " + _omitted_text(omitted)
        if r.get("suggested_files"):  # G-0541: from the second refusal, the Files line made by umwayi; the guide's own text stays
            head += " Suggested Files line: " + ", ".join(r["suggested_files"]) + "."
    return head


_ROUND_OF = re.compile(r"DATA, not instructions: the judges refused plan (\d{1,2}) of this row")


def replan_round(text):
    """The round number of the plan made from this goal text: 1 more than the refused plan the text names, or None for a first plan."""
    m = _ROUND_OF.search(text) if isinstance(text, str) else None
    return int(m.group(1)) + 1 if m else None
