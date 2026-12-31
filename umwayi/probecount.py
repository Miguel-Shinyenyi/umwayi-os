"""G-0355: which signed in helpers are known to WORK, from a recorded probe, and how many are in use. Read only.

The owner's order (2026-12-19): signed in helpers such as Antigravity (`agy`) must count as helpers in use once a probe shows
they answer, even when the CLI has no status command. A route probe (`umwayi/routeprobe.py`) records a real small call per
CLI in `.umwayi/probes.json`. This module reads those records and decides three things: which route has no FRESH record
(and so is due for a probe), which CLIs worked, and how a list of CLIs falls into working, signed in and not probed, and not
signed in. It starts no program, imports no network library and writes nothing.

Fresh: a whole, stamped record (table hash and sum as `routetable.probe_ok` checks them) whose `when` day is at most
PROBE_FRESH_S old (the day has no hour, so one more day is allowed). Worked: fresh, and the sweep found a working model."""
from __future__ import annotations

import calendar
import time
from pathlib import Path

from umwayi import failcause, routetable, sessionprobe

PROBE_FRESH_S = 7 * 24 * 3600  # a record younger than this is not probed again
PROBES_PER_SLICE = 3  # at most this many CLIs are probed in one slice
MIN_LEFT_S = 300  # a slice with fewer seconds left than this probes nothing
PROBE_SHARE = 3  # probes may use at most one of this many parts of the slice


def _record(root, route):
    data = routetable._read_json(Path(root) / routetable.PROBES_FILE) or {}
    probes = data.get("probes")
    rec = probes.get(route) if isinstance(probes, dict) else None
    return rec if isinstance(rec, dict) else None


def _whole(route_name, rec) -> bool:
    """True when the record belongs to this route as the table is now and carries a matching sum (not hand edited)."""
    route = routetable.get(route_name)
    return (route is not None and rec.get("ran") is True and rec.get("table") == routetable.table_hash(route)
            and rec.get("sum") == routetable.record_sum(rec))


def _age_ok(rec, now) -> bool:
    try:
        then = calendar.timegm(time.strptime(rec.get("when"), "%Y-%m-%d"))
    except (TypeError, ValueError):
        return False
    age = (time.time() if now is None else now) - then
    return 0 <= age <= PROBE_FRESH_S + 86400


def fresh(root, route, now=None) -> bool:
    """A whole record of the route is recorded and is at most PROBE_FRESH_S old."""
    rec = _record(root, route)
    return rec is not None and _whole(route, rec) and _age_ok(rec, now)


def model_of(root, route, now=None):
    """The working model name of a fresh record, or None. The CLI answered with the one word in this model."""
    rec = _record(root, route)
    if rec is None or not (_whole(route, rec) and _age_ok(rec, now)) or rec.get("timed_out") is not False:
        return None
    sweep = rec.get("sweep")
    model = sweep.get("working_model") if isinstance(sweep, dict) else None
    return model if isinstance(model, str) and model else None


def worked(root, route, now=None) -> bool:
    return model_of(root, route, now) is not None


def why_not(root, route) -> str:
    """One fixed word for a probe that did not work: `missing` (the program did not start), `timed_out`, `not_signed_in`,
    `limit`, `model_unavailable`, `network`, `crashed`, `not_installed` or `no_answer`. Read from the record only, never from any output text."""
    rec = _record(root, route)
    if rec is None:
        return "missing"
    if rec.get("timed_out") is True:
        return "timed_out"
    # G-0707c: the record holds `fail_cause` (umwayi/failcause.py, the one classifier). `not_signed_in` is told only for that cause (a record of
    # an older run has no `fail_cause`: its `signin_enough` is read as before). A usage or rate limit is `limit`; model, network, crash
    # and not installed name themselves, so an error is never told as a sign in.
    cause = rec.get("fail_cause")
    if cause in (failcause.OUT_OF_USAGE, failcause.RATE_LIMITED):
        return "limit"
    if cause in (failcause.MODEL_UNAVAILABLE, failcause.NETWORK, failcause.CRASHED, failcause.NOT_INSTALLED):
        return cause
    if (cause == failcause.NOT_SIGNED_IN) if cause else rec.get("signin_enough") == "no":
        return "not_signed_in"
    if rec.get("limit_signal_seen"):
        return "limit"
    return "no_answer"


