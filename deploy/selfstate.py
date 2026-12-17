"""Q-0806: publish the self build's live state for the admin page, and take its queue tasks (a deploy file).

The web app cannot read a running container's disk. So the slice of the self project runs this publisher as a thread:
every 10 seconds it writes one file, `selfstate.json`, into a folder on a Volume that the web app also mounts
(`UMWAYI_SELF_STATE_DIR`). The file holds the board, the goal tree, the queue (private rows too), the driver, the
day's calls, the open pull requests and a `written` stamp. The page reads it; a file older than 60 seconds reads as
"the self build is not running". "Live" therefore means about 10 seconds old.

The page may add a queue task. The web app cannot run the queue command in the container either, so it appends a
line to `selfinbox.jsonl` in the same folder. Each tick the publisher moves the inbox aside (one rename, so a line
the web app appends meanwhile lands in a new file), checks every title again, and runs the queue's own add command
(`accountwire.queue_add`, a fixed argument list, never a shell) in the self root. The results show on the page.

Never published: any file's raw text beyond what `umwayi/selfview.py` already cuts, any key, any token. The file is
written through a temporary name and a rename (a reader sees the old file or the new one, never half), has mode 600
and stays under 1 MiB: when it is too large the board and queue are cut until it fits. A failing tick (a bad file,
a failing pull request provider) never stops the thread: the next tick tries again. This file starts no program
and names no token: the pull request field says `gh not available` unless the wiring passes a `prs` provider.

Cooperative: whoever can write the Volume can write a state file. The limits page says so.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from deploy import accountwire
from umwayi import budget, fsutil, goalgrow, selfview

ENV_DIR = "UMWAYI_SELF_STATE_DIR"
INTERVAL_S = 10
STATE_FILE = selfview.STATE_FILE
INBOX_FILE = "selfinbox.jsonl"
INBOX_WORK = "selfinbox.work"
MAX_BYTES = selfview.MAX_STATE_BYTES
MAX_INBOX_BYTES = 64 * 1024
MAX_INBOX_LINES = 64
PER_TICK = 10
GH_MISSING = "gh not available"
MAIN_GOAL_STATE = "main-goal-state.json"  # the grow runner's day file in the home (deploy/maingoal.py)
KEPT_RESULTS = 20


def _prs(provider):
    """The recent pull requests as a list, or the fixed line when no provider is set or it fails.

    The file starts no program (a guard in tests/test_modal_projects.py lists the files that do), so the list comes
    from `provider()` when the wiring passes one, else from the extras file the page already reads."""
    if provider is None:
        return GH_MISSING
    try:
        found = provider()
    except Exception:  # a failing provider must not stop the tick
        return GH_MISSING
    if not isinstance(found, list):
        return GH_MISSING
    return [{"n": row.get("number", row.get("n")), "title": row.get("title"), "state": str(row.get("state", "")).lower()}
            for row in found if isinstance(row, dict)]


def _calls(home, today):
    """(calls today, the day's limit) from the grow runner's day file, or (None, limit) when it is not today's."""
    try:
        data = json.loads(Path(home, MAIN_GOAL_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, goalgrow.MAX_CALLS_PER_DAY
    if not isinstance(data, dict) or data.get("day") != today:
        return 0 if isinstance(data, dict) else None, goalgrow.MAX_CALLS_PER_DAY
    calls = data.get("calls_today")
    return (calls if isinstance(calls, int) and not isinstance(calls, bool) else None), goalgrow.MAX_CALLS_PER_DAY


def _budget_lines(work, today):
    try:
        _code, lines = budget.status(Path(work), today, today)
    except Exception:  # noqa: BLE001  a budget that cannot be read leaves the lines out
        return []
    return [line for line in lines][: selfview.MAX_BUDGET_LINES]


def collect(work, home, environ, now, today, inbox_results=(), prs=None) -> dict:
    """The whole published bundle for one tick."""
    extras = {
        "driver": "running",  # this thread lives inside the running driver, so it is running while it writes
        "prs": _prs(prs),
        "budget_lines": _budget_lines(work, today),
        "inbox": list(inbox_results)[-KEPT_RESULTS:],
    }
    extras["calls_today"], extras["calls_limit"] = _calls(home, today)
    return selfview.bundle_of_root(work, extras=extras, written=now)


def _shrunk(bundle) -> bytes:
    """The bundle as JSON bytes under the cap: the board tasks and then the queue are cut until it fits."""
    for tasks, queue in ((500, 400), (200, 200), (100, 100), (40, 40), (0, 0)):
        board = dict(bundle["board"])
        board["tasks"] = list(board.get("tasks", []))[:tasks]
        state = dict(bundle["state"])
        state["queue"] = list(state.get("queue", []))[:queue]
        data = json.dumps({**bundle, "board": board, "state": state}, ensure_ascii=False, sort_keys=True).encode("utf-8")
        if len(data) <= MAX_BYTES:
            return data
    raise ValueError("the self state is too large")


def write_state(out_dir, bundle) -> bool:
    """Write the file atomically with mode 600. False when it could not be written (the next tick tries again)."""
    try:
        data = _shrunk(bundle)
        folder = Path(out_dir)
        folder.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(folder / STATE_FILE, data, 0o600)
    except (OSError, ValueError):
        return False
    return True


def append_inbox(out_dir, title, now) -> str:
    """The web app's side: add one task request line to the inbox. Returns `waiting` (the publisher runs it within
    about 10 seconds). Refuses a full inbox, a link, or a title the page's own rule refuses. One O_APPEND write, so two
    requests never mix."""
    clean = selfview._check_title(title)
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    inbox = folder / INBOX_FILE
    if os.path.islink(inbox):
        raise OSError("the inbox is a link")
    try:
        size = inbox.stat().st_size
    except FileNotFoundError:
        size = 0
    if size >= MAX_INBOX_BYTES:
        raise OSError("the inbox is full")
    line = json.dumps({"title": clean, "when": now}, ensure_ascii=False, sort_keys=True) + "\n"
    fd = os.open(str(inbox), os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.write(fd, line.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    return "waiting"


def process_inbox(out_dir, work, queue_add=accountwire.queue_add) -> list:
    """Run the queue tasks the page asked for. The inbox is moved aside first, so nothing appended meanwhile is lost.

    Returns [{"title", "result"}]: the queue id, or `refused` or `failed`. At most PER_TICK lines are run per tick; the
    rest go back to the inbox, in order."""
    folder = Path(out_dir)
    inbox, aside = folder / INBOX_FILE, folder / INBOX_WORK
    if os.path.islink(inbox) or not os.path.isfile(inbox):
        return []
    try:
        os.replace(inbox, aside)
        raw = fsutil.read_regular(aside, MAX_INBOX_BYTES).decode("utf-8")
    except (OSError, ValueError):
        return []
    lines = [line for line in raw.split("\n") if line.strip()][:MAX_INBOX_LINES]
    results, rest = [], []
    for position, line in enumerate(lines):
        if len(results) >= PER_TICK:
            rest = lines[position:]
            break
        try:
            title = json.loads(line).get("title")
        except (ValueError, AttributeError):
            results.append({"title": "", "result": "refused"})
            continue
        try:
            clean = selfview._check_title(title)
        except Exception:  # noqa: BLE001  a title that fails the page's own rule is refused here too
            results.append({"title": selfview._cut(title, selfview.MAX_TITLE), "result": "refused"})
            continue
        try:
            results.append({"title": clean, "result": queue_add(clean, workdir=str(work))})
        except Exception:  # noqa: BLE001  a failing queue command is one failed result, never a dead thread
            results.append({"title": clean, "result": "failed"})
    try:
        os.unlink(aside)
        if rest:  # the lines not run yet go back in front of anything the page appended since
            current = b""
            if os.path.isfile(inbox):
                current = fsutil.read_regular(inbox, MAX_INBOX_BYTES)
            fsutil.atomic_write(inbox, ("\n".join(rest) + "\n").encode("utf-8") + current, 0o600)
    except OSError:
        pass
    return results


class Publisher(threading.Thread):
    """The thread of the self project's slice: one tick every INTERVAL_S until `stop()` says so."""

    def __init__(self, work, home, out_dir, environ, stop, today, now=time.time, sleep=time.sleep,
                 queue_add=accountwire.queue_add, prs=None, reload=None, commit=None):
        super().__init__(name="selfstate", daemon=True)
        self.work, self.home, self.out_dir, self.environ = work, home, out_dir, environ
        self.stop_asked, self.today, self.now, self.sleep = stop, today, now, sleep
        self.queue_add, self.prs, self.reload, self.commit = queue_add, prs, reload, commit
        self.results = []

    def tick(self) -> bool:
        if callable(self.reload):
            try:
                self.reload()
            except Exception:  # noqa: BLE001  a failed reload reads the folder as it is
                pass
        self.results += process_inbox(self.out_dir, self.work, self.queue_add)
        self.results = self.results[-KEPT_RESULTS:]
        bundle = collect(self.work, self.home, self.environ, self.now(), self.today(), self.results, prs=self.prs)
        done = write_state(self.out_dir, bundle)
        if callable(self.commit):
            try:
                self.commit()
            except Exception:  # noqa: BLE001  a failed commit shows on the next tick
                pass
        return done

    def run(self):
        while not self.stop_asked():
            try:
                self.tick()
            except Exception:  # noqa: BLE001  a bad tick never ends the thread
                pass
            self.sleep(INTERVAL_S)


def start(work, home, environ, stop, today, **kw):
    """Start the publisher when UMWAYI_SELF_STATE_DIR names a folder. Returns the thread, or None."""
    out_dir = environ.get(ENV_DIR)
    if not out_dir:
        return None
    thread = Publisher(work, home, out_dir, environ, stop, today, **kw)
    thread.start()
    return thread
