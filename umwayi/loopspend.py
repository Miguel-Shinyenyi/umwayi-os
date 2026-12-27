"""G-0698b (guide G-0399 asks 1 and 4, Q-1408): what the loop says about spend, so the owner can read cost as it happens.

Three fixed texts, all read from the code and the ledger (no number is written here):
  * `limits_line`: ONE line at the start of a slice with the stops that remain in open budget mode (the per run cap, the day cap, the
    Bedrock credit stop, the proxy call caps) and the build start floor.
  * `tail`: ` [UU slice N, day M]` for the end of every `Loop:` line of a driver slice.
  * `runs_text`: the UU of each model run with its role and run id, for the run end line and the fix try line (Q-1408).
A line is built only inside a driver slice (`UMWAYI_SLICE_ID`), so a plain run keeps its bytes. Nothing here raises or writes.
"""
from __future__ import annotations

import os
from pathlib import Path

from umwayi import bedrockgate, budget, credits, saidmemo, units

PROXY_ENV = "UMWAYI_PROXY_CAPS"  # the driver sets it from deploy/bedrockproxy.py (umwayi/ never imports deploy)
_RUNS = []  # (role, run id, UU) of each model run that ended in this process, oldest first
_SECONDS = {}  # G-0715i (E41-35): run id -> the seconds that run took itself (spawn to end), so a line never gives a run the seconds of the whole task
_TAGS = {}  # G-0716p (E42-38): run id -> the settle tag of the ledger (measured, declared, unknown), so the loop line says what kind of figure a UU is
_DRAWN = {}  # G-0715i: run id -> the agent goalrun started it with (the ledger reserve names its own agent; a difference is said)
_CACHE = {}  # root -> (logbook size, mtime) -> ledger, so a line does not parse the whole logbook each time


def in_slice(environ=None) -> bool:
    return bool((os.environ if environ is None else environ).get(saidmemo.ENV_RUN))


def note_run(role, run, uu, seconds=None, agent=None, tag=None) -> None:
    """goalrun calls this when a child's spend is counted (the one place every role and every fix try passes). G-0715i: `seconds` is the run's own
    time and `agent` the agent goalrun drew for it."""
    _RUNS.append((str(role), str(run), int(uu)))
    if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
        _SECONDS[str(run)] = max(0, int(seconds))
    if isinstance(agent, str) and agent:
        _DRAWN[str(run)] = agent
    if isinstance(tag, str) and tag:
        _TAGS[str(run)] = tag


def mark() -> int:
    return len(_RUNS)


def runs_since(start: int) -> list:
    return list(_RUNS[start:])


def runs_text(items) -> str:
    """` Spent 7 UU: builder 1a2b3c4d5e6f7a8b 5 UU, tester ... 2 UU.` or an empty text when no run was counted."""
    items = list(items)
    if not items:
        return ""
    total = sum(uu for _r, _i, uu in items)
    return f" Spent {total} UU: " + ", ".join(f"{role} {run} {uu} UU" + (f" ({_TAGS[run]})" if _TAGS.get(run) in ("declared", "unknown") else "") + (f" in {_SECONDS[run]} s" if run in _SECONDS else "")
                                              for role, run, uu in items) + "."  # G-0715i (E41-35): the run's own seconds, when known


def _ledger(root):
    path = Path(root) / "LOGBOOK.md"
    try:
        st = path.stat()
        key = (st.st_size, st.st_mtime_ns)
    except OSError:
        return budget.read_ledger(root)
    got = _CACHE.get(str(root))
    if got and got[0] == key:
        return got[1]
    led = budget.read_ledger(root)
    _CACHE[str(root)] = (key, led)
    return led


def totals(root, base_ids, day):
    """`(slice UU, day UU)`: the runs reserved since `base_ids` (settled micros, else the reservation) and the day's used plus reserved. None when unreadable."""
    try:
        led = _ledger(root)
        sl = 0
        for run, r in led.reserves.items():
            if run in base_ids:
                continue
            s = led.settles.get(run)
            sl += s.micros if s is not None else r.micros
        d = budget.day_totals(led, day)
        return units.uu(sl), units.uu(d.used + d.reserved)
    except Exception:  # noqa: BLE001  a notice never fails the loop
        return None


def tail(root, base_ids, day, environ=None) -> str:
    if not in_slice(environ):
        return ""
    got = totals(root, base_ids, day)
    return f" [UU slice {got[0]}, day {got[1]}]" if got else ""


def limits_line(root, day, floor, median, runs, environ=None) -> str:
    """The one slice start line. `floor` is the start floor in seconds, `median` the measured median or None, `runs` how many runs it came from."""
    env = os.environ if environ is None else environ
    try:
        u = units.load(Path(root), day)
        mode = "open" if not budget.limited(u) else "capped"
        parts = [f"per run {u.limits['per_run']} UU", f"day {u.limits['per_day']} UU" + (" (reported only, open mode does not stop at it)" if mode == "open" else "")]  # G-0699
    except Exception:  # noqa: BLE001
        mode, parts = "unknown", ["per run and day caps unreadable"]
    try:
        got = bedrockgate.status(credits.read(Path(root)), budget.read_ledger(root), day, budget.harness_names(Path(root)))
        parts.append(f"Bedrock stop at {bedrockgate.STOP_PERCENT} percent of credits" + (f" (left {got[0]} of {got[1]} UU)" if got else " (no credit reading)"))
    except Exception:  # noqa: BLE001
        parts.append(f"Bedrock stop at {bedrockgate.STOP_PERCENT} percent of credits (unreadable)")
    caps = (env.get(PROXY_ENV) or "").strip()
    parts.append(f"proxy caps {caps}" if caps else "proxy caps not named")
    floor_text = f"{floor} s" + (f", the median of {runs} runs" if median is not None else "")
    return f"Loop: slice limits ({mode} budget mode): " + "; ".join(parts) + f"; build start floor {floor_text}."
