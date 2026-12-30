"""G-0659 (owner 2026-12-25): which agents of the roster worked in this slice without a fault, with proof.

Every helper run of a slice leaves one line in `.umwayi/agent-results.jsonl`: the slice id, the agent, the role, one outcome word,
the seconds. The loops are separate programs, so the file is append only: one `os.write` on an `O_APPEND` descriptor, which the
system keeps whole for a line this short. A run that looked fine at its exit and failed later (no commit, no verdict) adds an
`amend` line: it turns the latest `ok` of that agent and role into the failure word. At the slice end `table` reads the lines of
the slice and `render` prints one row per agent that ran, then a final line that counts agents without a fault, with faults and
that did not run. Fixed words and numbers only: never a reply, a topic, a token or an account. No network, no subprocess."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

FILE = ".umwayi/agent-results.jsonl"
DIR = ".umwayi/agent-results"
SLICE_FILE = ".umwayi/judges-out-slice.json"  # the slice stamp is kept by deploy/judgeslice.py; read here as data
OK = "ok"
CAUSES = ("no_commit", "exit_nonzero", "usage_limit", "timeout", "refused", "unclear", "helper_denied", "sign_in", "slow_start", "busy", "rule_refused", "session_corrupt", "session_busy", "interrupted", "approval_policy")  # Q-1875: a run set to ask a person for approval  # E39-44: busy = the run ended well, its end record met the logbook lock
ROLES = ("builder", "tester", "guide", "judge", "reader")
MAX_LINE = 400
MAX_READ = 4 * 1024 * 1024  # a file past this is read from its tail only
LAST_MAX = 60
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_ROLE_ALIAS = {"check": "reader"}


def slice_id(root) -> str:
    """The stamp of the running slice, or `none` when it cannot be read."""
    try:
        data = json.loads((Path(root) / SLICE_FILE).read_text(encoding="utf-8"))
        return str(data.get("slice") or "none")[:40]
    except (OSError, ValueError, AttributeError, TypeError):
        return "none"


def _role(role) -> str:
    role = _ROLE_ALIAS.get(str(role), str(role))
    return role if role in ROLES else "reader"


def record(root, agent, role, outcome, seconds=0, amend=False, slice_stamp=None) -> bool:
    """Append one run line. `outcome` is `ok` or a word of CAUSES (anything else is `unclear`). True when the line was written.
    Never raises: a record never breaks a run."""
    try:
        if not isinstance(agent, str) or not _NAME.fullmatch(agent):
            return False
        word = outcome if outcome == OK or outcome in CAUSES else "unclear"
        secs = int(seconds) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds >= 0 else 0
        line = {"s": slice_stamp if slice_stamp is not None else slice_id(root), "a": agent, "r": _role(role), "o": word, "t": min(secs, 10 ** 6)}
        if amend:
            line["m"] = 1
        data = (json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        if len(data) > MAX_LINE:
            return False
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        return True
    except Exception:  # noqa: BLE001
        return False


def read(root, slice_stamp=None) -> list:
    """The runs of the slice, in order, with the amend lines applied. Unreadable lines are skipped."""
    want = slice_stamp if slice_stamp is not None else slice_id(root)
    try:
        raw = (Path(root) / FILE).read_bytes()[-MAX_READ:]
    except OSError:
        return []
    runs = []
    for text in raw.decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(text)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("s") != want or not isinstance(d.get("a"), str):
            continue
        item = {"a": d["a"], "r": _role(d.get("r")), "o": d.get("o") if d.get("o") == OK or d.get("o") in CAUSES else "unclear",
                "t": d.get("t") if isinstance(d.get("t"), int) else 0}
        if d.get("m") == 1:
            for old in reversed(runs):
                if old["a"] == item["a"] and old["r"] == item["r"] and old["o"] == OK:
                    old["o"] = item["o"]
                    old["t"] = max(old["t"], item["t"])
                    break
            else:
                runs.append(item)
            continue
        runs.append(item)
    return runs


def slow_starts(root) -> dict:
    """G-0716r (E42-01): agent name -> how many judge runs of it ended as `slow_start`, over every slice the file still holds (the tail of at
    most MAX_READ bytes). An amend line is no run. Unreadable lines are skipped; an unreadable file reads as none. Never raises."""
    found = {}
    try:
        raw = (Path(root) / FILE).read_bytes()[-MAX_READ:]
        for text in raw.decode("utf-8", "replace").splitlines():
            try:
                d = json.loads(text)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("o") == "slow_start" and d.get("r") == "judge" and d.get("m") != 1 and isinstance(d.get("a"), str):
                found[d["a"]] = found.get(d["a"], 0) + 1
    except Exception:  # noqa: BLE001
        return {}
    return found


def rule_refused_before(root) -> set:
    """G-0717z (E44-13, e2e44: four u-bedrock-read-* judges were refused by `agent run` for want of a Yes rule, one run each, 1.5 s): the names of the agents whose
    judge run ended as `rule_refused` in an EARLIER slice than the running one (the file keeps the tail of at most MAX_READ bytes). Such an agent is refused
    again until the owner's rule changes, so the draw seats it last. An amend line is no run. Never raises."""
    found = set()
    try:
        now = slice_id(root)
        raw = (Path(root) / FILE).read_bytes()[-MAX_READ:]
        for text in raw.decode("utf-8", "replace").splitlines():
            try:
                d = json.loads(text)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("o") == "rule_refused" and d.get("r") == "judge" and d.get("m") != 1 and d.get("s") != now \
                    and isinstance(d.get("a"), str):
                found.add(d["a"])
    except Exception:  # noqa: BLE001
        return set()
    return found


