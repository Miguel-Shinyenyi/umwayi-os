"""Draws which helper and agent takes each builder, tester, guide and judge seat, by who held that kind of seat longest ago and who is free.

G-0447 (owner, 2026-12-22: "include cursor grok and hermes, every helper that is on by default should be in use in all role
rotations"). The builder, tester and guide seats are drawn like the judge seats of G-0446: every eligible helper takes part and each
draw seats the one that held THAT KIND of seat longest ago (never seated first). Pure reads of the project's agent list and the
role record (`umwayi/rolerotation.py`); this module starts no program.

Who is eligible, by kind:
  builder  a helper that can write: a Muse or route CLI agent with `writes: true`, or any Claude Code or OpenCode agent.
           Hermes builds only, so it is in this pool and in no other.
  tester   a helper that can start as a reader (not `routeplatform.NO_READ_ONLY`: amp, hermes) and an agent that does not write.
  guide    the same as the tester.
Every pool also needs the helper's CLI switched on (`clienable`), no recorded failing probe (`probecount`), and the agent not at its
usage limit now (the `.umwayi/judges-at-limit.json` record of return times, G-0456). The rules that stay: no helper twice in a row in one seat
(`rolerotation.order`), a goal's guide, builder and tester are three different agents, and a swap happens only on a usage limit."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from umwayi import clienable, fsutil, headroom, limitwindows, probecount, rolerotation, routeplatform, routetable, scribe
from umwayi.errors import UmwayiError

KINDS = ("builder", "tester", "guide")
JUDGE = "judge"  # G-0715j (E41-12): a seat of its own: the judge pool is every agent that can start as a reader and does not write (the tester rule, Muse included)
HELPERS = ("claude-code", "muse", "opencode") + tuple(routeplatform.BUILT) + tuple(routeplatform.TRIAL)
LIMIT_FILE = ".umwayi/judges-at-limit.json"
HELPER_FILE = ".umwayi/helpers-at-limit.json"  # G-0448: the helpers (platform words) whose every free model is used up, and the day
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
TEXT_LOG = ".umwayi/limit-texts.log"  # G-0470: one raw limit text per agent per day, to audit a wrong parse
TEXT_LINE_MAX, TEXT_LOG_MAX = 300, 64 * 1024
NEVER = -1  # the tick of a helper that never held a seat of the kind: it sorts first


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _clock(day, now) -> float:
    """The time a read counts from: `now` when given, else the start of `day` plus a second (an old caller that names a day), else the real time."""
    if now is not None:
        return now
    if day:
        start = limitwindows.start_of_day(day)
        if start:
            return start + 1
    return time.time()


def read_until(root, rel, key, now=None) -> dict:
    """{name: return epoch} of a mark file, expired entries too. The old form (`day` and a list of names) reads as until the end of that day.
    N44 (R1, a legacy month end guess kept Copilot out two more days): a value that is the last second of a UTC month (`limitwindows.is_month_guess`)
    reads as ending at most `MAX_WAIT_S` after the file's own mtime (a fixed point, so the cap does not slide with each read; `now` is used only
    when the file cannot be stat'ed). A legacy guess is out one day after the file was last written, as a lease is stale one duration after its
    last renewal. Nothing is rewritten on read; a stated time of any other second, longer than a day or not, is read as it stands."""
    try:
        cap = int((Path(root) / rel).stat().st_mtime) + limitwindows.MAX_WAIT_S
    except OSError:
        cap = int(time.time() if now is None else now) + limitwindows.MAX_WAIT_S
    try:
        data = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
        out = {}
        for n, t in (data.get("until") or {}).items():
            if isinstance(n, str) and _NAME.fullmatch(n) and isinstance(t, int) and not isinstance(t, bool) and t > 0:
                out[n] = min(t, cap) if limitwindows.is_month_guess(t) else t
        end = limitwindows.end_of_day(data.get("day")) if data.get("day") else 0
        for n in data.get(key, []) if end else []:
            if isinstance(n, str) and _NAME.fullmatch(n):
                out[n] = max(out.get(n, 0), end)
        return out
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _write_until(root, rel, marks, now) -> bool:
    try:
        keep = {n: t for n, t in marks.items() if t > now - limitwindows.RETAIN_S}  # an expired mark is kept a while: a limit right after it is a failed probe
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps({"until": dict(sorted(keep.items())[:64])}, sort_keys=True) + "\n"
        fsutil.atomic_write(path, body.encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def set_mark(root, rel, key, name, until=None, day=None, now=None, window=None) -> bool:
    """Mark `name` out until a time. `until` (epoch) wins; an old caller's `day` means the end of that day; a name that had a mark before
    (a probe that failed again) waits `limitwindows.PROBE_S`; any other waits `window` seconds (default one hour), at most `limitwindows.MAX_WAIT_S`:
    N42 (E57-11, Copilot sat out to the end of the month on a guess while its boot probe showed no limit): a time that nobody stated is probed daily."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return False
    t = time.time() if now is None else now
    marks = read_until(root, rel, key)
    if until is None:
        if day:
            until = limitwindows.end_of_day(day)
        elif name in marks:
            until = int(t) + limitwindows.PROBE_S
        else:
            until = int(t) + min(int(window or limitwindows.DEFAULT_S), limitwindows.MAX_WAIT_S)  # N42 (E57-11): a guessed return time is probed at least once a day
    marks[name] = max(int(until), marks.get(name, 0)) if marks.get(name, 0) > t else int(until)
    return _write_until(root, rel, marks, t)


