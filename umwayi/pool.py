"""Keeps a floor of usable agents per role in a project's pool file, adding copies of template agents when a role is short and dropping them when load falls.

G-0715l (owner, 2026-12-27): the elastic agent pool. Each role keeps a floor of DRAWABLE agents per project (default 6; a judge counts by
voice: helper plus model). When the drawable holders of a role fall below the floor and the role has demand, the supervisor spins up agents
from helpers that are usable now, primes them, and discards them when the load falls or when the usage of a limited helper is restored.

State is `.umwayi/pool.json` (runtime, mode 0600). `agents.yaml` is the owner's file and is never written: a pool agent is a copy of a
template row of that file under a new name, added by `agents.load` (the one seam, `pool.agents`). No pool file, or `UMWAYI_POOL=0`: load
returns the file's agents unchanged.

Rules, each taken from a system that already solves the same problem (docs/research-g0715l.md):
  floor plus demand      GitHub Actions Runner Controller: target = minRunners + jobs waiting.
  rate limits            Slurm ResumeRate and SuspendRate: at most PER_SLICE spin ups and one discard per slice.
  idle window            Kubernetes HPA stabilisation window and Celery keepalive: a pool agent goes only after IDLE slices with no demand.
  drain                  Nomad drain: an agent whose session is in use, or that a task names, is marked draining and removed when free.
  core and max           Java ThreadPoolExecutor: the file's agents are the core, the pool agents the extra, up to a ceiling.
No usage limit, swap or unit is decided here. A limit only lowers the drawable count (`roleseats.draw_gone`); the next pass reads that.
The eligible list of a role is taken through the argument `eligible`, so the pool works with `roleseats.eligible` as it is and with the
judge roster of G-0715j."""
from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import re
import time
from pathlib import Path

from umwayi import fsutil, roleseats
from umwayi.errors import UmwayiError

FILE = ".umwayi/pool.json"
ROLES = ("builder", "tester", "guide", "judge")
ENV, ENV_SIZE, ENV_IDLE, ENV_MAX, ENV_PER_SLICE = "UMWAYI_POOL", "UMWAYI_POOL_SIZE", "UMWAYI_POOL_IDLE", "UMWAYI_POOL_MAX", "UMWAYI_POOL_PER_SLICE"
SIZE, IDLE, CEILING, PER_SLICE, DOWN_PER_SLICE = 6, 3, 12, 2, 1
MAX_ROWS = 64
MAX_BORN = 512
PRIME_TRIES = 2
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
OPEN_STATES = ("queued", "running", "in review", "needs owner")  # goal task states in which a task still names its agents

LINE_ROLE = "Pool: %s %d drawable (%d base, %d spun up%s)"
LINE_LEARN = "Pool: %s %d of %d drawable, %d learner%s (%s)"  # Q-1932: learners are spun up agents that cannot vote yet
LINE_UP = "Pool: spun up %s (helper %s, %s, role %s)"
LINE_DOWN = "Pool: discarded %s (helper %s %s)"
LINE_DRAIN = "Pool: draining %s (helper %s, its session is in use or a task names it, removed when free)"
LINE_MET = "Pool: floor met for all roles"
LINE_SHORT = "Pool: floor not met for %s: %d of %d drawable, %s"
LINE_END = "Pool: spun up %d, discarded %d, UU spent %d"  # G-0716n (guide G-0409 note 3): said in the slice end line every slice, 0 when the pool did nothing
LINE_FAULT = "Pool: this pass was skipped (fault %s). The agents are as they were."


def _env(environ):
    return os.environ if environ is None else environ


def enabled(environ=None) -> bool:
    return str(_env(environ).get(ENV, "")).strip() != "0"


def _int(environ, name, default, low, high) -> int:
    try:
        v = int(str(_env(environ).get(name, "")).strip())
    except ValueError:
        return default
    return min(high, max(low, v))


def size(role, environ=None) -> int:
    """The floor of drawable holders of `role`: `UMWAYI_POOL_SIZE` with the role as a suffix, else `UMWAYI_POOL_SIZE`, else 6 (1 to 12)."""
    base = _int(environ, ENV_SIZE, SIZE, 1, CEILING)
    return _int(environ, ENV_SIZE + "_" + role.upper(), base, 1, CEILING)


def ceiling(environ=None) -> int:
    return _int(environ, ENV_MAX, CEILING, 0, CEILING)


def idle_slices(environ=None) -> int:
    return _int(environ, ENV_IDLE, IDLE, 1, 100)


