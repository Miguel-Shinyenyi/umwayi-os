"""The tree of goals of one module of a project (Muse try 7, step 3).

One record file in a goal root holds the tree of goals of the project's
current module: version, module, made and nodes. A node has an id of dotted
numbers (the root is 1, a child adds one number), a title, an aim, an area
of claims, the claimed files that are new, checks, depends, a parent and a
state, and an optional one line refusal reason. Every function takes the project root where it reads or writes; the
rest take records only. Nothing here names any one project: each root, each
module name and each claim is given by the caller.

The record is read and written the way the goal records are: regular files
only, a size cap, an atomic write, no link followed. Each refusal is one
fixed word on the error, with one fixed line that never holds a claim or a
title from the file.
"""

from __future__ import annotations

import copy
import json
import os
import re
from datetime import date as _date
from pathlib import Path

from umwayi import fsutil
from umwayi.errors import UmwayiError

VERSION = 1
# The tree file cap is 2 MB. Depth 4 and width 7 allow 400 nodes, and a
# realistic tree of 57 nodes with short aims is already about 84 KB, so the
# old 64 KB cap refused trees the depth and width caps allow. 2 MB holds a
# full tree of 400 nodes with full size fields.
MAX_TREE_FILE = 2 * 1024 * 1024
# Depth 4 and width 7 allow at most 1 + 7 + 49 + 343 = 400 nodes. A record
# over this count is refused with the size word.
MAX_NODES = 400
# A node area holds at most 200 claims. Old tree files with a 40 entry
# area still validate: the bound only grew.
MAX_AREA_CLAIMS = 200
OUT_DIR = "." + "umwayi"
OUT_NAME = "goal-tree.json"

NODE_KEYS = ("id", "title", "aim", "area", "new", "checks", "depends", "parent", "state")
REASON_KEY = "reason"
REASON_MAX = 120
RECORD_KEYS = ("version", "module", "made", "nodes")
STATES = ("draft", "vetted", "queued", "building", "done", "back")
ALLOWED = {
    "draft": ("vetted",),
    "vetted": ("queued", "draft"),
    "queued": ("building", "back"),
    "building": ("done", "back"),
    "back": ("vetted", "draft"),
    "done": ("back",),
}
# Moves of a node with children. A parent is never queued or building, and it
# reaches done only when every child is done. The move is asked for and
# refused while a child is not done. It is never derived on its own.
ALLOWED_PARENT = {
    "draft": ("vetted",),
    "vetted": ("draft", "done"),
    "queued": (),
    "building": (),
    "done": ("back",),
    "back": ("vetted", "draft"),
}

LINES = {
    "shape": "refused: the goal tree has the wrong shape.",
    "depth": "refused: the goal tree is too deep.",
    "width": "refused: a goal has too many children.",
    "outside": "refused: a goal claims outside its parent.",
    "depends": "refused: a goal depends the wrong way.",
    "state": "refused: the state move is not allowed.",
    "size": "refused: the goal tree file is too big.",
}

_ID_RE = re.compile(r"[1-9][0-9]*(?:\.[1-9][0-9]*)*")
_ID_PART = re.compile(r"[1-9][0-9]*")
_MADE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class TreeError(UmwayiError):
    """A goal tree that cannot be read, written or changed. One fixed word."""

    def __init__(self, message, word):
        super().__init__(message)
        self.word = word


def _refuse(word):
    raise TreeError(LINES[word], word)


def _text_ok(value, low, high, extra=""):
    """A string of low to high characters with no control character in it,
    except those named in extra. A title is one line; an aim is plain text."""
    if not isinstance(value, str):
        return False
    if not low <= len(value) <= high:
        return False
    for ch in value:
        if ch in extra:
            continue
        code = ord(ch)
        if code < 32 or code == 127:
            return False
    return True


def _claim_ok(value):
    """A relative folder (ends with a slash) or a relative file path: no
    absolute path, no dot or dot dot part, no empty part, no backslash, no
    control character."""
    if not isinstance(value, str) or not value:
        return False
    if "\\" in value or value.startswith("/"):
        return False
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            return False
    body = value[:-1] if value.endswith("/") else value
    if not body:
        return False
    for part in body.split("/"):
        if part in ("", ".", ".."):
            return False
    return True


