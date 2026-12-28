"""Q-1256, Q-1257: why a goal plan was refused, in one fixed form, and the head of the model reply in a private record.

The log used to show only the reason word (`context`) or only the last printed line of the builder. A refusal now names the agent, its
platform and a short fixed form cause. For an exit code, the words are the fixed words of the route that raised it (`EXIT_WORDS`): exit
code 2 means "umwayi stopped the run" on every route, and on Bedrock it is the credit stop first. The first 300 characters of the reply,
redacted by `scribe.scrub_message` and cut to one line, are kept in `.umwayi/refusals.jsonl` (0600, at most MAX_BYTES, the oldest lines
dropped first). `umwayi goal report` shows the newest note of a goal. No network, no program is started."""
from __future__ import annotations

import json
import re
from pathlib import Path

from umwayi import fsutil, scribe
from umwayi.errors import UmwayiError

FILE = ".umwayi/refusals.jsonl"
HEAD = 300
MAX_BYTES = 32 * 1024
LINE_MAX = 400
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,60}")
_AGENT = re.compile(r"u-[a-z][a-z0-9]*(?:-[a-z0-9]+){0,8}")  # a registered agent name: `u-codex`, `u-bedrock-opencode-gptoss120b`
AGENT_MAX = 48  # Q-1455: the longest name that skips the key mask
_SECRET_WORD = re.compile(r"(?:^|-)(?:sk|akia\w*|asia\w*|ghp|gho|ghs|xox\w*|pk|rk)(?:-|$)")  # a key prefix inside a name keeps the mask


def agent_shaped(name) -> bool:
    """Q-1455: True for a name that may skip the key mask: `u-` and lower case words (shape), at most AGENT_MAX characters, and no
    segment that is a key prefix (`sk`, `akia...`, `asia...`, `ghp`, `xox...`). Anything else is masked."""
    return (isinstance(name, str) and len(name) <= AGENT_MAX and _AGENT.fullmatch(name) is not None
            and _SECRET_WORD.search(name[2:]) is None)
_GOAL = re.compile(r"G-[A-Z]?[0-9]{4,}")
# What an exit code means, by platform; "" is every other route. Fixed words only.
EXIT_WORDS = {
    ("bedrock", 2): "the Bedrock run was refused or stopped by umwayi: the credit stop (5 percent of the credits is left) or a usage limit",
    ("bedrock", 3): "the Bedrock route is off: no credit reading in credits.yaml",
    ("", 2): "umwayi stopped the run: a budget or guard stop, a lost broker, or a usage limit of the helper",
    ("", 3): "umwayi refused the start: the kill switch or a missing sign in",
    ("", 1): "the helper ended with an error",
}


def exit_words(platform, code) -> str | None:
    """The fixed words of what `code` means for `platform`, or None when no words are kept for it."""
    p = platform if isinstance(platform, str) else ""
    return EXIT_WORDS.get((p, code)) or EXIT_WORDS.get(("", code))


# G-0574: why a helper run ended with umwayi exit 2, in one fixed word. `agents.py` gives exit 2 for ANY helper exit that is not 0 (its own
# code 1, 2, 127, a signal), for a usage limit, a budget or guard stop, a lost broker, a log fault and a refusal before the start. The lines
# of umwayi itself that say which are the fixed forms below; a helper line that copies one can only pick a label, never add text.
_EXIT_OWN = re.compile(r"Agent \S{1,60} exited (?:with code (\d{1,3})|by signal (\d{1,3}))")
_EXIT_PICKS = (  # first match wins; fixed umwayi sentences of agents.py
    ("broker_lost", re.compile(r"broker_lost|broker ended before the run did")),
    ("guard_stop", re.compile(r"guard file changed during the run")),
    ("check_gap", re.compile(r"tool call\(s\) ran without a check entry")),
    ("timeout", re.compile(r"was stopped after its timeout of \d+ min")),
    ("budget_stop", re.compile(r"passed its budget of|settled at the full reservation|credit stop")),
    ("payment_required", re.compile(r"requires a payment method|payment required|add a payment method", re.I)),  # Muse Code, Modal run e2e21
    ("usage_limit", re.compile(r"every model is used up|is used up|no further model is left|usage limit|limit reached|quota|resets in|"
                               r"allowance unavailable|out of credits|rate[-_ ]?limit", re.I)),  # G-0702b (E36-32): `provider.rate-limit` is a usage limit  # Cursor `Weekly usage limit reached. It resets in 2 days.`; Droid; Muse `subscription allowance unavailable`
    ("sign_in", re.compile(r"\blogin for agent\b|not signed in|no sign in|sign in|log ?in\b|unauthori[sz]ed", re.I)),  # Grok `Error: Not signed in ... grok login`
    ("hook_not_confirmed", re.compile(r"hook_not_confirmed")),  # umwayi's own refusal: the layer 9 hook was not confirmed
    ("log_fault", re.compile(r"could not be logged|logbook can no longer be written|credential_in_log|outside_edit")),
    ("not_started", re.compile(r"Nothing was started|was not started|could not be started")),
)


