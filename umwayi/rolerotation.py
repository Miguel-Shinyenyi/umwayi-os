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
from pathlib import Path

from umwayi import fsutil
from umwayi.errors import UmwayiError

FILE = ".umwayi/role-rotation.json"
ROLES = ("judge1", "judge2", "reserve", "builder", "tester", "guide")
MAX_BYTES = 4096
LINE_REPEAT = "Role rotation: %s held %s last time and is the only candidate left."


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


def save(root, role, agent, helper) -> bool:
    """Write who holds `role` now. False when it cannot be written (the draw then has no memory, as before)."""
    if role not in ROLES or not isinstance(agent, str) or not isinstance(helper, str):
        return False
    try:
        roles = load(root)
        roles[role] = {"agent": agent[:64], "helper": helper[:64]}
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps({"roles": roles}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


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