def _made_ok(value):
    if not isinstance(value, str) or _MADE_RE.fullmatch(value) is None:
        return False
    try:
        _date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _reason_ok(value):
    """A bounded one line refusal reason on a node: 1 to 120 printable
    characters. Control characters (including the line break) refuse it,
    so the field stays one line."""
    return _text_ok(value, 1, REASON_MAX)


def _id_ok(value):
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def _depth(node_id):
    return node_id.count(".") + 1


def _sort_key(node_id):
    return tuple(int(part) for part in node_id.split("."))


def inside(claim, area):
    """True when the claim sits inside the area. A file is inside a folder
    claim that is a prefix of it, or equal to a file claim; a folder is
    inside a folder claim that is a prefix of it. Step 11 uses this one."""
    if not isinstance(claim, str):
        return False
    if not isinstance(area, (list, tuple)):
        return False
    for entry in area:
        if not isinstance(entry, str) or not entry:
            continue
        if entry.endswith("/"):
            if claim.startswith(entry):
                return True
        elif claim == entry:
            return True
    return False


def _has_cycle(nodes):
    edges = {item["id"]: list(item["depends"]) for item in nodes}
    color = {key: 0 for key in edges}
    for root in edges:
        if color[root] != 0:
            continue
        stack = [(root, False)]
        while stack:
            node_id, closing = stack.pop()
            if closing:
                color[node_id] = 2
                continue
            if color[node_id] == 2:
                continue
            if color[node_id] == 1:
                return True
            color[node_id] = 1
            stack.append((node_id, True))
            for dep in edges[node_id]:
                if color[dep] != 2:
                    stack.append((dep, False))
    return False


def validate(record):
    """Check the whole record. Raises TreeError with one fixed word, else
    returns None. Runs on every read and before every write."""
    if not isinstance(record, dict) or set(record) != set(RECORD_KEYS):
        _refuse("shape")
    if record["version"] != 1:
        _refuse("shape")
    if not _text_ok(record["module"], 1, 200):
        _refuse("shape")
    if not _made_ok(record["made"]):
        _refuse("shape")
    nodes = record["nodes"]
    if not isinstance(nodes, list) or not nodes:
        _refuse("shape")
    if len(nodes) > MAX_NODES:
        _refuse("size")
    seen = set()
    for item in nodes:
        if not isinstance(item, dict):
            _refuse("shape")
        keys = set(item)
        if keys == set(NODE_KEYS):
            pass
        elif keys == set(NODE_KEYS) | {REASON_KEY} and _reason_ok(item[REASON_KEY]):
            pass
        else:
            _refuse("shape")
        if not _id_ok(item["id"]):
            _refuse("shape")
        if item["id"] in seen:
            _refuse("shape")
        seen.add(item["id"])
        if not _text_ok(item["title"], 1, 120):
            _refuse("shape")
        if not _text_ok(item["aim"], 1, 2000, "\n\t"):
            _refuse("shape")
        area = item["area"]
        if (not isinstance(area, list) or not 1 <= len(area) <= MAX_AREA_CLAIMS
                or any(not _claim_ok(claim) for claim in area)):
            _refuse("shape")
        new = item["new"]
        if (not isinstance(new, list)
                or any(not _claim_ok(claim) or claim.endswith("/") for claim in new)
                or any(not inside(claim, area) for claim in new)):
            _refuse("shape")
        checks = item["checks"]
        if (not isinstance(checks, list) or len(checks) > 12
                or any(not _text_ok(line, 1, 300) for line in checks)):
            _refuse("shape")
        depends = item["depends"]
        if not isinstance(depends, list):
            _refuse("shape")
        for dep in depends:
            if not _id_ok(dep):
                _refuse("shape")
        parent = item["parent"]
        if parent is not None and not _id_ok(parent):
            _refuse("shape")
        if item["state"] not in STATES:
            _refuse("shape")
    by_id = {item["id"]: item for item in nodes}
    roots = [item for item in nodes if item["parent"] is None]
    if len(roots) != 1:
        _refuse("shape")
    if roots[0]["id"] != "1":
        _refuse("shape")
    for item in nodes:
        if item["parent"] is None:
            continue
        parent = item["parent"]
        if parent not in by_id:
            _refuse("shape")
        head, dot, tail = item["id"].rpartition(".")
        if not dot or head != parent or _ID_PART.fullmatch(tail) is None:
            _refuse("shape")
    keys = [_sort_key(item["id"]) for item in nodes]
    if any(second <= first for first, second in zip(keys, keys[1:])):
        _refuse("shape")
    for item in nodes:
        if _depth(item["id"]) > 4:
            _refuse("depth")
    kids: dict = {}
    for item in nodes:
        if item["parent"] is not None:
            kids.setdefault(item["parent"], []).append(item["id"])
    for child_ids in kids.values():
        if len(child_ids) > 7:
            _refuse("width")
    for item in nodes:
        if item["parent"] is None:
            continue
        parent_area = by_id[item["parent"]]["area"]
        for claim in item["area"]:
            if not inside(claim, parent_area):
                _refuse("outside")
    for item in nodes:
        for dep in item["depends"]:
            if dep not in by_id:
                _refuse("depends")
            if dep == item["id"]:
                _refuse("depends")
            if item["id"].startswith(dep + ".") or dep.startswith(item["id"] + "."):
                _refuse("depends")
    if _has_cycle(nodes):
        _refuse("depends")
    return None


