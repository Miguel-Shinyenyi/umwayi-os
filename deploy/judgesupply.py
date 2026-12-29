"""N41 (e2e56 and e2e57 built nothing for an hour: every plan vote sat at one live judge and the log never said who could judge or why not).

One line per slice, and again when the count changes, at the first judge draw of a panel step:

    Judge supply: N agents of M helpers can judge now (names: ...); out: NAME reason, NAME reason ...

and, when fewer than two helpers can judge, a second line that says plan votes cannot reach two answers until one comes back, with the earliest return time.
Names and fixed words only. Every reason comes from a record that exists already (the draw's own closed set, `deploy.shadow.seat_words`,
`roleseats.not_ready`, `roleseats.probe_gone`, `roleseats.return_time`, `pool.learner_names`); nothing is decided here.

Like a scheduler that lists the nodes it filtered out and the reason for each (Kubernetes: "Filtering ... finds the set of Nodes where it's feasible to
schedule the Pod"), the line shows the feasible set and the filtered ones. Read only; never raises; it starts no process."""
from __future__ import annotations

import json
import time
from pathlib import Path

SUPPLY_FILE = ".umwayi/judge-supply.json"  # {"slice": stamp, "n": agents that could judge when the line was said last}
LINE = "Judge supply: %d agent%s of %d helper%s can judge now (names: %s); out: %s"
LINE_SHORT = ("Judge supply: only %d helper%s can judge; plan votes cannot reach two answers until one comes back (earliest return %s)")
WORDS = {"sign_in": "not_signed_in", "payment_required": "not_signed_in", "off": "switched_off"}  # the readiness words, renamed for this line
TIMED = ("usage_limit", "slow_start")  # a reason that has a return time


def _plural(n, word) -> str:
    return "" if n == 1 else "s"


def reasons(root, names, builder, gone) -> tuple:
    """(free, out): `free` = [(name, platform)] that can judge now; `out` = {name: reason word} for the others (a writer is no state and is left out
    of both). `gone` is the closed set the draw computed (usage limits, slice outs, holds, cooling, rule refusals, probes)."""
    from deploy import judgeslice, judgelimit, shadow
    from umwayi import roleseats
    names = list(names)
    plats = shadow.platforms_of(root, names)
    writers = shadow.writers_of(root, names)
    off = shadow.switched_off(root, names)
    words = shadow.seat_words(root, names, writers, off, judgelimit.out_today(root), judgeslice.out_slice(root))
    refused = shadow.rule_closed(root, names)
    probed = roleseats.probe_gone(root, "judge")
    pool = shadow.judge_pool()
    free, out = [], {}
    for n, p in zip(names, plats):
        if n in writers:
            continue
        if n == builder:
            out[n] = "author_helper"  # the author never judges its own plan (`panel.pick`)
        elif n in refused:
            out[n] = "rule_refused"
        elif n in words:
            out[n] = WORDS.get(words[n], words[n])
        elif n in probed:
            out[n] = "not_probed"
        elif n in gone or n in off:
            out[n] = "switched_off" if n in off else "out"
        elif p is None or p not in pool:
            out[n] = "out"
        else:
            free.append((n, p))
    try:
        from umwayi import pool as elastic
        for n in sorted(elastic.learner_names(root)):
            if n not in out and n not in names:
                out[n] = "learner"  # a spun up agent that has not passed its warm up and holds no Yes rule yet (`judge_roster` leaves it out)
    except Exception:  # noqa: BLE001
        pass
    return free, out


def _said(root, n) -> bool:
    """True when this slice has said the line for the same count `n`; else records it and gives False."""
    try:
        from umwayi import agentresults, fsutil
        stamp = agentresults.slice_id(root)
        path = Path(root) / SUPPLY_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict) and data.get("slice") == stamp and data.get("n") == n:
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps({"slice": stamp, "n": n}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return False
    except Exception:  # noqa: BLE001
        return False


def lines(root, names, builder, gone, now=None) -> list:
    """The one or two lines for this draw (no once per slice check). Never raises."""
    try:
        from umwayi import limitwindows, roleseats
        t = time.time() if now is None else now
        free, out = reasons(root, names, builder, gone)
        helpers = len({p for _n, p in free})
        backs = {}
        for n, w in out.items():
            if w in TIMED:
                back = roleseats.return_time(root, n, now=t)
                if back:
                    backs[n] = back
        parts = [f"{n} {w}" + (f" (back {limitwindows.back_text(backs[n])})" if n in backs else "") for n, w in out.items()]
        got = [LINE % (len(free), _plural(len(free), "agent"), helpers, _plural(helpers, "helper"),
                       ", ".join(n for n, _p in free) or "none", ", ".join(parts) or "none")]
        if helpers < 2:
            when = limitwindows.back_text(min(backs.values())) if backs else "unknown"
            got.append(LINE_SHORT % (helpers, _plural(helpers, "helper"), when))
        return got
    except Exception:  # noqa: BLE001
        return []


def say(root, names, builder, out, gone=()) -> None:
    """Say the lines once per slice, and again when the count of agents that can judge changes. `out` takes one line at a time. Never raises."""
    try:
        got = lines(root, names, builder, gone)
        if not got:
            return
        count = int(got[0].split(" ")[2])
        if _said(root, count):
            return
        for line in got:
            out(line)
    except Exception:  # noqa: BLE001
        pass
