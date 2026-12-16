"""The order of the leaves of a goal tree.

From the claims and the depends lines of the tree, this step orders the
leaves that are ready to run. Leaves with no claim in common and no
depends path between them may run side by side in one wave. Leaves that
share a claim run one after the other, the later cut from the one before.
Pure code: no helper runs and nothing is written. Every root, claim and
id comes in as an argument, so no path of any one project is named here.
"""

from __future__ import annotations

from umwayi import goalvet
from umwayi.errors import UmwayiError

ORDERED = ("draft", "vetted", "back")
WAITING = ("queued", "building")

LINES = {
    "cycle": "refused: the leaf order has a cycle.",
    "notree": "refused: there is no goal tree to order.",
}


class OrderError(UmwayiError):
    """A leaf order that cannot be built. One fixed word."""

    def __init__(self, message, word):
        super().__init__(message)
        self.word = word


def _refuse(word):
    raise OrderError(LINES[word], word)


def _sort_key(node_id):
    return tuple(int(part) for part in node_id.split("."))


def _claims(node):
    area = node.get("area")
    if not isinstance(area, list):
        return []
    return [claim for claim in area if isinstance(claim, str) and claim]


def _nodes_of(tree):
    if not isinstance(tree, dict):
        _refuse("notree")
    nodes = tree.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        _refuse("notree")
    return nodes


def _leaves(nodes):
    shaped = [item for item in nodes
              if isinstance(item, dict) and isinstance(item.get("id"), str)]
    owned = {item.get("parent") for item in shaped}
    return [item for item in shaped if item.get("id") not in owned]


def _depends_on(nodes, start, wanted):
    edges = {}
    for item in nodes:
        if not isinstance(item, dict):
            continue
        depends = item.get("depends")
        if isinstance(depends, list):
            edges[item.get("id")] = [dep for dep in depends if isinstance(dep, str)]
    seen = set()
    stack = [start]
    while stack:
        current = stack.pop()
        for dep in edges.get(current, ()):
            if dep == wanted:
                return True
            if dep not in seen:
                seen.add(dep)
                stack.append(dep)
    return False


def _shares(left, right):
    for mine in _claims(left):
        for theirs in _claims(right):
            if goalvet.overlap(mine, theirs):
                return True
    return False


def _earlier(nodes, left, right):
    """The id that runs first of two leaves that share a claim: the one the
    other depends on, else the lower id in number order."""
    if _depends_on(nodes, left.get("id"), right.get("id")):
        return right.get("id"), left.get("id")
    if _depends_on(nodes, right.get("id"), left.get("id")):
        return left.get("id"), right.get("id")
    if _sort_key(left.get("id")) <= _sort_key(right.get("id")):
        return left.get("id"), right.get("id")
    return right.get("id"), left.get("id")


def _parse(tree):
    return _nodes_of(tree)