def exit_word(code, tail, usage=False) -> str:
    """The fixed word for why a run ended with exit 2: `usage` (a usage limit line was seen) first, then the fixed sentences of umwayi in
    the last printed lines, then the helper's own exit code (`helper_exit_N`, `helper_signal_N`), else `unknown_exit_2`. Never any text."""
    if usage:
        return "usage_limit"
    lines = [x for x in (tail or ()) if isinstance(x, str)]
    for word, rx in _EXIT_PICKS:
        if any(rx.search(x) for x in lines):
            return word
    for x in reversed(lines):
        m = _EXIT_OWN.search(x)
        if m:
            return f"helper_exit_{m.group(1)}" if m.group(1) is not None else f"helper_signal_{m.group(2)}"
    return "unknown_exit_2"


# Q-1879 (e2e51 lines 391 to 393, 402, 415: exit 2 after 695 s of vibe-build, the line listed three guessed causes and an own `Session:` line as the helper's last
# line): once `exit_word` has a word, the fixed words below say that real cause, not the list of guesses in EXIT_WORDS. Fixed words only.
WHY_WORDS = {
    "broker_lost": "the broker ended before the run did",
    "guard_stop": "a guard file changed during the run",
    "check_gap": "tool calls ran without a check entry",
    "timeout": "the run was stopped after its timeout",
    "budget_stop": "the run passed its budget or met the credit stop",
    "payment_required": "the helper asked for a payment method",
    "usage_limit": "a usage limit of the helper",
    "sign_in": "the helper is not signed in",
    "hook_not_confirmed": "the layer 9 hook was not confirmed",
    "log_fault": "umwayi could not write its own logbook",
    "not_started": "the helper was not started",
    "unknown_exit_2": "no line of umwayi or of the helper names the cause",
}
OWN_LINE_PREFIXES = ("Budget:", "Session:")  # umwayi's own lines in the helper's output: a budget footer and an orientation note, never a cause


def own_line(text) -> bool:
    """Q-1879: True for a line that umwayi itself printed into the helper's output (`Budget: ...`, `Session: ...`)."""
    return isinstance(text, str) and text.lstrip().startswith(OWN_LINE_PREFIXES)


def why_words(why) -> str | None:
    """Q-1879: the fixed words of one exit cause word (`exit_word`), or None. `helper_exit_N` and `helper_signal_N` say the helper's own code."""
    if not isinstance(why, str):
        return None
    if why in WHY_WORDS:
        return WHY_WORDS[why]
    m = re.fullmatch(r"helper_(exit|signal)_(\d{1,3})", why)
    if m:
        return f"the helper itself ended with {'exit code' if m.group(1) == 'exit' else 'signal'} {m.group(2)}"
    return None


EXIT_CAUSE_LINE = "%s helper exit cause %s"  # the private why file line; `goal report` reads it back by this form
_CAUSE_RX = re.compile(r"^\S+ (?:builder|tester|check) helper exit cause ([a-z0-9_]{1,40})$")


def exit_causes(why_text) -> list:
    """The exit cause words of our own lines in a why file text, oldest first. A line of the helper has another prefix."""
    return [m.group(1) for m in (_CAUSE_RX.match(x) for x in str(why_text or "").splitlines()) if m]


def describe(agent, platform, word, exit_code=None, last=None, detail=None, why=None) -> str:
    """`agent u-x, platform opencode, cause: exit code 2 (words), exit cause: W, last line: ...`. Fixed words, ids and the already redacted
    words of the refusal only; one line, at most LINE_MAX characters."""
    who = agent if isinstance(agent, str) and _NAME.fullmatch(agent) else "unknown"
    plat = platform if isinstance(platform, str) and _NAME.fullmatch(platform) else "unknown"
    cause = [f"{word}: {detail}" if detail else str(word)]
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        said = exit_words(plat, exit_code)
        if exit_code == 2 and why_words(why):
            said = why_words(why)  # Q-1879: the real cause, not the list of guesses of EXIT_WORDS
        cause.append(f"exit code {exit_code}" + (f" ({said})" if said else ""))
    if isinstance(why, str) and re.fullmatch(r"[a-z0-9_]{1,40}", why):
        cause.append(f"exit cause: {why}")
    if isinstance(last, str) and last:
        cause.append(f"last line: {last}")
    # G-0702g (E36-30): a registered agent name is placed AFTER the scrub. A name of 20 or more characters (`u-bedrock-opencode-gptoss120b`)
    # matched the key mask and printed `agent <redacted>`. Only the shape `u-` and lower case words skips the mask; any other name is masked.
    named = who if agent_shaped(who) else scribe.scrub_message(who, LINE_MAX)
    head = f"agent {named}, platform {scribe.scrub_message(plat, LINE_MAX)}, cause: "
    return (head + scribe.scrub_message(", ".join(cause), LINE_MAX))[:LINE_MAX]


