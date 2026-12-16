"""Muse try 7, step 3 (2026-12-15): the tree of goals of the current module.

`umwayi/goaltree.py` holds one record per goal root: version, module, made
and nodes, with one fixed refusal word per rule. `umwayi tree show` prints
it, indented, one line per node. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import goaltree  # noqa: E402
from umwayi.goaltree import TreeError  # noqa: E402

TODAY = "2026-12-15"
PROBES = ("src/", "db/", "src/cart.ts", "Sell goods", "Front", "shop")


def base():
    return goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             ["src/", "db/"], TODAY)


def check(test, record, word):
    with test.assertRaises(TreeError) as cm:
        goaltree.validate(record)
    test.assertEqual(cm.exception.word, word)
    test.assertEqual(str(cm.exception), goaltree.LINES[word])
    for probe in PROBES:
        test.assertNotIn(probe, str(cm.exception))


def at_state(state):
    """A one node record with the root driven to the named state."""
    path = {"draft": [],
            "vetted": ["vetted"],
            "queued": ["vetted", "queued"],
            "building": ["vetted", "queued", "building"],
            "done": ["vetted", "queued", "building", "done"],
            "back": ["vetted", "queued", "back"]}[state]
    record = base()
    for step in path:
        record = goaltree.set_state(record, "1", step)
    return record


class Step03WordTests(unittest.TestCase):
    def test_shape_for_an_extra_key(self):
        record = base()
        record["nodes"][0]["extra"] = 1
        check(self, record, "shape")

    def test_shape_for_a_bad_claim(self):
        record = base()
        record["nodes"][0]["area"] = ["../outside/"]
        check(self, record, "shape")

    def test_shape_for_a_duplicate_id(self):
        record = base()
        record["nodes"].append(copy.deepcopy(record["nodes"][0]))
        check(self, record, "shape")

    def test_shape_for_a_missing_parent(self):
        record = base()
        record["nodes"].append({"id": "1.1", "title": "Front", "aim": "The front.",
                                "area": ["src/"], "new": [], "checks": [],
                                "depends": [], "parent": "1.9", "state": "draft"})
        check(self, record, "shape")

    def test_shape_for_two_roots(self):
        first = base()["nodes"][0]
        second = copy.deepcopy(first)
        second["id"] = "2"
        check(self, {"version": 1, "module": "shop", "made": TODAY,
                     "nodes": [first, second]}, "shape")

    def test_shape_for_an_unknown_version(self):
        record = base()
        record["version"] = 2
        check(self, record, "shape")

    def test_depth_for_a_fifth_level(self):
        record = base()
        for parent in ("1", "1.1", "1.1.1"):
            record = goaltree.add_child(record, parent, "Kid", "Aim.", ["src/"])
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1.1.1.1", "Kid", "Aim.", ["src/"])
        self.assertEqual(cm.exception.word, "depth")
        self.assertEqual(str(cm.exception), goaltree.LINES["depth"])

    def test_width_for_an_eighth_child(self):
        record = base()
        for n in range(7):
            record = goaltree.add_child(record, "1", "Kid %d" % n, "Aim.", ["src/"])
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1", "Kid 7", "Aim.", ["src/"])
        self.assertEqual(cm.exception.word, "width")
        self.assertEqual(str(cm.exception), goaltree.LINES["width"])

    def test_outside_for_a_claim_beside_the_parent(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1.1", "Base", "The base.", ["db/schema.sql"])
        self.assertEqual(cm.exception.word, "outside")
        self.assertEqual(str(cm.exception), goaltree.LINES["outside"])

    def test_depends_for_an_unknown_id(self):
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(base(), "1", "Front", "The front.", ["src/"],
                               depends=["1.9"])
        self.assertEqual(cm.exception.word, "depends")
        self.assertEqual(str(cm.exception), goaltree.LINES["depends"])

    def test_state_for_a_move_off_the_table(self):
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(base(), "1", "building")
        self.assertEqual(cm.exception.word, "state")
        self.assertEqual(str(cm.exception), goaltree.LINES["state"])

    def full_tree(self, aim_len=2000, check_count=8, check_len=300):
        """A valid record with the full tree: 1 root, 7 children, 49
        grandchildren and 343 great-grandchildren, 400 nodes in all."""
        nodes = [{
            "id": "1", "title": "T" * 120, "aim": "A" * aim_len,
            "area": ["src/", "db/"], "new": [], "checks": ["C" * check_len] * check_count,
            "depends": [], "parent": None, "state": "draft"}]
        for i in range(1, 8):
            nodes.append({
                "id": "1.%d" % i, "title": "T" * 120, "aim": "A" * aim_len,
                "area": ["src/"], "new": [], "checks": ["C" * check_len] * check_count,
                "depends": [], "parent": "1", "state": "draft"})
            for j in range(1, 8):
                nodes.append({
                    "id": "1.%d.%d" % (i, j), "title": "T" * 120, "aim": "A" * aim_len,
                    "area": ["src/"], "new": [], "checks": ["C" * check_len] * check_count,
                    "depends": [], "parent": "1.%d" % i, "state": "draft"})
                for k in range(1, 8):
                    nodes.append({
                        "id": "1.%d.%d.%d" % (i, j, k), "title": "T" * 120,
                        "aim": "A" * aim_len, "area": ["src/"], "new": [],
                        "checks": ["C" * check_len] * check_count,
                        "depends": [], "parent": "1.%d.%d" % (i, j), "state": "draft"})
        return {"version": 1, "module": "shop", "made": TODAY, "nodes": nodes}

    def test_size_for_a_write_over_the_cap(self):
        record = self.full_tree()
        self.assertEqual(len(record["nodes"]), goaltree.MAX_NODES)
        self.assertIsNone(goaltree.validate(record))
        data = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
        self.assertLessEqual(len(data), goaltree.MAX_TREE_FILE)
        with tempfile.TemporaryDirectory() as tmp:
            goaltree.write(tmp, record)
            self.assertEqual(goaltree.read(tmp), record)
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1.1.1.1", "Kid", "Aim.", ["src/"])
        self.assertEqual(cm.exception.word, "size")
        self.assertEqual(str(cm.exception), goaltree.LINES["size"])

    def test_a_record_over_400_nodes_is_refused_with_size(self):
        record = self.full_tree()
        too_many = copy.deepcopy(record)
        too_many["nodes"].append(copy.deepcopy(too_many["nodes"][0]))
        with self.assertRaises(TreeError) as cm:
            goaltree.validate(too_many)
        self.assertEqual(cm.exception.word, "size")
        self.assertEqual(str(cm.exception), goaltree.LINES["size"])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TreeError) as cm:
                goaltree.write(tmp, too_many)
            self.assertEqual(cm.exception.word, "size")

    def test_a_realistic_tree_under_the_cap_round_trips(self):
        record = base()
        for n in range(7):
            record = goaltree.add_child(record, "1", "Kid %d" % n, "x" * 800, ["src/"],
                                        checks=["c" * 120] * 4)
        for n in range(7):
            for m in range(7):
                record = goaltree.add_child(record, "1.%d" % (n + 1), "Kid %d" % m,
                                            "x" * 800, ["src/"], checks=["c" * 120] * 4)
        self.assertIsNone(goaltree.validate(record))
        with tempfile.TemporaryDirectory() as tmp:
            goaltree.write(tmp, record)
            self.assertEqual(goaltree.read(tmp), record)


class Step03EdgeTests(unittest.TestCase):
    def test_depth_four_passes_and_five_fails(self):
        record = base()
        for parent in ("1", "1.1", "1.1.1"):
            record = goaltree.add_child(record, parent, "Kid", "Aim.", ["src/"])
        self.assertIsNone(goaltree.validate(record))
        self.assertEqual(goaltree.node(record, "1.1.1.1")["id"], "1.1.1.1")
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1.1.1.1", "Kid", "Aim.", ["src/"])
        self.assertEqual(cm.exception.word, "depth")

    def test_seven_children_pass_and_eight_fail(self):
        record = base()
        for n in range(7):
            record = goaltree.add_child(record, "1", "Kid %d" % n, "Aim.", ["src/"])
        self.assertIsNone(goaltree.validate(record))
        self.assertEqual(len(goaltree.children(record, "1")), 7)
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1", "Kid 7", "Aim.", ["src/"])
        self.assertEqual(cm.exception.word, "width")


class Step03OrderTests(unittest.TestCase):
    def record_with(self, ids):
        nodes = []
        for node_id in ids:
            parent = node_id.rpartition(".")[0] or None
            if parent == "":
                parent = None
            nodes.append({"id": node_id, "title": "T", "aim": "Aim.",
                          "area": ["src/"], "new": [], "checks": [],
                          "depends": [], "parent": parent, "state": "draft"})
        return {"version": 1, "module": "shop", "made": TODAY, "nodes": nodes}

    def test_one_two_before_one_ten(self):
        record = self.record_with(["1", "1.2", "1.10"])
        self.assertIsNone(goaltree.validate(record))
        self.assertEqual([n["id"] for n in record["nodes"]], ["1", "1.2", "1.10"])

    def test_text_order_is_refused(self):
        with self.assertRaises(TreeError) as cm:
            goaltree.validate(self.record_with(["1", "1.10", "1.2"]))
        self.assertEqual(cm.exception.word, "shape")

    def test_add_child_keeps_number_order(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        record = goaltree.add_child(record, "1", "Base", "The base.", ["db/"])
        record = goaltree.add_child(record, "1.1", "Cart", "The cart.", ["src/cart.ts"])
        self.assertEqual([n["id"] for n in record["nodes"]],
                         ["1", "1.1", "1.1.1", "1.2"])


class Step03FileTests(unittest.TestCase):
    def test_a_round_trip_through_write_and_read(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"],
                                    new=["src/next.ts"], checks=["the front builds"],
                                    depends=[])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(goaltree.read(tmp))
            goaltree.write(tmp, record)
            found = goaltree.read(tmp)
            self.assertEqual(found, record)

    def test_a_link_at_the_file_place_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            goaltree.write(tmp, base())
            path = goaltree.record_path(tmp)
            text = path.read_bytes()
            path.unlink()
            other = Path(tmp) / "other.json"
            other.write_bytes(text)
            os.symlink(other, path)
            with self.assertRaises(TreeError) as cm:
                goaltree.read(tmp)
            self.assertEqual(cm.exception.word, "shape")
            self.assertEqual(str(cm.exception), goaltree.LINES["shape"])

    def test_a_file_over_the_cap_is_refused_on_read(self):
        nodes = [{
            "id": "1", "title": "T" * 120, "aim": "A" * 2000,
            "area": ["src/", "db/"], "new": [], "checks": ["C" * 300] * 12,
            "depends": [], "parent": None, "state": "draft"}]
        for i in range(1, 8):
            nodes.append({
                "id": "1.%d" % i, "title": "T" * 120, "aim": "A" * 2000,
                "area": ["src/"], "new": [], "checks": ["C" * 300] * 12,
                "depends": [], "parent": "1", "state": "draft"})
            for j in range(1, 8):
                nodes.append({
                    "id": "1.%d.%d" % (i, j), "title": "T" * 120, "aim": "A" * 2000,
                    "area": ["src/"], "new": [], "checks": ["C" * 300] * 12,
                    "depends": [], "parent": "1.%d" % i, "state": "draft"})
                for k in range(1, 8):
                    nodes.append({
                        "id": "1.%d.%d.%d" % (i, j, k), "title": "T" * 120,
                        "aim": "A" * 2000, "area": ["src/"], "new": [],
                        "checks": ["C" * 300] * 12,
                        "depends": [], "parent": "1.%d.%d" % (i, j), "state": "draft"})
        record = {"version": 1, "module": "shop", "made": TODAY, "nodes": nodes}
        self.assertEqual(len(record["nodes"]), goaltree.MAX_NODES)
        data = (json.dumps(record) + "\n").encode("utf-8")
        self.assertGreater(len(data), goaltree.MAX_TREE_FILE)
        with tempfile.TemporaryDirectory() as tmp:
            path = goaltree.record_path(tmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            with self.assertRaises(TreeError) as cm:
                goaltree.read(tmp)
            self.assertEqual(cm.exception.word, "size")
            self.assertEqual(str(cm.exception), goaltree.LINES["size"])
        tiny = [{
            "id": "1", "title": "T", "aim": "Aim.", "area": ["src/", "db/"],
            "new": [], "checks": [], "depends": [], "parent": None, "state": "draft"}]
        for i in range(1, 8):
            tiny.append({
                "id": "1.%d" % i, "title": "T", "aim": "Aim.", "area": ["src/"],
                "new": [], "checks": [], "depends": [], "parent": "1", "state": "draft"})
            for j in range(1, 8):
                tiny.append({
                    "id": "1.%d.%d" % (i, j), "title": "T", "aim": "Aim.",
                    "area": ["src/"], "new": [], "checks": [], "depends": [],
                    "parent": "1.%d" % i, "state": "draft"})
                for k in range(1, 8):
                    tiny.append({
                        "id": "1.%d.%d.%d" % (i, j, k), "title": "T", "aim": "Aim.",
                        "area": ["src/"], "new": [], "checks": [], "depends": [],
                        "parent": "1.%d.%d" % (i, j), "state": "draft"})
        too_many = {"version": 1, "module": "shop", "made": TODAY,
                    "nodes": tiny + [copy.deepcopy(tiny[0])]}
        self.assertEqual(len(too_many["nodes"]), goaltree.MAX_NODES + 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = goaltree.record_path(tmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((json.dumps(too_many) + "\n").encode("utf-8"))
            with self.assertRaises(TreeError) as cm:
                goaltree.read(tmp)
            self.assertEqual(cm.exception.word, "size")


class Step03StateTests(unittest.TestCase):
    MOVES = [("draft", "vetted"), ("vetted", "queued"), ("vetted", "draft"),
             ("queued", "building"), ("building", "done"), ("building", "back"),
             ("queued", "back"), ("back", "vetted"), ("back", "draft"),
             ("done", "back")]

    def test_every_move_of_the_table_passes(self):
        for past, next_ in self.MOVES:
            with self.subTest(move="%s to %s" % (past, next_)):
                record = at_state(past)
                made = goaltree.set_state(record, "1", next_)
                self.assertEqual(goaltree.node(made, "1")["state"], next_)
                self.assertEqual(goaltree.node(record, "1")["state"], past)

    def test_three_moves_off_the_table_fail(self):
        for past, next_ in [("draft", "building"), ("vetted", "done"), ("done", "draft")]:
            with self.subTest(move="%s to %s" % (past, next_)):
                record = at_state(past)
                with self.assertRaises(TreeError) as cm:
                    goaltree.set_state(record, "1", next_)
                self.assertEqual(cm.exception.word, "state")
                self.assertEqual(str(cm.exception), goaltree.LINES["state"])

    def test_only_a_leaf_may_queue_or_build(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        record = goaltree.set_state(record, "1", "vetted")
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1", "queued")
        self.assertEqual(cm.exception.word, "state")
        made = goaltree.set_state(record, "1.1", "vetted")
        made = goaltree.set_state(made, "1.1", "queued")
        self.assertEqual(goaltree.node(made, "1.1")["state"], "queued")

    def test_a_parent_is_done_only_when_every_child_is_done(self):
        record = goaltree.set_state(base(), "1", "vetted")
        record = goaltree.add_child(record, "1", "Front", "The front.", ["src/"])
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1", "queued")
        self.assertEqual(cm.exception.word, "state")
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1", "building")
        self.assertEqual(cm.exception.word, "state")
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1", "done")
        self.assertEqual(cm.exception.word, "state")
        kid = goaltree.node(record, "1.1")["id"]
        record = goaltree.set_state(record, kid, "vetted")
        record = goaltree.set_state(record, kid, "queued")
        record = goaltree.set_state(record, kid, "building")
        record = goaltree.set_state(record, kid, "done")
        self.assertEqual(goaltree.ready_parents(record), ["1"])
        made = goaltree.set_state(record, "1", "done")
        self.assertEqual(goaltree.node(made, "1")["state"], "done")

    def test_a_parent_follows_the_parent_table(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        made = goaltree.set_state(record, "1", "vetted")
        self.assertEqual(goaltree.node(made, "1")["state"], "vetted")
        made = goaltree.set_state(made, "1", "draft")
        self.assertEqual(goaltree.node(made, "1")["state"], "draft")
        record = goaltree.set_state(record, "1", "vetted")
        record = goaltree.set_state(record, "1.1", "vetted")
        record = goaltree.set_state(record, "1.1", "queued")
        record = goaltree.set_state(record, "1.1", "building")
        record = goaltree.set_state(record, "1.1", "done")
        made = goaltree.set_state(record, "1", "done")
        self.assertEqual(goaltree.node(made, "1")["state"], "done")
        made = goaltree.set_state(made, "1", "back")
        self.assertEqual(goaltree.node(made, "1")["state"], "back")
        made = goaltree.set_state(made, "1", "vetted")
        self.assertEqual(goaltree.node(made, "1")["state"], "vetted")
        made = goaltree.set_state(made, "1", "draft")
        self.assertEqual(goaltree.node(made, "1")["state"], "draft")
        for past, next_ in [("draft", "queued"), ("draft", "building"),
                            ("draft", "done"), ("vetted", "queued"),
                            ("vetted", "building"), ("back", "queued"),
                            ("back", "building"), ("back", "done"),
                            ("done", "vetted"), ("done", "draft")]:
            with self.subTest(move="%s to %s" % (past, next_)):
                parent = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
                parent = goaltree.set_state(parent, "1", "vetted")
                if past in ("done", "back"):
                    parent = goaltree.set_state(parent, "1.1", "vetted")
                    parent = goaltree.set_state(parent, "1.1", "queued")
                    parent = goaltree.set_state(parent, "1.1", "building")
                    parent = goaltree.set_state(parent, "1.1", "done")
                    parent = goaltree.set_state(parent, "1", "done")
                    if past == "back":
                        parent = goaltree.set_state(parent, "1", "back")
                elif past == "vetted":
                    pass
                else:
                    parent = goaltree.set_state(parent, "1", "draft")
                with self.assertRaises(TreeError) as cm:
                    goaltree.set_state(parent, "1", next_)
                self.assertEqual(cm.exception.word, "state")

    def test_a_done_parent_keeps_a_child_done_until_it_moves_back(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        record = goaltree.add_child(record, "1.1", "Cart", "The cart.", ["src/cart.ts"])
        record = goaltree.set_state(record, "1", "vetted")
        record = goaltree.set_state(record, "1.1", "vetted")
        for step in ("vetted", "queued", "building", "done"):
            record = goaltree.set_state(record, "1.1.1", step)
        record = goaltree.set_state(record, "1.1", "done")
        record = goaltree.set_state(record, "1", "done")
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1.1.1", "back")
        self.assertEqual(cm.exception.word, "state")
        with self.assertRaises(TreeError) as cm:
            goaltree.set_state(record, "1.1", "back")
        self.assertEqual(cm.exception.word, "state")
        record = goaltree.set_state(record, "1", "back")
        record = goaltree.set_state(record, "1.1", "back")
        made = goaltree.set_state(record, "1.1.1", "back")
        self.assertEqual(goaltree.node(made, "1.1.1")["state"], "back")

    def test_ready_parents_lists_deepest_first(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        record = goaltree.add_child(record, "1", "Base", "The base.", ["db/"])
        record = goaltree.add_child(record, "1.1", "Cart", "The cart.", ["src/cart.ts"])
        record = goaltree.add_child(record, "1.2", "Index", "The index.", ["db/schema.sql"])
        record = goaltree.set_state(record, "1", "vetted")
        record = goaltree.set_state(record, "1.1", "vetted")
        record = goaltree.set_state(record, "1.2", "vetted")
        record = goaltree.set_state(record, "1.1.1", "vetted")
        record = goaltree.set_state(record, "1.2.1", "vetted")
        record = goaltree.set_state(record, "1.2.1", "queued")
        record = goaltree.set_state(record, "1.2.1", "building")
        record = goaltree.set_state(record, "1.2.1", "done")
        record = goaltree.set_state(record, "1.1.1", "queued")
        record = goaltree.set_state(record, "1.1.1", "building")
        record = goaltree.set_state(record, "1.1.1", "done")
        self.assertEqual(goaltree.ready_parents(record), ["1.1", "1.2"])
        record = goaltree.add_child(record, "1.1.1", "Deep", "The deep view.",
                                    ["src/cart.ts"])
        record = goaltree.set_state(record, "1.1.1", "back")
        record = goaltree.set_state(record, "1.1.1", "vetted")
        self.assertEqual(goaltree.ready_parents(record), ["1.2"])
        record = goaltree.set_state(record, "1.1.1.1", "vetted")
        record = goaltree.set_state(record, "1.1.1.1", "queued")
        record = goaltree.set_state(record, "1.1.1.1", "building")
        record = goaltree.set_state(record, "1.1.1.1", "done")
        self.assertEqual(goaltree.ready_parents(record), ["1.1.1", "1.2"])
        for node_id in goaltree.ready_parents(record):
            record = goaltree.set_state(record, node_id, "done")
        self.assertEqual(goaltree.ready_parents(record), ["1.1"])
        record = goaltree.set_state(record, "1.1", "done")
        self.assertEqual(goaltree.ready_parents(record), ["1"])

    def test_a_cycle_and_a_family_depend_fail(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        record = goaltree.add_child(record, "1", "Base", "The base.", ["db/"])
        kid = copy.deepcopy(record)
        for item in kid["nodes"]:
            if item["id"] == "1.1":
                item["depends"] = ["1.2"]
            if item["id"] == "1.2":
                item["depends"] = ["1.1"]
        with self.assertRaises(TreeError) as cm:
            goaltree.validate(kid)
        self.assertEqual(cm.exception.word, "depends")
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(base(), "1", "Front", "The front.", ["src/"],
                               depends=["1"])
        self.assertEqual(cm.exception.word, "depends")


class Step03InsideTests(unittest.TestCase):
    def test_a_file_in_a_folder_and_equal_to_a_file(self):
        self.assertTrue(goaltree.inside("src/cart.ts", ["src/"]))
        self.assertTrue(goaltree.inside("src/cart.ts", ["src/cart.ts"]))
        self.assertTrue(goaltree.inside("src/", ["src/"]))

    def test_a_claim_beside_the_area_is_outside(self):
        self.assertFalse(goaltree.inside("db/schema.sql", ["src/"]))
        self.assertFalse(goaltree.inside("src2/cart.ts", ["src/"]))
        self.assertFalse(goaltree.inside("src/", ["src/cart.ts"]))
        self.assertFalse(goaltree.inside("src/cart.ts", ["other/cart.ts"]))


class Step03PlantedTests(unittest.TestCase):
    def planted_tree(self):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                                   ["src/", "db/"], TODAY)
        record = goaltree.add_child(record, "1", "Front", "The web front.", ["src/"])
        record = goaltree.add_child(record, "1", "Base", "The database.", ["db/"])
        return goaltree.add_child(record, "1.1", "Cart", "The cart view.",
                                  ["src/cart.ts"], depends=["1.2"])

    def test_the_planted_tree_is_valid(self):
        record = self.planted_tree()
        self.assertIsNone(goaltree.validate(record))
        self.assertEqual([n["id"] for n in goaltree.leaves(record)], ["1.1.1", "1.2"])
        self.assertEqual([n["id"] for n in goaltree.children(record, "1")], ["1.1", "1.2"])
        self.assertEqual(goaltree.node(record, "9"), None)
        self.assertEqual(goaltree.node(record, "1.2")["area"], ["db/"])

    def test_a_grandchild_outside_its_parent_is_refused(self):
        record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
        with self.assertRaises(TreeError) as cm:
            goaltree.add_child(record, "1.1", "Base", "The base.", ["db/schema.sql"])
        self.assertEqual(cm.exception.word, "outside")
        self.assertEqual(str(cm.exception), goaltree.LINES["outside"])

    def test_the_planted_project_has_a_web_front_and_a_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_planted_project(Path(tmp) / "planted")
            self.assertTrue((root / "src" / "cart.ts").is_file())
            self.assertTrue((root / "db" / "schema.sql").is_file())
            record = self.planted_tree()
            self.assertIsNone(goaltree.validate(record))


class Step03SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goaltree.py").read_text(encoding="utf-8")
        for word in ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal"):
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goaltree.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goaltree.py").read_text(encoding="utf-8")
        std = set(sys.stdlib_module_names)
        tree = ast.parse(source)
        for each in ast.walk(tree):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top == "umwayi", name)


class Step03CommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root), *argv],
                              cwd=REPO, capture_output=True, text=True)

    def test_show_with_no_tree_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            shown = self.run_umwayi(tmp, "tree", "show")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "No tree yet.\n")

    def test_show_prints_one_line_per_node_and_reads_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = goaltree.add_child(base(), "1", "Front", "The front.", ["src/"])
            record = goaltree.add_child(record, "1.1", "Cart", "The cart.",
                                        ["src/cart.ts"])
            goaltree.write(root, record)
            before = goaltree.record_path(root).read_bytes()
            shown = self.run_umwayi(root, "tree", "show")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            lines = shown.stdout.splitlines()
            self.assertEqual(len(lines), 3)
            self.assertIn("1 draft Sell goods (2 claims)", lines[0])
            self.assertIn("1.1 draft Front (1 claim)", lines[1])
            self.assertTrue(lines[2].startswith("    "))
            self.assertIn("1.1.1 draft Cart (1 claim)", lines[2])
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