def per_slice(environ=None) -> int:
    return _int(environ, ENV_PER_SLICE, PER_SLICE, 0, PER_SLICE)


# ------------------------------------------------------------------ state

def read(root) -> dict:
    """{"agents": {NAME: row}, "seq": {role: n}, "slice": id, "ups": n, "downs": n}. Unreadable or wrong: without content. Never raises."""
    empty = {"agents": {}, "seq": {}, "slice": "", "ups": 0, "downs": 0, "born": []}
    try:
        data = json.loads(fsutil.read_regular(Path(root) / FILE, 256 * 1024).decode("utf-8"))
        rows = {n: r for n, r in (data.get("agents") or {}).items()
                if isinstance(n, str) and _NAME.match(n) and isinstance(r, dict) and isinstance(r.get("template"), str)}
        seq = {k: v for k, v in (data.get("seq") or {}).items() if k in ROLES and isinstance(v, int) and not isinstance(v, bool)}
        sl = data.get("slice") if isinstance(data.get("slice"), str) else ""
        ints = [data.get(k) if isinstance(data.get(k), int) and not isinstance(data.get(k), bool) else 0 for k in ("ups", "downs")]
        born = sorted({n for n in (data.get("born") or []) if isinstance(n, str) and _NAME.match(n)})[-MAX_BORN:]  # G-0716n: every name ever spun up, so the UU of a discarded agent is still counted
        return {"agents": dict(sorted(rows.items())[:MAX_ROWS]), "seq": seq, "slice": sl, "ups": ints[0], "downs": ints[1], "born": born}
    except (OSError, UmwayiError, ValueError, AttributeError, TypeError):
        return empty


def write(root, state) -> bool:
    try:
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps({**state, "agents": dict(sorted(state["agents"].items())[:MAX_ROWS]), "born": sorted(state.get("born") or [])[-MAX_BORN:]}, sort_keys=True) + "\n"
        fsutil.atomic_write(path, body.encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError, KeyError):
        return False


# ------------------------------------------------------------------ the seam

def _clone(template, name, model=None):
    kw = {"name": name, "line": 0, "aliases": ()}
    if model:
        kw.update(model=model, models=())
    return dataclasses.replace(template, **kw)


def agents(root, file_agents, environ=None) -> list:
    """The pool agents to add after the agents of the file: one copy of the template row per row of `.umwayi/pool.json`. Nothing when the
    pool is off, the file is missing or a row names a template that is gone. Never raises: a fault gives none (load stays as it was)."""
    try:
        if not enabled(environ):
            return []
        rows = read(root)["agents"]
        if not rows:
            return []
        by_name = {a.name: a for a in file_agents}
        out = []
        for name, r in rows.items():
            t = by_name.get(r["template"])
            if t is not None and name not in by_name:
                out.append(_clone(t, name, r.get("model") if isinstance(r.get("model"), str) else None))
        return out
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ counting

def voice(a) -> tuple:
    return (a.platform, getattr(a, "provider", None), a.model)


def _fits(a, role) -> bool:
    return roleseats.fits(a, "guide" if role == "judge" else role)  # a judge is a reader: the same test as a guide (G-0715j widens it)


def have(role, names, by_name) -> int:
    """Drawable holders of `role`: names, or voices (helper plus model) for the judge."""
    got = [by_name[n] for n in names if n in by_name]
    return len({voice(a) for a in got}) if role == "judge" else len({a.name for a in got})


def rule_yes(root, name) -> bool:
    """Q-1932: True when the rules already say Yes to `agent_run` of `name` (read only; no log entry, no rule written). Closed: any fault is False.
    N41: the reading is `roleseats.rule_state`, the same one `roleseats.rule_open` uses (which fails open instead)."""
    return roleseats.rule_state(root, name) is True


def learner_names(root, rows=None, ruled=None) -> set:
    """Q-1932 (e2e56; etcd learner: it can neither vote nor count as quorum): the spun up agents of `.umwayi/pool.json` that are not voters yet.
    A spun up agent votes once its warm up passed (`primed`) AND the rules hold a Yes for `agent_run` of its name (`rule_yes`; `ruled(root, name)`
    replaces it in tests). Never raises: a fault in the pool file gives none."""
    try:
        rows = read(root)["agents"] if rows is None else rows
        if ruled is None:  # Q-1950: one read of the rules and the agents file for the whole roster, not one per agent
            yes = roleseats.rules_yes(root, [n for n, r in rows.items() if r.get("primed") is True])
            return {n for n in rows if n not in yes}
        return {n for n, r in rows.items() if not (r.get("primed") is True and ruled(root, n))}
    except Exception:  # noqa: BLE001
        return set()


