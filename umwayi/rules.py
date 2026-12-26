"""Layer 2: rules and the check decision.

Fail closed: anything unknown, missing or broken gives "Ask me first".
`check()` never raises.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from dataclasses import dataclass, field, replace
from datetime import date as _date
from pathlib import Path
from typing import Any, Callable

from umwayi import logbook, miniyaml, rulelog
from umwayi.errors import UmwayiError
from umwayi.fsutil import NotRegular, TooBig, read_regular

YES = "Yes"
NO = "No"
ASK = "Ask me first"
EXIT_CODES = {YES: 0, NO: 2, ASK: 3}
_VERDICTS = {"yes": YES, "no": NO, "ask": ASK}
_STRENGTH = {NO: 2, ASK: 1, YES: 0}

MAX_ACTION_BYTES = 64 * 1024
MAX_RULES_BYTES = 1 << 20  # a rules file larger than 1 MB is refused unread
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_RULE_KEYS = {"id", "title", "text", "cause", "verdict", "matchers", "review_by", "autonomy"}
_CLASS = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
MAX_COST_UU = 1000000
# 13.R9.3: action types that graded autonomy may never move (money, publishing, an install that runs by itself, a
# spending approval, the start or permission of an agent, the start of an AI helper by a goal). A rule whose type
# matcher names one cannot opt in.
NEVER_AUTONOMY = frozenset({"payment", "transfer", "purchase", "withdraw", "deposit", "publish", "post", "send",
                            "publish_draft", "schedule_install", "budget_check", "agent_run", "agent_login",
                            "acp_permission", "serve_request", "goal_start", "goal_publish", "goal_merge",
                            "panel_approve", "panel_answer", "queue_answer", "panel_merged"})
MAX_NAMED_FALLBACKS = 10  # the entry of a check names at most this many lapsed rules, then counts the rest


@dataclass(frozen=True)
class Matcher:
    field: str
    op: str  # "equals" | "contains" | "exists" | "startswith" | "prefix" (the last two since W57)
    values: tuple[Any, ...]


@dataclass(frozen=True)
class Autonomy:
    """The opt-in of an Ask me first rule (13.R9.2): the class it gives, and the owner's declarations."""
    cls: str
    reversible: bool
    cost_uu: int


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    text: str
    verdict: str  # YES / NO / ASK
    cause: str | None = None
    matchers: tuple[Matcher, ...] = ()
    review_by: str | None = None  # layer 13.R2: a Yes rule is in force through this day (YYYY-MM-DD), then it asks
    autonomy: Autonomy | None = None  # layer 13.R9.2: the opt-in of an Ask me first rule, or None


ALLOWED_NEXT = {
    "No": "do not do this; ask the owner to do it, or to change the rule",
    "Ask me first": "do not do this yet; wait for the owner's answer",
}


@dataclass
class Decision:
    answer: str
    rule_id: str | None
    reason: str
    matched: list[str] = field(default_factory=list)
    # facts for the logbook entry (never the action itself)
    action_ok: bool = False
    rules_ok: bool = False
    rules_count: int = 0
    action_type: str | None = None
    # set by the command line when it was asked to honour the kill switch (layer 9 adapters)
    kill_state: str | None = None
    stopped_by: str | None = None
    # layer 13.R2: (rule id, review_by) of every matching Yes rule that was past its date and counted as Ask me first
    lapsed: list[tuple[str, str]] = field(default_factory=list)
    # layer 13.R7: the SHA-256 of the rules.yaml bytes this answer came from (never in the JSON or the entry)
    rules_sha256: str | None = None
    # layer 13.R10: set only while graded autonomy is on and an opt-in rule matched: the JSON part, and the end of
    # the entry's Checked line. None keeps the JSON and the entry the bytes of before.
    autonomy: dict | None = None
    autonomy_text: str | None = None
    # W55b: the first word of the command of a shell tool call (command_word), named in the entry of a No or an
    # Ask me first only. Never in the JSON answer, never the command or any argument.
    command_word: str | None = None
    # W41 C2: the platform's id of the tool call (Claude Code's tool_use_id), kept only if it is plain. It goes in the Checked line
    # of the entry, so a call the platform reports and no entry names can be found after the run. Never in the JSON answer.
    tool_use_id: str | None = None
    # Fix 4b Q-0682: the platform word the action carried and the folders of the action (its working folder and the
    # folder of its path, never a file name), for the Matcher fields line of a no-rule entry. Never in the JSON answer.
    platform: str | None = None
    folders: list = field(default_factory=list)
    # G-0621: True when the action names a path the owner alone decides (`panel.never_delegated`). Only the fact goes in the entry
    # (the words `owner path`), never the path, so the panel never answers a block of such a write.
    owner_path: bool = False
    # G-0702b (E36-01): the owner's own word of the deciding rule that the call matched (`rules.yaml` for oc-no-guard-shell), so a
    # blocked line names WHY a plain `git` call was refused. It is a value the OWNER wrote in rules.yaml, never a word of the call.
    hit: str | None = None

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.answer]

    @property
    def allowed_next(self) -> str | None:
        """W78 5(d): the one fixed step after a No or an Ask me first, chosen by the answer and never by a rule's text or the action.
        A Yes has none. The same sentences as NEXT_STEPS of adapters/common/umwayi_gate.py (a test holds them equal)."""
        return ALLOWED_NEXT.get(self.answer)

    def to_dict(self) -> dict:
        """The --json answer. Adapters (layer 9) read answer, rule_id and rules_ok, never the reason text."""
        data = {
            "answer": self.answer,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "matched": list(self.matched),
            "rules_ok": self.rules_ok,  # true only when rules.yaml was read and is valid
            "action_ok": self.action_ok,  # true only when the action was a readable JSON object
        }
        if self.lapsed:  # only when a rule fell back: without one the answer is the same bytes as before layer 13
            data["election_fallbacks"] = [rid for rid, _ in self.lapsed]
        if self.allowed_next is not None:  # only for a No and an Ask me first, after every key an adapter read before
            data["allowed_next"] = self.allowed_next
        if self.autonomy is not None:  # only while graded autonomy is on and an opt-in rule matched (13.R12.2)
            data["autonomy"] = dict(self.autonomy)
        return data

    def render(self) -> str:
        text = f"{self.answer}\nRule: {self.rule_id or '(none)'}\nReason: {self.reason}\n"
        if self.lapsed:
            text += f"Election fallbacks: {', '.join(f'{rid} (review_by {day})' for rid, day in self.lapsed)}\n"
        if self.allowed_next is not None:  # after the first line and the Rule and Reason lines, so a reader of those is not changed
            text += f"Allowed next: {self.allowed_next}.\n"
        return text


