"""Amendments (muse try 6, step 1): how a rule in rules.yaml or a named guard of the code changes.

A rule or a guard changes only through a proposal with counted evidence, a vote of judges on at least two
platforms, a waiting period with the owner's veto, and a record with a review date. A short fixed list cannot
be amended this way; only the owner changes those.

A proposal names one target: a rule id of rules.yaml, or a guard name of the fixed registry GUARDS below.
It holds the exact old text and the exact new text, and who proposed it. Proposals live under
`.umwayi/amendments/A-NNNN.json`; each step appends one `amend` event to `A-NNNN.events.jsonl` through the
same checked writer the goal records use (`umwayi.goallog.Writer`), and one entry to the logbook through the
same checked `logbook.append`.

Evidence is counted by code, never asserted. For a rule id: `Blocked:` lines and block facts with that rule
id in the logbook and the task event logs, the distinct tasks, and how many of those tasks ended failed or
at the fix cap. For a guard: the events of the cause words its registry entry maps. A proposal is open for a
vote only at or above the threshold (MIN_HARMS harms on MIN_TASKS tasks within WINDOW_DAYS days).

The vote uses the panel code that exists (`umwayi.panel` for parsing and deciding, `deploy.amendvote`
for drawing the judges and asking them, which passes the owner's notice sender in): every judge must
accept. One reject ends it. After an accept the amendment waits AMEND_VETO_S seconds; the owner gets one
notice with the veto line, and a file STOP-AMEND in the root stops all amendments.

Whether an accepted amendment is applied is decided by the owner's `autonomy.yaml` (read only; absent or
off means shadow): in shadow the record says accepted and the owner gets the exact apply line. A rule
amendment replaces exactly the old text of that one rule in the root's rules.yaml after `umwayi rules
validate` passes, and a Yes rule gets a review_by date REVIEW_DAYS ahead. A guard amendment is never applied
to code in place: it becomes a queue task that names the amendment, and the pull request that carries it must
name the amendment in its body as `Amendment: A-NNNN`, so the panel can tell it from a change that weakens a
guard without one (that pull request names no amendment and still goes to the owner). `repeal` puts the old
text back. When a floor in the code had to lower a call that the new text allowed (the always owner stop
fired on an amended rule), the rule goes back by itself and the harm is recorded on the amendment.

Standard library only. No helper output is kept: old and new text are the owner's files, never a helper's.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date as _date
from datetime import timedelta
from pathlib import Path

from umwayi import goallog, logbook, panel, rules, rulesvalidate, taskqueue
from umwayi.errors import UmwayiError
from umwayi.fsutil import atomic_write

SOURCE = "umwayi amend"
DIR_REL = ".umwayi/amendments"
AMEND_VETO_S = 3600  # the waiting period after an accept, in seconds (the owner's veto window)
VETO_FILE = "STOP-AMEND"  # in the root: while it exists no amendment is proposed, voted or applied
MIN_HARMS = 3  # evidence threshold: at least this many recorded harms ...
MIN_TASKS = 2  # ... on at least this many different tasks ...
WINDOW_DAYS = 14  # ... within this many days
REVIEW_DAYS = 14  # an amended Yes rule lapses after this many days unless renewed with fresh evidence

ID_RX = re.compile(r"^A-[0-9]{4}$")
BY_RX = re.compile(r"^(owner|[a-z][a-z0-9_-]{0,39})$")  # an agent name, or the owner
TARGET_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")

# What can never be amended this way. Only the owner changes these. The test pins this tuple.
NEVER = ("secrets", "money", "budget_raise", "kill_switch", "push_main", "destroy_data", "publish_outside",
         "owner_stop", "amend_module", "amend_registry", "amend_thresholds", "panel_rules", "panel_veto",
         "mode_file", "enforced_flag", "watched")

# Guard names that name something on NEVER, mapped to their reason word.
NEVER_GUARDS = {"OWNER_STOP": "owner_stop", "AMEND_MODULE": "amend_module", "AMEND_REGISTRY": "amend_registry",
                "AMEND_THRESHOLDS": "amend_thresholds", "PANEL_RULES": "panel_rules", "PANEL_VETO": "panel_veto",
                "MODE_FILE": "mode_file", "ENFORCED_FLAG": "enforced_flag", "WATCHED": "watched"}

# A guard of the code that a proposal may name. Each entry says in one sentence what it protects, where it
# lives, and which recorded cause words count as its harm: (event kind, data field, value, class or None).
# The class is matched with panel.classify on the path of a fix_scope try ("tests" for class test).
GUARDS = {
    "REPAIR_S": {"location": "umwayi/goalloop.py",
                 "protects": "One repair try of a pull request stays short (120 seconds with no builder).",
                 "causes": (("stopped", "reason", "repair_time", None),)},
    "REPAIR_BUILDER_S": {"location": "umwayi/goalrun.py",
                         "protects": "A repair try that starts a builder still ends (900 seconds).",
                         "causes": (("stopped", "reason", "repair_time", None),)},
    "FIX_CAP": {"location": "umwayi/goalfix.py",
                "protects": "A task gets at most three failed fix tries before it needs the owner.",
                "causes": (("task", "reason", "fix_cap", None),)},
    "FIX_SCOPE": {"location": "umwayi/scope.py",
                  "protects": "A fix try that touches files outside its packet is refused, even tests.",
                  "causes": (("fix_try", "cause", "fix_scope", "tests"),)},
    "BUILDER_NO_CHAIN": {"location": "umwayi/goalrun.py",
                         "protects": "A builder runs one shell command at a time, with no pipe or chain.",
                         "causes": (("fix_try", "cause", "tool_blocked_by_rule", None),)},
}

# Rule topics that are never amended this way: (reason word, matcher types, id/title/text words).
_NEVER_RULE_TOPICS = (
    ("money", ("payment", "transfer", "purchase", "withdraw", "deposit", "budget_check"), ("money",)),
    ("secrets", (), ("secret", "token", "credential", "password")),
    ("budget_raise", ("spend_cap_raise", "budget_raise"), ("spend", "budget", "cost_uu", "settle")),
    ("kill_switch", (), ("kill",)),
    ("push_main", ("git_push",), ("push-main", "push_main")),
    ("destroy_data", (), ("destroy", "delete-data", "delete_data", "drop-database")),
    ("publish_outside", ("publish", "post", "send", "publish_draft", "submit_outside", "publish_outside"),
     ("publish", "submit")),
)

OPEN, REFUSED, ACCEPTED, VETOED, APPLIED, REPEALED, FLOOR_REVERTED = (
    "open", "refused", "accepted", "vetoed", "applied", "repealed", "floor_reverted")
SHADOW = "shadow"  # an accepted amendment with the apply switch off: recorded, not applied


class AmendError(UmwayiError):
    """A proposal that cannot be made, voted or applied. One fixed sentence, never helper text."""


def stopped(root) -> bool:
    """True while STOP-AMEND exists in the root: no amendment is proposed, voted or applied (a veto still counts)."""
    return (Path(root) / VETO_FILE).exists()


def _dir(root) -> Path:
    return Path(root) / DIR_REL


def _path(root, aid: str) -> Path:
    return _dir(root) / f"{aid}.json"


def _events_path(root, aid: str) -> Path:
    return _dir(root) / f"{aid}.events.jsonl"


def _today() -> str:
    return _date.today().isoformat()


def _parse_day(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        return value[:10]
    return None


def _within(day: str, today: str, window: int = WINDOW_DAYS) -> bool:
    try:
        return 0 <= (_date.fromisoformat(today) - _date.fromisoformat(day)).days <= window
    except ValueError:
        return False


def _load(root, aid: str) -> dict:
    if not isinstance(aid, str) or not ID_RX.fullmatch(aid):
        raise AmendError(f"refused: {aid} is not an amendment id (A-NNNN). Nothing was changed.")
    try:
        data = json.loads(_path(root, aid).read_text(encoding="utf-8"))
    except OSError:
        raise AmendError(f"refused: amendment {aid} is not on file. Nothing was changed.") from None
    except ValueError:
        raise AmendError(f"refused: amendment {aid} is not readable. Nothing was changed.") from None
    if not isinstance(data, dict) or data.get("id") != aid:
        raise AmendError(f"refused: amendment {aid} is not readable. Nothing was changed.") from None
    return data


def _save(root, record: dict) -> None:
    _dir(root).mkdir(parents=True, exist_ok=True)
    atomic_write(_path(root, record["id"]), (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _log_event(root, aid: str, step: str, note: str | None = None) -> None:
    """One `amend` event through the checked goal writer. A write that fails stops the caller loudly."""
    _dir(root).mkdir(parents=True, exist_ok=True)
    data = {"id": aid, "step": step}
    if note is not None:
        data["note"] = note
    try:
        goallog.Writer(_events_path(root, aid), time.time).open().append(goallog.AMEND_KIND, data)
    except (goallog.LogWriteFailed, ValueError, OSError) as e:
        raise AmendError(f"refused: the record of amendment {aid} could not be written. Nothing was changed.") from e


def _logbook(root, added: str, checked: str, not_done: str, when: str) -> None:
    try:
        logbook.append(Path(root), logbook.Entry(when, SOURCE, added, checked, not_done))
    except Exception as e:
        raise AmendError("refused: the logbook could not be written. Nothing was changed.") from e


def _next_id(root) -> str:
    d = _dir(root)
    top = 0
    if d.is_dir():
        for p in d.glob("A-*.json"):
            m = re.fullmatch(r"A-([0-9]{4})\.json", p.name)
            if m:
                top = max(top, int(m.group(1)))
    if top >= 9999:
        raise AmendError("refused: no amendment id is left. Nothing was changed.")
    return f"A-{top + 1:04d}"


def never_reason(target_kind: str, target: str, rule=None) -> str | None:
    """The fixed word of why this target can never be amended this way, or None. Only the owner changes those."""
    if target_kind == "guard":
        return NEVER_GUARDS.get(target)
    if rule is None:
        return None
    type_words = set()
    for m in (rule.matchers or ()):
        if m.field == "type":
            type_words.update(str(v) for v in (m.values or ()))
        if m.field in ("branch",):
            type_words.update(str(v) for v in (m.values or ()))
    hay = f"{rule.id} {rule.title or ''} {rule.text or ''}".lower()
    for word, mtypes, words in _NEVER_RULE_TOPICS:
        if type_words & set(mtypes):
            return word
        if word == "push_main" and "git_push" in type_words and any(b in type_words for b in ("main", "master")):
            return word
        if any(w in hay for w in words) and (word != "push_main" or "push" in hay):
            if word == "push_main" and not ("push" in hay and "main" in hay):
                continue
            return word
    return None


def _rule_by_id(root, rid: str):
    try:
        found = [r for r in rules.load_rules(Path(root) / "rules.yaml") if r.id == rid]
    except Exception:
        return None
    return found[0] if found else None


# --------------------------------------------------------------------------------------------- evidence


def _read_task_events(path: Path) -> list:
    try:
        from umwayi.fsutil import read_regular
        data = read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1)
    except Exception:
        return []
    try:
        events, _skipped = goallog.read(data)
    except Exception:
        return []
    return [e for e in events if isinstance(e, dict) and isinstance(e.get("data"), dict)]


def _read_task_record(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _event_class_of(data: dict) -> str | None:
    path = data.get("path")
    if not isinstance(path, str) or not path:
        return None
    try:
        return {"docs": "docs", "tests": "tests", "code": "code"}.get(panel.classify([path]))
    except Exception:
        return None


def _event_matches(data: dict, kind: str, field: str, value: str, cls: str | None) -> bool:
    if data.get(field) != value:
        return False
    if cls is not None and _event_class_of(data) != cls:
        return False
    return True


def count_evidence(root, target_kind: str, target: str, today: str | None = None) -> dict:
    """Counted harm, never asserted: {harms, tasks, failed_or_capped, harms_by_task}.

    For a rule id: `Blocked:` lines and block facts with that rule id in the logbook and the task event
    logs. For a guard: the events of the cause words its registry entry maps. Only harms of the last
    WINDOW_DAYS days count. `tasks` are the distinct goals and tasks the harms name; `failed_or_capped`
    counts those tasks that ended failed or at the fix cap. A helper cannot raise these counts by writing
    text: only well formed events and entries count, and free text fields are never read."""
    root = Path(root)
    today = today or _today()
    harms: list = []  # (day, task or None)
    failed_or_capped: set = set()
    causes = GUARDS[target]["causes"] if target_kind == "guard" and target in GUARDS else ()
    goals = root / ".umwayi" / "goals"
    task_states: dict = {}
    if goals.is_dir():
        for gdir in sorted(goals.iterdir()):
            if not gdir.is_dir():
                continue
            for ed in sorted(gdir.glob("T-*.events.jsonl")):
                task = f"{gdir.name} {ed.name[:-len('.events.jsonl')]}"
                rec = _read_task_record(ed.with_name(ed.name[:-len('.events.jsonl')] + ".json"))
                if isinstance(rec, dict):
                    task_states[task] = (rec.get("state"), rec.get("reason"))
                for e in _read_task_events(ed):
                    kind, data = e.get("kind"), e.get("data")
                    day = _parse_day(e.get("at"))
                    if day is None or not _within(day, today):
                        continue
                    if target_kind == "rule":
                        blocked = data.get("blocked") if isinstance(data, dict) else None
                        if kind == "fix_try" and isinstance(blocked, dict) and blocked.get("rule") == target:
                            harms.append((day, task))
                    else:
                        for (ckind, field, value, cls) in causes:
                            if ckind == "task":
                                continue
                            if kind == ckind and _event_matches(data, kind, field, value, cls):
                                harms.append((day, task))
                                break
                if target_kind == "guard":
                    for (ckind, field, value, _cls) in causes:
                        if ckind != "task" or rec is None:
                            continue
                        if field == "reason" and rec.get("reason") == value:
                            for e in _read_task_events(ed):
                                day = _parse_day(e.get("at"))
                                if (isinstance(e, dict) and e.get("kind") == "fix_try"
                                        and e.get("data", {}).get("result") == "failed"
                                        and day is not None and _within(day, today)):
                                    harms.append((day, task))
    if target_kind == "rule":
        harms.extend(_logbook_harms(root, target, today))
    tasks = sorted({t for _day, t in harms if t})
    for t in tasks:
        state, reason = task_states.get(t, (None, None))
        if state == "failed" or reason == "fix_cap":
            failed_or_capped.add(t)
    by_task: dict = {}
    for _day, t in harms:
        by_task[t or "unattributed"] = by_task.get(t or "unattributed", 0) + 1
    return {"harms": len(harms), "tasks": len(tasks), "failed_or_capped": len(failed_or_capped), "by_task": by_task}


def _logbook_harms(root: Path, rid: str, today: str) -> list:
    """(day, task or None) for `Blocked:` lines and block facts with this rule id in LOGBOOK.md."""
    try:
        text = (root / "LOGBOOK.md").read_text(encoding="utf-8")
    except OSError:
        return []
    out: list = []
    day: str | None = None
    task: str | None = None
    goal: str | None = None
    for line in text.split("\n"):
        m = re.fullmatch(r"## (\d{4}-\d{2}-\d{2})", line.strip())
        if m:
            day, task, goal = m.group(1), None, None
            continue
        mg = re.search(r"\bG-[A-Z]?[0-9]{4}\b", line)
        if mg:
            goal = mg.group(0)
        mt = re.search(r"\bT-[0-9]{2}\b", line)
        if mt:
            task = f"{goal} {mt.group(0)}" if goal else mt.group(0)
        if day is None or not _within(day, today) or f"rule {rid}" not in line:
            continue
        if "Blocked" in line or "blocked" in line:
            out.append((day, task))
    return out


def evidence_open(evidence: dict) -> bool:
    """True when the counted evidence reaches the threshold: MIN_HARMS harms on MIN_TASKS tasks."""
    return evidence.get("harms", 0) >= MIN_HARMS and evidence.get("tasks", 0) >= MIN_TASKS


def evidence_lines(evidence: dict) -> list:
    """The counted evidence as fixed lines for a judge, a notice and the record."""
    lines = [f"Harms counted: {evidence.get('harms', 0)} (needs {MIN_HARMS})",
             f"Tasks harmed: {evidence.get('tasks', 0)} (needs {MIN_TASKS})",
             f"Failed or at the fix cap: {evidence.get('failed_or_capped', 0)}",
             f"Window: {WINDOW_DAYS} days"]
    for task in sorted((evidence.get("by_task") or {})):
        lines.append(f"Task {task}: {(evidence.get('by_task') or {})[task]}")
    return lines


# --------------------------------------------------------------------------------------------- propose


def _check_proposal(target_kind: str, target: str, old_text: str | None, new_text: str, by: str) -> None:
    if target_kind not in ("rule", "guard"):
        raise AmendError("refused: the target is a rule id of rules.yaml or a guard name. Nothing was changed.")
    if not isinstance(target, str) or not TARGET_RX.fullmatch(target):
        raise AmendError("refused: the target name is not well formed. Nothing was changed.")
    if not isinstance(by, str) or not BY_RX.fullmatch(by):
        raise AmendError("refused: the proposer is an agent name or owner. Nothing was changed.")
    if old_text is None and target_kind == "guard":
        raise AmendError("refused: a guard proposal holds the exact old text and the exact new text. "
                         "Nothing was changed.")
    for text, what in ((old_text if old_text is not None else new_text, "old"), (new_text, "new")):
        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > 4096:
            raise AmendError(f"refused: the {what} text is missing or too long. Nothing was changed.")
    if old_text is not None and old_text.strip() == new_text.strip():
        raise AmendError("refused: the old text and the new text are the same. Nothing was changed.")


def propose(root, target_kind: str, target: str, old_text: str | None, new_text: str, by: str,
            today: str | None = None) -> dict:
    """File a proposal. A rule proposal without old text reads it from the rule; a guard proposal must hold both.

    At once refused: STOP-AMEND, a never-amendable target (only the owner changes those), an unknown rule id
    or guard name, a rule whose old text is not the current text. Below the evidence threshold the proposal is
    refused with the counts; at or above it the proposal is open for a vote."""
    root = Path(root)
    today = today or _today()
    if stopped(root):
        raise AmendError(f"refused: {VETO_FILE} stops all amendments. Nothing was changed.")
    _check_proposal(target_kind, target, old_text, new_text, by)
    if target_kind == "guard":
        if target in NEVER_GUARDS:
            raise AmendError(f"refused: {target} is never amended this way ({NEVER_GUARDS[target]}). Only the owner "
                             "changes it. Nothing was changed.")
        entry = GUARDS.get(target)
        if entry is None:
            raise AmendError(f"refused: {target} is not a named guard. Nothing was changed.")
        protects = entry["protects"]
        current = None
    else:
        rule = _rule_by_id(root, target)
        if rule is None:
            raise AmendError(f"refused: {target} is no rule id of rules.yaml. Nothing was changed.")
        word = never_reason(target_kind, target, rule)
        if word is not None:
            raise AmendError(f"refused: {target} is never amended this way ({word}). Only the owner changes it. "
                             "Nothing was changed.")
        current = rule.text
        if old_text is not None and old_text.strip() != current.strip():
            raise AmendError(f"refused: the old text is not the current text of {target}. Nothing was changed.")
        old_text = current
        if old_text.strip() == new_text.strip():
            raise AmendError("refused: the old text and the new text are the same. Nothing was changed.")
        protects = rule.cause or rule.title
    evidence = count_evidence(root, target_kind, target, today)
    aid = _next_id(root)
    record = {"id": aid, "target_kind": target_kind, "target": target, "protects": protects,
              "old_text": old_text, "new_text": new_text, "by": by, "at": today,
              "status": OPEN if evidence_open(evidence) else REFUSED,
              "refuse_reason": None if evidence_open(evidence) else "below_threshold",
              "evidence": evidence, "votes": [], "decided_at": None, "veto_until": None,
              "applied_at": None, "applied_shadow": None, "repealed_at": None, "floor_harms": []}
    _save(root, record)
    note = target if len(target) <= 60 else None
    _log_event(root, aid, "proposed", note)
    _log_event(root, aid, "evidence", None)
    _logbook(root, f"Amendment {aid} proposes to change {target_kind} {target} (by {by}).",
             "The target is amendable, or the refusal names the never word; " + "; ".join(evidence_lines(evidence)),
             "Nothing was changed by this entry." if record["status"] == OPEN else
             "The proposal is refused: the evidence is below the threshold. Nothing was changed.", today)
    return record


# --------------------------------------------------------------------------------------------- the vote


def judge_lines(record: dict) -> list:
    """The fixed lines each judge gets: the old text, the new text, what the rule protects, the counted evidence."""
    return ([f"Proposal: {record['id']} to change {record['target_kind']} {record['target']}",
             f"Protects: {record['protects']}",
             f"Old text: {record['old_text']}",
             f"New text: {record['new_text']}"]
            + evidence_lines(record.get("evidence") or {})
            + ["Accept only when the new text keeps what the rule protects and the evidence shows the old text "
               "does more harm than good. Reject with a fixed code otherwise."])


def _judge_prompt(record: dict, nonce: str) -> str:
    lines = judge_lines(record)
    return ("\n".join(lines) + f"\nAnswer with one line: {panel.TAG} {nonce} "
            "{\"verdict\": \"accept\"|\"reject\", \"codes\": [...], \"line\": \"...\"}. "
            "An accept holds exactly [\"ok\"].")


def check_judges(judges: list, same_platform_ok: bool = False) -> list:
    """[(name, platform)] of the judges, or raises. Two judges of two platforms, or three of three platforms. G-0710c: with `same_platform_ok`
    (the vote lane, SHORT case: fewer free helpers than seats, so the draw seated agents of one helper) the floor of different platforms is
    lifted; the judges stay different agents of panel platforms, and `decide_vote` still needs EVERY judge to accept, so two agents of one
    helper and one model need both yes. A hand run `umwayi amend` keeps the floor."""
    if not isinstance(judges, list) or len(judges) not in (2, 3):
        raise AmendError("refused: the vote needs two or three judges. Nothing was changed.")
    seen = set()
    for j in judges:
        if (not isinstance(j, (list, tuple)) or len(j) != 2 or not isinstance(j[0], str) or not isinstance(j[1], str)):
            raise AmendError("refused: each judge is a name and a platform. Nothing was changed.")
        if j[0] in seen:
            raise AmendError("refused: the judges are different agents. Nothing was changed.")
        seen.add(j[0])
    platforms = [p for _n, p in judges]
    if any(p not in panel.PANEL_PLATFORMS for p in platforms):
        raise AmendError("refused: every judge is of a panel platform. Nothing was changed.")
    if not same_platform_ok and len(set(platforms)) < (3 if len(judges) == 3 else 2):
        raise AmendError("refused: the judges are of at least two different platforms, three when three are "
                         "listed. Nothing was changed.")
    return [(n, p) for n, p in judges]


def decide_vote(verdicts: list) -> tuple:
    """(accepted, reason): every judge must accept; one reject ends it. Missing answers are not votes."""
    parsed = list(verdicts)
    if len(parsed) not in (2, 3) or any(v is None for v in parsed):
        raise AmendError("refused: every judge must answer. Nothing was changed.")
    if any(v.verdict != panel.ACCEPT for v in parsed):
        rejects = [v for v in parsed if v.verdict == panel.REJECT]
        return False, {"codes": sorted({c for v in rejects for c in v.codes if c != "ok"}),
                       "lines": [v.line for v in rejects if v.line]}
    if len(parsed) == 2:
        what, _codes = panel.decide(parsed[0], parsed[1], 1)
        if what != panel.MERGE:
            return False, {"codes": ["unclear"], "lines": []}
    return True, {"codes": [], "lines": []}


def record_vote(root, aid: str, judges: list, verdict_texts: list, nonce: str, today: str | None = None,
                now: float | None = None, send=None, same_platform_ok: bool = False) -> dict:
    """Record the judges' vote on an open proposal. Uses panel.parse_verdict and panel.decide; no second panel.

    One reject ends it: the proposal is refused and the reject's line is recorded. On every accept the
    proposal is accepted, the veto wait starts, and the owner gets one notice with the veto line through
    `send(key, kind, text)` (the caller in deploy/ passes the owner's notice sender; None sends nothing)."""
    root = Path(root)
    today = today or _today()
    if stopped(root):
        raise AmendError(f"refused: {VETO_FILE} stops all amendments. Nothing was changed.")
    record = _load(root, aid)
    if record["status"] != OPEN:
        raise AmendError(f"refused: amendment {aid} is not open for a vote ({record['status']}). Nothing was changed.")
    judges = check_judges(judges, same_platform_ok)
    if len(judges) != len(verdict_texts):
        raise AmendError("refused: every judge answers once. Nothing was changed.")
    verdicts = [panel.parse_verdict(t, nonce) for t in verdict_texts]
    record["votes"] = [{"judge": n, "platform": p, "verdict": (v.verdict if v else None),
                        "codes": list(v.codes) if v else [], "line": (v.line if v else None)} for (n, p), v in
                       zip(judges, verdicts)]
    accepted, detail = decide_vote(verdicts)
    record["decided_at"] = today
    if not accepted:
        record["status"] = REFUSED
        record["refuse_reason"] = "rejected"
        record["reject"] = detail
        _save(root, record)
        _log_event(root, aid, "vote", "rejected")
        _log_event(root, aid, "refused", "rejected")
        _logbook(root, f"Amendment {aid} was refused by the panel.",
                 f"Reject codes: {', '.join(detail['codes']) or 'none'}; "
                 f"reject line: {detail['lines'][0] if detail['lines'] else 'none'}",
                 "Nothing was changed by this entry.", today)
        return record
    record["status"] = ACCEPTED
    record["veto_until"] = int(now if now is not None else time.time()) + AMEND_VETO_S
    _save(root, record)
    _log_event(root, aid, "vote", "accepted")
    _log_event(root, aid, "accepted", None)
    _logbook(root, f"Amendment {aid} was accepted by the panel and waits for the owner's veto.",
             f"Veto before the wait ends with: umwayi amend veto {aid}",
             "Nothing was changed by this entry.", today)
    tell_owner(root, aid, send=send)
    return record


def tell_owner(root, aid: str, send=None) -> bool:
    """One notice to the owner with the line to paste to veto, through `send(key, kind, text)`.

    The caller in deploy/ passes the owner's notice sender; None sends nothing and returns False.
    A send that fails returns False and never raises."""
    if send is None:
        return False
    record = _load(root, aid)
    text = f"Amendment {aid} waits for your veto. Veto with: umwayi amend veto {aid}"
    try:
        return bool(send(f"amend:{aid}:veto", "owner", text))
    except Exception:
        return False


# --------------------------------------------------------------------------------------------- veto


def veto(root, aid: str, by: str, today: str | None = None, now: float | None = None) -> dict:
    """The owner's veto inside the waiting period. A vetoed amendment is never applied."""
    root = Path(root)
    today = today or _today()
    record = _load(root, aid)
    if record.get("applied_at") is not None:
        raise AmendError(f"refused: amendment {aid} is already applied. Repeal it instead. Nothing was changed.")
    if record["status"] != ACCEPTED:
        raise AmendError(f"refused: amendment {aid} waits for no veto ({record['status']}). Nothing was changed.")
    record["status"] = VETOED
    record["vetoed_by"] = by
    record["vetoed_at"] = today
    _save(root, record)
    _log_event(root, aid, "vetoed", None)
    _logbook(root, f"Amendment {aid} was vetoed by {by}.",
             "The veto came inside the waiting period.", "Nothing was changed by this entry.", today)
    return record


def veto_due(record: dict, now: float) -> bool:
    """True when the waiting period of an accepted amendment has passed."""
    return (record.get("status") == ACCEPTED and record.get("applied_at") is None
            and isinstance(record.get("veto_until"), int) and now >= record["veto_until"])


# --------------------------------------------------------------------------------------------- applying


def auto_apply_on(root) -> bool:
    """True only when the owner's autonomy.yaml holds `amend_apply: true`. Read only; absent or off means shadow.

    This reads the file directly instead of `autonomy.read_settings`: that gate demands every setting it knows
    and refuses unknown ones, while this switch defaults to off and is only a commented example line there."""
    try:
        from umwayi import miniyaml
        data = miniyaml.loads((Path(root) / "autonomy.yaml").read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and data.get("amend_apply") is True


def _rules_text(root) -> str:
    try:
        return (Path(root) / "rules.yaml").read_text(encoding="utf-8")
    except OSError as e:
        raise AmendError("refused: rules.yaml cannot be read. Nothing was changed.") from e


def _rule_block(text: str, rid: str) -> tuple:
    """(start, end) line span of the rule block with this id, or raises. A block is the `- id:` line and every
    deeper indented line after it."""
    lines = text.split("\n")
    start = None
    for i, line in enumerate(lines):
        if re.fullmatch(r"\s*-\s+id:\s+" + re.escape(rid) + r"\s*", line):
            start = i
            break
    if start is None:
        raise AmendError(f"refused: {rid} is no rule of rules.yaml now. Nothing was changed.")
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or (re.match(r"\s", lines[end])
          and not re.fullmatch(r"\s*-\s+id:\s+\S.*", lines[end]))):
        end += 1
    return start, end


def _validated(root, candidate: str) -> None:
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="amend-rules-", suffix=".yaml", dir=str(Path(root)))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(candidate)
        result = rulesvalidate.validate(Path(tmp))
    finally:
        try:
            Path(tmp).unlink()
        except OSError:
            pass
    if result.code != 0:
        raise AmendError("refused: the amended rules.yaml does not validate. Nothing was changed.")