def default_eligible(root, role) -> list:
    """`roleseats.eligible`; a judge with an empty answer takes the guide and tester lists (the readers), until the judge roster is built."""
    got = list(roleseats.eligible(root, role))
    if role == "judge" and not got:
        got = list(dict.fromkeys(list(roleseats.eligible(root, "guide")) + list(roleseats.eligible(root, "tester"))))
    return got


def lock_free(root, name) -> bool:
    """True when no run holds the helper session lock of `name` (`.umwayi/sessions/NAME.lock`, flock). A missing lock is free."""
    try:
        fd = os.open(str(Path(root) / ".umwayi" / "sessions" / (name + ".lock")), os.O_RDWR)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def named_in_flight(root, names) -> set:
    """The names of `names` that a goal or a task still in flight holds in its record (builder, tester, guide, judges). Reads only; never raises."""
    found: set = set()
    try:
        from umwayi import goalstate as gs
        for goal in gs.list_goals(root):
            if not names - found:
                break
            g = gs.read_goal(root, goal)
            if g.get("stopped"):
                continue
            texts = [json.dumps(g)]
            for task in gs.list_tasks(root, goal):
                t = gs.read_task(root, goal, task)
                if t.get("state") in OPEN_STATES:
                    texts.append(json.dumps(t))
            blob = "\n".join(texts)
            found |= {n for n in names if '"' + n + '"' in blob}
    except Exception:  # noqa: BLE001
        pass
    return found


def forget(root, name) -> None:
    """Delete umwayi's own records of a discarded pool agent: four files named after it under `.umwayi/sessions`. The helper's CLI store and its
    logins, agents.yaml, worktrees, branches, the logbook and every other agent's files stay (tests/test_g0716n_review_notes.py)."""
    if not isinstance(name, str) or not _NAME.match(name):  # G-0716n (guide G-0409 note 5): a pool name only; a path piece never reaches the delete
        return
    d = Path(root) / ".umwayi" / "sessions"
    for tail in (".json", ".stale", ".lock", ".ledger.json"):
        try:
            (d / (name + tail)).unlink()
        except OSError:
            pass


def spent_uu(root, led, before=frozenset()) -> int:
    """G-0716n (guide G-0409 note 3): the UU that the runs of pool agents cost in this slice, measured from the settled rows of the ledger `led`
    (`budget.Ledger`) that are not in `before` (the run ids that existed before the slice). A pool agent is a name in the pool file, now or ever
    (`born`). 0 when there is none or the file cannot be read. Rounded up, as every UU figure. Never raises."""
    try:
        from umwayi import units
        st = read(root)
        names = set(st["agents"]) | set(st.get("born") or [])
        if not names:
            return 0
        micros = sum(x.micros for run, x in led.settles.items() if run not in before and x.agent in names)
        return units.uu(micros)
    except Exception:  # noqa: BLE001
        return 0


def prime(root, names, out=print) -> set:
    """Prime the new agents through the existing orientation path (`orient.on_main_goal`: one turn each, the helper's own session). Returns the
    names that answered or that hold no session (they get the short text at every start)."""
    from umwayi import agents as _agents, orient
    loaded = _agents.load(Path(root))
    found = [_agents.find(loaded, n) for n in names]
    words = orient.on_main_goal(root, out=out, helpers=found)
    return {h.name for h, w in zip(found, words) if w in ("ran", "none")}


# ------------------------------------------------------------------ the pass

def _name_for(template, role, seq, taken) -> str:
    n = seq.get(role, 0)
    while True:
        n += 1
        tail = "-%s%d" % (role, n)
        name = template.name[: 32 - len(tail)].rstrip("-") + tail
        if name not in taken:
            seq[role] = n
            return name


def _variants(t, role) -> list:
    """The (model or None) forms a template can take: itself, and for a judge each other model it lists (another voice)."""
    out = [None]
    if role == "judge":
        out += [m for m in (getattr(t, "models", ()) or ()) if isinstance(m, str) and m != t.model]
    return out