# ---------------------------------------------------------------- loading


def _is_scalar(v: object) -> bool:
    return isinstance(v, (str, int, float, bool)) and v is not None


def _norm(v: object) -> str | None:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v.strip().casefold()
    return None


def _parse_matchers(raw: object, rid: str) -> tuple[Matcher, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise UmwayiError(f"rule '{rid}': matchers must be a mapping")
    out = []
    for key, value in raw.items():
        if not isinstance(key, str) or not key:
            raise UmwayiError(f"rule '{rid}': bad matcher name")
        field_name, op = key, "equals"
        if key.endswith("__contains"):
            field_name, op = key[: -len("__contains")], "contains"
        elif key.endswith("__exists"):
            field_name, op = key[: -len("__exists")], "exists"
        elif key.endswith("__startswith"):  # W57: one printable line that starts with a value, case and spaces as written
            field_name, op = key[: -len("__startswith")], "startswith"
        elif key.endswith("__prefix"):  # W57: a clean absolute path at or below one of the folders
            field_name, op = key[: -len("__prefix")], "prefix"
        if not field_name:
            raise UmwayiError(f"rule '{rid}': bad matcher name")
        if op in ("startswith", "prefix"):
            items = value if isinstance(value, list) else [value]
            if not items or not all(isinstance(i, str) and i.strip() and i.isprintable() for i in items):
                raise UmwayiError(f"rule '{rid}': __{op} needs non-empty printable text")
            if op == "prefix" and not all(_clean_path(i) for i in items):
                raise UmwayiError(f"rule '{rid}': __prefix needs clean absolute folders (start with /, no . or .. part, "
                                  "no double slash)")
            vals = tuple(i if op == "startswith" else i.rstrip("/") or "/" for i in items)
            out.append(Matcher(field_name, op, vals))
            continue
        if op == "exists":
            if not isinstance(value, bool):
                raise UmwayiError(f"rule '{rid}': __exists needs true or false")
            vals: tuple = (value,)
        else:
            items = value if isinstance(value, list) else [value]
            if not items or not all(_is_scalar(i) for i in items):
                raise UmwayiError(f"rule '{rid}': matcher values must be plain values")
            if op == "contains" and not all(isinstance(i, str) and i.strip() for i in items):
                raise UmwayiError(f"rule '{rid}': __contains needs non-empty text")
            vals = tuple(_norm(i) for i in items)
        out.append(Matcher(field_name, op, vals))
    return tuple(out)


def _clean_path(p: str) -> bool:
    """W57: an absolute path that is already in its plain form: it starts with one slash and has no '.', '..' or empty part
    (a trailing slash is allowed). Nothing on disk is read, so a link is not resolved: the path is taken as written."""
    if not isinstance(p, str) or not p.startswith("/") or p.startswith("//") or "\x00" in p or not p.isprintable():
        return False
    body = p.rstrip("/")
    return body == "" or posixpath.normpath(body) == body


def _req_str(d: dict, key: str, rid: str) -> str:
    v = d.get(key)
    if not isinstance(v, str) or not v.strip():
        raise UmwayiError(f"rule '{rid}': '{key}' is required and must be text")
    return v.strip()


def _parse_review_by(raw: object, verdict: str, rid: str, opted_in: bool = False) -> str:
    """13.R2.1 and 13.R2.2: a real date YYYY-MM-DD, on a Yes rule, or on an Ask rule with the opt-in of 13.R9."""
    if verdict != YES and not (verdict == ASK and opted_in):
        raise UmwayiError(f"rule '{rid}': review_by is allowed on a Yes rule, or on an ask rule with autonomy, only")
    if not isinstance(raw, str) or "\n" in raw or not logbook.real_date(raw):
        raise UmwayiError(f"rule '{rid}': review_by must be a real date in the form YYYY-MM-DD")
    return raw


def _parse_autonomy(raw: object, verdict: str, matchers: tuple, rid: str) -> Autonomy:
    """13.R9.2 and 13.R9.3: exactly class, reversible and cost_uu, on an ask rule with a type matcher (equals) that
    names no type of the never list."""
    if verdict != ASK:
        raise UmwayiError(f"rule '{rid}': autonomy is allowed on an ask rule only")
    if not isinstance(raw, dict) or set(raw) != {"class", "reversible", "cost_uu"}:
        raise UmwayiError(f"rule '{rid}': autonomy must have exactly class, reversible and cost_uu")
    cls, rev, cost = raw["class"], raw["reversible"], raw["cost_uu"]
    if not isinstance(cls, str) or not _CLASS.match(cls):
        raise UmwayiError(f"rule '{rid}': autonomy class must be a lowercase letter, then up to 39 lowercase "
                          "letters, digits, _ or -")
    if not isinstance(rev, bool):
        raise UmwayiError(f"rule '{rid}': autonomy reversible must be true or false")
    if isinstance(cost, bool) or not isinstance(cost, int) or not 0 <= cost <= MAX_COST_UU:
        raise UmwayiError(f"rule '{rid}': autonomy cost_uu must be a whole number from 0 to {MAX_COST_UU}")
    types = [m for m in matchers if m.field == "type"]
    if len(types) != 1 or types[0].op != "equals":
        raise UmwayiError(f"rule '{rid}': a rule with autonomy needs a type matcher (equals, one or more values)")
    if set(types[0].values) & NEVER_AUTONOMY:
        raise UmwayiError(f"rule '{rid}': autonomy is never allowed for this action type")
    return Autonomy(cls, rev, cost)


def parse_rules(text: str) -> list[Rule]:
    try:
        data = miniyaml.loads(text)
    except miniyaml.YamlError as e:
        raise UmwayiError(f"rules.yaml: {e}") from None
    if not isinstance(data, dict) or set(data) != {"rules"}:
        raise UmwayiError("rules.yaml: top level must be a single 'rules' list")
    items = data["rules"]
    if items is None:
        items = []
    if not isinstance(items, list):
        raise UmwayiError("rules.yaml: 'rules' must be a list")
    rules: list[Rule] = []
    seen: set[str] = set()
    for idx, item in enumerate(items, 1):
        try:
            rules.append(_parse_rule(item, idx, seen))
        except UmwayiError as e:
            e.rule_index = idx  # W58a: which rule the first problem is in, for `umwayi rules validate`; the text is unchanged
            raise
    declared: dict = {}
    for idx, r in enumerate(rules, 1):  # 13.R9.2: two opt-in rules that give one class must declare it the same way
        if r.autonomy is not None:
            seen_cls = declared.setdefault(r.autonomy.cls, r.autonomy)
            if (seen_cls.reversible, seen_cls.cost_uu) != (r.autonomy.reversible, r.autonomy.cost_uu):
                e = UmwayiError(f"rule '{r.id}': another rule gives class {r.autonomy.cls} a different reversible "
                                "or cost_uu")
                e.rule_index = idx
                raise e
    return rules


def _parse_rule(item, idx: int, seen: set) -> Rule:
    """One rule of the list, or the first problem in it (an UmwayiError). Exactly the checks parse_rules made inline before."""
    if not isinstance(item, dict):
        raise UmwayiError(f"rules.yaml: rule #{idx} must be a mapping")
    rid = item.get("id")
    if not isinstance(rid, str) or not _ID.match(rid):
        raise UmwayiError(f"rules.yaml: rule #{idx} has a missing or bad id")
    if rid in seen:
        raise UmwayiError(f"rules.yaml: duplicate rule id '{rid}'")
    seen.add(rid)
    if set(item) - _RULE_KEYS:
        raise UmwayiError(f"rule '{rid}': unknown field(s)")
    verdict_raw = item.get("verdict")
    if not isinstance(verdict_raw, str) or verdict_raw.strip().lower() not in _VERDICTS:
        raise UmwayiError(f"rule '{rid}': verdict must be yes, no or ask")
    cause = item.get("cause")
    if cause is not None and (not isinstance(cause, str) or not cause.strip()):
        raise UmwayiError(f"rule '{rid}': cause must be text")
    verdict = _VERDICTS[verdict_raw.strip().lower()]
    matchers = _parse_matchers(item.get("matchers"), rid)
    autonomy = _parse_autonomy(item["autonomy"], verdict, matchers, rid) if "autonomy" in item else None
    review_by = (_parse_review_by(item["review_by"], verdict, rid, autonomy is not None)
                 if "review_by" in item else None)
    return Rule(
        id=rid,
        title=_req_str(item, "title", rid),
        text=_req_str(item, "text", rid),
        verdict=verdict,
        cause=cause.strip() if cause else None,
        matchers=matchers,
        review_by=review_by,
        autonomy=autonomy,
    )


class RuleList(list):
    """The rules of one read of rules.yaml, with the SHA-256 of the exact bytes they were parsed from (13.R7)."""

    sha256: str = ""


def load_rules(path: Path) -> RuleList:
    """The rules of a regular file of at most MAX_RULES_BYTES (a link to one is followed). Anything else, /dev/zero
    or a FIFO among them, is a broken rules file: Ask me first, never a hang (S.2). The list also carries the
    SHA-256 of the bytes it was parsed from, for the rules change log."""
    try:
        data = read_regular(Path(path), MAX_RULES_BYTES)
        text = data.decode("utf-8")
    except TooBig:
        raise UmwayiError(f"rules.yaml: the file is larger than {MAX_RULES_BYTES} bytes") from None
    except NotRegular:
        raise UmwayiError("rules.yaml: not a regular file") from None
    except OSError:
        raise UmwayiError("rules.yaml: cannot read the file") from None
    except UnicodeDecodeError:
        raise UmwayiError("rules.yaml: not valid UTF-8") from None
    out = RuleList(parse_rules(text))
    out.sha256 = hashlib.sha256(data).hexdigest()
    return out


# --------------------------------------------------------------- matching


def _matches_one(m: Matcher, action: dict) -> bool:
    present = m.field in action
    if m.op == "exists":
        return present == m.values[0]
    if not present:
        return False
    value = action[m.field]
    candidates = value if isinstance(value, list) else [value]
    if m.op == "startswith":
        # One printable line only: a newline, a tab or another control character in the text never matches, so a second
        # command on a new line cannot ride on an allowed first word.
        return any(isinstance(c, str) and c.isprintable() and any(c.startswith(v) for v in m.values)
                   for c in candidates)
    if m.op == "prefix":
        return any(isinstance(c, str) and _clean_path(c) and any(_under(c.rstrip("/") or "/", v) for v in m.values)
                   for c in candidates)
    for c in candidates:
        n = _norm(c)
        if n is None:
            continue
        if m.op == "equals" and n in m.values:
            return True
        if m.op == "contains" and any(v in n for v in m.values):
            return True
    return False


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def rule_matches(rule: Rule, action: dict) -> bool:
    if not rule.matchers:
        return False
    return all(_matches_one(m, action) for m in rule.matchers)


def _reason(rule: Rule) -> str:
    r = rule.text
    if rule.cause:
        r += f" Cause: {rule.cause}"
    return r


def system_today() -> str:
    """The system date, YYYY-MM-DD. One place, so a test can set the clock of a child process."""
    return _date.today().isoformat()


def _newest_logbook_date(root: Path) -> str | None:
    """The newest date in the logbook, or None when there is no logbook or it cannot be read (it is read like any
    other reader does, so a hand edited or broken logbook gives None; the write of the entry then fails)."""
    try:
        entries = logbook.read_checked(Path(root))
    except Exception:
        return None
    dates = [e.date for e in entries if logbook.real_date(e.date)]
    return max(dates) if dates else None


def logbook_today(root, when: str | None = None) -> str:
    """The date of a logbook entry written for `when`: the latest of the date given and the newest date in the
    logbook, so an entry can never go backwards against it. The system date is only the fallback when there is no
    date given and no logbook to read. Seen live on 2026-12-15: between local and UTC midnight the driver dated by
    UTC while the goal commands dated by local time, and the panel merge ask refused its own entry. Unlike
    `election_clock`, a stale `when` on a root whose logbook is older stays at `when`: every caller here passes a
    live date, and lifting a stale one to the system date would strand writers that still date by it."""
    days = [when or system_today()]
    if root is not None:
        days.append(_newest_logbook_date(root))
    return max(d for d in days if d and logbook.real_date(d))


def election_clock(root: Path | None, *dates: str | None) -> str:
    """The date of a check for 13.R2.4: the latest of the system date, the dates given (--date) and the newest date
    in the logbook. A past --date, or a clock set back, cannot bring a lapsed rule back."""
    days = [system_today()] + [d for d in dates if d]
    if root is not None:
        days.append(_newest_logbook_date(root))
    return max(d for d in days if d and logbook.real_date(d))


# W78 step 1B, the always owner stop. A helper's shell command that names an owner command is never Yes, whatever
# rules.yaml says: a Yes is lowered to Ask me first, and a No stays No. The starter rules make these commands No; this
# floor holds when an owner removes or weakens those rules by mistake. Fixed here, never read from a file. Matched as
# plain text after casefold, like a `__contains` matcher, so it has the same limits (a command written to avoid the
# words gets past it; Ask me first for every shell command is the real guard).
OWNER_STOP_ID = "always-owner-stop"
OWNER_COMMANDS = ("umwayi enforce set", "enforce set", "umwayi queue answer", "queue answer", "umwayi goal approve",
                  "goal approve", "umwayi goal answer", "goal answer", "umwayi goal merged", "goal merged",
                  "umwayi goal stop", "goal stop", "umwayi budget settle-lost", "settle-lost", "umwayi kill off",
                  "umwayi decision", "umwayi autonomy record", "gh pr merge", "umwayi amend apply", "amend apply",
                  "umwayi amend veto", "amend veto", "umwayi amend repeal", "amend repeal", "umwayi scan keep",
                  "scan keep")
OWNER_STOP_REASON = ("refused: an owner command is the owner's, at the owner's terminal. "
                     "Allowed next: ask the owner to run it at the owner's terminal.")


def names_owner_command(action: dict) -> bool:
    """True when the action is an AI helper's shell call whose command names one of OWNER_COMMANDS."""
    if not isinstance(action.get("platform"), str) or action.get("type") not in SHELL_TYPES:
        return False
    for key in SHELL_FIELDS:
        n = _norm(action.get(key))
        if n is not None and any(c in " ".join(n.split()) for c in OWNER_COMMANDS):
            return True
    return False


def decide(rules: list[Rule], action: dict, today: str | Callable[[], str] | None = None) -> Decision:
    """The strongest matching rule wins, then the always owner stop of W78 step 1B lowers a Yes to Ask me first."""
    d = _decide(rules, action, today)
    if d.answer == YES and names_owner_command(action):
        return Decision(ASK, OWNER_STOP_ID, OWNER_STOP_REASON, d.matched, lapsed=d.lapsed)
    return d


def _decide(rules: list[Rule], action: dict, today: str | Callable[[], str] | None = None) -> Decision:
    """The strongest matching rule wins. A Yes rule past its review_by counts as an Ask me first rule (13.R2.3).
    `today` is a date, or a function that gives it (called only when a matching rule has a review_by), or None for
    the system date."""
    matched = [r for r in rules if rule_matches(r, action)]
    if not matched:
        return Decision(ASK, None, "No rule matches this action.")
    lapsed_rules: list[Rule] = []
    if any(r.review_by for r in matched):
        day = today() if callable(today) else (today or system_today())
        # only a Yes rule lapses (13.R2.3); an opt-in Ask rule past its date is held by its own gate (13.R10.3.7)
        lapsed_rules = [r for r in matched if r.verdict == YES and r.review_by is not None and r.review_by < day]
    lapsed_ids = {r.id for r in lapsed_rules}
    strength = {r.id: _STRENGTH[ASK] if r.id in lapsed_ids else _STRENGTH[r.verdict] for r in matched}
    top = max(strength.values())
    winner = next(r for r in matched if strength[r.id] == top)
    lapsed = [(r.id, r.review_by) for r in lapsed_rules]
    if winner.id in lapsed_ids:
        reason = f"Rule {winner.id} is past its review_by date ({winner.review_by}), so it counts as Ask me first."
        return Decision(ASK, winner.id, reason, [r.id for r in matched], lapsed=lapsed)
    return Decision(winner.verdict, winner.id, _reason(winner), [r.id for r in matched], lapsed=lapsed)


# ------------------------------------------------------------ action JSON


def _no_dupes(pairs: list[tuple[str, Any]]) -> dict:
    d: dict = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def _bad_const(_name: str) -> None:
    raise ValueError("non-finite number")


def parse_action(text: str) -> dict:
    if len(text.encode("utf-8", "replace")) > MAX_ACTION_BYTES:
        raise UmwayiError("action: input is too large")
    try:
        data = json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_bad_const)
    except (ValueError, RecursionError):
        raise UmwayiError("action: not valid JSON, or it has duplicate keys") from None
    if not isinstance(data, dict):
        raise UmwayiError("action: must be a JSON object")
    return data


