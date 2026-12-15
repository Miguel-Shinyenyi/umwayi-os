"""The view of a goal tree with states (Muse try 7, step 19).

A command shows the tree with states, and the driver's status line says
how many leaves are vetted, queued, building and done. This module holds
that view: `counts` over the leaves only, `module` for the module name,
`status_line` for the one fixed driver line, `view_lines` for the
indented tree with the state beside each node, and `driver_line`, which a
later step wires into the driver.

Every function takes records, not paths, except `driver_line`, which
reads the record file of a root through goaltree.read. Nothing here names
a path, file name, folder layout, language or list of any one project:
each root, each module name and each claim is given by the caller.
Standard library and umwayi only.
"""

from __future__ import annotations

from pathlib import Path

from umwayi import goaltree

STATES = ("draft", "vetted", "queued", "building", "done", "back")
MAX_LINE = 200


def _depth(node_id):
    return node_id.count(".") + 1


def _claims_of(node):
    area = node.get("area")
    if not isinstance(area, list):
        return []
    return [claim for claim in area if isinstance(claim, str) and claim]


def _files_of(code_map):
    """{path: entry} for every file of the code map record."""
    out = {}
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if not isinstance(areas, list):
        return out
    for area in areas:
        if not isinstance(area, dict):
            continue
        files = area.get("files")
        if not isinstance(files, list):
            continue
        for entry in files:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                out.setdefault(entry["path"], entry)
    return out


def _held(claim, files):
    """How many mapped files the claimed area holds: a file claim holds
    the one file, a folder claim holds every file under it."""
    count = 0
    for path in files:
        if goaltree.inside(path, [claim]):
            count += 1
    return count


def module(tree):
    """The module name of the record."""
    goaltree.validate(tree)
    return tree["module"]


def counts(tree):
    """The leaf counts by state, plus the leaf total under "leaves".

    Only nodes with no child count: a parent and its children never both
    count. The record's own validation runs first.
    """
    found = {state: 0 for state in STATES}
    found["leaves"] = 0
    for node in goaltree.leaves(tree):
        state = node.get("state")
        if state in found:
            found[state] += 1
        found["leaves"] += 1
    return found


def status_line(tree):
    """One fixed line for the driver: the module and the leaf counts.

    None when there is no tree. No path and no title is named here.
    """
    if tree is None:
        return None
    found = counts(tree)
    name = module(tree)
    return (
        f"Tree of module {name}: "
        f"{found['leaves']} leaves, "
        f"{found['vetted']} vetted, "
        f"{found['queued']} queued, "
        f"{found['building']} building, "
        f"{found['done']} done, "
        f"{found['back']} back."
    )


def view_lines(tree, code_map=None):
    """One bounded line per node: the indent, the id, the state, the
    title and the count of claims. With a code map, each claimed area is
    named with the count of files it holds."""
    goaltree.validate(tree)
    files = None
    if code_map is not None:
        files = _files_of(code_map)
    lines = []
    for node in tree["nodes"]:
        indent = "  " * (_depth(node["id"]) - 1)
        claims = _claims_of(node)
        word = "claim" if len(claims) == 1 else "claims"
        if files is None:
            tail = f"({len(claims)} {word})"
        else:
            bits = []
            for claim in claims:
                held = _held(claim, files)
                one = "file" if held == 1 else "files"
                bits.append(f"{claim} {held} {one}")
            tail = f"({len(claims)} {word}: " + ", ".join(bits) + ")"
        line = f"{indent}{node['id']} {node['state']} {node['title']} {tail}"
        if len(line) > MAX_LINE:
            line = line[: MAX_LINE - 3] + "..."
        lines.append(line)
    return lines


def driver_line(root):
    """The driver's status line for the root: the one fixed line, or None
    when the root holds no tree yet. A later step wires this in. Reads
    only; nothing is written."""
    return status_line(goaltree.read(Path(root)))
