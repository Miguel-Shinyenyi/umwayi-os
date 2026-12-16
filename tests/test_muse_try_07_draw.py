"""Muse try 7, step 17 (2026-12-16): drawing the queue from the vetted leaves.

Only vetted leaves of the current module are queued, in the forecast
order, and each row carries the node id in a machine tail the plan lane
reads back. A plan that names a file outside the node area is refused,
and so is a plan that drops a node check. These tests run on the
planted web front and database of tests/planted.py with a real map from
`codemap.build`, and on this repository own map with a made up tree,
never on Python files of this repository except through the map.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goaldraw, goalorder, goaltree, taskqueue  # noqa: E402

TODAY = "2026-12-16"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def make_tree():
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               ["src/", "db/"], TODAY)
    record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Page work", "Do the page work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Base work", "Do the base work.",
                                ["db/schema.sql"], checks=["true"])
    return record


def vetted(record, *ids):
    for lid in ids:
        record = goaltree.set_state(record, lid, "vetted")
    return record


def by_id(tree):
    return {node["id"]: node for node in tree["nodes"]}


class Step17DrawTests(unittest.TestCase):
    def test_only_vetted_leaves_of_the_module_are_drawn(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(record)
        rows, held = goaldraw.draw(record, "shop", plan)
        self.assertEqual([row["id"] for row in rows], ["1.1", "1.3", "1.2"])
        self.assertEqual(held, {})
        for row in rows:
            self.assertEqual(row["node"], row["id"])
            self.assertLessEqual(len(row["text"]), 200)
            self.assertNotIn("|", row["text"])
            self.assertNotIn("\n", row["text"])

    def test_draft_queued_done_and_parents_are_never_drawn(self):
        record = vetted(make_tree(), "1.1", "1.2")
        record = goaltree.set_state(record, "1.2", "queued")
        record = goaltree.add_child(record, "1.1", "Small work", "Do a small bit.",
                                    ["src/cart.ts"], checks=["true"])
        plan = goalorder.plan_order(record)
        rows, held = goaldraw.draw(record, "shop", plan)
        self.assertEqual([row["id"] for row in rows], [])
        self.assertEqual(held, {})

    def test_queued_ids_are_skipped(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(record)
        rows, _held = goaldraw.draw(record, "shop", plan, queued_ids=["1.1"])
        self.assertEqual([row["id"] for row in rows], ["1.3", "1.2"])

    def test_at_most_n_rows_at_a_time(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(record)
        rows, held = goaldraw.draw(record, "shop", plan, limit=2)
        self.assertEqual([row["id"] for row in rows], ["1.1", "1.3"])
        self.assertEqual(held, {})

    def test_a_leaf_whose_depends_are_not_done_is_held_back(self):
        record = make_tree()
        made = copy.deepcopy(record)
        for node in made["nodes"]:
            if node["id"] == "1.2":
                node["depends"] = ["1.1"]
        goaltree.validate(made)
        made = vetted(made, "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(made)
        rows, held = goaldraw.draw(made, "shop", plan)
        self.assertNotIn("1.2", [row["id"] for row in rows])
        self.assertEqual(held.get("1.2"), "depends")
        for step in ("queued", "building", "done"):
            made = goaltree.set_state(made, "1.1", step)
        rows, held = goaldraw.draw(made, "shop", plan)
        self.assertIn("1.2", [row["id"] for row in rows])
        self.assertEqual(held, {})

    def test_a_tree_of_another_module_draws_nothing(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(record)
        self.assertEqual(goaldraw.draw(record, "other module", plan), ([], {}))

    def test_the_input_tree_is_never_changed(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        before = json.dumps(record, sort_keys=True)
        plan = goalorder.plan_order(record)
        goaldraw.draw(record, "shop", plan, queued_ids=["1.1"], limit=1)
        self.assertEqual(json.dumps(record, sort_keys=True), before)

    def test_a_forecast_dict_also_gives_the_order(self):
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        rows, _held = goaldraw.draw(record, "shop", goalorder.forecast(record))
        self.assertEqual([row["id"] for row in rows], ["1.1", "1.2", "1.3"])


class Step17PlanLaneTests(unittest.TestCase):
    """Q-0736: a drawn row is taken by the plan lane of the module."""

    def test_a_drawn_row_is_accepted_by_row_of_module(self):
        from types import SimpleNamespace
        from umwayi import goal as goallane
        record = vetted(make_tree(), "1.1", "1.2", "1.3")
        plan = goalorder.plan_order(record)
        rows, _held = goaldraw.draw(record, "shop", plan)
        self.assertTrue(rows)
        for row in rows:
            self.assertTrue(row["title"].startswith("shop:"), row["title"])
            self.assertLessEqual(len(row["title"]), 200)
            self.assertNotIn("|", row["title"])
            self.assertNotIn("\n", row["title"])
            queued = SimpleNamespace(title=row["title"], recommendation=goaldraw.queue_line(row))
            self.assertTrue(goallane._row_of_module(queued, "shop"), row)
            self.assertEqual(goaldraw.node_of(queued.recommendation), row["id"])

    def test_a_two_word_module_marks_with_its_first_word(self):
        from types import SimpleNamespace
        from umwayi import goal as goallane
        record = goaltree.new_tree("Shop front", "Sell goods", "Run the shop front.",
                                   ["src/"], TODAY)
        record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                    ["src/cart.ts"], checks=["true"])
        record = goaltree.set_state(record, "1.1", "vetted")
        plan = goalorder.plan_order(record)
        rows, _held = goaldraw.draw(record, "Shop front", plan)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["title"].startswith("Shop:"), rows[0]["title"])
        queued = SimpleNamespace(title=rows[0]["title"], recommendation=goaldraw.queue_line(rows[0]))
        self.assertTrue(goallane._row_of_module(queued, "Shop front"), rows[0])

    def test_a_title_with_the_mark_already_is_not_marked_twice(self):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                   ["src/"], TODAY)
        record = goaltree.add_child(record, "1", "shop: special work", "Do the special work.",
                                    ["src/cart.ts"], checks=["true"])
        record = goaltree.set_state(record, "1.1", "vetted")
        plan = goalorder.plan_order(record)
        rows, _held = goaldraw.draw(record, "shop", plan)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "shop: special work")


class Step17TailTests(unittest.TestCase):
    def test_the_tail_round_trips(self):
        record = vetted(make_tree(), "1.1")
        plan = goalorder.plan_order(record)
        rows, _held = goaldraw.draw(record, "shop", plan)
        line = goaldraw.queue_line(rows[0])
        self.assertTrue(line.endswith("[node 1.1]"))
        self.assertEqual(goaldraw.node_of(line), "1.1")

    def test_a_text_without_a_tail_reads_as_none(self):
        self.assertIsNone(goaldraw.node_of("Do the cart work."))
        self.assertIsNone(goaldraw.node_of(""))
        self.assertIsNone(goaldraw.node_of(None))
        self.assertIsNone(goaldraw.node_of("A note [node ] with an empty tail."))

    def test_the_tail_survives_the_queue_writer(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            record = vetted(make_tree(), "1.1")
            plan = goalorder.plan_order(record)
            rows, _held = goaldraw.draw(record, "shop", plan)
            row = taskqueue.add(root, "task", rows[0]["title"],
                                goaldraw.queue_line(rows[0]), TODAY)
            back = taskqueue.list_rows(root)[0]
            self.assertEqual(back, row)
            self.assertEqual(goaldraw.node_of(back.recommendation), "1.1")
        finally:
            tmp.cleanup()


class Step17LimitsTests(unittest.TestCase):
    def test_plan_limits_returns_copies_of_area_and_checks(self):
        record = vetted(make_tree(), "1.1")
        limits = goaldraw.plan_limits(record, "1.1")
        self.assertEqual(limits, {"area": ["src/cart.ts"], "checks": ["true"]})
        limits["area"].append("db/schema.sql")
        limits["checks"].append("false")
        self.assertEqual(goaltree.node(record, "1.1")["area"], ["src/cart.ts"])
        with self.assertRaises(ValueError):
            goaldraw.plan_limits(record, "9.9")

    def test_a_plan_inside_the_area_with_every_check_passes(self):
        record = vetted(make_tree(), "1.1")
        limits = goaldraw.plan_limits(record, "1.1")
        self.assertIsNone(goaldraw.refuse_plan(["src/cart.ts"], ["true"], limits))

    def test_a_file_outside_the_area_is_refused_naming_the_first_file(self):
        record = vetted(make_tree(), "1.1")
        limits = goaldraw.plan_limits(record, "1.1")
        line = goaldraw.refuse_plan(["src/cart.ts", "db/schema.sql"], ["true"], limits)
        self.assertTrue(line.startswith("refused: "))
        self.assertIn("db/schema.sql", line)
        self.assertNotIn("src/cart.ts", line)
        folder_limits = {"area": ["src/"], "checks": ["true"]}
        self.assertIsNone(goaldraw.refuse_plan(["src/cart.ts"], ["true"], folder_limits))
        self.assertIsNotNone(goaldraw.refuse_plan(["db/schema.sql"], ["true"], folder_limits))

    def test_dropped_checks_are_refused_with_the_second_fixed_line(self):
        record = vetted(make_tree(), "1.1")
        limits = goaldraw.plan_limits(record, "1.1")
        line = goaldraw.refuse_plan(["src/cart.ts"], ["something else"], limits)
        self.assertEqual(line, goaldraw.DROPPED_LINE)
        self.assertTrue(line.startswith("refused: "))
        self.assertNotEqual(line, goaldraw.refuse_plan(["db/x.sql"], ["true"], limits))


class Step17OwnerContractTests(unittest.TestCase):
    """The contract the owner wiring builds on: the parser change is left
    to the owner (the committed purity test pins the parser imports to
    five standard modules, so it cannot use refuse_plan), and these
    shapes are what that change maps to its two new words."""

    def test_the_outside_line_is_fixed_apart_from_the_file_name(self):
        record = vetted(make_tree(), "1.1")
        limits = goaldraw.plan_limits(record, "1.1")
        line = goaldraw.refuse_plan(["db/schema.sql"], ["true"], limits)
        self.assertTrue(line.startswith(goaldraw.OUTSIDE_PREFIX))
        self.assertTrue(line.endswith("db/schema.sql"))

    def test_the_dropped_checks_line_is_one_fixed_line(self):
        self.assertTrue(goaldraw.DROPPED_LINE.startswith("refused: "))
        self.assertNotIn(":", goaldraw.DROPPED_LINE[len("refused: "):])

    def test_the_parser_takes_no_limits_argument(self):
        import inspect
        from umwayi import goalpacket
        self.assertNotIn("limits", inspect.signature(goalpacket.parse_plan).parameters)


class Step17RealMapTests(unittest.TestCase):
    def test_draw_runs_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        files = []
        for area in code_map.get("areas", []):
            for entry in area.get("files", []):
                if entry["path"].startswith("umwayi/goal") and entry["path"].endswith(".py"):
                    files.append(entry["path"])
                if len(files) >= 3:
                    break
            if len(files) >= 3:
                break
        self.assertGreaterEqual(len(files), 3)
        nodes = [{"id": "1", "title": "Queue work", "aim": "Queue the vetted leaves.",
                  "area": ["umwayi/"], "new": [], "checks": [], "depends": [],
                  "parent": None, "state": "draft"}]
        for pos, path in enumerate(files[:3], 1):
            nodes.append({"id": "1.%d" % pos, "title": "Leaf %d" % pos,
                          "aim": "Do the work of leaf %d." % pos, "area": [path],
                          "new": [], "checks": ["true"], "depends": [],
                          "parent": "1", "state": "vetted"})
        tree = {"version": 1, "module": "Queue work", "made": TODAY, "nodes": nodes}
        self.assertIsNone(goaltree.validate(tree))
        plan = goalorder.plan_order(tree)
        rows, held = goaldraw.draw(tree, "Queue work", plan, limit=2)
        self.assertEqual([row["id"] for row in rows], ["1.1", "1.2"])
        self.assertEqual(held, {})
        self.assertEqual(goaldraw.node_of(goaldraw.queue_line(rows[0])), "1.1")
        print("draw rows: %s" % json.dumps(rows))


class Step17SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goaldraw.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goaldraw.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goaldraw.py").read_text(encoding="utf-8")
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
        for each in ast.walk(parsed):
            if isinstance(each, ast.ImportFrom) and each.level == 0:
                self.assertNotEqual((each.module or "").split(".")[0], "deploy")

    def test_the_module_writes_nothing_and_starts_no_helper(self):
        source = (REPO / "umwayi" / "goaldraw.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.system", "open(", "atomic_write"):
            self.assertNotIn(word, source)

    def test_the_module_names_no_guard_file(self):
        source = (REPO / "umwayi" / "goaldraw.py").read_text(encoding="utf-8")
        for word in ("agents.yaml", "units.yaml", "budget.py", "panel.py"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