def scale(root, slice_id, demand, eligible=None, named=None, free=None, primer=None, loaded=None, environ=None, out=print, now=None, ruled=None) -> dict:
    """One pool pass. `demand` is {role: True when the role has work waiting}. `eligible(root, role)` lists the drawable names of a role
    (default `default_eligible`); `named(root, names)` the names a task holds; `free(root, name)` is the session lock test; `primer(root,
    names, out)` primes new agents. Prints the fixed lines. Idempotent inside one slice (`slice_id`). Returns {"up": [...], "down": [...]}.
    Never raises: a fault is one line."""
    done = {"up": [], "down": []}
    try:
        _pass(root, slice_id, demand, eligible or default_eligible, named or named_in_flight, free or lock_free, primer or prime,
              loaded, environ, out, time.time() if now is None else now, done, ruled)
    except Exception as e:  # noqa: BLE001
        out(LINE_FAULT % (type(e).__name__ if re.fullmatch(r"[A-Za-z]{1,40}", type(e).__name__) else "other"))
    return done


def _pass(root, slice_id, demand, eligible, named, free, primer, loaded, environ, out, now, done, ruled=None) -> None:
    from umwayi import agents as _agents
    st = read(root)
    rows = st["agents"]
    file_agents = list(loaded) if loaded is not None else _agents.load_file(Path(root))
    base = {a.name: a for a in file_agents}
    for n in [n for n, r in rows.items() if r["template"] not in base or n in base]:  # a template that left the file: its copy goes
        rows.pop(n)
    fresh = st["slice"] != slice_id
    if fresh:
        st["slice"], st["ups"], st["downs"] = slice_id, 0, 0
    by_name = dict(base)
    by_name.update({a.name: a for a in agents(root, file_agents, environ)})
    sizes = {r: size(r, environ) for r in ROLES}
    drawable = {r: [n for n in eligible(root, r) if n in by_name] for r in ROLES}

    def pool_names(role):
        return [n for n in drawable[role] if n in rows]

    def base_have(role):
        return have(role, [n for n in drawable[role] if n not in rows], by_name)

    # 1. the idle count and the prime retry (once per slice)
    for n, r in rows.items():
        roles = [x for x in r.get("roles", ()) if x in ROLES]
        if fresh:
            r["idle_slices"] = 0 if any(demand.get(x) for x in roles) else int(r.get("idle_slices", 0)) + 1
        if not r.get("primed") and fresh and r.get("born_slice") != slice_id:
            r["tries"] = int(r.get("tries", 0)) + 1
            try:
                r["primed"] = n in primer(root, [n], out)
            except Exception:  # noqa: BLE001
                r["primed"] = False

    # 2. discard: one per slice, never a name born in this slice
    left_down = DOWN_PER_SLICE - st["downs"]
    cands = []
    for n, r in rows.items():
        roles = [x for x in r.get("roles", ()) if x in ROLES]
        if r.get("born_slice") == slice_id or not roles:
            continue
        if not r.get("primed") and int(r.get("tries", 0)) >= PRIME_TRIES:
            why = "priming failed"
        elif all(base_have(x) >= sizes[x] for x in roles):
            why = "limit restored"
        elif int(r.get("idle_slices", 0)) >= idle_slices(environ):
            why = "idle %d slices" % int(r["idle_slices"])
        else:
            continue
        helper = r.get("helper", "")
        crowd = sum(1 for a in by_name.values() if a.platform == helper and a.name in drawable.get("guide", []))  # the most seated helper goes first
        cands.append((-crowd, n, why))
    for _c, n, why in sorted(cands):
        if left_down <= 0:
            break
        r = rows[n]
        if free(root, n) and n not in named(root, {n}):
            rows.pop(n)
            forget(root, n)
            st["downs"] += 1
            left_down -= 1
            done["down"].append(n)
            for role in ROLES:
                drawable[role] = [x for x in drawable[role] if x != n]
            out(LINE_DOWN % (n, r.get("helper", "?"), why))
        elif not r.get("draining"):
            r["draining"] = True
            out(LINE_DRAIN % (n, r.get("helper", "?")))

    # 3. spin up: floor plus demand, at most PER_SLICE and the ceiling
    why_short = {}
    budget = min(per_slice(environ) - st["ups"], ceiling(environ) - len(rows), MAX_ROWS - len(rows))
    seq = st["seq"]
    clones = {}
    while budget > 0:
        gaps = {r: sizes[r] - have(r, drawable[r], by_name) for r in ROLES if demand.get(r) and r not in why_short}
        gaps = {r: g for r, g in gaps.items() if g > 0}
        if not gaps:
            break
        role = max(gaps, key=lambda r: (gaps[r], -ROLES.index(r)))
        held = [by_name[n] for n in drawable[role] if n in by_name]
        held_voices = {voice(a) for a in held}
        options = []  # (helper count, pool count, helper, order, template, model)
        for i, t in enumerate(a for a in file_agents if a.name in drawable[role] and a.name not in rows and _fits(a, role)):
            for model in _variants(t, role):
                v = (t.platform, getattr(t, "provider", None), model or t.model)
                if role == "judge" and v in held_voices:
                    continue  # a copy of a held voice adds no vote
                options.append((sum(1 for a in held if a.platform == t.platform), sum(1 for r in rows.values() if r.get("helper") == t.platform),
                                t.platform, i, t, model))
        if not options:
            why_short[role] = "no usable helper" if not [a for a in file_agents if a.name in drawable[role]] else "no helper has a voice left to add"
            continue
        _h, _p, helper, _i, t, model = min(options, key=lambda o: o[:4])
        name = _name_for(t, role, seq, set(by_name) | set(rows))
        clone = _clone(t, name, model)
        fit_roles = [x for x in ROLES if _fits(clone, x)]
        rows[name] = {"template": t.name, "helper": helper, "roles": fit_roles, "born": int(now), "born_slice": slice_id, "idle_slices": 0,
                      "primed": False, "tries": 0, "why": "%s short: %d of %d" % (role, have(role, drawable[role], by_name), sizes[role])}
        if model:
            rows[name]["model"] = model
        by_name[name] = clone
        clones[name] = role
        for x in fit_roles:
            drawable[x].append(name)
        st["ups"] += 1
        st["born"] = sorted(set(st.get("born") or []) | {name})
        budget -= 1
        done["up"].append(name)
    write(root, st)
    if done["up"]:
        try:
            got = primer(root, done["up"], out)
        except Exception:  # noqa: BLE001
            got = set()
        for n in done["up"]:
            rows[n]["primed"] = n in got
            rows[n]["tries"] = 1
            out(LINE_UP % (n, rows[n]["helper"], "primed" if n in got else "not primed yet", clones[n]))
    write(root, st)

    # 4. the lines, every slice
    learn = learner_names(root, rows, ruled)  # Q-1932: a spun up agent that has not passed warm up and holds no Yes rule is a learner
    for role in ROLES:
        got_n = have(role, drawable[role], by_name)
        spun = [n for n in drawable[role] if n in rows]
        wait = [n for n in spun if n in learn]
        if wait:
            vote_n = have(role, [n for n in drawable[role] if n not in learn], by_name)
            out(LINE_LEARN % (role, vote_n, len(drawable[role]), len(wait), "" if len(wait) == 1 else "s",
                              " ".join(wait)))
            continue
        out(LINE_ROLE % (role, got_n, base_have(role), len(spun), (": " + " ".join(spun)) if spun else ""))
    short = [r for r in ROLES if demand.get(r) and have(r, drawable[r], by_name) < sizes[r]]
    if not short:
        out(LINE_MET)
    for role in short:
        out(LINE_SHORT % (role, have(role, drawable[role], by_name), sizes[role], why_short.get(role) or (
            "ceiling reached" if len(rows) >= ceiling(environ) else "the per slice limit (%d) was used" % per_slice(environ))))