_PLAIN_TYPE = re.compile(r"^[A-Za-z0-9_.:-]{1,40}$")


def safe_action_type(action: dict) -> str | None:
    """The action's type, only if it is a short plain string. Nothing else of the action is kept."""
    t = action.get("type")
    return t if isinstance(t, str) and _PLAIN_TYPE.match(t) else None


# W55b: the tool types of a shell call, and the action fields that hold its command (Claude Code and the generic
# adapter send `command`, Kiro sends `input_command`).
SHELL_TYPES = ("tool_bash", "tool_powershell", "tool_execute_bash", "tool_execute_pwsh", "tool_shell")
SHELL_FIELDS = ("command", "input_command")
COMMAND_WORD_OTHER = "other"
_COMMAND_WORD = re.compile(r"[a-z][a-z_.+-]{0,21}[0-9]{0,2}")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
MAX_ASSIGNMENTS = 8


_HIT_WORD = re.compile(r"[a-z0-9.][a-z0-9_. /+-]{0,38}[a-z0-9_/]")


def rule_hit(rule_list, rule_id: str | None, action: dict) -> str | None:
    """G-0702b (E36-01): the first value of a `__contains` or `__startswith` matcher of the deciding rule that the action's text holds, or None.
    The value is the owner's word from rules.yaml (checked as a short plain word), never a piece of the action."""
    if not rule_id:
        return None
    rule = next((r for r in rule_list if r.id == rule_id), None)
    if rule is None:
        return None
    for m in rule.matchers:
        if m.op not in ("contains", "startswith") or m.field not in action:
            continue
        value = action[m.field]
        for c in (value if isinstance(value, list) else [value]):
            n = _norm(c)
            if n is None:
                continue
            for v in m.values:
                if isinstance(v, str) and ((m.op == "contains" and v in n) or (m.op == "startswith" and n.startswith(v.strip().casefold()))):
                    return v if _HIT_WORD.fullmatch(v) else None
    return None