def record_path(root) -> Path:
    """Where the tree command reads and writes. Built from parts, so no path
    of any one project is written here."""
    return Path(root) / OUT_DIR / OUT_NAME


LOCK_NAME = "goal-tree.lock"


def lock_path(root) -> Path:
    """Where the advisory lock of the tree file lives (see fsutil.file_lock)."""
    return Path(root) / OUT_DIR / LOCK_NAME


def read(root):
    """The validated record, or None when the file is not there. A link at
    the file's place, or a file that is not regular or not well formed, is
    refused with one fixed word."""
    path = record_path(root)
    if not os.path.lexists(path):
        return None
    if os.path.islink(path):
        _refuse("shape")
    try:
        data = fsutil.read_regular(Path(path), MAX_TREE_FILE)
    except fsutil.TooBig:
        _refuse("size")
    except fsutil.NotRegular:
        _refuse("shape")
    except OSError:
        _refuse("shape")
    try:
        record = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        _refuse("shape")
    validate(record)
    return record


def write(root, record):
    """Validate, then write atomically. A record over the size cap is
    refused, and the input is never changed."""
    validate(record)
    data = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(data) > MAX_TREE_FILE:
        _refuse("size")
    path = record_path(root)
    if os.path.lexists(path) and os.path.islink(path):
        _refuse("shape")
    path.parent.mkdir(parents=True, exist_ok=True)
    fsutil.atomic_write(path, data, 0o600)


def new_tree(module, title, aim, area, today):
    """A record with the root node in draft. Bad input is refused with the
    shape word, like a bad record."""
    if not _text_ok(module, 1, 200):
        _refuse("shape")
    if not _text_ok(title, 1, 120):
        _refuse("shape")
    if not _text_ok(aim, 1, 2000, "\n\t"):
        _refuse("shape")
    if (not isinstance(area, list) or not 1 <= len(area) <= MAX_AREA_CLAIMS
            or any(not _claim_ok(claim) for claim in area)):
        _refuse("shape")
    if not _made_ok(today):
        _refuse("shape")
    record = {
        "version": 1,
        "module": module,
        "made": today,
        "nodes": [{
            "id": "1",
            "title": title,
            "aim": aim,
            "area": list(area),
            "new": [],
            "checks": [],
            "depends": [],
            "parent": None,
            "state": "draft",
        }],
    }
    validate(record)
    return record


def _child_number(nodes, parent_id):
    numbers = []
    for item in nodes:
        head, dot, tail = item["id"].rpartition(".")
        if dot and head == parent_id and _ID_PART.fullmatch(tail) is not None:
            numbers.append(int(tail))
    return max(numbers, default=0) + 1