def plan_order(tree):
    """Order the leaves that are ready to run.

    Returns {"waves": [[leaf ids]...], "pairs": [(earlier, later)...],
    "free": [ids], "blocked": {leaf id: [waiting ids]}}. Waves are the
    layers of a topological order of the depends lines and the sharing
    order, each wave in id order. Pairs hold every two ordered leaves
    that share a claim. Free holds the scheduled leaves in no pair.
    Blocked holds ordered leaves that share a claim with a queued or
    building node, and ordered leaves held back by a depends line: a
    depends on a queued or building leaf blocks by that leaf id, and a
    depends on a blocked leaf blocks by the nearest blocked leaf id,
    directly or through a chain; a depends on a done leaf never blocks.
    Blocked leaves get no wave. A cycle is refused with the cycle
    word, and an empty tree with the notree word.
    """
    nodes = _parse(tree)
    leaves = _leaves(nodes)
    ordered = [leaf for leaf in leaves if leaf.get("state") in ORDERED]
    waiting = [item for item in nodes if item.get("state") in WAITING]
    blocked: dict = {}
    for leaf in ordered:
        hits = sorted({item.get("id") for item in waiting
                       if isinstance(item.get("id"), str) and _shares(leaf, item)},
                      key=_sort_key)
        if hits:
            blocked[leaf.get("id")] = hits
    by_id = {item.get("id"): item for item in nodes
             if isinstance(item, dict) and isinstance(item.get("id"), str)}
    changed = True
    while changed:
        changed = False
        for leaf in ordered:
            lid = leaf.get("id")
            depends = leaf.get("depends")
            if not isinstance(depends, list):
                continue
            hits = set()
            for dep in depends:
                if not isinstance(dep, str) or dep == lid:
                    continue
                target = by_id.get(dep)
                if target is None or not isinstance(target, dict):
                    continue
                if target.get("state") == "done":
                    continue
                if target.get("state") in WAITING or dep in blocked:
                    hits.add(dep)
            if hits:
                merged = sorted(set(blocked.get(lid, [])) | hits, key=_sort_key)
                if merged != blocked.get(lid):
                    blocked[lid] = merged
                    changed = True
    sched = [leaf for leaf in ordered if leaf.get("id") not in blocked]
    sched_ids = {leaf.get("id") for leaf in sched}
    pairs = []
    for pos, left in enumerate(ordered):
        for right in ordered[pos + 1:]:
            if _shares(left, right):
                pairs.append(_earlier(nodes, left, right))
    pairs.sort(key=lambda pair: (_sort_key(pair[0]), _sort_key(pair[1])))
    in_pair = set()
    for first, second in pairs:
        in_pair.add(first)
        in_pair.add(second)
    free = sorted([leaf.get("id") for leaf in sched if leaf.get("id") not in in_pair],
                  key=_sort_key)
    edges: dict = {leaf.get("id"): set() for leaf in sched}
    preds: dict = {leaf.get("id"): set() for leaf in sched}
    for leaf in sched:
        depends = leaf.get("depends")
        if not isinstance(depends, list):
            continue
        for dep in depends:
            if isinstance(dep, str) and dep in edges:
                edges[dep].add(leaf.get("id"))
                preds[leaf.get("id")].add(dep)
    for first, second in pairs:
        if first in edges and second in edges and first != second:
            if second not in edges[first] and first not in preds[second]:
                edges[first].add(second)
                preds[second].add(first)
    level: dict = {}
    left = set(sched_ids)
    while left:
        ready = sorted([lid for lid in left if not (preds[lid] & left)],
                       key=_sort_key)
        if not ready:
            _refuse("cycle")
        for lid in ready:
            deep = -1
            for pred in preds[lid]:
                if pred in level and level[pred] > deep:
                    deep = level[pred]
            level[lid] = deep + 1
        left -= set(ready)
    by_rank: dict = {}
    for lid, rank in level.items():
        by_rank.setdefault(rank, []).append(lid)
    waves = [sorted(by_rank[rank], key=_sort_key) for rank in sorted(by_rank)]
    return {"waves": waves, "pairs": pairs, "free": free, "blocked": blocked}


def forecast(tree):
    """{leaf id: [other leaf ids]} for every ordered leaf: the other
    ordered leaves it shares a claim with, so the panel can say the
    clash in one line. An empty tree is refused with the notree word."""
    nodes = _parse(tree)
    leaves = _leaves(nodes)
    ordered = [leaf for leaf in leaves if leaf.get("state") in ORDERED]
    out = {}
    for leaf in ordered:
        hits = sorted([other.get("id") for other in ordered
                       if other.get("id") != leaf.get("id") and _shares(leaf, other)],
                      key=_sort_key)
        out[leaf.get("id")] = hits
    return out


def queue_order(plan):
    """The flat list of leaf ids in the order they enter the queue,
    wave by wave."""
    return [lid for wave in plan.get("waves", []) for lid in wave]