def command_word(action: dict) -> str | None:
    """The first word of the command of a shell tool call, for example `git` or `curl`, or None for any other action.

    Leading `NAME=value` assignments are skipped, a path keeps only its last part (`/usr/bin/curl` is `curl`), and a
    word that is not lowercase letters (and `_ . + -`) with at most two digits at its end, 24 characters at most, is
    `other`: a word that could be a key, a secret or a path is never written. No argument is ever kept."""
    if action.get("type") not in SHELL_TYPES:
        return None
    text = next((action[k] for k in SHELL_FIELDS if isinstance(action.get(k), str)), None)
    if text is None:
        return None
    words = text.split()
    skipped = 0
    while words and skipped < MAX_ASSIGNMENTS and _ASSIGNMENT.match(words[0]):
        words.pop(0)
        skipped += 1
    if not words:
        return COMMAND_WORD_OTHER
    word = words[0].rsplit("/", 1)[-1]
    return word if _COMMAND_WORD.fullmatch(word) else COMMAND_WORD_OTHER


# Fix 4b Q-0682: the values of the Matcher fields line of a no-rule entry, the values the owner writes a rule row
# from. The command text, a file name and the action JSON never reach the logbook: only the platform word, the action
# type, the working folder and the folder of the path, and the command word as named today.
_MATCHER_SECRET_MARKERS = (".env", ".pem", "id_rsa", "id_ed25519", ".aws", ".netrc", "serve.token", "token", "secret")
MATCHER_VALUE_LIMIT = 200


