"""Muse try 7, integration A (2026-12-16): one grow pass to a vetted tree.

`umwayi/goalgrow.py` runs one pass in order: code map (1), are we
there yet (5), evidence (8), what else is needed (6), what would make
it flawless (7), split what is too large (9), the deterministic vet
(11) before any judge, one panel vote per surviving leaf (10),
integrity checks attached (12), kept leaves marked vetted in forecast
order (13). Then the tree is saved and a summary record is returned.

These tests run on the planted web front and database of
tests/planted.py with a real map from `codemap.build`, a main goal
file with two lines not met, and fake answers in the real formats
each module parses. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import cli, goaltree, goalgrow, panel  # noqa: E402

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

GAP_LINES = [
    "goal|Shop front|Front lists goods|Show the goods on the front.|"
    "src/|true|clear yes|",
    "goal|Shop front|Till counts goods|Count the goods at the till.|"
    "db/|true|clear yes|",
]

FAMILIES = ("networking", "operating systems", "databases",
            "version control and merge queues",
            "build systems and package managers")
FIRST_MECH = {"networking": "acknowledge",
              "operating systems": "scheduling",
              "databases": "write ahead log",
              "version control and merge queues": "version control",
              "build systems and package managers": "build systems"}


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    return tmp, root


def verdict_text(nonce, verdict, codes, line):
    return ("read it\n%s %s %s" % (panel.TAG, nonce,
                                   json.dumps({"verdict": verdict,
                                               "codes": codes,
                                               "line": line})))


class FakePanel:
    """A made up panel: dispatches on the grow role with fixed answers."""

    def __init__(self, gaps_lines=None, proven_area=None, judge=None):
        self.gaps_lines = list(gaps_lines) if gaps_lines is not None \
            else list(GAP_LINES)
        self.proven_area = proven_area
        self.judge = judge or {}
        self.calls = []
        self.judge_calls = []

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
            if area != self.proven_area:
                return head
            lines = ["row|networking|lost notes|a ledger|acknowledge|"
                     "kept local|Open the till log to every buyer.|true"]
            for family in FAMILIES[1:]:
                lines.append("row|%s|kept steady|a ledger|%s|kept local|"
                             "none|no gap here" % (family,
                                                   FIRST_MECH[family]))
            return head + "\n".join(lines)
        if role == "judge":
            found = NODE_RE.search(prompt)
            node = found.group(1) if found else "?"
            self.judge_calls.append(node)
            want = self.judge.get(node, "accept")
            if want == "accept":
                return verdict_text(nonce, "accept", ["ok"],
                                    "fits the slice")
            if want == "reject":
                return verdict_text(nonce, "reject", ["scope"],
                                    "names a file outside")
            if want == "raise":
                raise TimeoutError("the judge timed out")
            return "no verdict here"
        raise AssertionError("unknown role %r" % role)


class StepGrowPassTests(unittest.TestCase):
    def test_full_pass_vets_three_leaves_in_forecast_order(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(proven_area="public")
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["there"]["not_met"], 2)
            self.assertEqual(found["gaps"]["added"], ["1.1", "1.2"])
            self.assertEqual(found["proven"]["added"], ["1.3"])
            self.assertEqual(found["vet"]["passed"], ["1.1", "1.2", "1.3"])
            self.assertEqual(found["vote"]["kept"], ["1.1", "1.2", "1.3"])
            self.assertEqual(found["vetted"], ["1.1", "1.2", "1.3"])
            self.assertEqual(found["order"], ["1.1", "1.2", "1.3"])
            self.assertEqual(found["open_questions"], [])
            self.assertEqual(found["asks"], 1 + 1 + 8 + 6)
            self.assertEqual(set(found["integrity"]), {"1.1", "1.2",
                                                       "1.3"})
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            states = {node["id"]: node["state"] for node in tree["nodes"]}
            self.assertEqual(states, {"1": "draft", "1.1": "vetted",
                                      "1.2": "vetted", "1.3": "vetted"})
        finally:
            tmp.cleanup()

    def test_twice_leaves_are_chained_and_then_pass(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(gaps_lines=[
                "goal|Shop front|Front work|Do the front work.|src/|"
                "true|clear yes|",
                "goal|Shop front|Front file|Do one front file.|"
                "src/cart.ts|true|clear yes|",
            ], proven_area=None)
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vet"]["refused"], {})
            self.assertEqual(found["vet"]["passed"], ["1.1", "1.2"])
            self.assertEqual(sorted(set(fake.judge_calls)), ["1.1", "1.2"])
            self.assertEqual(found["vetted"], ["1.1", "1.2"])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            self.assertEqual(goaltree.node(tree, "1.2")["depends"], ["1.1"])
            self.assertEqual(goaltree.node(tree, "1.1")["depends"], [])
        finally:
            tmp.cleanup()

    def test_reject_keeps_no_node(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(proven_area="public",
                             judge={"1.2": "reject"})
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vote"]["kept"], ["1.1", "1.3"])
            self.assertIn("1.2", found["vote"]["dropped"])
            self.assertEqual(found["vetted"], ["1.1", "1.3"])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            self.assertNotIn("1.2", [node["id"]
                                     for node in tree["nodes"]])
        finally:
            tmp.cleanup()

    def test_judge_error_keeps_no_node(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(proven_area="public",
                             judge={"1.3": "raise"})
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vote"]["kept"], ["1.1", "1.2"])
            self.assertIn("1.3", found["vote"]["dropped"])
            self.assertEqual(found["vetted"], ["1.1", "1.2"])
        finally:
            tmp.cleanup()


class StepGrowIdempotentTests(unittest.TestCase):
    def test_second_identical_pass_asks_nothing(self):
        tmp, root = planted_root()
        try:
            first = FakePanel(proven_area="public")
            found = goalgrow.grow(root, first, TODAY)
            self.assertEqual(found["stopped"], "")

            def _boom(role, prompt):
                raise AssertionError("no ask runs on a repeat pass")

            again = goalgrow.grow(root, _boom, TODAY)
            self.assertEqual(again["stopped"], "same")
            self.assertEqual(again["asks"], 0)
            self.assertEqual(again["vetted"], [])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
        finally:
            tmp.cleanup()

    def test_all_met_adds_nothing_and_asks_no_further(self):
        tmp, root = planted_root()
        try:
            calls = []

            def _ask(role, prompt):
                calls.append(role)
                match = NONCE_RE.search(prompt)
                nonce = match.group(1)
                return ("thinking.\nNonce: %s\n"
                        "row 1|yes|src/app.ts|true|the front lists goods\n"
                        "row 2|yes|db/schema.sql|true|the till counts goods"
                        % nonce)

            found = goalgrow.grow(root, _ask, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["there"]["met"], 2)
            self.assertEqual(calls, ["there"])
            self.assertEqual(found["vetted"], [])
            self.assertIsNone(goaltree.read(root))
        finally:
            tmp.cleanup()

    def test_ask_that_raises_leaves_a_valid_tree(self):
        tmp, root = planted_root()
        try:
            def _ask(role, prompt):
                raise RuntimeError("the panel is down")

            found = goalgrow.grow(root, _ask, TODAY)
            self.assertEqual(found["stopped"], "error")
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
        finally:
            tmp.cleanup()

    def test_bound_on_asks_stops_the_pass(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(proven_area="public")
            found = goalgrow.grow(root, fake, TODAY, max_asks=3)
            self.assertEqual(found["stopped"], "bound")
            self.assertEqual(found["asks"], 3)
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
        finally:
            tmp.cleanup()


class StepGrowCommandTests(unittest.TestCase):
    def test_dry_run_writes_nothing(self):
        tmp, root = planted_root()
        try:
            before = set()
            for base, _dirs, files in os.walk(root):
                for name in files:
                    before.add(str(Path(base, name)))
            lines = goalgrow.dry_run(root)
            self.assertTrue(any("ask there" in line for line in lines))
            self.assertTrue(any("ask judge" in line for line in lines))
            self.assertTrue(any("no queue" in line for line in lines))
            after = set()
            for base, _dirs, files in os.walk(root):
                for name in files:
                    after.add(str(Path(base, name)))
            self.assertEqual(before, after)
        finally:
            tmp.cleanup()

    def test_tree_grow_dry_run_through_the_command(self):
        tmp, root = planted_root()
        try:
            out = io.StringIO()
            code = cli.main(["--root", str(root), "tree", "grow",
                             "--dry-run"], out=out)
            self.assertEqual(code, 0)
            self.assertIn("ask there", out.getvalue())
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()


class StepGrowRefusedLineTests(unittest.TestCase):
    def test_stage_lines_name_each_refused_leaf(self):
        found = {"gaps": {"proposals": 1, "fixed": 1, "added": ["1.1"]},
                 "proven": {"proposals": 0, "fixed": 0, "added": [],
                            "skipped": 0},
                 "vet": {"passed": [],
                         "refused": {"1.1": ["nocheck"]},
                         "titles": {"1.1": "Cart work with a very long title that runs past the sixty character bound"}},
                 "vote": {"kept": [], "dropped": {}},
                 "over_capacity": []}
        lines = goalgrow._stage_lines(found)
        self.assertIn("vet refused 1 (nocheck 1)", lines)
        pos = lines.index("vet refused 1 (nocheck 1)")
        self.assertEqual(lines[pos + 1],
                         "refused: Cart work with a very long title that runs past the sixty ch (nocheck)")
        self.assertTrue(all("\n" not in line and '"' not in line and "'" not in line
                            for line in lines))

    def test_a_pass_prints_one_refused_line_per_nocheck_leaf(self):
        tmp, root = planted_root()
        try:
            fake = FakePanel(gaps_lines=[
                "goal|Shop front|Front work|Do the front work.|src/|"
                "A sentence with no command|clear yes|",
            ], proven_area=None)
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vet"]["passed"], [])
            self.assertIn("1.1", found["vet"]["refused"])
            refused_lines = [line for line in found["line"].splitlines()
                             if line.startswith("refused: ")]
            self.assertEqual(refused_lines, ["refused: Front work (nocheck)"])
        finally:
            tmp.cleanup()


class StepGrowOwnerFileTests(unittest.TestCase):
    def test_a_leaf_claiming_only_an_owner_file_never_reaches_the_tree(self):
        from umwayi import goalpacket
        from tests.planted import commit_all
        self.assertIn("queue.md", goalpacket.PROTECTED)
        tmp, root = planted_root()
        try:
            (root / "queue.md").write_text("# Queue\n", encoding="utf-8")
            commit_all(root, "add the queue file")
            fake = FakePanel(gaps_lines=[
                "goal|Shop front|Queue work|Tend the queue.|queue.md|"
                "true|clear yes|",
                "goal|Shop front|Front work|Do the front work.|src/|"
                "true|clear yes|",
            ], proven_area=None)
            found = goalgrow.grow(root, fake, TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertIn("1.1", found["vet"]["refused"])
            self.assertEqual(found["vet"]["refused"]["1.1"], ["owner"])
            self.assertTrue(any(line.startswith("owner: Queue work claims queue.md")
                                for line in found["open_questions"]))
            tree = goaltree.read(root)
            areas = [node.get("area") for node in tree["nodes"]]
            self.assertNotIn(["queue.md"], areas)
            self.assertIn("1.2", found["vetted"])
        finally:
            tmp.cleanup()


class StepGrowEmptyTests(unittest.TestCase):
    def test_three_empty_replies_in_a_row_stop_the_pass(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, lambda role, prompt: "", TODAY)
            self.assertEqual(found["stopped"], "empty")
            self.assertEqual("\n".join(ln for ln in found["line"].splitlines() if not ln.startswith("Main goal pass:")),  # G-0414: the counts line follows the stop line
                             "stopped: proven (guide) answered nothing 3 times in a row\n"
                             "excerpts off for first: the agents file could not be read\n"
                             "excerpts off for second: the agents file could not be read")
        finally:
            tmp.cleanup()

    def test_no_vote_means_the_asked_key_is_not_recorded(self):
        import json
        tmp, root = planted_root()
        try:
            fake = FakePanel(gaps_lines=[
                "goal|Shop front|Front work|Do the front work.|src/|"
                "A sentence with no command|clear yes|",
            ], proven_area=None)
            found = goalgrow.grow(root, fake, TODAY, max_per_day=32)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vote"]["kept"], [])
            self.assertEqual(found["vote"]["dropped"], {})
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(
                encoding="utf-8"))
            self.assertEqual(state["asked_keys"], [])
            calls = []
            fake2 = FakePanel(gaps_lines=fake.gaps_lines, proven_area=None)
            orig = fake2.__call__

            def _count(role, prompt):
                calls.append(role)
                return orig(role, prompt)

            again = goalgrow.grow(root, _count, TODAY, max_per_day=32)
            self.assertNotEqual(again["stopped"], "same")
            self.assertTrue(calls)
        finally:
            tmp.cleanup()


class StepGrowSourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalgrow.py").read_text(
            encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalgrow.py").read_text(
            encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(
            self):
        source = (REPO / "umwayi" / "goalgrow.py").read_text(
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
                self.assertTrue(top in std or top == "umwayi", name)


if __name__ == "__main__":
    unittest.main()
