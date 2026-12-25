"""G-0682c: the web chat of a new user goes through the same path as `deploy/maingoal.py` talk.

Before this, one helper answered each chat message with no research, no `Sources:` check, no vote and no agree step, and a
`goal` line in its reply was saved at once. Now a chat turn does this (owner flow steps 1 and 6):

1. A project that already has code and no main goal yet is absorbed first (`deploy/absorb.py`: code map, bigger context, a draft
   with a Refactor module first). One fixed line (`ABSORB_LINE`) says so. The draft becomes the proposal of the turn.
2. Research is collected for a FIXED topic (`TOPIC`), never for the user's words: the user's text goes only to the project's own
   helpers (the helpers its data rule allows), never to a search service.
3. The lead helper answers the user from the stored research and must carry a `Sources:` line (`research.ask_checked`). It may
   propose a goal.
4. A proposed goal goes to three members (`maingoal.view_prompt`, `maingoal.parse_view`, each with `Sources:`), and
   `maingoal.agreed` gives the verdict. The goal is NOT saved. It is held in `.umwayi/chat-proposal.json` of the project's work
   folder with the exact text, the verdict and the views, for one day.
5. The goal is saved only when the user types `agree` and a proposal with a verdict is held. Then the reply carries the goal
   (`accountchat.send` saves the version) and `main-goal.md` is written in the work folder with the panel's part
   (`maingoal.with_verdict`). A `main-goal.md` that is there is backed up first (`umwayi/panelbackup.py`). If the backup or the
   write fails, nothing is saved.

The `ask` function and the clock are passed in, so a test runs with fakes and no network."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import secrets
import time
from pathlib import Path

from deploy import accountwire
from deploy import maingoal as _maingoal

TOPIC = ("how current efficient systems agree a project main goal with a user in a chat: requirements elicitation, "
         "confirm before write, human in the loop approval")  # fixed: no user text ever becomes a search query
PROPOSAL = ".umwayi/chat-proposal.json"
PROPOSAL_TTL_S = 24 * 3600
AGREE_WORD = "agree"
ABSORB_LINE = ("This project already has code, so the panel read it first: a code map and a bigger context are in place, and a "
               "draft main goal with a Refactor module first was made from them.")
AGREE_NONE_LINE = "There is no goal proposal with a panel verdict to agree with. Nothing was saved."
AGREED_LINE = "Agreed. The goal is saved, and main-goal.md was written in the project with the panel's verdict (%s)."
NEED_THREE_LINE = ("A main goal needs three different panel helpers that may see your text. This project has %d, so I answered "
                   "and no goal can be proposed.")
SHAPE_LINE = (f"The proposed goal is not in the shape of a main goal (it needs a `{_maingoal.MODULE_HEADING}` line that names one of its "
              "modules), so the panel did not vote on it. Ask again.")
NO_VERDICT_LINE = ("The panel does not say this can be built (two of three members must say yes or partly, and all three must "
                   "answer). The goal was not saved. Change it or answer what the members asked.")
VERDICT_LINE = "The panel's verdict: %s. Type agree to save this goal. Nothing is saved until you do."
WRITE_FAILED_LINE = "The goal could not be written to the project (%s). Nothing was saved."
SHAPE_NOTE = ("If you propose a goal, write it whole in this shape: the first line `# Main goal`, text on what the project is for, "
              "`## Where this ends` with lines that can each be checked, each module as a `## NAME` heading (the core first), "
              f"`{_maingoal.MODULE_HEADING}` with the name of the first module on the next line, then `## Context`. "
              "The goal is not saved by this line: three panel members vote and the user must type agree.")


def _now() -> float:
    return time.time()


def _today(now: float) -> str:
    return datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_agree(text) -> bool:
    return isinstance(text, str) and text.strip().strip(".!").lower() == AGREE_WORD


def _recent_lines(context) -> list:
    return ["%s: %s" % (m.get("role", "?"), " ".join(str(m.get("text", "")).split())[:400])
            for m in context.get("recent", [])[-10:] if isinstance(m, dict)]


# ---- the held proposal -------------------------------------------------------------------------------------------------

def _proposal_path(work) -> Path:
    return Path(work) / PROPOSAL


def hold(work, goal: str, names, views, verdict: str, now: float) -> None:
    from umwayi.fsutil import atomic_write
    record = {"at": now, "goal": goal, "sha": _sha(goal), "verdict": verdict, "names": list(names),
              "views": [{"feasible": v.feasible, "why": v.why, "change": list(v.change), "ask": list(v.ask)} for v in views]}
    path = _proposal_path(work)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"))


def drop(work) -> None:
    try:
        _proposal_path(work).unlink()
    except OSError:
        pass


def held(work, now: float):
    """The held proposal as a dict, or None when none is held, it is older than a day, its goal does not match its hash, or it is
    not readable. A held record never outlives its day: an approval is not reusable for ever."""
    from deploy import maingoal
    try:
        raw = _proposal_path(work).read_text(encoding="utf-8")
        rec = json.loads(raw)
        if not isinstance(rec, dict) or not isinstance(rec.get("goal"), str) or rec.get("sha") != _sha(rec["goal"]):
            return None
        if not isinstance(rec.get("at"), (int, float)) or now - rec["at"] > PROPOSAL_TTL_S or now < rec["at"] - 60:
            return None
        rec["views"] = [maingoal.View(v["feasible"], v["why"], tuple(v["change"]), tuple(v["ask"])) for v in rec["views"]]
        names = rec.get("names")
        if rec.get("verdict") not in ("yes", "partly") or not isinstance(names, list) or len(names) != 3 or len(rec["views"]) != 3:
            return None
        return rec
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---- the one safe writer of main-goal.md ------------------------------------------------------------------------------

def write_main_goal(work, rec, now: float) -> None:
    """Write `main-goal.md` in the work folder from a held proposal: the goal and the panel's part (`maingoal.with_verdict`),
    through `atomic_write`. A file that is there is backed up first (`panelbackup.backup`); a link or a failed backup raises and
    nothing is written. Raises OSError, `panelbackup.BackupError` or `maingoal.MainGoalError`."""
    from deploy import maingoal
    from umwayi import panelbackup
    from umwayi.fsutil import atomic_write
    base = Path(work)
    target = base / maingoal.FILE
    if target.is_symlink():
        raise OSError("main-goal.md is a link")
    text = maingoal.with_verdict(rec["goal"], rec["names"], rec["views"], rec["verdict"], _today(now),
                                 "The user typed agree in the chat of the project; the panel voted before that.")
    if len(text) > maingoal.MAX_FILE:
        raise maingoal.MainGoalError("the file would be too long")
    if target.exists():
        when = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).replace(tzinfo=None)
        panelbackup.backup(base, "file", maingoal.FILE, panelbackup.read_old(base, [maingoal.FILE]), "web chat",
                           "the user agreed a new main goal in the chat", when)
    atomic_write(target, text.encode("utf-8"))


# ---- one chat turn -----------------------------------------------------------------------------------------------------

def make_chat_reply(ask, root, agents, may_read, run=None, nonce=lambda: secrets.token_hex(8), clock=_now, environ=None,
                    search=None, build=None, search_agents=None):
    """A panel_reply(context) for `accountchat.send`. `ask(agent, prompt)` runs one helper (the helper path of the project, with
    the user's text allowed). `root` holds agents.yaml, units.yaml and the research store. `run` and `search` are passed to the
    research step (a fake in a test). `build` is the code map seam of `absorb.absorb`. `search_agents` are the names the research step may ask (None reads the roster). The context needs a `work_root` (the
    project's work folder); without one the turn answers but proposes and saves nothing."""
    from deploy import maingoal, researchstep
    from umwayi import research
    names = tuple(agents)
    env = os.environ if environ is None else environ

    def _reply(context) -> dict:
        now = clock()
        today = _today(now)
        work = context.get("work_root")
        recent = context.get("recent", [])
        last = recent[-1].get("text", "") if recent and isinstance(recent[-1], dict) else ""
        if is_agree(last):  # step 5: the user's own word. No helper is asked and no user text leaves the process.
            return _agree(work, now)
        allowed = tuple(n for n in names if may_read is not None and may_read(n) is True)
        if not allowed:
            return {"text": accountwire.NO_SAFE_HELPER_LINE, "goal": None}
        blocked = context.get("blocked_agents")
        if blocked is None:
            return {"text": accountwire.ALL_BLOCKED_LINE, "goal": None}
        usable = tuple(n for n in allowed if n not in blocked)
        if not usable:
            return {"text": accountwire.ALL_BLOCKED_LINE, "goal": None}
        lines = []
        draft = None
        if work and _is_dir(work):  # step 6
            draft = _absorb(work, today, build)
            if draft is not None:
                lines.append(ABSORB_LINE)
        researchstep.ensure(root, TOPIC, today, run=run, agents=search_agents, out=lambda *_a: None, environ=env, search=search)  # fixed topic only
        lead = usable[0]
        n = nonce()
        prompt = accountwire.panel_prompt(context, n).rstrip("\n") + "\n" + SHAPE_NOTE + "\n"
        if research.enabled(env):
            prompt = research.put_in(prompt, research.block(root, TOPIC, today))
        reply, ok, line = research.ask_checked(lambda p: ask(lead, p), prompt, root, TOPIC, today, env)
        if not ok:
            return {"text": "\n".join(lines + [line]).strip(), "goal": None}
        answer = accountwire.parse_panel_answer(reply, n)  # a ValueError is a failed turn (accountchat.send says so)
        lines.append(answer["text"])
        proposal = answer["goal"] or draft
        members = usable[:3]
        if proposal is None:
            return {"text": "\n".join(lines), "goal": None}
        if len(members) < 3:
            lines.append(NEED_THREE_LINE % len(members))
            return {"text": "\n".join(lines), "goal": None}
        try:
            maingoal.current_module(proposal)
        except maingoal.MainGoalError:
            lines.append(SHAPE_LINE)
            return {"text": "\n".join(lines), "goal": None}
        views = _vote(ask, root, members, proposal, _recent_lines(context), today, env, nonce, lines)
        verdict = maingoal.agreed(views)
        if verdict is None or not work:
            if work:
                drop(work)
            lines.append(NO_VERDICT_LINE)
            return {"text": "\n".join(lines), "goal": None}
        try:
            hold(work, proposal, members, views, verdict, now)
        except OSError:
            lines.append(WRITE_FAILED_LINE % "the proposal could not be held")
            return {"text": "\n".join(lines), "goal": None}
        lines.append(VERDICT_LINE % verdict)
        return {"text": "\n".join(lines), "goal": None}  # never saved before the user's agree

    return _reply


def _is_dir(path) -> bool:
    try:
        return Path(path).is_dir()
    except OSError:
        return False


def _absorb(work, today, build):
    """Absorb a project with code (and no main goal or draft yet). Returns the draft text when a draft was written, else None.
    Never raises: a fault is a project that is not absorbed."""
    try:
        from deploy import absorb, maingoal
        go, _why = absorb.due(work)
        if not go:
            return None
        result = absorb.absorb(work, today=today, out=lambda *_a: None, build=build)
        if not result.get("draft"):
            return None
        return (Path(work) / maingoal.DRAFT_FILE).read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None


def _vote(ask, root, members, goal, said, today, env, nonce, lines) -> list:
    """The three views. Each member reads the goal with the stored research and must carry a `Sources:` line. A member with no
    usable view counts as missing (`maingoal.agreed` then has no verdict). Notes go to `lines`."""
    from deploy import maingoal
    from umwayi import research
    views = []
    for name in members:
        n = nonce()
        box = {}

        def one(prompt, name=name, box=box):
            box["reply"] = ask(name, prompt)
            return box["reply"]

        prompt = maingoal.view_prompt(goal, said, n, research.block(root, TOPIC, today) if research.enabled(env) else "")
        _r, ok, line = research.ask_checked(one, prompt, root, TOPIC, today, env)
        view = maingoal.parse_view(box.get("reply", ""), n) if ok else None
        views.append(view)
        if not ok:
            lines.append("%s: %s" % (name, line))
        elif view is None:
            lines.append("%s: gave no view that could be read." % name)
        else:
            lines.append("%s: %s. %s" % (name, view.feasible, view.why))
            lines += ["  would change: %s" % c for c in view.change]
            lines += ["  asks you: %s" % q for q in view.ask]
    return views


def _agree(work, now) -> dict:
    from deploy import maingoal
    from umwayi import panelbackup
    rec = held(work, now) if work else None
    if rec is None:
        return {"text": AGREE_NONE_LINE, "goal": None}
    try:
        write_main_goal(work, rec, now)
    except (OSError, panelbackup.BackupError, maingoal.MainGoalError) as e:
        return {"text": WRITE_FAILED_LINE % type(e).__name__, "goal": None}
    drop(work)
    return {"text": AGREED_LINE % rec["verdict"], "goal": rec["goal"]}
