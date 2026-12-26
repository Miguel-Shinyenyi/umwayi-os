"""G-0437 (owner, 2026-12-22): "no single helper is used in the same role consecutively". Everything shuffles: the two judge seats, the
reserve, the builder, the tester and the guide. The owner's constant seat of 2026-12-21 is gone.

The rule: the helper chosen for a role is not the helper that held THAT role last time. A tiny record per project
(`.umwayi/role-rotation.json`, mode 0600) holds role -> the last agent and its helper (no secrets). The draw itself stays
deterministic (`panel.pick`, the vote counter) and only drops the last holder's helper; every other constraint stays where it
is (the author never judges, a silent judge is replaced, working helpers, `clienable`, the free rule, readers against writers,
the project's lists). A repeat is allowed only when no other candidate is left, and then one fixed line says so."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from umwayi import fsutil
from umwayi.errors import UmwayiError

FILE = ".umwayi/role-rotation.json"
ROLES = ("judge1", "judge2", "reserve", "builder", "tester", "guide")
MAX_BYTES = 8192
LINE_REPEAT = ("Role rotation: %s held %s last time and is the only candidate left "
               "(every other helper is the author's, at its usage limit, switched off, not signed in, or has no agent for this seat; "
               "helpers short, so the seat is drawn by agent).")  # G-0654: the why; G-0710c: the short case


KINDS = ("judge", "reserve", "builder", "tester", "guide")  # G-0446: a kind is a pool of seats; judge1, judge2 and reserve count as one `judge` pool
MAX_SEEN = 32


def _all(root) -> dict:
    try:
        data = json.loads(fsutil.read_regular(Path(root) / FILE, MAX_BYTES + 1).decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, UmwayiError, ValueError, AttributeError):
        return {}


def load(root) -> dict:
    """role -> {"agent": name, "helper": helper word}. Empty for a missing or unreadable record (nothing is invented)."""
    try:
        data = fsutil.read_regular(Path(root) / FILE, MAX_BYTES + 1)
        raw = json.loads(data.decode("utf-8")).get("roles", {})
    except (OSError, UmwayiError, ValueError, AttributeError):
        return {}
    out = {}
    for role, rec in (raw.items() if isinstance(raw, dict) else ()):
        if role in ROLES and isinstance(rec, dict) and isinstance(rec.get("agent"), str) and isinstance(rec.get("helper"), str):
            out[role] = {"agent": rec["agent"][:64], "helper": rec["helper"][:64]}
    return out


def last_helpers(root) -> dict:
    return {role: rec["helper"] for role, rec in load(root).items()}


def last_agents(root) -> dict:
    """G-0710c: role -> the agent that held the seat last (the short case rotates over agents, never the same agent twice in a row)."""
    return {role: rec["agent"] for role, rec in load(root).items()}


def save(root, role, agent, helper) -> bool:
    """Write who holds `role` now. False when it cannot be written (the draw then has no memory, as before)."""
    if role not in ROLES or not isinstance(agent, str) or not isinstance(helper, str):
        return False
    try:
        roles = load(root)
        roles[role] = {"agent": agent[:64], "helper": helper[:64]}
        return _write(root, roles, _all(root).get("used"))
    except (OSError, UmwayiError, ValueError):
        return False


def _write(root, roles, used) -> bool:
    path = Path(root) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"roles": roles}
    if isinstance(used, dict) and used:
        body["used"] = used
    fsutil.atomic_write(path, (json.dumps(body, sort_keys=True) + "\n").encode("utf-8"), 0o600)
    return True


def used(root, kind) -> dict:
    """G-0446: helper word -> the tick at which it last held ANY seat of this kind (a bigger tick is more recent). A helper never
    seated is not in it. Empty for a missing or unreadable record."""
    raw = ((_all(root).get("used") or {}).get(kind) or {}).get("seen") if kind in KINDS else None
    return {k[:64]: v for k, v in (raw or {}).items()
            if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0} if isinstance(raw, dict) else {}


def used_agents(root, kind) -> dict:
    """G-0710c: agent name -> the tick at which it last held ANY seat of this kind (a bigger tick is more recent), for the short case that
    rotates over agents. The ticks come from the same counter as `used`. An agent never seated is not in it."""
    raw = ((_all(root).get("used") or {}).get(kind) or {}).get("aseen") if kind in KINDS else None
    return {k[:64]: v for k, v in (raw or {}).items()
            if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0} if isinstance(raw, dict) else {}


def mark_used(root, kind, helpers, agents=()) -> bool:
    """G-0446: the helpers (in seat order) that now hold the seats of `kind`: each gets the next tick, so the last one is the most
    recent. Helper words only. False when it cannot be written (the draw then has no memory of use, as before)."""
    if kind not in KINDS:
        return False
    try:
        every = _all(root)
        table = dict(every.get("used") or {})
        entry = dict(table.get(kind) or {})
        tick = entry.get("tick") if isinstance(entry.get("tick"), int) and not isinstance(entry.get("tick"), bool) else 0
        seen = used(root, kind)
        for h in helpers:
            if isinstance(h, str) and h:
                tick += 1
                seen[h[:64]] = tick
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-MAX_SEEN:])
        aseen = used_agents(root, kind)  # G-0710c: the agent ticks, so the short case rotates fairly over the agents of one helper
        for a in agents:
            if isinstance(a, str) and a:
                tick += 1
                aseen[a[:64]] = tick
        aseen = dict(sorted(aseen.items(), key=lambda kv: kv[1])[-MAX_SEEN * 2:])
        table[kind] = {"tick": tick, "seen": seen, "aseen": aseen, "days": _bump(entry.get("days"), helpers),
                       "agents": _bump(entry.get("agents"), [a for a in agents if isinstance(a, str) and a])}  # G-0686d (R3-09): the agent names too, per UTC day
        return _write(root, load(root), table)
    except (OSError, UmwayiError, ValueError, TypeError):
        return False


def _day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _bump(days, helpers) -> dict:
    """G-0504: the seat counts of the current UTC day: {"day": D, "n": {helper: count}}. A new day starts the count again."""
    n = dict(days.get("n") or {}) if isinstance(days, dict) and days.get("day") == _day() else {}
    for h in helpers:
        if isinstance(h, str) and h:
            n[h[:64]] = int(n.get(h[:64], 0)) + 1
    return {"day": _day(), "n": dict(sorted(n.items())[:MAX_SEEN])}


def used_today(root, kind, day=None) -> dict:
    """G-0504: helper word -> how many seats of `kind` it took on the UTC day `day` (today). Empty when none or unreadable."""
    days = ((_all(root).get("used") or {}).get(kind) or {}).get("days") if kind in KINDS else None
    if not isinstance(days, dict) or days.get("day") != (day or _day()) or not isinstance(days.get("n"), dict):
        return {}
    return {k[:64]: v for k, v in days["n"].items() if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v > 0}


def used_agents_today(root, kind, day=None) -> dict:
    """G-0686d (R3-09, e2e 34: every agent of a platform wore the label of the one that was drawn): agent name -> how many seats of `kind` it
    took on the UTC day `day` (today). Only seats drawn since the agent name was stored; empty when none or unreadable."""
    days = ((_all(root).get("used") or {}).get(kind) or {}).get("agents") if kind in KINDS else None
    if not isinstance(days, dict) or days.get("day") != (day or _day()) or not isinstance(days.get("n"), dict):
        return {}
    return {k[:64]: v for k, v in days["n"].items() if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v > 0}


def use_line(root, kind_names=("builder", "tester", "guide")) -> str:
    """G-0504: `Role seats drawn today: builder opencode 3, copilot 1; tester ...`, most seats first. G-0671m (B42): a seat counts when it is drawn
    at approval, not when its run starts, so a drawn seat may not have run; the line says drawn."""
    parts = []
    for kind in kind_names:
        got = sorted(used_today(root, kind).items(), key=lambda kv: (-kv[1], kv[0]))
        if got:
            parts.append(kind + " " + ", ".join(f"{h} {n}" for h, n in got))
    return "Role seats drawn today: " + ("; ".join(parts) if parts else "no seat drawn yet")


TABLE_KINDS = ("judge", "reserve", "builder", "tester", "guide")
TABLE_ROWS = 10


def table_lines(root, rows=TABLE_ROWS) -> list:
    """G-0676x (guide row G-0393 ask 8, owed): a small table of the seats drawn per helper today, one row per helper (at most `rows`,
    most seats first, then name), one column per kind of seat. The columns are our reading of the guide's "10 rotation run table":
    the guide named no columns. Same counts as `use_line`. Empty list when no seat was drawn."""
    counts = {kind: used_today(root, kind) for kind in TABLE_KINDS}
    names = sorted({h for c in counts.values() for h in c}, key=lambda h: (-sum(c.get(h, 0) for c in counts.values()), h))[:rows]
    if not names:
        return []
    width = max(len("helper"), *(len(h) for h in names))
    head = "Role seat table (drawn today): " + "helper".ljust(width) + " " + " ".join(k.rjust(8) for k in TABLE_KINDS)
    return [head] + ["  " + h.ljust(width) + " " + " ".join(str(counts[k].get(h, 0)).rjust(8) for k in TABLE_KINDS) for h in names]


def draw_line(goal, builder, free, tester) -> str:
    return f"Role draw: goal {goal} builder {builder} (least recently used of {free} free), tester {tester}"


def take(candidates, last_helper, helper_of):
    """(the first candidate whose helper is not `last_helper`, repeated). With only candidates of that helper left, the first of
    them and repeated True; with none, (None, False). Order is the draw's, so the draw stays deterministic."""
    cands = list(candidates)
    for c in cands:
        if last_helper is None or helper_of(c) != last_helper:
            return c, False
    return (cands[0], True) if cands else (None, False)