def log_limit_text(root, name, text, now=None) -> bool:
    """G-0470: write the limit text an agent answered with, once per agent per UTC day, to `.umwayi/limit-texts.log` (mode 600, one line
    `DAY NAME TEXT`, at most 300 characters, scrubbed by `scribe.scrub_message`: keys, emails and paths gone). A second text of the
    same agent on the same day is not written. True when a line was written; never raises."""
    try:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(text, str) or not text.strip():
            return False
        t = time.time() if now is None else now
        day = time.strftime("%Y-%m-%d", time.gmtime(t))
        head = f"{day} {name} "
        path = Path(root) / TEXT_LOG
        if path.is_symlink() or path.parent.is_symlink():
            return False
        old = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        if len(old) > TEXT_LOG_MAX or any(line.startswith(head) for line in old.splitlines()):
            return False
        line = (head + scribe.scrub_message(text, limit=TEXT_LINE_MAX))[:TEXT_LINE_MAX]
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        try:
            if os.fstat(fd).st_mode & 0o077:  # G-0473: a file that exists with a wider mode is not trusted and not written (no chmod)
                return False
            os.write(fd, (line + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return True  # a new file gets mode 600 from the open above (the umask can only narrow it); no chmod outside the places that make a file
    except (OSError, ValueError, TypeError, UmwayiError):
        return False


def live(marks, now) -> set:
    return {n for n, t in marks.items() if t > now}


def helpers_out(root, day=None, now=None) -> set:
    """G-0448: the helpers (platform words) whose every free model is used up and that are not back yet."""
    t = _clock(day, now)
    return live(read_until(root, HELPER_FILE, "helpers", t), t)


def mark_helper(root, helper, day=None, until=None, now=None, window=None) -> bool:
    return isinstance(helper, str) and _NAME.fullmatch(helper) is not None and set_mark(root, HELPER_FILE, "helpers", helper, until, day, now, window)


def mark_out(root, name, day=None, until=None, now=None, window=None) -> bool:
    """The agent `name` is at its usage limit until `until` (the judge record; G-0456: a return time, not a day)."""
    return isinstance(name, str) and _NAME.fullmatch(name) is not None and set_mark(root, LIMIT_FILE, "names", name, until, day, now, window)


BODY_FILE = ".umwayi/builders-body-refused.json"  # G-0713e: {name: return epoch}; a builder the Bedrock proxy refused for the SIZE of its request (no usage limit)


def mark_body_refused(root, name, until=None, now=None) -> bool:
    """G-0713e (audit P1): the agent `name` is left out of the BUILDER draw until `until`. It is no usage limit: judges, guides and testers never read it."""
    return isinstance(name, str) and _NAME.fullmatch(name) is not None and set_mark(root, BODY_FILE, "names", name, until, None, now, None)


def body_refused(root, now=None) -> set:
    """The agents left out of the builder draw by a body refusal that has not ended. Reads only."""
    return live(read_until(root, BODY_FILE, "names"), _clock(None, now))


PLATFORM_LIMIT_FILE = ".umwayi/platforms-at-limit.json"  # G-0705k (E37-13): a usage limit of one login is held by the platform and provider, whatever the model


def _platform_key(platform, provider) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{platform}.{provider or 'any'}")[:64]


SCOPE_FILE = ".umwayi/limit-models.json"  # G-0710c: {platform.provider.model: return epoch} of the usage limits whose text named a model
FAIL_WINDOW_S = 600  # G-0710c: three agents of one helper that failed alike within this many seconds bench the helper
FAIL_AGENTS = 3
_MODEL_FORM = re.compile(r"\bmodel\s+[`'\"]?(?=[\w.:/-]*[\d-])[a-z][\w.:/-]*", re.I)  # `model gpt-5`, `model m2`: a word with a digit or a dash after `model`


def _model_key(a) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{_platform_key(a.platform, getattr(a, 'provider', None))}.{a.model}.{'.'.join(getattr(a, 'models', ()) or ())}")[:64]


def names_model(text, me, loaded) -> bool:
    """G-0710c: True when a usage limit text names a model: a model of an agent of the same platform and provider (a whole word), or the words
    `model NAME` with a name that holds a digit or a dash. Every real limit text kept in `tests/fixtures/limit_texts.json` and
    `failcause_texts.json` (Claude `resets 3pm`, Antigravity `Individual quota reached`, Droid 402, Amp `Out of Credits`, Cursor `Weekly usage limit`, Grok 402,
    OpenCode `Free usage limit reached`) names none: they are account wide."""
    try:
        if not isinstance(text, str) or not text.strip():
            return False
        low = text.lower()
        ids = set()
        for a in loaded:
            if a.platform == me.platform and getattr(a, "provider", None) == getattr(me, "provider", None):
                for m in (a.model, *(getattr(a, "models", ()) or ())):
                    if isinstance(m, str) and len(m) >= 2:
                        ids.update({m.lower(), m.lower().rsplit("/", 1)[-1]})
        if any(re.search(r"(?<![\w.-])" + re.escape(i) + r"(?![\w.-])", low) for i in ids if len(i) >= 2):
            return True
        return bool(_MODEL_FORM.search(text))
    except Exception:  # noqa: BLE001
        return False


def failing_helpers(root, loaded, now) -> set:
    """G-0710c: the (platform, provider) keys of helpers where FAIL_AGENTS different agents have a live readiness mark of the word `exit_2` set
    within FAIL_WINDOW_S of each other (a slow start, a timeout, a silent run, an exit code: one agent failing says nothing about its helper,
    three alike say the helper is down). Returns {key: return epoch}, the latest return time of those marks. Reads only; never raises."""
    try:
        by_name = {a.name: a for a in loaded}
        groups: dict = {}
        for n, r in _read_ready(root).items():
            a = by_name.get(n)
            if a is None or r.get("why") != "exit_2" or r["until"] <= now or r.get("role") == "judge":  # G-0711d: not the marks of judges
                continue
            at = r.get("at") if isinstance(r.get("at"), int) else r["until"] - COOL_S
            groups.setdefault(_platform_key(a.platform, getattr(a, "provider", None)), []).append((at, r["until"]))
        out = {}
        for key, rows in groups.items():
            rows.sort()
            for i in range(len(rows) - FAIL_AGENTS + 1):
                if rows[i + FAIL_AGENTS - 1][0] - rows[i][0] <= FAIL_WINDOW_S:
                    out[key] = max(u for _a, u in rows)
                    break
        return out
    except Exception:  # noqa: BLE001
        return {}


def platform_limited(root, loaded=None, now=None) -> set:
    """G-0705k (E37-13, e2e37: u-vibe-build was drawn as a swap target at 10:49:40 while judge u-vibe was at its usage limit until 11:42): the
    names of every agent of a platform and provider that a usage limit holds out now, whatever its model. G-0710c: only a limit that is
    account wide (`mark_out_shared`: its text names no model, or a second model hit the same limit) writes the platform record, so a limit that
    names a model leaves the sibling models drawn; and a helper whose agents failed alike three times within ten minutes (`failing_helpers`) is
    benched here too. This is the one place that benches a helper (`draw_gone` reads it). Reads only; unreadable: none."""
    try:
        t = time.time() if now is None else now
        live_keys = {k for k, until in read_until(root, PLATFORM_LIMIT_FILE, "names", t).items() if until > t}
        if loaded is None:
            from umwayi import agents
            loaded = agents.load(Path(root))
        live_keys |= set(failing_helpers(root, loaded, t))
        if not live_keys:
            return set()
        return {a.name for a in loaded if _platform_key(a.platform, getattr(a, "provider", None)) in live_keys}
    except Exception:  # noqa: BLE001
        return set()


def mark_out_shared(root, name, day=None, until=None, now=None, window=None, text="") -> bool:
    """G-0686d (R1-23, e2e 34: u-agy-build hit its limit and u-agy was drawn as a judge nine minutes later, 34 s wasted): a usage limit is the
    quota of one login and model, not of one agent name. Marks `name` as `mark_out` does, then every other agent of the same platform, provider
    and model(s) with the same return time, so the builder, tester, guide and judge draws all leave it out. Only for a usage limit: a slow start
    or a hard fault marks the one agent. Never raises.
    G-0710c: with the limit `text` that names a model (`names_model`) the limit is the quota of that model: a sibling agent of another model is
    still drawn, proven by its first run. If that run ends at the limit too (a second model marked while the first is live) the login is
    account wide after all: the whole helper is benched until the latest return time, so each sibling model gets one try per limit and no more.
    A text that names no model (every real text seen) is account wide at once."""
    ok = mark_out(root, name, day, until, now, window)
    try:
        from umwayi import agents
        t = time.time() if now is None else now
        back = read_until(root, LIMIT_FILE, "names").get(name)
        loaded = agents.load(Path(root))
        me = agents.find(loaded, name)
        if ok and back and back > t:
            pkey = _platform_key(me.platform, me.provider)
            if not names_model(text, me, loaded):
                set_mark(root, PLATFORM_LIMIT_FILE, "names", pkey, until=back, now=t)  # G-0705k (E37-13): account wide
            else:
                mine = _model_key(me)
                set_mark(root, SCOPE_FILE, "names", mine, until=back, now=t)
                others = {k: u for k, u in read_until(root, SCOPE_FILE, "names").items() if u > t and k != mine and k.startswith(pkey + ".")}
                if others:  # a second model at the limit while the first is live: the login is out
                    set_mark(root, PLATFORM_LIMIT_FILE, "names", pkey, until=max([back, *others.values()]), now=t)
            for a in loaded:
                if a.name != name and a.platform == me.platform and a.provider == me.provider and a.model == me.model and a.models == me.models:
                    set_mark(root, LIMIT_FILE, "names", a.name, until=back, now=t)
    except Exception:  # noqa: BLE001  the mark of the one agent stands
        pass
    return ok


def out_today_names(root, day=None, now=None) -> set:
    t = _clock(day, now)
    return live(read_until(root, LIMIT_FILE, "names", t), t)


def back_at(root, name):
    """The return epoch of an agent that is out now (its own mark or its helper's), or None. Reads only."""
    t = time.time()
    own = read_until(root, LIMIT_FILE, "names").get(name)
    return own if own and own > t else None


def return_time(root, name, loaded=None, now=None):
    """N41 (e2e57: `Panel seat: u-codex not drawn: usage_limit` named no time): the epoch at which the usage limit that holds `name` out ends, or None.
    The latest return time of the live marks that hold it: its own mark (`LIMIT_FILE`), its helper's mark (`HELPER_FILE`, by platform word) and the
    login mark of its platform and provider (`PLATFORM_LIMIT_FILE`). Every mark holds a return time, never a day (G-0456). Reads only; never raises."""
    try:
        t = time.time() if now is None else now
        if loaded is None:
            from umwayi import agents
            loaded = agents.load(Path(root))
        me = next((a for a in loaded if a.name == name), None)
        found = [read_until(root, LIMIT_FILE, "names", t).get(name, 0)]
        if me is not None:
            found.append(read_until(root, HELPER_FILE, "helpers", t).get(helper_key(me), 0))
            found.append(read_until(root, PLATFORM_LIMIT_FILE, "names", t).get(_platform_key(me.platform, getattr(me, "provider", None)), 0))
        live_ = [u for u in found if u > t]
        return max(live_) if live_ else None
    except Exception:  # noqa: BLE001
        return None


_RULES_SEEN: dict = {}  # N43: root -> (file stamp, rules or None); the rules file is parsed once for each change of the file, not once for each name


def _rules_of(root):
    """N43 (audit 5, R1 and N1): the parsed rules of `rules.yaml` of the root through `rules.load_rules` (the loader `rules.check` uses), or None when the
    file is missing, cannot be read, holds no rule, or covers no `agent_run` rule. Read only. Memoised on the file's inode, size and mtime, so four
    draws of 49 names parse it once. Never raises."""
    path = Path(root) / "rules.yaml"
    try:
        st = path.stat()
        stamp = (st.st_ino, st.st_size, st.st_mtime_ns)
        seen = _RULES_SEEN.get(str(path))
        if seen is not None and seen[0] == stamp:
            return seen[1]
        from umwayi import rules
        loaded = rules.load_rules(path)
        probe = {"type": "agent_run"}
        covers = any(any(m.field == "type" for m in r.matchers) and all(rules._matches_one(m, probe) for m in r.matchers if m.field == "type")
                     for r in loaded)
        got = loaded if loaded and covers else None
    except Exception:  # noqa: BLE001  missing, unreadable or broken: no rules to read
        got = None
        stamp = None
    if len(_RULES_SEEN) > 16:
        _RULES_SEEN.clear()
    _RULES_SEEN[str(path)] = (stamp, got)
    return got


def _state_with(root, name, loaded, agent_list):
    try:
        from umwayi import agents as _agents, rules
        a = _agents.find(agent_list, name)
        action = {"type": "agent_run", "agent": name, "platform": a.platform, "mode": _agents.RUN, "transport": a.transport}
        return rules.decide(loaded, action).answer == rules.YES
    except Exception:  # noqa: BLE001
        return None


def rule_state(root, name):
    """N41, N43: True when the rules say Yes to `agent_run` of `name`; False when a parsed rule set that covers `agent_run` says anything else (Ask me
    first, No, or no rule for that name: the run is refused at once, exit 3, as in e2e57); None when no answer can be read: `rules.yaml` is missing,
    unreadable or empty, covers no `agent_run` rule at all, or the agent is unknown. Reads only: no process starts, no log entry, no rule is written."""
    loaded = _rules_of(root)
    if loaded is None:
        return None
    try:
        from umwayi import agents as _agents
        agent_list = _agents.load(Path(root))
    except Exception:  # noqa: BLE001
        return None
    return _state_with(root, name, loaded, agent_list)


def rule_open(root, name) -> bool:
    """N41 (e2e57: u-codex-tester5 and u-codex-tester3 took the first two judge seats and were refused by `agent_run` in 2 s), N43: False only when a
    parsed rules file that covers `agent_run` says Ask me first or No to `name` (or has no rule for that name), so it is never seated. A rules file that
    is missing, unreadable, empty, or covers no `agent_run` rule at all keeps the agent (fail open: the run itself still asks the rules). One decider;
    `umwayi.pool.rule_yes` reads the same state."""
    return rule_state(root, name) is not False


def rules_closed(root, names) -> set:
    """N43 (audit 5, N1): the names of `names` for which `rule_open` is False, with the rules and the agents file read once for the whole list. The same
    answers as `rule_open` for each name. Never raises."""
    loaded = _rules_of(root)
    if loaded is None:
        return set()
    try:
        from umwayi import agents as _agents
        agent_list = _agents.load(Path(root))
    except Exception:  # noqa: BLE001
        return set()
    return {n for n in names if _state_with(root, n, loaded, agent_list) is False}


def rules_yes(root, names) -> set:
    """Q-1950: the names of `names` for which `rule_state` is True, with the rules and the agents file read ONCE for the whole list (`rule_state` reads
    the agents file for each name). The same answers as `rule_state`. Never raises: no answer gives an empty set."""
    loaded = _rules_of(root)
    if loaded is None:
        return set()
    try:
        from umwayi import agents as _agents
        agent_list = _agents.load(Path(root))
    except Exception:  # noqa: BLE001
        return set()
    return {n for n in names if _state_with(root, n, loaded, agent_list) is True}


def out_today(root, day=None, now=None) -> set:
    """The agent names at their usage limit now: those in the judge record (`deploy/judgelimit.py`) whose return time has not passed, and every
    agent of a helper whose every free model is used up (G-0448) and that is not back. After the return time the agent is back in the
    rotation and its next ask is the probe (G-0456). Unreadable: none."""
    t = _clock(day, now)
    names = out_today_names(root, day, now)
    helpers = helpers_out(root, day, now)
    if helpers:
        try:
            from umwayi import agents
            names = names | {a.name for a in agents.load(Path(root)) if helper_key(a) in helpers}  # n57: the Bedrock route is its own helper key
        except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
            pass
    return names  # G-0707a: a usage limit only; a route pause is no usage limit (see `draw_gone`)


PROBE_FILE = ".umwayi/judge-probe.json"  # G-0724c: {"slice": stamp, "bad": {cli: word}}: the helpers whose judge probe did not pass in this slice
PROBE_KINDS = ("tester", "guide", "judge")  # the read only seats: a builder is not asked to give a verdict line
PROBE_LINE = "Seat %s is skipped as %s: probe not passed (%s)"
PROBE_WHYS = ("silent", "failed")


def probe_note(root, cli, kind, word="") -> bool:
    """G-0724c (E49-07, e2e49: u-vibe was silent three times as a judge and called every check unclear as a tester): record the outcome of the judge
    probe of `cli` (`deploy/judgeprobe.py`) for this slice. `kind` is `ok`, `silent` or `failed`; `word` the fixed word of the probe line. A new slice
    stamp starts the record again. Fixed words only, never any reply text. Never raises."""
    try:
        if not isinstance(cli, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", cli):
            return False
        stamp = _slice_stamp(root)
        rec = _probe_read(root)
        bad = dict(rec["bad"]) if rec["slice"] == stamp else {}
        if kind in PROBE_WHYS:
            bad[cli] = word if isinstance(word, str) and re.fullmatch(r"[a-z][a-z_]{0,23}", word) else kind
        else:
            bad.pop(cli, None)
        path = Path(root) / PROBE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps({"slice": stamp, "bad": dict(sorted(bad.items())[:32])}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (UmwayiError, OSError, ValueError, TypeError):
        return False


def _probe_read(root) -> dict:
    try:
        data = json.loads(fsutil.read_regular(Path(root) / PROBE_FILE, 65536).decode("utf-8"))
        bad = {c: w for c, w in (data.get("bad") or {}).items() if isinstance(c, str) and isinstance(w, str)}
        return {"slice": str(data.get("slice") or ""), "bad": bad}
    except (OSError, UmwayiError, ValueError, AttributeError, TypeError):
        return {"slice": "", "bad": {}}


def probe_bad(root) -> dict:
    """{cli: word} of the helpers whose judge probe did not pass in the running slice. With no probe record in this slice nothing is known and
    nothing is skipped (as `probecount.not_working`). Reads only."""
    rec = _probe_read(root)
    return dict(rec["bad"]) if rec["slice"] == _slice_stamp(root) else {}


def probe_gone(root, kind, loaded=None) -> dict:
    """G-0724c: {agent name: word} of the agents left out of a read only seat (`PROBE_KINDS`) because their helper's judge probe did not pass in
    this slice. Empty for a builder and when nothing is recorded. Never raises."""
    try:
        bad = probe_bad(root) if kind in PROBE_KINDS else {}
        if not bad:
            return {}
        if loaded is None:
            from umwayi import agents
            loaded = agents.load(Path(root))
        return {a.name: bad[c] for a in loaded for c in (clienable.cli_of(a.platform, getattr(a, "provider", None)),) if c in bad}
    except Exception:  # noqa: BLE001
        return {}


def probe_skip_lines(root, kind, names=None, loaded=None) -> list:
    """G-0724c: one fixed line per skipped seat, said once per slice (`_said_in_slice`): `Seat u-vibe is skipped as tester: probe not passed (silent)`.
    `names` limits it to the agents of the draw. Never raises."""
    try:
        gone = probe_gone(root, kind, loaded)
        pick = [n for n in (names if names is not None else gone) if n in gone]
        return _said_in_slice(root, [PROBE_LINE % (n, kind, gone[n]) for n in dict.fromkeys(pick)])
    except Exception:  # noqa: BLE001
        return []


def draw_gone(root, kind, now=None, loaded=None) -> set:
    """G-0707a (E37-13, L1): the ONE decider of who is left out of a draw of `kind` (builder, tester, guide, judge): usage limits (`out_today`), a
    platform at its usage limit (`platform_limited`), agents cooling or not ready (`cooling`), unproven guides of the day (`guides_blocked`, guide
    only) and every Bedrock agent while the route is paused (`route_paused_names`). Every draw path reads it. A route pause is not a usage limit:
    it leaves agents out of the draw only and never counts as a judge at its limit. Never raises."""
    try:
        gone = set(out_today(root, now=now))
        gone |= guides_blocked(root) if kind == "guide" else set()  # G-0524
        gone |= body_refused(root, now) if kind == "builder" else set()  # G-0713e: a refused request body leaves the BUILDER draw only
        gone |= cooling(root, now)  # G-0575: every role
        gone |= platform_limited(root, loaded, now)  # G-0705k (E37-13)
        gone |= route_paused_names(root, now)  # G-0706a (NEW-A-01)
        gone |= set(bedrock_judge_words(root, loaded)) if kind == JUDGE else set()  # n56: a Bedrock reader row judges only with the owner switch on, an allowed cheap model and credits above the stop
        gone |= set(probe_gone(root, kind, loaded))  # G-0724c: a read only seat is not given to a helper whose judge probe did not pass in this slice
        return gone
    except Exception:  # noqa: BLE001
        return set()


def fits(agent, kind) -> bool:
    """True when this agent may hold a seat of `kind` (the table above)."""
    plat = getattr(agent, "platform", None)
    if plat not in HELPERS or kind not in (*KINDS, JUDGE):  # G-0715j (E41-12, Q-1659, Q-1663): `judge` was no kind, so `eligible(root, "judge")` was always empty and the roster never grew past projects.json
        return False
    writes = bool(getattr(agent, "writes", False))
    if kind == JUDGE:
        return plat not in routeplatform.NO_READ_ONLY and not writes
    if kind == "builder":
        if getattr(agent, "read_only", False) is True:  # G-0576: a reader row of the Bedrock OpenCode route
            return False
        return writes or plat in ("claude-code", "opencode")
    if plat == "muse" and kind == "tester":  # G-0487: a Muse agent is started read only unless `writes: true`: it judges and guides, it runs no test
        return False
    return plat not in routeplatform.NO_READ_ONLY and not writes


# G-0524: a guide must return a plan line with a valid JSON object. The platforms below are PROVEN to do that in real runs (the Modal
# e2e runs 15 and 16 gave plans from opencode and from claude; muse planned in the try 6 runs). Every other platform is tried at most
# once a day as a guide, and a refused plan marks that agent out as a guide for GUIDE_OUT_S. The Mac runs of 2026-12-23: vibe gave a
# plan that passed the parser once, codex gave a plan line with one closing brace too many (parse word json), droid answered a usage
# limit (402, no subscription) before any turn. None of the three has a proven plan on Modal yet, so none is in this table.
GUIDE_PROVEN = ("claude-code", "muse", "opencode")
GUIDE_OUT_FILE = ".umwayi/guides-out.json"  # {name: return epoch}: an agent out as a guide only (it may still build, test and judge)
GUIDE_TRIED_FILE = ".umwayi/guides-tried.json"  # {platform: end of the day}: an unproven platform that took a guide seat today
GUIDE_OUT_S = 4 * 3600  # the same time as the builder mark of G-0517 (goalrun.HARD_FAULT_S)
GUIDE_NOT_FAULT = ("covered", "budget", "guard", "stopped")  # refusal words that say nothing about whether the guide can plan
GUIDE_OUT_LINE = "Guide %s is marked out for 4 hours: its plan was refused (reason %s)."
LIMIT_WORDS = ("usagelimit",)  # G-0532: the refusal word of a plan that ended at the guide's usage limit with no other guide to take it on
_WORD = re.compile(r"[a-z0-9_]{1,40}")

# G-0575 (Modal run e2e21, owner: "the rotator should check/probe for such and not assign them"): one readiness record. An agent whose run
# ended in a way that the same ask will meet again is not drawn for ANY role (`eligible`, `pool`) until its mark ends. The reasons:
#   usage_limit       until the time umwayi printed (`used up until 2026-12-24 11:25 UTC`, `resets in 2 days`), else COOL_S seconds
#   sign_in           until the owner's login file of that CLI changes (mtime or size, never its content), or 24 hours
#   payment_required  as sign_in
#   exit_2            COOL_S seconds: any other exit with a code is not repeated at once by the same agent
#   not_installed     COOL_S seconds: the image has no program for the agent's CLI (marked again every slice, so it is never drawn)
# A later run of the agent that succeeds removes the mark (`mark_ready`). A mark is temporary and no bench; a swap stays a usage limit only.
READY_FILE = ".umwayi/agents-ready.json"  # {"agents": {name: {"why": word, "until": epoch, "login": [[file, mtime, size], ...]}}}
READY_WHYS = ("usage_limit", "sign_in", "payment_required", "exit_2", "not_installed")  # G-0679a: not_installed is marked by the slice count of helpers in use
COOL_S = 600
DAY_S = 24 * 3600  # E38-18: an agent that a probe read as out of free usage with no reset time stays out for the day, not for COOL_S
COOL_WORD = "builder"  # the refusal word of a plan whose guide run ended with an exit code (`refusalnote`, `goal.py`)
COOL_LINE = "Agent %s is not drawn again for 10 minutes: its %s run just ended with an exit code."
LOGIN_S = 24 * 3600
READY_MAX = 64
LOGIN_FILES = {  # kept in step with `deploy.snapshot.LOGIN_FILES` by tests/test_g0575_cooling.py; paths relative to the user's home
    "codex": (".codex/auth.json",), "muse": (".config/muse/auth.json",), "opencode": (".config/opencode/export.json",),
    "droid": (".factory/auth.v2.file", ".factory/auth.v2.key"), "bedrock": (".aws/credentials", ".aws/config"),
}
READY_TEXT = {"usage_limit": "usage limit reached", "sign_in": "not signed in (until you sign in again)",
              "payment_required": "payment required (until you sign in again)", "exit_2": "its last run ended with an exit code",
              "not_installed": "not installed in this image"}
SKIP_LINE = "Draw: %s skipped: %s"
NONE_LINE = "Draw: every agent of the %s role is not ready (%s), so nothing is started."
_RESETS_IN = re.compile(r"resets? in (\d{1,3}) ?(day|hour|minute|min)s?", re.I)
_UNIT_S = {"day": 86400, "hour": 3600, "minute": 60, "min": 60}


# G-0580 (guide review G-0383 points 2 and 3): a readiness mark can bench a working agent for 24 hours, so it is read from the ERROR TAIL only
# (the helper's error stream, plus umwayi's own fixed lines about the run) and only for a run that ended with a code that is not 0. A line
# must START with its words (after an optional `Error:` prefix): the helper's normal answer, or code it wrote that says `sign in` or
# `resets in`, is never read. The real lines are those seen in the Modal logs (e2e21): Cursor `Weekly usage limit reached ... resets in`,
# Droid's own `every model is used up until` and `no further model is left`, Grok `Error: Not signed in` and `grok login`, Muse
# `requires a payment method` and `allowance unavailable`. The other platforms keep the generic usage limit words of `usagepause`.
_PRE = r"^\s*(?:\[?error\]?:?\s*)?"
_OWN_LINES = (  # umwayi's own sentences (agents.py): anchored on the `Agent NAME:` prefix, so a helper line that copies one needs the same prefix
    ("usage_limit", re.compile(r"^Agent \S{1,60}: every model is used up until \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC")),
    ("usage_limit", re.compile(r"^Agent \S{1,60}: no further model is left")),
)
_GENERIC = (
    ("payment_required", re.compile(_PRE + r"payment required", re.I)),
    ("usage_limit", re.compile(_PRE + r"(?:(?:weekly |monthly |daily )?usage limit reached|you(?:'|’)?ve hit your (?:usage |session |weekly )?limit"
                                      r"|(?:5-hour|five-hour|session|weekly) limit reached|you(?:'|’)?re out of (?:extra )?usage)", re.I)),
    ("sign_in", re.compile(_PRE + r"(?:not signed in|not logged in)", re.I)),
)
READY_TABLE = {  # platform word -> its own anchored lines, tried before the generic ones
    "cursor": (("usage_limit", re.compile(_PRE + r"weekly usage limit reached", re.I)),),
    "droid": (),
    "grok": (("sign_in", re.compile(_PRE + r"not signed in", re.I)), ("sign_in", re.compile(r"^\s*(?:run )?`?grok login`?", re.I))),
    "muse": (("payment_required", re.compile(_PRE + r"(?:[a-z ]{0,30})?requires a payment method", re.I)),
             ("usage_limit", re.compile(_PRE + r"(?:[a-z ]{0,30})?allowance unavailable", re.I))),
    "codex": (("sign_in", re.compile(_PRE + r"(?:please )?log ?in again|token (?:expired|revoked)", re.I)),),
    "copilot": (("sign_in", re.compile(_PRE + r"(?:authentication failed|no authentication information found|not authenticated)", re.I)),  # n15: GitHub "Authentication errors" page: a stale or revoked token, or none stored
                ("usage_limit", re.compile(_PRE + r"(?:you(?:'|’)?ve (?:reached|exceeded|used) (?:your )?(?:monthly )?(?:premium request|limit|quota)|monthly limit reached|premium requests? (?:limit|quota) (?:reached|exceeded))", re.I)),),
    "claude-code": (("sign_in", re.compile(_PRE + r"(?:please run /login|invalid api key)", re.I)),),
    "opencode": (("usage_limit", re.compile(_PRE + r"free usage exceeded", re.I)),),
    "vibe": (("sign_in", re.compile(_PRE + r"missing mistral_api_key environment variable", re.I)),),  # G-0595: read on the Mac and in the Modal shell 2026-12-24 (a container has no keyring; `vibe --setup` kept nothing)
    "antigravity": (("usage_limit", re.compile(_PRE + r"(?:individual quota reached|resource_exhausted)", re.I)),),
    "hermes": (), "amp": (), "kimi": (),
    "bedrock": (("usage_limit", re.compile(_PRE + r"(?:an error occurred \()?(?:throttlingexception|servicequotaexceeded)", re.I)),
                ("sign_in", re.compile(_PRE + r"(?:an error occurred \()?(?:expiredtokenexception|accessdeniedexception)|unable to locate credentials", re.I))),
}
_WHY_ORDER = ("payment_required", "usage_limit", "sign_in")


def own_lines(lines) -> list:
    """The lines of `lines` that are umwayi's own fixed sentences about a run (never a helper's normal text)."""
    return [x for x in (lines or ()) if isinstance(x, str) and any(rx.match(x) for _w, rx in _OWN_LINES)]


def error_why(cli, err_lines, code, own=()) -> tuple | None:
    """G-0580: (readiness word, the matched lines) for a run that ended with a code that is not 0, read from `err_lines` (the error stream
    tail) and `own` (lines of stdout that are umwayi's own sentences, filtered here); else None. Exit 0, a code of None, or lines that do
    not start with the anchored words of `cli` (`READY_TABLE`, then the generic ones) give None. Pure; never returns text beyond the matched lines."""
    if not isinstance(code, int) or isinstance(code, bool) or code == 0:
        return None
    lines = [x.strip() for x in (err_lines or ()) if isinstance(x, str)] + [x.strip() for x in own_lines(own)]
    rules = _OWN_LINES + tuple(READY_TABLE.get(cli, ())) + _GENERIC
    found = {}
    for line in lines:
        for word, rx in rules:
            if rx.match(line):
                found.setdefault(word, []).append(line)
                break
    for word in _WHY_ORDER:
        if word in found:
            return word, "\n".join(found[word])
    return None


def until_of(text, now) -> int | None:
    """The return time that umwayi's own lines or the helper's name: `every model is used up until YYYY-MM-DD HH:MM UTC` or `resets in N
    days|hours|minutes`. Only these shapes; None for anything else."""
    if not isinstance(text, str):
        return None
    from umwayi import verdictwhy
    said = verdictwhy.refusal(text) or {}
    if isinstance(said.get("until"), int) and said["until"] > now:
        return said["until"]
    m = _RESETS_IN.search(text)
    return int(now) + int(m.group(1)) * _UNIT_S[m.group(2).lower()] if m else None


def _stamp(files, home) -> list:
    out = []
    for rel in files:
        try:
            st = os.lstat(os.path.join(home, rel))
            out.append([rel, int(st.st_mtime), int(st.st_size)])
        except OSError:
            out.append([rel, 0, 0])
    return out


def _home(home=None) -> str:
    return home or os.environ.get("HOME") or ""


def _read_ready(root) -> dict:
    try:
        data = json.loads((Path(root) / READY_FILE).read_text(encoding="utf-8")).get("agents", {})
    except (OSError, ValueError, AttributeError):
        return {}
    return {n: r for n, r in (data.items() if isinstance(data, dict) else ())
            if isinstance(n, str) and _NAME.fullmatch(n) and isinstance(r, dict) and r.get("why") in READY_WHYS
            and isinstance(r.get("until"), int) and not isinstance(r.get("until"), bool)}


def _write_ready(root, rows) -> bool:
    try:
        path = Path(root) / READY_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps({"agents": dict(sorted(rows.items())[:READY_MAX])}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def mark_not_ready(root, name, why, text="", now=None, cli=None, home=None, code=None, hold_s=None, role=None) -> bool:
    """Record that `name` should not be drawn: see the reasons above. `text` is the tail of the run (the time is read from it); `cli` is the
    platform word of the agent, for the login file stamp of a sign_in or payment_required mark. `code` is the real exit code of the helper
    (G-0677u: kept in an `exit_2` mark so the seat line can name it; the word `exit_2` stays the one fixed word).
    E38-18 (e2e38: droid read out of free usage at boot with "no reset time given" was drawn 11 minutes later): a `usage_limit` mark with no
    return time in `text` lasted COOL_S (10 minutes). `hold_s` is the length of that case when the caller knows better (the boot probe: the
    reset hours it read, else a day). Never raises."""
    try:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or why not in READY_WHYS:
            return False
        t = int(time.time() if now is None else now)
        row = {"why": why, "at": t}  # G-0710c: when it was marked, for `failing_helpers`
        if role == "judge":
            row["role"] = "judge"  # G-0711d: `failing_helpers` counts builder and tester marks only; a judge seat has its own marks and benches
        if why in ("sign_in", "payment_required"):
            row["until"] = t + LOGIN_S
            row["login"] = _stamp(LOGIN_FILES.get(cli, ()), _home(home))
        else:
            row["until"] = (until_of(text, t) or t + (hold_s if isinstance(hold_s, int) and not isinstance(hold_s, bool) and hold_s > 0 else COOL_S)) if why == "usage_limit" else t + COOL_S
        if why == "exit_2" and isinstance(code, int) and not isinstance(code, bool) and 0 < code < 256:
            row["code"] = code
        rows = _read_ready(root)
        old = rows.get(name)
        if old and old["until"] > row["until"] and old["until"] > t:
            row["until"] = old["until"]
        rows[name] = row
        return _write_ready(root, rows)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


def mark_ready(root, name) -> bool:
    """A later run of `name` succeeded: its mark ends. True when one was removed. Never raises."""
    try:
        rows = _read_ready(root)
        if name not in rows:
            return False
        del rows[name]
        return _write_ready(root, rows)
    except (UmwayiError, OSError, TypeError, ValueError):
        return False


def not_ready(root, now=None, home=None) -> dict:
    """{agent name: reason word} of the agents with a live mark. A sign_in or payment_required mark ends when a login file recorded at mark
    time changed (mtime or size). Reads only; never raises."""
    try:
        t = time.time() if now is None else now
        out = {}
        for n, r in _read_ready(root).items():
            if r["until"] <= t:
                continue
            login = r.get("login")
            if r["why"] in ("sign_in", "payment_required") and isinstance(login, list) and login and \
                    _stamp([x[0] for x in login if isinstance(x, list) and x and isinstance(x[0], str)], _home(home)) != login:
                continue
            out[n] = r["why"]
        return out
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, IndexError):
        return {}


def exit_codes(root, now=None) -> dict:
    """G-0677u: {agent name: the helper's real exit code} of the live `exit_2` marks that kept one. Reads only; never raises."""
    try:
        t = time.time() if now is None else now
        return {n: r["code"] for n, r in _read_ready(root).items()
                if r["why"] == "exit_2" and r["until"] > t and isinstance(r.get("code"), int) and not isinstance(r.get("code"), bool)}
    except Exception:  # noqa: BLE001
        return {}


def mark_cooling(root, name, now=None) -> bool:
    return mark_not_ready(root, name, "exit_2", now=now)


def cooling(root, now=None) -> set:
    return set(not_ready(root, now))


LINE_OFF_WHY = "the CLI is switched off"


_SKIP_SAID: set = set()  # G-0677u: (root, line) said in this process with `once`


SKIP_SAID_FILE = ".umwayi/skip-said.json"  # G-0681d: the skip lines said in this slice (the loops and the panel are separate programs)
SLICE_FILE = ".umwayi/judges-out-slice.json"  # the slice stamp is kept by deploy/judgeslice.py; read here as data (as umwayi/agentresults.py does)
MAX_SKIP_SAID = 60


def _slice_stamp(root) -> str:
    try:
        return str(json.loads(fsutil.read_regular(Path(root) / SLICE_FILE, 65536).decode("utf-8")).get("slice") or "")
    except (OSError, UmwayiError, ValueError, AttributeError):
        return ""


def _said_in_slice(root, lines) -> list:
    """G-0681d (e2e33: `Draw: u-muse, u-muse-build, u-muse2 skipped` six times in a slice): the lines of `lines` not said yet in this slice,
    and they are recorded. The slice stamp is the one of `deploy/judgeslice.py`; with none (a run by hand, a test) nothing is held back."""
    stamp = _slice_stamp(root)
    if not stamp:
        return list(lines)
    path = Path(root) / SKIP_SAID_FILE
    try:
        rec = json.loads(fsutil.read_regular(path, 65536).decode("utf-8"))
        known = [x for x in rec.get("lines", []) if isinstance(x, str)] if rec.get("slice") == stamp else []
    except (OSError, UmwayiError, ValueError, AttributeError):
        known = []
    fresh = [x for x in lines if x not in known]
    if fresh:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(path, (json.dumps({"slice": stamp, "lines": (known + fresh)[-MAX_SKIP_SAID:]}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        except (OSError, UmwayiError, ValueError):
            pass
    return fresh


def _off_why(root, name, environ=None) -> str:
    """G-0686d (R1-08, e2e 34: `the CLI is switched off` named nobody): the same words with who switched it off, from `clienable.state`: the
    environment word of the owner's switch (`UMWAYI_CLI_MUSE=0`, which the slice exports from the owner's flag file), a CLI that is off by default,
    or, when the state says it is on, the plain `owner's switch`. Never raises."""
    try:
        from umwayi import agents
        row = next(a for a in agents.load(Path(root)) if a.name == name)
        cli = clienable.cli_of(row.platform, getattr(row, "provider", None))
        on, source = clienable.state(cli, environ)
        if not on and source == "env":
            return f"{LINE_OFF_WHY} (by the owner's switch {clienable.env_name(cli)}=0)"
        if not on and source == "default":
            return f"{LINE_OFF_WHY} (off by default, nobody switched it on)"
    except Exception:  # noqa: BLE001
        pass
    return f"{LINE_OFF_WHY} (by the owner's switch)"


def skip_lines(root, names, now=None, home=None, environ=None, once=None) -> list:
    """G-0677u (e2e 32 said seven identical lines per draw): ONE line per reason, the names grouped, `Draw: A, B skipped: REASON`. One
    name gives the old `Draw: NAME skipped: REASON`. A name that has a live readiness mark, or whose own CLI is switched off (G-0585:
    the owner's switch is read the same way in every draw), is listed. With `once` True a line already said in this process is not said again
    (the way journald says a repeated message once). G-0681d: with `once` None (the default) a line is said once per slice when a slice is
    running (a slice stamp exists), as every caller wants; with `once` False every line is returned. Fixed words and agent names only."""
    got = not_ready(root, now, home)
    names = [n for n in dict.fromkeys(names) if isinstance(n, str)]
    off = switched_off(root, names, environ)
    groups: dict = {}
    for n in names:
        if n in off or n in got:
            groups.setdefault(_off_why(root, n, environ) if n in off else READY_TEXT[got[n]], []).append(n)
    lines = [SKIP_LINE % (", ".join(who), why) for why, who in groups.items()]
    if once is False:
        return lines
    if once is None:
        return _said_in_slice(root, lines)
    fresh = [x for x in lines if (str(root), x) not in _SKIP_SAID]
    _SKIP_SAID.update((str(root), x) for x in fresh)
    return _said_in_slice(root, fresh)


def none_line(root, kind, names, now=None, home=None) -> str | None:
    """The one line when every agent of `names` (the candidates of role `kind`) is marked, else None."""
    got = not_ready(root, now, home)
    names = list(names)
    if names and all(n in got for n in names):
        return NONE_LINE % (kind, ", ".join(sorted({READY_TEXT[got[n]].split(" (")[0] for n in names})))
    return None


def guide_proven(platform) -> bool:
    return platform in GUIDE_PROVEN


def round_free(platform, word) -> bool:
    """True when a refused plan of a guide of this platform does not use up a goal creation round: the plan ended at the guide's usage limit
    (LIMIT_WORDS, any platform: a limit is not a refused plan, G-0532), or the platform is not proven as a guide and the refusal word is
    not one of GUIDE_NOT_FAULT. The next guide plans the row again."""
    if isinstance(word, str) and word in LIMIT_WORDS:
        return True
    return isinstance(word, str) and word != "" and not guide_proven(platform) and word not in GUIDE_NOT_FAULT


def mark_guide_limited(root, name, until=None, now=None) -> bool:
    """G-0532: the guide `name` reached its usage limit: it is out as a guide until `until` (the return time its message named, else one
    hour), whatever its platform. The guide draw (`eligible`, `pool`) skips it; it is back in every other role by the record of
    `mark_out`. Never raises."""
    try:
        return set_mark(root, GUIDE_OUT_FILE, "names", name, until=until, now=now)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False


def guides_blocked(root, now=None) -> set:
    """The agent names that may not be drawn as a guide now: those marked out as a guide, and every agent of an unproven platform that
    already took a guide seat today. Reads only; never raises."""
    t = time.time() if now is None else now
    try:
        names = live(read_until(root, GUIDE_OUT_FILE, "names"), t)
        tried = live(read_until(root, GUIDE_TRIED_FILE, "platforms"), t)
        if tried:
            from umwayi import agents
            names = names | {a.name for a in agents.load(Path(root)) if a.platform in tried and not guide_proven(a.platform)}
        return names
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return set()


def mark_guide_tried(root, platform, now=None) -> bool:
    """An unproven platform took a guide seat: no agent of it is drawn as a guide again until the end of this UTC day."""
    if guide_proven(platform) or not isinstance(platform, str) or not _NAME.fullmatch(platform):
        return False
    t = time.time() if now is None else now
    return set_mark(root, GUIDE_TRIED_FILE, "platforms", platform, until=limitwindows.end_of_day(time.strftime("%Y-%m-%d", time.gmtime(t))), now=t)


def mark_guide_out(root, name, word, now=None):
    """A plan of the guide `name` was refused. For an agent of an unproven platform the agent is marked out as a guide for GUIDE_OUT_S and the
    fixed line is returned (the caller says it); else None. The word must be a plain lower case word. Never raises."""
    try:
        t = time.time() if now is None else now
        if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(word, str) or not _WORD.fullmatch(word):
            return None
        from umwayi import agents
        plat = {a.name: a.platform for a in agents.load(Path(root))}.get(name)
        if plat is None or word in LIMIT_WORDS:  # a limit is marked with its own return time (`mark_guide_limited`)
            return None
        if not round_free(plat, word):
            # G-0575: a proven guide whose run ended with an exit code is not drawn again for COOL_S seconds
            return COOL_LINE % (name, "guide") if word == COOL_WORD and mark_cooling(root, name, now=t) else None
        if not set_mark(root, GUIDE_OUT_FILE, "names", name, until=int(t) + GUIDE_OUT_S, now=t):
            return None
        return GUIDE_OUT_LINE % (name, word)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return None


def eligible(root, kind, environ=None, now=None) -> list:
    """The agent names of the project's agents.yaml that may hold a seat of `kind` today, in file order. Empty when the list cannot
    be read (nothing is invented). Q-1933: the builder list leaves out the agents of a helper that is on standby for the judge seats
    (`standby_keep`)."""
    got = _eligible(root, kind, environ, now)
    return standby_keep(root, got, environ, now) if kind == "builder" else got


def cli_route(platform, provider=None) -> tuple:
    """n60 (e2e61: the six Bedrock reader rows were left out as `not_eligible`): (cli, route) of an agent row for the probe records, the ONE place
    every reader (`_eligible`, `pool_counts`, `roster_left_out`, the take over and needs you draws) asks. The CLI is `clienable.cli_of(platform,
    provider)`, so a Bedrock reader row reads the record of `bedrock-opencode` and never that of `opencode` (another login). The route is the first
    of the platform word and the CLI that the route table knows; a row on a route specific CLI (Bedrock) reads no route of its platform, whose probe
    says nothing about that login. Never raises."""
    cli = clienable.cli_of(platform, provider)
    words = (cli,) if cli != clienable.PLATFORM_CLI.get(platform, platform) else (platform, cli)
    return cli, next((w for w in words if routetable.get(w) is not None), None)


def _eligible(root, kind, environ=None, now=None) -> list:
    try:
        from umwayi import agents
        loaded = agents.load(Path(root))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return []
    gone = draw_gone(root, kind, now, loaded)  # G-0707a: the one decider
    out = []
    for a in loaded:
        if a.name in gone or not fits(a, kind) or not clienable.agent_is_on(a.platform, environ, getattr(a, "provider", None)):
            continue
        cli, route = cli_route(a.platform, getattr(a, "provider", None))
        if probecount.not_working(root, cli, route):
            continue
        out.append(a.name)
    return out


def timeout_need(size) -> int:
    """G-0713e (audit P5): the ONE figure of the timeout fit: 1.5 times the task size in minutes, rounded up. `goal approve` (umwayi/goal.py), the panel's
    draw (`deploy/panelstep._fit_timeout`) and the redraw of a builder (`goalrun`) all read it."""
    return -(-int(size) * 3 // 2)


def timeout_low(root, names, need) -> list:
    """G-0713e: the names of `names` that are builder candidates (`fits`) and whose timeout_minutes in agents.yaml is under `need`. Aliases of an agent
    count as that agent. A name that is unknown, or no builder, is never low. Never raises."""
    try:
        from umwayi import agents
        by = {a.name: a for a in agents.load(Path(root))}
        by.update({old: a for a in by.copy().values() for old in a.aliases if old not in by})
        return [n for n in names if n in by and by[n].timeout_minutes < need and fits(by[n], "builder")]
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError, ImportError):
        return []


def builder_helper_last(order, builder, helper_of) -> list:
    """G-0713a (E39-14, e2e39: builder and tester both OpenCode while 22 agents were free): the testers of the builder's own helper go to the end of
    the draw order, the others keep theirs. In the short case (only that helper is left) the order is as it was. G-0713e: the ONE decider; the panel's
    draw and the redraw of a tester (`goalrun`) both call it. Pure."""
    order = list(order)
    mine = helper_of(builder)
    return [n for n in order if helper_of(n) != mine] + [n for n in order if helper_of(n) == mine]


LINE_INDEPENDENT = "Draw: tester independent: %s (builder helper %s, tester helper %s)."  # G-0681d (RB-25)


def independent_line(builder, tester, helper_of) -> str:
    a, b = helper_of(builder) or "?", helper_of(tester) or "?"
    return LINE_INDEPENDENT % ("yes" if a != b else "no", a, b)


LINE_POOL = "Draw: %s seat: %d of %d agents can be drawn (%s)."  # G-0681d (e2e33: `u-guide is the only candidate left` from `Role candidates: guide 31`)
POOL_WORDS = ("no_role", "out_today", "unproven_today", "not_signed_in", "cooling", "off", "not_working")  # the fixed reasons, in the order they are counted


def pool_counts(root, kind, environ=None, now=None) -> tuple:
    """G-0681d: (drawn, total, {reason: n}) for the seat `kind`: how many agents of agents.yaml can be drawn now and why the others cannot
    (the first reason that applies: the agent holds no such role, it is out of usage today, it is an unproven guide platform that took its seat
    today or is marked out as a guide, it is cooling after a failed check, its CLI is switched off, its CLI is not working). Reads only; never raises."""
    try:
        from umwayi import agents
        loaded = agents.load(Path(root))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return 0, 0, {}
    out, cool = out_today(root) | platform_limited(root, loaded, now) | route_paused_names(root, now), cooling(root, now)  # G-0707a: the same bench as `draw_gone`
    blocked = guides_blocked(root) if kind == "guide" else set()
    signed_out = {n: True for n, w in not_ready(root, now).items() if w in ("sign_in", "payment_required")}
    why, drawn = {}, 0
    for a in loaded:
        word = None
        if not fits(a, kind):
            word = "no_role"
        elif a.name in out:
            word = "out_today"
        elif a.name in blocked:
            word = "unproven_today"
        elif signed_out.get(a.name):
            word = "not_signed_in"  # N52 (e2e58): a gate or a probe said so; one refused run is all it cost, so the draw names it before the first ask
        elif a.name in cool:
            word = "cooling"
        elif not clienable.agent_is_on(a.platform, environ, getattr(a, "provider", None)):
            word = "off"
        else:
            cli, route = cli_route(a.platform, getattr(a, "provider", None))
            if probecount.not_working(root, cli, route):
                word = "not_working"
        if word is None:
            drawn += 1
        else:
            why[word] = why.get(word, 0) + 1
    return drawn, len(loaded), why


def pool_line(root, kind, environ=None, now=None) -> str:
    """G-0681d: the one fixed line of `pool_counts` ("Draw: guide seat: 1 of 31 agents can be drawn (no_role 12, out_today 3)"), or "" when
    the agents file cannot be read."""
    drawn, total, why = pool_counts(root, kind, environ, now)
    if not total:
        return ""
    parts = ", ".join(f"{w} {why[w]}" for w in POOL_WORDS if why.get(w)) or "none left out"
    line = LINE_POOL % (kind, drawn, total, parts)
    if why.get("not_signed_in"):  # N52: the names, so the log says `u-guide not_signed_in` and not only a count
        try:
            from umwayi import agents
            marked = {n for n, w in not_ready(root, now).items() if w in ("sign_in", "payment_required")}
            named = [a.name for a in agents.load(Path(root)) if a.name in marked and fits(a, kind)][:4]
            if named:
                line += " " + ", ".join(f"{n} not_signed_in" for n in named) + "."
        except Exception:  # noqa: BLE001
            pass
    return line


ALL_ENV = "UMWAYI_ALL_HELPERS"  # `1`: the pools take every eligible helper; the container sets it for the driver, so a test or a run by hand keeps the owner's list as it is


def switched_off(root, names, environ=None) -> set:
    """G-0565: the names of `names` whose own CLI switch is off (`clienable.agent_is_on` with the row's provider: `bedrock-opencode` for an OpenCode row on
    `amazon-bedrock`, `bedrock-aider` for an Aider row, every other CLI by its own switch). A name that is no agent of the project stays. Reads only;
    an unreadable agents file gives none."""
    try:
        from umwayi import agents
        rows = {a.name: a for a in agents.load(Path(root))}
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return set()
    return {n for n in names if n in rows and not clienable.agent_is_on(rows[n].platform, environ, getattr(rows[n], "provider", None))}


def pool(root, kind, listed, environ=None, now=None) -> tuple:
    """The project's own list (the owner's order and names stay), minus the agents at their usage limit today. With `UMWAYI_ALL_HELPERS=1`
    (set by the container for every slice) and a list of two or more names, every other eligible agent is added after it; a list of
    exactly one name is a deliberate constant and stays that one. With no list the project has not opted in to turns and the result is none."""
    names = [n for n in (listed or ()) if isinstance(n, str)]
    if not names:
        return ()
    gone = draw_gone(root, kind, now)  # G-0707a: the one decider (usage limit, platform limit, cooling, route pause)
    env = os.environ if environ is None else environ
    gone = gone | switched_off(root, names, environ)  # G-0565: an agent whose CLI switch is off is not drawn from the owner's list either
    extra = [n for n in eligible(root, kind, environ, now) if n not in names] if len(names) >= 2 and str(env.get(ALL_ENV, "")).strip() == "1" else []
    got = tuple(n for n in names + extra if n not in gone)
    return tuple(standby_keep(root, got, environ, now)) if kind == "builder" else got  # Q-1933: the standby helper is no builder


def all_eligible(root, kind, environ=None) -> tuple:
    """G-0504: with `UMWAYI_ALL_HELPERS=1` every eligible agent of `kind`, in file order, for a project that gave the panel no list; else none
    (a run by hand or a test keeps the last approved goal's names)."""
    env = os.environ if environ is None else environ
    return tuple(eligible(root, kind, environ)) if str(env.get(ALL_ENV, "")).strip() == "1" else ()


STARVE_TICKS = 6  # G-0677u: a helper last seated this many seats of the kind ago (or more) goes first, whatever its window use
LINE_AGED = "Draw: %s goes first for the %s seat: it last held one %d seats ago (aging, so no helper waits for ever)."


def aged(root, kind, helpers, kept=None) -> list:
    """G-0677u (e2e 32: the Claude Code builder ran once with success and was never drawn again, because the draw sorts by runs in the window
    and its guide and judge runs kept its count high). The proven fix of a fair scheduler is aging: a helper that waited long enough runs
    next. Returns the helpers of `helpers` (words) that held a seat of `kind` before but not for STARVE_TICKS seats, most waiting first. A
    helper never seated is not here (the rate order and the tie by seat already put it first), nor is `kept` (the reserve rule). Pure but
    for one read of the rotation record; never raises."""
    try:
        ticks = rolerotation.used(root, kind)
        if not ticks:
            return []
        newest = max(ticks.values())
        lag = {h: newest - ticks[h] for h in dict.fromkeys(helpers) if h in ticks and h != kept}
        return sorted((h for h, n in lag.items() if n >= STARVE_TICKS), key=lambda h: (-lag[h], h))
    except Exception:  # noqa: BLE001
        return []


def _short_state(root, kind, names, helper_of) -> tuple:
    """G-0710c: (short, helpers free, last agent). The SHORT case: the free agents of `names` are all of one helper (the helper rule needs a
    second helper to rotate to, and the one that held the seat last may not sit twice), because the others are at a usage limit, failing,
    switched off or not signed in. The last agent is the one that held ANY seat of `kind` most recently (`rolerotation.used_agents`)."""
    names = list(names)
    helpers = {helper_of(n) or "" for n in names}
    ticks = rolerotation.used_agents(root, kind)
    last = max(ticks, key=ticks.get) if ticks else None
    last_helper = helper_of(last) if last is not None else None
    short = bool(names) and (len(helpers) == 1 or (last_helper is not None and helpers == {last_helper}))
    return short, len(helpers), last


def short_line(root, kind, names, helper_of) -> str | None:
    """G-0710c: the one fixed line that says the draw of `kind` is in the SHORT case (`helpers short: 1 helper free for the builder seat ...,
    drawing by agent`), or None in the normal case (other helpers first, one agent per helper). Pure but for one read of the record."""
    short, n, _last = _short_state(root, kind, names, helper_of)
    if not short:
        return None
    return LINE_SHORT % (n, "" if n == 1 else "s", kind)


LINE_SHORT = "Draw: helpers short: %d helper%s free for the %s seat (a seat needs 2 helpers to rotate by helper), drawing by agent."


def lru(root, kind, names, helper_of) -> list:
    """`names` in the draw's order (G-0546, `umwayi/headroom.py`): the helper with the fewest runs per hour of its own usage window first, a
    tie by the helper that held a seat of `kind` longest ago (a helper never seated first), then the order of `names`. With three or more
    helpers the one with the most runs goes last while another has less than 70 percent of its count. `helper_of`: agent name -> helper word.
    G-0710c: inside one helper the agent that held a seat of `kind` longest ago goes first (never seated first), so a helper with five
    agents rotates over all five. In the SHORT case (`_short_state`: every free agent is of one helper) the draw is by agent alone and the
    agent that held the seat last goes last."""
    names = list(names)
    atick = rolerotation.used_agents(root, kind)
    short, _n, last = _short_state(root, kind, names, helper_of)
    if short:
        return sorted(names, key=lambda n: (n == last, atick.get(n, -1), names.index(n)))
    ticks = rolerotation.used(root, kind)
    helpers, kept, _n = headroom.order(root, [helper_of(n) or "" for n in names], ticks)
    runs = headroom.counts(root, helpers)
    rank, place, prev = {}, -1, None
    for h in helpers:  # helpers that tie on rate and last seat share a place, so the order of `names` decides between their agents
        if h == kept:
            rank[h] = len(helpers) + 1
            continue
        key = (headroom.rate(runs.get(h, 0), h), ticks.get(h, -1))
        if key != prev:
            place, prev = place + 1, key
        rank[h] = place
    old = aged(root, kind, helpers, kept) if all(h in ticks for h in helpers if h != kept) else []  # G-0680g: a helper never seated goes before any aged one (every helper holds one seat before a repeat)
    for i, h in enumerate(old):  # G-0677u: aging goes before the rate order, the one that waited longest first
        rank[h] = i - len(old)
    return sorted(names, key=lambda n: (rank.get(helper_of(n) or "", 0), atick.get(n, -1), names.index(n)))


def swap_order(root, kind, names, helper_of, old) -> list:
    """G-0710c: the agents that may take `kind` over from `old` (which stopped), in the draw's order: agents of another helper first (they spread the
    load and the limits), then other agents of the helper of `old` (the SHORT case; a usage limit has already benched every sibling that shares
    its quota, `draw_gone`). Never `old` itself."""
    rest = [n for n in names if n != old]
    ordered = lru(root, kind, rest, helper_of)
    mine = helper_of(old)
    return [n for n in ordered if helper_of(n) != mine] + [n for n in ordered if helper_of(n) == mine]


# G-0583 (guide G-0383 point 7, owner: the free Bedrock credits of US$120 are to be used): the builder draw prefers an agent that spends them.
# The rule is a weighted round robin of 1 to 1, the way a fair share scheduler gives two queues a weight and takes from each in turn: while the
# credit stop is clear, the drawn builders alternate between the Bedrock agents and every other agent. The first builder of a slice is a Bedrock
# one. Each side keeps the order `lru` gave it. The turn comes from the rotation record (the builder drawn last): after a Bedrock builder the
# next is another one, after another one the next is a Bedrock one. No randomness, no clock: the same record gives the same order.
BEDROCK_WEIGHT = 1  # Bedrock builders drawn for each builder of any other kind while the credit stop is clear
LINE_BEDROCK = "Draw: builder order: Bedrock agents and the others alternate while the Bedrock credits are not at their stop; %s comes first."
LINE_NO_BEDROCK = "Draw: builder order: the Bedrock credits are at their stop or unread, so no Bedrock preference."


def bedrock_names(root) -> frozenset:
    """The agent names of the project that spend the Bedrock credits: the Bedrock and Aider on Bedrock platforms, and an OpenCode row on the
    provider `amazon-bedrock` (the same rule as `bedrockgate.spent_uu_since`). Empty when the agents file cannot be read."""
    try:
        from umwayi import agents, bedrockgate
        return frozenset(a.name for a in agents.load(Path(root))
                         if a.platform in bedrockgate.PLATFORMS or (a.platform == bedrockgate.HARNESS_PLATFORM
                                                                    and getattr(a, "provider", None) == bedrockgate.HARNESS_PROVIDER))
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, ImportError):
        return frozenset()


ROUTE_PAUSE_FILE = ".umwayi/bedrock-route-pause.json"  # G-0706a (NEW-A-01, NEW-C-01): the deadline of a throttled Bedrock route, shared by every loop process of the root


def route_pause_read(root) -> tuple:
    """`(until, level)` of the shared Bedrock route pause: the return epoch (0 when none or cleared) and how many pauses followed each other with no
    answer 200 between them. Reads only; unreadable: `(0, 0)`."""
    try:
        data = json.loads((Path(root) / ROUTE_PAUSE_FILE).read_text(encoding="utf-8"))
        until, level = data.get("until"), data.get("level")
        ok = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0  # noqa: E731
        return (until if ok(until) else 0, level if ok(level) else 0)
    except (OSError, ValueError, AttributeError, TypeError):
        return (0, 0)


def route_pause_write(root, until, level) -> bool:
    try:
        path = Path(root) / ROUTE_PAUSE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps({"until": int(until), "level": int(level)}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def route_paused(root, now=None) -> bool:
    """True while a Bedrock route pause runs: its deadline is later than `now`. Reads only."""
    return route_pause_read(root)[0] > (time.time() if now is None else now)


def route_paused_names(root, now=None) -> frozenset:
    """G-0706a (NEW-A-01, e2e37 lines 422 and 458: two goals drew Bedrock builders while the route was paused for 30 minutes and sat still): the
    Bedrock agents are out of every draw while the route pause runs; the other platforms build. Empty when no pause runs."""
    return bedrock_names(root) if route_paused(root, now) else frozenset()


BEDROCK_JUDGES = "bedrock-judges"  # n56 (owner 2026-12-30): the CLI switch (off by default) that lets the Bedrock reader rows sit as judges
JUDGE_FAMILIES = ("gpt-oss", "qwen", "kimi", "glm", "gemma", "minimax", "nova-2-lite")  # the owner's allowed model families for a Bedrock judge (nothing Legacy; nova-pro, ergo and nova-lite are not in it)
JUDGE_MAX_OUTPUT_MICROS = 2_500_000  # the builder price rule: output at most US$2.50 per 1M tokens (the same number as `bedrockgate.WORST_MICROS_PER_MTOK`, a test holds them equal)


def bedrock_reader(agent) -> bool:
    """True for an OpenCode row on the provider `amazon-bedrock` (the rows that spend the Bedrock credits through the proxy)."""
    return getattr(agent, "platform", None) == "opencode" and getattr(agent, "provider", None) == "amazon-bedrock"


BEDROCK_HELPER = "bedrock-opencode"  # n57: the helper key of the Bedrock OpenCode route (the CLI switch name, `clienable.ROUTE_CLI`)


def helper_key(agent):
    """n57 (owner 2026-12-30): the helper an agent row counts as on a panel and in the helper marks: its platform word, except an OpenCode row on
    the provider `amazon-bedrock`, which is its own helper `bedrock-opencode` (another login and another quota than OpenCode). None for no platform."""
    return BEDROCK_HELPER if bedrock_reader(agent) else getattr(agent, "platform", None)


def _bare_model(model) -> str:
    m = model if isinstance(model, str) else ""
    return m.split("/", 1)[1] if m.startswith("amazon-bedrock/") else m


def bedrock_model_word(model, prices=None) -> str | None:
    """n56: None when `model` may judge on the Bedrock route, else a fixed word: `model_out` (not an allowed family, Anthropic or Legacy), `price_over`
    (output price above US$2.50 per 1M tokens) or `price_unknown` (no list price, so it cannot be proven cheap). The price table is
    `bedrockgate.LIST_MICROS_PER_MTOK`, the one table the builder rule uses (`prices` replaces it in a test)."""
    from umwayi import bedrockgate
    bare = _bare_model(model)
    if not bare or routeplatform.bedrock_refused(bare) or not any(t.startswith(JUDGE_FAMILIES) for t in bare.lower().split(".")):
        return "model_out"
    table = bedrockgate.LIST_MICROS_PER_MTOK if prices is None else prices
    price = table.get(bare)
    if price is None:
        return "price_unknown"
    return "price_over" if price[1] > JUDGE_MAX_OUTPUT_MICROS else None


def bedrock_credit(root, today=None) -> tuple:
    """(clear, left UU or None): `clear` is True when the credit reading exists and the credits are above the 5 percent stop (`bedrockgate.check`). Reads
    `credits.yaml` and the ledger of the root; no network, no AWS call. A fault gives (False, None)."""
    try:
        from umwayi import bedrockgate, budget, credits
        day = today or time.strftime("%Y-%m-%d", time.gmtime())
        readings, ledger, names = credits.read(Path(root)), budget.read_ledger(Path(root)), budget.harness_names(Path(root))
        got = bedrockgate.status(readings, ledger, day, names)
        return bedrockgate.check(readings, ledger, day, names) is None, (got[0] if got else None)
    except Exception:  # noqa: BLE001
        return False, None


def bedrock_judge_words(root, loaded=None, environ=None, today=None, prices=None) -> dict:
    """n56 (owner 2026-12-30, Q-1977 item 2): {name: word} of the Bedrock reader rows that may NOT sit as judges now. A row on the Bedrock OpenCode
    route is a judge only when ALL hold: it is read only (`read_only: true`; else `not_read_only`), the owner switch `bedrock-judges` is on (off by
    default, `clienable`; else `cli_off`), its model is allowed and its output price is at most US$2.50 per 1M (`bedrock_model_word`: `model_out`,
    `price_over`, `price_unknown`) and the credits are above the 5 percent stop (`credit_floor`, which also covers no reading). A paused route is not
    decided here: `route_paused_names` closes it in `draw_gone`. A row that is no Bedrock OpenCode row is never named. Never raises; an unreadable
    agents file names none."""
    try:
        if loaded is None:
            from umwayi import agents
            loaded = agents.load(Path(root))
        rows = [a for a in loaded if bedrock_reader(a)]
        if not rows:
            return {}
        on = clienable.is_on(BEDROCK_JUDGES, environ)
        clear = None
        out = {}
        for a in rows:
            if not on:
                out[a.name] = "cli_off"
            elif getattr(a, "read_only", False) is not True:
                out[a.name] = "not_read_only"
            else:
                word = bedrock_model_word(getattr(a, "model", None), prices)
                if word is None:
                    if clear is None:
                        clear = bedrock_credit(root, today)[0]
                    word = None if clear else "credit_floor"
                if word:
                    out[a.name] = word
        return out
    except Exception:  # noqa: BLE001
        return {}


def bedrock_judge_supply(root, loaded=None, environ=None, today=None) -> tuple | None:
    """n56: (rows, cheapest model, credits left UU or None, voices) of the Bedrock reader rows that can judge now, or None when the switch is off or none
    can. The cheapest model has the lowest output price in `bedrockgate.LIST_MICROS_PER_MTOK`; voices are the different models among the rows (the panel counts the route as its own helper `bedrock-opencode`, n57). A paused route leaves none. Never raises."""
    try:
        if not clienable.is_on(BEDROCK_JUDGES, environ):
            return None
        if loaded is None:
            from umwayi import agents
            loaded = agents.load(Path(root))
        from umwayi import bedrockgate
        closed = set(bedrock_judge_words(root, loaded, environ, today)) | set(route_paused_names(root))
        rows = [a for a in loaded if bedrock_reader(a) and a.name not in closed]
        if not rows:
            return None
        cheap = min((_bare_model(a.model) for a in rows), key=lambda m: (bedrockgate.LIST_MICROS_PER_MTOK.get(m, (0, 10**9))[1], m))
        return len(rows), cheap, bedrock_credit(root, today)[1], len({_bare_model(a.model) for a in rows})
    except Exception:  # noqa: BLE001
        return None


def bedrock_clear(root, today=None) -> bool:
    """True only when a credit reading exists and the Bedrock credits are above the 5 percent stop (`bedrockgate.check` says None). No reading,
    a broken file or a stop gives False: nothing is preferred then. Reads files of the root; no network, no AWS call."""
    try:
        if route_paused(root):
            return False  # G-0706a (NEW-A-01): no Bedrock preference while the route is paused
        from umwayi import bedrockgate, budget, credits
        day = today or time.strftime("%Y-%m-%d", time.gmtime())
        return bedrockgate.check(credits.read(Path(root)), budget.read_ledger(Path(root)), day, budget.harness_names(Path(root))) is None
    except Exception:  # noqa: BLE001  a reading that cannot be made means no preference
        return False


def prefer_bedrock(names, last_agent, bedrock, clear) -> list:
    """`names` (the builders, already in the `lru` order) in the weighted round robin order: Bedrock agents and the others alternate, the side
    whose turn it is first. The turn is the opposite of the side of `last_agent`, the builder drawn last (none: Bedrock first). Within a side
    the order stays, except that the Bedrock agents rotate to start after `last_agent`, so the same Bedrock agent is not drawn again and again.
    When `clear` is False, or there is no Bedrock agent or no other agent, `names` is returned as it is. `bedrock`: a set of names; `clear`: a
    bool, both injected, so the same record gives the same order."""
    names = list(names)
    mine = [n for n in names if n in bedrock]
    rest = [n for n in names if n not in bedrock]
    if not clear or not mine or not rest:
        return names
    if last_agent in mine:  # the next Bedrock agent after the one drawn last, in the order of the list
        at = mine.index(last_agent)
        mine = mine[at + 1:] + mine[:at + 1]
    first, second = (mine, rest) if last_agent not in bedrock else (rest, mine)
    weights = (BEDROCK_WEIGHT, 1) if first is mine else (1, BEDROCK_WEIGHT)
    out = []
    while first or second:
        for side, w in ((first, weights[0]), (second, weights[1])):
            out.extend(side[:w])
            del side[:w]
    return out


def mark(root, kind, helper, agent=None) -> bool:
    """The helper now holds a seat of `kind`: it is the most recently used one. G-0686d (R3-09): `agent` is the name drawn, kept for the day so
    the slice summary can say which agent held a seat, not which helper."""
    return bool(helper) and rolerotation.mark_used(root, kind, [helper], [agent] if isinstance(agent, str) and agent else [])


# Q-1933 (owner YES 2026-12-29; e2e56: builders spent the codex and copilot usage windows, one agent in one helper was free for the judge seats and
# pull request 608 never got its second judge). Builders and judges draw from the same helper accounts, so a builder draw can use up the judges.
# The builder draw holds one judge-capable helper back, the way a Slurm reservation keeps nodes for a later job or a Lease standby keeps a
# replica ready: the held helper stays in the tester, guide, check and judge draws. It is held only while a judge is needed (a plan waits for
# its vote, or a task is in review) and the loop is not draining. The quorum of two judges is not changed.
STANDBY_ENV = "UMWAYI_STANDBY_JUDGE"  # `0` switches the hold off
STANDBY_AT = 3  # hold from this many judge-capable free helpers (outside the authors' helpers) downwards: one builder draw would leave 2 or fewer
STANDBY_AGENTS = 2  # the held helpers carry at least this many judge agents (the quorum), so a helper with one judge agent is held with a second
LINE_STANDBY = ("Draw: %s is held back from the builder draw for task %s: it keeps a judge seat free "
                "(%d judge-capable helpers free, a plan or pull request needs 2 judges).")
_DRAINING = threading.Event()
_STANDBY_SAID: set = set()  # (root, task, helper) said in this process
_NEED_MEMO: dict = {}  # root -> (monotonic time, answer): the goal records are read at most once in 3 seconds
NEED_MEMO_S = 3.0
# N39 (audit of e56: a stale in-review task kept the hold on for a whole run). A hold is a lease that must be renewed: it lasts one slice with
# the same judges waited for, then it expires, the way a Kubernetes Lease holder is dropped when its renewTime is not renewed. The slice is
# `gapfeed.DEFAULT_SLICE_S` (the e2e slice, 2600 s; a test pins the two together). A new vote wanted (another plan or task) renews it.
STANDBY_MAX_S = 2600
LINE_STANDBY_END = "Draw: the judge hold ends: no vote came in %d s, so the held helper is free for builders again."
_HOLD: dict = {}  # root -> (what is waited for, monotonic time it began): N39
_RELEASED: dict = {}  # root -> the began time of the hold that ran out, said once in standby_lines


def release_standby() -> None:
    """The loop is draining (SIGUSR1): nothing is held back any more. Pure flag; never raises."""
    _DRAINING.set()


def reset_standby() -> None:
    """N39: a loop run begins: the drain flag, the hold clocks and the memo are cleared (`goalloop.run_loop`). Never raises."""
    _DRAINING.clear()
    _HOLD.clear()
    _RELEASED.clear()
    _NEED_MEMO.clear()


def _wait_for(root, found):
    """The tasks in `found` that have an open pull request now (the filter of `goal._in_review`: `goalpr.split_by_open_pr`). A list that cannot be
    read, a repo that is not on GitHub or any fault keeps every task, so a fault never drops a vote that is wanted. Never raises."""
    try:
        from umwayi import goalpr, goalpush
        repo = goalpush.origin_repo(root)
        heads = goalpr.open_heads(repo) if repo else None
        return goalpr.split_by_open_pr(root, found, heads)[0]
    except Exception:  # noqa: BLE001
        return list(found)


def standby_need(root) -> tuple:
    """(needed, author agents): True when a judge vote is wanted now, that is a plan of a goal waits for the panel (its guide is the author) or a
    task of a goal is in review with a pull request open now (its builder is the author; N39: the filter of `goal._in_review`). It turns False after
    `STANDBY_MAX_S` with the same votes waited for. Reads the goal records only. A record that cannot be read gives (False, empty): no hold, so a
    fault never keeps a builder back."""
    try:
        t = time.monotonic()
        memo = _NEED_MEMO.get(str(root))
        if memo is not None and t - memo[0] < NEED_MEMO_S:
            return memo[1]
        from umwayi import goalstate as gs
        plans, authors, found = set(), set(), []
        for goal in gs.list_goals(root):
            try:
                g = gs.read_goal(root, goal)
            except UmwayiError:
                continue
            if g.get("stopped"):
                continue
            plan = g.get("plan")
            if plan is not None and plan.get("answer") is None and not g.get("approved") and not g.get("refused"):
                plans.add(goal)
                if g.get("guide"):
                    authors.add(g["guide"])
            for task in gs.list_tasks(root, goal):
                try:
                    if gs.read_task(root, goal, task)["state"] == "in review":
                        found.append((goal, task))
                except UmwayiError:
                    continue
        kept = _wait_for(root, found) if found else []
        for goal, task in kept:
            authors.add(gs.builder_of(root, goal, task))
        need = bool(plans or kept)
        key = str(root)
        if need:
            what = (frozenset(plans), frozenset(kept))
            began = _HOLD.get(key)
            if began is None or began[0] != what:
                began = _HOLD[key] = (what, t)
                _RELEASED.pop(key, None)
            if t - began[1] >= STANDBY_MAX_S:
                _RELEASED[key] = began[1]
                need, authors = False, set()
        else:
            _HOLD.pop(key, None)
            _RELEASED.pop(key, None)
        got = (need, {a for a in authors if a})
        _NEED_MEMO[key] = (t, got)
        return got
    except Exception:  # noqa: BLE001
        return False, set()


def standby_helpers(root, environ=None, now=None) -> list:
    """The helpers (platform words) held back from the builder draw now, in order; empty when nothing is held. The judge-capable free helpers are
    those with an agent in `eligible(root, "judge")`, without the helper of an author. From `STANDBY_AT` such helpers downwards, the one with the
    most judge agents is held (a tie: the least used in its window, then its name), and another one while the held agents are fewer than
    `STANDBY_AGENTS`. Never raises."""
    try:
        env = os.environ if environ is None else environ
        if str(env.get(STANDBY_ENV, "")).strip() == "0" or _DRAINING.is_set():
            return []
        need, authors = standby_need(root)
        if not need:
            return []
        from umwayi import agents
        loaded = agents.load(Path(root))
        plat = {a.name: a.platform for a in loaded}
        mine = {plat.get(a) for a in authors}
        by: dict = {}
        for n in _eligible(root, JUDGE, environ, now):
            if plat.get(n) and plat[n] not in mine:
                by.setdefault(plat[n], []).append(n)
        if not by or len(by) > STANDBY_AT:
            return []
        runs = headroom.counts(root, list(by))
        ranked = sorted(by, key=lambda h: (-len(by[h]), runs.get(h, 0), h))
        held, agents_held = [], 0
        for h in ranked:
            if agents_held >= STANDBY_AGENTS:
                break
            held.append(h)
            agents_held += len(by[h])
        return held
    except Exception:  # noqa: BLE001
        return []


def standby_keep(root, names, environ=None, now=None) -> list:
    """`names` (builder candidates) without the agents of the held helpers (`standby_helpers`). When no other builder is free the list is empty and the
    task waits, as it does when every helper is at its limit: a plan or pull request that waits for its judges is nearer to done than a new build,
    and the hold ends when the need ends (`standby_need`) or the loop drains. Never raises."""
    names = list(names)
    try:
        held = standby_helpers(root, environ, now)
        if not held or not names:
            return names
        from umwayi import agents
        plat = {a.name: a.platform for a in agents.load(Path(root))}
        return [n for n in names if plat.get(n) not in held]
    except Exception:  # noqa: BLE001
        return names


def standby_lines(root, task, environ=None, now=None) -> list:
    """One line for each held helper that has a free builder agent the draw skipped, once per task and helper in this process. `task` is the
    label of the task (or of the plan) the draw is for. Never raises."""
    try:
        held = standby_helpers(root, environ, now)
        began = _RELEASED.get(str(root))
        if not held and began is not None:
            key = (str(root), "end", began)
            if key in _STANDBY_SAID:
                return []
            _STANDBY_SAID.add(key)
            return [LINE_STANDBY_END % STANDBY_MAX_S]
        if not held:
            return []
        from umwayi import agents
        plat = {a.name: a.platform for a in agents.load(Path(root))}
        have = {plat.get(n) for n in _eligible(root, "builder", environ, now)}
        free = len({plat.get(n) for n in _eligible(root, JUDGE, environ, now)} - {None})
        out = []
        for h in held:
            key = (str(root), str(task), h)
            if h in have and key not in _STANDBY_SAID:
                _STANDBY_SAID.add(key)
                out.append(LINE_STANDBY % (h, task, free))
        return out
    except Exception:  # noqa: BLE001
        return []
