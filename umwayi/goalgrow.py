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
main goal text, the tree and the gathered evidence. The same main
goal, tree and evidence asks nothing again: the stored key matches and
the pass returns at once. A pass that stops halfway still writes the
tree it holds, so the record on disk stays valid.

Pure except for the edges: the standard library and the sibling
record modules only. The project root arrives as an argument, so no
name or path of any one project is named here. Reads: the main goal
file, the code map through its builder, the tree record, one small
state file with the asked keys and the kept proven rows. Writes: the
tree record and the state file, and only those.
"""

from __future__ import annotations

import copy
import json
import re
import secrets
from datetime import date as _date
from datetime import datetime as _datetime
from pathlib import Path

from umwayi import codemap
from umwayi import fsutil
from umwayi import goalevidence
from umwayi import goalgaps
from umwayi import goalintegrity
from umwayi import goalthere
from umwayi import goaltree
from umwayi import goalorder
from umwayi import goalproven
from umwayi import goalsplit
from umwayi import goalvet
from umwayi import goalvote

MAIN_GOAL = "main-goal.md"
STATE_DIR = "." + "umwayi"
STATE_NAME = "goal-grow.json"

EVIDENCE_LIMIT = 20
DEFAULT_MAX_ASKS = 32
DEFAULT_MAX_PER_DAY = 6
DEFAULT_JUDGES = ("first", "second")
DEFAULT_KIND = "other"

ROLES = ("there", "gaps", "proven", "split", "judge")

_RESERVED = ("where this ends", "context", "what the panel said",
             "current module")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

_STOP_WORDS = ("same", "limit", "bound", "error", "none", "unknown")


class _Stop(Exception):
    """The pass stops early with one fixed word."""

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


def _root_area(code_map) -> list:
    """Claims that hold every mapped file: one folder claim per area,
    and one file claim per file at the root."""
    claims = set()
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if isinstance(areas, list):
        for entry in areas:
            if not isinstance(entry, dict):
                continue
            name = entry.get("area")
            if not isinstance(name, str) or not name:
                continue
            if name == ".":
                files = entry.get("files")
                if isinstance(files, list):
                    for found in files:
                        if isinstance(found, dict) \
                                and isinstance(found.get("path"), str):
                            claims.add(found["path"])
            else:
                claims.add(name.rstrip("/") + "/")
    return sorted(claims)[:40]


def _fix_area(area, files, names):
    """The claim to add for a proposed area, or None to drop it.

    A mapped file stays a file claim; a map area or a folder that
    holds mapped files becomes a folder claim; anything else is out.
    """
    if not isinstance(area, str):
        return None
    claim = area.strip()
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


def _state_path(base) -> Path:
    return Path(base) / STATE_DIR / STATE_NAME


def _fresh_state() -> dict:
    return {"asked_keys": [], "day": "", "asked_today": 0, "proven": {}}


def _load_state(base) -> dict:
    """The grow state, or a fresh one when it is missing or unreadable."""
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
    if isinstance(data.get("proven"), dict):
        state["proven"] = data["proven"]
    return state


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


def grow(root, ask, now, max_asks=DEFAULT_MAX_ASKS,
         max_per_day=DEFAULT_MAX_PER_DAY, judges=DEFAULT_JUDGES,
         kind=DEFAULT_KIND, limits=None,
         evidence_limit=EVIDENCE_LIMIT) -> dict:
    """Run one pass from the main goal to a vetted tree.

    root holds the main goal file; ask(role, prompt) is the panel;
    now is the day (a YYYY-MM-DD string, a date, or a datetime).
    max_asks bounds the asks of this pass; max_per_day bounds the
    asks of one day through the step 8 word; judges holds the two
    judge names; kind picks the proven families; limits ride through
    to the split step; evidence_limit caps the evidence prompt lines.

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
    if not isinstance(max_asks, int) or isinstance(max_asks, bool) \
            or max_asks < 1:
        raise ValueError("refused: the bound on asks is not usable.")
    if not isinstance(max_per_day, int) or isinstance(max_per_day, bool) \
            or max_per_day < 1:
        raise ValueError("refused: the daily bound is not usable.")
    if not isinstance(evidence_limit, int) \
            or isinstance(evidence_limit, bool) or evidence_limit < 0:
        raise ValueError("refused: the evidence limit is not usable.")

    state = _load_state(base)
    asked_today = state["asked_today"] if state["day"] == today else 0
    found: dict = {"asks": 0, "stopped": "", "there": {}, "gaps": {},
                   "proven": {}, "split": {}, "vet": {}, "vote": {},
                   "integrity": {}, "vetted": [], "order": [],
                   "open_questions": [], "line": ""}

    def _fail(word, line):
        found["stopped"] = word
        found["line"] = line
        return found

    try:
        code_map = codemap.build(base)
    except Exception as error:
        return _fail("error", "The code map could not be built: %s."
                     % type(error).__name__)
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
                found["line"] = "The brief ended %s: no ask runs past the end date." % brief_end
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
    key = goalevidence.ask_key(text, tree, gathered)
    ok, why = goalevidence.should_ask(key, state["asked_keys"], today,
                                      asked_today, max_per_day)
    if not ok:
        found["stopped"] = why
        found["line"] = ("The same main goal, tree and evidence was "
                         "asked before." if why == "same" else
                         "The day is at its bound on asks.")
        return found

    calls = {"n": 0}

    def _panel(role, prompt):
        if calls["n"] >= max_asks:
            raise _Stop("bound")
        calls["n"] += 1
        try:
            reply = ask(role, prompt)
        except _Stop:
            raise
        except Exception:
            raise _Stop("error")
        return reply if isinstance(reply, str) else ""

    def _judge(name, prompt):
        return _panel("judge", prompt)

    try:
        if tree is None:
            claims = _root_area(code_map)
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
        rows = goalthere.end_lines(text)
        nonce = secrets.token_hex(8)
        reply = _panel("there", goalthere.there_prompt(rows, code_map,
                                                       nonce, brief, today))
        there = goalthere.parse_there(reply, nonce, rows, code_map)
        found["there"] = {"rows": len(rows), "met": len(there["met"]),
                          "not_met": len(there.get("not_met", [])),
                          "downgraded": there["downgraded"]}
        if not there.get("not_met"):
            found["asks"] = calls["n"]
            found["line"] = ("All %d row(s) under 'Where this ends' are "
                             "met with proof: no node is added."
                             % len(rows))
            _remember(state, key, today, asked_today + calls["n"], None)
            _save_state(base, state)
            return found

        nonce = secrets.token_hex(8)
        reply = _panel("gaps", goalgaps.gap_prompt(there["not_met"], module,
                                                   elines, code_map, nonce, brief, today))
        goals, opened, dropped = goalgaps.parse_gaps(reply, nonce, module,
                                                      code_map)
        tree, added, note = goalgaps.add_goals(tree, "1", goals)
        found["gaps"] = {"proposals": len(goals), "added": list(added),
                         "open": len(opened), "dropped": dropped,
                         "note": note}
        found["open_questions"].extend(opened)

        kept = state["proven"] if isinstance(state.get("proven"),
                                             dict) else {}
        prows, gap_goals, _asked = goalproven.register_rows(
            code_map, lambda prompt: _panel("proven", prompt), kind, kept)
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
        fixed = []
        refused_rows = []
        for prow in prows:
            if prow.get("refused") or prow.get("reason"):
                refused_rows.append(prow.get("reason")
                                    or ("refused:" + str(prow.get("refused"))))
        for goal in gap_goals:
            claim = _fix_area(goal.get("area"), files, nameset)
            if claim is None:
                dropped += 1
                continue
            fixed.append({"title": goal["title"], "aim": goal["aim"],
                          "area": claim,
                          "checks": list(goal.get("checks") or [])})
        tree, added_more, note_more = goalgaps.add_goals(tree, "1", fixed)
        found["proven"] = {"asked": _asked, "proposals": len(gap_goals),
                           "added": list(added_more), "dropped": dropped,
                           "refused": refused_rows, "note": note_more}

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

        findings = goalvet.vet_tree(tree, code_map, never=brief_never)
        passed, refused = [], {}
        for leaf_id in sorted(findings):
            bad = goalvet.refusals(findings[leaf_id])
            if not bad:
                passed.append(leaf_id)
                continue
            refused[leaf_id] = [word for word, _detail in bad]
            node = goaltree.node(tree, leaf_id)
            if node is not None and node.get("parent") is not None:
                tree = _drop(tree, leaf_id)
        found["vet"] = {"passed": passed, "refused": refused}
        passed_set = set(passed)

        vote_rows = []
        seen = set()
        kept_ids, dropped_vote, rules = [], {}, {}
        for leaf in goaltree.leaves(tree):
            if leaf.get("state") not in ("draft", "back"):
                continue
            leaf_id = leaf["id"]
            if leaf_id not in passed_set:
                continue
            cost = 0 if goalvote.text_hash(leaf) in seen else 2
            if calls["n"] + cost > max_asks:
                raise _Stop("bound")
            made, result = goalvote.vote_node(
                tree, leaf_id, code_map, names, _judge,
                vote_rows.append, seen=seen)
            tree = made
            rules[result["rule"]] = rules.get(result["rule"], 0) + 1
            if result["kept"]:
                kept_ids.append(leaf_id)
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
        _remember(state, goalevidence.ask_key(text, tree, gathered),
                  today, asked_today + calls["n"],
                  {prow["area"]: prow for prow in prows
                   if isinstance(prow, dict) and "area" in prow})
        _save_state(base, state)
        found["asks"] = calls["n"]
        found["line"] = _summary_line(found)
        return found
    except _Stop as stopped:
        found["asks"] = calls["n"]
        if tree is not None:
            try:
                goaltree.write(base, tree)
            except Exception:
                pass
        state["day"] = today
        state["asked_today"] = asked_today + calls["n"]
        try:
            _save_state(base, state)
        except Exception:
            pass
        found["stopped"] = stopped.word
        found["line"] = _summary_line(found)
        return found


def _remember(state, key, today, count, prows) -> None:
    keys = [key] + [k for k in state.get("asked_keys", []) if k != key]
    state["asked_keys"] = keys[:200]
    state["day"] = today
    state["asked_today"] = count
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
             "tree grow: split the draft nodes that claim more than "
             "one pull request holds, one area each.",
             "tree grow: vet every draft or back leaf before any "
             "judge; a refused leaf never reaches a judge.",
             "tree grow: ask judge: two judges vote on each surviving "
             "leaf; anything but two accepts drops the node.",
             "tree grow: mark the kept leaves vetted in forecast "
             "order and save the tree.",
             "tree grow: no queue, plan, build or publish."]
    return lines