def rule_refused_now(root) -> list:
    """G-0717z: the agents whose judge run ended as `rule_refused` in the running slice, in the order of their first run. Never raises."""
    try:
        seen = []
        for r in read(root):
            if r["r"] == "judge" and r["o"] == "rule_refused" and r["a"] not in seen:
                seen.append(r["a"])
        return seen
    except Exception:  # noqa: BLE001
        return []


def join_ledger(runs, ledger_runs) -> list:
    """G-0717z (E44-35, e2e44: the table said `did not run` for u-muse-build, u-hermes-build and u-opencode, whose `Run ... builder u-muse-build 37 s` lines stood a few lines
    above): `ledger_runs` is [(agent, role, seconds)] of the runs the budget ledger holds for the slice. The records of `runs` are written under the agent the loop
    named when the run ended, the ledger under the agent that was reserved and started, and the two differ when a builder was rotated or swapped. An agent of
    the ledger that has no record under its own name gets one run line, outcome ok (its real outcome sits in the record of the other name). Pure; `runs` is kept."""
    out = list(runs)
    have = {r["a"] for r in out}
    for agent, role, seconds in ledger_runs:
        if isinstance(agent, str) and _NAME.fullmatch(agent) and agent not in have:
            out.append({"a": agent, "r": _role(role), "o": OK, "t": seconds if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds >= 0 else 0})
            have.add(agent)
    return out


def table(runs, roster) -> dict:
    """`roster` is a list of (name, platform). Returns rows (agents that ran, in roster order, then names outside the roster),
    `idle` (roster names that did not run), `clean` and `faulty` (names). An agent is without a fault when it ran and no run failed."""
    plat = {n: p for n, p in roster}
    order = [n for n, _p in roster]
    rows = {}
    for r in runs:
        row = rows.setdefault(r["a"], {"agent": r["a"], "platform": plat.get(r["a"], "unknown"), "roles": [], "runs": 0, "ok": 0, "fail": {}, "last": ""})
        row["runs"] += 1
        if r["r"] not in row["roles"]:
            row["roles"].append(r["r"])
        if r["o"] == OK:
            row["ok"] += 1
        else:
            row["fail"][r["o"]] = row["fail"].get(r["o"], 0) + 1
            row["last"] = f"{r['r']} {r['o']} after {r['t']} s"[:LAST_MAX]
    names = [n for n in order if n in rows] + sorted(n for n in rows if n not in order)
    out = [rows[n] for n in names]
    return {"rows": out, "idle": [n for n in order if n not in rows],
            "clean": [x["agent"] for x in out if not set(x["fail"]) - {"busy"}],  # E39-44: a busy run is no fault of the agent
            "faulty": [x["agent"] for x in out if set(x["fail"]) - {"busy"}]}


def render(tab) -> list:
    """The lines of the table: a title, one row per agent that ran, the idle names, the final count line."""
    lines = ["Agent results", "| agent | platform | roles | runs | ok | failures | last problem |", "|---|---|---|---|---|---|---|"]
    for r in tab["rows"]:
        fails = ", ".join(f"{w} {n}" for w, n in sorted(r["fail"].items())) or "none"
        lines.append(f"| {r['agent']} | {r['platform']} | {', '.join(r['roles'])} | {r['runs']} | {r['ok']} | {fails} | {r['last'] or 'none'} |")
    if not tab["rows"]:
        lines.append("| none ran | | | 0 | 0 | none | none |")
    if tab["idle"]:
        why = tab.get("why") or {}  # G-0681e (e2e33 C11): one cause word per agent that did not run (set by the driver), so a silent list says why
        if not any(why.get(n) for n in tab["idle"]):
            lines.append("Did not run: " + ", ".join(tab["idle"]) + ".")
        else:  # G-0686d (R3-09, e2e 34: one 3 KB line): the counts per cause first, then the names of each cause once
            groups = {}
            for n in tab["idle"]:
                groups.setdefault(why.get(n) or "no cause known", []).append(n)
            lines.append(f"Did not run: {len(tab['idle'])} agents. By cause: " + ", ".join(f"{c} {len(v)}" for c, v in groups.items()) + ".")
            lines += [f"Did not run, {c}: " + ", ".join(v) + "." for c, v in groups.items()]
    lines.append(f"{len(tab['clean'])} agents ran without a fault, {len(tab['faulty'])} with faults, {len(tab['idle'])} did not run."
                 + (f" Without a fault: {', '.join(tab['clean'])}." if tab["clean"] else "")
                 + (f" With faults: {', '.join(tab['faulty'])}." if tab["faulty"] else ""))
    return lines


def write_file(root, lines, date) -> bool:
    """Add the table of this slice to `.umwayi/agent-results/DATE.md` (a day's slices follow each other). Never raises."""
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)):
            return False
        path = Path(root) / DIR / f"{date}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        body = f"## Slice {slice_id(root)}\n\n" + "\n".join(lines) + "\n\n"
        fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, body.encode("utf-8"))
        finally:
            os.close(fd)
        return True
    except Exception:  # noqa: BLE001
        return False


def slice_lines(root, roster) -> list:
    """The table lines of the running slice."""
    return render(table(read(root), roster))
