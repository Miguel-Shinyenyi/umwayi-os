"""G-0345: which helpers WORK and which of them have working UI design tools. Read only.

The owner's goal (2026-12-19): umwayi-os must know its CLIs for the usage limit shuffle and must be able to tell (a) the ones
that work and (b) the ones that have a signed in design tool, so that it shuffles properly. This module only reads
`.umwayi/probes.json`, `.umwayi/routes-accepted.txt` and the route table. It starts no program and writes nothing.

`working`: the seat helpers (Claude Code and the base pool of the seats module, integrated platforms with a run path) and
every route that is enabled (a recorded probe that ran AND the owner's acceptance line).
`design_capable`: the working helpers whose recorded `design` probe says a tool is signed in (one named tool, or any).
A helper with no design record is not design capable: unknown counts as no."""
from __future__ import annotations

import calendar
import time
from pathlib import Path

from umwayi import probecount, routetable, seats

DESIGN_TOOLS = ("lovable", "canva", "v0", "stitch")
SEAT_HELPERS = ("claude-code",) + tuple(sorted(seats.HOME, key=seats.HOME.get))


def _probes(root) -> dict:
    data = routetable._read_json(Path(root) / routetable.PROBES_FILE) or {}
    got = data.get("probes")
    return got if isinstance(got, dict) else {}


def working(root) -> tuple:
    """Helpers that can take a run now, in a fixed order: the seat helpers, then the enabled routes in sorted order."""
    extra = tuple(n for n in routetable.names() if routetable.enabled(root, n))
    return tuple(dict.fromkeys(SEAT_HELPERS + extra))


def design(root, helper) -> dict:
    """The recorded design booleans of one helper: {tool: bool}, all False when nothing is recorded."""
    rec = _probes(root).get(helper)
    d = rec.get("design") if isinstance(rec, dict) else None
    d = d if isinstance(d, dict) else {}
    return {t: d.get(t) is True for t in DESIGN_TOOLS}


def configured(root, helper) -> dict:
    """The recorded `configured` booleans of one helper (listed with a way to sign in, not proven): {tool: bool}."""
    rec = _probes(root).get(helper)
    d = rec.get("design") if isinstance(rec, dict) else None
    c = d.get("configured") if isinstance(d, dict) else None
    c = c if isinstance(c, dict) else {}
    return {t: c.get(t) is True for t in DESIGN_TOOLS}


OLD_AFTER_S = 24 * 3600


def is_old(root, helper, now=None) -> bool:
    """True when the helper has a design record whose `at` is older than 24 hours or cannot be read (a sign out after the
    probe is not seen until the next probe, so an old record is shown as old). No record: False (there is nothing to age)."""
    rec = _probes(root).get(helper)
    d = rec.get("design") if isinstance(rec, dict) else None
    if not isinstance(d, dict):
        return False
    at = d.get("at")
    try:
        fmt = "%Y-%m-%dT%H:%M:%SZ" if isinstance(at, str) and "T" in at else "%Y-%m-%d"
        then = calendar.timegm(time.strptime(at, fmt))
    except (TypeError, ValueError):
        return True
    return (time.time() if now is None else now) - then > OLD_AFTER_S


def design_capable(root, tool=None) -> tuple:
    """Working helpers with a signed in design tool: `tool` when given (one of DESIGN_TOOLS), else any of them. An unknown
    tool word gives no helper."""
    if tool is not None and tool not in DESIGN_TOOLS:
        return ()
    out = []
    for h in working(root):
        d = design(root, h)
        if (d[tool] if tool else any(d.values())):
            out.append(h)
    return tuple(out)


def report(root, now=None) -> list:
    """Lines for the owner: working helpers, design capable helpers, and what is known but not usable."""
    root = Path(root)
    lines = []
    w = working(root)
    lines.append("Working helpers (%d): %s." % (len(w), ", ".join(w)))
    answering = tuple(n for n in routetable.names() if probecount.worked(root, n, now))  # G-0355: a fresh probe got an answer
    if answering:
        waiting = [n for n in answering if n not in w]
        lines.append("Probed and answering (%d): %s.%s" % (len(answering), ", ".join(answering),
                     " Not yet in the shuffle (accept it and give it an agent row): %s." % ", ".join(waiting) if waiting else ""))
    for t in DESIGN_TOOLS:
        got = design_capable(root, t)
        names = ["%s (old)" % h if is_old(root, h, now) else h for h in got]
        lines.append("Design tool %s signed in on: %s." % (t, ", ".join(names) if names else "none"))
        conf = [h for h in working(root) if configured(root, h)[t] and not design(root, h)[t]]
        if conf:
            lines.append("Design tool %s configured, not proven signed in, on: %s." % (t, ", ".join(conf)))
    any_ = design_capable(root)
    lines.append("Design capable helpers (%d): %s." % (len(any_), ", ".join(any_) if any_ else "none"))
    probes = _probes(root)
    for n in (x for x in routetable.names() if x not in w):
        r = routetable.get(n)
        why = []
        if not routetable.probe_ok(root, n):
            why.append("no probe")
        if not routetable.accepted(root, n):
            why.append("not accepted")
        if r is not None and not r.free:
            why.append("paid plan")
        if r is not None and not r.headless_signin:
            why.append("no headless sign in")
        if r is not None and r.modal_step:
            why.append("Modal step")
        grp = " (lock group %s)" % r.lock_group if r is not None and r.lock_group else ""
        rec = probes.get(n)
        at = rec["design"].get("at") if isinstance(rec, dict) and isinstance(rec.get("design"), dict) else None
        lines.append("Known, not working: %s%s: %s.%s" % (n, grp, ", ".join(why) or "waiting",
                                                          " Design probe at %s." % at if at else ""))
    for n, why in sorted(routetable.NOT_ROUTES.items()):
        lines.append("Known, not a route: %s: %s." % (n, why))
    return lines