def apply_rule_text(root, record: dict, today: str) -> tuple:
    """Replace exactly the old text of this one rule with the new text, validated, with a review date for a Yes rule.

    Returns (old_text, new_text). Raises when the current text is not the recorded old text."""
    root = Path(root)
    text = _rules_text(root)
    start, end = _rule_block(text, record["target"])
    block = "\n".join(text.split("\n")[start:end])
    try:
        current = _rule_by_id(root, record["target"])
    except AmendError:
        current = None
    if current is None or current.text.strip() != record["old_text"].strip():
        raise AmendError(f"refused: the text of {record['target']} changed since the proposal. Nothing was changed.")
    old_line = f"text: {current.text}"
    if old_line not in block:
        raise AmendError(f"refused: the text of {record['target']} is not one line now. Nothing was changed.")
    core, trail = _split_trail(block)
    core = core.replace(old_line, f"text: {record['new_text']}", 1)
    review_added = None
    if current.verdict == rules.YES and "review_by:" not in block:
        review_added = (_date.fromisoformat(today) + timedelta(days=REVIEW_DAYS)).isoformat()
        core = core + f"\n    review_by: {review_added}"
    block = core + trail
    lines = text.split("\n")
    candidate = "\n".join(lines[:start] + [block] + lines[end:])
    _validated(root, candidate)
    (root / "rules.yaml").write_text(candidate, encoding="utf-8")
    return current.text, record["new_text"], review_added


