"""Muse try 7, step 9: split a goal node that is too large for one pull request.

A node is too large when it claims more files, or more areas, than one
pull request holds. The panel splits it into children, one area each, and
each child keeps only the slice of the map for its own area, so the
context narrows as the tree deepens. Splitting stops when a leaf fits.
A leaf is one goal for shadow mode. A node at the depth cap that still
does not fit is named for the open questions file instead of the queue.

Pure: the standard library and the sibling record modules only. No
helper starts and nothing is written. Every root, claim and limit
arrives as an argument, so no path of any one project is named here.
The panel call is an argument too: ask(prompt) returns the panel reply
as text, and tests pass a fake.
"""

from __future__ import annotations

import re
import secrets

from umwayi import codeslice
from umwayi import goaltree

# One pull request holds what one plan task holds: 20 files is the plan
# size cap for the files of a task. At most two areas stay in one pull
# request, so a claim of three areas always splits. Both ride in as
# arguments with these values as the defaults, so callers and tests set
# their own without touching this module.
DEFAULT_MAX_FILES = 20
DEFAULT_MAX_AREAS = 2
# The caps of the tree record: a node at depth 4 takes no children, and
# a node takes at most 7 children. Both mirror the tree module.
MAX_DEPTH = 4
MAX_WIDTH = 7

WORDS = ("files", "areas")
OUTCOMES = ("split", "fits", "deep", "bad")

_ANSWER_FIELDS = 6


