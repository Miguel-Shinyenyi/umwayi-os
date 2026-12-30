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
LINE_JOIN = "; could join if the owner allowed them: %s"  # N52 (e2e58 G2): the Bedrock reader rows that a roster filter removed, by name with the filter word
JOIN_MAX = 6
LINE_BEDROCK = "Judge supply: Bedrock reader judges are on (%d row%s, cheapest model %s, credits left %s UU); bedrock (%d voice%s) counts as its own helper"  # n56 (owner 2026-12-30); n57: the route is its own helper key `bedrock-opencode`
LINE_COST = "Judge supply: builder seats: %d free, %d after the standby hold of %s"  # n55 (N3): what the hold costs the builders; nothing is said while no hold is active
COST_MAX = 4  # agent names on that line; the rest is counted
TIMED = ("usage_limit", "slow_start")  # a reason that has a return time


def _plural(n, word) -> str:
    return "" if n == 1 else "s"


MAX_LEFT_OUT = 60  # N47: roster left outs named on the line; the rest is counted


def reasons(root, names, builder, gone, key="") -> tuple:
    """(free, out): `free` = [(name, platform)] that can judge now; `out` = {name: reason word} for the others (a writer is no state and is left out
    of both). `gone` is the closed set the draw computed (usage limits, slice outs, holds, cooling, rule refusals, probes).
    N47: `key` is the subject of the vote (`plan G-M0223`): a judge silent on it is `silent_on KEY`, not `out`; the agents that authored the vote
    are `author`; every agent of agents.yaml that the roster filters removed is named with `not_in_roster (WORD)` (`shadow.roster_left_out`)."""
    from deploy import judgeslice, judgelimit, shadow
    from umwayi import roleseats
    names = list(names)
    silent = judgeslice.silent_on(root, key) if key else set()
    authors = shadow.authors_now()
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
        elif n in authors:
            out[n] = "author"  # N47: the guide of the goal record or another author of the vote
        elif n in refused:
            out[n] = "rule_refused"
        elif n in words:
            out[n] = WORDS.get(words[n], words[n])
        elif n in probed:
            out[n] = "not_probed"
        elif n in silent:
            out[n] = f"silent_on {key}"  # N47: out for this vote only; the next vote asks it again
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
    try:  # N47: the agents that no roster filter let in (e2e58: 15 u-bedrock-* rows were named nowhere)
        learners = {n for n, w in out.items() if w == "learner"}
        left = shadow.roster_left_out(root, names, learners)
        for n in sorted(left)[:MAX_LEFT_OUT]:
            out.setdefault(n, f"not_in_roster ({left[n]})")
        if len(left) > MAX_LEFT_OUT:
            out[f"and_{len(left) - MAX_LEFT_OUT}_more"] = "not_in_roster"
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


def _could_join(out) -> str:
    """N52: one clause that names the Bedrock rows left out of the roster, each with its `roster_left_out` word, at most JOIN_MAX and a count of the rest.
    Empty when there is none. Pure."""
    rows = [(n, w[len("not_in_roster ("):-1]) for n, w in sorted(out.items())
            if "bedrock" in n and isinstance(w, str) and w.startswith("not_in_roster (") and w.endswith(")")]
    if not rows:
        return ""
    shown = ", ".join(f"{n} ({w})" for n, w in rows[:JOIN_MAX])
    return LINE_JOIN % (shown + (f" and {len(rows) - JOIN_MAX} more" if len(rows) > JOIN_MAX else ""))


def _bedrock_line(root) -> list:
    """n56: the one `Judge supply: Bedrock reader judges are on (...)` line while the switch `bedrock-judges` makes rows eligible; none otherwise
    (`roleseats.bedrock_judge_supply`). The voices are the different models among the rows: two voices of the route are different models of ONE helper, `bedrock-opencode`, which the
    panel counts apart from `opencode` (n57). No key or token is read or named."""
    try:
        from umwayi import roleseats
        got = roleseats.bedrock_judge_supply(root)
        if got is None:
            return []
        rows, cheap, left, voices = got
        return [LINE_BEDROCK % (rows, _plural(rows, "row"), cheap, "unknown" if left is None else left, voices, _plural(voices, "voice"))]
    except Exception:  # noqa: BLE001
        return []


def lines(root, names, builder, gone, now=None, key="") -> list:
    """The one or two lines for this draw (no once per slice check). Never raises."""
    try:
        from umwayi import limitwindows, roleseats
        t = time.time() if now is None else now
        free, out = reasons(root, names, builder, gone, key)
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
            got.append(LINE_SHORT % (helpers, _plural(helpers, "helper"), when) + _could_join(out))
        got.extend(_bedrock_line(root))
        return got
    except Exception:  # noqa: BLE001
        return []


_COST_SAID: dict = {}  # root -> (before, after, names) of the last cost line said in this process


def cost_line(root, environ=None, now=None) -> str:
    """n55 (N3): `builder seats: 9 free, 8 after the standby hold of u-opencode` while the standby hold is on (`roleseats.standby_helpers`), else "".
    `before` is the builder list without the hold (`roleseats._eligible`), `after` the list with it (`roleseats.eligible`); the names are the agents the hold
    took out. Never raises."""
    try:
        from umwayi import roleseats
        if not roleseats.standby_helpers(root, environ, now):
            return ""
        before = roleseats._eligible(root, "builder", environ, now)  # noqa: SLF001  the list the draw would use without the hold
        after = set(roleseats.eligible(root, "builder", environ, now))
        held = [n for n in before if n not in after]
        if not held:
            return ""
        shown = ", ".join(held[:COST_MAX]) + (f" and {len(held) - COST_MAX} more" if len(held) > COST_MAX else "")
        return LINE_COST % (len(before), len(before) - len(held), shown)
    except Exception:  # noqa: BLE001
        return ""


def say_cost(root, out, environ=None, now=None) -> None:
    """Say `cost_line` once for each change of (before, after, names) in this process; say nothing while no hold is active, and forget the last line then,
    so the next hold is said again. Never raises."""
    try:
        line = cost_line(root, environ, now)
        key = str(root)
        if not line:
            _COST_SAID.pop(key, None)
            return
        if _COST_SAID.get(key) == line:
            return
        _COST_SAID[key] = line
        out(line)
    except Exception:  # noqa: BLE001
        pass


def say(root, names, builder, out, gone=(), key="") -> None:
    """Say the lines once per slice, and again when the count of agents that can judge changes. `out` takes one line at a time. Never raises."""
    say_cost(root, out)  # n55 (N3)
    try:
        got = lines(root, names, builder, gone, key=key)
        if not got:
            return
        count = int(got[0].split(" ")[2])
        if _said(root, count):
            return
        for line in got:
            out(line)
    except Exception:  # noqa: BLE001
        pass
