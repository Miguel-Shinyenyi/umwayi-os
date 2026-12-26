"""Muse try 7, integration B: draw vetted leaves into the queue.

Vetted leaves of the current module, in forecast order, become task
rows in the queue with the [node ID] tail, if not open; their nodes
go to queued. A dry run writes nothing. Pure except for the file
writes it makes: the standard library and the sibling record modules
only.
"""

from __future__ import annotations

from datetime import date as _date
from pathlib import Path

from umwayi import fsutil
from umwayi import goaldraw
from umwayi import goalorder
from umwayi import goaltree
from umwayi import taskqueue

MAX_DEFAULT = 5


def current_module(root, tree):
    """The module to draw: the main goal current module when it reads,
    else the tree module."""
    try:
        text = (Path(root) / "main-goal.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return tree.get("module") if isinstance(tree, dict) else None
    lines = text.splitlines()
    for pos, line in enumerate(lines):
        import re
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line,
                    re.IGNORECASE) is None:
            continue
        for later in lines[pos + 1:]:
            if re.match(r"\s*#{1,6}(\s|$)", later):
                return None
            name = later.strip().strip("`\"'")
            if name:
                return name
        return None
    return tree.get("module") if isinstance(tree, dict) else None


def queued_nodes(root) -> set:
    """The node ids already carried by queue rows, read from the tails."""
    try:
        rows = taskqueue.list_rows(Path(root))
    except Exception:
        return set()
    found = set()
    for row in rows:
        if row.status == "closed":  # G-0695a: a closed row no longer carries its leaf, so a leaf vetted again is drawn again
            continue
        for text in (row.recommendation, row.title):
            node = goaldraw.node_of(text)
            if node is not None:
                found.add(node)
    return found


def plan(tree):
    """The forecast order plan of the tree."""
    return goalorder.plan_order(tree)


def draw_rows(root, limit=MAX_DEFAULT):
    """The (rows, held, module) the queue should gain, without writing."""
    tree = goaltree.read(Path(root))
    if tree is None:
        return [], {}, None
    module = current_module(root, tree)
    if not isinstance(module, str) or not module:
        return [], {}, tree.get("module")
    try:
        order = plan(tree)
    except Exception:
        return [], {}, module
    try:
        size = int(limit)
    except (TypeError, ValueError):
        size = 0
    rows, held = goaldraw.draw(tree, module, order,
                               queued_ids=queued_nodes(root),
                               limit=size, hold_shared=True)  # G-0696b (S1-02): leaves that name one file are drawn one after the other
    return rows, held, module


def run(root, limit=MAX_DEFAULT, dry_run=False, now=None) -> dict:
    """Draw the vetted leaves into the queue.

    Returns {"added": [row ids], "rows": [drawn row dicts], "held": {},
    "module": name}. With dry_run, writes nothing. Without it, each
    drawn row becomes a task row if not open, and its node goes to
    queued; the tree is saved when it changed. The read-modify-write
    runs under the tree lock, so a grow pass and a loop step cannot
    lose each other's change.
    """
    base = Path(root)
    try:
        with fsutil.file_lock(goaltree.lock_path(base)):
            tree = goaltree.read(base)
            if tree is None:
                return {"added": [], "rows": [], "held": {}, "module": None}
            rows, held, module = draw_rows(base, limit)
            if dry_run:
                return {"added": [], "rows": rows, "held": held,
                        "module": module}
            day = now or _date.today().isoformat()
            added = []
            for row in rows:
                line = goaldraw.queue_line(row)
                try:
                    made, is_new = taskqueue.add_once(
                        base, "task", row["title"], line, day)
                except Exception:
                    continue
                added.append(made.id)
            try:
                live = goaltree.read(base)
            except Exception:
                live = tree
            if live is None:
                return {"added": added, "rows": rows, "held": held,
                        "module": module}
            changed = False
            for row in rows:
                node = goaltree.node(live, row["id"])
                if node is None or node.get("state") != "vetted":
                    continue
                try:
                    live = goaltree.set_state(live, row["id"], "queued")
                except Exception:
                    continue
                changed = True
            if changed:
                goaltree.write(base, live)
            return {"added": added, "rows": rows, "held": held,
                    "module": module}
    except fsutil.TreeLocked:
        return {"added": [], "rows": [], "held": {}, "module": None, "locked": True}


def dry_lines(root, limit=MAX_DEFAULT) -> list:
    """What a draw would queue, without writing."""
    rows, held, module = draw_rows(root, limit)
    if module is None:
        return ["tree draw: no tree yet."]
    lines = ["tree draw: module %s: %d vetted leave(s) would queue."
             % (module, len(rows))]
    for row in rows:
        lines.append("tree draw: queue %s [node %s]."
                     % (row["title"], row["id"]))
    for leaf_id in sorted(held):
        lines.append("tree draw: hold %s (%s)." % (leaf_id, held[leaf_id]))
    lines.append("tree draw: dry run: nothing was written.")
    return lines
