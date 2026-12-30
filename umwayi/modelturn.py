"""The models of an OpenCode agent take turns (the owner, 2026-12-12: "have it change across the free multiple models
when one is used up", and "ensure notes are taken so when another model takes over it knows where to start from").

`umwayi/agents.py` never writes a file itself (a test holds it to that), so what is written for the turn is here:
which model said today that its usage limit is reached (`.umwayi/models-used-up.json`), the handover note for the model
that takes over (`.umwayi/handover/NAME.md`), and one line in a worktree's `info/exclude` that keeps the working model's
own notes file out of git. An agent is read through its `name`, `model`, `models` and `workdir` only.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from umwayi import headroom, kill, limitwindows

MODELS_USED_UP = "models-used-up.json"  # in the root's state folder: which model said its limit is reached, and the epoch it is tried again (G-0456; an old file holds a day)


def _used_up(root) -> dict:
    """{agent name: {model: return epoch, or an old day word}} from the state folder; an empty dict when the file is missing or not in shape."""
    try:
        path = Path(root) / kill.STATE_DIR / MODELS_USED_UP
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _now(now) -> float:
    return time.time() if now is None else now


def _until_of(value) -> int:
    """The return epoch of one stored value: an epoch (G-0456) or an old day word (until the end of that day). Anything else: long past."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return limitwindows.end_of_day(value) if isinstance(value, str) else 0


def _alive(value, now, today) -> bool:
    """True while the model is out: its return time has not passed. An old day word equal to `today` is out too."""
    if isinstance(value, str) and value == today:
        return True
    return _until_of(value) > now


def _marked(root, agent) -> dict:
    marked = _used_up(root).get(agent.name)
    return marked if isinstance(marked, dict) else {}


def model_now(root, agent, today: str, now=None) -> str | None:
    """The model an OpenCode agent uses now: the first of `model` and `models` that is not out (G-0456: its return time has not passed).
    A model whose time passed is back, and its next run is the probe. When every one is out, the first again."""
    marked, t = _marked(root, agent), _now(now)
    for m in (agent.model, *agent.models):
        if not _alive(marked.get(m), t, today):
            return m
    return agent.model


def all_used_up(root, agent, today: str, now=None) -> bool:
    """True when every model of the agent is out now. Reads only."""
    try:
        marked, t = _marked(root, agent), _now(now)
        models = [m for m in (agent.model, *agent.models) if isinstance(m, str) and m]
        return bool(models) and all(_alive(marked.get(m), t, today) for m in models)
    except Exception:  # noqa: BLE001  unreadable state never refuses a run
        return False


def back_at(root, agent, today: str, now=None):
    """The earliest return epoch among the models of an agent whose models are all out now, else None. Reads only."""
    try:
        if not all_used_up(root, agent, today, now):
            return None
        marked = _marked(root, agent)
        return min(_until_of(marked.get(m)) for m in (agent.model, *agent.models) if isinstance(m, str) and m)
    except Exception:  # noqa: BLE001
        return None


HELPER_LINE = "Helper %s: every free model is used up until %s, the next helper takes the seat."


def mark_helper_limit(root, agent, today: str, now=None) -> bool:
    """G-0448 (the owner, 2026-12-22: "when all models are spent then move on to another helper"), G-0456: when every listed model of the agent
    is out, its helper (platform word) and the agent are written into the records every role draw reads (`umwayi/roleseats.py`,
    `.umwayi/helpers-at-limit.json`, `.umwayi/judges-at-limit.json`) until the EARLIEST return time of its models. True when they were written."""
    try:
        until = back_at(root, agent, today, now)
        if until is None:
            return False
        from umwayi import roleseats
        marked = bool(roleseats.mark_helper(root, agent.platform, until=until, now=now) and roleseats.mark_out(root, agent.name, until=until, now=now))
        if marked:
            headroom.reset(root, agent.platform, until=until, now=now)  # G-0546
        return marked
    except Exception:  # noqa: BLE001  unreadable state never refuses a run
        return False


def mark_helper_after_judge_limit(root, agent_name: str, until, today: str, now=None) -> bool:
    """G-0465: a JUDGE run of `agent_name` ended with a usage limit and the agent is marked out until `until`. When every model of the agent is
    out (`back_at`), or no other agent of its helper is free (each is in the judge record), the helper (platform word) is written into the
    helper record with the same return time, so every role draw skips it until then. True when written. Never raises."""
    try:
        from pathlib import Path
        from umwayi import agents, roleseats
        t = _now(now)
        if not isinstance(until, (int, float)) or until <= t:
            return False
        loaded = agents.load(Path(root))
        me = agents.find(loaded, agent_name)
        spent = back_at(root, me, today, t) is not None
        if not spent:
            gone = roleseats.out_today_names(root, now=t) | {agent_name}
            spent = all(a.name in gone for a in loaded if roleseats.helper_key(a) == roleseats.helper_key(me))  # n57: the Bedrock route is its own helper
        marked = bool(spent and roleseats.mark_helper(root, roleseats.helper_key(me), until=int(until), now=t))
        if marked:
            headroom.reset(root, roleseats.helper_key(me), until=int(until), now=t)  # G-0546
        return marked
    except Exception:  # noqa: BLE001  unreadable state never refuses a run
        return False


