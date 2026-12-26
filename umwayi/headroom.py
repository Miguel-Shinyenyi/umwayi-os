"""G-0546 (the owner, 2026-12-23: "how do we ensure the helpers don't reach their usage limit at the same time and maintain the rotation, so
that when a helper reaches its usage limit, by the time we get back to it, its usage limit is restored"): the headroom draw.

Like a scheduler that balances load by the least loaded queue, the role draw looks at how many model runs each helper started inside its
own usage window. A small ledger (`.umwayi/helper-runs.json`, mode 0600, written whole) holds, per helper (platform word, one login serves
all its agents), the start times of its runs. Plain standard library, no network, no subprocess.

The draw order (`order`): fewest runs per hour of the helper's window first (`used / window hours`, so a 1 hour window and a 5 hour window
compare fairly); a tie is broken by the least recently seated helper (the rotation record). With three or more helpers, the helper with
the most runs in its window goes last while another helper has less than 70 percent of its count (the reserve rule): a soft preference,
never an exclusion. When a real usage limit marks a helper out, its ledger is cleared as of the return time (`reset`): the window is
restored, so the helper sorts first when it is back.

This is not a cap and not a swap trigger. It never refuses a run and never ends one. A swap happens only on a model usage limit. It only
changes who is chosen among the helpers that are eligible anyway. A ledger that cannot be read counts as zero runs; nothing raises."""
from __future__ import annotations

import json
import time
from pathlib import Path

from umwayi import fsutil, limitwindows

FILE = ".umwayi/helper-runs.json"
MAX_RUNS, MAX_HELPERS = 200, 32  # runs kept per helper, helpers kept
MONTH_SPAN_S = 30 * 86400  # the calendar month window counts a month back, not the seconds left in it
RESERVE_SHARE = 0.7  # another helper must have less than this share of the most used helper's runs
MIN_FOR_RESERVE = 3  # helpers needed before the reserve rule applies
LINE_USE = "Helper window use: "
LINE_KEPT = "Draw: %s is last in the draw order, so it sits in only when no other helper can (%d runs in its usage window now, the same count as the Helper window use line)"  # G-0654: not the word reserve, which is the third judge seat
MAX_LINES = 12


def span_s(helper, now=None) -> int:
    """The window of `helper` in seconds, as its usage limit window (`limitwindows.WINDOWS`); the month window is a month long."""
    entry = limitwindows.WINDOWS.get(helper)
    if entry is not None and entry[0] == limitwindows.MONTH:
        return MONTH_SPAN_S
    return max(60, limitwindows.window_s(helper, now))


def _read(root) -> dict:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        runs = {h: [t for t in v if isinstance(t, (int, float)) and not isinstance(t, bool)] for h, v in (data.get("runs") or {}).items()
                if isinstance(h, str) and isinstance(v, list)}
        floor = {h: t for h, t in (data.get("floor") or {}).items() if isinstance(h, str) and isinstance(t, (int, float)) and not isinstance(t, bool)}
        kept = {h: v for h, v in (data.get("kept") or {}).items() if isinstance(h, str) and isinstance(v, list) and len(v) == 2}
        return {"runs": runs, "floor": floor, "kept": kept}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"runs": {}, "floor": {}, "kept": {}}