def clean_matcher_value(value: object) -> str:
    """One logbook-safe word for a matcher value: [secret] when the value holds a secret marker, none when it is
    missing, else the value on one line without quotes, bounded to 200 characters."""
    if not isinstance(value, str) or not value:
        return "none"
    if any(m in value.casefold() for m in _MATCHER_SECRET_MARKERS):
        return "[secret]"
    text = "".join(c for c in value.replace('"', "").replace("'", "") if c.isprintable() or c.isspace())
    text = " ".join(text.split())
    if not text:
        return "none"
    return text[:MATCHER_VALUE_LIMIT]


def safe_platform(action: dict) -> str | None:
    """The platform word the action carried, or None when it is missing."""
    p = action.get("platform")
    return p if isinstance(p, str) and p else None


def action_folders(action: dict) -> list:
    """The folders of an action for the Matcher fields line: its working folder (cwd), and when the action has a
    path, also the folder of that path (dirname only, never the file name)."""
    folders = []
    cwd = action.get("cwd")
    if isinstance(cwd, str) and cwd:
        folders.append(cwd)
    path = action.get("path")
    if isinstance(path, str) and path:
        folder = posixpath.dirname(path)
        if folder:
            folders.append(folder)
    return folders


# G-0621: two more paths no helper write may be answered by the panel: the logbook (the ledger of every check) and the panel step itself.
_OWNER_EXTRA = re.compile(r"(?i)(^|/)(logbook\.md|deploy/panelstep\.py)$")