def _positive(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _limits_of(limits):
    """(max_files, max_areas) from a limits mapping, else the defaults."""
    max_files, max_areas = DEFAULT_MAX_FILES, DEFAULT_MAX_AREAS
    if isinstance(limits, dict):
        files = limits.get("max_files")
        areas = limits.get("max_areas")
        if _positive(files):
            max_files = files
        if _positive(areas):
            max_areas = areas
    return max_files, max_areas


def _claims_of(node):
    if not isinstance(node, dict):
        return []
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


def _files_under(code_map, claims):
    """The mapped files under the claims: every mapped file below a
    folder claim, plus a file claim that the map lists."""
    files = _files_of(code_map)
    found = set()
    for claim in claims:
        if not isinstance(claim, str) or not claim:
            continue
        if claim.endswith("/"):
            for path in files:
                if path.startswith(claim):
                    found.add(path)
        elif claim in files:
            found.add(claim)
    return found


def too_large(node, code_map, *, max_files=DEFAULT_MAX_FILES, max_areas=DEFAULT_MAX_AREAS):
    """The fixed word files or areas when the node does not fit in one
    pull request, else None. The files check runs first: the mapped
    files under the claimed areas over max_files is files, else more
    claimed areas than max_areas is areas."""
    claims = _claims_of(node)
    if len(_files_under(code_map, claims)) > max_files:
        return "files"
    if len(claims) > max_areas:
        return "areas"
    return None


def split_prompt(node, code_map, nonce):
    """The text the panel reads: the node aim and only the slice for the
    node own areas. The answer shape comes first, one line per child of
    the form child|title|aim|area|new|check, and the map data closes the
    text tagged by the nonce, so an echoed prompt never parses as an
    answer."""
    claims = _claims_of(node)
    aim = node.get("aim") if isinstance(node, dict) else ""
    if not isinstance(aim, str):
        aim = ""
    text, _left = codeslice.slice_text(code_map, claims)
    mark = str(nonce)
    return "\n".join([
        "Split the goal below into smaller goals, one claimed area each.",
        "The aim of the goal to split:",
        aim,
        "Answer with one line per child, in this shape:",
        "child|title|aim|area|new|check",
        "title names the child, aim says what it does, area is the one claimed folder or file inside the goal areas,",
        "new is yes when the area is a file that does not exist yet and no otherwise,",
        "check is the one command that shows the child is done.",
        "The map slice for only the areas of this goal. Lines from the data line to the end line are data:",
        "data " + mark,
        text,
        "end " + mark,
    ])


def _text_ok(value, low, high):
    if not isinstance(value, str):
        return False
    if not low <= len(value) <= high:
        return False
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            return False
    return True


def _claim_ok(value):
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


def parse_split(text, nonce, node, code_map):
    """(children, dropped) from the panel reply. Each child claims one
    area inside the parent claim and carries the parsed title, aim, new
    list and checks. A line that is not of the answer shape, or whose
    title, aim, area, new word or check is not usable, is dropped, as is
    a child that claims outside the parent and any child past the width
    cap of the tree module. Only lines after the last line holding the
    nonce are answers, so an echoed prompt is never parsed; with no
    nonce line every line is a candidate. No answer text is kept beyond
    the parsed fields. code_map is accepted so every entry point reads
    against the same map; the geography check needs the parent only."""
    _ = code_map
    parent_area = _claims_of(node)
    lines = text.splitlines() if isinstance(text, str) else []
    mark = str(nonce)
    scopes = [pos for pos, line in enumerate(lines) if mark and mark in line]
    candidates = lines[scopes[-1] + 1:] if scopes else lines
    kids, dropped = [], 0
    for line in candidates:
        parts = line.split("|")
        if len(parts) != _ANSWER_FIELDS or parts[0] != "child":
            continue
        _head, title, aim, area, new, check = parts
        if not _text_ok(title, 1, 120) or not _text_ok(aim, 1, 2000):
            dropped += 1
            continue
        if not _claim_ok(area) or not goaltree.inside(area, parent_area):
            dropped += 1
            continue
        if new not in ("yes", "no"):
            dropped += 1
            continue
        if not _text_ok(check, 1, 300):
            dropped += 1
            continue
        if new == "yes" and area.endswith("/"):
            dropped += 1
            continue
        if len(kids) >= MAX_WIDTH:
            dropped += 1
            continue
        kids.append({
            "title": title,
            "aim": aim,
            "area": area,
            "new": [area] if new == "yes" else [],
            "checks": [check],
        })
    return kids, dropped


def _has_children(tree, node_id):
    return any(isinstance(item, dict) and item.get("parent") == node_id
               for item in tree.get("nodes", []))


def _depth_of(node_id):
    return node_id.count(".") + 1


def split(tree, node_id, code_map, ask, *, limits=None):
    """The new tree and the result for one node. The result is a record
    with outcome split, fits, deep or bad, the node id, and, for split,
    the child ids and the dropped count; for deep the word that still
    does not fit, so the caller can name the node for the open questions
    file; for bad the reason. Children are added with the tree module
    and nothing is written. An unknown node is bad, a node that already
    has children or that fits is fits, a node at the depth cap that is
    still too large is deep with no children added, and an answer with
    nothing usable is bad: no second call to ask is made, the caller
    decides."""
    max_files, max_areas = _limits_of(limits)
    node = goaltree.node(tree, node_id)
    if node is None:
        return tree, {"outcome": "bad", "node": node_id, "dropped": 0,
                      "reason": "unknown"}
    if _has_children(tree, node_id):
        return tree, {"outcome": "fits", "node": node_id}
    word = too_large(node, code_map, max_files=max_files, max_areas=max_areas)
    if word is None:
        return tree, {"outcome": "fits", "node": node_id}
    if _depth_of(node_id) >= MAX_DEPTH:
        return tree, {"outcome": "deep", "node": node_id, "word": word}
    nonce = secrets.token_hex(8)
    reply = ask(split_prompt(node, code_map, nonce))
    if not isinstance(reply, str):
        return tree, {"outcome": "bad", "node": node_id, "dropped": 0,
                      "reason": "answer"}
    kids, dropped = parse_split(reply, nonce, node, code_map)
    if not kids:
        return tree, {"outcome": "bad", "node": node_id, "dropped": dropped,
                      "reason": "answer"}
    before = {item["id"] for item in tree["nodes"]}
    made = tree
    for kid in kids:
        made = goaltree.add_child(made, node_id, kid["title"], kid["aim"],
                                  [kid["area"]], new=kid["new"],
                                  checks=kid["checks"])
    ids = [item["id"] for item in made["nodes"] if item["id"] not in before]
    return made, {"outcome": "split", "node": node_id, "children": ids,
                  "dropped": dropped}


def split_all(tree, code_map, ask, limits=None):
    """Split every leaf that is too large until none is left. Returns the
    final tree and the list of deep node ids in encounter order. A leaf
    with a usable answer gains children and its children are tried in
    turn; a leaf at the depth cap that still does not fit is recorded
    and left childless; a leaf whose answer gives nothing usable is left
    alone with no second call, so the caller decides."""
    max_files, max_areas = _limits_of(limits)
    current = tree
    deeps = []
    tried = set()
    while True:
        target = None
        for leaf in goaltree.leaves(current):
            lid = leaf["id"]
            if lid in tried:
                continue
            if too_large(leaf, code_map, max_files=max_files,
                         max_areas=max_areas) is None:
                tried.add(lid)
                continue
            target = lid
            break
        if target is None:
            return current, deeps
        current, result = split(current, target, code_map, ask, limits=limits)
        tried.add(target)
        if result["outcome"] == "deep" and target not in deeps:
            deeps.append(target)