def order(candidates, last_helper, helper_of):
    """The candidates in the draw's order with those of the last holder's helper moved to the end, and whether the first of
    the result is a repeat (every candidate is of that helper)."""
    cands = list(candidates)
    fresh = [c for c in cands if last_helper is None or helper_of(c) != last_helper]
    stale = [c for c in cands if c not in fresh]
    return fresh + stale, bool(cands) and not fresh and last_helper is not None


def repeat_line(agent, role) -> str:
    return LINE_REPEAT % (agent, role)


LINE_ONE = "Role rotation: one candidate for %s: %s."
_SAID = set()  # G-0614: the keys said in this process (one slice), the way journald rate limits a repeated message to one


def once(key) -> bool:
    """True the first time `key` is asked in this process, False after: a line that repeats is said once per slice."""
    if key in _SAID:
        return False
    _SAID.add(key)
    return True


def say_repeat(say, agent, role, pool=None) -> None:
    """G-0614: the repeat line, once per slice for each (role, agent). A pool of exactly one member is no rotation fault, so it
    reads `one candidate for ROLE: NAME`; `pool` is the number of candidates, or None when it is not known."""
    if once(("repeat", role, agent)):
        say(LINE_ONE % (role, agent) if pool == 1 else repeat_line(agent, role))


# G-0485 (guide G-0366 point 4): how many agents can take each role, counted from the project's agents file.
MIN_CANDIDATES = 3
CANDIDATE_ROLES = ("builder", "tester", "guide", "judge")
LINE_FEW = "Role candidates: fewer than 3 candidates for a role, so the rotation will repeat a helper there."


