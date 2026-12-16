"""Muse try 7, step 11: the deterministic vet of a leaf.

vet_leaf checks one leaf of a goal tree against the code map of the same
project and returns every finding in table order, or an empty list when the
leaf passes. A finding is a (word, detail) pair. The word is one fixed word
from the table below. The detail is a short tuple of facts for the owner
(paths, ids), never mixed into the fixed line. Two words are flags, not
refusals: ask and guarded. refusals keeps the refusing findings and flags
keeps the flags. overlap says whether two claims meet, built on the inside
check of the goal tree record. vet_tree vets every leaf in draft or back.
Pure code: no helper runs and nothing is written. Every root, claim, guard
and limit comes in as an argument or from the project records given, so no
path of any one project is named here.

The table, in order:

notleaf: the node has children, or is not in the tree.
missing: a claimed file is not in the code map and is not listed in the
  leaf new list, or a file in new is in the map.
owner: a claimed file has the map mark no. A claimed folder is fine even
  when some files under it are no; the finding is only for a file claim,
  and for a folder claim whose every file is no. A file in new is not in
  the map yet, so it takes the mark of its place: the nearest folder above
  it that holds at least one mapped file at any depth; when every file
  under that folder is no the new file is owner, else it has no mark.
ask: a claimed file has the map mark ask. A flag, not a refusal.
guarded: a claimed file is a key of guards. A flag, not a refusal; the
  detail carries the guard tests so the caller attaches them as checks.
twice: another leaf claims the same file, or a folder that holds it, or a
  file under this leaf folder, and neither depends on the other, directly
  or through a chain.
open: a claim overlaps a claim in open_claims, the open goals.
recent: a claim overlaps a claim in recent_claims, the lately merged goals.
nocheck: the leaf has no check, or no check is a command that could run.
A leaf with at least one runnable check passes; its other checks
(sentences) stay as they are as the acceptance checks of the leaf.
big: the claimed files are over a limit the caller gives, or the leaf own
  text is. A limit key that is absent is not checked.

A claim listed in own is the leaf own by right: it is never owner and never
missing, whether it stands in area or in new. Some projects give every
task files of its own inside a protected folder, and the caller expresses
that with own; this module knows no such folder itself.
"""

from __future__ import annotations

import shutil

from umwayi import goaltree

WORDS = ("notleaf", "missing", "owner", "ask", "guarded", "twice",
         "open", "recent", "nocheck", "big", "never")

FLAGS = ("ask", "guarded")

LINES = {
    "notleaf": "refused: the node is not a leaf of the tree.",
    "missing": "refused: a claimed file is not in the code map.",
    "owner": "refused: a claimed file needs the owner.",
    "ask": "flag: a claimed file asks first.",
    "guarded": "flag: a claimed file has guard tests to attach.",
    "twice": "refused: another leaf claims the same file.",
    "open": "refused: a claim overlaps an open goal.",
    "recent": "refused: a claim overlaps a recently merged goal.",
    "nocheck": "refused: the leaf has no runnable check.",
    "big": "refused: the leaf is over its size limit.",
    "never": "refused: the leaf touches a never touch path.",
}


def fixed_line(word):
    """The one fixed sentence of a word."""
    return LINES[word]


def refusals(findings):
    """The findings that refuse, every word except ask and guarded."""
    return [finding for finding in findings if finding[0] not in FLAGS]


def flags(findings):
    """The findings that are flags, ask and guarded only."""
    return [finding for finding in findings if finding[0] in FLAGS]


def overlap(claim_a, claim_b):
    """True when two claims meet: the same file, a file under a folder, or
    a folder under a folder. Built on the inside check of the goal tree."""
    return goaltree.inside(claim_a, [claim_b]) or goaltree.inside(claim_b, [claim_a])


def _is_folder(claim):
    return isinstance(claim, str) and claim.endswith("/")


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


def _claims_of(node):
    area = node.get("area")
    if not isinstance(area, list):
        return []
    return [claim for claim in area if isinstance(claim, str) and claim]


def _place_folders(path):
    """The folders above a new file, nearest first, ending with the root.

    The root is the empty prefix: every mapped file stands under it."""
    parts = path.split("/")[:-1]
    folders = ["/".join(parts[:i]) + "/" for i in range(len(parts), 0, -1)]
    folders.append("")
    return folders


def _new_of(node):
    new = node.get("new")
    if not isinstance(new, list):
        return []
    return [claim for claim in new if isinstance(claim, str) and claim]


def _depends_on(tree, start, wanted):
    """True when start depends on wanted, directly or through a chain."""
    edges = {}
    nodes = tree.get("nodes") if isinstance(tree, dict) else None
    if not isinstance(nodes, list):
        return False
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


def _goal_hits(claims, goals):
    """The goal ids of goals with a claim that overlaps a leaf claim."""
    hit = []
    for entry in goals or ():
        goal_id, goal_claims = entry
        if not isinstance(goal_claims, (list, tuple)):
            continue
        for mine in claims:
            for theirs in goal_claims:
                if isinstance(theirs, str) and overlap(mine, theirs):
                    if goal_id not in hit:
                        hit.append(goal_id)
                    break
            else:
                continue
            break
    return hit


