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
A check is runnable only when its first word is a program on PATH or a
file of the project, the line splits with shlex, and it does not read
as prose. It reads as prose when every later word is plain (letters
and apostrophes only) and there are at least 2 later words. A line
that equals or starts with the project test command or a project tools
entry is a command anyway, as is a language runner with a second word
outside a small stop list. A leaf with only prose checks is refused
nocheck with the count; when a prose check starts with a program name
the detail adds reads as a sentence.
big: the claimed files are over a limit the caller gives, or the leaf own
  text is. A limit key that is absent is not checked.

A claim listed in own is the leaf own by right: it is never owner and never
missing, whether it stands in area or in new. Some projects give every
task files of its own inside a protected folder, and the caller expresses
that with own; this module knows no such folder itself.
"""

from __future__ import annotations

import shlex
import shutil

from umwayi import anyproject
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

RUNNERS = frozenset((
    "python3", "python", "node", "npm", "npx", "pnpm", "yarn", "go",
    "cargo", "sh", "bash", "make", "pytest", "mvn", "gradle", "dotnet",
    "ruby", "php", "swift", "deno", "bun",
))

STOP = frozenset((
    "that", "the", "a", "an", "it", "sure", "all", "each", "every",
    "this", "if", "whether", "to",
))

PROSE_PHRASE = "reads as a sentence"

BACKTICK_SPAN_MAX = 300


def split_backticked(line):
    """Split one check line that starts with a backtick span.

    When the line starts with an opening backtick, text, and the first
    closing backtick, the text inside is the command and the rest of the
    line, trimmed, is a sentence check. One reply line becomes two check
    lines: the command first, then the sentence, both without backticks.
    A line with only a backticked command gives one check line.

    A line with no leading backtick is unchanged. An unmatched backtick,
    an empty span, a span holding a newline, or a span of more than 300
    characters is left as is, so the vet refuses it as before. Pure: it
    never runs anything. Callers vet the extracted command with the
    stricter prose rule, so a backticked prose span stays refused.
    """
    if not isinstance(line, str):
        return [line]
    if not line.startswith("`"):
        return [line]
    end = line.find("`", 1)
    if end == -1:
        return [line]
    inside = line[1:end]
    if not inside.strip():
        return [line]
    if "\n" in inside or "\r" in inside:
        return [line]
    if len(inside) > BACKTICK_SPAN_MAX:
        return [line]
    command = " ".join(inside.split())
    if not command:
        return [line]
    rest = line[end + 1:].strip()
    if not rest:
        return [command]
    sentence = " ".join(rest.split())
    if not sentence:
        return [command]
    return [command, sentence]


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


def _is_plain_word(word):
    """True when the word holds letters and inner apostrophes only."""
    if not isinstance(word, str) or not word:
        return False
    if '"' in word or "`" in word:
        return False
    if word.startswith("'") or word.endswith("'"):
        return False
    letters = 0
    for ch in word:
        if ch == "'":
            continue
        if "a" <= ch <= "z" or "A" <= ch <= "Z":
            letters += 1
            continue
        return False
    return letters > 0


def _reads_as_prose(words):
    """True when the later words are plain words only, at least 2."""
    if not isinstance(words, list) or len(words) < 3:
        return False
    for word in words[1:]:
        if not _is_plain_word(word):
            return False
    return True


def _is_runner_save(first, second):
    """True when a runner has a second word outside the stop list."""
    if first not in RUNNERS:
        return False
    if not isinstance(second, str) or not second:
        return False
    return second.lower() not in STOP


def _norm_line(value):
    """One space between words, no ends. Empty for a non string."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def _starts_with_cmd(line, cmd):
    """True when the line equals the command or starts with it and a space."""
    if not line or not cmd:
        return False
    if line == cmd:
        return True
    if len(line) > len(cmd) and line.startswith(cmd):
        return line[len(cmd)].isspace()
    return False


def _tools_list(tools):
    """The command strings found in a tools value, in stable order."""
    if tools is None:
        return []
    if isinstance(tools, str):
        found = [tools] if tools.strip() else []
        return [_norm_line(c) for c in found if _norm_line(c)]
    if isinstance(tools, dict):
        out = []
        for key in sorted(k for k in tools if isinstance(k, str)):
            norm = _norm_line(key)
            if norm and norm not in out:
                out.append(norm)
        for key in sorted(tools, key=repr):
            try:
                value = tools[key]
            except Exception:
                continue
            if isinstance(value, str):
                norm = _norm_line(value)
                if norm and norm not in out:
                    out.append(norm)
        return out
    if isinstance(tools, (list, tuple, set, frozenset)):
        out = []
        for item in tools:
            if isinstance(item, str):
                norm = _norm_line(item)
                if norm and norm not in out:
                    out.append(norm)
        return out
    return []