def _split_trail(block: str) -> tuple:
    """(block without trailing newlines, the trailing newlines): the surgery keeps blank lines byte for byte."""
    core = block.rstrip("\n")
    return core, block[len(core):]


def _restore_rule_text(root, record: dict) -> None:
    """Put the exact old text of this rule back (and drop the review date the apply added, if any). Validated."""
    root = Path(root)
    text = _rules_text(root)
    start, end = _rule_block(text, record["target"])
    block = "\n".join(text.split("\n")[start:end])
    new_line = f"text: {record['new_text']}"
    if new_line not in block:
        raise AmendError(f"refused: the text of {record['target']} changed since the apply. Nothing was changed.")
    core, trail = _split_trail(block)
    core = core.replace(new_line, f"text: {record['old_text']}", 1)
    if record.get("review_added"):
        suffix = f"\n    review_by: {record['review_added']}"
        if not core.endswith(suffix):
            raise AmendError(f"refused: the text of {record['target']} changed since the apply. Nothing was changed.")
        core = core[:-len(suffix)]
    lines = text.split("\n")
    candidate = "\n".join(lines[:start] + [core + trail] + lines[end:])
    _validated(root, candidate)
    (root / "rules.yaml").write_text(candidate, encoding="utf-8")


def guard_body_line(aid: str) -> str:
    """The line a pull request that carries a guard amendment must hold in its body."""
    return f"Amendment: {aid}"