def votes_waiting(root) -> bool:
    """n56 (Q-1977, e2e59: `Pool: judge 0 drawable ... floor met for all roles` while 4 plans waited for judges): True when a judge vote is wanted now, that
    is a PLANNED goal whose plan waits for the panel, or a task in review whose pull request is open (`roleseats.standby_need`, the same reading the
    builder hold uses; it knows the open pull request through `goalpr.split_by_open_pr`). Reads the goal records only; a fault gives False."""
    try:
        return bool(roleseats.standby_need(root)[0])
    except Exception:  # noqa: BLE001
        return False


def slice_pass(root, queued, plans, out=print, environ=None, slice_id=None, votes=None, **seams) -> dict:
    """The driver's one call per slice: demand is the queued tasks (builder, tester) and those plus plans waiting (guide, judge). n56: the judge also has
    demand while a plan that is planned waits for the panel or a pull request waits for judge votes (`votes_waiting`; `votes` replaces the reading in a
    test), so the pool says `floor not met for judge` instead of `floor met` while the votes wait."""
    work, plan = bool(queued), bool(plans)
    wait = votes_waiting(root) if votes is None else bool(votes)
    demand = {"builder": work, "tester": work, "guide": work or plan, "judge": work or plan or wait}
    return scale(root, slice_id or str(int(time.time())), demand, environ=environ, out=out, **seams)
