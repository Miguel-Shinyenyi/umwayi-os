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


def describe(agent, platform, word, exit_code=None, last=None, detail=None) -> str:
    """`agent u-x, platform opencode, cause: exit code 2 (words), last line: ...`. Fixed words, ids and the already redacted words of the
    refusal only; one line, at most LINE_MAX characters."""
    who = agent if isinstance(agent, str) and _NAME.fullmatch(agent) else "unknown"
    plat = platform if isinstance(platform, str) and _NAME.fullmatch(platform) else "unknown"
    cause = [f"{word}: {detail}" if detail else str(word)]
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        said = exit_words(plat, exit_code)
        cause.append(f"exit code {exit_code}" + (f" ({said})" if said else ""))
    if isinstance(last, str) and last:
        cause.append(f"last line: {last}")
    return scribe.scrub_message(f"agent {who}, platform {plat}, cause: " + ", ".join(cause), LINE_MAX)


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
