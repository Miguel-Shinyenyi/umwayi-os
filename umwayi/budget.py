"""Budget governor, tasks B.3 to B.5 and B.8: the ledger in the logbook, limits, change entries, status, calibrate.

The ledger is read from chained logbook entries with source `umwayi budget` only (approved answer B-Q1); there is
no second ledger file. Three fixed shapes, each one Added line:

    reserve  Reserved run R for agent A (P): 1000000 micros (100 UU)
    settle   Settled run R for agent A (P): measured 123456 micros (13 UU); models m1, m2; tokens input I,
             output O, cache_read CR, cache_creation CC; requests N; released 876544 micros
    change   units.yaml changed (sha256 HEX): limits.per_day 500 to 600; models.m.input none to 3000000
             (2026-11-09, owner)

Anything else with that source is a ledger problem: every start and `budget status` are refused (exit 2), like a
broken chain. A reservation without a settle counts in full (B-Q4) until `umwayi budget settle-lost --by NAME`.
A day is the logbook date of the reservation; a run that passes midnight counts on the day it was reserved.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from umwayi import bedrockgate, bedrockrates, credits, logbook, runlock, units
from umwayi.errors import ConfigError, UmwayiError, UsageError

try:
    import fcntl
except ImportError:  # for example on Windows
    fcntl = None

SOURCE = "umwayi budget"
# Muse try 6, step 19 (Q-0616): the source of the logbook line written each time a counted limit would have stopped
# something and open mode let it pass. A new source, so the ledger (which reads only `umwayi budget`) is untouched.
OPEN_SOURCE = "umwayi budget open"
MIN_RUNS, MIN_DAYS = 20, 7  # B.R1.8: calibration needs at least 20 measured runs over at least 7 days
DAY_LIMITS = ("per_day", "per_agent_per_day", "per_platform_per_day")

_N = r"(0|[1-9][0-9]{0,15})"
_WORD = r"([a-z][a-z0-9-]{0,31})"
_RUN = r"([0-9a-f]{16})"
_MODEL = r"[A-Za-z0-9._:/-]{1,64}"
# G-0561: a new reserve row may end with ` on provider P` and ` model M` (the provider and model of the agent row at the start), so a stop that counts
# a provider's spend still finds the row after its agent row is renamed or removed. A row without them is read as before (it counts by agent name).
_RESERVE = re.compile(rf"^Reserved run {_RUN} for agent {_WORD} \({_WORD}\): {_N} micros \({_N} UU\)(?: on provider {_WORD})?(?: model ({_MODEL}))?$")
_SETTLE = re.compile(
    rf"^Settled run {_RUN} for agent {_WORD} \({_WORD}\): (measured|declared|unknown) {_N} micros \({_N} UU\); "
    rf"models (none|{_MODEL}(?:, {_MODEL}){{0,9}}); tokens input {_N}, output {_N}, cache_read {_N}, "
    rf"cache_creation {_N}; requests {_N}; released {_N} micros$")
_CHANGE = re.compile(r"^units\.yaml changed \((sha256 [0-9a-f]{64}|removed)\): (.+)$")
# A value of a units.yaml change item, exactly the shapes `units.Units.state` writes: none; a word (a cost kind, a mode, a provider name with digits or a
# hyphen); a date (`until`); a number (G-0589: it may have decimals, `failed_fast_share 0.1`; its change entry was refused before, so every start was refused), with ` UU` and the owner's `(date, source)` for an acceptance (the shape `state` writes: `10000 UU (2026-11-23, owner)`).
_VAL = (r"(none|[a-z][a-z0-9_-]{0,31}|[0-9]{4}-[0-9]{2}-[0-9]{2}"
        r"|[0-9]{1,13}(?:\.[0-9]{1,6})?(?: UU)?(?: \([0-9]{4}-[0-9]{2}-[0-9]{2}, [^\s;,()]{1,210}\))?)")
_ITEM = re.compile(rf"^([A-Za-z0-9._:/-]{{1,200}}) {_VAL} to {_VAL}$")
NO_CHANGE = "no rate or limit changed"


class LedgerError(UmwayiError):
    """A `umwayi budget` entry that is not one of the fixed shapes. Never quotes the entry."""


@dataclass(frozen=True)
class Reserve:
    run: str
    agent: str
    platform: str
    micros: int
    date: str
    parent: str | None = None  # the run id that was given to this run and was taken already (a run inside a run, or a copied id)
    provider: str = ""  # G-0561: the provider word of the agent row when the run was reserved ("" for an older row or an agent with none)
    model: str = ""  # G-0561: the model id of the agent row then ("" when none)
    role: str = ""  # G-0706d (E37-24): the role word of the run, written on the reserve entry's Checked line when the run started ("" for an older row)


@dataclass(frozen=True)
class Settle:
    run: str
    agent: str
    platform: str
    tag: str
    micros: int
    models: tuple
    tokens: tuple  # input, output, cache_read, cache_creation
    requests: int
    released: int


@dataclass
class Ledger:
    reserves: dict = field(default_factory=dict)  # run -> Reserve, oldest first
    settles: dict = field(default_factory=dict)  # run -> Settle
    units_state: dict = field(default_factory=dict)  # the rates and limits of the newest change entry
    units_hash: str | None = None  # "sha256 HEX", "removed", or None when no change was ever logged

    def open_runs(self) -> list:
        return [r for run, r in self.reserves.items() if run not in self.settles]


def _bad(number: int, what: str) -> LedgerError:
    return LedgerError(f"budget: logbook entry {number} (source {SOURCE}) is not {what}. Every agent start is "
                       "refused until the logbook is restored from a copy you trust (for example git).")


def parse_ledger(entries: list) -> Ledger:
    """The ledger of the logbook entries (oldest first). A malformed budget entry is a LedgerError."""
    led = Ledger()
    for number, e in enumerate(entries, 1):
        if e.source != SOURCE:
            continue
        m = _RESERVE.match(e.added)
        if m:
            run, agent, platform, micros, shown = m.group(1), m.group(2), m.group(3), int(m.group(4)), int(m.group(5))
            provider, model = m.group(6) or "", m.group(7) or ""
            if shown != units.uu(micros) or run in led.reserves:
                raise _bad(number, "a reservation with a new run id and its UU")
            parent = logbook.supervised_run_of(getattr(e, "checked", ""))
            led.reserves[run] = Reserve(run, agent, platform, micros, e.date, parent if parent != run else None, provider, model, role_of(getattr(e, "checked", "")))
            continue
        m = _SETTLE.match(e.added)
        if m:
            g = m.groups()
            run, agent, platform, tag = g[0], g[1], g[2], g[3]
            micros, shown = int(g[4]), int(g[5])
            r = led.reserves.get(run)
            if (r is None or run in led.settles or r.agent != agent or r.platform != platform
                    or shown != units.uu(micros) or int(g[12]) != max(0, r.micros - micros)):
                raise _bad(number, "the one settle of an earlier reservation")
            models = () if g[6] == "none" else tuple(g[6].split(", "))
            led.settles[run] = Settle(run, agent, platform, tag, micros, models,
                                      tuple(int(x) for x in g[7:11]), int(g[11]), int(g[12]))
            continue
        m = _CHANGE.match(e.added)
        if m:
            state = dict(led.units_state)
            if m.group(2) != NO_CHANGE:
                for item in m.group(2).split("; "):
                    im = _ITEM.match(item)
                    if not im:
                        raise _bad(number, "a units.yaml change entry")
                    key, old, new = im.groups()
                    if state.get(key, "none") != old:
                        raise _bad(number, "a units.yaml change entry that follows the one before it")
                    if new == "none":
                        state.pop(key, None)
                    else:
                        state[key] = new
            led.units_state = state
            led.units_hash = m.group(1)
            continue
        raise _bad(number, "one of the fixed budget shapes")
    return led


def read_ledger(root: Path) -> Ledger:
    """From an intact logbook only (read_checked refuses a broken chain or a hand edit)."""
    return parse_ledger(logbook.read_checked(root))


CAUSE_CHARS = 120  # G-0716w (Q-1732): the longest cause text a line carries


def cause_of(exc) -> str:
    """G-0716w (E43-01, E43-03, Q-1732; e2e43: `the ledger cannot be read` stood for eleven causes and the text was dropped in three places): the words
    that name a failure. The exception TYPE always, and for a UmwayiError its text up to CAUSE_CHARS characters (a logbook or ledger error never quotes
    an entry: it names a state, an entry NUMBER or a command). An OSError adds the operating system's reason. Any other class says its type only. Pure."""
    kind = type(exc).__name__
    if isinstance(exc, UmwayiError):
        return f"{kind}: {str(exc)[:CAUSE_CHARS]}"
    if isinstance(exc, OSError) and exc.strerror:
        return f"{kind}: {str(exc.strerror)[:CAUSE_CHARS]}"
    return kind


