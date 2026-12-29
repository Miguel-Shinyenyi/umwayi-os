"""N11 (guide review G-0419, notes 1 and 4; Q-1898). Three runs in a row ended with no run pull request merged by the panel. In e2e52 the checks
of PR 601 were pending at the 600 s cap, turned green a minute later, the panel said merge at 18:12:59Z, the 3 minute veto window began at
18:13:38Z and the slice ended at 18:15:00Z, so the window was never finished.

Two pure pieces and one loop, all read only except the history file and the merge step the driver passes in:

* the check wait cap comes from the history of CI durations (the p90 of the last 10 pull requests, never below the flat 600 s), read from the
  `statusCheckRollup` the driver already holds (`deploy/ghbatch.py`). No network call is made here. The history is one small file.
* `hold_for_veto` holds the slice end while a pull request is accepted and inside its veto window, as a Kubernetes pod is held in its grace
  period until the work in flight ends, up to HOLD_CAP_S. A STOP flag, the kill switch or the owner's veto file release it at once.

No network library, no subprocess. The driver wires it in `Driver.ci_wait_cap`, `Driver.note_ci` and `Driver.veto_hold`.
"""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

CI_FILE = ".umwayi/ci-history.jsonl"  # one line per pull request whose checks ended: {"pr": number, "s": seconds}
CI_FLOOR_S = 600  # the cap of the check wait never falls below this (it was the flat CI_WAIT_MAX_S)
CI_CEIL_S = 1800  # and never rises above this: a pull request whose checks take longer is passed over, as before
CI_KEEP = 10  # the p90 is read from the last this many pull requests
CI_MIN = 3  # fewer pull requests than this and the flat floor stays (a p90 of two numbers says nothing)

HOLD_CAP_S = 900  # the longest the slice end is held for a veto window: 15 minutes (owner order, guide G-0419)
HOLD_POLL_S = 5  # the look at the veto window while it is held
KILL_SLACK_S = 480  # the container ends the driver 600 s after the slice end (`container.MARGIN_S`); the hold stops 120 s before that
LINE_HELD = ("Slice end held: pull request #{n} is accepted and inside its veto window (ends in {left} s); the end waits for it, "
             "at most {cap} s")
LINE_MERGE = "Slice end hold: the veto window of pull request #{n} ended, the merge step runs now"
LINE_CAP = "Slice end released: the hold reached its cap of {cap} s with the veto window of pull request #{n} still open ({why})"
LINE_STOP = "Slice end released: {why} while the veto window of pull request #{n} was open"
LINE_DONE = "Slice end released: no pull request is inside its veto window any more (held {held} s)"
LINE_VETO = ("Slice end released: veto, the veto window of pull request #{n} was withdrawn before its end (its entry left merge-wait.json; "
             "held {held} s)")
LINE_CLOSED = "Slice end released: pull request #{n} is {word}, so its veto window has nothing to finish (held {held} s)"
LINE_STALE = "Slice end hold: pull request #{n} is already {word}, its entry leaves the merge wait"
MERGE_WAITS_FILE = "merge-wait.json"  # the file `driver.MERGE_WAITS` names (the driver imports this module, so the name is repeated here)
CLOSED_LOOK_S = 15  # how often the hold asks GitHub whether an accepted pull request is still open (one cached list read)


# ---- the cap of the check wait

def _stamp(text):
    try:
        return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def ci_seconds_from(view) -> int | None:
    """The seconds the checks of one pull request took: the last `completedAt` less the first `startedAt` of the checks in its
    `statusCheckRollup`. None while a check is not completed, or when the dates are missing. Pure."""
    try:
        rows = [c for c in (view.get("statusCheckRollup") or []) if isinstance(c, dict)]
    except AttributeError:
        return None
    if not rows:
        return None
    begun, ended = [], []
    for c in rows:
        s, e = _stamp(c.get("startedAt")), _stamp(c.get("completedAt"))
        if s is None:
            continue
        if e is None or e < s:
            return None  # a check is still running (or its end is not known)
        begun.append(s)
        ended.append(e)
    if not begun:
        return None
    return int(max(ended) - min(begun))


