"""G-0422 (e2e two, 2026-12-21): the approval template of a root.

The panel approves a plan with the builder, tester, models and task budget of the newest approved goal of the root
(`deploy/panelstep.py` `_approve_as_before`). A root that runs on Modal has none of the owner's earlier approvals: its goal
records stay on the machine where they were made. This module makes the few facts the panel copies, nothing else, as one small
file that the seed carries to the other machine: `.umwayi/approval-template.json`.

The file holds agent names, a model word and an effort word for each of the two roles, one number (the task budget in UU) and
the stamp of when it was made. It holds no plan, no goal text, no file list, no reply. The schema is fixed: exactly these keys,
these types, at most MAX_BYTES. A file that does not fit is not used.

Reading goal state is the only thing this module does besides reading and writing that one file. It starts no process and
opens no network connection. `python3 -m umwayi.approvaltemplate --root ROOT [--out FILE]` prints the facts (names and numbers)
and, with `--out`, writes the file.
"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import time
from pathlib import Path

REL = ".umwayi/approval-template.json"
FILE_NAME = "approval-template.json"
MAX_BYTES = 2048
VERSION = 1
_NAME = re.compile(r"[A-Za-z0-9._-]{1,64}")
_WORD = re.compile(r"[A-Za-z0-9._:/-]{0,64}")
_GOAL = re.compile(r"G-[A-Z]?[0-9]{1,6}")
STRINGS = ("goal", "guide", "builder", "tester", "last_builder", "last_tester", "builder_model", "builder_effort",
           "tester_model", "tester_effort")
NUMBERS = ("version", "task_uu", "built")
KEYS = frozenset(STRINGS + NUMBERS)
MAX_UU = 100000


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def valid(obj) -> bool:
    """True when `obj` has exactly the keys of the template with the right kinds of value."""
    if not isinstance(obj, dict) or set(obj) != KEYS:
        return False
    if obj["version"] != VERSION or not _is_int(obj["task_uu"]) or not 1 <= obj["task_uu"] <= MAX_UU:
        return False
    if not _is_int(obj["built"]) or obj["built"] < 0:
        return False
    if not (isinstance(obj["goal"], str) and _GOAL.fullmatch(obj["goal"])):
        return False
    for key in ("guide", "builder", "tester", "last_builder", "last_tester"):
        if not (isinstance(obj[key], str) and _NAME.fullmatch(obj[key])):
            return False
    for key in ("builder_model", "builder_effort", "tester_model", "tester_effort"):
        if not (isinstance(obj[key], str) and _WORD.fullmatch(obj[key])):
            return False
    return True


def parse(text) -> dict | None:
    """The template in `text` (JSON), or None when it is too long, not JSON or does not fit the schema."""
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > MAX_BYTES:
        return None
    try:
        obj = json.loads(text)
    except ValueError:
        return None
    return obj if valid(obj) else None


def path_of(root) -> Path:
    return Path(root) / REL


def read(root) -> dict | None:
    """The template of `root`, or None when there is none or it is not usable (a symlink, not a regular file, too long, not
    JSON, wrong keys). Never raises."""
    target = path_of(root)
    try:
        info = os.lstat(target)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            return None
        return parse(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None


def build(root, now=None) -> dict | None:
    """The template of the newest approved goal of `root` that is not stopped, or None when the root has none. The newest is
    the last in the order of the goal list, as `_approve_as_before` takes it. The words and the budget are those it copies: the
    task budget is the largest of the task packets, the builder words are those of the first task packet, the roles that take
    the next turn are those of the last task that was not dropped."""
    from umwayi import goalstate as gs
    root = Path(root)
    found = None
    for name in gs.list_goals(root):
        try:
            g = gs.read_goal(root, name)
        except Exception:  # noqa: BLE001  a record that cannot be read is not an approval
            continue
        if g.get("approved") and not g.get("stopped"):
            found = (name, g)
    if found is None:
        return None
    name, g = found
    try:
        tasks = [gs.read_task(root, name, t) for t in gs.list_tasks(root, name)]
        if not tasks:
            return None
        task_uu = max(int(t["packet"]["budget_uu"]) for t in tasks)
        kept = [t for t in tasks if not t.get("dropped")] or tasks
        last = gs.task_roles(g, kept[-1])
        packet = tasks[0]["packet"]
    except Exception:  # noqa: BLE001
        return None
    obj = {"version": VERSION, "goal": name, "guide": str(g.get("guide") or ""), "builder": str(g.get("builder") or ""),
           "tester": str(g.get("tester") or ""), "last_builder": str(last.get("builder") or g.get("builder") or ""),
           "last_tester": str(last.get("tester") or g.get("tester") or ""),
           "builder_model": str(packet.get("model") or ""), "builder_effort": str(packet.get("effort") or ""),
           "tester_model": str(g.get("tester_model") or ""), "tester_effort": str(g.get("tester_effort") or ""),
           "task_uu": task_uu, "built": int(time.time() if now is None else now)}
    return obj if valid(obj) else None


def as_goal(template) -> dict:
    """A goal record the panel can read the roles from: `builder`, `tester`, the tester words, and `_template_words`, the
    builder words as `(model, effort)` with None for a word that is not there (what `_builder_words` takes from a task packet)."""
    return {"builder": template["builder"], "tester": template["tester"], "guide": template["guide"],
            "tester_model": template["tester_model"], "tester_effort": template["tester_effort"],
            "_template_words": (template["builder_model"] or None, template["builder_effort"] or None)}


def dump(template) -> str:
    return json.dumps(template, sort_keys=True, separators=(",", ":")) + "\n"


def write(template, out) -> None:
    """Write `template` to the file `out`, atomically, mode 0600."""
    out = Path(out)
    temp = out.with_name(out.name + ".new")
    temp.write_text(dump(template), encoding="utf-8")
    temp.chmod(0o600)
    os.replace(temp, out)


def main(argv=None, out=print) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = dest = None
    while args:
        word = args.pop(0)
        if word == "--root" and args:
            root = args.pop(0)
        elif word == "--out" and args:
            dest = args.pop(0)
        else:
            out("usage: python3 -m umwayi.approvaltemplate --root ROOT [--out FILE]")
            return 2
    if root is None:
        out("usage: python3 -m umwayi.approvaltemplate --root ROOT [--out FILE]")
        return 2
    template = build(root)
    if template is None:
        out("approval template: this root has no approved goal that is not stopped. Nothing was made.")
        return 1
    for key in ("goal", "guide", "builder", "tester", "last_builder", "last_tester", "builder_model", "builder_effort",
                "tester_model", "tester_effort", "task_uu"):
        out(f"  {key}: {template[key] if template[key] != '' else '(none)'}")
    if dest:
        write(template, dest)
        out(f"approval template: written ({len(dump(template))} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