def _write(root, data, now) -> bool:
    try:
        runs = {h: sorted(v)[-MAX_RUNS:] for h, v in data["runs"].items() if v}
        keep = sorted(runs, key=lambda h: runs[h][-1])[-MAX_HELPERS:]
        out = {"runs": {h: runs[h] for h in sorted(keep)},
               "floor": {h: t for h, t in sorted(data["floor"].items()) if t > now - MONTH_SPAN_S},
               "kept": dict(sorted(data["kept"].items())[:MAX_HELPERS])}
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(out, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except Exception:  # noqa: BLE001  a ledger that cannot be written changes nothing
        return False


def _live(data, helper, now) -> list:
    start = max(now - span_s(helper, now), data["floor"].get(helper, 0))
    return [t for t in data["runs"].get(helper, []) if t >= start]


def note_run(root, helper, now=None) -> bool:
    """One real model run of `helper` started. True when written; never raises."""
    try:
        if not isinstance(helper, str) or not helper or len(helper) > 64:
            return False
        t = time.time() if now is None else now
        data = _read(root)
        data["runs"][helper] = _live(data, helper, t) + [round(t, 1)]
        return _write(root, data, t)
    except Exception:  # noqa: BLE001
        return False


def used(root, helper, now=None) -> int:
    """Runs of `helper` inside its current window. Zero when the ledger cannot be read."""
    try:
        t = time.time() if now is None else now
        return len(_live(_read(root), helper, t))
    except Exception:  # noqa: BLE001
        return 0


def reset(root, helper, until=None, now=None) -> bool:
    """A usage limit marked `helper` out until `until` (default now): the runs before that time no longer count, its window is restored."""
    try:
        if not isinstance(helper, str) or not helper:
            return False
        t = time.time() if now is None else now
        data = _read(root)
        data["floor"][helper] = float(until) if isinstance(until, (int, float)) and until > t else t
        data["runs"][helper] = []
        return _write(root, data, t)
    except Exception:  # noqa: BLE001
        return False


def counts(root, helpers, now=None) -> dict:
    """{helper: runs in its window} for each of `helpers`, from one read."""
    try:
        t = time.time() if now is None else now
        data = _read(root)
        return {h: len(_live(data, h, t)) for h in helpers}
    except Exception:  # noqa: BLE001
        return {h: 0 for h in helpers}


def rate(n, helper, now=None) -> float:
    """Runs per hour of the helper's window."""
    return round(n / (span_s(helper, now) / 3600.0), 6)


def order(root, helpers, ticks, now=None) -> tuple:
    """(helpers in draw order, the helper kept in reserve or None, its count). `helpers`: distinct helper words in a first-seen order;
    `ticks`: helper -> tick of its last seat (`rolerotation.used`), a helper never seated sorts first on a tie."""
    names = list(dict.fromkeys(h or "" for h in helpers))
    n = counts(root, names, now)
    ranked = sorted(names, key=lambda h: (rate(n[h], h, now), ticks.get(h, -1), names.index(h)))
    if len(names) < MIN_FOR_RESERVE:
        return ranked, None, 0
    top = max(names, key=lambda h: (n[h], -names.index(h)))
    if n[top] > 0 and any(n[h] < RESERVE_SHARE * n[top] for h in names if h != top):
        if ranked[-1] != top:  # the rule changed the order
            _note_kept(root, top, n[top], now)
        return [h for h in ranked if h != top] + [top], top, n[top]
    return ranked, None, 0


def _note_kept(root, helper, n, now) -> None:
    try:
        t = time.time() if now is None else now
        data = _read(root)
        data["kept"][helper] = [int(n), int(t)]
        _write(root, data, t)
    except Exception:  # noqa: BLE001
        pass


def use_line(root, now=None) -> str | None:
    """`Helper window use: NAME N runs in the last H h, ...`, most runs first, at most 12 helpers; None when no helper has a run."""
    try:
        t = time.time() if now is None else now
        data = _read(root)
        got = [(h, len(_live(data, h, t))) for h in data["runs"]]
        got = sorted([g for g in got if g[1] > 0], key=lambda g: (-g[1], g[0]))[:MAX_LINES]
        if not got:
            return None
        return LINE_USE + ", ".join(f"{h} {n} runs in the last {span_s(h, t) / 3600:g} h" for h, n in got)
    except Exception:  # noqa: BLE001
        return None


def kept_lines(root, since) -> list:
    """One `Draw: NAME kept in reserve` line per helper whose reserve skip was written at or after `since` (the slice start)."""
    try:
        data = _read(root)
        t = time.time()
        # G-0686d (R3-17, e2e 34: `15 runs in the last 5 h` beside `11 runs in its window` for one helper): one definition, the runs in the window
        # now (the same count as `use_line`); the count stored when the skip was noted is the fallback for a helper with no live run.
        return [LINE_KEPT % (h, len(_live(data, h, t)) or int(v[0])) for h, v in sorted(data["kept"].items())
                if isinstance(v[1], (int, float)) and v[1] >= since][:MAX_LINES]
    except Exception:  # noqa: BLE001
        return []
