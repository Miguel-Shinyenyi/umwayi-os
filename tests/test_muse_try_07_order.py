"""Muse try 7, step 13 (2026-12-15): the conflict forecast and the order.

`umwayi/goalorder.py` orders the leaves of a goal tree from their claims
and depends lines: waves of leaves that may run side by side, pairs of
leaves that share a claim, free leaves and leaves blocked by a queued or
building leaf. `umwayi tree order` prints the waves, the pairs and the
blocked leaves. These tests run on the planted web front and database of
tests/planted.py, never on Python files and never on this repository own
tree, except one timing test that runs plan_order on this repository real
map with a tree of ten leaves.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import copy
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, goaltree, goalorder  # noqa: E402
from umwayi.goalorder import OrderError  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
PROBES = ("src/cart.ts", "db/schema.sql", "Cart work", "shop")


def make_tree():
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               ["src/", "db/"], TODAY)
    record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Cart page", "Do the page work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Base work", "Do the base work.",
                                ["db/schema.sql"], checks=["true"])
    return record


def wide_tree():
    """A hand made tree with ids past the width cap, to pin number order."""
    nodes = [{"id": "1", "title": "Root", "aim": "Hold the module.",
              "area": ["src/"], "new": [], "checks": [],
              "depends": [], "parent": None, "state": "draft"}]
    for num, area in ((2, "src/a.ts"), (3, "src/a.ts"), (10, "src/a.ts"),
                      (4, "db/schema.sql")):
        nodes.append({"id": f"1.{num}", "title": f"Leaf {num}", "aim": "Do the work.",
                      "area": [area], "new": [], "checks": ["true"],
                      "depends": [], "parent": "1", "state": "draft"})
    return {"version": 1, "module": "shop", "made": TODAY, "nodes": nodes}


def cycle_tree():
    """Three leaves on one claim where a depends line closes the loop."""
    record = wide_tree()
    made = copy.deepcopy(record)
    for node in made["nodes"]:
        if node["id"] == "1.2":
            node["depends"] = ["1.10"]
    return made


def shares(left, right):
    """A local overlap check, independent of the module under test: the
    same file, or a file under a folder claim."""
    for mine in left:
        for theirs in right:
            if mine == theirs:
                return True
            if mine.endswith("/") and theirs.startswith(mine):
                return True
            if theirs.endswith("/") and mine.startswith(theirs):
                return True
    return False


def by_id(tree):
    return {node["id"]: node for node in tree["nodes"]}


class Step13PlanTests(unittest.TestCase):
    def test_three_leaves_two_sharing_give_one_pair_and_one_free_leaf(self):
        plan = goalorder.plan_order(make_tree())
        self.assertEqual(plan["pairs"], [("1.1", "1.2")])
        self.assertEqual(plan["free"], ["1.3"])
        self.assertEqual(plan["blocked"], {})

    def test_id_order_puts_1_2_before_1_10(self):
        plan = goalorder.plan_order(wide_tree())
        self.assertEqual(plan["pairs"], [("1.2", "1.3"), ("1.2", "1.10"), ("1.3", "1.10")])
        self.assertEqual(plan["free"], ["1.4"])
        flat = [lid for wave in plan["waves"] for lid in wave]
        self.assertLess(flat.index("1.2"), flat.index("1.10"))

    def test_a_cycle_is_refused_with_the_fixed_word_and_line(self):
        with self.assertRaises(OrderError) as cm:
            goalorder.plan_order(cycle_tree())
        self.assertEqual(cm.exception.word, "cycle")
        self.assertEqual(str(cm.exception), goalorder.LINES["cycle"])
        for probe in PROBES:
            self.assertNotIn(probe, str(cm.exception))

    def test_an_empty_tree_is_refused_with_notree(self):
        for empty in (None, {}, {"nodes": []}):
            with self.assertRaises(OrderError) as cm:
                goalorder.plan_order(empty)
            self.assertEqual(cm.exception.word, "notree")
            self.assertEqual(str(cm.exception), goalorder.LINES["notree"])

    def test_a_leaf_sharing_a_claim_with_a_building_leaf_is_blocked(self):
        record = make_tree()
        record = goaltree.set_state(record, "1.2", "vetted")
        record = goaltree.set_state(record, "1.2", "queued")
        record = goaltree.set_state(record, "1.2", "building")
        plan = goalorder.plan_order(record)
        self.assertEqual(plan["blocked"], {"1.1": ["1.2"]})
        flat = [lid for wave in plan["waves"] for lid in wave]
        self.assertNotIn("1.1", flat)
        self.assertNotIn("1.2", flat)

    def test_a_wave_never_holds_two_leaves_that_share_a_claim(self):
        plan = goalorder.plan_order(make_tree())
        nodes = by_id(make_tree())
        for wave in plan["waves"]:
            for pos, left in enumerate(wave):
                for right in wave[pos + 1:]:
                    self.assertFalse(shares(nodes[left]["area"], nodes[right]["area"]),
                                     f"{left} and {right} share a claim in one wave")

    def test_depends_lines_set_the_order_between_sharing_leaves(self):
        record = make_tree()
        made = copy.deepcopy(record)
        for node in made["nodes"]:
            if node["id"] == "1.2":
                node["depends"] = ["1.1"]
        plan = goalorder.plan_order(made)
        self.assertEqual(plan["pairs"], [("1.1", "1.2")])
        flat = [lid for wave in plan["waves"] for lid in wave]
        self.assertLess(flat.index("1.1"), flat.index("1.2"))

    def test_forecast_names_the_clash_and_queue_order_flattens_waves(self):
        record = make_tree()
        self.assertEqual(goalorder.forecast(record),
                         {"1.1": ["1.2"], "1.2": ["1.1"], "1.3": []})
        plan = goalorder.plan_order(record)
        self.assertEqual(goalorder.queue_order(plan),
                         [lid for wave in plan["waves"] for lid in wave])

    def test_done_leaves_neither_block_nor_join_the_waves(self):
        record = make_tree()
        for step in ("vetted", "queued", "building", "done"):
            record = goaltree.set_state(record, "1.2", step)
        plan = goalorder.plan_order(record)
        self.assertEqual(plan["blocked"], {})
        flat = [lid for wave in plan["waves"] for lid in wave]
        self.assertNotIn("1.2", flat)
        self.assertIn("1.1", flat)


class Step13PlantedTests(unittest.TestCase):
    def test_order_runs_on_the_planted_project(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                       ["src/", "db/"], TODAY)
            record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                        ["src/cart.ts"], checks=["true"])
            record = goaltree.add_child(record, "1", "Cart type work", "Type the cart.",
                                        ["src/cart.ts"], checks=["true"])
            record = goaltree.add_child(record, "1", "Base work", "Do the base work.",
                                        ["db/schema.sql"], checks=["true"])
            goaltree.write(root, record)
            plan = goalorder.plan_order(goaltree.read(root))
            self.assertEqual(plan["pairs"], [("1.1", "1.2")])
            self.assertEqual(plan["free"], ["1.3"])
            commit_all(root, "hold the tree")
        finally:
            tmp.cleanup()

    def test_ten_leaves_on_the_real_map_order_in_under_a_second(self):
        code_map = codemap.build(REPO)
        files = []
        for area in code_map.get("areas", []):
            for entry in area.get("files", []):
                files.append(entry["path"])
                if len(files) >= 10:
                    break
            if len(files) >= 10:
                break
        self.assertGreaterEqual(len(files), 10)
        nodes = [{"id": "1", "title": "Root", "aim": "Hold the module.",
                  "area": [files[0]], "new": [], "checks": [],
                  "depends": [], "parent": None, "state": "draft"}]
        for pos, path in enumerate(files[:10], 1):
            nodes.append({"id": f"1.{pos}", "title": f"Leaf {pos}", "aim": "Do the work.",
                          "area": [path], "new": [], "checks": ["true"],
                          "depends": [], "parent": "1", "state": "draft"})
        tree = {"version": 1, "module": "shop", "made": TODAY, "nodes": nodes}
        start = time.monotonic()
        plan = goalorder.plan_order(tree)
        self.assertLess(time.monotonic() - start, 1.0)
        self.assertEqual(len(goalorder.queue_order(plan)), 10)


class Step13SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalorder.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalorder.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalorder.py").read_text(encoding="utf-8")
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


class Step13CommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        import subprocess
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root),
                               *argv], cwd=REPO, capture_output=True, text=True)

    def test_order_with_no_tree_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            shown = self.run_umwayi(tmp, "tree", "order")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "No tree yet.\n")

    def test_order_prints_waves_pairs_and_blocked_and_reads_only(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            goaltree.write(root, make_tree())
            before = goaltree.record_path(root).read_bytes()
            shown = self.run_umwayi(root, "tree", "order")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertIn("waves:\n", shown.stdout)
            self.assertIn("1.1 before 1.2\n", shown.stdout)
            self.assertIn("free: 1.3\n", shown.stdout)
            self.assertIn("blocked:\nnone\n", shown.stdout)
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)
            self.assertFalse((root / ".umwayi" / "code-map.json").exists())
        finally:
            tmp.cleanup()

    def test_order_refuses_a_cycle_with_exit_two(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                       ["src/", "db/"], TODAY)
            record = goaltree.add_child(record, "1", "A work", "Do A.",
                                        ["src/cart.ts"], checks=["true"])
            record = goaltree.add_child(record, "1", "B work", "Do B.",
                                        ["src/cart.ts"], checks=["true"])
            record = goaltree.add_child(record, "1", "C work", "Do C.",
                                        ["src/cart.ts"], checks=["true"])
            made = copy.deepcopy(record)
            for node in made["nodes"]:
                if node["id"] == "1.1":
                    node["depends"] = ["1.3"]
            goaltree.validate(made)
            goaltree.write(root, made)
            shown = self.run_umwayi(root, "tree", "order")
            self.assertEqual(shown.returncode, 2, shown.stdout)
            self.assertEqual(shown.stderr, f"umwayi: error: {goalorder.LINES['cycle']}\n")
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