def add_child(record, parent_id, title, aim, area, new=(), checks=(), depends=()):
    """A new record with the next free child id under the parent, sorted in
    number order. The input is never changed; a bad child is refused."""
    validate(record)
    if not _id_ok(parent_id):
        _refuse("shape")
    if not any(item["id"] == parent_id for item in record["nodes"]):
        _refuse("shape")
    if not _text_ok(title, 1, 120):
        _refuse("shape")
    if not _text_ok(aim, 1, 2000, "\n\t"):
        _refuse("shape")
    if (not isinstance(area, (list, tuple)) or not 1 <= len(area) <= MAX_AREA_CLAIMS
            or any(not _claim_ok(claim) for claim in area)):
        _refuse("shape")
    if (not isinstance(new, (list, tuple))
            or any(not _claim_ok(claim) or claim.endswith("/") for claim in new)
            or any(not inside(claim, area) for claim in new)):
        _refuse("shape")
    if (not isinstance(checks, (list, tuple)) or len(checks) > 12
            or any(not _text_ok(line, 1, 300) for line in checks)):
        _refuse("shape")
    if not isinstance(depends, (list, tuple)):
        _refuse("shape")
    for dep in depends:
        if not _id_ok(dep):
            _refuse("shape")
    made = copy.deepcopy(record)
    child_id = parent_id + "." + str(_child_number(made["nodes"], parent_id))
    made["nodes"].append({
        "id": child_id,
        "title": title,
        "aim": aim,
        "area": list(area),
        "new": list(new),
        "checks": list(checks),
        "depends": list(depends),
        "parent": parent_id,
        "state": "draft",
    })
    made["nodes"].sort(key=lambda item: _sort_key(item["id"]))
    validate(made)
    return made


def set_state(record, node_id, state):
    """A new record with the node moved to the new state. A leaf follows the
    table. A node with children follows the parent table: draft to vetted,
    vetted to draft, vetted to done only when every child is done, done to
    back, back to vetted and back to draft. A move the table does not allow
    is refused with the state word, as is a move of a child away from done
    while its parent is done; the input never changes."""
    validate(record)
    if state not in STATES:
        _refuse("shape")
    wanted = None
    for item in record["nodes"]:
        if item["id"] == node_id:
            wanted = item
            break
    if wanted is None:
        _refuse("shape")
    kids = [item for item in record["nodes"] if item["parent"] == node_id]
    table = ALLOWED_PARENT if kids else ALLOWED
    if (wanted["state"], state) not in tuple(
            (past, next_) for past, nexts in table.items() for next_ in nexts):
        _refuse("state")
    if state == "done" and any(kid["state"] != "done" for kid in kids):
        _refuse("state")
    if wanted["parent"] is not None:
        for item in record["nodes"]:
            if item["id"] == wanted["parent"] and item["state"] == "done":
                if state != "done":
                    _refuse("state")
                break
    made = copy.deepcopy(record)
    for item in made["nodes"]:
        if item["id"] == node_id:
            item["state"] = state
            break
    validate(made)
    return made


def ready_parents(record):
    """The ids of nodes with children that are vetted and whose children are
    all done, deepest first. A caller closes them in order with set_state to
    done."""
    validate(record)
    owned = {item["parent"] for item in record["nodes"] if item["parent"] is not None}
    found = []
    for item in record["nodes"]:
        if item["id"] not in owned or item["state"] != "vetted":
            continue
        kids = [kid for kid in record["nodes"] if kid["parent"] == item["id"]]
        if kids and all(kid["state"] == "done" for kid in kids):
            found.append(item["id"])
    found.sort(key=lambda node_id: (-_depth(node_id), _sort_key(node_id)))
    return found


def node(record, node_id):
    """One node by id, or None when there is none."""
    validate(record)
    for item in record["nodes"]:
        if item["id"] == node_id:
            return copy.deepcopy(item)
    return None


def children(record, node_id):
    """The direct children of one node, in number order."""
    validate(record)
    if not any(item["id"] == node_id for item in record["nodes"]):
        _refuse("shape")
    return [copy.deepcopy(item) for item in record["nodes"] if item["parent"] == node_id]


def leaves(record):
    """The nodes with no child, in number order."""
    validate(record)
    owned = {item["parent"] for item in record["nodes"] if item["parent"] is not None}
    return [copy.deepcopy(item) for item in record["nodes"] if item["id"] not in owned]


def show_lines(record):
    """Plain lines for the tree command: one line per node, indented, with
    the id, the state, the title and the count of claims."""
    validate(record)
    lines = []
    for item in record["nodes"]:
        indent = "  " * (_depth(item["id"]) - 1)
        count = len(item["area"])
        word = "claim" if count == 1 else "claims"
        lines.append(f"{indent}{item['id']} {item['state']} {item['title']} ({count} {word})")
    return lines