def protected_words(c) -> str:
    """Q-1294: `task 1, a file of the plan is under the protected entry docs-parts/` (the protected list's own entry, never the plan's path)."""
    return f"task {c['task']}, a file of the plan is under the protected entry {c['entry']}"


def ruled_words(c) -> str:
    """Q-1294: `task 1, file tools/x.py, rule R-4: the owner's rules refuse every builder to write it`."""
    return f"task {c['task']}, file {c['file']}, rule {c['rule']}: the owner's rules refuse every builder to write it"


_WHO = re.compile(r"^agent \S+, platform \S+, cause: ")
PARK_WORDS = ("protected", "ruled")  # the refusals that name a file or an entry: the same one twice in a row parks the row


def same_cause(a, b) -> bool:
    """Q-1294: True when two cause lines are the same refusal of a file or entry (the agent and platform are left out, so another guide
    that makes the same mistake counts). A cause that names no file or entry is never the same."""
    if not (isinstance(a, str) and isinstance(b, str)):
        return False
    x, y = _WHO.sub("", a), _WHO.sub("", b)
    return bool(x) and x == y and any(x.startswith(w + ": ") for w in PARK_WORDS)


_OWNER_FILE = re.compile(r"protected entry ([A-Za-z0-9_./-]{1,120})|, file ([A-Za-z0-9_./-]{1,120}), rule ")


def owner_file(cause) -> str:
    """Q-1301: the protected entry or the ruled file a cause line (`protected_words`, `ruled_words`) names, or an empty string."""
    m = _OWNER_FILE.search(cause) if isinstance(cause, str) else None
    return (m.group(1) or m.group(2)) if m else ""


def head_of(text) -> str:
    """The first HEAD characters of a model reply: one line, redacted. Never raises."""
    try:
        return scribe.scrub_message(text if isinstance(text, str) else "", HEAD)
    except Exception:  # noqa: BLE001  a note never fails the run
        return ""


def _read(root) -> list:
    try:
        raw = fsutil.read_regular(Path(root) / FILE, MAX_BYTES * 2).decode("utf-8")
    except (OSError, UmwayiError, UnicodeError):
        return []
    out = []
    for line in raw.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("goal"), str) and isinstance(d.get("cause"), str):
            out.append(d)
    return out


def note(root, goal, agent, platform, cause, reply) -> bool:
    """Keep one record, newest last, rotating by dropping the oldest lines past MAX_BYTES. False when it could not be written."""
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal)):
        return False
    try:
        rows = _read(root) + [{"goal": goal, "agent": agent if isinstance(agent, str) else "", "platform": platform if isinstance(platform, str) else "",
                               "cause": cause[:LINE_MAX] if isinstance(cause, str) else "", "head": head_of(reply)}]
        lines = [json.dumps(r, sort_keys=True) for r in rows]
        while lines and sum(len(x) + 1 for x in lines) > MAX_BYTES:
            lines.pop(0)
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, ("\n".join(lines) + "\n").encode("utf-8"), mode=0o600)
        return True
    except (OSError, UmwayiError):
        return False


def latest(root, goal):
    """The newest record of the goal, or None."""
    got = [d for d in _read(root) if d.get("goal") == goal]
    return got[-1] if got else None


def cause_of(root, goal) -> str:
    """The short cause of the goal's newest refusal, or an empty string."""
    d = latest(root, goal)
    return d["cause"] if d else ""


def report_line(root, goal) -> list:
    """The lines the goal report shows: the cause only. The redacted head of the reply stays in the private record (`.umwayi/refusals.jsonl`): a report is
    shown to others and a plan reply can name context files, which the planted words test forbids in every output."""
    d = latest(root, goal)
    if not d:
        return []
    return [f"- Plan refusal: {d['cause']}"]
