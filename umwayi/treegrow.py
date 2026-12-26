"""Muse try 7, integration B: the real grow pass behind `umwayi tree grow`.

The person names the guide and the two judges on the command line;
nothing here picks or seats an agent. Both judges must differ from
each other and from the guide. Helpers run read only through the
caller supplied run function, which the command wires to the same
path the main goal talk uses. Pure except for the run calls: the
standard library and the sibling record modules only.
"""

from __future__ import annotations

from datetime import date as _date
from pathlib import Path

from umwayi import goalgrow

REFUSAL = ("umwayi: tree grow: refused: the guide and the two judges "
           "must name three different agents. "
           "Nothing was asked and nothing was changed.")
MISSING = ("umwayi: tree grow: the real pass is not wired: it would ask a guide "
           "(roles there, gaps, proven, split) and two judges (role judge) through "
           "the helper path the main goal talk uses, run or shadow._agent_run, "
           "with the judges seated by the panel rules; only --dry-run is shipped. "
           "Nothing was asked and nothing was changed.")
MOVED = ("umwayi: tree grow: the real pass runs outside the core: "
         "python3 -m deploy.maingoal grow --guide NAME --judges A,B [--max-asks N]. "
         "Nothing was asked and nothing was changed.")


def parse_judges(value) -> list:
    """The two judge names from a --judges A,B value, stripped."""
    if not isinstance(value, str):
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def distinct(guide, judges) -> bool:
    """True when the guide and the two judges are three different names."""
    names = list(judges) if isinstance(judges, (list, tuple)) else []
    if not isinstance(guide, str) or not guide:
        return False
    if len(names) != 2:
        return False
    if any(not isinstance(name, str) or not name for name in names):
        return False
    return len({guide, names[0], names[1]}) == 3


def make_ask(guide, judges, run):
    """An ask(role, prompt) function that sends guide roles to the guide
    and judge roles to the two judges in turn through run(root, agent,
    prompt). The run function is the helper path the talk uses."""
    names = list(judges)
    state = {"n": 0}

    def _ask(role, prompt):
        if role == "judge":
            agent = names[state["n"] % 2]
            state["n"] += 1
        else:
            agent = guide
        return run(agent, prompt)

    return _ask


def run_pass(root, guide, judges, max_asks=32, run=None, now=None,
             proven_all=False, collect=None, back_only=False) -> dict:
    """Run the real grow pass with the named helpers.

    root holds the main goal file; guide names the guide agent and
    judges holds the two judge names; run(agent, prompt) is the helper
    path the talk uses; now is the day. With proven_all every area
    with files is asked in the proven stage, else only the areas the
    gaps goals claim and a few more by evidence. Returns the grow
    summary. A bad name set raises ValueError with the fixed refusal
    line.
    """
    if not distinct(guide, judges):
        raise ValueError(REFUSAL)
    if not isinstance(max_asks, int) or isinstance(max_asks, bool) \
            or max_asks < 1:
        raise ValueError("refused: the bound on asks is not usable.")
    base = Path(root)
    day = now or _date.today().isoformat()
    ask = make_ask(guide, list(judges), run)
    return goalgrow.grow(base, ask, day, max_asks=max_asks,
                         judges=tuple(judges), proven_all=proven_all,
                         guide=guide, collect=collect, back_only=back_only)
