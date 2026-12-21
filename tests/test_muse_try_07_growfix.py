"""Muse try 7, grow fixes (2026-12-16): no proposal vanishes silently.

Item 1 groups proposals the tree cannot hold directly under
intermediate nodes by family then claim folder, with the rest over
capacity in the summary and the grow state file. Item 2 chains twice
leaves with depends and files owner leaves as open questions. Item 3
prints one line per stage. Item 4 asks the proven stage only for the
gaps areas and a few more by evidence. Item 5 counts only readable
asks toward the day.

These tests run on the planted web front and database of
tests/planted.py, and on this repository own map with a copy of the
215 fixture goals, never writing outside a temporary root. Standard
library and umwayi only.
"""

from __future__ import annotations

import ast
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import (  # noqa: E402
    codemap,
    goalgaps,
    goalgrow,
    goaltree,
    goalvet,
    panel,
)

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
AREA_RE = re.compile(r"The slice of the one area (.+)\. Lines")
NODE_RE = re.compile(r"The aim of node (\S+)")

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The front lists goods for sale.\n"
    "- The till counts the goods bought.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
)

MIXED_RULES = (
    "rules:\n"
    "  - id: locked-note-needs-owner\n"
    "    title: The locked note needs the owner\n"
    "    text: A builder writing the locked note needs the owner.\n"
    "    verdict: no\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [locked/notes.md]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: write_file\n"
)


def planted_root(extra=(), rules=None):
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    for rel, text in extra:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if rules is not None:
        (root / "rules.yaml").write_text(rules, encoding="utf-8")
    if extra or rules is not None:
        commit_all(root, "add the growfix fixtures")
    return tmp, root


def verdict_text(nonce, verdict="accept"):
    return ("read it\n%s %s %s" % (panel.TAG, nonce,
                                   json.dumps({"verdict": verdict,
                                               "codes": ["ok"],
                                               "line": "fits the slice"})))


class FakeAsk:
    """A made up panel: gaps lines are fixed, proven answers per area."""

    def __init__(self, gaps_lines, proven=None, empty_proven=()):
        self.gaps_lines = list(gaps_lines)
        self.proven = proven if proven is not None else {}
        self.empty_proven = set(empty_proven)
        self.calls = []

    def __call__(self, role, prompt):
        self.calls.append(role)
        match = NONCE_RE.search(prompt)
        nonce = match.group(1)
        head = "thinking first.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "\n".join(["row 1|no|||not yet",
                                     "row 2|no|||not yet"])
        if role == "gaps":
            return head + "\n".join(self.gaps_lines)
        if role == "proven":
            found = AREA_RE.search(prompt)
            area = found.group(1) if found else "?"
            if area in self.empty_proven:
                return "   \n "
            rows = self.proven.get(area, ())
            if rows is None:
                return ""
            lines = ["row|networking|a problem|a system|acknowledge|"
                     "today %s|%s|true" % (area, gap) for gap in rows]
            return head + "\n".join(lines)
        if role == "split":
            return head + "no split here"
        if role == "judge":
            return verdict_text(nonce)
        raise AssertionError("unknown role %r" % role)


def gap_line(title, area, check="true"):
    return ("goal|Shop front|%s|Do %s.|%s|%s|clear yes|"
            % (title, title.lower(), area, check))


def map_parts(code_map):
    files, names = {}, set()
    for entry in code_map.get("areas", ()):
        if not isinstance(entry, dict):
            continue
        name = entry.get("area")
        if isinstance(name, str) and name:
            names.add(name)
        for found in entry.get("files") or ():
            if isinstance(found, dict) and isinstance(found.get("path"), str):
                files[found["path"]] = found
    return files, names


