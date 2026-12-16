"""Muse try 7, step 18: what a merge, a refusal, or a conflict sends back.

A merged pull request marks its leaf done, and each parent whose
children are all done goes to done too, up the tree. A leaf whose
pull request is refused twice, or conflicts, goes back to `back`
(the state the vetting step reads) with the reason kept as a bounded
one line word, and the caller starts no more fix tries. A refusal
before the second changes nothing. When the last leaf of the tree is
done, the caller runs step 5 again: are we there yet.

Pure code: records in, records out. No helper runs and nothing is
written. Every id, text, kind, count and reason comes in as an
argument, so no path of any one project is named here. Standard
library and the sibling record modules only.

Where the reason lives. The tree record allowlists one optional node
field for it (`reason`, one line of at most 120 characters, checked
by the record validation like every other field), so the reason sits
on the leaf itself and in the result under `reason`. A merge clears a
stale reason from every node it marks done.
"""

from __future__ import annotations

import copy

from umwayi import goaldraw, goaltree

DONE = "done"
BACK = "back"
WAIT = "wait"
UNKNOWN = "unknown"
NOT_LEAF = "not_leaf"
ALREADY = "already"

ARE_WE_THERE = "are_we_there"
MORE = "more"

KINDS = ("merged", "refused", "conflict")
REASON_MAX = 120


def _one_word(value, fallback):
    """The reason as one bounded line: the first blank separated word,
    cut to REASON_MAX with control characters dropped, or the fallback
    when none is left. Always a value the record validation accepts."""
    words = str(value).split() if isinstance(value, str) else []
    if not words:
        words = str(fallback).split() if isinstance(fallback, str) else []
    if not words:
        return "refused"
    kept = "".join(ch for ch in words[0][:REASON_MAX]
                   if ord(ch) >= 32 and ord(ch) != 127)
    return kept or "refused"


def _count_of(value):
    """The refusals so far as a whole number; anything unreadable is 0."""
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number >= 0 else 0


def _target_id(event):
    """The node id the event names, or None when it names none.

    The id travels in the event, or in the tail of the queue text
    (read with the draw step reader) when the event carries no id.
    """
    if not isinstance(event, dict):
        return None
    node = event.get("node")
    if node is None:
        return goaldraw.node_of(event.get("text"))
    return node if isinstance(node, str) else None


def apply_event(tree, event):
    """The tree after one pull request event, with the result.

    The event is a dict {"node": id or None, "text": the queue text,
    "kind": "merged" | "refused" | "conflict", "count": refusals so
    far, "reason": one word}. Returns (new_tree, result). The input
    tree never changes.

    Merged: the leaf goes to done, and each parent whose children are
    all done goes to done too, up the tree; the result word is done
    with the ids that changed, leaf first. Refused with count 2 or
    more, or conflict: the leaf goes back to back with the reason kept
    on the node and in result["reason"], the result word is back, and
    result["stop_fix_tries"] is True. Refused with count below 2
    changes nothing (word wait). An unknown node, a node that is not
    a leaf, or a node already done changes nothing (words unknown,
    not_leaf, already); so does an unknown kind. The same event twice
    gives the same tree.
    """
    goaltree.validate(tree)
    made = copy.deepcopy(tree)
    if not isinstance(event, dict):
        return made, {"word": UNKNOWN, "ids": []}
    target = _target_id(event)
    by_id = {item["id"]: item for item in made["nodes"]}
    node = by_id.get(target) if isinstance(target, str) else None
    if node is None:
        return made, {"word": UNKNOWN, "ids": []}
    if node["id"] in {item["parent"] for item in made["nodes"] if item["parent"] is not None}:
        return made, {"word": NOT_LEAF, "ids": []}
    if node.get("state") == DONE:
        return made, {"word": ALREADY, "ids": []}
    kind = event.get("kind")
    if kind == "merged":
        node["state"] = DONE
        node.pop(goaltree.REASON_KEY, None)
        changed = [node["id"]]
        parent_id = node.get("parent")
        while isinstance(parent_id, str):
            parent = by_id.get(parent_id)
            if parent is None:
                break
            kids = [item for item in made["nodes"] if item.get("parent") == parent_id]
            if not kids or any(kid.get("state") != DONE for kid in kids):
                break
            if parent.get("state") == DONE:
                break
            parent["state"] = DONE
            parent.pop(goaltree.REASON_KEY, None)
            changed.append(parent["id"])
            parent_id = parent.get("parent")
        goaltree.validate(made)
        return made, {"word": DONE, "ids": changed}
    if kind == "refused" and _count_of(event.get("count", 0)) < 2:
        return made, {"word": WAIT, "ids": []}
    if kind in ("refused", "conflict"):
        node["state"] = BACK
        reason = _one_word(event.get("reason"), kind)
        node[goaltree.REASON_KEY] = reason
        goaltree.validate(made)
        return made, {"word": BACK, "ids": [node["id"]],
                      "reason": reason,
                      "stop_fix_tries": True}
    return made, {"word": UNKNOWN, "ids": []}


def tree_done(tree):
    """True when every leaf of the current module is done."""
    return all(leaf.get("state") == DONE for leaf in goaltree.leaves(tree))


def next_step(tree):
    """The fixed next word: are_we_there (run step 5 again) when every
    leaf of the current module is done, else more."""
    return ARE_WE_THERE if tree_done(tree) else MORE