def read_ci(root) -> list:
    """The seconds of the last CI_KEEP pull requests, oldest first. A bad line is skipped; a fault says none."""
    out = []
    try:
        lines = (Path(root) / CI_FILE).read_text(encoding="utf-8").splitlines()[-200:]
    except (OSError, ValueError):
        return out
    for line in lines:
        try:
            d = json.loads(line)
            if isinstance(d.get("s"), int) and not isinstance(d.get("s"), bool) and d["s"] >= 0:
                out.append(d["s"])
        except (ValueError, AttributeError):
            continue
    return out[-CI_KEEP:]


def note_ci(root, number, seconds) -> bool:
    """Append one line for a pull request whose checks ended (once for each number: a pull request already in the last 50 lines is not added
    again). One short write. True when a line was added. Never raises."""
    try:
        if not isinstance(seconds, int) or isinstance(seconds, bool) or seconds < 0 or not isinstance(number, int):
            return False
        path = Path(root) / CI_FILE
        try:
            seen = path.read_text(encoding="utf-8").splitlines()[-50:]
        except OSError:
            seen = []
        for line in seen:
            try:
                if json.loads(line).get("pr") == number:
                    return False
            except (ValueError, AttributeError):
                continue
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o644)
        try:
            os.write(fd, (json.dumps({"pr": number, "s": int(seconds)}, sort_keys=True) + "\n").encode("ascii"))
        finally:
            os.close(fd)
        return True
    except (OSError, ValueError, TypeError):
        return False


