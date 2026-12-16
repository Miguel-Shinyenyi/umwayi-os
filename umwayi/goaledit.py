"""Muse try 7, step 16: a later talk on a tree that exists changes only the nodes it names.

A talk on a tree that exists does not rebuild the tree. It changes the named
nodes in place: a changed leaf in state draft, vetted or back goes back to
draft for vetting and keeps its id, while every other node stays byte equal.
A node that is building is never pulled: the change waits for it and is kept
in the result so a later call can release it once the node leaves building.
A queued leaf changes only when the caller passes queued_ok.

Pure code: records only, no helper is started and nothing is written. Every
root, claim and check comes in as an argument, so no path of any one project
is named here.
"""

from __future__ import annotations

import copy
import re

from umwayi import goaltree

ALLOWED_KEYS = ("title", "aim", "area", "checks", "depends")
EDITABLE = ("draft", "vetted", "back")
APPLIED = "applied"
WAITS = "waits"
DONE = "done"
UNKNOWN = "unknown"
INVALID = "invalid"

_ID_RE = re.compile(r"[1-9][0-9]*(?:\.[1-9][0-9]*)*")
_CHANGE_RE = re.compile(r"(?<![A-Za-z])change\s+([1-9][0-9]*(?:\.[1-9][0-9]*)*)(?![0-9.])",
                        re.IGNORECASE)


def _sort_key(node_id: str) -> tuple:
    """The node id as numbers, so 1.10 sorts after 1.2."""
    return tuple(int(part) for part in node_id.split("."))


def _find(made, node_id):
    """The live node dict in the working copy, or None."""
    if not isinstance(node_id, str):
        return None
    for item in made.get("nodes", ()):
        if isinstance(item, dict) and item.get("id") == node_id:
            return item
    return None


def _apply_one(made, change, queued_ok: bool, waiting: list):
    """One change dict onto the working copy. Returns (node id, word).

    applied: the fields were set and a vetted, back or queued leaf is back in
    draft. waits: a building node, or a queued node without queued_ok; the
    change dict is kept in waiting and the tree is untouched for that node.
    done: a done node is never changed. unknown: the id names no node, or the
    change is not a dict with a string id. invalid: a key outside title, aim,
    area, checks and depends, no field at all, or a change the tree refuses;
    the tree is untouched for that node.
    """
    node_id = change.get("id") if isinstance(change, dict) else None
    node = _find(made, node_id)
    if not isinstance(change, dict) or not isinstance(node_id, str) or node is None:
        return node_id, UNKNOWN
    fields = {key: value for key, value in change.items() if key != "id"}
    if not fields or any(key not in ALLOWED_KEYS for key in fields):
        return node_id, INVALID
    state = node.get("state")
    if state == "building":
        waiting.append(copy.deepcopy(change))
        return node_id, WAITS
    if state == "done":
        return node_id, DONE
    if state == "queued" and not queued_ok:
        waiting.append(copy.deepcopy(change))
        return node_id, WAITS
    if state != "draft" and state not in EDITABLE and not (state == "queued" and queued_ok):
        return node_id, INVALID
    saved = copy.deepcopy(node)
    for key, value in fields.items():
        if key in ("area", "checks", "depends") and isinstance(value, (list, tuple)):
            node[key] = list(value)
        else:
            node[key] = value
    if node.get("state") != "draft":
        node["state"] = "draft"
    try:
        goaltree.validate(made)
    except Exception:  # noqa: BLE001  closed: a refused change keeps the saved node
        for pos, item in enumerate(made["nodes"]):
            if isinstance(item, dict) and item.get("id") == node_id:
                made["nodes"][pos] = saved
                break
        return node_id, INVALID
    return node_id, APPLIED


def apply_change(tree, changes, queued_ok=False):
    """Change the named nodes of a copy of the tree. Returns (new tree, result).

    changes is a list of dicts {"id": node id, field: new value} where each
    field is one of title, aim, area, checks and depends. The input tree and
    the input dicts never change. Nodes the change does not name keep their
    exact bytes. result holds words {node id: one of applied, waits, done,
    unknown, invalid}, waiting [the change dicts that wait] and applied [the
    node ids changed, in order].
    """
    goaltree.validate(tree)
    made = copy.deepcopy(tree)
    words: dict = {}
    waiting: list = []
    applied: list = []
    for change in changes or ():
        node_id, word = _apply_one(made, change, bool(queued_ok), waiting)
        words[node_id] = word
        if word == APPLIED and node_id not in applied:
            applied.append(node_id)
    return made, {"words": words, "waiting": waiting, "applied": applied}


def release_waiting(tree, waiting):
    """Apply saved waiting changes whose nodes left building. Returns (tree, ids).

    Each dict of waiting is retried with the plain apply rules, so a node now
    in draft, vetted or back takes its change and goes to draft, while a node
    still building, still queued, done, unknown or refused is skipped. The
    second item is the list of node ids changed, in order; entries that were
    skipped stay the caller copy of waiting for a later call.
    """
    goaltree.validate(tree)
    made = copy.deepcopy(tree)
    applied: list = []
    for change in waiting or ():
        if not isinstance(change, dict):
            continue
        node_id = change.get("id")
        cand, result = apply_change(made, [change])
        if result["words"].get(node_id) == APPLIED:
            made = cand
            applied.append(node_id)
    return made, applied


def named(talk_record) -> list:
    """The node ids the owner text named in the last round, in tree order.

    Takes the ids found in the record named list, plus the ids carried by the
    record proposed nodes, plus the ids typed as `change <id> ...` in the
    record owner lines. Unknown shapes read as no ids.
    """
    found: dict = {}
    if isinstance(talk_record, dict):
        for item in talk_record.get("named", ()):
            if isinstance(item, str) and _ID_RE.fullmatch(item):
                found.setdefault(item, _sort_key(item))
        for item in talk_record.get("nodes", ()):
            if isinstance(item, dict):
                node_id = item.get("id")
                if isinstance(node_id, str) and _ID_RE.fullmatch(node_id):
                    found.setdefault(node_id, _sort_key(node_id))
        for line in talk_record.get("said", ()):
            if not isinstance(line, str):
                continue
            for hit in _CHANGE_RE.finditer(line):
                found.setdefault(hit.group(1), _sort_key(hit.group(1)))
    return sorted(found, key=lambda node_id: found[node_id])
