"""Muse try 7, step 17: drawing the queue from the vetted leaves.

Only vetted leaves of the current module are queued, in the forecast
order, and the row carries the node id. The plan lane plans from the
node: the node area limits the plan files, and the node checks are the
plan checks. A plan that names a file outside the node area is refused
before the panel sees it, and so is a plan that drops a node check.

Pure code: records in, records out. No helper runs and nothing is
written. Every root, module name, claim, check and id comes in as an
argument, so no path of any one project is named here. Standard library
and the sibling record modules only.
"""

from __future__ import annotations

import re

from umwayi import goaltree

MAX_TEXT = 200
DEFAULT_LIMIT = 5
HELD_DEPENDS = "depends"
HELD_SHARED = "same_files"  # G-0696b (S1-02): a leaf waits for open work that names the same file
DROPPED_LINE = "refused: the plan drops a check of the node."
OUTSIDE_PREFIX = "refused: the plan names a file outside the area of the node: "

_ID_RE = re.compile(r"[1-9][0-9]*(?:\.[1-9][0-9]*)*")
_TAIL_RE = re.compile(r"\[node ([1-9][0-9]*(?:\.[1-9][0-9]*)*)\]\s*$")


def _module_mark(module) -> str:
    """How a drawn row title marks its module: the first word of the module name and a colon.

    The same rule the plan lane and the main goal guide use: kept here, not imported from another lane,
    so this module stays pure and starts no helper. The plan lane takes a row only when its title starts
    with this mark or the whole module name sits in its title or recommendation.
    """
    return "%s:" % str(module).split()[0]


def _sort_key(node_id):
    return tuple(int(part) for part in node_id.split("."))


def _leaves_by_id(tree):
    return {node["id"]: node for node in goaltree.leaves(tree)}


def _flat_ids(order):
    """The leaf ids of a goalorder result in forecast order.

    A plan order dict reads wave by wave; a forecast dict reads in id
    number order; a plain list reads as given. Anything else reads as
    no order.
    """
    if isinstance(order, (list, tuple)):
        return [lid for lid in order if isinstance(lid, str) and _ID_RE.fullmatch(lid)]
    if not isinstance(order, dict):
        return []
    waves = order.get("waves")
    if isinstance(waves, list) and waves:
        flat = []
        for wave in waves:
            if isinstance(wave, (list, tuple)):
                flat.extend(lid for lid in wave if isinstance(lid, str) and _ID_RE.fullmatch(lid))
        return flat
    return sorted(
        (lid for lid in order if isinstance(lid, str) and _ID_RE.fullmatch(lid)),
        key=_sort_key,
    )


def _queued_set(queued_ids):
    """The node ids already queued, as a set of strings."""
    found = set()
    for entry in queued_ids or ():
        if isinstance(entry, str) and _ID_RE.fullmatch(entry):
            found.add(entry)
        elif isinstance(entry, dict):
            node = entry.get("node")
            if isinstance(node, str) and _ID_RE.fullmatch(node):
                found.add(node)
    return found


def _one_line(value, fallback):
    """One printable line without the queue separator, cut to MAX_TEXT."""
    if not isinstance(value, str) or not value.strip():
        value = fallback
    if not isinstance(value, str) or not value.strip():
        value = "goal work"
    text = " ".join(value.replace("|", " ").split())
    if not text:
        text = "goal work"
    return text[:MAX_TEXT]


def shares_files(area_a, area_b) -> bool:
    """G-0696b (e2e35 S1-02: five goals changed one source file, four changed one doc): True when two leaf areas name the same file. The
    areas are what a leaf may change, so a shared file claim is a file that two goals would change. A file claim of one that sits inside a
    folder claim of the other counts too. Two folder claims never count (a module's own folder is shared by design; the files are what
    collide, as the plan files are for `goalfiles.plan_overlap`)."""
    a = [c for c in (area_a or ()) if isinstance(c, str) and c and not c.endswith("/")]
    b = [c for c in (area_b or ()) if isinstance(c, str) and c and not c.endswith("/")]
    if set(a) & set(b):
        return True
    return any(goaltree.inside(c, area_b or ()) for c in a) or any(goaltree.inside(c, area_a or ()) for c in b)