def _can(agent) -> tuple:
    """The roles one agent can hold, read from its platform and its `writes` word (the real agents file has a reader and a writing agent
    for most helpers). A route CLI holds the roles of its table row (`reviewer` counts as `judge`; Hermes and Amp are builder only); a
    route agent that writes is a builder, one that does not holds the reader roles. A Muse agent that writes only builds; one that does
    not is read only and judges or guides (it cannot test). Claude Code, Kiro and OpenCode agents hold every role."""
    from umwayi import routetable
    platform, writes = getattr(agent, "platform", None), getattr(agent, "writes", False) is True
    route = routetable.ROUTES.get(platform)
    if route is not None:
        roles = tuple("judge" if r == "reviewer" else r for r in route.roles)
        if roles == ("builder",):
            return roles
        return ("builder",) if writes else tuple(r for r in roles if r != "builder")
    if platform == "muse":
        return ("builder",) if writes else ("judge", "guide")  # G-0487: started read only, a Muse agent runs no test
    return CANDIDATE_ROLES


def role_candidates(agents) -> dict:
    """role -> how many of `agents` can hold it."""
    counts = dict.fromkeys(CANDIDATE_ROLES, 0)
    for a in agents:
        for r in _can(a):
            if r in counts:
                counts[r] += 1
    return counts


def candidates_line(counts) -> str:
    return "Role candidates: " + ", ".join(f"{r} {counts.get(r, 0)}" for r in CANDIDATE_ROLES)


def thin_roles(counts) -> list:
    return [r for r in CANDIDATE_ROLES if counts.get(r, 0) < MIN_CANDIDATES]
