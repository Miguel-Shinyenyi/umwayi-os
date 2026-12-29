"""Reach the owner only when a person is needed or work is done (G-0256 T-05), over ntfy.

Messages are built here from fixed sentences, ids and counts. Nothing of a helper's output, no path, no code and no secret
can be part of one: `events` takes two `rootstate.RootState` values and returns words and numbers only. The topic is read
from the environment variable NTFY_TOPIC at the moment of sending (a Modal Secret sets it) and is never printed, logged
or kept. Each message sent, or not taken, over a usable topic prints one line with the UTC time, the title and the text.
A message that cannot be sent is counted and never raises: the work goes on. Every attempt through `tell` also keeps
one record in the state file with the UTC time, the text and the result word, never the topic.

Sent at once: needs owner (an open decision row, a task that needs the owner, a plan to approve, a stopped or failed
task), budget (50, 20, 10 percent of the day's cap left, and the stop at 5), done (a pull request opened, every task
merged), kill (the kill switch is on). Each once: what was sent is remembered in the driver's state file, as a receiver
remembers sequence numbers so that a repeat does no harm. Everything else is one digest a day.

Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

from umwayi import goalpacket as gp

TOPIC_ENV = "NTFY_TOPIC"  # the name only; the value is the owner's secret
SERVER_ENV = "NTFY_SERVER"
DEFAULT_SERVER = "https://ntfy.sh"
TIMEOUT_S = 10
MAX_TEXT = 300
MAX_RECORDS = 200  # how many newest per-notification records the state file keeps
BUDGET_STEPS = (50, 20, 10)  # percent of the day's cap that is left
STOP_PERCENT = 5
_TOPIC = re.compile(r"[A-Za-z0-9_-]{16,64}")  # long, so it cannot be guessed
_SERVER = re.compile(r"https://[A-Za-z0-9.-]{1,200}(?::[0-9]{1,5})?")
_TEST_SERVER = re.compile(r"http://127\.0\.0\.1:[0-9]{1,5}")  # a test's fake server on this computer
_SAFE = re.compile(r"[A-Za-z0-9 .,:#()%'_-]{1," + str(MAX_TEXT) + "}")
KINDS = {"owner": ("high", "Needs you"), "budget": ("default", "Budget"), "done": ("default", "Done"),
         "kill": ("urgent", "Kill switch"), "digest": ("low", "Daily digest"),
         "note": ("low", "For your information")}  # G-0694e (S3-14): a notice that asks nothing of a person (shadow mode: a stopped or failed task is the panel's)


@dataclass(frozen=True)
class Message:
    key: str  # what makes it the same message: sent once
    kind: str  # a key of KINDS
    text: str


def safe(text: str) -> bool:
    """True for a text of letters, digits and a few signs: no slash, no quote, no line break, nothing that could be a
    path, a link or code."""
    return isinstance(text, str) and bool(_SAFE.fullmatch(text))


_GOAL_ID = re.compile(r"G-[A-Z]?\d{4}")  # G-0497 (guide review G-0368, point 2): the only shapes a notice builds a command from
_TASK_ID = re.compile(r"T-\d{2}")
PLAN_REASONS = frozenset({"guard file"})  # the fixed reason words a notice may name
TASK_REASONS = frozenset(gp.REASONS["needs owner"])
SHADOW_ROUTED = frozenset(("config", "leftover", "unclear", "fix_cap", "ask", "stale", "busy", "pr_closed"))  # G-0677r: in shadow mode these are never a notice to the owner; G-0679a (RC8): `ask` is answered by the panel too; G-0686b (R3-13): `stale` and `busy` are retries the panel and the loop answer (`panel.ANSWER_REASONS`); N-40: `pr_closed` is checked against main, else a gap row


def goal_ok(goal) -> bool:
    return isinstance(goal, str) and bool(_GOAL_ID.fullmatch(goal))


def pair_ok(goal, task) -> bool:
    return goal_ok(goal) and isinstance(task, str) and bool(_TASK_ID.fullmatch(task))


def _ids(pairs) -> str:
    shown = [f"{g} {t}" for g, t in sorted(pairs)[:5]]
    more = len(pairs) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def with_lines(text: str, lines) -> str:
    """`text`, then as many of `lines` (the commands the owner can paste) as fit in MAX_TEXT, in order. The owner,
    2026-12-14: a notice that needs an answer carries the line that gives it, so the log does not have to be opened.
    A line that is not safe text is left out, and so is every line once one does not fit. The short form only: a
    notice may hold no slash, so no path and no `cd`. The owner types it in the root, as the log says."""
    out = text
    for n, line in enumerate(lines or ()):
        more = (" Paste: " if n == 0 else " Next: ") + line
        if not safe(line) or len(out) + len(more) > MAX_TEXT:
            break
        out += more
    return out


REFUSE_HINT = " Write no in place of yes to refuse."


def answer_line(goal: str, task: str) -> str:
    """The whole line, so it can be pasted as it is. Yes is the answer that goes on; `REFUSE_HINT` says the other."""
    if not pair_ok(goal, task):  # a goal or task id of another shape never reaches a command line
        return ""
    return f"umwayi goal answer {goal} {task} yes"


def plan_lines(goal: str) -> tuple:
    if not goal_ok(goal):
        return ()
    return (f"umwayi goal show {goal}", f"umwayi goal approve {goal} --builder NAME --tester NAME")


def percent_left(spent_uu, cap_uu) -> int | None:
    if not isinstance(spent_uu, int) or not isinstance(cap_uu, int) or cap_uu < 1:
        return None
    return max(0, (cap_uu - spent_uu) * 100 // cap_uu)


def events(project: str, day: str, old, new, cap_uu: int, open_mode: bool = False) -> list:
    """The messages that the change from `old` to `new` calls for. `old` may be None (the first look). Pure.
    Muse try 6, step 19: in open mode no budget percent or stop message is raised; the counted day cap is lifted."""
    out = []
    p = f"Project {project}"
    if new.kill:
        out.append(Message(f"kill:{day}", "kill", f"{p}: the kill switch is on. Nothing runs."))
    shadow = getattr(new, "shadow", False) is True  # G-0666b: no user in shadow mode; the panel and goal creation hold plans and queue decisions
    rows = set(new.owner_rows or ()) if not shadow else set()
    if rows:
        out.append(Message("rows:" + ",".join(sorted(rows)), "owner",
                           f"{p}: {len(rows)} queue decision(s) wait for you ({', '.join(sorted(rows)[:5])})."))
    tasks, was = new.tasks or {}, (old.tasks or {}) if old is not None else {}
    task_reasons = getattr(new, "task_reasons", None)
    if not isinstance(task_reasons, dict):
        task_reasons = {}
    handled = set(getattr(new, "handled", ()) or ())
    old_handled = set(getattr(old, "handled", ()) or ()) if old is not None else set()
    for state, kind, words in (("needs owner", "owner", "needs you"), ("failed", "owner", "failed"),
                               ("stopped", "owner", "was stopped")):
        found = {k for k, s in tasks.items() if s == state and (was.get(k) != state or k in old_handled) and k not in handled  # G-0527: handled by goal creation is no notice; once it is not, it is one
                 and isinstance(k, tuple) and len(k) == 2 and pair_ok(*k)}  # an id of another shape is dropped
        if shadow:  # G-0677r (e2e32): no owner reads it; these waits are gap rows or panel answers (`gapfeed.feed`, `gapfeed.feed_failed`)
            found = {k for k in found if state == "stopped" or (state == "needs owner" and task_reasons.get(k) not in SHADOW_ROUTED)}
        if not found:
            continue
        by_reason, plain = {}, set()
        for key in found:
            reason = task_reasons.get(key) if state == "needs owner" else None
            if isinstance(reason, str) and reason in TASK_REASONS:
                by_reason.setdefault(reason, set()).add(key)
            else:
                plain.add(key)
        groups = [(by_reason[word], word) for word in sorted(by_reason)]
        if plain:
            groups.append((plain, None))
        for group, reason in groups:
            head = f"{p}: {len(group)} task(s) {words} ({_ids(group)})"
            if reason is not None:
                head += f", reason {reason}"
            text = head + "."
            if state == "needs owner":  # only this one is answered with a command; a failed or stopped task is not
                lined = with_lines(text, [answer_line(g, t) for g, t in sorted(group)])
                text = lined + REFUSE_HINT if lined != text and len(lined) + len(REFUSE_HINT) <= MAX_TEXT else lined
            key = f"{state}:" + ",".join(f"{g}/{t}" for g, t in sorted(group))
            if reason is not None:
                key += f":{reason}"
            out.append(Message(key, "note" if shadow and state in ("stopped", "failed") else kind, text))  # G-0694e (S3-14, e2e35 line 1700): "Needs you" in a slice with no user
    plans = {g for g in set(new.plans or ()) - set((old.plans or ()) if old is not None else ()) if goal_ok(g)} if not shadow else set()
    plan_reasons = getattr(new, "plan_reasons", None)
    if not isinstance(plan_reasons, dict):
        plan_reasons = {}
    if plans:
        by_reason, plain = {}, set()
        for goal in plans:
            reason = plan_reasons.get(goal)
            if isinstance(reason, str) and reason in PLAN_REASONS:
                by_reason.setdefault(reason, set()).add(goal)
            else:
                plain.add(goal)
        groups = [(by_reason[word], word) for word in sorted(by_reason)]
        if plain:
            groups.append((plain, None))
        for group, reason in groups:
            head = f"{p}: {len(group)} plan(s) wait for your approval ({', '.join(sorted(group)[:5])})"
            if reason is not None:
                head += f", reason {reason}"
            key = "plans:" + ",".join(sorted(group)) + (f":{reason}" if reason is not None else "")
            out.append(Message(key, "owner",
                               with_lines(head + ".", [line for goal in sorted(group) for line in plan_lines(goal)])))
    owned = set(getattr(new, "owner_pulls", ()) or ())  # G-0639: the panel told the owner; "is open" would follow the "goes to you" notice
    waiting = set(getattr(new, "waiting_pulls", ()) or ()) - owned
    for (goal, task), number in sorted((k, v) for k, v in new.pulls.items()
                                       if isinstance(k, tuple) and len(k) == 2 and pair_ok(*k) and type(v) is int
                                       and v not in owned and v not in waiting):
        out.append(Message(f"pull:{number}", "note", f"{p}: pull request #{number} is open for {goal} {task}."
                           + (" Its checks run and the panel merges it when they pass." if shadow else " It is not merged yet.")))  # G-0687c (R3-19): in shadow mode the notice names the checks and who merges; Q-1899: an open pull request is no `Done`, so it is a note, and it says it is not merged
    for (goal, task), number in sorted((k, v) for k, v in new.pulls.items()
                                       if isinstance(k, tuple) and len(k) == 2 and pair_ok(*k) and type(v) is int and v in waiting):
        out.append(Message(f"pullwait:{number}", "note", f"{p}: pull request #{number} for {goal} {task} is accepted and waits for the veto window to end. Then it is merged."))  # Q-1899
    for (goal, task), number in sorted((k, v) for k, v in (old.pulls.items() if old is not None else ())
                                       if isinstance(k, tuple) and len(k) == 2 and pair_ok(*k) and type(v) is int):
        if (tasks.get((goal, task)) == "merged" and was.get((goal, task)) != "merged"):
            out.append(Message(f"pullmerged:{number}", "done", f"{p}: pull request #{number} is merged for {goal} {task}."))  # Q-1899: the word Done is for a merge
    if tasks and all(s == "merged" for s in tasks.values()) and not all(s == "merged" for s in was.values() or ("",)):
        out.append(Message(f"merged:{len(tasks)}:{day}", "done", f"{p}: every task is merged ({len(tasks)})."))
    left = percent_left(new.spent_uu, cap_uu)
    if left is not None and not open_mode:
        if left <= STOP_PERCENT:
            out.append(Message(f"budget:stop:{day}", "budget",
                               f"{p}: {left} percent of today's {cap_uu} UU is left. Nothing more starts today."))
        else:
            for step in sorted(BUDGET_STEPS):
                if left <= step:
                    out.append(Message(f"budget:{step}:{day}", "budget",
                                       f"{p}: {left} percent of today's {cap_uu} UU is left."))
                    break
    return [m for m in out if safe(m.text) and m.kind in KINDS]


def digest(project: str, day: str, new, cap_uu: int, open_mode: bool = False) -> Message:
    """Muse try 6, step 19: in open mode the digest says the mode and the spend over the cap, which is not enforced."""
    tasks = new.tasks or {}
    count = {s: sum(1 for v in tasks.values() if v == s) for s in ("merged", "in review", "queued", "failed", "stopped")}
    spent = "not known" if new.spent_uu is None else f"{new.spent_uu} of {cap_uu} UU"
    if open_mode:
        over = "" if new.spent_uu is None or new.spent_uu <= cap_uu else f", {new.spent_uu - cap_uu} UU over"
        spent = f"{spent}{over} (open mode: the cap is not enforced)"
    return Message(f"digest:{day}", "digest",
                   f"Project {project} on {day}: merged {count['merged']}, in review {count['in review']}, queued "
                   f"{count['queued']}, failed {count['failed']}, stopped {count['stopped']}. Spent {spent}. "
                   f"Queue decisions open: {len(new.owner_rows or ())}.")


def stale(project: str, day: str, goals, removed: int) -> Message | None:
    """One message for a slice that stopped stale goals: their ids (five at most) and two counts. None when none was stopped."""
    goals = sorted(goals)
    if not goals:
        return None
    msg = Message(f"stale:{day}:{','.join(goals)}", "owner",
                  f"Project {project}: {len(goals)} stale goal(s) stopped ({_ids_of(goals)}), {removed} worktree(s) removed.")
    return msg if safe(msg.text) else None


def _ids_of(goals) -> str:
    shown = goals[:5]
    more = len(goals) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def fresh(messages, sent) -> list:
    """The messages whose key is not in `sent` (a set of keys, kept by the caller)."""
    seen, out = set(sent), []
    for m in messages:
        if m.key not in seen:
            seen.add(m.key)
            out.append(m)
    return out


def _post(url: str, data: bytes, headers: dict) -> int:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310  the scheme and host are checked in `send`
        return r.status


def poll_get(url: str) -> str:
    """GET one URL and return up to 256 KiB of text. The only read of the network; the caller checks the scheme and host
    (`signinwatch.read_replies`)."""
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as r:  # noqa: S310  the scheme and host are checked by the caller
        return r.read(1 << 18).decode("utf-8", "replace")


def _print(line: str) -> None:
    print(line, flush=True)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _log_line(word: str, title: str, text: str, topic: str, log, clock) -> None:
    """One line about one send: the UTC time, `word` (sent or not sent), the title and the text. No error text is taken,
    as it could name the URL, and the topic is masked. A log or clock that fails changes nothing for the caller."""
    try:
        when = clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        log(_mask(f"{when} notify {word}: {title}: {text}", topic))
    except Exception:  # noqa: BLE001
        pass


def send(message: Message, environ=None, post=_post, log=_print, clock=_now) -> bool:
    """Send one message. False when there is no usable topic, the text is not safe, or the server did not take it. A
    safe message over a usable topic gives one line to `log`, sent or not sent. The topic is never part of what this
    returns, prints or raises."""
    environ = os.environ if environ is None else environ
    topic, server = environ.get(TOPIC_ENV, ""), environ.get(SERVER_ENV, DEFAULT_SERVER)
    if not _TOPIC.fullmatch(topic) or not (_SERVER.fullmatch(server) or _TEST_SERVER.fullmatch(server)):
        return False
    if message.kind not in KINDS or not safe(message.text):
        return False
    priority, title = KINDS[message.kind]
    try:
        ok = post(f"{server}/{topic}", message.text.encode("ascii"), {"Title": f"umwayi: {title}", "Priority": priority}) == 200
    except Exception:  # noqa: BLE001  a failed send never stops the work, and its error could name the topic
        ok = False
    _log_line("sent" if ok else "not sent", title, message.text, topic, log, clock)
    return ok


def _clean_records(value) -> list:
    """The records of a state file, or [] when it has none or they cannot be read. A record holds the UTC time, the
    text and the result word only, so a missed alert can be told from a sent one. The topic is never part of one."""
    if not isinstance(value, list):
        return []
    out = []
    for r in value:
        if (isinstance(r, dict) and isinstance(r.get("time"), str) and isinstance(r.get("text"), str)
                and isinstance(r.get("result"), str)):
            out.append({"time": r["time"], "text": r["text"], "result": r["result"]})
    return out[-MAX_RECORDS:]


def _record_time(clock) -> str:
    try:
        return clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:  # noqa: BLE001
        return ""


MIN_MASK_SUBSTRING = 4


def _mask(text: str, topic: str) -> str:
    """The text with the topic replaced by `***`. G-0484 rule: a topic of 4 or more characters is masked wherever it
    stands, also inside a longer word (a leak in a word is still a leak). A topic under 4 characters (a mistake in the
    environment: a usable topic has 16 to 64) is masked only as a whole token, with no letter, digit, `_` or `-` on
    either side, so a topic of one or two characters never blanks every such letter of the text."""
    try:
        if not topic:
            return text
        if len(topic) < MIN_MASK_SUBSTRING:
            return re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(topic)}(?![A-Za-z0-9_-])", "***", text)
        return text.replace(topic, "***")
    except Exception:  # noqa: BLE001
        return text


def load_sent(path) -> dict:
    """{"sent": [keys], "digest": "YYYY-MM-DD" or "", "records": [{time, text, result}]} of the state file, or the
    empty one when it cannot be read. A file written before records existed loads as before, with no records."""
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read(1 << 20))
        if isinstance(data, dict) and isinstance(data.get("sent"), list) and all(isinstance(k, str) for k in data["sent"]):
            return {"sent": data["sent"][-2000:], "digest": data.get("digest") if isinstance(data.get("digest"), str) else "",
                    "records": _clean_records(data.get("records"))}
    except (OSError, ValueError):
        pass
    return {"sent": [], "digest": "", "records": []}


def save_sent(path, state: dict) -> bool:
    """Write a new file, then rename it over the old one, so a kill in the middle leaves the old state whole."""
    tmp = f"{path}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"sent": state["sent"][-2000:], "digest": state.get("digest", ""),
                       "records": _clean_records(state.get("records", []))}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def has_topic(environ=None) -> bool:
    """True when a usable topic is set, so a message can be sent at all. Never the topic itself."""
    environ = os.environ if environ is None else environ
    return bool(_TOPIC.fullmatch(environ.get(TOPIC_ENV, "")))


def credit_notes(project: str, day: str, provider: str, age_days, none_day) -> list:
    """The owner, 2026-12-12: the credit reading is a weekly notice that only informs, and credits that ended are told.
    `age_days` is the age of the provider's reading (None: there is none); `none_day` the day a run answered that no
    usage credits are left. One notice a week for an old reading, one a day for credits that ended. Pure."""
    out = []
    if none_day == day:
        out.append(Message(f"credits:none:{provider}:{day}", "budget",
                           f"Project {project}: {provider} has no usage credits left. Its runs are refused today. Add credits "
                           "and write a new reading in credits.yaml."))
    elif isinstance(age_days, int) and age_days >= 7:
        out.append(Message(f"credits:due:{provider}:{age_days // 7}:{day[:4]}", "budget",
                           f"Project {project}: the {provider} credit reading is {age_days} days old. Read the billing page "
                           "and write credits.yaml. Nothing stops: building goes on until the credits end."))
    return [m for m in out if safe(m.text)]


ROWS_KEY = "rows:"


def rows_once(todo, sent, project: str) -> list:
    """G-0618 (e2e 28: 15 queue decisions announced in one message, then a longer list at the next look): the `rows:` message is keyed by the
    whole set of rows, so one more row sent all of them again. Here a row that an earlier message named (`row:ID` in `sent`) is left out of
    it, and a message with no new row is dropped. Pure."""
    out, known = [], set(sent)
    for m in todo:
        if not m.key.startswith(ROWS_KEY):
            out.append(m)
            continue
        ids = [i for i in m.key[len(ROWS_KEY):].split(",") if i and f"row:{i}" not in known]
        if ids:
            out.append(Message(ROWS_KEY + ",".join(ids), m.kind,
                               f"Project {project}: {len(ids)} queue decision(s) wait for you ({', '.join(ids[:5])})."))
    return out


PLANS_KEY = "plans:"
STATE_ENV = "UMWAYI_NOTIFY_STATE"  # G-0619: the path of the sent store; the driver sets it so the panel step shares the store of `tell`


def _plan_goals(m) -> list:
    """The goals a `plans:` message names (its key is `plans:G-1,G-2` or `plans:G-1:reason`)."""
    if not m.key.startswith(PLANS_KEY):
        return []
    return [g for g in m.key[len(PLANS_KEY):].split(":")[0].split(",") if g]


def plans_once(todo, sent) -> list:
    """G-0619 (e2e 28: the plan of G-M0111 was told twice, by the panel step and by `tell`; emulates a merge queue that notifies once per
    state): a `plans:` message whose goals all have a `plan:ID` key in `sent` (the panel told the owner, or an earlier `plans:` message did)
    is dropped. Pure."""
    known = set(sent)
    return [m for m in todo if not (_plan_goals(m) and all(f"plan:{g}" in known for g in _plan_goals(m)))]


def tell_once(key, message, environ=None, post=None, log=_print, clock=_now) -> bool:
    """G-0619: send `message` unless `key` is already in the sent store named by `STATE_ENV`; then remember the key. With no store named
    the message is sent as before. True when it was sent now."""
    env = os.environ if environ is None else environ
    path = env.get(STATE_ENV, "")
    state = load_sent(path) if path else None
    if state is not None and key in state["sent"]:
        return False
    ok = send(message, environ, **({} if post is None else {"post": post}), log=log, clock=clock)
    if ok and state is not None:
        state["sent"].append(key)
        save_sent(path, state)
    return ok


def _row_keys(m) -> list:
    if m.key.startswith(PLANS_KEY):
        return [f"plan:{g}" for g in _plan_goals(m)]
    return [f"row:{i}" for i in m.key[len(ROWS_KEY):].split(",") if i] if m.key.startswith(ROWS_KEY) else []


def tell(project: str, day: str, old, new, cap_uu: int, state_path, environ=None, post=_post, show=None, extra=(),
         open_mode: bool = False, log=_print, clock=_now) -> tuple:
    """Send what is new and the day's digest when it has not gone yet. (sent, failed) counts. A message that failed is not
    remembered, so the next look sends it again. With no topic set and a `show`, each message is given to `show` as one
    line and is remembered as told: a slice on a laptop loses no message (seen 2026-12-12: 0 sent, 4 not sent)."""
    state = load_sent(state_path)
    env = os.environ if environ is None else environ
    try:
        topic_value = env.get(TOPIC_ENV, "")
    except Exception:  # noqa: BLE001
        topic_value = ""
    if not isinstance(topic_value, str):
        topic_value = ""
    if show is not None and not has_topic(environ):
        todo = plans_once(rows_once(fresh(events(project, day, old, new, cap_uu, open_mode=open_mode) + list(extra), state["sent"]), state["sent"], project), state["sent"])
        if state["digest"] != day:
            todo.append(digest(project, day, new, cap_uu, open_mode=open_mode))
        for m in todo:
            show(f"{KINDS[m.kind][1] if m.kind in KINDS else m.kind}: {m.text}")
            state.setdefault("records", []).append(
                {"time": _record_time(clock), "text": _mask(m.text, topic_value), "result": "no topic"})
            if m.kind == "digest":
                state["digest"] = day
            else:
                state["sent"].append(m.key)
                state["sent"].extend(_row_keys(m))
        if todo:
            state["records"] = _clean_records(state.get("records", []))
            save_sent(state_path, state)
        return 0, 0
    todo = plans_once(rows_once(fresh(events(project, day, old, new, cap_uu, open_mode=open_mode) + list(extra), state["sent"]), state["sent"], project), state["sent"])
    if state["digest"] != day:
        todo.append(digest(project, day, new, cap_uu, open_mode=open_mode))
    no_topic = not has_topic(environ)
    ok = bad = 0
    for m in todo:
        if no_topic:
            state.setdefault("records", []).append(
                {"time": _record_time(clock), "text": _mask(m.text, topic_value), "result": "no topic"})
            bad += 1
            continue
        if send(m, environ, post, log, clock):
            ok += 1
            state.setdefault("records", []).append(
                {"time": _record_time(clock), "text": _mask(m.text, topic_value), "result": "sent"})
            if m.kind == "digest":
                state["digest"] = day
            else:
                state["sent"].append(m.key)
                state["sent"].extend(_row_keys(m))
        else:
            bad += 1
            state.setdefault("records", []).append(
                {"time": _record_time(clock), "text": _mask(m.text, topic_value), "result": "not sent"})
    if ok or (bad and todo):
        state["records"] = _clean_records(state.get("records", []))
        save_sent(state_path, state)
    return ok, bad