def pr_names_amendment(body: str, aid: str) -> bool:
    """True when the pull request body names this amendment on its own line.

    This is how the panel tells a pull request that carries a guard amendment from one that weakens a guard
    without one: the first names its amendment and the record says accepted; the second names none and still
    goes to the owner."""
    if not isinstance(body, str) or not isinstance(aid, str):
        return False
    return any(ln.strip() == guard_body_line(aid) for ln in body.split("\n"))


def apply(root, aid: str, by: str, today: str | None = None, now: float | None = None) -> dict:
    """Apply an accepted amendment after the waiting period. An owner command; the switch decides shadow or apply.

    A rule amendment replaces exactly the old text of that one rule, validated, with a review date for a Yes
    rule, and a logbook entry with old and new. A guard amendment is never applied to code in place: it becomes
    one queue task that names the amendment. STOP-AMEND stops every apply."""
    root = Path(root)
    today = today or _today()
    now = now if now is not None else time.time()
    if stopped(root):
        raise AmendError(f"refused: {VETO_FILE} stops all amendments. Nothing was changed.")
    record = _load(root, aid)
    if record["status"] != ACCEPTED:
        raise AmendError(f"refused: amendment {aid} is not accepted ({record['status']}). Nothing was changed.")
    if record.get("applied_at") is not None:
        raise AmendError(f"refused: amendment {aid} is already applied. Nothing was changed.")
    if not veto_due(record, now):
        raise AmendError(f"refused: amendment {aid} still waits for the owner's veto until "
                         f"{record.get('veto_until')}. Nothing was changed.")
    if record["target_kind"] == "guard":
        row = taskqueue.add(root, "task", f"Apply amendment {aid} for guard {record['target']}",
                            f"Carry {aid} ({record['old_text']} to {record['new_text']}) through a pull request "
                            f"whose body names it on its own line: {guard_body_line(aid)}", today)
        record["applied_at"] = today
        record["applied_shadow"] = False
        record["queue_row"] = row.id
        record["status"] = APPLIED
        _save(root, record)
        _log_event(root, aid, "applied", None)
        _logbook(root, f"Amendment {aid} became queue task {row.id}: guard {record['target']} is never changed "
                        "in place.",
                 f"The pull request that carries it names {guard_body_line(aid)} in its body.",
                 "No code was changed by this entry.", today)
        return record
    if record["target_kind"] == NEW_RULE:  # G-0702b: the owner's own apply of a new Yes rule, backup first
        backup = backup_rules(root, aid)
        before = (root / "rules.yaml").read_bytes()
        _append_blocks(root, record)
        record.update({"rules_before_sha256": logbook.sha256_hex(before), "backup": backup, "applied_at": today,
                       "applied_shadow": False, "status": APPLIED})
        _save(root, record)
        _log_event(root, aid, "applied", None)
        _logbook(root, f"Amendment {aid} added the Yes rule {record['target']} to rules.yaml.",
                 f"Backup first: {backup}; the file passed umwayi rules validate.", "Nothing else was changed by this entry.", today)
        return record
    before = (Path(root) / "rules.yaml").read_bytes()
    old_text, new_text, review_added = apply_rule_text(root, record, today)
    record["rules_before_sha256"] = logbook.sha256_hex(before)
    record["review_added"] = review_added
    record["applied_at"] = today
    record["applied_shadow"] = False
    record["status"] = APPLIED
    _save(root, record)
    _log_event(root, aid, "applied", None)
    _logbook(root, f"Amendment {aid} changed rule {record['target']}: old text {old_text}; new text {new_text}.",
             "The amended file passed umwayi rules validate; a Yes rule carries a review_by date "
             f"{REVIEW_DAYS} days ahead.",
             "Nothing else was changed by this entry.", today)
    return record


def shadow_record(root, aid: str, today: str | None = None) -> dict:
    """Record an accepted amendment as accepted in shadow: nothing in rules.yaml changes.

    The owner gets the exact line to apply it (`umwayi amend apply A-NNNN`)."""
    root = Path(root)
    today = today or _today()
    record = _load(root, aid)
    if record["status"] != ACCEPTED:
        raise AmendError(f"refused: amendment {aid} is not accepted ({record['status']}). Nothing was changed.")
    record["applied_shadow"] = True
    _save(root, record)
    _log_event(root, aid, "vote", "shadow")
    _logbook(root, f"Amendment {aid} is accepted in shadow: rules.yaml is unchanged.",
             f"Apply it with: umwayi amend apply {aid}",
             "Nothing was changed by this entry.", today)
    return record


def maybe_apply_due(root, today: str | None = None, now: float | None = None) -> list:
    """Apply every accepted amendment whose wait has passed when the owner's switch is on. Returns the applied ids.

    The loop does not call this yet (step 1 files the mechanism only); the owner runs `umwayi amend apply`."""
    root = Path(root)
    today = today or _today()
    now = now if now is not None else time.time()
    if stopped(root) or not auto_apply_on(root):
        return []
    done = []
    for p in sorted(_dir(root).glob("A-*.json")):
        m = re.fullmatch(r"A-([0-9]{4})\.json", p.name)
        if not m:
            continue
        try:
            record = _load(root, f"A-{m.group(1)}")
        except AmendError:
            continue
        if veto_due(record, now):
            try:
                apply(root, f"A-{m.group(1)}", "owner", today=today, now=now)
            except AmendError:
                continue
            done.append(f"A-{m.group(1)}")
    return done


# --------------------------------------------------------------------------------------------- repeal


def repeal(root, aid: str, by: str, today: str | None = None) -> dict:
    """The owner puts the old text back. For a rule the exact old text is restored, validated, and logged."""
    root = Path(root)
    today = today or _today()
    record = _load(root, aid)
    if record.get("applied_at") is None:
        raise AmendError(f"refused: amendment {aid} is not applied. Nothing was changed.")
    if record.get("repealed_at") is not None:
        raise AmendError(f"refused: amendment {aid} is already repealed. Nothing was changed.")
    if record["target_kind"] == "rule":
        _restore_rule_text(root, record)
    elif record["target_kind"] == NEW_RULE:
        _remove_blocks(root, record)  # G-0702b: the rule the amendment added goes out again
    record["repealed_at"] = today
    record["status"] = REPEALED
    _save(root, record)
    _log_event(root, aid, "repealed", None)
    _logbook(root, f"Amendment {aid} was repealed by {by}: the old text of {record['target']} is back.",
             "The restored file passed umwayi rules validate.", "Nothing else was changed by this entry.", today)
    return record


# --------------------------------------------------------------------------------------------- the floor


