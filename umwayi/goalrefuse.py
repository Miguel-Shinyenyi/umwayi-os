"""Q-0399 to Q-0401: a file of a task that the owner's rules refuse a builder to write.

Seen on G-0180 T-01 (2026-12-13): the plan asked for a new file under `tools/`, the rules refuse every builder write
there, and nobody looked before the build. The builder ran four times and three fix tries repeated the same refusal:
431 units, and the task still ended at the owner. A compiler checks what it can before it runs anything; this is that
check. It asks the rules the question the gate would ask for a write of each listed file, and reads only the answer.

It changes no rule and allows nothing. `rules.yaml` stays the owner's. Only a No counts: an Ask me first can still be
answered. What it cannot see: a rule that refuses by something other than the path and the type of a write (a command
word, a time, a count), and a platform whose write action is not in WRITES.
"""
import os
from pathlib import Path

from umwayi import rules
from umwayi.errors import UmwayiError

# For each platform, the action its gate sends for a write of one file: (action type, the field that holds the path).
WRITES = {
    "claude-code": ("tool_write", "path"),
    "kiro": ("tool_fs_write", "input_path"),
    "opencode": ("tool_write", "input_path"),
}
WRITE_TYPES = ("tool_write", "tool_edit", "tool_multiedit", "tool_notebookedit", "tool_fs_write", "tool_fs_append",
               "tool_str_replace")


def _load(root):
    try:
        return rules.load_rules(Path(root) / "rules.yaml")
    except (UmwayiError, OSError):
        return None


def refused(root, folder, files, platform, today=None, loaded=None):
    """[(n, rule id)]: the files of `files` (n counts from 1) that the rules answer No for when `platform` writes them
    in `folder`. An unknown platform, rules that cannot be read and a file that is not text give nothing."""
    shape = WRITES.get(platform)
    loaded = _load(root) if loaded is None else loaded
    if shape is None or not loaded:
        return []
    kind, field = shape
    out = []
    for n, rel in enumerate(files or (), 1):
        if not isinstance(rel, str) or not rel:
            continue
        action = {"type": kind, "platform": platform, field: os.path.join(str(folder), rel), "cwd": str(folder)}
        try:
            decision = rules.decide(loaded, action, today)
        except (UmwayiError, ValueError, TypeError):
            continue
        if decision.answer == rules.NO and decision.rule_id:
            out.append((n, decision.rule_id))
    return out


def refused_for_all(root, folder, files, today=None):
    """As `refused`, for a plan, whose builder is not chosen yet: only the files that every platform of WRITES is
    refused, so a plan that one of them could build is not turned away."""
    loaded = _load(root)
    if not loaded:
        return []
    per = [dict(refused(root, folder, files, p, today, loaded)) for p in WRITES]
    return sorted((n, per[0][n]) for n in set(per[0]).intersection(*per[1:]))


def block_words(rule_id, platform):
    """The fixed words of such a refusal, in the shape of `goalstate.block_words`."""
    return {"rule": rule_id, "answer": rules.NO, "type": WRITES[platform][0]}