def _is_known_command(line, test_command, known_tools):
    """True when the line equals or starts with the test command or a tool."""
    norm = _norm_line(line)
    if not norm:
        return False
    cmds = []
    if isinstance(test_command, str):
        norm_cmd = _norm_line(test_command)
        if norm_cmd:
            cmds.append(norm_cmd)
    cmds.extend(known_tools or [])
    for cmd in cmds:
        if _starts_with_cmd(norm, cmd):
            return True
    return False


def _clean_check_token(raw):
    if not isinstance(raw, str):
        return ""
    token = raw.strip("`'\"()[],;:!?")
    while token.endswith(".") and len(token) > 1:
        token = token[:-1]
        if token.endswith("/"):
            token = token[:-1]
            break
    token = token.strip("`'\"()[],;:!?")
    while token.startswith("./"):
        token = token[2:]
    return token


def _is_file_like(token):
    if not token or not isinstance(token, str):
        return False
    if token.startswith("-") or token.startswith("/"):
        return False
    if token in ("./...", "...", ".", ".."):
        return False
    if len(token) > 200:
        return False
    if "/" in token:
        return True
    if "." not in token or token.startswith("."):
        return False
    parts = token.rsplit(".", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return False
    if not parts[1].isalnum() or len(parts[1]) > 5:
        return False
    for ch in parts[0]:
        if "a" <= ch <= "z" or "A" <= ch <= "Z":
            return True
    return False


def _leaf_creates(node):
    try:
        new = node.get("new")
    except Exception:
        return False
    return isinstance(new, list) and any(isinstance(p, str) and p for p in new)


def _aim_words(aim):
    if not isinstance(aim, str) or not aim:
        return set()
    out = set()
    for word in aim.split():
        clean = _clean_check_token(word)
        if clean:
            out.add(clean)
    return out


def _names_created_file(token, new_exact, new_basenames, aim_set):
    if token in new_exact or token in new_basenames:
        return True
    if token in aim_set:
        return True
    if "/" in token:
        base = token.rsplit("/", 1)[-1]
        if base and (base in new_basenames or base in aim_set):
            return True
    return False


def _check_fate(line, files, finder, test_command, known_tools):
    """(runnable, prose_with_program) for one check line. Pure."""
    words = line.split() if isinstance(line, str) else []
    first = words[0] if words else None
    if first is None:
        return (False, False)
    try:
        found = finder(first) is not None
    except Exception:
        found = False
    if not found and first not in files:
        return (False, False)
    try:
        shlex.split(line)
        parses = True
    except Exception:
        parses = False
    prose = _reads_as_prose(words)
    second = words[1] if len(words) > 1 else None
    if prose:
        if _is_known_command(line, test_command, known_tools):
            return (parses, False)
        if _is_runner_save(first, second):
            return (parses, False)
        return (False, True)
    if not parses:
        return (False, False)
    return (True, False)


def vet_leaf(tree, node_id, code_map, *, open_claims=(), recent_claims=(),
             guards=None, limits=None, which=None, own=(), never=(),
             test_command=None, tools=None):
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
        if test_command is None:
            try:
                effective_test = anyproject.DEFAULT_TEST_COMMAND
            except Exception:
                effective_test = "python3 -m unittest"
        else:
            effective_test = test_command
        try:
            known_tools = _tools_list(tools)
        except Exception:
            known_tools = []
        try:
            creates = _leaf_creates(node)
        except Exception:
            creates = False
        try:
            aim_text = node.get("aim") if isinstance(node.get("aim"), str) else ""
        except Exception:
            aim_text = ""
        try:
            aim_set = _aim_words(aim_text) if creates else set()
        except Exception:
            aim_set = set()
        try:
            new_exact = set(p for p in new if isinstance(p, str) and p) if creates else set()
            new_basenames = set(p.rsplit("/", 1)[-1] for p in new_exact if p.rsplit("/", 1)[-1])
        except Exception:
            new_exact = set()
            new_basenames = set()
        runnable = 0
        sentences = 0
        prose_program = 0
        for line in checks:
            try:
                is_run, is_prose = _check_fate(
                    line, files, finder, effective_test, known_tools)
            except Exception:
                is_run, is_prose = (False, False)
            if is_run and creates:
                try:
                    words = line.split() if isinstance(line, str) else []
                    first = words[0] if words else None
                    try:
                        is_program = finder(first) is not None if first else False
                    except Exception:
                        is_program = False
                    if is_program and len(words) > 1:
                        missing = False
                        for raw_word in words[1:]:
                            token = _clean_check_token(raw_word)
                            if not token or not _is_file_like(token):
                                continue
                            if token in files:
                                continue
                            if _names_created_file(token, new_exact, new_basenames, aim_set):
                                continue
                            missing = True
                            break
                        if missing:
                            is_run = False
                            is_prose = False
                except Exception:
                    pass
            if is_run:
                runnable += 1
            else:
                sentences += 1
                if is_prose:
                    prose_program += 1
        if runnable == 0:
            if prose_program:
                findings.append(("nocheck", (sentences, PROSE_PHRASE)))
            else:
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