def note_usage_limit(root, agent_name: str, today: str, platform=None, text="", now=None) -> bool:
    """G-0449, G-0456: a run of any role (builder, tester, guide, judge) ended with a usage limit: the agent is written into the record that
    every role draw reads until the time its message names, else its helper's window; a probe that fails again waits one hour. True when written."""
    try:
        from umwayi import roleseats
        t = _now(now)
        roleseats.log_limit_text(root, agent_name, text, t)
        marked = bool(roleseats.mark_out_shared(root, agent_name, until=limitwindows.parse_reset(text, t), now=t, window=limitwindows.window_s(platform, t), text=text))  # G-0686d: the quota is shared by the agents of one login and model; G-0710c: the text says whether the quota is of one model
        if marked and platform:  # G-0546: the window is restored at the return time
            headroom.reset(root, platform, until=roleseats.read_until(root, roleseats.LIMIT_FILE, "names").get(agent_name), now=t)
        return marked
    except Exception:  # noqa: BLE001
        return False


def note_helper_limit(root, platform, text="", now=None) -> bool:
    """G-0532: the whole helper (every agent of its platform) is at its usage limit until the time the message names, else its window.
    Used for Claude Code, whose one login serves all its agents. True when written."""
    try:
        from umwayi import roleseats
        t = _now(now)
        marked = bool(roleseats.mark_helper(root, platform, until=limitwindows.parse_reset(text, t), now=t, window=limitwindows.window_s(platform, t)))
        if marked:
            headroom.reset(root, platform, until=roleseats.read_until(root, roleseats.HELPER_FILE, "helpers").get(platform), now=t)
        return marked
    except Exception:  # noqa: BLE001
        return False


def _switch_run_ids(root, agent_name: str) -> tuple:
    """(the latest budget run id of the agent or None, the supervised run id or None). Reads only, never raises."""
    bud, sup = None, None
    try:
        from umwayi import budget, logbook
        try:
            sup = logbook.supervised_run(root)
        except Exception:  # noqa: BLE001  no supervised id then
            sup = None
        try:
            led = budget.read_ledger(root)
            for run in led.reserves:
                if getattr(led.reserves[run], "agent", None) == agent_name:
                    bud = run
        except Exception:  # noqa: BLE001  no ledger then, the switch is still written with the other id
            pass
    except Exception:  # noqa: BLE001  never break the mark for the log
        pass
    return bud, sup


def _log_model_switch(root, agent, old: str, new: str, today: str) -> None:
    """One logbook entry for a switch from `old` to `new`, with the run id and both model names only.

    Best effort: a logbook that cannot be written changes nothing. Never holds the prompt or the handover note.
    """
    try:
        if not (isinstance(old, str) and isinstance(new, str) and old and new and old != new):
            return
        for text in (old, new):
            if not text.isprintable() or text != text.strip() or "\n" in text or "\r" in text:
                return
        name = getattr(agent, "name", "")
        if not (isinstance(name, str) and name and name.isprintable()):
            return
        bud, sup = _switch_run_ids(root, agent.name)
        run_id = bud or sup
        if not isinstance(run_id, str) or not run_id or run_id != run_id.strip():
            return
        if not run_id.isprintable() or "\n" in run_id or "\r" in run_id:
            return
        from umwayi import logbook
        if sup and bud and sup != bud:
            added = f"Agent {name}: model switch from {old} to {new} (run {bud}; supervised run {sup})"
        else:
            added = f"Agent {name}: model switch from {old} to {new} (run {run_id})"
        checked = f"the model {old} reached its usage limit; the run continues with {new}"
        entry = logbook.Entry(today, "umwayi agent run", added, checked,
                              "The prompt and the conversation are not written to the logbook.")
        logbook.append(root, entry)
    except Exception:  # noqa: BLE001  the mark stands even when the logbook cannot be written
        return