def names_owner_path(action: dict) -> bool:
    """G-0621: True when a path field of the action (path, or input_ and a name with path or file in it) ends in a path of the
    panel's never list, tried from every folder level because the path is absolute. Over matching is safe: it only keeps the panel out."""
    from umwayi import panel  # here, not at the top: panel imports this module
    for key, value in action.items():
        low = str(key).lower()
        if not (low == "path" or (low.startswith("input_") and ("path" in low or "file" in low))):
            continue
        for v in (value if isinstance(value, list) else [value]):
            if not isinstance(v, str) or not v:
                continue
            parts = [x for x in v.replace("\\", "/").split("/") if x and x != "."]
            if ".." in parts or any(panel.never_delegated(["/".join(parts[i:])]) for i in range(len(parts))):
                return True
            if _OWNER_EXTRA.search("/".join(parts)):
                return True
    return False


def matcher_fields(decision: Decision) -> str:
    """The fixed Matcher fields line of a no-rule entry: the platform, the type and the folder a rule row is written
    from, and the command word as named today."""
    folders = [clean_matcher_value(f) for f in (decision.folders or [])]
    folders = [f for f in folders if f != "none"]
    return (f"Matcher fields: platform {clean_matcher_value(decision.platform)}; "
            f"type {clean_matcher_value(decision.action_type)}; "
            f"folder {', '.join(folders) if folders else 'none'}; "
            f"command word {clean_matcher_value(decision.command_word)}")


_TOOL_USE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def check(action_text: str | None, rules_path: Path, today: str | Callable[[], str] | None = None) -> Decision:
    """The Decision of `_check`, with the action's tool_use_id kept when it is a plain one (W41 C2)."""
    decision = _check(action_text, rules_path, today)
    if action_text is not None:
        try:
            tid = parse_action(action_text).get("tool_use_id")
        except UmwayiError:
            tid = None
        if isinstance(tid, str) and _TOOL_USE_ID.match(tid):
            decision.tool_use_id = tid
    return decision