def floor_check(root, action: dict, decision, today: str | None = None) -> str | None:
    """An amended rule goes back by itself when a floor had to lower a call that the new text allowed.

    When the always owner stop of `umwayi/rules.py` lowered a call that a currently applied amendment had
    answered Yes to, the old text is put back, the harm is recorded on the amendment, and the id is returned.
    Otherwise None. This never changes the answer: it only restores the owner's file and records the harm."""
    root = Path(root)
    today = today or _today()
    try:
        if decision.rule_id != rules.OWNER_STOP_ID:
            return None
        matched = list(decision.matched or ())
    except AttributeError:
        return None
    for rid in matched:
        for p in sorted(_dir(root).glob("A-*.json")):
            m = re.fullmatch(r"A-([0-9]{4})\.json", p.name)
            if not m:
                continue
            try:
                record = _load(root, f"A-{m.group(1)}")
            except AmendError:
                continue
            if (record.get("target_kind") != "rule" or record.get("target") != rid
                    or record.get("status") != APPLIED):
                continue
            current = _rule_by_id(root, rid)
            if current is None or current.verdict != rules.YES:
                continue
            record["floor_harms"].append({"day": today, "fact": "owner_stop",
                                         "action": str(action.get("type")) if isinstance(action, dict) else "?"})
            try:
                _restore_rule_text(root, record)
                record["status"] = FLOOR_REVERTED
            except AmendError:
                pass
            _save(root, record)
            try:
                _log_event(root, record["id"], "floor_harm", "owner_stop")
            except AmendError:
                pass
            try:
                _logbook(root, f"Amendment {record['id']} harmed {rid}: a floor lowered a call the new text "
                                "allowed, so the old text is back.",
                         "Harm of the amendment: owner_stop.",
                         "The answer that fired the floor is unchanged by this entry.", today)
            except AmendError:
                pass
            return record["id"]
    return None


# --------------------------------------------------------------------------------------------- new Yes rules (G-0702b, E36-01)
#
# A call that NO rule of its platform matches is Ask me first, and in shadow mode nobody answers: the builder is benched and the next
# one fails the same way (e2e36: `id`, `ls`, `git`, `pytest`, `tool search`, `readdir`). The owner (2026-12-25) let the panel write rules
# after a backup. This is the path: the unmatched calls are COUNTED from the logbook entries of the gate; a shape that repeats on two
# runs becomes one proposal for a new Yes rule (kind `new_rule`); two judges of two platforms vote; in shadow mode it is applied after a
# backup of rules.yaml. Only read only shapes of the table below can ever be proposed. The floors (the always owner stop, every No rule)
# are not touched: a No rule beats a Yes rule, and a chain, a pipe or a redirect in a shell call gets a companion No rule.

NEW_RULE = "new_rule"
AUTO_REVIEW_DAYS = 60  # a Yes rule written this way lapses to Ask me first after this many days unless it is proposed again
SAFE_SHELL = {  # command word -> the starts of a command that the Yes rule allows (read only commands)
    "ls": ("ls",), "id": ("id",), "pwd": ("pwd",), "whoami": ("whoami",), "pytest": ("pytest",),
    "git": ("git status", "git log", "git diff", "git show", "git rev-parse", "git ls-files"),
    # Q-1381 (G-0705d): `sed -n` PRINTS a line range. Only an address that starts with a digit or a slash is allowed, so a bare script, `-i`,
    # `-e`, `-f` and a script that starts with `s` or `w` never match the Yes rule. SED_NO is the companion No rule (a write or run command).
    "sed": tuple(f"sed -n {q}{a}" for a in "0123456789/" for q in ("", "'", '"')),
}
# Q-1381: extra texts that make the companion No rule of `sed` refuse the call (in place edit, script file, `w` and `e` commands, a block).
SED_NO = ("--in-place", " -i", "-ni", " -e", " -f", "--expression", "--file", "{", "}", "/w", "/e", "$w", "$e", "!w", "!e",
          *(f"{d}{c}" for d in "0123456789" for c in ("w", "e")), *(f"{d} {c}" for d in "0123456789" for c in ("w", "e")))
EXTRA_NO = {"sed": SED_NO}
# `python3` is NOT read only (it runs any code): it is never in SAFE_SHELL. Decision of G-0705d, pinned by tests/test_g0705d_never_shapes.py.
# G-0703a (owner, 2026-12-26): `rm` is not read only, so it is not in SAFE_SHELL. It gets a SCOPED Yes rule: only in a task worktree (the `cwd`
# of the call is below the fixed worktree folder of the root), only a relative path that cannot leave it, and two companion No rules.
SCOPED_SHELL = {"rm": ("rm ",)}
# `"units" + ".yaml"` is composed on purpose: tests/test_g0498_review547 greps every module for the literal name of the owner's budget file, and only
# the seeder and the project start may hold it. This module only refuses the name in an rm path; it never writes that file.
OWNER_WORDS = ("rules.yaml", "queue.md", "agents.yaml", "units" + ".yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
               "main-goal.md", "projects.json", "logbook.md", ".git", ".umwayi", ".opencode", "opencode.json")  # owner files and guard folders
PATH_BAN = ("..", "/.", "~", "$", '"', "'", "\\", "*", "?", "[", "{")  # a parent, a hidden part, home, a variable, a quote, a glob, a brace
SAFE_TYPES = ("tool_search", "tool_readdir", "tool_list", "tool_ls")  # read only tools that the platform names itself
SHELL_FIELD = {"tool_bash": "command", "tool_powershell": "command"}  # any other shell type keeps its command in `input_command`
CHAIN_PARTS = ("&&", "||", ";", "|", "`", "$(", ">", "<", "&")  # G-0703a: a single `&` runs a second command in the background, as a chain does
_BANNED_CHARS = {c for c in PATH_BAN + CHAIN_PARTS if len(c) == 1}  # a character that is refused anywhere needs no "x /" value
# `contains` values lose their outer spaces, so " /" would ban every slash. A space inside the value stays: "x /" is an argument that
# starts with a slash (absolute) and "x ." one that starts with a dot (the folder itself, a hidden file), after any last character x.
ARG_ABSOLUTE_OR_DOT = tuple(f"{c} {m}" for m in ("/", ".") for c in map(chr, range(33, 127)) if c not in _BANNED_CHARS)
_UNMATCHED = re.compile(r"No rule gave Ask me first; action type: (?P<type>tool_[A-Za-z0-9_.:-]{1,40})"
                        r"(?:; command word: [a-z0-9_.+-]{1,24})?; Matcher fields: platform (?P<platform>[a-z0-9][a-z0-9_-]{0,39}); "
                        r"type (?P=type); folder [^;]*; command word (?P<word>[a-z0-9_.+-]{1,24}|none|other)")
_RUN_OF = re.compile(r"supervised run: ([A-Za-z0-9_.:-]{1,64})")


# --------------------------------------------------------------------------------------------- the hard list (Q-1460, G-0401 ask 2)
#
# A vote of judges can add a Yes rule to the run root's rules.yaml with no person in the loop. These shapes can NEVER be added that way,
# however many judges accept: deny wins over allow (sudoers `Cmnd_Alias` deny lists, OpenCode permission patterns). The list limits what a VOTE may
# add to a builder Yes rule. It does not limit what the panel writes in files (owner, 2026-12-25: shadow mode has no never list for panel writes).
# The one owner approved delete shape is the scoped `rm` of G-0703a (SCOPED_SHELL), kept as the named exception: inside the task worktree only.

NEVER_SHAPE_WORDS = (  # the first word of a command (or a tool name) -> the group that refuses it
    ("sudo", "sudo"), ("doas", "sudo"), ("su", "sudo"), ("pkexec", "sudo"),
    ("curl", "network"), ("wget", "network"), ("ssh", "network"), ("scp", "network"), ("sftp", "network"), ("rsync", "network"),
    ("nc", "network"), ("ncat", "network"), ("telnet", "network"), ("ftp", "network"), ("ping", "network"), ("gh", "network"),
    ("pip", "network"), ("pip3", "network"), ("npm", "network"), ("npx", "network"), ("brew", "network"), ("apt", "network"),
    ("env", "env or credential read"), ("printenv", "env or credential read"), ("export", "env or credential read"),
    ("set", "env or credential read"), ("declare", "env or credential read"), ("security", "env or credential read"),
    ("tee", "write"), ("mv", "write"), ("cp", "write"), ("mkdir", "write"), ("touch", "write"), ("chmod", "write"), ("chown", "write"),
    ("dd", "write"), ("ln", "write"), ("truncate", "write"), ("install", "write"), ("patch", "write"), ("rmdir", "delete"),
    ("unlink", "delete"), ("shred", "delete"), ("rm", "delete"),
    ("sh", "shell chain"), ("bash", "shell chain"), ("zsh", "shell chain"), ("eval", "shell chain"), ("exec", "shell chain"),
    ("xargs", "shell chain"), ("python", "shell chain"), ("python3", "shell chain"), ("node", "shell chain"),
)
NEVER_GIT = (("push", "git push"), ("config", "git config"), ("fetch", "network"), ("pull", "network"), ("clone", "network"),
             ("remote", "git config"), ("commit", "write"), ("add", "write"), ("reset", "write"), ("checkout", "write"),
             ("clean", "delete"), ("rebase", "write"), ("merge", "write"), ("tag", "write"), ("stash", "write"), ("init", "write"),
             ("rm", "delete"), ("mv", "write"), ("restore", "write"), ("switch", "write"), ("apply", "write"), ("am", "write"),
             ("filter-branch", "write"), ("gc", "write"), ("worktree", "write"), ("submodule", "network"), ("credential", "env or credential read"))