class Item1GroupingTests(unittest.TestCase):
    def test_grouped_goals_hold_family_folders_and_leaves(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            files, names = map_parts(code_map)
            goals, fams = [], []
            for num in range(20):
                area = ["src/", "db/"][num % 2]
                goals.append({"title": "Work %02d" % num,
                              "aim": "Do work %02d." % num,
                              "area": area, "checks": ["true"]})
                fams.append(["networking", "databases"][num % 2])
            tree = goaltree.new_tree("Shop", "Sell goods.", "Run the shop.",
                                     goalgrow._root_area(code_map), TODAY)
            first, second = None, None
            for once in range(2):
                made, ids, over, note = goalgaps.place_grouped(
                    tree, "1", goals, fams)
                if once == 0:
                    first = made
                else:
                    second = made
            self.assertIsNone(goaltree.validate(first))
            self.assertEqual(first, second)
            self.assertEqual(len(ids), 20)
            self.assertEqual(over, [])
            self.assertEqual(note, "")
            kids_of_root = goaltree.children(first, "1")
            self.assertEqual(len(kids_of_root), 2)
            for family_node in kids_of_root:
                self.assertLessEqual(
                    len(goaltree.children(first, family_node["id"])), 7)
                for chunk in goaltree.children(first, family_node["id"]):
                    self.assertLessEqual(
                        len(goaltree.children(first, chunk["id"])), 7)
                    leaves = goaltree.children(first, chunk["id"])
                    self.assertTrue(leaves)
                    for leaf in leaves:
                        self.assertEqual(
                            goaltree.node(first, leaf["id"])["state"], "draft")
                        for claim in leaf["area"]:
                            self.assertTrue(goaltree.inside(
                                claim, chunk["area"]), claim)
                    for claim in chunk["area"]:
                        self.assertTrue(goaltree.inside(
                            claim, family_node["area"]), claim)
        finally:
            tmp.cleanup()

    def test_fixture_goals_land_in_a_valid_tree_or_backlog(self):
        with open(REPO / "tests" / "data" / "grow_real_goals.json",
                  encoding="utf-8") as handle:
            fixture = json.load(handle)
        code_map = codemap.build(REPO)
        files, names = map_parts(code_map)
        raws = fixture["goals"]
        fixed, lost = goalgrow._fixed_goals(raws, files, names)
        self.assertEqual(lost, 0)
        self.assertEqual(len(fixed), 215)
        fams = [goal.get("family") if isinstance(goal, dict) else ""
                for goal in raws]
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 goalgrow._root_area(code_map), TODAY)
        made, ids, over, _note = goalgaps.place_grouped(
            tree, "1", fixed, fams)
        self.assertIsNone(goaltree.validate(made))
        self.assertEqual(len(ids) + len(over), 215)
        self.assertEqual(len(goalgrow._push_backlog([], over)), len(over))

    def test_fixture_twice_pairs_chain_so_none_is_refused_twice(self):
        with open(REPO / "tests" / "data" / "grow_real_goals.json",
                  encoding="utf-8") as handle:
            fixture = json.load(handle)
        code_map = codemap.build(REPO)
        files, names = map_parts(code_map)
        fixed, lost = goalgrow._fixed_goals(fixture["goals"], files, names)
        self.assertEqual(lost, 0)
        fams = [goal.get("family") if isinstance(goal, dict) else ""
                for goal in fixture["goals"]]
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 goalgrow._root_area(code_map), TODAY)
        made, ids, _over, _note = goalgaps.place_grouped(
            tree, "1", fixed, fams)
        chained = goalgrow._chain_twice(made, code_map, ())
        self.assertIsNone(goaltree.validate(chained))
        findings = goalvet.vet_tree(chained, code_map)
        for leaf_id, found in findings.items():
            words = [word for word, _detail in found]
            self.assertNotIn("twice", words, leaf_id)

    def test_over_capacity_lands_in_summary_and_state(self):
        tmp, root = planted_root()
        try:
            gaps = [gap_line("Gap %d" % num, ["src/", "db/", "public/"][num % 3])
                    for num in range(7)]
            proven = {}
            for area in (".", "db", "go", "js", "public", "py", "src",
                         "tests/data"):
                proven[area] = ["Proven %s" % area]
            fake = FakeAsk(gaps, proven=proven)
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["gaps"]["added"],
                             ["1.%d" % num for num in range(1, 8)])
            self.assertEqual(found["proven"]["added"], [])
            self.assertEqual(found["proven"]["skipped"], 0)
            over = found["over_capacity"]
            self.assertEqual(len(over), 8)
            self.assertEqual(set(over),
                             {"Proven %s" % area for area in proven})
            state = json.loads(
                (root / ".umwayi" / "goal-grow.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(state["backlog"], over)
            self.assertEqual(
                found["line"].splitlines(),
                ["proposed 15", "fixed claims 15", "placed 7",
                 "over capacity 8 (width 8)", "proven skipped 0",
                 "vet passed 7",
                 "vet refused 0", "voted 7", "kept 7",
                 "excerpts off for first: the agents file could not be read",
                 "excerpts off for second: the agents file could not be read"])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
        finally:
            tmp.cleanup()

    def test_backlog_holds_at_most_300_titles(self):
        self.assertEqual(goalgrow._push_backlog([], []), [])
        self.assertEqual(goalgrow._push_backlog(["a", "a", "", None, "b"],
                                               ["b", "c"]),
                         ["a", "b", "c"])
        titles = ["title %d" % num for num in range(305)]
        kept = goalgrow._push_backlog(["old"], titles)
        self.assertEqual(len(kept), 300)
        self.assertEqual(kept[0], "old")
        self.assertEqual(kept[-1], "title 298")


class Item2VetRoutingTests(unittest.TestCase):
    def test_an_owner_leaf_becomes_an_open_question(self):
        tmp, root = planted_root(
            extra=[("locked/notes.md", "locked\n")], rules=MIXED_RULES)
        try:
            fake = FakeAsk([gap_line("Locked work", "locked/notes.md")])
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vet"]["refused"], {"1.1": ["owner"]})
            self.assertEqual(
                found["open_questions"],
                ["owner: Locked work claims locked/notes.md "
                 "which only the owner changes."])
            self.assertEqual(found["vetted"], [])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            self.assertEqual([node["id"] for node in tree["nodes"]], ["1"])
        finally:
            tmp.cleanup()

    def test_a_wrong_way_edge_is_left_alone(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = goaltree.new_tree("Shop", "Sell goods.", "Run the shop.",
                                     ["src/"], TODAY)
            tree = goaltree.add_child(tree, "1", "First work",
                                      "Do the first work.", ["src/"],
                                      checks=["true"])
            tree = goaltree.add_child(tree, "1", "Second work",
                                      "Do the second work.", ["src/cart.ts"],
                                      checks=["true"])
            tree = copy.deepcopy(tree)
            for item in tree["nodes"]:
                if item["id"] == "1.1":
                    item["depends"] = ["1.2"]
            goaltree.validate(tree)
            chained = goalgrow._chain_twice(tree, code_map, ())
            self.assertEqual(goaltree.node(chained, "1.1")["depends"],
                             ["1.2"])
            self.assertEqual(goaltree.node(chained, "1.2")["depends"], [])
            self.assertIsNone(goaltree.validate(chained))
            findings = goalvet.vet_tree(chained, code_map, which=None)
            for leaf_id, found in findings.items():
                words = [word for word, _detail in found]
                self.assertNotIn("twice", words, leaf_id)
        finally:
            tmp.cleanup()


class Item3StageLinesTests(unittest.TestCase):
    def test_dry_run_names_the_stage_words(self):
        tmp, root = planted_root()
        try:
            lines = goalgrow.dry_run(root)
            self.assertEqual(len(lines), 11)
            self.assertIn(
                "tree grow: proven asks only the areas the gaps goals "
                "claim and up to 12 more areas by evidence, the rest "
                "stay unasked.", lines)
            self.assertIn(
                "tree grow: the pass prints one line per stage with "
                "counts: proposed, fixed claims, placed, over capacity, "
                "proven skipped, vet passed, vet refused, voted, kept.",
                lines)
            self.assertTrue(any("ask there" in line for line in lines))
            self.assertTrue(any("ask judge" in line for line in lines))
            self.assertTrue(any("no queue" in line for line in lines))
        finally:
            tmp.cleanup()

    def test_a_full_pass_prints_nine_fixed_lines(self):
        tmp, root = planted_root()
        try:
            fake = FakeAsk([gap_line("Front lists goods", "src/"),
                            gap_line("Till counts goods", "db/")],
                           proven={".": [], "db": [], "go": [], "js": [],
                                   "public": [], "py": [], "src": [],
                                   "tests/data": []})
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            words = [line.split(" ")[0:2] for line in
                     found["line"].splitlines()]
            self.assertEqual(
                [first for first, _rest in words],
                ["proposed", "fixed", "placed", "over", "proven", "vet",
                 "vet", "voted", "kept", "excerpts", "excerpts"])
            self.assertEqual(
                [second for _first, second in words],
                ["2", "claims", "2", "capacity", "skipped", "passed",
                 "refused", "2", "2", "off", "off"])
        finally:
            tmp.cleanup()


class Item4ProvenChoiceTests(unittest.TestCase):
    def test_asks_equal_two_plus_the_chosen_areas(self):
        tmp, root = planted_root()
        try:
            fake = FakeAsk([gap_line("Front lists goods", "src/",
                                     check="no-such-command-xyz"),
                            gap_line("Till counts goods", "db/",
                                     check="no-such-command-xyz")],
                           proven={})
            found = goalgrow.grow(root, fake, TODAY, max_proven=1)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["proven"]["asked"], 3)
            self.assertEqual(found["asks"], 7)
            self.assertEqual(found["proven"]["skipped"], 5)
            self.assertIn("proven skipped 5", found["line"].splitlines())
        finally:
            tmp.cleanup()

    def test_proven_all_asks_every_area_with_files(self):
        tmp, root = planted_root()
        try:
            fake = FakeAsk([gap_line("Front lists goods", "src/",
                                     check="no-such-command-xyz"),
                            gap_line("Till counts goods", "db/",
                                     check="no-such-command-xyz")],
                           proven={})
            found = goalgrow.grow(root, fake, TODAY, proven_all=True)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["proven"]["asked"], 8)
            self.assertEqual(found["asks"], 12)
            self.assertEqual(found["proven"]["skipped"], 0)
        finally:
            tmp.cleanup()


class Item5DayCountTests(unittest.TestCase):
    def test_empty_replies_do_not_count_toward_the_day(self):
        tmp, root = planted_root()
        try:
            fake = FakeAsk([gap_line("Front lists goods", "src/",
                                     check="no-such-command-xyz"),
                            gap_line("Till counts goods", "db/",
                                     check="no-such-command-xyz")],
                           proven={}, empty_proven=("src", "db"))
            for area in (".", "go", "js", "public", "py", "tests/data"):
                fake.proven[area] = None
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "empty")
            self.assertEqual("\n".join(ln for ln in found["line"].splitlines() if not ln.startswith("Main goal pass:")),  # G-0414: the counts line follows the stop line
                             "stopped: proven (guide) answered nothing 3 times in a row\n"
                             "excerpts off for first: the agents file could not be read\n"
                             "excerpts off for second: the agents file could not be read")
            self.assertEqual(found["asks"], 5)
            state = json.loads(
                (root / ".umwayi" / "goal-grow.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(state["asked_today"], 2)
        finally:
            tmp.cleanup()


class GrowfixSourceTests(unittest.TestCase):
    def test_the_growfix_tests_use_only_the_standard_library_and_umwayi(self):
        source = (REPO / "tests" / "test_muse_try_07_growfix.py").read_text(
            encoding="utf-8")
        std = set(sys.stdlib_module_names)
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top in ("umwayi", "tests"),
                                name)

    def test_the_new_core_code_names_no_git_command_word(self):
        for name in ("goalgaps.py", "goalgrow.py"):
            source = (REPO / "umwayi" / name).read_text(encoding="utf-8")
            for word in HOST_WORDS + ("checkout", "rebase", "branch"):
                self.assertNotIn(word, source, name)


if __name__ == "__main__":
    unittest.main()