def ledger_cause(root) -> str:
    """G-0716w: '' when `read_ledger` works on a root now, else `cause_of` the error. Reads only, never raises, changes no signature that
    `read_ledger` callers rely on (`release_dead_reserves` and `rootstate.spent_today_uu` still answer None; the driver asks here for the words)."""
    try:
        read_ledger(Path(root))
    except Exception as e:  # noqa: BLE001
        return cause_of(e)
    return ""


def ledger_problem(root) -> str:
    """G-0716w (E43-04): the first problem line of the read only `logbook.verify` (the function behind `umwayi logbook verify`), at most CAUSE_CHARS
    characters. '' when it finds none or cannot run. This only reads: it never recovers and never seals (both are owner commands)."""
    try:
        found = logbook.verify(Path(root)).problems
        return found[0].render()[:CAUSE_CHARS] if found else ""
    except Exception:  # noqa: BLE001
        return ""


ONE_STEP_WAIT_SECONDS = 15.0


@contextmanager
def one_step(root):
    """One reader-then-writer of the ledger at a time: what is read inside is still true when the entry is written.
    The lock is on the .umwayi folder itself, so no lock file appears. The kernel lets go when the holder dies."""
    if fcntl is None:
        raise UmwayiError("budget: file locking is not available on this platform, so nothing can be reserved")
    folder = Path(root) / ".umwayi"
    try:
        folder.mkdir(exist_ok=True)
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        raise UmwayiError("budget: the .umwayi folder cannot be locked") from None
    try:
        deadline = time.monotonic() + ONE_STEP_WAIT_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise UmwayiError("budget: another run held the ledger too long") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


# ------------------------------------------------------------ change entries (B.5)


def harness_names(root) -> frozenset:
    """G-0557: the agent names of OpenCode on Bedrock in agents.yaml, whose spend the 5 percent stop counts too (see umwayi/bedrockgate.py). An unreadable
    agents file gives no name, so only the platform rows count then. Reads one file of the root; no network."""
    from umwayi import agents  # late: agents imports this module
    try:
        return bedrockgate.harness_agents(agents.load(root))
    except (UmwayiError, OSError):
        return frozenset()


def pending_change(u: units.Units, led: Ledger) -> str | None:
    """The Added text of the change entry the current units.yaml needs, or None when it was logged already."""
    now = f"sha256 {u.sha256}" if u.present else "removed"
    if now == (led.units_hash or "removed"):
        return None
    new, old = u.state(), led.units_state
    items = [f"{k} {old.get(k, 'none')} to {new.get(k, 'none')}" for k in sorted(set(old) | set(new))
             if old.get(k) != new.get(k)]
    return f"units.yaml changed ({now}): " + ("; ".join(items) if items else NO_CHANGE)


def change_entry(when: str, added: str) -> logbook.Entry:
    return logbook.Entry(when, SOURCE, added, "units.yaml was read and validated before the reservation; this entry "
                         "is written before the new values are first used",
                         "Only names and numbers are logged. Nothing was started by this entry.")


# ------------------------------------------------------------ totals and limits (B.4)


