"""G-0447 (owner, 2026-12-22: "include cursor grok and hermes, every helper that is on by default should be in use in all role
rotations"). The builder, tester and guide seats are drawn like the judge seats of G-0446: every eligible helper takes part and each
draw seats the one that held THAT KIND of seat longest ago (never seated first). Pure reads of the project's agent list and the
role record (`umwayi/rolerotation.py`); this module starts no program.

Who is eligible, by kind:
  builder  a helper that can write: a Muse or route CLI agent with `writes: true`, or any Claude Code or OpenCode agent.
           Hermes builds only, so it is in this pool and in no other.
  tester   a helper that can start as a reader (not `routeplatform.NO_READ_ONLY`: amp, hermes) and an agent that does not write.
  guide    the same as the tester.
Every pool also needs the helper's CLI switched on (`clienable`), no recorded failing probe (`probecount`), and the agent not at its
usage limit today (the `.umwayi/judges-at-limit.json` day record). The rules that stay: no helper twice in a row in one seat
(`rolerotation.order`), a goal's guide, builder and tester are three different agents, and a swap happens only on a usage limit."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from umwayi import clienable, probecount, rolerotation, routeplatform, routetable
from umwayi.errors import UmwayiError

KINDS = ("builder", "tester", "guide")
HELPERS = ("claude-code", "muse", "opencode") + tuple(routeplatform.BUILT) + tuple(routeplatform.TRIAL)
LIMIT_FILE = ".umwayi/judges-at-limit.json"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
NEVER = -1  # the tick of a helper that never held a seat of the kind: it sorts first


def out_today(root, day=None) -> set:
    """The agent names at their usage limit today (the record of `deploy/judgelimit.py`). Unreadable or another day: none."""
    try:
        data = json.loads((Path(root) / LIMIT_FILE).read_text(encoding="utf-8"))
        if data.get("day") != (day or time.strftime("%Y-%m-%d", time.gmtime())):
            return set()
        return {n for n in data.get("names", []) if isinstance(n, str) and _NAME.fullmatch(n)}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def fits(agent, kind) -> bool:
    """True when this agent may hold a seat of `kind` (the table above)."""
    plat = getattr(agent, "platform", None)
    if plat not in HELPERS or kind not in KINDS:
        return False
    writes = bool(getattr(agent, "writes", False))
    if kind == "builder":
        return writes or plat in ("claude-code", "opencode")
    return plat not in routeplatform.NO_READ_ONLY and not writes


def eligible(root, kind, environ=None) -> list:
    """The agent names of the project's agents.yaml that may hold a seat of `kind` today, in file order. Empty when the list cannot
    be read (nothing is invented)."""
    try:
        from umwayi import agents
        loaded = agents.load(Path(root))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return []
    gone = out_today(root)
    out = []
    for a in loaded:
        if a.name in gone or not fits(a, kind) or not clienable.agent_is_on(a.platform, environ):
            continue
        cli = clienable.cli_of(a.platform)
        route = next((w for w in (a.platform, cli) if routetable.get(w) is not None), None)
        if probecount.not_working(root, cli, route):
            continue
        out.append(a.name)
    return out


def pool(root, kind, listed, environ=None) -> tuple:
    """The project's own list (the owner's order and names stay) with every other eligible agent added after it, minus the agents at
    their usage limit today. With no list the project has not opted in to turns and the result is none."""
    names = [n for n in (listed or ()) if isinstance(n, str)]
    if not names:
        return ()
    gone = out_today(root)
    extra = [n for n in eligible(root, kind, environ) if n not in names]
    return tuple(n for n in names + extra if n not in gone)


def lru(root, kind, names, helper_of) -> list:
    """`names` with the agents of the helper that held a seat of `kind` longest ago first, a helper never seated before any that was;
    the order of `names` breaks a tie. `helper_of`: agent name -> helper word."""
    ticks = rolerotation.used(root, kind)
    names = list(names)
    return sorted(names, key=lambda n: (ticks.get(helper_of(n) or "", NEVER), names.index(n)))


def mark(root, kind, helper) -> bool:
    """The helper now holds a seat of `kind`: it is the most recently used one."""
    return bool(helper) and rolerotation.mark_used(root, kind, [helper])
