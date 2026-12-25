"""G-0672q (Q-1318, Q-1332): the prior art of a goal's accepted plans, kept for the next task and its judges.

Every accepted plan names, per task, an existing system and what the task copies from it (`prior_art`, G-0395). That line
was printed once and then lost. A task that comes later in the same goal built without it, and a judge could not see what
the earlier tasks had copied. This keeps each line as one item of the research store of `umwayi/research.py`, with the
topic of the goal and `who` = WHO. Every path that already puts the stored research into a prompt (the builder and tester
prompts of a goal, the plan prompt, the votes of the panel, the orientation of a helper) then carries it, so no prompt
needs a new part.

The idea is a notebook per project that later work reads first, as a build cache reuses what an earlier step made.
Nothing here runs a helper, reads the network or writes outside the research folder. Pure files, standard library only.
"""
from __future__ import annotations

import json
import os

WHO = "goal notes"
MAX_NOTES = 40  # of the 200 items a store holds: the notes never crowd out collected research


def notes(root) -> list:
    """The stored items that are notes, oldest first. Never raises."""
    from umwayi import research
    try:
        return [i for i in research.load(root) if i["who"] == WHO]
    except Exception:  # noqa: BLE001
        return []


def keep_plan(root, topic: str, raw, today: str) -> int:
    """Store the `prior_art` line of each task of the accepted plan `raw` (bytes or text of the plan JSON) as a note under
    `topic`. A line already stored for this topic is not stored twice. At most MAX_NOTES notes in all. Returns how many were
    stored. Never raises: a note that cannot be kept never stops a plan."""
    from umwayi import research
    from umwayi import goalpacket as gp
    if not research.enabled(os.environ):
        return 0
    try:
        tasks = json.loads(raw)["tasks"]
    except (ValueError, KeyError, TypeError):
        return 0
    kept = 0
    for task in tasks if isinstance(tasks, list) else []:
        try:
            parts = gp.prior_art_parts(task.get(gp.PRIOR_ART_KEY)) if isinstance(task, dict) else None
            have = notes(root)
            if parts is None or len(have) >= MAX_NOTES:
                continue
            name, where, copy = parts
            excerpt = f"{name}: {copy}"
            if any(i["source"] == where and i["excerpt"] == research._clean(excerpt, research.MAX_EXCERPT) for i in have):
                continue
            research.append(root, topic, where, excerpt, WHO, today)
            kept += 1
        except Exception:  # noqa: BLE001  a line the store refuses (a secret, a bad source) is skipped
            continue
    return kept