@dataclass
class Day:
    used: int = 0
    reserved: int = 0
    by_agent: dict = field(default_factory=dict)  # name -> [used, reserved]
    by_platform: dict = field(default_factory=dict)
    by_tag: dict = field(default_factory=lambda: {t: 0 for t in units.TAGS})

    def _add(self, d: dict, key: str, i: int, micros: int) -> None:
        d.setdefault(key, [0, 0])[i] += micros


def day_totals(led: Ledger, day: str) -> Day:
    out = Day()
    for run, r in led.reserves.items():
        if r.date != day:
            continue
        s = led.settles.get(run)
        if s is None:  # open: counted in full (B-Q4)
            out.reserved += r.micros
            out._add(out.by_agent, r.agent, 1, r.micros)
            out._add(out.by_platform, r.platform, 1, r.micros)
        else:
            out.used += s.micros
            out.by_tag[s.tag] += s.micros
            out._add(out.by_agent, r.agent, 0, s.micros)
            out._add(out.by_platform, r.platform, 0, s.micros)
    return out


def metered(led: Ledger, day: str) -> dict:
    """E2E 31 (F6, B14): the day's spend as a billing meter reads it. `measured` is what a usage reading proved; `declared` and
    `unknown` are settled runs counted at an estimate; `in_flight` is the open reservations (work not yet settled, at the per run cap).
    `metered` = measured + unknown + in_flight: the figure the cap judges, because 98 percent of a day's spend can be a declared
    estimate that says nothing about cost. G-0676v (guide G-0393 ask 2): a run with no reading at all (unknown) is settled at its declared
    worst case price (`unknown_worst_case`) and that price is charged here, so a helper that cannot be metered never runs without bound.
    `spent` is the old figure (used + reserved). All in whole UU, rounded up."""
    d = day_totals(led, day)
    up = lambda m: -(-m // units.MICROS_PER_UU)  # noqa: E731
    out = {"measured": up(d.by_tag["measured"]), "declared": up(d.by_tag["declared"]), "unknown": up(d.by_tag["unknown"]),
           "in_flight": up(d.reserved), "spent": up(d.used + d.reserved)}
    out["metered"] = up(d.by_tag["measured"] + d.by_tag["unknown"] + d.reserved)
    return out


def cap_split_words(m: dict, cap_uu: int, mode: str | None = None) -> str:
    """The cap line's figures, measured and declared apart: `spent 9211 UU (measured 21, declared 9090, unknown 100, in flight 0); the cap
    of 300 UU counts measured, unknown and in flight work, 21 UU`."""
    if mode:  # G-0681f (e2e33 B18): one line with spent, cap, mode and unknown; in open mode the cap is only a mark, so the line says what it holds
        held = "does not hold a run" if mode == "open" else "holds the run"
        return (f"spent {m['spent']} UU (measured {m['measured']}, declared {m['declared']}, unknown {m['unknown']}, in flight {m['in_flight']}); "
                f"mode {mode}, the cap of {int(cap_uu)} UU {held}; metered {m['metered']} UU (measured, unknown and in flight); "
                f"unknown work is counted until the day ends")
    return (f"spent {m['spent']} UU (measured {m['measured']}, declared {m['declared']}, unknown {m['unknown']}, in flight "
            f"{m['in_flight']}); the cap of {int(cap_uu)} UU counts measured, unknown and in flight work, {m['metered']} UU")


def renewal_worst_case_uu(per_run_uu: int, renewals: int) -> int:
    """G-0676v (guide G-0393 ask 1): the most one task can spend on panel renewals in open mode: each renewal lets one more run of at most
    `per_run_uu` start, and there are at most `renewals` renewals (`needsyou.MAX_RECHECKS`). Whole UU."""
    return max(0, int(per_run_uu)) * max(0, int(renewals))


def task_worst_case_uu(task_uu: int, per_run_uu: int, renewals: int, open_mode: bool, day_uu=None, fix_tries: int = 0) -> int:
    """G-0684b (guide G-0395 ask 4): the most one task can spend, from its budget `task_uu`. Capped mode: the task limit holds every run
    (`goalbudget.next_cap`), so the task budget, never more than the day limit `day_uu` (when given). Open mode: a run starts while
    even 1 UU of the budget is left and may spend the per-run cap, so one allowance ends at `task_uu - 1 + per_run`; each panel renewal
    (`goal._grant_allowance`, at most `renewals`) grants the first allowance again, so `renewals + 1` allowances. `fix_tries` (default 0;
    `goalfix.MAX_TRIES`): each fix try has its own budget of the task budget (`goalrun._FixRun`) and ends the same way, so every allowance
    holds `1 + fix_tries` such runs (a bound that does not reset-count: it assumes a renewal gives the tries again). Whole UU."""
    task, run, k = max(0, int(task_uu)), max(0, int(per_run_uu)), 1 + max(0, int(fix_tries))
    if not open_mode:
        total = task * k
        return total if day_uu is None else min(total, max(0, int(day_uu)))
    return (max(task - 1, 0) + run) * k * (max(0, int(renewals)) + 1)


def slice_worst_case_uu(task_uu: int, per_run_uu: int, renewals: int, open_mode: bool, tasks: int, day_uu=None, fix_tries: int = 0) -> int:
    """G-0684b: the most `tasks` tasks of one plan, all with the budget `task_uu`, can spend. Capped mode: the sum of the (task plus fix try)
    budgets, never more than the day limit `day_uu` (when given). Open mode: `tasks` times `task_worst_case_uu` (no limit holds a run)."""
    n = max(0, int(tasks))
    if not open_mode:
        total = n * max(0, int(task_uu)) * (1 + max(0, int(fix_tries)))
        return total if day_uu is None else min(total, max(0, int(day_uu)))
    return n * task_worst_case_uu(task_uu, per_run_uu, renewals, True, None, fix_tries)


@dataclass(frozen=True)
class Fit:
    ok: bool
    need: int  # micros, the per-run cap
    left: dict  # limit name -> micros left before this reservation
    limit: str | None = None  # the first limit that does not fit

    def left_uu(self, name: str) -> int:
        return max(0, self.left[name]) // units.MICROS_PER_UU

    def left_today_uu(self) -> int:
        return min(self.left_uu(n) for n in DAY_LIMITS)


def limited(u) -> bool:
    """True when umwayi's own counted limits refuse, stop and ask. False when the owner's units.yaml turns open mode
    on (`limits.mode: open`): a run starts with the per-run cap whatever is left of a counted budget. The one switch
    every counted-budget gate reads; there is no second copy of the rule. Anything without the word is capped."""
    return getattr(u, "mode", units.CAPPED_MODE) != units.OPEN_MODE


def open_mode_read(root, day=None):
    """True or False for the mode of this root's units.yaml, None when the file cannot be read or is invalid (G-0593: the
    caller may then keep what it last read). Reads only; takes no lock. `day` defaults to today (UTC)."""
    try:
        u = units.load(Path(root), day or time.strftime("%Y-%m-%d", time.gmtime()))
    except ConfigError:
        return None
    return not limited(u)


def open_mode(root, day=None) -> bool:
    """True when this root's units.yaml turns open mode on. An unreadable or invalid file is not open: closed.
    Reads only, takes no lock. `day` defaults to today (UTC); the mode does not depend on it."""
    return open_mode_read(root, day) is True


def open_pass_text(limit: str, have_uu, budget_uu, cap_uu: int) -> str:
    """The line said when `limit` (task, goal, day, plan, fix, or the slice's day cap) would have stopped a run in
    capped mode: which limit, the figure, and that open mode let it pass with the per-run cap. `budget_uu` None when
    the figure has no single budget (the day's left, the smallest of three limits)."""
    have = max(0, int(have_uu))
    of = f" of {int(budget_uu)} UU" if budget_uu is not None else ""
    if have > 0 and budget_uu is not None and have == int(budget_uu):  # G-0671m (B37): none of it spent, so not "left of" itself
        return (f"the {limit} budget is {have} UU and none of it has been used, less than the per-run cap of {int(cap_uu)} UU, and the budget mode is open "
                "(limits.mode is open in units.yaml), so the budget does not hold the run to what is left")
    if have > 0:  # Q-0623 review: some of it is left, so it is not spent; G-0655: say that it is less than the cap, once, and not "under" it
        return (f"the {limit} budget has {have} UU left{of}, less than the per-run cap of {int(cap_uu)} UU, and the budget mode is open "
                "(limits.mode is open in units.yaml), so the budget does not hold the run to what is left")
    return (f"the {limit} budget is spent ({have} UU left{of}), and the budget mode is open (limits.mode is open in "
            f"units.yaml), so the run starts with the per-run cap of {int(cap_uu)} UU")


def open_pass_entry(when: str, added: str) -> logbook.Entry:
    """One logbook line for a limit that would have stopped something and open mode let pass. Under OPEN_SOURCE, so
    the ledger never reads it; the reservation and settle entries that follow are the ledger's as today."""
    return logbook.Entry(when, OPEN_SOURCE, added, "units.yaml holds limits.mode open, so umwayi's own counted "
                         "limits did not refuse, stop or ask here", "Nothing was spent or started by this entry.")


def cap_problem(u: units.Units, cap_uu) -> str | None:
    """Why --cap-uu CAP_UU is not allowed (exit 64), or None. A whole number from 1 to limits.per_run (W9.R15.3)."""
    if isinstance(cap_uu, bool) or not isinstance(cap_uu, int) or cap_uu < 1:
        return "the cap must be a whole number of UU, at least 1"
    if cap_uu > u.limits["per_run"]:
        return f"the cap of {cap_uu} UU is above limits.per_run ({u.limits['per_run']} UU)"
    return None


def fit(led: Ledger, u: units.Units, agent: str, platform: str, day: str, cap_uu: int | None = None) -> Fit:
    """Does a reservation of per_run fit per_day, per_agent_per_day and per_platform_per_day? (B.R1.6)

    cap_uu (W9.6) replaces per_run for this one reservation; the three day limits are checked against it as before.
    A cap that is not allowed is a usage error (64), never a larger reservation."""
    t = day_totals(led, day)
    if cap_uu is not None:
        problem = cap_problem(u, cap_uu)
        if problem is not None:
            raise UsageError(f"budget: {problem}")
    need = units.limit_micros(u.limits["per_run"] if cap_uu is None else cap_uu)
    a = t.by_agent.get(agent, [0, 0])
    p = t.by_platform.get(platform, [0, 0])
    left = {"per_day": units.limit_micros(u.limits["per_day"]) - t.used - t.reserved,
            "per_agent_per_day": units.limit_micros(u.limits["per_agent_per_day"]) - sum(a),
            "per_platform_per_day": units.limit_micros(u.limits["per_platform_per_day"]) - sum(p)}
    if not limited(u):  # Muse try 6, step 19: open mode lifts the three day limits; the per-run need is still reserved
        return Fit(True, need, left)
    for name in DAY_LIMITS:
        if need > left[name]:
            return Fit(False, need, left, name)
    return Fit(True, need, left)


def refused_text(agent: str, f: Fit) -> str:
    return (f"Refused agent {agent}: the budget limit {f.limit} has {f.left_uu(f.limit)} UU left, a run needs "
            f"{units.uu(f.need)} UU")


def cap_refused_text(agent: str, platform: str, cap_uu: int, reading: units.Reading) -> str:
    """W9.R15.5: a platform whose cost umwayi cannot watch (the cap is only the reservation) and whose declared or
    worst-case reading is above the cap. Nothing is reserved."""
    return (f"Refused agent {agent}: the cap of {cap_uu} UU is below the {units.uu(reading.micros)} UU that umwayi "
            f"counts for a {platform} run ({reading.tag}), and umwayi cannot watch its cost while it runs")


# Platforms the supervisor's cap pre-check may refuse (muse try 5, repair of step 12). Only kiro and muse: for
# them a platform and a cap decide what `agent run` (W9.R15.5) would refuse. Claude Code is read while it runs, so
# its cap always covers one run here. OpenCode is left out: its start depends on the agent's provider, model and
# route and on the owner's public mark, which the pre-check (platform and cap only) cannot evaluate the way
# `agent run` does at start time. For such a case the supervisor starts the helper as before step 12 and
# `agent run` judges it when it starts.
CAP_PLATFORMS = ("kiro", "muse")


def cap_doomed_reading(u: units.Units, platform: str, need_micros: int):
    """What umwayi counts for one run of this platform, when the cap cannot cover it, else None. The supervisor's
    narrow pre-check (step 12): it refuses only what it knows `agent run` would surely refuse. It calls
    `units.reading` with the same arguments `agent run` uses (report None, started True, the reservation), but only
    for platforms in `CAP_PLATFORMS`; every other platform returns None. Pure: reads nothing, writes nothing.
    `need_micros` is the reservation for the run (`units.limit_micros(cap)` in the supervisor, the same value as
    `budget.fit(...).need` in `agent run`)."""
    if platform not in CAP_PLATFORMS:
        return None
    reading = units.reading(u, platform, None, True, need_micros)
    return reading if reading.micros > need_micros else None


ROLE_ENV = "UMWAYI_RUN_ROLE"  # G-0706d (E37-24): a caller that starts `agent run` for the panel names the role here; `agents.py` writes it on the reserve entry
_ROLE_MARK = re.compile(r"; role ([a-z]{3,16})(?=;|$)")


def role_mark(role) -> str:
    """G-0706d (E37-24): `; role WORD` for the Checked line of a reserve entry, or "" when the word is not 3 to 16 lowercase letters."""
    return f"; role {role}" if isinstance(role, str) and re.fullmatch(r"[a-z]{3,16}", role) else ""


def role_of(checked) -> str:
    """G-0706d: the role word of a reserve entry's Checked line, or "" when it has none."""
    m = _ROLE_MARK.search(str(checked or ""))
    return m.group(1) if m else ""


def reserve_text(run: str, agent: str, platform: str, micros: int, provider: str | None = None, model: str | None = None) -> str:
    """The reserve row. G-0561: `provider` and `model` of the agent row are written when they have the fixed shapes (anything else is left out)."""
    text = f"Reserved run {run} for agent {agent} ({platform}): {micros} micros ({units.uu(micros)} UU)"
    if provider and re.fullmatch(_WORD, provider):
        text += f" on provider {provider}"
    if model and re.fullmatch(_MODEL, model):
        text += f" model {model}"
    return text


def settle_text(run: str, agent: str, platform: str, reserved: int, reading: units.Reading, report: dict | None) -> str:
    report = report or {}
    models = ", ".join(report.get("models") or []) or "none"
    by_type = report.get("by_type") or {}
    tok = ", ".join(f"{t} {by_type.get(t, 0)}" for t in units.TOKEN_TYPES)
    return (f"Settled run {run} for agent {agent} ({platform}): {reading.tag} {reading.micros} micros "
            f"({units.uu(reading.micros)} UU); models {models}; tokens {tok}; requests {report.get('requests', 0)}; "
            f"released {max(0, reserved - reading.micros)} micros")


def settle_note(run: str, reserved: int, reading: units.Reading) -> str:
    """G-0680f: one readable line for the three figures of a run: what was reserved, what was measured, what was given back (a partial capture
    releases the rest, the way a card hold does). Only this run: the goal budget drops by the measured figure, never by the reservation."""
    text = (f"Budget: run {run} reserved {units.uu(reserved)} UU, {reading.tag} {units.uu(reading.micros)} UU ({reading.micros} micros), "
            f"released {units.uu(max(0, reserved - reading.micros))} UU ({max(0, reserved - reading.micros)} micros).")
    raw = raw_reading(getattr(reading, "why", ""))
    if raw is not None:  # Q-1452 (G-0400 ask 3): the cut figure always shows the raw reading beside it
        text += f" Fast failure cut: raw {units.uu(raw)} UU ({raw} micros) to {units.uu(reading.micros)} UU, tagged {reading.tag}."
    return text


_RAW = re.compile(r"raw reading ([0-9]{1,16}) micros")


def raw_reading(why) -> int | None:
    """Q-1452: the micros of the reading before the fast failure cut (`units.fast_failure` writes `raw reading N micros` into its why), or None."""
    m = _RAW.search(str(why or ""))
    return int(m.group(1)) if m else None


def fast_failure_cuts(entries, before=frozenset()) -> list:
    """Q-1452: `(run, tag, raw micros, cut micros)` of each settle in `entries` (logbook entries, oldest first) that the fast failure cut lowered, whose
    run is not in `before`. The settle entry holds the tag and the cut figure in its Added line and the raw figure in its Checked line, so the raw
    reading and the unknown tag are kept beside the cut in one entry. Reads only."""
    out = []
    for e in entries:
        if e.source != SOURCE:
            continue
        m = _SETTLE.match(e.added)
        raw = raw_reading(e.checked) if m else None
        if m and raw is not None and m.group(1) not in before:
            out.append((m.group(1), m.group(4), raw, int(m.group(5))))
    return out


# Q-1450 (G-0400 ask 1): the runs of a slice with their task, from the loop's own end lines, and the top of them by UU.
_ATTEMPT = re.compile(r"Loop: goal (G-[A-Za-z0-9]{3,12}) task (T-[0-9]{1,3}) run ended after ([0-9]{1,6}) s: (.{1,80}?)\.(?: Spent [0-9]{1,7} UU: (.*))?$")
_FIX_TRY = re.compile(r"Loop: fix try ([0-9]) of goal (G-[A-Za-z0-9]{3,12}) task (T-[0-9]{1,3}) ended after ([0-9]{1,6}) s\.(?: Spent [0-9]{1,7} UU: (.*))?$")
_RUN_UU = re.compile(r"([a-z]{3,12}) ([0-9a-f]{16}) ([0-9]{1,7}) UU(?: \((?:declared|unknown)\))?(?: in ([0-9]{1,6}) s)?")  # G-0715i: the run's own seconds, when the line has them
_TAIL = re.compile(r"\s*\(loop [a-z]{2,8}-[0-9]{1,2}\)(?: \[UU slice .*)?$|\s*\[UU slice .*$")


def run_rows(line) -> list:
    """The runs of one loop end line (`Loop: goal G task T run ended after S s: STATE. Spent N UU: builder RUN 5 UU, ...` or the fix try line):
    dicts with task, run, role, seconds (the run's own when the line has them, else those of the whole attempt), uu and cause. A line of another shape gives none. Pure."""
    text = _TAIL.sub("", str(line)).strip()
    i = text.find("Loop: ")
    if i < 0:
        return []
    text = text[i:]
    m = _ATTEMPT.match(text)
    if m:
        goal, task, secs, cause, spent = m.group(1), m.group(2), int(m.group(3)), m.group(4), m.group(5)
    else:
        m = _FIX_TRY.match(text)
        if not m:
            return []
        goal, task, secs, spent, cause = m.group(2), m.group(3), int(m.group(4)), m.group(5), f"fix try {m.group(1)}"
    return [{"task": f"{goal} {task}", "run": run, "role": role, "seconds": int(own) if own else secs, "uu": int(uu), "cause": cause}
            for role, run, uu, own in _RUN_UU.findall(spent or "")]  # G-0715i (E41-35): a run with its own seconds keeps them, not the whole attempt's


def top_costs(rows, n: int = 3) -> list:
    """The `n` runs with the most UU, the largest first (ties: the earlier one first)."""
    return sorted(rows, key=lambda r: -r["uu"])[:n]


def _one_try_rows(rows, led) -> list:
    """G-0713d (E39-40): one row for one try. The loop's own run id and the agent's run id of one try were two rows with the same task, role, seconds and
    cause and UU; the row whose run the ledger knows stays, so the same try is never counted twice. The order of the rows stays."""
    kept, seen = [], {}
    for r in rows:
        key = (r["task"], r["role"], r["seconds"], r["cause"], r["uu"])
        if key in seen:
            i = seen[key]
            if led is not None and r["run"] in led.reserves and kept[i]["run"] not in led.reserves:
                kept[i] = r
            continue
        seen[key] = len(kept)
        kept.append(r)
    return kept


def top_line(rows, led=None, n: int = 3, before=None) -> str:
    """`Top 3 cost (settled, measured first, then declared): G T run RUN role agent UU measured|declared, settled in S s (cause); ... Reserve rows apart (...)`, or "" when no run was counted.
    G-0713d (E39-40, e2e39: three 600 UU rows that were reserves of runs not settled, two of them one try): only a settled run is ranked, by its settled
    UU; a run that is not settled is a held reserve, not a cost, and is counted apart; one try is one row. The agent comes from the ledger's reserve.
    G-0715k (E41-48, e2e41: three flat `declared 100 UU` rows ranked above the one measured run of 31 UU, and `1 run(s)` apart against `4 not settled`):
    measured runs rank first, declared runs second, any other tag last, each by its UU; every row says which figure it is. With `before` (the run ids that were
    in the ledger before this slice) the rows apart are the ledger's own reserves that are not settled, the same set as the `not settled` count of the spend line."""
    rows = _one_try_rows(rows, led)
    if not rows:
        return ""
    settled = [r for r in rows if led is not None and r["run"] in led.settles]
    order = {"measured": 0, "declared": 1}
    ranked = sorted(({**r, "uu": units.uu(led.settles[r["run"]].micros), "tag": led.settles[r["run"]].tag} for r in settled),
                    key=lambda r: (order.get(r["tag"], 2), -r["uu"]))[:n]
    if led is not None and before is not None:
        held = [r for run, r in led.reserves.items() if run not in before and run not in led.settles]
        apart_n, apart_uu = len(held), sum(units.uu(r.micros) for r in held)
    else:
        apart = [r for r in rows if r not in settled]
        apart_n, apart_uu = len(apart), sum(r["uu"] for r in apart)

    def one(r):
        res = led.reserves.get(r["run"]) if led is not None else None
        word = r["tag"] if r["tag"] in order else "unknown"
        return f"{r['task']} run {r['run']} {r['role']} {res.agent if res else 'agent not in the ledger'} {r['uu']} UU {word}, settled in {r['seconds']} s ({r['cause']})"
    text = f"Top {len(ranked)} cost (settled, measured first, then declared): " + "; ".join(one(r) for r in ranked) + "." if ranked else "Top cost: no run of this slice is settled yet."
    if apart_n:
        text += f" Reserve rows apart (not settled, a held reserve and not a cost): {apart_n} run(s), {apart_uu} UU reserved."
    return text


RUN_TABLE_MAX = 40


def run_table(rows, led=None, n: int = RUN_TABLE_MAX) -> list:
    """G-0714e (Q-1613, guide G-0405 and G-0406): one line for each run of the slice, from the loop end lines (`run_rows`) and the ledger:
    `Run G T run RUN role agent S s: declared D UU, measured M UU.` The settle tag decides the words: `declared` fills the declared figure, `measured`
    the measured one; a run that is `unknown` or not settled says `measured unknown` and never prints the worst case as a cost. One try is one row
    (`_one_try_rows`). Empty when no run was counted. Pure; reads only the ledger it is given."""
    out, rows = [], _one_try_rows(rows, led)
    for r in rows[:n]:
        res = led.reserves.get(r["run"]) if led is not None else None
        st = led.settles.get(r["run"]) if led is not None else None
        declared, measured = "none", "unknown"
        if st is not None and st.tag == "declared":
            declared = f"{units.uu(st.micros)} UU"
        elif st is not None and st.tag == "measured":
            measured = f"{units.uu(st.micros)} UU"
        elif st is None:
            measured = "unknown (not settled)"
        out.append(f"Run {r['task']} run {r['run']} {r['role']} {res.agent if res else 'agent not in the ledger'} {r['seconds']} s: "
                   f"declared {declared}, measured {measured}.")
    if len(rows) > n:
        out.append(f"Run table: {len(rows) - n} more run(s) not listed.")
    return out


def new_settle_notes(led: Ledger, before) -> list:
    """G-0681f: `settle_note` for each run that the ledger reserved after `before` (a set of run ids) and has settled, oldest first."""
    out = []
    roles = _roles_of_runs()
    for run, r in led.reserves.items():
        s = led.settles.get(run)
        if run not in before and s is not None:
            note = settle_note(run, r.micros, units.Reading(s.tag, s.micros, ""))
            # G-0702f (E36-07): four notes with the same figures did not say what ran. Role and agent now follow the figures, and the line says
            # why the reserve is larger than the figure (the per run cap is reserved at the start, the unused part is given back).
            note += f" Role {roles.get(run) or r.role or 'not recorded'}, agent {r.agent}."
            if r.micros > s.micros:
                note += " The reserve is the per run cap; the unused part is released."
            out.append(note)
    return out


def _roles_of_runs() -> dict:
    """G-0702f: run id -> role, from the runs the loop counted in this process (`loopspend.note_run`). Empty when none. Never raises."""
    try:
        from umwayi import loopspend  # late: loopspend imports this module
        return {run: role for role, run, _uu in loopspend.runs_since(0)}
    except Exception:  # noqa: BLE001
        return {}


def settle_checked(u: units.Units, reading: units.Reading, report: dict | None) -> str:
    sha = u.sha256 if u.present else "none (no units.yaml)"
    if report is None:
        got = "no telemetry receiver for this platform"
    else:
        refused = report.get("refused") or {}
        got = (f"reports accepted {report.get('accepted', 0)}, refused {sum(refused.values())}"
               + (" (" + ", ".join(f"{n} answered {c}" for c, n in sorted(refused.items())) + ")" if refused else ""))
    return f"units.yaml sha256 {sha}; reading: {reading.why}; {got}"


SETTLE_NOT_DONE = "No prompt, response or other telemetry content was kept or logged."


def entry(when: str, added: str, checked: str, not_done: str) -> logbook.Entry:
    return logbook.Entry(when, SOURCE, added, checked, not_done)


# ------------------------------------------------------------ status (B.8)


def _pct(part: int, whole: int) -> int:
    return (200 * part + whole) // (2 * whole) if whole else 0


def status(root: Path, day: str, today: str) -> tuple:
    """(code, lines) for `umwayi budget status`. Reads only: starts nothing and writes nothing."""
    try:
        u = units.load(root, today)
    except ConfigError as e:
        return 64, [str(e)]
    try:
        led = read_ledger(root)
    except UmwayiError as e:
        return 2, [str(e), "Nothing was started or written."]
    t = day_totals(led, day)
    lim = u.limits
    open_here = not limited(u)  # Muse try 6, step 19: the first line says the mode; each limit line is marked

    def line(label: str, used: int, reserved: int, limit_uu: int) -> str:
        left = max(0, units.limit_micros(limit_uu) - used - reserved)
        return (f"{label}: used {units.uu(used)} UU, reserved {units.uu(reserved)} UU, left "
                f"{left // units.MICROS_PER_UU} UU (limit {limit_uu} UU)"
                + (" (not enforced: open mode)" if open_here else ""))

    lines = [f"Budget for {day} (1 UU is one US cent of estimated list price; a subscription is not billed by it)"
             + (" OPEN MODE: umwayi's own counted limits are not enforced" if open_here else ""),
             line("per_day", t.used, t.reserved, lim["per_day"])]
    for name, (used, res) in sorted(t.by_agent.items()):
        lines.append(line(f"per_agent_per_day {name}", used, res, lim["per_agent_per_day"]))
    for name, (used, res) in sorted(t.by_platform.items()):
        lines.append(line(f"per_platform_per_day {name}", used, res, lim["per_platform_per_day"]))
    lines.append(f"per_run: {lim['per_run']} UU reserved for every start; unknown_worst_case: "
                 f"{lim['unknown_worst_case']} UU")
    if t.used:
        lines.append(f"Of used: measured {_pct(t.by_tag['measured'], t.used)}%, declared "
                     f"{_pct(t.by_tag['declared'], t.used)}%, unknown {_pct(t.by_tag['unknown'], t.used)}%")
    else:
        lines.append("Of used: nothing was used on this day")
    lost = [r for r in led.open_runs() if r.date == day]
    if lost:
        lines.append(f"{len(lost)} reservation(s) of this day have no settle and count in full; if no agent runs now, "
                     "run umwayi budget settle-lost --by NAME")
    lines += units.goal_lines(u)
    try:
        readings = credits.read(root)
        lines += credits.lines(u, readings, today)
    except ConfigError as e:
        readings = None
        lines.append(f"{e}. The reading is ignored.")
    if "bedrock" in u.providers:  # G-0551: the 5 percent stop of the Bedrock route
        lines += bedrockgate.line(readings, led, today, harness_names(root)) or [bedrockgate.NO_READING]
        lines += bedrockrates.lines(u.models)  # Q-1341: one line for each rate more than 10 percent from the AWS list price
    if pending_change(u, led) is not None:
        lines.append("units.yaml changed since the last logged change; the change is logged before the next start")
    if not u.present:
        lines.append("There is no units.yaml: every reading is unknown and the limits are the placeholders.")
        lines.append("To set real numbers, write a units.yaml in the root. The format is in docs/budget-governor.md, under units.yaml.")
    lines.append("Nothing was started or written.")
    return 0, lines


# ------------------------------------------------------------ calibrate (B.5, B-Q3)


def per_run_proposal_uu(runs: list) -> int:
    """1.5 times the 95th percentile (nearest rank) of the micros of one measured run, rounded up to a whole UU: the
    per_run that `calibrate` proposes (B.5), shared with the goal budget proposal (W54). `runs` holds one run or more."""
    ordered = sorted(runs)
    p95 = ordered[-(-95 * len(ordered) // 100) - 1]
    return -(-(3 * p95) // (2 * units.MICROS_PER_UU))


def calibrate(root: Path, today: str) -> tuple:
    """(code, lines) for `umwayi budget calibrate`. Only proposes; the owner edits units.yaml (B-Q3)."""
    try:
        u = units.load(root, today)
    except ConfigError as e:
        return 64, [str(e)]
    try:
        led = read_ledger(root)
    except UmwayiError as e:
        return 2, [str(e), "Nothing was changed."]
    runs, days = [], {}
    for run, s in led.settles.items():
        if s.tag != units.MEASURED:
            continue
        runs.append(s.micros)
        d = led.reserves[run].date
        days[d] = days.get(d, 0) + s.micros
    if len(runs) < MIN_RUNS or len(days) < MIN_DAYS:
        return 0, [f"Not enough data: {len(runs)} measured run(s) over {len(days)} day(s). Calibration needs at least "
                   f"{MIN_RUNS} measured runs over at least {MIN_DAYS} days ({max(0, MIN_RUNS - len(runs))} more "
                   f"run(s), {max(0, MIN_DAYS - len(days))} more day(s)). Nothing was changed."]
    runs.sort()
    k = -(-95 * len(runs) // 100)  # nearest rank
    p95 = runs[k - 1]
    totals = sorted(days.values())
    m = len(totals)
    twice_median = 2 * totals[m // 2] if m % 2 else totals[m // 2 - 1] + totals[m // 2]
    median = f"{twice_median // 2}" + (".5" if twice_median % 2 else "")
    per_run = per_run_proposal_uu(runs)
    per_day = -(-twice_median // units.MICROS_PER_UU)
    return 0, [
        f"Data: {len(runs)} measured run(s) over {len(days)} day(s) (the newest {max(days)}, the oldest {min(days)}).",
        f"95th percentile of one measured run (nearest rank {k} of {len(runs)}): {p95} micros ({units.uu(p95)} UU).",
        f"Median measured day: {median} micros (of {m} day totals).",
        f"Proposed limits.per_run: {per_run} UU (1.5 times the 95th percentile, rounded up; now {u.limits['per_run']} UU).",
        f"Proposed limits.per_day: {per_day} UU (2 times the median day, rounded up; now {u.limits['per_day']} UU).",
        "Nothing was changed. To apply, edit units.yaml yourself; the change is logged before it is first used.",
    ]


# ------------------------------------------------------------ settle-lost (B-Q4)


def settle_lost(root: Path, when: str, by: str) -> tuple:
    """(code, lines): settle every reservation without a settle, as unknown at the worst case (never zero)."""
    if not isinstance(by, str) or not by.strip() or len(by) > logbook.MAX_BY or not by.isprintable():
        raise UsageError(f"budget: --by must be a name of 1 to {logbook.MAX_BY} printable characters")
    by = by.strip()
    u = units.load(root, when)
    try:
        with runlock.held(root):
            led = read_ledger(root)
            lost = led.open_runs()
            if not lost:
                return 0, ["No reservation is without a settle. Nothing was written."]
            worst = units.limit_micros(u.limits["unknown_worst_case"])
            reading = units.Reading(units.UNKNOWN, worst, f"the run ended without a settle (umwayi was stopped by "
                                    f"SIGKILL or a crash); settled by {by} with umwayi budget settle-lost")
            lines = []
            for r in lost:
                try:
                    logbook.append(root, entry(when, settle_text(r.run, r.agent, r.platform, r.micros, reading, None),
                                               settle_checked(u, reading, None), SETTLE_NOT_DONE))
                except UmwayiError as e:
                    return 2, lines + [f"The logbook could not be written ({str(e).rstrip('. ')}). Run {r.run} "
                                       "still counts in full."]
                lines.append(f"Settled lost run {r.run} of agent {r.agent} ({r.date}): unknown {units.uu(worst)} UU.")
            return 0, lines + [f"{len(lost)} lost reservation(s) settled."]
    except runlock.RunLockBusy:
        return 3, ["Ask me first", "Reason: an agent or another umwayi run holds the run lock, so a reservation may "
                   "still be in use. Nothing was written."]
    except runlock.RunLockUnavailable as e:
        return 2, [f"The run lock could not be taken ({runlock.unavailable_reason(e)}). Nothing was written."]


LINE_BOOT_RELEASED = ("Boot: {n} open reservation(s) of a run that is dead ({uu} UU held at the per run cap) were settled as unknown at "
                      "the worst case ({after} UU), so the day starts at what those runs can have cost, not at what they held. Proof: no run holds the run lock.")
LINE_BOOT_KEPT = "Boot: {n} open reservation(s) ({uu} UU) stay: a run holds the run lock, so they may still be in use."


def release_dead_reserves(root: Path, when: str, by: str = "boot") -> str | None:
    """G-0716p (E42-19, e2e42 lines 229-230: the day started at 21085 UU, of which 6000 UU were ten open reservations of the run that was
    stopped, and ended over its day line). The proof that the run is dead is the one `settle_lost` already takes: the EXCLUSIVE run lock is
    free (every helper and job holds it while it runs, and the operating system frees it when its process dies). Each open reservation is then
    settled as unknown at `limits.unknown_worst_case`, never zero. One line, or None when nothing was open or the ledger cannot be read.
    A busy lock keeps the reservations and says so."""
    try:
        led = read_ledger(root)
        lost = led.open_runs()
        if not lost:
            return None
        held = sum(r.micros for r in lost)
        code, lines = settle_lost(root, when, by)
    except (UmwayiError, OSError, ValueError):
        return None
    if code == 3:
        return LINE_BOOT_KEPT.format(n=len(lost), uu=units.uu(held))
    if code != 0:
        return None
    worst = units.limit_micros(units.load(root, when).limits["unknown_worst_case"])
    return LINE_BOOT_RELEASED.format(n=len(lost), uu=units.uu(held), after=units.uu(worst * len(lost)))