def vet_leaf(tree, node_id, code_map, *, open_claims=(), recent_claims=(),
             guards=None, limits=None, which=None, own=(), never=()):
    """Every finding for one leaf, in table order. Empty when it passes."""
    leaves = goaltree.leaves(tree)
    node = goaltree.node(tree, node_id)
    if node is None or all(leaf["id"] != node_id for leaf in leaves):
        return [("notleaf", (node_id,))]
    claims = _claims_of(node)
    new = _new_of(node)
    own_set = set(c for c in (own or ()) if isinstance(c, str))
    files = _files_of(code_map)
    findings = []

    absent = sorted({c for c in claims
                     if not _is_folder(c) and c not in files
                     and c not in new and c not in own_set})
    present = sorted({c for c in new if c in files and c not in own_set})
    if absent or present:
        findings.append(("missing", tuple(sorted(set(absent) | set(present)))))

    bad_owner = []
    for claim in claims:
        if claim in own_set:
            continue
        if _is_folder(claim):
            under = sorted(p for p in files if p.startswith(claim))
            if under and all(files[p].get("rules") == "no" for p in under):
                bad_owner.append(claim)
        elif claim in files and files[claim].get("rules") == "no":
            bad_owner.append(claim)
    for path in new:
        if path in own_set or _is_folder(path) or path in files:
            continue
        for folder in _place_folders(path):
            under = [p for p in files if p.startswith(folder)]
            if not under:
                continue
            if all(files[p].get("rules") == "no" for p in under):
                bad_owner.append(path)
            break
    if bad_owner:
        findings.append(("owner", tuple(sorted(set(bad_owner)))))

    bad_ask = sorted({c for c in claims
                      if not _is_folder(c) and c in files
                      and files[c].get("rules") == "ask"})
    if bad_ask:
        findings.append(("ask", tuple(bad_ask)))

    if isinstance(guards, dict):
        bad_guarded = []
        for claim in claims:
            if _is_folder(claim) or claim not in guards:
                continue
            tests = guards[claim]
            if isinstance(tests, (list, tuple)):
                kept = tuple(t for t in tests if isinstance(t, str))
            elif isinstance(tests, str):
                kept = (tests,)
            else:
                kept = ()
            bad_guarded.append((claim, kept))
        if bad_guarded:
            findings.append(("guarded", tuple(sorted(bad_guarded))))

    bad_twice = []
    for other in leaves:
        if other["id"] == node_id:
            continue
        if _depends_on(tree, node_id, other["id"]):
            continue
        if _depends_on(tree, other["id"], node_id):
            continue
        for mine in claims:
            for theirs in _claims_of(other):
                if overlap(mine, theirs):
                    if other["id"] not in bad_twice:
                        bad_twice.append(other["id"])
                    break
            else:
                continue
            break
    if bad_twice:
        findings.append(("twice", tuple(sorted(bad_twice))))

    hit_open = _goal_hits(claims, open_claims)
    if hit_open:
        findings.append(("open", tuple(hit_open)))
    hit_recent = _goal_hits(claims, recent_claims)
    if hit_recent:
        findings.append(("recent", tuple(hit_recent)))

    checks = node.get("checks")
    if not isinstance(checks, list):
        checks = []
    if not checks:
        findings.append(("nocheck", ()))
    else:
        finder = shutil.which if which is None else which
        runnable = 0
        sentences = 0
        for line in checks:
            words = line.split() if isinstance(line, str) else []
            first = words[0] if words else None
            if first is not None and (finder(first) is not None
                                      or first in files):
                runnable += 1
            else:
                sentences += 1
        if runnable == 0:
            findings.append(("nocheck", (sentences,)))

    wanted = limits if isinstance(limits, dict) else {}
    parts = []
    claimed = set()
    for claim in claims:
        if _is_folder(claim):
            claimed.update(p for p in files if p.startswith(claim))
        elif claim in files:
            claimed.add(claim)
    if "context_bytes" in wanted:
        total = sum(files[p].get("bytes", 0) for p in claimed
                    if isinstance(files[p].get("bytes"), int)
                    and not isinstance(files[p].get("bytes"), bool))
        if total > wanted["context_bytes"]:
            parts.append("context_bytes")
    if "files" in wanted:
        if len(claimed) > wanted["files"]:
            parts.append("files")
    if "plan_bytes" in wanted:
        text = [node.get("title"), node.get("aim")]
        text.extend(checks)
        total = sum(len(s.encode("utf-8")) for s in text if isinstance(s, str))
        if total > wanted["plan_bytes"]:
            parts.append("plan_bytes")
    if parts:
        findings.append(("big", tuple(parts)))

    try:
        from umwayi import goalbrief as _gb
        bad_never = _gb.offending(claims, new, never)
    except Exception:
        bad_never = ()
        for claim in list(claims) + list(new):
            for prefix in never or ():
                if not isinstance(prefix, str) or not prefix:
                    continue
                if prefix.endswith("/"):
                    hit = isinstance(claim, str) and claim.startswith(prefix)
                else:
                    hit = claim == prefix or (isinstance(claim, str) and claim.startswith(prefix + "/"))
                if hit:
                    bad_never = tuple(sorted(set(list(bad_never) + [claim])))
                    break
    if bad_never:
        findings.append(("never", tuple(bad_never)))

    order = {word: rank for rank, word in enumerate(WORDS)}
    findings.sort(key=lambda finding: order[finding[0]])
    return findings


def vet_tree(tree, code_map, **same):
    """{leaf id: findings} for every leaf in draft or back."""
    out = {}
    for leaf in goaltree.leaves(tree):
        if leaf.get("state") in ("draft", "back"):
            out[leaf["id"]] = vet_leaf(tree, leaf["id"], code_map, **same)
    return out