def mark_used_up(root, agent, model: str, today: str, until=None, now=None, text="") -> bool:
    """Write down that `model` of `agent` said its usage limit is reached: it is out until `until`, else the time the message `text` names, else
    its helper's window (G-0456); a model that was out before and fails again waits one hour. False when it could not be written: the next run
    then tries that model again, and nothing else is lost."""
    t = _now(now)
    try:
        from umwayi import roleseats
        roleseats.log_limit_text(root, agent.name, text, t)
    except Exception:  # noqa: BLE001  the audit note never stops a mark
        pass
    try:
        before = model_now(root, agent, today, t)  # the working model before this mark
    except Exception:  # noqa: BLE001  then no switch is logged; the mark is still written
        before = None
    try:
        data = _used_up(root)
        mine = data.get(agent.name) if isinstance(data.get(agent.name), dict) else {}
        again = model in mine
        if until is None:
            until = limitwindows.until_for(getattr(agent, "platform", None), text, t, again=again)
        keep = {m: v for m, v in mine.items() if m in (agent.model, *agent.models) and (_alive(v, t, today) or _until_of(v) > t - limitwindows.RETAIN_S)}
        keep[model] = int(until)
        data[agent.name] = keep
        folder = Path(root) / kill.STATE_DIR
        if folder.is_symlink() or not folder.is_dir():
            return False
        tmp = folder / (MODELS_USED_UP + ".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        os.replace(tmp, folder / MODELS_USED_UP)
    except (OSError, ValueError, TypeError):
        return False
    try:
        after = model_now(root, agent, today, t)
        if before == model and after != model:  # only the working model's limit moves the run to another model
            _log_model_switch(root, agent, model, after, today)
    except Exception:  # noqa: BLE001  the mark stands even when the switch cannot be logged
        pass
    return True


NOTES_FILE = ".umwayi-notes.md"  # in a task's working folder: the working model's own notes for the model that takes over
HANDOVER_DIR = "handover"  # in the root's state folder: what umwayi saw when a model was stopped by its usage limit
MAX_NOTES = 4000
NOTES_ASK = ("\n\nKeep notes as you work, so that another model can take over if you are stopped: after each finished "
             f"step, write in the file {NOTES_FILE} of the working folder what is done and what is next, in a few short "
             "lines. Never commit that file.")


def _changed_in(root, workdir: str) -> str:
    """The files of a task's worktree that are changed or new and not committed, at most 60 lines, through the fixed
    `status` command of `goalgit`. An empty text for a folder that is not a worktree of the root, or when git fails."""
    try:
        from umwayi import goalgit as gg
        st = gg.run_git("status", root, worktree=workdir)
        if not st.ok:
            return ""
        rows = [row for row in st.out.decode("utf-8", errors="replace").split("\x00") if row.strip()]
        return "\n".join(rows[:60])
    except Exception:  # noqa: BLE001  a note with no file list is still a note
        return ""


def _notes_of(workdir: str) -> str:
    try:
        path = Path(workdir) / NOTES_FILE
        if path.is_symlink() or not path.is_file():
            return ""
        return path.read_text(encoding="utf-8", errors="replace")[:MAX_NOTES].strip()
    except OSError:
        return ""


def handover_note(root, agent, model: str, when: str) -> str:
    """The note for the model that takes over (the owner, 2026-12-12: "ensure notes are taken so when another model takes
    over it knows where to start from or continue from"). It says which model was stopped, what the working folder
    holds that is not committed, and the stopped model's own notes when it kept some. Reads only."""
    changed, notes = _changed_in(root, agent.workdir), _notes_of(agent.workdir)
    lines = [f"Handover note from umwayi, {when}.",
             f"Another model ({model}) began this very task and was stopped when its usage limit was reached. You take over.",
             "Do not start again. First look at what is already there, then go on from where it stopped."]
    lines.append("Files in the working folder that are changed or new and not committed (git status):\n" + changed
                 if changed else "The working folder shows no change that is not committed (or it is not a task's worktree).")
    lines.append(f"The notes the stopped model kept in {NOTES_FILE}:\n{notes}" if notes else
                 f"The stopped model kept no notes in {NOTES_FILE}.")
    return "\n".join(lines)


def keep_handover(root, agent, note: str) -> bool:
    """The note also goes to the root's state folder, one file an agent, so the owner can read what was handed over."""
    try:
        folder = Path(root) / kill.STATE_DIR / HANDOVER_DIR
        if folder.is_symlink() or (Path(root) / kill.STATE_DIR).is_symlink() or not (Path(root) / kill.STATE_DIR).is_dir():
            return False
        folder.mkdir(exist_ok=True)
        (folder / f"{agent.name}.md").write_text(note + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def _exclude_path(workdir: str):
    """The `info/exclude` of the git repository that `workdir` is the top of, or None. A worktree's `.git` is a file that
    names its git folder, and that folder's `commondir` names the shared one. Reads two small files."""
    git = Path(workdir) / ".git"
    try:
        if git.is_dir():
            return git / "info" / "exclude"
        if git.is_symlink() or not git.is_file() or git.stat().st_size > 4096:
            return None
        first = git.read_text(encoding="utf-8").splitlines()[0]
        if not first.startswith("gitdir: "):
            return None
        folder = (Path(workdir) / first[len("gitdir: "):].strip()).resolve()
        common = folder / "commondir"
        if common.is_file() and common.stat().st_size <= 4096:
            folder = (folder / common.read_text(encoding="utf-8").strip()).resolve()
        return folder / "info" / "exclude"
    except (OSError, ValueError, IndexError):
        return None


def _exclude_notes(workdir: str) -> None:
    """The notes file never shows in `git status` of a task's worktree: one line in the repository's info/exclude.
    The line is only added at the end, as bytes: what was there is not decoded, not rewritten and keeps its line ends."""
    try:
        path = _exclude_path(workdir)
        if path is None or path.is_symlink():
            return
        line = ("/" + NOTES_FILE).encode("ascii")
        data = path.read_bytes() if path.is_file() else b""
        if line not in data.splitlines():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as f:
                f.write((b"" if data.endswith(b"\n") or not data else b"\n") + line + b"\n")
    except OSError:
        return
