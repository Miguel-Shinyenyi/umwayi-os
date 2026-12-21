"""The open task rows of a seeded queue go through goal creation (the owner, 2026-12-20, G-0368).

After the helpers got the context and the code map (`deploy/seedgoal.py`) and the main goal went through main goal creation, the
queue rows the owner already wrote are put through the same door that every row uses: `goal next`, which makes one planning goal
from the oldest open task row (`umwayi/goal.py`, `next_goal`). No second mechanism is built here. This module only decides how
many times that command is started in one slice, records what it did, and prints fixed lines.

  * `mark(root)` is called by the seed when it wrote the queue file or changed the main goal. It writes `.umwayi/queue-pending`
    (the day only, no row text). The driver runs `step` before Boot starts the first goal.
  * `step(...)` starts `goal next` at most `MAX_ROWS` times (10), oldest row first, and fewer when the day's cap or the time
    share of the slice (a third of it) is used. Each start is a planning goal that waits for its plan to be vetted by the
    panel; nothing is approved here. The row each start planned from is read from the line `goal next` prints
    (`Planning from queue row Q-...`) and recorded as the row id and the sha256 of its title in `.umwayi/queue-pushed.json`.
    A row already recorded with the same title is never counted twice. The marker stays while rows remain, so the next slice
    goes on; it is removed when `goal next` has no row left to plan from.
  * A step that cannot run (the main goal push failed, the cap leaves no room, no guide, a fault) prints ONE line, keeps the
    marker and never stops the slice. `UMWAYI_SEED_QUEUE=0` turns it off.

`queue.md` is read and never written here. The row text goes to no helper from this file: `goal next` gives a helper only what
the data rule of that helper allows. This module starts no process (the driver passes the start seam in) and imports no network
library.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

MARK = ".umwayi/queue-pending"
LEDGER = ".umwayi/queue-pushed.json"
MAX_ROWS = 10  # planning goals started from rows in one slice
PLAN_UU = 20  # what one planning goal can cost (the plan budget of `goal next`), counted against the day's cap
PER_ROW_MIN_S = 300  # a start is not made with less time than this left of the queue share of the slice
PER_ROW_MAX_S = 1800  # one start never runs longer than this
_ROW = re.compile(r"Planning from queue row (Q-(?:[A-Z]+)?[0-9]+)\.")

LINE_PUSHED = "Queue: %d open tasks pushed through goal creation from the seed (ids %s)."
LINE_MORE = "Queue: about %d open task rows remain, the next slice goes on."
LINE_DONE = "Queue: no open task row is left to plan from, the seeded rows are all through goal creation."
LINE_WAITS_GOAL = "Queue: the seeded rows wait until the main goal is pushed through main goal creation (%s)."
LINE_NO_GUIDE = "Queue: no guide is named for this project, the seeded rows wait."
LINE_NO_ROOM = "Queue: the day's cap leaves no room for a planning goal, the seeded rows wait for the next slice."
LINE_CAP_COUNTED = "Queue: the day cap is counted, not enforced (limits paused until %s)."  # G-0430: the owner's limits pause covers this gate too
LINE_NO_TIME = "Queue: the time share of this slice is used, the seeded rows go on at the next slice."
LINE_REPEAT = "Queue: goal next came back to row %s that was pushed already, the rest wait for the next slice."
LINE_FAILED = "Queue: the seeded rows were not pushed (%s). They are tried again at the next slice."


def _sha(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.chmod(0o600)
    os.replace(temp, path)


def mark(root, today=None) -> bool:
    """Seed side: ask for the push of the open task rows at the next slice. True when the marker was written."""
    try:
        day = today or __import__("datetime").date.today().isoformat()
        _write(Path(root) / MARK, day + "\n")
        return True
    except OSError:
        return False


def pending(root) -> bool:
    path = Path(root) / MARK
    return path.is_file() and not path.is_symlink()


def _clear(root: Path) -> None:
    try:
        (root / MARK).unlink()
    except OSError:
        pass


def ledger(root) -> dict:
    """{row id: sha256 of the title} of the rows pushed so far. An unreadable file is an empty record."""
    try:
        data = json.loads((Path(root) / LEDGER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


def _titles(root) -> dict:
    from umwayi import taskqueue
    return {r.id: r.title for r in taskqueue.open_tasks(Path(root)) if not taskqueue.asks_the_owner(r.title)}


def remaining(root, done: dict, titles: dict | None = None) -> int:
    """Open task rows the record does not hold with their present title (a changed title counts again)."""
    titles = _titles(root) if titles is None else titles
    return sum(1 for rid, title in titles.items() if done.get(rid) != _sha(title))


# G-0374 (G-0345 point 3, Q-1037): the child that starts `goal next` gets these names and no others, not the whole environment of the
# driver. The words of the run itself (PATH, HOME, the locale), the folders `gh` and git read, the token names the caller gives
# (`deploy/container.py` CHILD_TOKEN_NAMES: the GitHub token the goal push and the claim need, the one subscription token a CLI
# takes; this file names no token), and the `UMWAYI_` words of ours. Any other name, a key of another service among them, stays
# behind. A name of ours that looks like a secret is dropped even so.
CHILD_ENV_NAMES = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "TERM", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                   "XDG_CACHE_HOME", "GH_CONFIG_DIR", "GH_HOST", "MODAL_IS_REMOTE", "PYTHONDONTWRITEBYTECODE")
_SECRET_WORDS = ("KEY", "SECRET", "PASSWORD", "TOKEN")


def child_env(environ, tool, token_names=()) -> dict:
    """The environment of the `goal next` child: the allowed names that are set (CHILD_ENV_NAMES and `token_names`), PYTHONPATH =
    `tool`, and every `UMWAYI_` name whose own text holds no secret word. Never raises."""
    allowed = set(CHILD_ENV_NAMES) | set(token_names)
    env = {}
    for name, value in dict(environ or {}).items():
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        if name in allowed or (name.startswith("UMWAYI_") and not any(w in name for w in _SECRET_WORDS)):
            env[name] = value
    env["PYTHONPATH"] = tool
    return env


def start_argv(root: str, guide: str) -> list:
    import sys
    return [sys.executable, "-m", "umwayi", "--root", str(root), "goal", "next", "--guide", guide,
            "--plan-budget-uu", str(PLAN_UU)]


def step(root, out=print, *, run, guide_of, cap_uu, spent_uu, kill_stopped=False, stop_asked=False, main_word="none",
         budget_s=None, mono=time.monotonic, titles_of=None, environ=None, today=None, spent=None) -> str:
    """Push the open task rows of a seeded queue. A fixed word: `none` (no marker), `off`, `stopped`, `waits`, `no_guide`,
    `no_room`, `no_time`, `pushed`, `done` or `failed`. Never raises. `run(argv, timeout_s)` is the start seam and returns
    (exit code, the text the command printed); a test passes a fake. `spent` (G-0376): a list that gets 1 for each `goal next` start."""
    root = Path(root)
    try:
        if not pending(root):
            return "none"
        if str((environ if environ is not None else os.environ).get("UMWAYI_SEED_QUEUE", "")).strip() != "1":  # G-0375: off until the owner turns it on
            return "off"
        if kill_stopped or stop_asked:
            return "stopped"
        if main_word in ("no_panel", "failed"):
            out(LINE_WAITS_GOAL % main_word)
            return "waits"
        titles = (titles_of or _titles)(root)
        done = ledger(root)
        left = remaining(root, done, titles)
        if left <= 0:
            _clear(root)
            out(LINE_DONE)
            return "done"
        guide = guide_of(root)
        if guide is None:
            out(LINE_NO_GUIDE)
            return "no_guide"
        from umwayi import goalgrow
        paused = goalgrow.limits_pause(environ, today)  # G-0430: None when the limits are enforced, else the last day of the pause
        if paused is not None:
            out(LINE_CAP_COUNTED % (paused or "an unknown day"))
            allowed = MAX_ROWS
        else:
            room = 0 if spent_uu is None else max(0, (cap_uu - spent_uu) // PLAN_UU)
            allowed = min(MAX_ROWS, room)
        if allowed <= 0:
            out(LINE_NO_ROOM)
            return "no_room"
        began = mono()
        pushed, exhausted, repeat = [], False, None
        while len(pushed) < allowed:
            used = mono() - began
            share = None if budget_s is None else budget_s - used
            if share is not None and share < PER_ROW_MIN_S:
                break
            if spent is not None:
                spent.append(1)
            code, text = run(start_argv(str(root), guide), min(PER_ROW_MAX_S, share) if share is not None else PER_ROW_MAX_S)
            found = _ROW.search(text or "")
            if found is None:
                if "no open task row" in (text or ""):
                    exhausted = True  # `goal next` says there is no row left to plan from
                    break
                if pushed:
                    out(LINE_PUSHED % (len(pushed), ", ".join(pushed)))
                out(LINE_FAILED % ("goal next ended with code %s" % code))
                return "pushed" if pushed else "failed"
            rid = found.group(1)
            sha = _sha(titles.get(rid, ""))
            if done.get(rid) == sha:
                repeat = rid
                break
            done[rid] = sha
            pushed.append(rid)
            _write(root / LEDGER, json.dumps(done, sort_keys=True) + "\n")
        if pushed:
            out(LINE_PUSHED % (len(pushed), ", ".join(pushed)))
        if repeat is not None:
            out(LINE_REPEAT % repeat)
        if exhausted:
            if not pushed:
                out(LINE_DONE)
            _clear(root)
            return "pushed" if pushed else "done"
        more = remaining(root, done, titles)
        if more <= 0:
            _clear(root)
            return "pushed" if pushed else "done"
        if not pushed and repeat is None:
            out(LINE_NO_TIME)
            return "no_time"
        out(LINE_MORE % more)
        return "pushed" if pushed else "failed"
    except Exception as error:  # noqa: BLE001  a fault here never stops the slice
        try:
            out(LINE_FAILED % type(error).__name__)
        except Exception:  # noqa: BLE001
            pass
        return "failed"
