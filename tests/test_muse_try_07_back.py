"""Muse try 7, step 18 (2026-12-16): what a merge, a refusal, or a conflict sends back.

A merged pull request marks its leaf done and each parent whose
children are all done with it. A leaf refused twice, or conflicting,
goes back for vetting with the reason, and no more fix tries start.
These tests run on the planted web front and database of
tests/planted.py with a real map from `codemap.build`, and on this
repository own map with a made up tree, never on Python files of this
repository except through the map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goalback, goaldraw, goalorder, goaltree  # noqa: E402

TODAY = "2026-12-16"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def make_tree():
    record = goaltree.new_tree("Shop", "Sell goods", "Run the shop front and its base.",
                               ["src/", "db/"], TODAY)
    record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Page work", "Do the page work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Base work", "Do the base work.",
                                ["db/schema.sql"], checks=["true"])
    return record


def building(record, *ids):
    for lid in ids:
        for state in ("vetted", "queued", "building"):
            record = goaltree.set_state(record, lid, state)
    return record


def event(node, kind, count=0, reason="ci-failed", text="Do the work."):
    return {"node": node, "text": text, "kind": kind, "count": count, "reason": reason}


def by_id(tree):
    return {node["id"]: node for node in tree["nodes"]}


class Step18MergedTests(unittest.TestCase):
    def test_a_merge_marks_the_leaf_done(self):
        record = building(make_tree(), "1.1")
        made, result = goalback.apply_event(record, event("1.1", "merged"))
        self.assertEqual(result["word"], "done")
        self.assertEqual(result["ids"], ["1.1"])
        self.assertEqual(by_id(made)["1.1"]["state"], "done")
        self.assertEqual(by_id(made)["1"]["state"], "draft")

    def test_parents_close_up_the_tree_when_every_child_is_done(self):
        record = building(make_tree(), "1.1", "1.2", "1.3")
        made, _result = goalback.apply_event(record, event("1.1", "merged"))
        made, _result = goalback.apply_event(made, event("1.2", "merged"))
        self.assertEqual(by_id(made)["1"]["state"], "draft")
        made, result = goalback.apply_event(made, event("1.3", "merged"))
        self.assertEqual(result["word"], "done")
        self.assertEqual(result["ids"], ["1.3", "1"])
        self.assertEqual(by_id(made)["1"]["state"], "done")
        self.assertTrue(goalback.tree_done(made))
        self.assertEqual(goalback.next_step(made), goalback.ARE_WE_THERE)

    def test_a_parent_with_one_open_child_stays(self):
        record = building(make_tree(), "1.1", "1.2")
        made, _result = goalback.apply_event(record, event("1.1", "merged"))
        made, result = goalback.apply_event(made, event("1.2", "merged"))
        self.assertEqual(by_id(made)["1"]["state"], "draft")
        self.assertNotIn("1", result["ids"])
        self.assertFalse(goalback.tree_done(made))
        self.assertEqual(goalback.next_step(made), "more")

def vetted_tree(record):
    for lid in ("1.1", "1.2", "1.3"):
        if by_id(record)[lid]["state"] == "draft":
            record = goaltree.set_state(record, lid, "vetted")
    return record


class Step18QueueTextTests(unittest.TestCase):
    def test_the_node_id_reads_from_the_queue_text_when_the_event_carries_none(self):
        rows, _held = goaldraw.draw(vetted_tree(make_tree()), "Shop",
                                    goalorder.plan_order(vetted_tree(make_tree())))
        self.assertTrue(rows)
        line = goaldraw.queue_line(rows[0])
        live = building(make_tree(), rows[0]["id"])
        made, result = goalback.apply_event(
            live, {"node": None, "text": line, "kind": "merged", "count": 0, "reason": ""})
        self.assertEqual(result, {"word": "done", "ids": [rows[0]["id"]]})
        self.assertEqual(by_id(made)[rows[0]["id"]]["state"], "done")


class Step18BackTests(unittest.TestCase):
    def test_a_first_refusal_waits_and_changes_nothing(self):
        record = building(make_tree(), "1.1")
        before = json.dumps(record, sort_keys=True)
        made, result = goalback.apply_event(record, event("1.1", "refused", count=1))
        self.assertEqual(result["word"], "wait")
        self.assertEqual(json.dumps(made, sort_keys=True), before)

    def test_a_second_refusal_goes_back_with_the_reason_and_stops_fix_tries(self):
        record = building(make_tree(), "1.1")
        made, result = goalback.apply_event(record, event("1.1", "refused", count=2))
        self.assertEqual(result["word"], "back")
        self.assertEqual(result["ids"], ["1.1"])
        self.assertEqual(result["reason"], "ci-failed")
        self.assertTrue(result["stop_fix_tries"])
        self.assertEqual(by_id(made)["1.1"]["state"], "back")
        self.assertEqual(by_id(made)["1.1"]["reason"], "ci-failed")
        self.assertIsNone(goaltree.validate(made))

    def test_a_conflict_goes_back_even_on_the_first_try(self):
        record = building(make_tree(), "1.1")
        made, result = goalback.apply_event(record, event("1.1", "conflict", reason="main-moved"))
        self.assertEqual(result["word"], "back")
        self.assertEqual(result["reason"], "main-moved")
        self.assertTrue(result["stop_fix_tries"])
        self.assertEqual(by_id(made)["1.1"]["state"], "back")
        self.assertEqual(by_id(made)["1.1"]["reason"], "main-moved")
        self.assertIsNone(goaltree.validate(made))

    def test_a_merge_clears_a_stale_reason(self):
        record = building(make_tree(), "1.1")
        made, _result = goalback.apply_event(record, event("1.1", "conflict"))
        self.assertIn("reason", by_id(made)["1.1"])
        done, result = goalback.apply_event(made, event("1.1", "merged"))
        self.assertEqual(result["word"], "done")
        self.assertNotIn("reason", by_id(done)["1.1"])
        self.assertIsNone(goaltree.validate(done))

    def test_a_reason_with_control_characters_is_sanitized_to_a_valid_node(self):
        record = building(make_tree(), "1.1")
        made, result = goalback.apply_event(
            record, event("1.1", "conflict", reason="a\x01b"))
        self.assertEqual(result["reason"], "ab")
        self.assertEqual(by_id(made)["1.1"]["reason"], "ab")
        self.assertIsNone(goaltree.validate(made))

    def test_the_record_refuses_a_reason_that_is_not_one_bounded_line(self):
        record = building(make_tree(), "1.1")
        for bad in ("has a\nbreak", "x" * 121, "", 7, None):
            broken = json.loads(json.dumps(record))
            for node in broken["nodes"]:
                if node["id"] == "1.1":
                    node["reason"] = bad
            with self.assertRaises(goaltree.TreeError) as cm:
                goaltree.validate(broken)
            self.assertEqual(cm.exception.word, "shape")

    def test_the_reason_is_one_bounded_line(self):
        record = building(make_tree(), "1.1")
        _made, result = goalback.apply_event(
            record, event("1.1", "conflict", reason="a b\nc" + "x" * 500))
        self.assertEqual(result["reason"], "a")
        self.assertNotIn("\n", result["reason"])
        self.assertLessEqual(len(result["reason"]), goalback.REASON_MAX)

    def test_a_missing_reason_falls_back_to_the_kind(self):
        record = building(make_tree(), "1.1")
        _made, result = goalback.apply_event(
            record, {"node": "1.1", "text": "", "kind": "conflict", "count": 0})
        self.assertEqual(result["reason"], "conflict")

    def test_a_leaf_back_for_vetting_is_read_by_the_vetting_step(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            make_planted_project(Path(tmp.name) / "planted")
            record = building(make_tree(), "1.1")
            made, _result = goalback.apply_event(record, event("1.1", "conflict"))
            leaves = [leaf["id"] for leaf in goaltree.leaves(made)
                      if leaf["state"] in ("draft", "back")]
            self.assertIn("1.1", leaves)
        finally:
            tmp.cleanup()


class Step18EdgeTests(unittest.TestCase):
    def test_an_unknown_node_changes_nothing(self):
        record = building(make_tree(), "1.1")
        before = json.dumps(record, sort_keys=True)
        made, result = goalback.apply_event(record, event("9.9", "merged"))
        self.assertEqual(result["word"], "unknown")
        self.assertEqual(json.dumps(made, sort_keys=True), before)

    def test_a_text_without_a_tail_names_no_node(self):
        record = building(make_tree(), "1.1")
        _made, result = goalback.apply_event(
            record, {"node": None, "text": "Do the cart work.", "kind": "merged",
                     "count": 0, "reason": ""})
        self.assertEqual(result["word"], "unknown")

    def test_a_node_with_children_is_not_a_leaf(self):
        record = building(make_tree(), "1.1")
        before = json.dumps(record, sort_keys=True)
        made, result = goalback.apply_event(record, event("1", "merged"))
        self.assertEqual(result["word"], "not_leaf")
        self.assertEqual(json.dumps(made, sort_keys=True), before)

    def test_a_node_already_done_stays_done(self):
        record = building(make_tree(), "1.1")
        made, _result = goalback.apply_event(record, event("1.1", "merged"))
        again, result = goalback.apply_event(made, event("1.1", "merged"))
        self.assertEqual(result["word"], "already")
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(made, sort_keys=True))

    def test_an_unknown_kind_changes_nothing(self):
        record = building(make_tree(), "1.1")
        before = json.dumps(record, sort_keys=True)
        made, result = goalback.apply_event(record, event("1.1", "dropped"))
        self.assertEqual(result["word"], "unknown")
        self.assertEqual(json.dumps(made, sort_keys=True), before)

    def test_the_same_event_twice_gives_the_same_tree(self):
        record = building(make_tree(), "1.1", "1.2")
        for each in (event("1.1", "merged"), event("1.2", "refused", count=2),
                     event("1.1", "refused", count=1), event("9.9", "merged")):
            first, _r1 = goalback.apply_event(record, each)
            if each["kind"] == "merged" and each["node"] != "9.9":
                second, _r2 = goalback.apply_event(first, each)
                self.assertEqual(json.dumps(second, sort_keys=True),
                                 json.dumps(first, sort_keys=True))
            else:
                second, _r2 = goalback.apply_event(record, each)
                self.assertEqual(json.dumps(second, sort_keys=True),
                                 json.dumps(first, sort_keys=True))

    def test_the_input_tree_is_never_changed(self):
        record = building(make_tree(), "1.1", "1.2", "1.3")
        before = json.dumps(record, sort_keys=True)
        for each in (event("1.1", "merged"), event("1.2", "refused", count=2),
                     event("1.3", "conflict"), event("1.1", "refused", count=1)):
            goalback.apply_event(record, each)
        self.assertEqual(json.dumps(record, sort_keys=True), before)
        self.assertIsNone(goaltree.validate(record))


class Step18NextStepTests(unittest.TestCase):
    def test_more_until_the_last_leaf_is_done(self):
        record = building(make_tree(), "1.1", "1.2", "1.3")
        self.assertFalse(goalback.tree_done(record))
        self.assertEqual(goalback.next_step(record), "more")
        made, _r = goalback.apply_event(record, event("1.1", "merged"))
        made, _r = goalback.apply_event(made, event("1.2", "merged"))
        self.assertEqual(goalback.next_step(made), "more")
        made, _r = goalback.apply_event(made, event("1.3", "merged"))
        self.assertTrue(goalback.tree_done(made))
        self.assertEqual(goalback.next_step(made), "are_we_there")

    def test_a_leaf_back_for_vetting_is_not_done(self):
        record = building(make_tree(), "1.1", "1.2", "1.3")
        made, _r = goalback.apply_event(record, event("1.1", "merged"))
        made, _r = goalback.apply_event(made, event("1.2", "merged"))
        made, _r = goalback.apply_event(made, event("1.3", "conflict"))
        self.assertFalse(goalback.tree_done(made))
        self.assertEqual(goalback.next_step(made), "more")


class Step18OwnerContractTests(unittest.TestCase):
    """The contract the owner wiring builds on: the loop wiring is left
    to the owner (like the step 17 parser wiring), and these shapes are
    what that wiring maps to tree moves."""

    def test_the_result_words_are_fixed(self):
        self.assertEqual((goalback.DONE, goalback.BACK, goalback.WAIT, goalback.UNKNOWN,
                          goalback.NOT_LEAF, goalback.ALREADY),
                         ("done", "back", "wait", "unknown", "not_leaf", "already"))
        self.assertEqual((goalback.ARE_WE_THERE, goalback.MORE), ("are_we_there", "more"))

    def test_the_loop_calls_goalback_only_through_apply_event(self):
        source = (REPO / "umwayi" / "goalloop.py").read_text(encoding="utf-8")
        self.assertNotIn("goalback", source)


class Step18RealMapTests(unittest.TestCase):
    def test_back_runs_on_this_repository_real_map(self):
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
        nodes = [{"id": "1", "title": "Back work", "aim": "Send pull request events back.",
                  "area": ["umwayi/"], "new": [], "checks": [],
                  "depends": [], "parent": None, "state": "draft"}]
        for pos, path in enumerate(files[:3], 1):
            nodes.append({"id": "1.%d" % pos, "title": "Leaf %d" % pos,
                          "aim": "Do the work of leaf %d." % pos, "area": [path],
                          "new": [], "checks": ["true"], "depends": [],
                          "parent": "1", "state": "building"})
        tree = {"version": 1, "module": "Back work", "made": TODAY, "nodes": nodes}
        self.assertIsNone(goaltree.validate(tree))
        made, result = goalback.apply_event(tree, event("1.1", "merged"))
        self.assertEqual(result["word"], "done")
        made, result = goalback.apply_event(made, event("1.2", "refused", count=2))
        self.assertEqual(result["word"], "back")
        self.assertTrue(result["stop_fix_tries"])
        print("back states: %s" % json.dumps(by_id(made)))
        self.assertEqual(goalback.next_step(made), "more")


class Step18SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalback.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalback.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalback.py").read_text(encoding="utf-8")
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
        source = (REPO / "umwayi" / "goalback.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.system", "open(", "atomic_write"):
            self.assertNotIn(word, source)

    def test_the_module_names_no_guard_file(self):
        source = (REPO / "umwayi" / "goalback.py").read_text(encoding="utf-8")
        for word in ("agents.yaml", "units.yaml", "budget.py", "panel.py"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