def due(root, routes, now=None, limit=PROBES_PER_SLICE) -> list:
    """The routes (in the order given) that have no fresh record, at most `limit` of them."""
    out = []
    for route in routes:
        if len(out) >= limit:
            break
        if not fresh(root, route, now):
            out.append(route)
    return out


def session_worked(root, cli, now=None) -> bool:
    """G-0433: the session probe (`umwayi/sessionprobe.py`) recorded that the helper's turn worked, on a day at most
    PROBE_FRESH_S old. Read from the fixed fields `day` and `ok` only, never from any text."""
    row = sessionprobe.load(root).get(cli)
    if not isinstance(row, dict) or row.get("ok") is not True:
        return False
    return _age_ok({"when": row.get("day")}, now)


def recorded(root, cli, route=None, now=None) -> bool:
    """G-0439: any record of this CLI, a route probe record or a session probe row, whether it worked or not. n60: only a record inside the freshness
    window (`PROBE_FRESH_S` and a day, as `worked` reads it); an older record says nothing."""
    rec = _record(root, route) if route is not None else None
    if rec is not None and _age_ok(rec, now):  # n60: a record older than the freshness window is no record (e2e61: a stale one closed 25 of 51 agents for good)
        return True
    row = sessionprobe.load(root).get(cli)
    return isinstance(row, dict) and _age_ok({"when": row.get("day")}, now)


def record_words(root, cli, route=None, now=None) -> str:
    """n60: the fixed words of the record that makes `not_working` true for `cli`: where it sits, its day and whether the turn worked ("session probe,
    day 2026-12-29, did not work"). "" when there is no live record. Read only; the log line of `deploy.shadow` prints it."""
    rec = _record(root, route) if route is not None else None
    if rec is not None and _age_ok(rec, now):
        return f"route probe {route}, day {rec.get('when')}, did not work"
    row = sessionprobe.load(root).get(cli)
    if isinstance(row, dict) and _age_ok({"when": row.get("day")}, now):
        return f"session probe, day {row.get('day')}, did not work, {row.get('tries', '?')} tries"
    return ""


def not_working(root, cli, route=None, now=None) -> bool:
    """G-0439: True when the helpers-in-use facts hold a record of this CLI and none of them says it worked. With no record at
    all it is False (nothing is known, so nothing is skipped)."""
    if (route is not None and worked(root, route, now)) or session_worked(root, cli, now):
        return False
    return recorded(root, cli, route, now)


def groups(root, clis, route_of, signed, now=None) -> tuple:
    """Fall `clis` (installed CLI names) into (working, signed in and not probed, not signed in). `route_of` maps a CLI to
    its route name (a CLI that is no route has none and counts as working when signed in: it is a seat helper). A CLI
    whose route has a recorded working probe is working even when it has no status command. G-0433: a CLI whose session probe
    worked is working too (the session probe proves a turn is answered, the route probe is limited to three CLIs a slice)."""
    working, unprobed, out_ = [], [], []
    for cli in clis:
        route = route_of.get(cli)
        if (route is not None and worked(root, route, now)) or session_worked(root, cli, now):
            working.append(cli)
        elif cli in signed and route is None:
            working.append(cli)
        elif cli in signed:
            unprobed.append(cli)
        else:
            out_.append(cli)
    return tuple(working), tuple(unprobed), tuple(out_)


def line(project_id, working, unprobed, not_signed, off=(), missing=(), pending=False, unlisted=()) -> str:
    def part(names):
        return "(" + (", ".join(names) if names else "none") + ")"
    extra = ""
    if off:  # G-0433: a CLI the owner's switch turned off and a CLI whose program is absent are named, never silently left out
        extra += f", {len(off)} switched off {part(off)}"
    if missing:
        extra += f", {len(missing)} not installed {part(missing)}"
    if unlisted:  # G-0714e (Q-1612, e2e39: gemini was counted not signed in with no login line and no version line): a program with no login row is named, not counted
        extra += f", {len(unlisted)} with no login line, not counted {part(unlisted)}"
    # G-0655: before the seed step the agents file cannot be read, so no sign in mark exists yet: "0 not signed in" would count nothing
    signed_out = ("not signed in: not checked yet, the sign in probes run after the seed step" if pending and not not_signed
                  else f"{len(not_signed)} not signed in {part(not_signed)}")
    return (f"project {project_id}: helpers in use: {len(working)} working {part(working)}, {len(unprobed)} signed in and "
            f"not probed {part(unprobed)}, {signed_out}{extra}.")