def draw(tree, module, order, queued_ids=(), limit=DEFAULT_LIMIT, hold_shared=False):
    """The next queue rows of the current module.

    Returns (rows, held). Rows holds at most `limit` dicts
    {"id", "title", "text", "node"} for vetted leaves of the module
    named by `module`, in the forecast order of `order`, skipping the
    ids of `queued_ids`. Every title starts with the module mark (the
    first word of the module name and a colon), so the plan lane takes
    it; a title that already starts with the mark is kept. Held maps
    every other vetted leaf in that order whose depends are not all
    done to the reason word "depends".

    A tree of another module draws no row: the whole tree is that
    module work, so a module mismatch draws nothing. The input tree
    never changes.
    """
    if not isinstance(module, str) or not str(module).split():
        return [], {}
    mark = _module_mark(module)
    try:
        by_id = _leaves_by_id(tree)
    except Exception:
        return [], {}
    if not isinstance(tree, dict) or tree.get("module") != module:
        return [], {}
    try:
        states = {node["id"]: node.get("state") for node in tree.get("nodes", ())}
    except AttributeError:
        return [], {}
    try:
        size = int(limit)
    except (TypeError, ValueError):
        size = 0
    queued = _queued_set(queued_ids)
    rows, held = [], {}
    # G-0696b (S1-02): with `hold_shared`, a leaf whose area names a file that open work (a leaf queued or building, or a row drawn in this
    # pass) also names is held. It is drawn when that work is done, as a build system builds a target after the one that writes the same
    # file. The loop did this wait at the start of each goal; now no goal is made to wait for a whole slice. Grouping the two leaves into
    # one goal of two tasks needs a row that carries two nodes, which the plan lane and `treesync` do not read (docs/research-g0696b.md).
    busy = []
    if hold_shared:
        busy = [leaf.get("area") for leaf in by_id.values() if leaf.get("state") in ("queued", "building")]
        busy += [leaf.get("area") for lid, leaf in by_id.items() if lid in queued and leaf.get("state") == "vetted"]
    for lid in _flat_ids(order):
        node = by_id.get(lid)
        if node is None or node.get("state") != "vetted" or lid in queued:
            continue
        depends = node.get("depends")
        if not isinstance(depends, list):
            depends = []
        if any(states.get(dep) != "done" for dep in depends):
            held[lid] = HELD_DEPENDS
            continue
        if hold_shared and any(shares_files(node.get("area"), other) for other in busy):
            held[lid] = HELD_SHARED
            continue
        if len(rows) < size:
            if hold_shared:
                busy.append(node.get("area"))
            title = _one_line(node.get("title"), lid)
            if not title.lower().startswith(mark.lower()):
                title = _one_line("%s %s" % (mark, title), mark)
            rows.append({
                "id": lid,
                "title": title,
                "text": _one_line(node.get("aim"), node.get("title")),
                "node": lid,
            })
    return rows, held


def queue_line(row):
    """The queue text of a drawn row: its text with a machine tail.

    The tail carries the node id as `[node NODE-ID]`, so the plan lane
    reads back which node the row was drawn from. The text stays one
    printable line with no queue separator, so the queue stores it.
    """
    if not isinstance(row, dict):
        raise ValueError("a drawn row is a dict")
    node = row.get("node")
    if not isinstance(node, str) or not _ID_RE.fullmatch(node):
        raise ValueError("a drawn row carries a node id")
    text = _one_line(row.get("text"), row.get("title"))
    return "%s [node %s]" % (text, node)


def node_of(text):
    """The node id the tail of a queue text carries, or None.

    None when the text is not a string or carries no tail: an older
    row drawn by hand simply has no node.
    """
    if not isinstance(text, str):
        return None
    hit = _TAIL_RE.search(text)
    return hit.group(1) if hit else None


def plan_limits(tree, node_id):
    """The plan limits of one node: {"area", "checks"} as plain lists.

    Copies, so the caller changing them never changes the tree. An
    unknown id raises ValueError.
    """
    try:
        node = goaltree.node(tree, node_id)
    except Exception as error:
        raise ValueError("unknown node: %r" % (node_id,)) from error
    if node is None:
        raise ValueError("unknown node: %r" % (node_id,))
    area = node.get("area")
    checks = node.get("checks")
    return {
        "area": list(area) if isinstance(area, list) else [],
        "checks": list(checks) if isinstance(checks, list) else [],
    }


def refuse_plan(plan_files, plan_checks, limits):
    """None, or the fixed refusal line of a plan outside the limits.

    The first file that sits outside every area path is refused with
    the fixed line that names it; a file is inside when it is under
    one of the area paths, the same rule the code map slices match
    areas with. A plan whose checks drop a node check is refused with
    the second fixed line. A plan inside the area with every node
    check kept passes with None.
    """
    area = []
    wanted = []
    if isinstance(limits, dict):
        if isinstance(limits.get("area"), list):
            area = limits["area"]
        if isinstance(limits.get("checks"), list):
            wanted = limits["checks"]
    files = list(plan_files) if isinstance(plan_files, (list, tuple)) else []
    for entry in files:
        if not goaltree.inside(entry, area):
            return "%s%s" % (OUTSIDE_PREFIX, entry)
    kept = list(plan_checks) if isinstance(plan_checks, (list, tuple)) else []
    for check in wanted:
        if check not in kept:
            return DROPPED_LINE
    return None
