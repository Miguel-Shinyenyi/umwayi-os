"""The record of a design tool run, and the rule for what a tool may be sent (G-0342).

One JSON line per task under `<root>/.umwayi/design/`: names and counts only, never the prompt or the tool's answer. A tool is
a design tool: its output is never a vote, and nothing it makes is published. Both are refused here, not left to a habit.
`prompt_for_tool` is the one door for text that goes to a tool: the data rule (a tool is a remote service, so it gets the
text of a helper that may read user text), the scrub of `scribe.clean_line`, and the owner's blocklist. Personal files of the
root are never sent. No network, no program."""
from __future__ import annotations

import json
import os
from pathlib import Path

from umwayi import blocklist, datarule, designtools, scribe

DIR = (".umwayi", "design")
PERSONAL = ("queue.md", "main-goal.md", "memory", "logbook.md", "logbook.record", "agents.yaml", "autonomy.yaml")
LINE_REFUSED = "Design: the text is not sent to a design tool (%s)."
MAX_PROMPT = 4000


def record(task, tool, credits_spent, checks, votes, published=False) -> dict:
    """The dict of one record, checked. ValueError for a tool that is not in the registry, a record that says published, and a
    vote by a tool (a vote is a person's or a panel judge's)."""
    if tool not in designtools.REGISTRY:
        raise ValueError("Design: unknown tool")
    if published is not False:
        raise ValueError("Design: a run never publishes")
    for v in votes:
        by = v.get("by") if isinstance(v, dict) else None
        if not isinstance(by, str) or by.strip().lower() in designtools.REGISTRY:
            raise ValueError("Design: a tool's own output is never a vote")
    if not isinstance(credits_spent, int) or isinstance(credits_spent, bool) or credits_spent < 0:
        raise ValueError("Design: credits are a whole number")
    return {"task": str(task), "tool": tool, "credits_spent": credits_spent,
            "checks": [str(c) for c in checks], "votes": list(votes), "published": False}


def append(root, rec: dict) -> Path:
    """Write one line to the file of the day. The record is checked again, so a hand made dict cannot slip by."""
    clean = record(rec.get("task"), rec.get("tool"), rec.get("credits_spent"), rec.get("checks", []), rec.get("votes", []),
                   rec.get("published", False))
    folder = Path(root, *DIR)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "runs.jsonl"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(clean, sort_keys=True) + "\n")
    return path


def prompt_for_tool(root, helper, text, source=None, environ=None):
    """(text to send, None) or (None, the fixed refusal line). `helper` is the agent that holds the task: when it may not read
    user text, nothing goes. A line the scrub drops is dropped. A hit of the blocklist refuses the whole text, and never names
    the word. `source` is a file name: a personal file of the root is never sent."""
    if source is not None and os.path.basename(str(source)).lower() in PERSONAL:
        return None, LINE_REFUSED % "a personal file"
    if source is not None and any(part.lower() == "memory" for part in Path(str(source)).parts):
        return None, LINE_REFUSED % "a personal file"
    if not datarule.reads_user_text(root, helper):
        return None, LINE_REFUSED % "the data rule"
    if not isinstance(text, str) or not text.strip():
        return None, LINE_REFUSED % "no text"
    kept = [c for c in (scribe.clean_line(line) for line in text.splitlines()) if c]
    out = "\n".join(kept)[:MAX_PROMPT]
    if not out:
        return None, LINE_REFUSED % "nothing is left after the scrub"
    if blocklist.hits(out, blocklist.words(environ)):
        return None, LINE_REFUSED % "the blocklist"
    return out, None
