"""Muse try 7, integration A: one grow pass from a main goal to a vetted tree.

Each step of try 7 is a tested module, and several are called by nothing:
goalthere (5), goalgaps (6), goalproven (7), goalevidence (8), goalsplit
(9) and goalvote (10). This module runs one pass in order so a person
gets from a main goal to a vetted tree:

  code map (1), are we there yet (5), evidence of what went wrong (8),
  what else is needed (6), what would make it flawless (7), split what
  is too large (9), the deterministic vet (11) before any judge, one
  panel vote per surviving leaf (10), integrity checks attached (12),
  kept leaves marked vetted in forecast order (13). Then the tree is
  saved and a summary record is returned.

The panel is injected: `ask(role, prompt)` returns the panel reply as
text, so tests pass a fake and no model is called. The role is one of
there, gaps, proven, split or judge; both judges of one vote ask with
the role judge. Every ask passes a bound on asks per pass. A judge
that raises or answers unreadably counts as no answer, so the vote
drops the node and keeps no node. Nothing is queued, planned, built
or published by this module.

Idempotent: the pass is keyed the way step 8 keys one ask, on the
main goal text, the tree, the gathered evidence and the prompt
version. The same inputs ask nothing again: the stored key matches
and the pass returns at once. A pass that stops halfway still writes
the tree it holds, so the record on disk stays valid.

Pure except for the edges: the standard library and the sibling
record modules only. The project root arrives as an argument, so no
name or path of any one project is named here. Reads: the main goal
file, the code map through its builder, the tree record, one small
state file with the asked keys and the kept proven rows. Writes: the
tree record and the state file, and only those.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
from datetime import date as _date
from datetime import datetime as _datetime
from pathlib import Path

from umwayi import anyproject
from umwayi import codemap
from umwayi import codeslice
from umwayi import fsutil
from umwayi import goalevidence
from umwayi import goalgaps
from umwayi import goalintegrity
from umwayi import goalthere
from umwayi import goaltree
from umwayi import goalorder
from umwayi import goalpacket
from umwayi import goalproven
from umwayi import goalrefine
from umwayi import goalsplit
from umwayi import goalvet
from umwayi import goalvote
from umwayi import research
from umwayi import switches

MAIN_GOAL = "main-goal.md"
STATE_DIR = "." + "umwayi"
STATE_NAME = "goal-grow.json"

EVIDENCE_LIMIT = 20
DEFAULT_MAX_ASKS = 32
DEFAULT_MAX_PER_DAY = 6
MAX_CALLS_PER_DAY = 60
DEFAULT_MAX_PROVEN = 12
BACKLOG_MAX = 300
EXTRA_AREAS_MAX = 4
MAX_REPAIRS = 3
REPAIR_LINE = ("Replace each refused check with one command that runs "
               "from the project root, exits 0 on success and non-zero "
               "on failure, in this form: a program, then its arguments. "
               "A test file the goal creates may be named.")
DEFAULT_JUDGES = ("first", "second")
DEFAULT_KIND = "other"

ROLES = ("there", "gaps", "proven", "split", "judge")

_RESERVED = ("where this ends", "context", "what the panel said",
             "current module")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

_STOP_WORDS = ("same", "limit", "bound", "error", "none", "unknown")


class _Stop(BaseException):
    """The pass stops early with one fixed word.

    A BaseException so no broad ask wrapper mistakes it for an empty
    answer: register_rows and the vote caller both turn an Exception
    into a kept empty row, and a stop must reach the pass instead."""

    def __init__(self, word):
        super().__init__(word)
        self.word = word


def _today_of(now) -> str:
    """The day of this pass in YYYY-MM-DD shape, or today by the clock."""
    if isinstance(now, _datetime):
        return now.date().isoformat()
    if isinstance(now, _date):
        return now.isoformat()
    if isinstance(now, str) and _DAY.fullmatch(now):
        try:
            _date.fromisoformat(now)
        except ValueError:
            pass
        else:
            return now
    return _date.today().isoformat()


def _modules_of(text) -> list:
    """The module headings of the main goal text, in file order."""
    out = []
    for line in (text or "").splitlines():
        found = re.match(r"\s*(#{2,6})\s+(.*?)\s*$", line)
        if not found:
            continue
        name = found.group(2).strip()
        if name and name.lower() not in _RESERVED and name not in out:
            out.append(name)
    return out


_UNKNOWN_NAME_MAX = 60


def _clean_module_name(name) -> str:
    """One bounded line for the refused module name, the same rule as the main goal module reader."""
    clean = " ".join(str(name).split()).replace('"', "'")[:_UNKNOWN_NAME_MAX].strip()
    return clean or "NAME"


def _unknown_dry_line(raw) -> str:
    """The dry run line for an unknown module: it names the heading to add."""
    clean = _clean_module_name(raw)
    return ('tree grow: the main goal names no current module (unknown %s). '
            'Add a heading line "## %s" for it, with its text under it.' % (clean, clean))


def _module_of(text):
    """(module, word, raw): the current module and an empty word, or (None, word, raw).

    The word is empty when the module is found, none when the line is
    missing or empty, unknown when the name is not a module heading.
    Raw is the named line, or None when there is none.
    """
    lines = (text or "").splitlines()
    raw = None
    for pos, line in enumerate(lines):
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line,
                     re.IGNORECASE) is None:
            continue
        for later in lines[pos + 1:]:
            if re.match(r"\s*#{1,6}(\s|$)", later):
                break
            name = later.strip().strip("`\"'")
            if name:
                raw = name
                break
        break
    if not raw:
        return None, "none", None
    for name in _modules_of(text):
        if name.lower() == raw.lower():
            return name, "", raw
    return None, "unknown", raw


def _root_area_cut(code_map, cap=None) -> tuple:
    """(claims, dropped): the claims that hold every mapped file, with
    the count of root files left out.

    Every top folder claim comes first (sorted), then the root file
    claims (sorted), cut at cap (the tree area cap when None). A folder
    claim is never cut for a file: when the cap bites, the root files
    are the ones left out, and dropped counts them."""
    if cap is None:
        cap = goaltree.MAX_AREA_CLAIMS
    paths = set()
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if isinstance(areas, list):
        for entry in areas:
            if not isinstance(entry, dict):
                continue
            files = entry.get("files")
            if not isinstance(files, list):
                continue
            for found in files:
                if isinstance(found, dict) \
                        and isinstance(found.get("path"), str):
                    paths.add(found["path"])
    folders, files = set(), set()
    for path in paths:
        if not path or path.startswith("/") or "\\" in path:
            continue
        if "/" in path:
            head = path.split("/")[0]
            if head not in ("", ".", ".."):
                folders.add(head + "/")
        elif path not in (".", ".."):
            files.add(path)
    folders = sorted(folders)
    files = sorted(files)
    if len(folders) + len(files) <= cap:
        return folders + files, 0
    if len(folders) >= cap:
        return folders[:cap], len(files)
    kept = cap - len(folders)
    return folders + files[:kept], len(files) - kept


def _root_area(code_map) -> list:
    """Claims that hold every mapped file: one folder claim per top
    folder, and one file claim per file at the root. Folders first."""
    claims, _dropped = _root_area_cut(code_map)
    return claims


def refresh_root_area(tree, code_map):
    """The tree with the root area refreshed to the full claim list.

    When the root node area differs from _root_area(code_map) but every
    claim it holds sits inside the full list (an older cut list, which
    may name nested folders the current builder folds into top folder
    claims), only the root node area is replaced by the full list;
    children are untouched. When the root already matches, or holds a
    claim the map does not have, the tree is returned unchanged. The
    input never changes."""
    if not isinstance(tree, dict):
        return tree
    nodes = tree.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return tree
    full = _root_area(code_map)
    if not full:
        return tree
    for item in nodes:
        if isinstance(item, dict) and item.get("id") == "1" \
                and item.get("parent") is None:
            root = item
            break
    else:
        return tree
    area = root.get("area")
    if not isinstance(area, list) or list(area) == full:
        return tree
    if any(not isinstance(claim, str) or not goaltree.inside(claim, full)
           for claim in area):
        return tree
    made = copy.deepcopy(tree)
    for item in made["nodes"]:
        if isinstance(item, dict) and item.get("id") == "1" \
                and item.get("parent") is None:
            item["area"] = list(full)
            break
    goaltree.validate(made)
    return made


def _fix_area(area, files, names):
    """The claim to add for a proposed area, or None to drop it.

    A mapped file stays a file claim; a map area or a folder that
    holds mapped files becomes a folder claim; the root area becomes
    the list of files at the root; anything else is out.
    """
    if isinstance(area, list):
        kept = [claim for claim in area if isinstance(claim, str)
                and claim in files]
        return kept or None
    if not isinstance(area, str):
        return None
    claim = area.strip()
    if claim == ".":
        roots = sorted(path for path in files if "/" not in path)
        return roots or None
    if claim in files:
        return claim
    if claim.endswith("/"):
        if claim[:-1] in names:
            return claim
        if any(path.startswith(claim) for path in files):
            return claim
        return None
    if claim in names:
        return claim + "/"
    if any(path.startswith(claim + "/") for path in files):
        return claim + "/"
    return None


def _named_paths(text):
    """Candidate file paths named in free text, in order, deduped.

    Each blank separated token is stripped of quotes, backticks and
    sentence marks; what is left with a slash in it and no absolute
    or parent part is a candidate. Only the caller decides: a token
    counts when it is a file of the map.
    """
    out = []
    seen = set()
    for raw in (text or "").split():
        token = raw.strip("`'\"()[],;:!?")
        while token.startswith("./"):
            token = token[2:]
        token = token.rstrip(".")
        if not token or "/" not in token or token in seen:
            continue
        if token.startswith("/") or "\\" in token:
            continue
        if ".." in token.split("/"):
            continue
        seen.add(token)
        out.append(token)
    return out


def _area_of_path(path, names):
    """The longest map area holding the path, or "" when none holds it."""
    best = ""
    for name in names or ():
        if not isinstance(name, str) or not name or name == ".":
            continue
        if (path == name or path.startswith(name + "/")) \
                and len(name) > len(best):
            best = name
    return best


def _extra_blocked(extra, files):
    """True when an extra claim must not be added: it is protected, or
    every mapped file it holds needs the owner."""
    try:
        if goalpacket.is_protected(extra):
            return True
    except Exception:  # noqa: BLE001  any doubt skips the extra
        return True
    if extra.endswith("/"):
        under = [found for found in files if found.startswith(extra)]
        if not under:
            return False
        for found in under:
            entry = files[found]
            if not isinstance(entry, dict) or entry.get("rules") != "no":
                return False
        return True
    entry = files.get(extra)
    return isinstance(entry, dict) and entry.get("rules") == "no"


def _extend_claim(claim, aim, checks, new, files, nameset):
    """The claim plus the areas of the paths the aim or checks name.

    A named path that is a file of the map and sits outside the claim
    adds the map area that holds it, or the file itself when no area
    holds it. At most EXTRA_AREAS_MAX areas are added, in named order.
    An owner or protected area is skipped, and a path of the new list
    is never looked up. With no addition the claim reads back as it
    arrived: one claim stays one claim.
    """
    claims = list(claim) if isinstance(claim, list) else [claim]
    seen = set(claims)
    skip = {path for path in (new or ()) if isinstance(path, str)}
    words = [aim if isinstance(aim, str) else ""]
    words += [line for line in (checks or ()) if isinstance(line, str)]
    added = 0
    for path in _named_paths(" ".join(words)):
        if added >= EXTRA_AREAS_MAX:
            break
        if path in skip or path not in files:
            continue
        if goaltree.inside(path, claims):
            continue
        area = _area_of_path(path, nameset)
        extra = area + "/" if area else path
        if extra in seen:
            continue
        try:
            blocked = _extra_blocked(extra, files)
        except Exception:  # noqa: BLE001  any doubt skips the extra
            continue
        if blocked:
            continue
        claims.append(extra)
        seen.add(extra)
        added += 1
    if len(claims) == 1 and not isinstance(claim, list):
        return claims[0]
    return claims


def _fixed_goals(goals, files, nameset):
    """(fixed, lost): the proposals with claims fixed to the map.

    A fixed proposal holds its title, aim, one claim or the root
    files, and its checks. A fixed claim then gains the areas of the
    paths the aim or checks name that sit outside it: at most the
    extra cap, never an owner or protected area, and never a path of
    the proposal new list. When the new list is unreadable (not a list
    of strings) the extension is skipped for that node. Lost counts
    the proposals with no claim
    on the map, which the over capacity line then covers.
    """
    fixed, lost = [], 0
    for goal in goals or ():
        if not isinstance(goal, dict):
            lost += 1
            continue
        claim = _fix_area(goal.get("area"), files, nameset)
        if claim is None:
            lost += 1
            continue
        if not isinstance(goal.get("title"), str) \
                or not isinstance(goal.get("aim"), str):
            lost += 1
            continue
        raw_new = goal.get("new")
        if raw_new is None:
            new = []
        elif not isinstance(raw_new, list) or not all(isinstance(p, str) for p in raw_new):
            area = claim
            fixed.append({"title": goal["title"], "aim": goal["aim"],
                          "area": area,
                          "checks": list(goal.get("checks") or [])})
            continue
        else:
            new = list(raw_new)
        area = _extend_claim(claim, goal["aim"], goal.get("checks"),
                             new, files, nameset)
        fixed.append({"title": goal["title"], "aim": goal["aim"],
                      "area": area,
                      "checks": list(goal.get("checks") or [])})
    return fixed, lost


def _areas_for_claim(area, names):
    """The map area names one fixed claim sits in."""
    if isinstance(area, list):
        return _areas_for_claim(".", names)
    if not isinstance(area, str) or not area:
        return set()
    body = area[:-1] if area.endswith("/") else area
    if body in names:
        return {body}
    if "/" not in body:
        return {"."} if "." in names else set()
    best = ""
    for name in names:
        if isinstance(name, str) and body.startswith(name + "/") \
                and len(name) > len(best):
            best = name
    return {best} if best else set()


def _proven_choice(code_map, gaps_areas, gathered, max_proven, proven_all):
    """The map areas with files the proven stage asks, in map order.

    The areas the gaps goals claim come first, then up to max_proven
    more by most evidence events, then by size in bytes, then by
    name. With proven_all every area with files is asked.
    """
    names, sizes = [], {}
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if isinstance(areas, list):
        for entry in areas:
            if not isinstance(entry, dict):
                continue
            name = entry.get("area")
            if not isinstance(name, str) or not name or name in names:
                continue
            found = entry.get("files")
            if not isinstance(found, list) or not found:
                continue
            names.append(name)
            total = 0
            for item in found:
                size = item.get("bytes") if isinstance(item, dict) else None
                if isinstance(size, int) and not isinstance(size, bool) \
                        and size > 0:
                    total += size
            sizes[name] = total
    if proven_all:
        return list(names)
    events = {}
    for record in gathered or ():
        if not isinstance(record, dict):
            continue
        area = record.get("area")
        total = record.get("total")
        if isinstance(area, str) and isinstance(total, int) \
                and not isinstance(total, bool):
            events[area] = total
    head = [name for name in names if name in gaps_areas]
    rest = [name for name in names if name not in gaps_areas]
    rest.sort(key=lambda name: (-events.get(name, 0),
                               -sizes.get(name, 0), name))
    return head + rest[:max_proven]


def _id_key(node_id):
    """The tree order key of one node id, dotted numbers first."""
    try:
        return (0, tuple(int(part) for part in str(node_id).split(".")))
    except (ValueError, AttributeError):
        return (1, str(node_id))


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
            edges[item.get("id")] = [dep for dep in depends
                                     if isinstance(dep, str)]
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


def _chain_twice(tree, code_map, never):
    """Chain twice leaves with depends in id order, unless it cycles.

    Two leaves that claim the same file with neither depending on the
    other fail the vet; the later then depends on the earlier, in id
    order, so the vet passes. A pair that would close a cycle is left
    alone: the vet still refuses both, and the pass reports them.
    """
    try:
        findings = goalvet.vet_tree(tree, code_map, never=never)
    except Exception:
        return tree
    pairs = set()
    for leaf_id, found in findings.items():
        for word, detail in found:
            if word != "twice":
                continue
            for other in detail or ():
                if isinstance(other, str) and other != leaf_id:
                    first, second = sorted([leaf_id, other], key=_id_key)
                    pairs.add((first, second))
    made = tree
    for first, second in sorted(pairs):
        if _depends_on(made, second, first) \
                or _depends_on(made, first, second):
            continue
        trial = copy.deepcopy(made)
        for item in trial.get("nodes", ()):
            if isinstance(item, dict) and item.get("id") == second:
                depends = item.get("depends")
                if isinstance(depends, list) and first not in depends:
                    depends.append(first)
                break
        try:
            goaltree.validate(trial)
        except Exception:
            continue
        made = trial
    return made


def _state_path(base) -> Path:
    return Path(base) / STATE_DIR / STATE_NAME


def _fresh_state() -> dict:
    return {"asked_keys": [], "day": "", "asked_today": 0, "calls_today": 0,
            "proven": {}, "backlog": [], "checkpoint": {}}


def load_state(base) -> dict:
    """The grow state, or a fresh one when it is missing or unreadable (public name of `_load_state`)."""
    try:
        raw = _state_path(base).read_bytes()
    except OSError:
        return _fresh_state()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _fresh_state()
    if not isinstance(data, dict):
        return _fresh_state()
    state = _fresh_state()
    keys = data.get("asked_keys")
    if isinstance(keys, list):
        state["asked_keys"] = [k for k in keys if isinstance(k, str)][:200]
    if isinstance(data.get("day"), str):
        state["day"] = data["day"]
    count = data.get("asked_today")
    if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
        state["asked_today"] = count
    calls = data.get("calls_today")
    if isinstance(calls, int) and not isinstance(calls, bool) and calls >= 0:
        state["calls_today"] = calls
    if isinstance(data.get("proven"), dict):
        state["proven"] = data["proven"]
    state["checkpoint"] = _clean_checkpoint(data.get("checkpoint"))
    titles = data.get("backlog")
    if isinstance(titles, list):
        kept = []
        for title in titles:
            if isinstance(title, str) and title and title not in kept:
                kept.append(title)
                if len(kept) >= BACKLOG_MAX:
                    break
        state["backlog"] = kept
    return state


def _load_state(base) -> dict:
    """Private name kept for back-compat; calls `load_state`."""
    return load_state(base)


# G-0416: the checkpoint of a pass that stopped halfway (the pattern of LangGraph checkpoints and Temporal replay: a step that
# finished is never paid for twice). It holds fixed words, area names, area rows and leaf text hashes, never a judge's reply.
CHECKPOINT_STAGES = ("gaps", "vote")  # gaps: there and gaps are done; vote: the proven rows are done too
CHECKPOINT_MAX = 400
LINE_FRESH = "Main goal pass: started fresh"
LINE_PAUSED = "Main goal pass: the day bound on asks is counted, not enforced (limits paused until %s)"
LINE_PAUSED_NODAY = "Main goal pass: the day bound on asks is counted, not enforced (limits paused)"


def limits_pause(environ=None, today=None):
    """G-0421 (the owner, 2026-12-21: pause all limits while testing): None when the limits are enforced, else the last day of the
    pause as YYYY-MM-DD, or the empty string when the day is not known. It reads the word Boot reads (`UMWAYI_LIMITS_PAUSED` is `1`
    while the owner's switch limits_paused is on; the container sets it and the last day). A pause whose last day is before `today`
    is over. Any doubt means the limits are enforced."""
    try:
        env = os.environ if environ is None else environ
        if str(env.get(switches.LIMITS_ENV, "")).strip() != "1":
            return None
        until = str(env.get(switches.LIMITS_UNTIL_ENV, "")).strip()[:10]
        until = until if re.fullmatch(r"\d{4}-\d{2}-\d{2}", until) else ""
        if until and today is not None and until < str(today)[:10]:
            return None
        return until
    except Exception:  # noqa: BLE001  closed: any doubt keeps the limits
        return None
LINE_RESUMED = "Main goal pass: resumed from a checkpoint, %d asks already answered"
LINE_DROPPED = "Main goal pass: the checkpoint was dropped (the main goal or the code map changed), started fresh"


def _clean_checkpoint(raw) -> dict:
    """The checkpoint from a state file, or an empty dict when it is missing or out of shape."""
    if not isinstance(raw, dict):
        return {}
    key, stage = raw.get("key"), raw.get("stage")
    if not isinstance(key, str) or not key or stage not in CHECKPOINT_STAGES:
        return {}
    areas = raw.get("gaps_areas")
    voted = raw.get("voted")
    proven = raw.get("proven")
    return {"key": key, "stage": stage,
            "gaps_areas": [a for a in areas if isinstance(a, str) and a][:CHECKPOINT_MAX] if isinstance(areas, list) else [],
            "voted": [h for h in voted if isinstance(h, str) and 0 < len(h) <= 80][:CHECKPOINT_MAX] if isinstance(voted, list) else [],
            "proven": {a: r for a, r in proven.items() if isinstance(a, str) and isinstance(r, dict)}
            if isinstance(proven, dict) else {}}


def has_checkpoint(state) -> bool:
    """Whether a grow state holds a checkpoint that a later pass can resume (the day gates let such a pass through)."""
    return isinstance(state, dict) and bool(_clean_checkpoint(state.get("checkpoint")))


def _checkpoint_key(text, code_map, version) -> str:
    """What the pass was asked for: the main goal text, the names of the areas and files of the map, and the prompt version.
    The tree is not in it: a stopped pass changes the tree, and the checkpoint must still match."""
    areas = []
    if isinstance(code_map, dict) and isinstance(code_map.get("areas"), list):
        for entry in code_map["areas"]:
            if isinstance(entry, dict) and isinstance(entry.get("area"), str):
                paths = sorted(f.get("path") for f in (entry.get("files") or ())
                               if isinstance(f, dict) and isinstance(f.get("path"), str))
                areas.append([entry["area"], paths])
    payload = {"text": text, "areas": sorted(areas), "version": version}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                          .encode("utf-8")).hexdigest()


def _state_unreadable(base) -> bool:
    """True when the grow state file exists but cannot be read as state.

    Missing means fresh (False): the first pass of a project has no
    file yet. Anything else that is not a readable state mapping is
    True: a folder in place of the file, bytes that are not UTF-8 JSON,
    a JSON value that is not an object, or a known key with the wrong
    type. `grow --auto` refuses on True, since the cap cannot be
    trusted; the manual pass keeps `_load_state`, which reads all of
    this as fresh.
    """
    try:
        raw = _state_path(base).read_bytes()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return True
    if not isinstance(data, dict):
        return True
    if "asked_keys" in data and not isinstance(data["asked_keys"], list):
        return True
    if "day" in data and not isinstance(data["day"], str):
        return True
    for key in ("asked_today", "calls_today"):
        if key in data:
            value = data[key]
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                return True
    if "proven" in data and not isinstance(data["proven"], dict):
        return True
    if "backlog" in data and not isinstance(data["backlog"], list):
        return True
    return False


def _push_backlog(old, titles) -> list:
    """The kept over capacity titles: old then new, deduped, bounded.

    At most the backlog cap of titles, one line each, so a later pass
    can take them. Non-string and empty titles never land here.
    """
    seen = set()
    kept = []
    for title in list(old or []) + list(titles or []):
        if isinstance(title, str) and title and title not in seen:
            seen.add(title)
            kept.append(title)
    return kept[:BACKLOG_MAX]


def _count_causes(causes) -> dict:
    """{cause: count} for one pass over capacity words.

    Only the four fixed words width, depth, outside and shape count;
    anything else is ignored, so a bad caller record never breaks the
    pass line."""
    counts = {}
    for cause in causes or ():
        if cause in ("width", "depth", "outside", "shape"):
            counts[cause] = counts.get(cause, 0) + 1
    return counts


def _stage_lines(found) -> list:
    """One line per stage with counts, in fixed words and stage order."""
    gaps = found.get("gaps") if isinstance(found.get("gaps"), dict) else {}
    proven = found.get("proven") if isinstance(found.get("proven"), dict) \
        else {}
    vet = found.get("vet") if isinstance(found.get("vet"), dict) else {}
    vote = found.get("vote") if isinstance(found.get("vote"), dict) else {}
    proposed = gaps.get("proposals", 0) + proven.get("proposals", 0)
    fixed = gaps.get("fixed", 0) + proven.get("fixed", 0)
    placed = len(gaps.get("added", ())) + len(proven.get("added", ()))
    over = found.get("over_capacity") or ()
    causes = found.get("over_capacity_causes") or {}
    over_line = "over capacity %d" % len(over)
    if over and isinstance(causes, dict):
        order = ("width", "depth", "outside", "shape")
        words = [cause for cause in causes
                 if cause in order and causes[cause]]
        words.sort(key=lambda cause: (-causes[cause],
                                      order.index(cause)))
        if words:
            over_line += " (%s)" % ", ".join(
                "%s %d" % (cause, causes[cause]) for cause in words)
    cut = found.get("root_cut") or 0
    skipped = proven.get("skipped", 0)
    passed = vet.get("passed", ())
    refused = vet.get("refused", {})
    tally = {}
    for words in refused.values():
        for word in words or ():
            tally[word] = tally.get(word, 0) + 1
    order = {word: rank for rank, word in enumerate(goalvet.WORDS)}
    bits = ["%s %d" % (word, tally[word])
            for word in sorted(tally, key=lambda word: order.get(word, len(order)))]
    vet_line = "vet refused %d" % len(refused)
    if bits:
        vet_line += " (%s)" % ", ".join(bits)
    kept = vote.get("kept", ())
    dropped = vote.get("dropped", {})
    titles = vet.get("titles", {}) if isinstance(vet.get("titles", {}), dict) else {}
    detail_lines = []
    for leaf_id in sorted(refused):
        words = refused[leaf_id] if isinstance(refused[leaf_id], (list, tuple)) else ()
        word = words[0] if words else ""
        raw = titles.get(leaf_id, leaf_id)
        clean = " ".join(str(raw).split()).replace('"', "").replace("'", "")[:60].strip()
        if not clean:
            clean = str(leaf_id)
        detail_lines.append("refused: %s (%s)" % (clean, word))
        if len(detail_lines) >= 8:
            break
    lines = ["proposed %d" % proposed,
               "fixed claims %d" % fixed,
               "placed %d" % placed,
               over_line,
               "proven skipped %d" % skipped,
               "vet passed %d" % len(passed),
               vet_line] + detail_lines + [
               "voted %d" % (len(kept) + len(dropped)),
               "kept %d" % len(kept)]
    if isinstance(cut, int) and not isinstance(cut, bool) and cut > 0:
        lines.append("root claims cut: %d root files left out." % cut)
    refined = found.get("refined") if isinstance(found.get("refined"), dict) else {}
    if refined:  # G-0703c: the stopped goals' leaves the pass refined, and which the judges then kept
        made = sorted(k for k, v in refined.items() if v == "refined")
        lines.append("refined %d leaf(s) of stopped goals (%s); judges kept %s" % (
            len(made), ", ".join(made) or "none",
            ", ".join(k for k in made if k in kept) or "none"))
    cut_up = sorted(k for k, v in refined.items() if v == "split")
    if cut_up:  # G-0705g (E36-14): a back leaf the refine could not change was split into goals of its own
        lines.append("split %d back leaf(s) into goals (%s)" % (len(cut_up), ", ".join(cut_up)))
    return lines


def _save_state(base, state) -> None:
    path = _state_path(base)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(state, indent=2, sort_keys=True) + "\n"
            ).encode("utf-8")
    fsutil.atomic_write(path, data, 0o600)


def _drop(tree, node_id):
    """A copy of the tree without the node and its children.

    Depends lines that named a removed node are cut so the record
    stays valid. Only leaves are dropped here, so no child is lost.
    """
    made = copy.deepcopy(tree)
    nodes = made.get("nodes")
    gone = {node_id}
    changed = True
    while changed:
        changed = False
        for item in nodes:
            if isinstance(item, dict) and item.get("parent") in gone \
                    and item.get("id") not in gone:
                gone.add(item.get("id"))
                changed = True
    made["nodes"] = [item for item in nodes
                     if isinstance(item, dict) and item.get("id") not in gone]
    for item in made["nodes"]:
        depends = item.get("depends")
        if isinstance(depends, list):
            item["depends"] = [dep for dep in depends if dep not in gone]
    goaltree.validate(made)
    return made


def _summary_line(found: dict) -> str:
    vetted = found.get("vetted") or []
    asked = found.get("asks", 0)
    opened = found.get("open_questions") or []
    stopped = found.get("stopped", "")
    if stopped:
        return ("The pass stopped (%s) after %d ask(s); %d leave(s) "
                "vetted." % (stopped, asked, len(vetted)))
    return ("%d leave(s) vetted in forecast order after %d ask(s); "
            "%d open question(s)." % (len(vetted), asked, len(opened)))


def _counts_line(found, calls, tree) -> str:
    """G-0414: one fixed line of counts for a pass that stopped early: asks in all and per role, answers with no text, the
    leaves the tree holds, the leaves the vet refused and the leaves marked vetted. Counts only, never a name or a text.
    Any doubt about a count reads as 0."""
    try:
        roles = calls.get("roles") or {}
        parts = ", ".join("%s %d" % (role, roles.get(role, 0)) for role in ROLES + ("repair",))
        try:
            leaves = len(goaltree.leaves(tree)) if tree is not None else 0
        except Exception:  # noqa: BLE001
            leaves = 0
        vet = found.get("vet") if isinstance(found.get("vet"), dict) else {}
        refused = vet.get("refused") if isinstance(vet.get("refused"), dict) else {}
        return ("Main goal pass: %d asks (%s), silent %d, leaves in the tree %d, vet refused %d, vetted %d."
                % (found.get("asks", 0), parts, calls.get("silent", 0), leaves, len(refused),
                   len(found.get("vetted") or [])))
    except Exception:  # noqa: BLE001  the line is visibility only
        return ""


def _more(found, calls, tree) -> str:
    """The counts line with its line break, or nothing."""
    line = _counts_line(found, calls, tree)
    return ("\n" + line) if line else ""


def _excerpt_allowance(base):
    """The project excerpt allowance: False, True, a list of agent
    names, or None when the key is absent. Absent reads as absent, so
    roots without a project file keep the default rule; an unreadable
    file never reads here (see `_project_file_unreadable`)."""
    try:
        return anyproject.excerpts(base)
    except Exception:  # noqa: BLE001  any doubt reads as absent
        return None


def _project_file_unreadable(base) -> bool:
    """True when umwayi.json exists but cannot be read as a mapping.

    Absent stays False: the first pass of a project has no file yet.
    A folder in place of the file, bytes that are not UTF-8 JSON, or
    a JSON value that is not an object is True. Fail closed: the
    excerpt step gives no excerpts on True."""
    try:
        path = Path(base) / "umwayi.json"
        raw = path.read_bytes()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return True
    return not isinstance(data, dict)


def _muse_agent(base, name):
    """True when the named agent is a known Muse agent, False when it is
    known and not Muse, None on any doubt.

    Read through the agents reader. An unreadable agents file or a name
    that is not in the file reads as None, so doubt never reads as not
    Muse: the excerpt step gives no excerpts on None.
    """
    try:
        from umwayi import agents as _agents
        found = _agents.load(Path(base))
        return _agents.find(found, name).platform == "muse"
    except Exception:  # noqa: BLE001  any doubt reads as unknown
        return None


def _root_public(base, today) -> bool:
    """True when the owner marked the root public.

    The same mark the Muse route checks before a free-credit run:
    exactly true on the units mark, anything else reading as not
    public (a missing or broken file reads as not public too). Only
    the units reader is used here, so this module never touches the
    Muse route module itself. Any doubt reads as not public.
    """
    try:
        from umwayi import units as _units
        return _units.load(Path(base), today).public is True
    except Exception:  # noqa: BLE001  any doubt reads as not public
        return False


def _excerpt_state(base, today, guide, judges):
    """(allowed, notes) for the excerpt step of one pass.

    The project key rules first: false means off for all with notes
    staying empty, so the pass line says nothing and the prompts read
    byte for byte what they read today; true means on for every known
    helper, Muse included, on any root; a list means on for those
    agents only. Doubt still fails closed whatever the key says: an
    unreadable agents file or a name that is not in the file reads as
    off with its fixed line. With the key absent a known helper on a
    public root gets excerpts, Muse included; on a root that is not
    public a Muse agent reads as off with the root line, and any
    other known helper reads as off with the same line it always had.
    """
    names = sorted({n for n in (([guide] if isinstance(guide, str) else []) + list(judges or ()))
                    if isinstance(n, str) and n})
    try:
        project_unreadable = _project_file_unreadable(base)
    except Exception:  # noqa: BLE001  any doubt fails closed
        project_unreadable = True
    if project_unreadable:
        return ({n: False for n in names},
                ["excerpts off for %s: the project file could not be read" % n for n in names])
    allow = _excerpt_allowance(base)
    if allow is False:
        return {n: False for n in names}, []
    try:
        from umwayi import agents as _agents
        found_agents = _agents.load(Path(base))
        by_name = {a.name: a.platform for a in found_agents}
        agents_ok = True
    except Exception:  # noqa: BLE001  any doubt is handled per name below
        by_name = {}
        agents_ok = False
    public = _root_public(base, today)
    allowed, notes = {}, []
    for name in names:
        if not agents_ok:
            allowed[name] = False
            notes.append("excerpts off for %s: the agents file could not be read" % name)
        elif name not in by_name:
            allowed[name] = False
            notes.append("excerpts off for %s: the agent is not known" % name)
        elif allow is True:
            allowed[name] = True
        elif isinstance(allow, list):
            if name in allow:
                allowed[name] = True
            else:
                allowed[name] = False
                notes.append("excerpts off for %s: the project did not allow it" % name)
        elif public:
            allowed[name] = True
        elif by_name[name] == "muse":
            allowed[name] = False
            notes.append("excerpts off for %s: the root is not public and the project did not allow it" % name)
        else:
            allowed[name] = False
            notes.append("excerpts off for %s: the root is not public" % name)
    return allowed, notes


def prompt_version() -> str:
    """Short hex hash of the prompt template texts one grow pass sends.

    Each of the guide, gaps, proven and judge prompts is built once
    with fixed fixture inputs and the four texts are hashed together,
    so any change to a prompt template gives a new version. The replay
    key carries it, so a changed prompt asks again instead of reading
    as asked before. Pure: fixed inputs, no helper, nothing read.
    """
    empty_map: dict = {"areas": []}
    nonce = "0" * 16
    texts = [
        goalthere.there_prompt([], empty_map, nonce),
        goalgaps.gap_prompt([], "Module", [], empty_map, nonce),
        goalproven.proven_prompt("area", "", nonce),
        goalvote.vote_prompt("1.1", "title", "aim", "", nonce),
    ]
    payload = "\n".join(texts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def repair_prompt(node) -> str:
    """The one repair question for a leaf refused only for nocheck:
    the leaf, its refused check lines and the fixed replace line."""
    found = node if isinstance(node, dict) else {}
    title = found.get("title")
    aim = found.get("aim")
    area = found.get("area")
    checks = found.get("checks")
    claims = ", ".join(c for c in area if isinstance(c, str)) \
        if isinstance(area, list) else ""
    lines = ["Repair the checks of one goal leaf. The leaf is:",
             "Title: %s" % (" ".join(str(title).split()) or "?"),
             "Aim: %s" % (" ".join(str(aim).split()) or "?"),
             "Areas: %s" % (claims or "?"),
             "Its refused checks are:"]
    if isinstance(checks, list):
        lines += [line for line in checks if isinstance(line, str)]
    lines.append(REPAIR_LINE)
    return "\n".join(lines)


def repair_checks(reply):
    """The check lines of a repair reply, or None when unreadable.

    The same reader the gaps reply uses for its checks field, with
    line breaks read as the joiner, so one command per line parses
    the way a semicolon joined field does.
    """
    if not isinstance(reply, str):
        return None
    try:
        return goalgaps._parse_checks(reply.replace("\r", ";").replace("\n", ";"))
    except Exception:  # noqa: BLE001  any doubt reads as unreadable
        return None


LINE_RESEARCH = "Grow: research for module %s: %s."
LINE_NO_ROLE = "Grow: an answer of role %s was not accepted: no research."


def module_topic(text, module) -> str:
    """G-0682b (owner flow step 2): the research topic of one module (research.module_topic)."""
    return research.module_topic(text, module)


def grow(root, ask, now, max_asks=DEFAULT_MAX_ASKS,
         max_per_day=DEFAULT_MAX_PER_DAY, judges=DEFAULT_JUDGES,
         kind=DEFAULT_KIND, limits=None,
         evidence_limit=EVIDENCE_LIMIT, max_proven=DEFAULT_MAX_PROVEN,
         proven_all=False, guide=None, environ=None, collect=None, back_only=False) -> dict:
    """Run one pass from the main goal to a vetted tree.

    root holds the main goal file; ask(role, prompt) is the panel;
    now is the day (a YYYY-MM-DD string, a date, or a datetime).
    max_asks bounds the asks of this pass; max_per_day bounds the
    asks of one day through the step 8 word; judges holds the two
    judge names; kind picks the proven families; limits ride through
    to the split step; evidence_limit caps the evidence prompt lines;
    max_proven caps the proven areas past the gaps claims, and
    proven_all asks every area with files instead. guide names the
    guide agent so the excerpt step knows whose prompt each ask builds:
    the project key rules, every doubt means the map only, and the
    pass line says so.

    G-0682b: with research on (UMWAYI_RESEARCH, default on), collect(topic,
    today) is called once for the current module before the first ask
    (the grow research helper passes it); every prompt then carries the stored
    research block of that module, and an answer with no `Sources:` line
    that names stored research is asked once more, then not accepted: it
    reads as no answer, with the fixed line of the plan check.

    An ask that returns nothing readable counts toward max_asks but
    never toward the day bound on readable asks, so a pass of failed
    asks leaves that bound open. Every helper call counts toward the
    hard daily cap on calls, readable or not, and the pass stops with
    `calls` when the day reaches it. The count is saved before each
    call, so a crash keeps what was spent. No proposal vanishes silently:
    what the tree cannot hold is reported as over capacity and kept
    in the grow state file.

    G-0705g (E37-04, E36-14): with back_only the pass takes only the `back` leaves (stopped or failed goals): no there, gaps or proven
    stage, no day bound and no checkpoint. Each back leaf is refined, or split when the refine gave nothing, then vetted and voted on by
    the two judges. It runs while other leaves are queued or building, so a stopped goal no longer waits for the whole tree to be idle.

    Returns the summary record: counts per stage, open questions,
    fixed reason words, the vetted leaf ids in forecast order, and
    stopped, empty when the pass ran whole. The tree record is saved
    whenever it changed, even when the pass stops halfway.
    """
    base = Path(root)
    today = _today_of(now)
    names = list(judges) if isinstance(judges, (list, tuple)) else []
    if len(names) != 2 or any(not isinstance(n, str) or not n for n in names) \
            or names[0] == names[1]:
        raise ValueError("refused: two different judge names are needed.")
    excerpt_ok, excerpt_notes = _excerpt_state(base, today, guide, names)
    try:
        _override = (not _project_file_unreadable(base)
                     and _excerpt_allowance(base) is True
                     and not _root_public(base, today))
    except Exception:  # noqa: BLE001  any doubt means no override line
        _override = False
    _OVERRIDE_LINE = ("Main goal: excerpts are on for a root that is not public, "
                      "because the project allowed it.")

    paused = limits_pause(environ, today)  # G-0421: None enforces the day bounds; else they are counted and printed only
    head = {"line": "", "fresh": False}  # G-0416: the one fixed line at the start of the pass (resumed, dropped, or fresh when it stops)

    def _finish_line(line):
        """The pass line with the checkpoint line first."""
        line = _notes_line(line)
        if paused is not None:
            line = (LINE_PAUSED % paused if paused else LINE_PAUSED_NODAY) + ("\n" + line if line else "")
        if head["line"]:
            return head["line"] + "\n" + line if line else head["line"]
        return line

    def _notes_line(line):
        """The pass line with the override line first and the excerpt notes after it."""
        if _override and line and not line.startswith(_OVERRIDE_LINE):
            line = _OVERRIDE_LINE + "\n" + line
        elif _override and not line:
            line = _OVERRIDE_LINE
        if excerpt_notes and calls["n"] > 0:
            if line:
                return line + "\n" + "\n".join(excerpt_notes)
            return "\n".join(excerpt_notes)
        return line

    def _guide_excerpts(folders):
        """The excerpt text for a guide ask, or "" when it is off."""
        agent = guide if isinstance(guide, str) else ""
        if not excerpt_ok.get(agent, False):
            return ""
        try:
            return codeslice.excerpt_text(base, code_map, folders)
        except Exception:  # noqa: BLE001  any doubt reads as no excerpts
            return ""

    def _judge_excerpts(name, wants):
        """The excerpt text for one judge ask, or "" when it is off."""
        if not excerpt_ok.get(name, False):
            return ""
        try:
            return codeslice.excerpt_text(base, code_map, wants)
        except Exception:  # noqa: BLE001  any doubt reads as no excerpts
            return ""
    if not isinstance(max_asks, int) or isinstance(max_asks, bool) \
            or max_asks < 1:
        raise ValueError("refused: the bound on asks is not usable.")
    if not isinstance(max_per_day, int) or isinstance(max_per_day, bool) \
            or max_per_day < 1:
        raise ValueError("refused: the daily bound is not usable.")
    if not isinstance(evidence_limit, int) \
            or isinstance(evidence_limit, bool) or evidence_limit < 0:
        raise ValueError("refused: the evidence limit is not usable.")
    if not isinstance(max_proven, int) or isinstance(max_proven, bool) \
            or max_proven < 0:
        raise ValueError("refused: the proven bound is not usable.")

    state = _load_state(base)
    asked_today = state["asked_today"] if state["day"] == today else 0
    calls_today = state["calls_today"] if state["day"] == today else 0
    found: dict = {"asks": 0, "stopped": "", "there": {}, "gaps": {},
                   "proven": {}, "split": {}, "vet": {}, "vote": {},
                   "integrity": {}, "vetted": [], "order": [],
                   "open_questions": [], "over_capacity": [], "line": ""}
    calls = {"n": 0, "day": 0, "empty_role": "", "empty_run": 0,
             "last_judge": "", "roles": {}, "silent": 0}

    def _fail(word, line):
        found["stopped"] = word
        found["line"] = line
        return found

    try:
        code_map = codemap.build(base)
    except Exception as error:
        return _fail("error", "The code map could not be built: %s."
                     % type(error).__name__)
    _full_claims, root_cut = _root_area_cut(code_map)
    found["root_cut"] = root_cut
    try:
        text = (base / MAIN_GOAL).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return _fail("error", "The main goal file could not be read.")
    module, word, _raw = _module_of(text)
    if module is None:
        return _fail(word, "The main goal names no current module.")
    try:
        from umwayi import goalbrief as _gb
        brief = _gb.load(base)
    except Exception as error:
        return _fail("shape", str(error))
    brief_never: tuple = ()
    brief_end = ""
    if isinstance(brief, dict) and brief.get("end_date"):
        brief_never = tuple(brief.get("never", ()))
        brief_end = str(brief.get("end_date"))
        try:
            if _gb.is_past(brief_end, today):
                found["stopped"] = "past"
                found["line"] = _finish_line("The brief ended %s: no ask runs past the end date." % brief_end)
                found["asks"] = 0
                return found
        except Exception:
            pass
    gathered = goalevidence.gather(
        goalevidence.events_from_goal_records([], today), code_map, None)
    elines = goalevidence.evidence_lines(gathered, evidence_limit)
    try:
        tree = goaltree.read(base)
    except Exception:
        return _fail("error", "The tree record is out of shape.")
    if tree is not None:
        tree = refresh_root_area(tree, code_map)
    code_version = prompt_version()
    key = goalevidence.ask_key(text, tree, gathered, code_version)
    ckey = _checkpoint_key(text, code_map, code_version)
    cp = {} if back_only else _clean_checkpoint(state.get("checkpoint"))  # G-0705g: a back pass never touches the checkpoint of a whole pass
    resumed = bool(cp) and cp["key"] == ckey
    ok, why = goalevidence.should_ask(key, state["asked_keys"], today,
                                      asked_today, max_per_day)
    if not ok and why == "limit" and paused is not None:
        ok = True  # G-0421: the owner pauses the limits while testing: the day bound is counted, not enforced
    if not ok and resumed and why == "limit":
        ok = True  # G-0416: a pass that continues a checkpoint is not a new ask of the day; the day cap on calls still holds
    if back_only:
        ok = True  # G-0705g: a back leaf is always asked: neither the day bound nor an earlier same ask holds it
    if ok:
        if resumed:
            head["line"] = LINE_RESUMED % (len(cp["proven"]) + 2 * len(cp["voted"]))
        elif cp:
            state["checkpoint"] = {}
            cp = {}
            head["line"] = LINE_DROPPED
        else:
            head["fresh"] = True  # printed only when the pass stops: a whole pass keeps its pinned lines
    skip_early = resumed  # the there and gaps asks are done: their goals are in the saved tree
    if not ok:
        found["stopped"] = why
        found["line"] = _finish_line("The same main goal, tree and evidence was "
                                     "asked before." if why == "same" else
                                     "The day is at its bound on asks.")
        return found

    env_ = os.environ if environ is None else environ
    rtopic = module_topic(text, module)
    research_on = research.enabled(env_) and bool(rtopic)
    excerpt_notes = list(excerpt_notes)
    if research_on:
        got = None
        if callable(collect):
            try:
                got = collect(rtopic, today)
            except Exception:  # noqa: BLE001  a collection never stops the pass
                got = None
        found["research"] = {"topic": rtopic, "collected": got, "refused": 0}
        excerpt_notes.append(LINE_RESEARCH % (module, "stored research found" if research.matching(base, rtopic)
                                                else ("none possible" if got is False else "none stored yet")))

    def _day_ask():
        """One ask toward the day: only a readable reply counts."""
        calls["day"] += 1

    def _panel(role, prompt):
        """G-0682b: the one ask path. The research block goes into the prompt; an answer with no valid `Sources:` line is re-asked
        once (it counts as an ask), then read as no answer. The `Sources:` line is cut before a stage parser sees the reply."""
        if not research_on:
            return _panel_raw(role, prompt)
        asked = research.put_in(prompt, research.block(base, rtopic, today))
        reply = _panel_raw(role, asked)
        if not reply:
            return reply
        ok, line = research.check_reply(base, reply, rtopic, today, env_)
        if not ok:
            reply = _panel_raw(role, research.put_in(asked, "Your last answer was refused: " + line))
            ok, line = research.check_reply(base, reply, rtopic, today, env_) if reply else (False, "")
        if not ok:
            found["research"]["refused"] += 1
            if found["research"]["refused"] == 1:
                excerpt_notes.append(LINE_NO_ROLE % role)
            return ""
        return research.strip_sources(reply)

    def _panel_raw(role, prompt):
        if calls["n"] >= max_asks:
            raise _Stop("bound")
        if paused is None and calls_today + calls["n"] >= MAX_CALLS_PER_DAY:
            raise _Stop("calls")
        calls["n"] += 1
        calls["roles"][role] = calls["roles"].get(role, 0) + 1  # G-0414: counts per role for the stop line
        state["day"] = today
        state["asked_today"] = asked_today + calls["day"]
        state["calls_today"] = calls_today + calls["n"]
        try:
            _save_state(base, state)
        except Exception:  # noqa: BLE001 the pass still ends with a save; this one only hardens a crash
            pass
        try:
            reply = ask(role, prompt)
        except _Stop:
            raise
        except Exception:
            if role == "judge":
                calls["silent"] += 1
                return ""
            raise _Stop("error")
        if isinstance(reply, str) and reply.strip():
            _day_ask()
            calls["empty_role"] = ""
            calls["empty_run"] = 0
        else:
            calls["silent"] += 1  # G-0414: an answer with no text
            if role == calls["empty_role"]:
                calls["empty_run"] += 1
            else:
                calls["empty_role"] = role
                calls["empty_run"] = 1
            if calls["empty_run"] >= 3:
                raise _Stop("empty:" + str(role))
            reply = ""
        return reply if isinstance(reply, str) else ""

    def _judge(name, prompt):
        if isinstance(name, str) and name:
            calls["last_judge"] = name
        return _panel("judge", prompt)

    partial = {"rows": [], "goals": []}  # G-0416: the proven rows done so far, kept if the stage is stopped
    ctx = {"files": None, "nameset": None}

    def _each(row, goals):
        partial["rows"].append(row)
        partial["goals"].extend(goals)

    def _checkpoint(stage, **fields):
        """Set the checkpoint of this pass in the state (it is written with the next state save)."""
        cur = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
        cur = dict(cur) if cur.get("key") == ckey else {"key": ckey, "gaps_areas": [], "proven": {}, "voted": []}
        cur["stage"] = stage
        cur.update(fields)
        state["checkpoint"] = cur

    def _save_checkpoint():
        """Write the tree and the state now, so a crash after a stage keeps both (any error is dropped)."""
        try:
            goaltree.write(base, tree)
            _save_state(base, state)
        except Exception:  # noqa: BLE001  the checkpoint is a help, never a reason to stop the pass
            pass

    def _note_voted(digest):
        cur = state.get("checkpoint")
        if isinstance(cur, dict) and cur.get("stage") == "vote" and isinstance(digest, str) and digest \
                and digest not in cur["voted"] and len(cur["voted"]) < CHECKPOINT_MAX:
            cur["voted"].append(digest)

    repairs = {"n": 0}

    def _repair(leaf_id):
        """The tree with the leaf checks repaired, or None to drop it.

        At most MAX_REPAIRS leaves per pass are tried. The ask rides
        _panel, so it counts toward the pass bound and the day caps
        like any ask; a bound, an unreadable reply or a vet that
        still refuses reads as no repair and the leaf drops as today.
        """
        if repairs["n"] >= MAX_REPAIRS:
            return None
        if calls["n"] >= max_asks:
            return None
        if paused is None and calls_today + calls["n"] >= MAX_CALLS_PER_DAY:
            return None
        try:
            node = goaltree.node(tree, leaf_id)
        except Exception:  # noqa: BLE001  any doubt drops the leaf
            return None
        if not isinstance(node, dict):
            return None
        repairs["n"] += 1
        try:
            reply = _panel("repair", repair_prompt(node))
        except _Stop:
            return None
        found_checks = repair_checks(reply)
        if not found_checks:
            return None
        try:
            made = copy.deepcopy(tree)
            for item in made.get("nodes", ()):
                if isinstance(item, dict) and item.get("id") == leaf_id:
                    item["checks"] = list(found_checks)
                    break
            else:
                return None
            goaltree.validate(made)
        except Exception:  # noqa: BLE001  any doubt drops the leaf
            return None
        try:
            again = goalvet.vet_leaf(made, leaf_id, code_map,
                                     never=brief_never)
        except Exception:  # noqa: BLE001  any doubt drops the leaf
            return None
        if goalvet.refusals(again):
            return None
        return made

    def _split_back(cur, leaf):
        """G-0705g (E36-14, emulates a Kubernetes Job that a controller replaces by smaller Jobs): a back leaf the refine could not change is
        split by the guide into 2 or more children inside its own claims, each a goal of its own. The parent goes back to draft with the
        children as its leaves. None when the leaf is at the depth cap, the guide answers nothing usable or gives fewer than two children."""
        if goalsplit._depth_of(leaf["id"]) >= goalsplit.MAX_DEPTH or calls["n"] >= max_asks:
            return None
        nonce = secrets.token_hex(8)
        try:
            reply = _panel("split", goalsplit.split_prompt(leaf, code_map, nonce))
        except _Stop:
            return None
        kids, _dropped = goalsplit.parse_split(reply, nonce, leaf, code_map)
        if len(kids) < 2:
            return None
        try:
            trial = cur
            for kid in kids:
                trial = goaltree.add_child(trial, leaf["id"], kid["title"], kid["aim"], [kid["area"]],
                                           new=kid["new"], checks=kid["checks"])
            return goaltree.set_state(trial, leaf["id"], "draft")
        except Exception:  # noqa: BLE001  any doubt keeps the leaf as it was
            return None

    def _refine_back(cur):
        """G-0703c (owner 2026-12-26): each `back` leaf whose goal stopped gets one refine ask (smaller or changed, knowing the stop
        reason). The refined text goes on through vet and the two judge vote; a judge refusal drops the leaf as for any leaf. An
        ask that fails or reads badly leaves the leaf text as it was. The stopped goal itself is never changed here."""
        made = cur
        for leaf in list(goaltree.leaves(cur)):
            if not goalrefine.wants_refine(leaf):
                continue
            if calls["n"] >= max_asks or (paused is None and calls_today + calls["n"] >= MAX_CALLS_PER_DAY):
                break
            if goalrefine.size_stop(leaf) or goalsplit.too_large(leaf, code_map):
                # G-0706e (E36-14): too wide for one goal (a size stop, or more files or areas than one pull request holds): split first.
                # A split that gives fewer than two children falls through to the refine ask below.
                split_first = _split_back(made, leaf)
                if split_first is not None:
                    made = split_first
                    found.setdefault("refined", {})[leaf["id"]] = "split"
                    continue
            try:
                reply = _panel("refine", goalrefine.prompt(leaf))
            except _Stop:
                break
            got = goalrefine.parse(reply, leaf.get("title"), leaf.get("aim"))
            if got is None:
                split_made = _split_back(made, leaf)  # G-0705g (E36-14): no usable refine: the leaf splits into 2 or more goals
                if split_made is not None:
                    made = split_made
                    found.setdefault("refined", {})[leaf["id"]] = "split"
                else:
                    found.setdefault("refined", {})[leaf["id"]] = "same"
                continue
            title, aim, checks = got
            try:
                trial = copy.deepcopy(made)
                for item in trial.get("nodes", ()):
                    if isinstance(item, dict) and item.get("id") == leaf["id"]:
                        item["title"], item["aim"] = title, aim
                        parsed = repair_checks(checks) if checks else None
                        if parsed:
                            item["checks"] = list(parsed)
                        break
                goaltree.validate(trial)
            except Exception:  # noqa: BLE001  any doubt keeps the old text
                found.setdefault("refined", {})[leaf["id"]] = "same"
                continue
            made = trial
            found.setdefault("refined", {})[leaf["id"]] = "refined"
        return made

    try:
        if tree is None:
            claims = _full_claims
            if not claims:
                raise _Stop("error")
            tree = goaltree.new_tree(module, module,
                                     "Goals of %s from the main goal."
                                     % module, claims, today)
        if brief_end:
            try:
                tree = _gb.stamp_tree(tree, brief_end)
            except Exception:
                pass
        prows = []  # G-0705g: a back pass has no proven rows
        if not back_only:
            rows = goalthere.end_lines(text)
            if skip_early:
                there = {"met": [], "not_met": [], "downgraded": 0}
                found["there"] = {"resumed": True}
            else:
                nonce = secrets.token_hex(8)
                folders = goalthere.excerpt_folders(rows, code_map)
                reply = _panel("there", goalthere.there_prompt(rows, code_map,
                                                               nonce, brief, today,
                                                               excerpts=_guide_excerpts(folders)))
                there = goalthere.parse_there(reply, nonce, rows, code_map)
                found["there"] = {"rows": len(rows), "met": len(there["met"]),
                                  "not_met": len(there.get("not_met", [])),
                                  "downgraded": there["downgraded"]}
                if not there.get("not_met"):
                    found["asks"] = calls["n"]
                    found["line"] = _finish_line("All %d row(s) under 'Where this ends' are "
                                                 "met with proof: no node is added."
                                                 % len(rows))
                    state["checkpoint"] = {}
                    _remember(state, key, today, asked_today + calls["day"], None,
                              calls_today + calls["n"])
                    _save_state(base, state)
                    return found

            files = {}
            areas = code_map.get("areas")
            nameset = set()
            if isinstance(areas, list):
                for entry in areas:
                    if not isinstance(entry, dict):
                        continue
                    name = entry.get("area")
                    if isinstance(name, str) and name:
                        nameset.add(name)
                    for found_file in entry.get("files") or ():
                        if isinstance(found_file, dict) \
                                and isinstance(found_file.get("path"), str):
                            files[found_file["path"]] = found_file
            ctx["files"], ctx["nameset"] = files, nameset
            try:
                test_cmd = anyproject.test_command(base)
            except Exception:
                test_cmd = None
            if skip_early:
                fixed_gaps, over_gaps, causes_gaps = [], [], []
                found["gaps"] = {"resumed": True}
            else:
                nonce = secrets.token_hex(8)
                reply = _panel("gaps", goalgaps.gap_prompt(there["not_met"], module,
                                                           elines, code_map, nonce, brief, today,
                                                           test_command=test_cmd,
                                                           excerpts=_guide_excerpts(["."])))
                goals, opened, dropped = goalgaps.parse_gaps(reply, nonce, module,
                                                              code_map)
                fixed_gaps, lost_gaps = _fixed_goals(goals, files, nameset)
                tree, added, over_gaps, note, causes_gaps = goalgaps.place_grouped_causes(
                    tree, "1", fixed_gaps)
                found["gaps"] = {"proposals": len(goals), "fixed": len(fixed_gaps),
                                 "added": list(added), "open": len(opened),
                                 "dropped": dropped + lost_gaps, "note": note}
                found["open_questions"].extend(opened)

            kept = state["proven"] if isinstance(state.get("proven"),
                                                 dict) else {}
            kept = {area: prow for area, prow in kept.items()
                    if isinstance(prow, dict) and prow.get("reason") != "skipped"}
            if resumed:
                kept.update(cp["proven"])  # G-0416: the rows the stopped pass finished
            gaps_areas = set(cp["gaps_areas"]) if skip_early else set()
            for goal in fixed_gaps:
                gaps_areas |= _areas_for_claim(goal.get("area"), nameset)
            if not skip_early:
                _checkpoint("gaps", gaps_areas=sorted(gaps_areas))
                _save_checkpoint()
            chosen = _proven_choice(code_map, gaps_areas, gathered, max_proven,
                                    proven_all)
            prows, gap_goals, _asked = goalproven.register_rows(
                code_map, lambda prompt: _panel("proven", prompt), kind, kept,
                only=chosen, test_command=test_cmd,
                excerpts=lambda area: _guide_excerpts([area]), each=_each)
            fams = goalproven.goal_families(prows)
            fixed_proven, lost_proven = _fixed_goals(gap_goals, files, nameset)
            tree, added_more, over_proven, note_more, causes_proven = goalgaps.place_grouped_causes(
                tree, "1", fixed_proven, families=fams)
            refused_rows = []
            for prow in prows:
                if isinstance(prow, dict) \
                        and (prow.get("refused") or prow.get("reason")):
                    refused_rows.append(prow.get("reason")
                                        or ("refused:" + str(prow.get("refused"))))
            skipped = sum(1 for prow in prows
                          if isinstance(prow, dict)
                          and prow.get("reason") == "skipped")
            found["proven"] = {"asked": _asked, "proposals": len(gap_goals),
                               "fixed": len(fixed_proven),
                               "added": list(added_more),
                               "dropped": lost_proven, "refused": refused_rows,
                               "skipped": skipped, "note": note_more}
            found["over_capacity"] = list(over_gaps) + list(over_proven)
            found["over_capacity_causes"] = _count_causes(
                list(causes_gaps) + list(causes_proven))
            old_back = state.get("backlog") if isinstance(state.get("backlog"),
                                                          list) else []
            state["backlog"] = _push_backlog(old_back, found["over_capacity"])
            _checkpoint("vote", proven={prow["area"]: prow for prow in prows
                                        if isinstance(prow, dict) and "area" in prow
                                        and prow.get("reason") != "skipped"})
            _save_checkpoint()

        tree = _refine_back(tree)  # G-0703c: a stopped goal's leaf is refined before it is split, vetted and voted on

        tree, deeps = goalsplit.split_all(tree, code_map,
                                          lambda prompt: _panel("split",
                                                                prompt),
                                          limits)
        found["split"] = {"splits": 0, "deeps": list(deeps)}
        for deep_id in deeps:
            node = goaltree.node(tree, deep_id)
            title = node.get("title") if isinstance(node, dict) else ""
            word = goalsplit.too_large(node, code_map,
                                       **({} if limits is None
                                           else {"limits": limits})) \
                if isinstance(node, dict) else None
            found["open_questions"].append(
                "%s: %s -- still too large for one pull request%s"
                % (module, title, (" (%s)" % word) if word else ""))

        tree = _chain_twice(tree, code_map, brief_never)
        owner_only = {}
        for leaf in list(goaltree.leaves(tree)):
            if leaf.get("state") not in ("draft", "back"):
                continue
            claims = [c for c in (leaf.get("area") or [])
                      if isinstance(c, str) and c]
            if not claims:
                continue
            try:
                prot = [goalpacket.is_protected(c) for c in claims]
            except Exception:
                prot = []
            if prot and all(prot):
                title = leaf.get("title")
                if not isinstance(title, str) or not title:
                    title = leaf["id"]
                owner_only[leaf["id"]] = title
                found["open_questions"].append(
                    "owner: %s claims %s which only the owner "
                    "changes." % (title, claims[0]))
                tree = _drop(tree, leaf["id"])
        findings = goalvet.vet_tree(tree, code_map, never=brief_never)
        passed, refused, titles = [], {}, dict(owner_only)
        for leaf_id in sorted(findings):
            bad = goalvet.refusals(findings[leaf_id])
            if bad and all(word == "nocheck" for word, _detail in bad):
                made = _repair(leaf_id)
                if made is not None:
                    tree = made
                    passed.append(leaf_id)
                    continue
            if not bad:
                passed.append(leaf_id)
                continue
            refused[leaf_id] = [word for word, _detail in bad]
            node = goaltree.node(tree, leaf_id)
            if node is not None and node.get("parent") is not None:
                title = node.get("title")
                if not isinstance(title, str) or not title:
                    title = leaf_id
                titles[leaf_id] = title
                for word, detail in bad:
                    if word != "owner":
                        continue
                    for path in detail or ():
                        if isinstance(path, str) and path:
                            found["open_questions"].append(
                                "owner: %s claims %s which only the owner "
                                "changes." % (title, path))
                tree = _drop(tree, leaf_id)
        for leaf_id in sorted(owner_only):
            refused[leaf_id] = ["owner"]
        found["vet"] = {"passed": passed, "refused": refused,
                        "titles": titles}
        passed_set = set(passed)

        vote_rows = []
        seen = set()
        kept_ids, dropped_vote, rules = [], {}, {}
        cp_voted = set(cp["voted"]) if resumed else set()
        for leaf in goaltree.leaves(tree):
            if leaf.get("state") not in ("draft", "back"):
                continue
            leaf_id = leaf["id"]
            if leaf_id not in passed_set:
                continue
            if goalvote.text_hash(leaf) in cp_voted:  # G-0416: two judges already kept this text
                kept_ids.append(leaf_id)
                continue
            cost = 0 if goalvote.text_hash(leaf) in seen else 2
            if calls["n"] + cost > max_asks:
                raise _Stop("bound")
            made, result = goalvote.vote_node(
                tree, leaf_id, code_map, names, _judge,
                vote_rows.append, seen=seen, excerpts=_judge_excerpts)
            tree = made
            rules[result["rule"]] = rules.get(result["rule"], 0) + 1
            if result["kept"]:
                kept_ids.append(leaf_id)
                _note_voted(result["hash"])
            else:
                seen.add(result["hash"])
                dropped_vote[leaf_id] = result["reason"] or result["rule"]
        found["vote"] = {"kept": kept_ids, "dropped": dropped_vote,
                         "rules": rules, "rows": len(vote_rows)}

        integ = {}
        for leaf_id in kept_ids:
            try:
                record = goalintegrity.integrity(tree, leaf_id, code_map)
            except Exception as error:
                integ[leaf_id] = {"error": getattr(error, "word",
                                                   "error")}
                continue
            integ[leaf_id] = {"keep": len(record["keep"]),
                              "add": list(record["add"]),
                              "frozen": len(record["frozen"]),
                              "more": record["more"],
                              "partial": len(record["partial"])}
        found["integrity"] = integ

        plan = goalorder.plan_order(tree)
        order = goalorder.queue_order(plan)
        found["order"] = list(order)
        kept_set = set(kept_ids)
        vetted = []
        for leaf_id in order:
            node = goaltree.node(tree, leaf_id)
            if node is None or leaf_id not in kept_set:
                continue
            if node.get("state") not in ("draft", "back"):
                continue
            tree = goaltree.set_state(tree, leaf_id, "vetted")
            vetted.append(leaf_id)
        found["vetted"] = vetted

        goaltree.write(base, tree)
        if not back_only:
            state["checkpoint"] = {}  # G-0416: the pass ran whole
        voted = len(found["vote"].get("kept", ())) + len(found["vote"].get("dropped", {}))
        if back_only:  # G-0705g: only the day's counts move; the whole pass's ask key and proven rows are not its to set
            state["day"] = today
            state["asked_today"] = asked_today + calls["day"]
            state["calls_today"] = calls_today + calls["n"]
        elif voted > 0:
            _remember(state, goalevidence.ask_key(text, tree, gathered, code_version),
                      today, asked_today + calls["day"],
                      {prow["area"]: prow for prow in prows
                       if isinstance(prow, dict) and "area" in prow
                       and prow.get("reason") != "skipped"},
                      calls_today + calls["n"])
        else:
            state["day"] = today
            state["asked_today"] = asked_today + calls["day"]
            state["calls_today"] = calls_today + calls["n"]
            state["proven"] = {prow["area"]: prow for prow in prows
                               if isinstance(prow, dict) and "area" in prow
                               and prow.get("reason") != "skipped"}
        _save_state(base, state)
        found["asks"] = calls["n"]
        found["line"] = _finish_line("\n".join(_stage_lines(found)))
        return found
    except _Stop as stopped:
        found["asks"] = calls["n"]
        if head["fresh"]:
            head["line"] = LINE_FRESH
        cur = state.get("checkpoint")
        if tree is not None and partial["rows"] and isinstance(cur, dict) and cur.get("stage") == "gaps" \
                and ctx["files"] is not None:
            try:  # G-0416: the goals of the proven rows done so far join the saved tree, and the rows join the checkpoint
                fixed_part, _lost = _fixed_goals(partial["goals"], ctx["files"], ctx["nameset"])
                placed = goalgaps.place_grouped_causes(tree, "1", fixed_part,
                                                       families=goalproven.goal_families(partial["rows"]))[0]
                done = {row["area"]: row for row in partial["rows"]
                        if isinstance(row, dict) and "area" in row and row.get("reason") != "skipped"}
                tree = placed
                cur["proven"] = {**(cur.get("proven") or {}), **done}
            except Exception:  # noqa: BLE001  without the goals the rows are not kept, so no goal is lost
                pass
        if tree is not None:
            try:
                goaltree.write(base, tree)
            except Exception:
                pass
        state["day"] = today
        state["asked_today"] = asked_today + calls["day"]
        state["calls_today"] = calls_today + calls["n"]
        try:
            _save_state(base, state)
        except Exception:
            pass
        if stopped.word.startswith("empty:"):
            role = stopped.word.split(":", 1)[1] or "judge"
            count = calls.get("empty_run", 0) or 3
            if role == "judge":
                kind_word = "judge"
                agent = calls.get("last_judge") or "judge"
            else:
                kind_word = "guide"
                agent = guide if isinstance(guide, str) and guide else role
            agent = " ".join(str(agent).split())[:60] or "judge"
            stopped_line = ("stopped: %s (%s) answered nothing %d times "
                            "in a row" % (agent, kind_word, count))
            found["stopped"] = "empty"
            found["line"] = _finish_line(stopped_line + _more(found, calls, tree))
            try:
                from umwayi import logbook as _logbook
                _logbook.append(base, _logbook.Entry(today, "umwayi goal grow",
                                                     stopped_line,
                                                     "the panel replies",
                                                     "nothing was vetted"))
            except Exception:  # noqa: BLE001 the entry is visibility only
                pass
            return found
        found["stopped"] = stopped.word
        found["line"] = _finish_line(_summary_line(found) + _more(found, calls, tree))
        return found


def _remember(state, key, today, count, prows, calls_count=None) -> None:
    keys = [key] + [k for k in state.get("asked_keys", []) if k != key]
    state["asked_keys"] = keys[:200]
    state["day"] = today
    state["asked_today"] = count
    if calls_count is not None:
        state["calls_today"] = calls_count
    if prows is not None:
        state["proven"] = prows


def dry_run(root) -> list:
    """What one pass would ask, without asking anybody or writing.

    Reads the main goal file and builds the code map only. Returns
    one line per stage: the role, the ask count, and what the ask
    carries. The first line names the map; the last line names what
    never happens in any pass: queue, plan, build or publish.
    """
    base = Path(root)
    try:
        code_map = codemap.build(base)
    except Exception as error:
        return ["tree grow: the code map could not be built: %s."
                % type(error).__name__]
    try:
        text = (base / MAIN_GOAL).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ["tree grow: the main goal file could not be read."]
    module, word, raw = _module_of(text)
    if module is None:
        if word == "unknown":
            return [_unknown_dry_line(raw)]
        return ["tree grow: the main goal names no current module (%s)."
                % word]
    areas = code_map.get("areas")
    with_files = 0
    total_files = 0
    if isinstance(areas, list):
        for entry in areas:
            if not isinstance(entry, dict):
                continue
            files = entry.get("files")
            if isinstance(files, list) and files:
                with_files += 1
                total_files += len(files)
    rows = goalthere.end_lines(text)
    lines = ["tree grow: code map of %d area(s), %d file(s)."
             % (with_files, total_files),
             "tree grow: ask there: judge %d row(s) under Where this "
             "ends with the map slice." % len(rows),
             "tree grow: ask gaps: propose goals of %s that close the "
             "lines not met, with the evidence lines." % module,
             "tree grow: ask proven: one ask per changed area "
             "(%d area(s) hold files)." % with_files,
             "tree grow: proven asks only the areas the gaps goals "
             "claim and up to %d more areas by evidence, the rest "
             "stay unasked." % DEFAULT_MAX_PROVEN,
             "tree grow: split the draft nodes that claim more than "
             "one pull request holds, one area each.",
             "tree grow: vet every draft or back leaf before any "
             "judge; a refused leaf never reaches a judge.",
             "tree grow: ask judge: two judges vote on each surviving "
             "leaf; anything but two accepts drops the node.",
             "tree grow: mark the kept leaves vetted in forecast "
             "order and save the tree.",
             "tree grow: the pass prints one line per stage with "
             "counts: proposed, fixed claims, placed, over capacity, "
             "proven skipped, vet passed, vet refused, voted, kept.",
             "tree grow: no queue, plan, build or publish."]
    return lines