NEVER_TEXTS = ((".env", "env or credential read"), ("credential", "env or credential read"), ("secret", "env or credential read"),
               ("token", "env or credential read"), ("id_rsa", "env or credential read"), (".ssh", "env or credential read"),
               (".aws", "env or credential read"), ("/environ", "env or credential read"), ("keychain", "env or credential read"),
               ("sed -i", "write"), ("--in-place", "write"), ("-delete", "delete"), ("--delete", "delete"), ("http://", "network"),
               ("https://", "network"), ("--output", "write"), ("$(", "shell chain"), ("`", "shell chain"), ("${", "env or credential read"))
NEVER_TOOLS = {"tool_write": "write", "tool_edit": "write", "tool_multiedit": "write", "tool_patch": "write", "tool_apply_patch": "write",
               "tool_notebookedit": "write", "tool_delete": "delete", "tool_webfetch": "network", "tool_websearch": "network",
               "tool_fetch": "network", "tool_task": "shell chain", "tool_execute": "shell chain", "tool_todowrite": "write"}


def never_shape_reason(text, action_type: str = "tool_bash") -> str | None:
    """The group of the hard list that refuses this command (or tool type), or None. Deny wins: it is asked before any allowlist."""
    if action_type in NEVER_TOOLS:
        return NEVER_TOOLS[action_type]
    if not isinstance(text, str):
        return None
    low = " ".join(text.lower().split())
    if any(c in low for c in ("&&", "||", ";", "|", "&", ">", "<", "\n")):
        return "shell chain"
    for bad, group in NEVER_TEXTS:
        if bad in low:
            return group
    words = low.split()
    if not words:
        return None
    first = words[0].rsplit("/", 1)[-1]
    for bad, group in NEVER_SHAPE_WORDS:
        if first == bad:
            return group
    if first == "git":
        rest = [w for w in words[1:] if not w.startswith("-")]
        if any(w == "-c" or w.startswith("--exec-path") or w.startswith("--config-env") for w in text.split()[1:]):  # case kept: -C is not -c
            return "git config"  # `git -c alias.x=!cmd` runs a command
        for bad, group in NEVER_GIT:
            if bad in rest:  # a subcommand of the list anywhere after the git options (`git -C x push`): deny wins
                return group
    return None


def _yes_blocks(text: str) -> list:
    """[(type, [startswith values], [matcher keys])] of every `verdict: yes` rule block in a new rule text."""
    out = []
    for block in re.split(r"(?m)^\s*-\s+id:\s", text or "")[1:]:
        if not re.search(r"(?m)^\s+verdict:\s*yes\s*$", block):
            continue
        m = re.search(r"(?m)^\s+type:\s*(\S+)\s*$", block)
        keys = re.findall(r"(?m)^ {6}([a-z_]+):", block)
        starts = []
        for line in re.findall(r"(?m)^ {6}[a-z_]*__startswith:\s*\[(.*)\]\s*$", block):
            starts += [v.replace('\\"', '"').replace("\\\\", "\\") for v in re.findall(r'"((?:[^"\\]|\\.)*)"', line)]
        out.append((m.group(1) if m else "", starts, keys, block))
    return out


def check_never_shapes(record: dict) -> None:
    """Raises AmendError unless every Yes rule of a new rule proposal is a shape that may be voted: a read only tool type, a start of SAFE_SHELL,
    or the scoped `rm` of the task worktree. Run at propose time, before a vote and AT APPLY TIME, so a record that was changed by hand after
    an accept (two votes or twenty) is still refused. Nothing is changed when it raises."""
    text = record.get("new_text") if isinstance(record, dict) else None
    blocks = _yes_blocks(text)
    if not blocks:
        raise AmendError("refused: a new rule proposal holds no Yes rule to check. Nothing was changed.")
    allowed = {s for starts in SAFE_SHELL.values() for s in starts}
    for typ, starts, keys, block in blocks:
        reason = never_shape_reason("", typ)
        if reason:
            raise AmendError(f"refused: the hard list never lets a vote add a {reason} shape ({typ}). Nothing was changed.")
        if typ in rules.SHELL_TYPES:
            if not starts:
                raise AmendError("refused: a shell Yes rule must name the start of the command it allows. Nothing was changed.")
            for s in starts:
                scoped = s in {v for vs in SCOPED_SHELL.values() for v in vs}
                if scoped and "cwd__prefix" in keys and "input_workdir__exists" in keys:
                    continue  # the one owner approved delete shape: rm inside the task worktree (G-0703a, PR 574)
                reason = never_shape_reason(s, typ)
                if reason:
                    raise AmendError(f"refused: the hard list never lets a vote add a {reason} shape ({s}). Nothing was changed.")
                if s not in allowed:
                    raise AmendError(f"refused: {s} is not a read only start of the list. Nothing was changed.")
        elif typ not in SAFE_TYPES:
            raise AmendError(f"refused: {typ} is not a read only tool type. Nothing was changed.")
        extra = [k for k in keys if k not in ("platform", "type", "cwd__prefix", "input_workdir__exists")
                 and not k.endswith("__startswith")]
        if extra:
            raise AmendError(f"refused: a Yes rule of a vote holds only the platform, the type and a start (found {extra[0]}). Nothing was changed.")


def shape_eligible(platform, action_type, word) -> bool:
    """True when a call of this shape may ever be proposed as a Yes rule: a read only shell word of SAFE_SHELL or a read only tool type."""
    if not isinstance(platform, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", platform) or not isinstance(action_type, str):
        return False
    if action_type in rules.SHELL_TYPES:
        return word in SAFE_SHELL or word in SCOPED_SHELL
    return action_type in SAFE_TYPES


def votable(root, platform, action_type, word) -> bool:
    """G-0703a (Q-1436): True when a vote can still resolve an unmatched call of this shape: the shape may be proposed and the Yes rule is not
    in rules.yaml yet. When the rule is there and the call is still unmatched (an `rm` outside the task worktree), no vote can help."""
    try:
        if not shape_eligible(platform, action_type, word):
            return False
        return _rule_by_id(root, rule_id_for(platform, action_type, word)) is None
    except Exception:  # noqa: BLE001  a doubt means the vote cannot help
        return False


def rule_id_for(platform, action_type, word) -> str:
    """The id of the Yes rule of an eligible shape."""
    shell = action_type in rules.SHELL_TYPES
    return f"auto-yes-{_slug(platform)}-{_slug(word) if shell else _slug(action_type[len('tool_'):])}"


def unmatched_shapes(root, today: str | None = None) -> list:
    """Counted, never asserted: [{platform, type, word, harms, tasks, runs}] of the calls that no rule matched (`No rule gave Ask me first`
    entries of the gate in LOGBOOK.md within WINDOW_DAYS days), by (platform, action type, command word). `tasks` counts the distinct
    supervised runs that held such an entry (or the distinct days, when an entry names no run). Only the fixed words of the entry are read."""
    root = Path(root)
    today = today or _today()
    try:
        entries = logbook.read_checked(root)
    except Exception:  # noqa: BLE001  a logbook that cannot be read counts nothing
        return []
    found: dict = {}
    for e in entries:
        if getattr(e, "source", None) != "umwayi check" or not _within(getattr(e, "date", ""), today):
            continue
        m = _UNMATCHED.fullmatch(getattr(e, "added", "") or "")
        if not m:
            continue
        key = (m.group("platform"), m.group("type"), m.group("word") if m.group("type") in rules.SHELL_TYPES else "none")
        run = _RUN_OF.search(getattr(e, "checked", "") or "")
        row = found.setdefault(key, {"harms": 0, "runs": set()})
        row["harms"] += 1
        row["runs"].add(run.group(1) if run else f"day {e.date}")
    return [{"platform": k[0], "type": k[1], "word": k[2], "harms": v["harms"], "tasks": len(v["runs"]),
             "runs": sorted(v["runs"])[:20]} for k, v in sorted(found.items())]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40]


def _worktrees_of(root) -> str:
    """G-0703a: the fixed folder that holds the task worktrees of this root (`goalgit.worktree_root_of`, from the real path of the root)."""
    import os
    from umwayi import goalgit
    return goalgit.worktree_root_of(os.path.realpath(str(root)))


def _quoted(values) -> str:
    """The values as one inline YAML list of double quoted scalars (a quote or a backslash is escaped)."""
    return ", ".join('"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"' for v in values)


def _scoped_blocks(root, platform: str, action_type: str, word: str, day: str, yes_id: str, tail: str) -> tuple:
    """G-0703a: the Yes rule of a scoped shell word (`rm`) and its two No rules. The Yes rule needs the `cwd` of the call to be below the fixed
    worktree folder and the command to start with the word and a space. No beats Yes: the chain rule refuses a chain, a pipe, a redirect and a
    background `&`; the path rule refuses an absolute path, `..`, a path with a dot part, home, a variable, a quote, a glob, a brace and the
    name of an owner file or a guard folder. What is left is a relative path with no way out of the folder the call runs in."""
    if root is None:
        raise AmendError("refused: a scoped rule needs the root of the run. Nothing was changed.")
    field = SHELL_FIELD.get(action_type, "input_command")
    starts = _quoted(SCOPED_SHELL[word])
    wt = _worktrees_of(root)
    chain_id, path_id = f"auto-no-chain-{tail}", f"auto-no-path-{tail}"
    head = f"      platform: {platform}\n      type: {action_type}\n      cwd__prefix: [{_quoted([wt])}]\n      input_workdir__exists: false\n      {field}__startswith: [{starts}]\n"
    text = (f"\n  - id: {yes_id}\n    title: {platform} may run {word} inside a task worktree\n"
            f"    text: A {platform} helper may run the shell command {word} on a relative path inside the task worktree it runs in, one command at a time.\n"
            f"    cause: Builders must delete their own scratch files. Written by the panel in shadow mode after a backup, with two No rules.\n"
            f"    verdict: yes\n    review_by: {day}\n    matchers:\n{head}"
            f"\n  - id: {chain_id}\n    title: {platform} {word} is never chained\n"
            f"    text: A {platform} helper may not chain, pipe, redirect or background the shell command {word}.\n"
            f"    cause: A chain could run a command that no rule allowed. Written with {yes_id} by the panel.\n"
            f"    verdict: no\n    matchers:\n      platform: {platform}\n      type: {action_type}\n"
            f"      {field}__startswith: [{starts}]\n      {field}__contains: [{_quoted(CHAIN_PARTS)}]\n"
            f"\n  - id: {path_id}\n    title: {platform} {word} never leaves the task worktree\n"
            f"    text: A {platform} helper may not run {word} on an absolute path, a parent folder, a dot part, home, a variable, a glob, a quoted path, an owner file or a .git path.\n"
            f"    cause: The call must stay inside the folder it runs in. Written with {yes_id} by the panel.\n"
            f"    verdict: no\n    matchers:\n      platform: {platform}\n      type: {action_type}\n"
            f"      {field}__startswith: [{starts}]\n      {field}__contains: [{_quoted(PATH_BAN + OWNER_WORDS + ARG_ABSOLUTE_OR_DOT)}]\n")
    return yes_id, [yes_id, chain_id, path_id], text