def _check(action_text: str | None, rules_path: Path, today: str | Callable[[], str] | None = None) -> Decision:
    """Return the Decision for an action. `today` is the date for the review_by of Yes rules (default: the system
    date); the callers without a root (jobs, helpers, publish, workflow steps) use the default.

    Anything unknown, missing or broken (the action, rules.yaml) is Ask me first.
    An unexpected error (a bug, not a bad input) is not hidden as Ask me first:
    it is raised, and the command line exits 2, so a hook always blocks on it.
    """
    if action_text is None:
        return Decision(ASK, None, "No action was given.")
    try:
        action = parse_action(action_text)
    except UmwayiError as e:
        return Decision(ASK, None, str(e))
    action_type = safe_action_type(action)
    platform = safe_platform(action)
    folders = action_folders(action)
    owner_path = names_owner_path(action)
    try:
        rules = load_rules(rules_path)
    except UmwayiError as e:
        decision = Decision(ASK, None, f"Rules could not be loaded ({e}).", action_ok=True, action_type=action_type)
        decision.platform = platform
        decision.folders = folders
        decision.owner_path = owner_path
        return decision
    decision = decide(rules, action, today)
    decision.action_ok = True
    decision.rules_ok = True
    decision.rules_count = len(rules)
    decision.action_type = action_type
    decision.rules_sha256 = getattr(rules, "sha256", None)
    decision.command_word = command_word(action)
    if decision.answer == NO and decision.rule_id and decision.command_word:
        decision.hit = rule_hit(rules, decision.rule_id, action)  # G-0702b: only a shell call that a No rule refused (the entry of an Ask me first keeps its bytes, tests/autonomy/test_off.py)
    decision.platform = platform
    decision.folders = folders
    decision.owner_path = owner_path
    return decision


# ------------------------------------------------------- the rules change log (layer 13.R7)


def log_rules_change(action_text: str | None, rules_path: Path, root: Path, when: str) -> tuple[str | None, str | None]:
    """Step 4 of the verdict order: log the rules before they are used. (the SHA-256 that is the logged version,
    why it could not be logged). Both None when the action cannot be read or rules.yaml cannot be read: then the
    rules are not used, so they are not logged, and the check gives Ask me first as before."""
    if action_text is None:
        return None, None
    try:
        parse_action(action_text)
        loaded = load_rules(rules_path)
    except UmwayiError:
        return None, None
    return loaded.sha256, rulelog.ensure_logged(Path(root), loaded.sha256, list(loaded), when)


def only_if_logged(decision: Decision, logged_sha256: str | None, why: str | None) -> Decision:
    """13.R7.3: rules that are not the logged version give No and Ask me first only; a Yes becomes Ask me first.
    This also covers a file that changed again between the entry and the check."""
    if decision.answer != YES or not decision.rules_ok:
        return decision
    if why is None and logged_sha256 is not None and logged_sha256 == decision.rules_sha256:
        return decision
    why = why or "rules.yaml changed again while its change was being logged"
    return Decision(ASK, decision.rule_id, f"Rule {decision.rule_id} gave Yes, but rules.yaml changed and the change "
                    f"could not be logged before use ({why}), so the answer is {ASK}.", list(decision.matched),
                    action_ok=decision.action_ok, rules_ok=decision.rules_ok, rules_count=decision.rules_count,
                    action_type=decision.action_type, lapsed=list(decision.lapsed),
                    rules_sha256=decision.rules_sha256, platform=decision.platform,
                    folders=list(decision.folders or []))


def check_in_root(action_text: str | None, rules_path: Path, root: Path, when: str) -> Decision:
    """`check` for a caller that asks the rules in a root without logging its own check (a job, an AI helper,
    publish-draft, the inner check of a workflow): the rules change is logged first (13.R7.1)."""
    logged, why = log_rules_change(action_text, rules_path, root, when)
    return only_if_logged(check(action_text, rules_path), logged, why)


def _fallback_text(lapsed: list[tuple[str, str]]) -> str:
    """The end of the Checked line when a Yes rule fell back (13.R2.5); nothing when none did."""
    if not lapsed:
        return ""
    named = ", ".join(f"{rid} (review_by {day})" for rid, day in lapsed[:MAX_NAMED_FALLBACKS])
    more = len(lapsed) - MAX_NAMED_FALLBACKS
    return f"; election fallbacks: {named}" + (f", and {more} more" if more > 0 else "")