def ci_cap(root, floor=CI_FLOOR_S) -> int:
    """The longest the panel waits for the checks of one pull request: the p90 of the last CI_KEEP pull requests, held between `floor` and
    CI_CEIL_S. With fewer than CI_MIN of them: `floor`. A merge queue sizes its wait to the checks it knows (GitHub merge queue
    `Maximum time in queue`). Pure read."""
    runs = sorted(read_ci(root))
    if len(runs) < CI_MIN:
        return floor
    p90 = runs[min(len(runs) - 1, -(-len(runs) * 9 // 10) - 1)]
    return max(floor, min(p90, CI_CEIL_S))


# ---- the hold of the slice end

def open_windows(waits, now) -> list:
    """(number, seconds left) of each veto window that is still open, soonest first. `waits` is the `merge-wait.json` dict. Pure."""
    out = []
    for number, w in (waits or {}).items():
        try:
            left = float(w["at"]) - float(now)
        except (KeyError, TypeError, ValueError):
            continue
        if left > 0 and str(number).isdigit():
            out.append((int(number), int(left)))
    return sorted(out, key=lambda x: (x[1], x[0]))


def due_windows(waits, now, tried) -> list:
    """The keys (number, head, at) of the veto windows that ended and that the merge step has not been asked about in this hold. Pure."""
    out = []
    for number, w in (waits or {}).items():
        try:
            key = (str(number), w["head"], float(w["at"]))
            if float(w["at"]) <= float(now) and key not in tried and str(number).isdigit():
                out.append(key)
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out)


def gone_windows(driver, opened) -> dict:
    """number -> `closed` or `merged` for each open veto window whose pull request GitHub says is not open any more. A pull request that cannot be
    read stays (fail open: the hold goes on as before). Read only."""
    out = {}
    try:
        batch = driver.pr_batch()
        for number, _left in opened:
            got = batch.state(str(driver.root), number)
            if got == "CLOSED":
                out[number] = "closed"
            elif got == "MERGED":
                out[number] = "merged"
    except Exception:  # noqa: BLE001
        return {}
    return out


def stop_word(driver) -> str | None:
    """Why the hold must not go on: `STOP flag` (the home's STOP file, which the container copies from the Volume: the owner's stop, or the cap
    of finish mode), `kill switch`, or None. The STOP flag and the kill switch win over every hold."""
    try:
        if driver.stop_asked():
            return "STOP flag"
    except Exception:  # noqa: BLE001
        return "STOP flag"
    try:
        from umwayi import kill
        if kill.stopped(kill.state(Path(driver.root))):
            return "kill switch"
    except Exception:  # noqa: BLE001
        return "kill switch"
    return None


def hold_for_veto(driver, cap_s=HOLD_CAP_S, poll_s=HOLD_POLL_S, veto_file="STOP-MERGE") -> int:
    """Hold the end of the slice while a pull request is accepted and inside its veto window (`merge-wait.json`), then let the merge step finish
    it (`driver.merge_judged`, which is not time gated: it finishes a window that ended). Ends when no window is open, at `cap_s`, at the
    container's own end less KILL_SLACK_S, or at once on a STOP flag, the kill switch or the owner's veto file. One line when the hold begins and one
    when it ends. Returns how many times the merge step was asked. Never raises."""
    asked, tried, began, said = 0, set(), driver.mono(), False
    seen, gone, looked = {}, {}, None  # windows seen open (number -> end), pull requests found not open, the last look at GitHub
    try:
        end_at = began + cap_s
        deadline = getattr(driver, "_slice_deadline", None)
        if deadline is not None:
            end_at = min(end_at, deadline + KILL_SLACK_S)
        pid = 0
        while True:
            waits = driver._merge_waits()
            why = stop_word(driver)
            opened = open_windows(waits, driver.now())
            veto = [n for n, at in seen.items() if str(n) not in waits and at > driver.now()]  # the entry left the file before its end: withdrawn
            for n in veto:
                seen.pop(n)
            seen.update({n: float(waits[str(n)]["at"]) for n, _left in opened})
            if opened and (looked is None or driver.mono() - looked >= CLOSED_LOOK_S):
                looked = driver.mono()
                gone.update(gone_windows(driver, opened))
            opened = [w for w in opened if w[0] not in gone]
            if opened:
                pid = opened[0][0]
            if why is not None or (Path(driver.root) / veto_file).exists():
                if said:
                    driver.out(LINE_STOP.format(why=why or "the veto file", n=pid))
                return asked
            due = due_windows(waits, driver.now(), tried)
            if due:  # Q-1906: a window that ended for a pull request that is merged or closed has nothing to finish: drop its entry, no merge ask
                stale = gone_windows(driver, [(int(k[0]), 0) for k in due])
                for n, word in sorted(stale.items()):
                    tried.update(k for k in due if int(k[0]) == n)
                    waits.pop(str(n), None)
                    driver.out(LINE_STALE.format(n=n, word=word))
                if stale:
                    driver._write_json(MERGE_WAITS_FILE, waits)
                    due = [k for k in due if int(k[0]) not in stale]
            if due:
                tried.update(due)
                pid = int(due[0][0])
                driver.out(LINE_MERGE.format(n=pid))
                driver.merge_judged()
                asked += 1
                continue
            if not opened:
                held = int(driver.mono() - began)
                if gone:  # the pull request is closed (or merged by hand): the window has nothing left to finish
                    n = sorted(gone)[0]
                    driver.out(LINE_CLOSED.format(n=n, word=gone[n], held=held))
                elif veto:
                    driver.out(LINE_VETO.format(n=veto[0], held=held))
                elif said:
                    driver.out(LINE_DONE.format(held=held))
                return asked
            if driver.mono() >= end_at:
                driver.out(LINE_CAP.format(cap=int(driver.mono() - began), n=pid, why="the cap of 15 minutes" if cap_s >= HOLD_CAP_S and end_at == began + cap_s else "the container's own end is near"))
                return asked
            if not said:
                said = True
                driver.out(LINE_HELD.format(n=opened[0][0], left=opened[0][1], cap=int(end_at - began)))
            driver.sleep(max(1, min(poll_s, int(end_at - driver.mono()) or 1)))
    except Exception:  # noqa: BLE001  a hold never ends a slice badly
        return asked