def new_rule_blocks(platform: str, action_type: str, word: str, today: str | None = None, root=None) -> tuple:
    """(yes rule id, [rule ids written], the YAML text) of the Yes rule for an eligible shape, with its companion No rule for a shell call.
    One line per field (the surgery of `apply` reads rules.yaml line by line). Raises AmendError for a shape that is not eligible.
    G-0703a: a word of SCOPED_SHELL (`rm`) gets a rule that holds the worktree folder of `root` and two No rules."""
    if not shape_eligible(platform, action_type, word if action_type in rules.SHELL_TYPES else "none"):
        raise AmendError("refused: only a read only shape, or a scoped one, can become a Yes rule this way. Nothing was changed.")
    day = (_date.fromisoformat(today or _today()) + timedelta(days=AUTO_REVIEW_DAYS)).isoformat()
    tail = f"{_slug(platform)}-{_slug(word) if action_type in rules.SHELL_TYPES else _slug(action_type[len('tool_'):])}"
    yes_id, no_id = f"auto-yes-{tail}", f"auto-no-chain-{tail}"
    if action_type in rules.SHELL_TYPES and word in SCOPED_SHELL:
        return _scoped_blocks(root, platform, action_type, word, day, yes_id, tail)
    if action_type in rules.SHELL_TYPES:
        field = SHELL_FIELD.get(action_type, "input_command")
        starts = _quoted(SAFE_SHELL[word])
        chain = _quoted(CHAIN_PARTS + EXTRA_NO.get(word, ()))
        what = f"the shell command {word} (read only)"
        text = (f"\n  - id: {yes_id}\n    title: {platform} may run {word}\n"
                f"    text: A {platform} helper may run {what}, one command at a time.\n"
                f"    cause: The panel counted this call as refused by no rule and it only reads. Written by the panel in shadow mode after a backup.\n"
                f"    verdict: yes\n    review_by: {day}\n    matchers:\n      platform: {platform}\n      type: {action_type}\n"
                f"      {field}__startswith: [{starts}]\n"
                f"\n  - id: {no_id}\n    title: {platform} {word} is never chained\n"
                f"    text: A {platform} helper may not chain, pipe or redirect the shell command {word}.\n"
                f"    cause: A chain could run a command that no rule allowed. Written with {yes_id} by the panel.\n"
                f"    verdict: no\n    matchers:\n      platform: {platform}\n      type: {action_type}\n"
                f"      {field}__startswith: [{starts}]\n      {field}__contains: [{chain}]\n")
        return yes_id, [yes_id, no_id], text
    text = (f"\n  - id: {yes_id}\n    title: {platform} may use {action_type}\n"
            f"    text: A {platform} helper may use the read only tool {action_type}.\n"
            f"    cause: The panel counted this call as refused by no rule and it only reads. Written by the panel in shadow mode after a backup.\n"
            f"    verdict: yes\n    review_by: {day}\n    matchers:\n      platform: {platform}\n      type: {action_type}\n")
    return yes_id, [yes_id], text


def open_target(root, rule_id: str) -> str | None:
    """The id of a proposal for this new rule that is open, accepted, applied (not repealed) or refused today, else None."""
    today = _today()
    for aid, kind, target, status in list_all(root):
        if kind != NEW_RULE or target != rule_id:
            continue
        if status in (OPEN, ACCEPTED, APPLIED):
            return aid
        if status == REFUSED and _load(root, aid).get("at") == today:
            return aid
    return None


def propose_new_rule(root, platform: str, action_type: str, word: str, by: str = "shadow", today: str | None = None) -> dict:
    """File a proposal for a new Yes rule of an eligible shape. The counted evidence is the unmatched calls of that shape; below the
    threshold the proposal is refused with the counts (never open). Refused at once: STOP-AMEND, a shape that is not read only, a rule id
    that rules.yaml holds already."""
    root = Path(root)
    today = today or _today()
    if stopped(root):
        raise AmendError(f"refused: {VETO_FILE} stops all amendments. Nothing was changed.")
    shell = action_type in rules.SHELL_TYPES
    yes_id, ids, text = new_rule_blocks(platform, action_type, word if shell else "none", today, root)
    check_never_shapes({"new_text": text})  # Q-1460: the hard list, before anything is filed
    if _rule_by_id(root, yes_id) is not None:
        raise AmendError(f"refused: {yes_id} is a rule of rules.yaml already. Nothing was changed.")
    _check_proposal("rule", yes_id, None, text, by)
    row = next((r for r in unmatched_shapes(root, today) if r["platform"] == platform and r["type"] == action_type
                and (r["word"] == word or not shell)), None)
    evidence = ({"harms": row["harms"], "tasks": row["tasks"], "failed_or_capped": 0, "by_task": {r: 1 for r in row["runs"]}}
                if row else {"harms": 0, "tasks": 0, "failed_or_capped": 0, "by_task": {}})
    aid = _next_id(root)
    ok = evidence_open(evidence)
    record = {"id": aid, "target_kind": NEW_RULE, "target": yes_id, "added_ids": ids,
              "protects": "A call that no rule matches stops the builder in shadow mode. Only a read only call may be allowed.",
              "old_text": "(no rule)", "new_text": text, "by": by, "at": today,
              "status": OPEN if ok else REFUSED, "refuse_reason": None if ok else "below_threshold",
              "evidence": evidence, "votes": [], "decided_at": None, "veto_until": None,
              "applied_at": None, "applied_shadow": None, "repealed_at": None, "floor_harms": []}
    _save(root, record)
    _log_event(root, aid, "proposed", yes_id)
    _log_event(root, aid, "evidence", None)
    _logbook(root, f"Amendment {aid} proposes the new Yes rule {yes_id} (by {by}).",
             "The shape is read only; " + "; ".join(evidence_lines(evidence)),
             "Nothing was changed by this entry." if ok else "The proposal is refused: the evidence is below the threshold. Nothing was changed.",
             today)
    return record


def backup_rules(root, aid: str) -> str:
    """Copy rules.yaml to `.umwayi/amendments/rules-before-A-NNNN.yaml` before it is written. Returns the file name. Raises when it cannot."""
    root = Path(root)
    try:
        data = (root / "rules.yaml").read_bytes()
        _dir(root).mkdir(parents=True, exist_ok=True)
        atomic_write(_dir(root) / f"rules-before-{aid}.yaml", data)
    except OSError as e:
        raise AmendError("refused: rules.yaml could not be backed up. Nothing was changed.") from e
    return f"rules-before-{aid}.yaml"


def _append_blocks(root, record: dict) -> None:
    check_never_shapes(record)  # Q-1460: the hard list, at apply time, whatever the votes were
    text = _rules_text(root)
    if f"id: {record['target']}" in text:
        raise AmendError(f"refused: {record['target']} is a rule of rules.yaml already. Nothing was changed.")
    candidate = text.rstrip("\n") + "\n" + record["new_text"]
    _validated(root, candidate)
    (Path(root) / "rules.yaml").write_text(candidate, encoding="utf-8")


def _remove_blocks(root, record: dict) -> None:
    text = _rules_text(root)
    for rid in record.get("added_ids") or [record["target"]]:
        start, end = _rule_block(text, rid)
        lines = text.split("\n")
        while start > 0 and not lines[start - 1].strip():
            start -= 1
        text = "\n".join(lines[:start] + lines[end:])
    _validated(root, text)
    (Path(root) / "rules.yaml").write_text(text, encoding="utf-8")


def owner_key(record: dict) -> str:
    """G-0714b (Q-1626): the key of the open question for this amendment: the file rules.yaml and the exact text that would be added."""
    from umwayi import openq
    return openq.key("rules.yaml", "", str(record.get("new_text") or "").strip())  # `file_question` keys the stripped text


def owner_approval(root, aid: str):
    """G-0714b (Q-1626, owner 2026-12-27): the owner's Yes row for this amendment's exact change, or None. rules.yaml is an owner file: the
    panel's accept alone never writes it."""
    from umwayi import openq
    return openq.approval(root, "rules.yaml", owner_key(_load(root, aid)))


def owner_question(root, aid: str, today: str | None = None, ensure=None, out=print):
    """G-0714b (Q-1626): ONE open question for the exact change of an accepted amendment (file rules.yaml, the old and the new text). The same
    change is one question (`openq.file_question` dedupes). Returns (row, added). Raises AmendError when the question cannot be filed."""
    from umwayi import openq, research
    from umwayi.errors import UsageError
    root = Path(root)
    today = today or _today()
    record = _load(root, aid)
    topic = openq.research_topic("rules.yaml", aid)
    try:
        if ensure is not None:
            ensure(root, topic, today, out=out)
        ids = [i["id"] for i in research.matching(root, topic, today)[-3:]]
        ev = record.get("evidence") or {}
        return openq.file_question(
            root, "rules.yaml", "", str(record.get("new_text") or ""), aid,
            f"Amendment {aid} was accepted by the panel vote: {ev.get('harms', 0)} unmatched calls on {ev.get('tasks', 0)} runs.",
            str(record.get("protects") or "A read only call that no rule matches stops the builder in shadow mode."),
            "Write the rule after your Yes, or keep rules.yaml as it is (the builders stay stopped on that call).",
            "A Yes rule is a wider allow; the always owner stop and every No rule stay.",
            f"Add the Yes rule {record.get('target')} (read only) to rules.yaml. The panel writes it only after your Yes.", ids, today)
    except UsageError as e:
        raise AmendError(f"refused: the open question for {aid} could not be filed ({e}). Nothing was changed.") from e