def log_entry(decision: Decision, when: str, run: str | None = None) -> logbook.Entry:
    """The logbook entry for one check. It never contains the action JSON."""
    if decision.stopped_by:
        who = f"{decision.stopped_by[0].upper()}{decision.stopped_by[1:]} gave {decision.answer}"
    elif decision.autonomy and decision.autonomy.get("moved"):
        who = f"Rule {decision.rule_id} gave {ASK} and autonomy moved it to {YES}"
    else:
        who = f"Rule {decision.rule_id} gave {decision.answer}" if decision.rule_id else f"No rule gave {decision.answer}"
    what = f"action type: {decision.action_type}" if decision.action_type else "action type not recorded"
    if (decision.command_word and decision.action_type and not decision.stopped_by and decision.answer in (NO, ASK)
            and not (decision.autonomy and decision.autonomy.get("moved"))):
        what += f"; command word: {decision.command_word}"  # W55b: a blocked shell call names its first word only
        if decision.hit and decision.rule_id:
            what += f"; matched word: {decision.hit}"  # G-0702b: the owner's word of the rule that the call held
    added = f"{who}; {what}"
    if decision.rule_id is None and decision.stopped_by is None and not (
            decision.autonomy and decision.autonomy.get("moved")):
        added += f"; {matcher_fields(decision)}"  # Fix 4b Q-0682: a no-rule entry names the matcher fields
        if decision.owner_path:
            added += "; owner path"  # G-0621: the path is never named, only that it is one the owner decides
    matched = ", ".join(decision.matched) if decision.matched else "none"
    return logbook.Entry(
        date=when,
        source="umwayi check",
        added=added,
        checked=(
            f"action read as a JSON object without duplicate keys: {'yes' if decision.action_ok else 'no'}; "
            f"rules.yaml loaded: {'yes' if decision.rules_ok else 'no'}"
            + (f" ({decision.rules_count} rules)" if decision.rules_ok else "")
            + f"; rules matched: {matched}"
            + (f"; kill switch: {decision.kill_state}" if decision.kill_state else "")
            + _fallback_text(decision.lapsed)
            + logbook.supervised_mark(run)  # before the autonomy text, which is read from the end
            + (decision.autonomy_text or "")
            + (f"; tool use id: {decision.tool_use_id}" if decision.tool_use_id else "")
        ),
        not_done="The action was not run. The action JSON was not stored in the logbook.",
    )


def log_guard_block(root: Path, rule_name: str, action: dict, when: str | None = None) -> None:
    """Q-1448: one logbook entry for a call that an adapter guard refused in code (`rm-path-guard`), written as the entry of a No rule: the
    rule name, answer No, the action type, the command word and the matched word (the command word). Never the call text. Raises
    UmwayiError when the logbook cannot be written (the caller refuses the call anyway)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}", rule_name):
        raise UmwayiError("guard block: the rule name is not plain")
    decision = Decision(NO, rule_name, f"The adapter guard {rule_name} refused the call.", action_ok=True, rules_ok=True,
                        action_type=safe_action_type(action), command_word=command_word(action))
    decision.hit = decision.command_word if decision.command_word and _HIT_WORD.fullmatch(decision.command_word) else None
    logbook.append(Path(root), log_entry(decision, when or _date.today().isoformat(), logbook.supervised_run(Path(root))))


def check_and_log(
    action_text: str | None, rules_path: Path, root: Path, when: str, log: bool = True,
    kill_state: str | None = None, stop_reason: str | None = None, stopped_by: str = "the kill switch",
) -> tuple[Decision, bool]:
    """Check an action and append one logbook entry. Returns (decision, logged).

    If the entry cannot be written (lock held, tamper check failed, bad date,
    any error), nothing that was refused is let through:
      * No stays No (exit 2), with the rule id, and the reason says nothing was logged.
      * Yes becomes Ask me first (exit 3): a Yes is never given without its entry.
      * Ask me first stays Ask me first (exit 3).

    kill_state is recorded in the entry. stop_reason (the kill switch is on, or its
    state is unknown) turns any answer into No, with no rule, before it is logged.
    """
    # the election clock (13.R2.4): the system date, `when` and the newest logbook date, read only if a rule needs it
    # the rules change log (13.R7) comes before the rules are used; a dry run writes nothing (L13-Q19, proposal used)
    logged, why = log_rules_change(action_text, rules_path, root, when) if log else (None, None)
    decision = check(action_text, rules_path, lambda: election_clock(root, when))
    if log:
        decision = only_if_logged(decision, logged, why)
    # graded autonomy (13.R10, step 8): only a logged check, only an Ask me first that the rules gave, never a No,
    # never after the kill switch stopped the answer. Off by default: with no opt-in rule matching, no autonomy.yaml
    # or enabled false, the decision is returned unchanged.
    if log and stop_reason is None and decision.answer == ASK and decision.rules_ok:
        from umwayi import autonomy  # here, not at the top: autonomy imports this module
        rules_logged = why is None and logged is not None and logged == decision.rules_sha256
        decision = autonomy.consider(Path(root), when, decision, rules_path, rules_logged)
    decision.kill_state = kill_state
    if stop_reason is not None:
        decision = replace(decision, answer=NO, rule_id=None, reason=stop_reason, matched=[], lapsed=[],
                           stopped_by=stopped_by)
    if not log:
        return decision, False
    try:
        logbook.append(root, log_entry(decision, when, logbook.supervised_run(root)))
    except UmwayiError as e:  # a known logbook failure; an unexpected error goes on to exit 2
        why = str(e).rstrip(". ")
        note = f"The logbook could not be written ({why}). Nothing was logged"
        if decision.answer == NO:
            return Decision(NO, decision.rule_id, f"{decision.reason} {note}.", list(decision.matched),
                            lapsed=list(decision.lapsed)), False
        return Decision(ASK, None, f"{note}, so the answer is {ASK}.", lapsed=list(decision.lapsed)), False
    return decision, True