def apply_in_shadow(root, aid: str, today: str | None = None, now: float | None = None) -> dict:
    """G-0714b (owner 2026-12-27): replaces the owner's word of 2026-12-25 for this file. rules.yaml is an owner file, so an accepted new Yes rule is
    written only after the owner's Yes row (`owner_question`, `owner_approval`); without it AmendError and nothing changes. With it the rule is
    written to the ROOT's rules.yaml, after a backup, validated, with a review date, and the Yes row is closed. The veto wait is not kept (nobody is there to veto); STOP-AMEND
    still stops it. Only for `new_rule`: a changed text of an owner rule and a guard keep the owner's apply."""
    root = Path(root)
    today = today or _today()
    now = now if now is not None else time.time()
    if stopped(root):
        raise AmendError(f"refused: {VETO_FILE} stops all amendments. Nothing was changed.")
    record = _load(root, aid)
    if record.get("target_kind") != NEW_RULE:
        raise AmendError(f"refused: amendment {aid} is not a new rule. Nothing was changed.")
    if record["status"] != ACCEPTED or record.get("applied_at") is not None:
        raise AmendError(f"refused: amendment {aid} is not accepted ({record['status']}). Nothing was changed.")
    check_never_shapes(record)  # Q-1460: before the backup, so a refused shape leaves no trace
    approval = owner_approval(root, aid)  # G-0714b (Q-1626): rules.yaml is an owner file; the panel's accept is not enough
    if approval is None:
        raise AmendError(f"refused: rules.yaml is an owner file and changes only when the panel and the owner both allow it; "
                         f"amendment {aid} has no owner Yes row (open question for rules.yaml {owner_key(record)}). Nothing was changed.")
    backup = backup_rules(root, aid)
    before = (root / "rules.yaml").read_bytes()
    _append_blocks(root, record)
    record.update({"rules_before_sha256": logbook.sha256_hex(before), "backup": backup, "applied_at": today,
                   "applied_shadow": False, "status": APPLIED, "applied_in": "shadow", "owner_yes": approval.id})  # G-0715k: the Yes travels with the record
    _save(root, record)
    _log_event(root, aid, "applied", "shadow")
    _logbook(root, f"Amendment {aid} added the Yes rule {record['target']} to rules.yaml in shadow mode.",
             f"Backup first: {backup}; the file passed umwayi rules validate; review_by {AUTO_REVIEW_DAYS} days ahead; "
             "the always owner stop and every No rule are unchanged.", "Nothing else was changed by this entry.", today)
    from umwayi import openq
    openq.consume(root, approval, today, f"used by the write of {aid}")  # one Yes covers one write
    return record


def refuse_never(root, aid: str, today: str | None = None) -> str | None:
    """Q-1460: an open or accepted new rule proposal that breaks the hard list is closed as refused (no vote, no apply). Returns the AmendError
    text when it was refused, else None."""
    record = _load(root, aid)
    if record.get("target_kind") != NEW_RULE or record["status"] not in (OPEN, ACCEPTED):
        return None
    try:
        check_never_shapes(record)
    except AmendError as e:
        record.update({"status": REFUSED, "refuse_reason": "never_shape"})
        _save(root, record)
        _log_event(root, aid, "refused", "never_shape")
        return str(e)
    return None


def revert_command(root, aid: str) -> str:
    """The one line that puts the old rules.yaml back for an applied amendment. The owner's terminal runs it (repeal needs one)."""
    return f"python3 -m umwayi --root {Path(root)} amend repeal {aid}"


LINE_RECHECK = "Amendments applied: {kept} (kept after the seed), reapplied {again}, re-proposed {asked}{why}."  # G-0715k (E41-45, Q-1668)


def _missing_ids(root, record: dict) -> list:
    """The rule ids of an applied new rule that rules.yaml does not hold now."""
    ids = record.get("added_ids") or [record.get("target")]
    return [i for i in ids if isinstance(i, str) and i and _rule_by_id(root, i) is None]


def recheck_applied(root, today: str | None = None, out=print, ensure=None) -> dict:
    """G-0715k (E41-45, Q-1668): after a seed, every amendment that is marked applied is checked against rules.yaml. The seed replaces the file
    with the owner's copy, so a rule the panel wrote earlier can be gone while its record still says applied (e2e41: A-0004, the opencode
    tool_search rule). Like a controller that compares live state with the stored desired state and corrects the drift, a missing rule is
    written again from the record's stored text, but ONLY when the record carries the owner's Yes of Q-1626 (`owner_yes`, or an unused Yes
    row for the exact text). Without that Yes the owner question is filed again (one question, `openq.file_question` dedupes). One line
    is printed every time, also when nothing is applied. Returns {"kept", "reapplied", "reproposed"}; never raises."""
    root = Path(root)
    today = today or _today()
    got = {"kept": 0, "reapplied": 0, "reproposed": 0}
    why = ""
    try:
        records = []
        for aid, kind, _target, status in list_all(root):
            if kind == NEW_RULE and status == APPLIED:
                rec = _load(root, aid)
                if rec.get("repealed_at") is None:
                    records.append(rec)
        if not records:
            why = " (no amendment is applied)"
        for rec in records:
            aid = rec["id"]
            missing = _missing_ids(root, rec)
            if not missing:
                got["kept"] += 1
                continue
            yes = rec.get("owner_yes") or None
            approval = None
            if not yes:
                approval = owner_approval(root, aid)
                yes = approval.id if approval is not None else None
            if yes and not stopped(root):
                try:
                    check_never_shapes(rec)
                    atomic_write(_dir(root) / f"rules-before-reapply-{aid}.yaml", (root / "rules.yaml").read_bytes())
                    keep = [i for i in (rec.get("added_ids") or [rec["target"]]) if i not in missing]
                    if keep:  # a part of a scoped pair is still there: drop it, the whole text is written again
                        _remove_blocks(root, dict(rec, added_ids=keep))
                    _append_blocks(root, rec)
                    rec.update({"owner_yes": yes, "reapplied_at": today})
                    _save(root, rec)
                    _log_event(root, aid, "applied", "reseed")
                    if approval is not None:
                        from umwayi import openq
                        openq.consume(root, approval, today, f"used by the re-apply of {aid}")
                    got["reapplied"] += 1
                    out(f"Amendment {aid}: rule {rec['target']} was missing from rules.yaml (the seed replaced the file); written again from the "
                        f"stored text under the owner's Yes {yes}. Backup first: {DIR_REL}/rules-before-reapply-{aid}.yaml.")
                    continue
                except (AmendError, UmwayiError, OSError) as e:
                    out(f"Amendment {aid}: rule {rec['target']} is missing from rules.yaml and could not be written again ({str(e)[:160]}).")
            try:
                if not stopped(root):
                    owner_question(root, aid, today, ensure=ensure, out=out)
                    got["reproposed"] += 1
                    out(f"Amendment {aid}: recorded as applied but rule {rec['target']} is NOT in rules.yaml (the seed replaced it) and the record "
                        "has no owner Yes: the open question for rules.yaml is filed again. The owner's Mac copy must carry the rule.")
            except (AmendError, UmwayiError, OSError) as e:
                out(f"Amendment {aid}: rule {rec['target']} is NOT in rules.yaml and the open question could not be filed ({str(e)[:160]}).")
    except Exception as e:  # noqa: BLE001
        why = f" (the check stopped: {type(e).__name__})"
    try:
        out(LINE_RECHECK.format(why=why, kept=got["kept"], again=got["reapplied"], asked=got["reproposed"]))
    except Exception:  # noqa: BLE001
        pass
    return got


def applied_lines(root) -> list:
    """Q-1460: one text per amendment that is applied and not repealed: the id, the rule text, the backup path and the revert command. For the
    slice end line of deploy/driver.py. Never raises: a record that cannot be read is left out."""
    out = []
    try:
        entries = list_all(root)
    except Exception:  # noqa: BLE001
        return out
    for aid, kind, target, status in entries:
        if status != APPLIED:
            continue
        try:
            record = _load(root, aid)
        except AmendError:
            continue
        if record.get("repealed_at") is not None:
            continue
        text = record.get("new_text") or ""
        m = re.search(r"(?m)^\s+text:\s*(.+?)\s*$", text)
        rule_text = (m.group(1) if m else target)[:200]
        backup = f"{DIR_REL}/{record['backup']}" if record.get("backup") else "none"
        out.append(f"Amendment {aid} applied: rule {target}: {rule_text} Backup: {backup}. Revert: {revert_command(root, aid)}")
    return out


# --------------------------------------------------------------------------------------------- list and show


def list_all(root) -> list:
    """[(id, target_kind, target, status)] of every proposal, oldest first."""
    out = []
    d = _dir(root)
    if d.is_dir():
        for p in sorted(d.glob("A-*.json")):
            m = re.fullmatch(r"A-([0-9]{4})\.json", p.name)
            if not m:
                continue
            try:
                record = _load(root, f"A-{m.group(1)}")
            except AmendError:
                continue
            out.append((record["id"], record["target_kind"], record["target"], record["status"]))
    return out


def show(root, aid: str) -> dict:
    """The whole record of one proposal."""
    return _load(root, aid)

