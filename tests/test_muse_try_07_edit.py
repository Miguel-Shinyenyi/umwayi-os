"""Muse try 7, step 16 (2026-12-15): a later talk changes only the nodes it names.

`umwayi/goaledit.py` changes named nodes in place: a changed leaf in draft,
vetted or back goes back to draft and keeps its id, a building node is never
pulled and the change waits, and `goaltalk.run_talk` with existing=True
applies only the named proposals on agree. These tests run on the planted web
front and database of tests/planted.py with a real map from `codemap.build`,
and on this repository own map with a made up tree, never on Python files of
this repository except through the map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goaledit, goaltree, goaltalk  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: (\S+)")


def blob(node) -> str:
    """One node as canonical bytes-comparable text."""
    return json.dumps(node, sort_keys=True)


def make_tree():
    """A root with two sibling leaves, both vetted."""
    tree = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             ["src/", "db/"], TODAY)
    tree = goaltree.add_child(tree, "1", "Count badge", "Show the cart count on the page.",
                              ["src/cart.ts"], checks=["run the cart test"])
    tree = goaltree.add_child(tree, "1", "Schema work", "Hold the cart rows in the base.",
                              ["db/schema.sql"], checks=["run the base test"])
    tree = goaltree.set_state(tree, "1.1", "vetted")
    tree = goaltree.set_state(tree, "1.2", "vetted")
    return tree


def by_id(tree):
    return {node["id"]: node for node in tree["nodes"]}


def move(tree, node_id, *states):
    for state in states:
        tree = goaltree.set_state(tree, node_id, state)
    return tree


def answer_text(nonce, nodes):
    lines = ["%s %s built|partly|Add a cart count behind a helper" % (goaltalk.TAG, nonce),
             "%s %s resembles|Cart page|both show a count from one source file" % (goaltalk.TAG, nonce),
             "%s %s rebuilds|src/cart.ts" % (goaltalk.TAG, nonce),
             "%s %s keeps|src/cart.test.ts" % (goaltalk.TAG, nonce)]
    for title, aim, area, checks, clear, nid in nodes:
        line = "%s %s node|%s|%s|%s|%s|%s" % (goaltalk.TAG, nonce, title, aim,
                                             area, checks, clear)
        if nid:
            line += "|id %s" % nid
        lines.append(line)
    return "\n".join(lines) + "\n"


DEFAULT_NODES = (("Count badge", "Show the cart count on the page.",
                  "src/cart.ts", "src/cart.test.ts", "yes", None),)


class FakePanel:
    """A panel fake: every ask gets the same nodes, tagged with the prompt nonce."""

    def __init__(self, nodes="default", calls=None):
        self.nodes = nodes
        self.calls = [] if calls is None else calls

    def __call__(self, prompt):
        self.calls.append(prompt)
        nonce = NONCE_RE.search(prompt).group(1)
        if self.nodes == "default":
            return answer_text(nonce, DEFAULT_NODES)
        return answer_text(nonce, self.nodes)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def run_with(tree, code_map, panel, owner_lines, **kw):
    lines = list(owner_lines)
    shown = []

    def read_line(prompt=""):
        return lines.pop(0)

    return goaltalk.run_talk("show a count badge", tree, code_map, panel, read_line,
                             shown.append, nonce="T", **kw) + (shown,)


class ApplyChangeTests(unittest.TestCase):
    def test_a_change_to_one_leaf_leaves_its_siblings_byte_equal(self):
        tree = make_tree()
        before = {node["id"]: blob(node) for node in tree["nodes"]}
        made, result = goaledit.apply_change(tree, [{"id": "1.1", "title": "Count pill"}])
        self.assertEqual(result["words"], {"1.1": "applied"})
        self.assertEqual(result["applied"], ["1.1"])
        self.assertEqual(result["waiting"], [])
        self.assertIsNone(goaltree.validate(made))
        self.assertEqual(by_id(made)["1.1"]["title"], "Count pill")
        self.assertEqual(by_id(made)["1.1"]["state"], "draft")
        self.assertEqual(by_id(made)["1.1"]["id"], "1.1")
        self.assertEqual(blob(by_id(made)["1.2"]), before["1.2"])
        self.assertEqual(blob(by_id(made)["1"]), before["1"])
        self.assertEqual([node["id"] for node in made["nodes"]], ["1", "1.1", "1.2"])
        self.assertEqual(blob(tree["nodes"][1]), before["1.1"])

    def test_draft_vetted_and_back_all_go_back_to_draft(self):
        for start in ("draft", "vetted", "back"):
            with self.subTest(start=start):
                tree = goaltree.new_tree("shop", "Sell goods",
                                         "Run the shop front and its base.",
                                         ["src/", "db/"], TODAY)
                tree = goaltree.add_child(tree, "1", "Count badge",
                                          "Show the cart count on the page.",
                                          ["src/cart.ts"], checks=["run the cart test"])
                if start == "vetted":
                    tree = move(tree, "1.1", "vetted")
                elif start == "back":
                    tree = move(tree, "1.1", "vetted", "queued", "back")
                made, result = goaledit.apply_change(tree, [{"id": "1.1",
                                                             "aim": "Show the new count."}])
                self.assertEqual(result["words"], {"1.1": "applied"})
                self.assertEqual(by_id(made)["1.1"]["state"], "draft")
                self.assertEqual(by_id(made)["1.1"]["aim"], "Show the new count.")
                self.assertIsNone(goaltree.validate(made))

    def test_a_queued_leaf_needs_the_flag_or_it_waits(self):
        tree = move(make_tree(), "1.1", "queued")
        frozen = blob(tree)
        change = {"id": "1.1", "title": "Count pill"}
        made, result = goaledit.apply_change(tree, [change])
        self.assertEqual(result["words"], {"1.1": "waits"})
        self.assertEqual(result["waiting"], [change])
        self.assertEqual(blob(made), frozen)
        made, result = goaledit.apply_change(tree, [change], queued_ok=True)
        self.assertEqual(result["words"], {"1.1": "applied"})
        self.assertEqual(by_id(made)["1.1"]["title"], "Count pill")
        self.assertEqual(by_id(made)["1.1"]["state"], "draft")
        self.assertIsNone(goaltree.validate(made))

    def test_a_building_node_is_never_changed_even_with_the_flag(self):
        tree = move(make_tree(), "1.1", "queued", "building")
        frozen = blob(tree)
        change = {"id": "1.1", "title": "Count pill"}
        for flag in (False, True):
            made, result = goaledit.apply_change(tree, [change], queued_ok=flag)
            self.assertEqual(result["words"], {"1.1": "waits"})
            self.assertEqual(result["waiting"], [change])
            self.assertEqual(blob(made), frozen)

    def test_a_waiting_change_is_released_once_building_ends(self):
        tree = move(make_tree(), "1.1", "queued", "building")
        _made, result = goaledit.apply_change(tree, [{"id": "1.1", "title": "Count pill"}])
        self.assertEqual(result["words"], {"1.1": "waits"})
        waiting = result["waiting"]
        freed = move(tree, "1.1", "back")
        self.assertEqual(by_id(freed)["1.1"]["state"], "back")
        made, applied = goaledit.release_waiting(freed, waiting)
        self.assertEqual(applied, ["1.1"])
        self.assertEqual(by_id(made)["1.1"]["title"], "Count pill")
        self.assertEqual(by_id(made)["1.1"]["state"], "draft")
        self.assertIsNone(goaltree.validate(made))

    def test_release_waiting_skips_a_node_that_still_builds(self):
        tree = move(make_tree(), "1.1", "queued", "building")
        _made, result = goaledit.apply_change(tree, [{"id": "1.1", "title": "Count pill"}])
        made, applied = goaledit.release_waiting(tree, result["waiting"])
        self.assertEqual(applied, [])
        self.assertEqual(blob(made), blob(tree))

    def test_done_unknown_and_invalid_change_nothing(self):
        tree = move(make_tree(), "1.1", "queued", "building", "done")
        frozen = blob(tree)
        made, result = goaledit.apply_change(tree, [{"id": "1.1", "title": "Count pill"}])
        self.assertEqual(result["words"], {"1.1": "done"})
        self.assertEqual(blob(made), frozen)
        made, result = goaledit.apply_change(tree, [{"id": "9.9", "title": "No such leaf"}])
        self.assertEqual(result["words"], {"9.9": "unknown"})
        self.assertEqual(blob(made), frozen)
        live = make_tree()
        frozen_live = blob(live)
        made, result = goaledit.apply_change(live, [{"id": "1.1", "area": ["elsewhere/"]}])
        self.assertEqual(result["words"], {"1.1": "invalid"})
        self.assertEqual(blob(by_id(made)["1.1"]), blob(by_id(live)["1.1"]))
        made, result = goaledit.apply_change(live, [{"id": "1.2", "nope": "x"}])
        self.assertEqual(result["words"], {"1.2": "invalid"})
        self.assertEqual(blob(made), frozen_live)

    def test_the_inputs_never_change(self):
        tree = make_tree()
        frozen_tree = blob(tree)
        changes = [{"id": "1.1", "title": "Count pill", "area": ["src/cart.ts"]}]
        frozen_changes = blob(changes)
        goaledit.apply_change(tree, changes)
        self.assertEqual(blob(tree), frozen_tree)
        self.assertEqual(blob(changes), frozen_changes)


class NamedTests(unittest.TestCase):
    def test_named_reads_the_list_nodes_and_change_lines(self):
        record = {"named": ["1.2"],
                  "nodes": [{"id": "1.1", "title": "One"}, {"title": "No id"}],
                  "said": ["the owner (round 1): change 1.10 make it so",
                           "change 1.2 again",
                           "change 1.1"]}
        self.assertEqual(goaledit.named(record), ["1.1", "1.2", "1.10"])

    def test_named_ignores_junk(self):
        self.assertEqual(goaledit.named({}), [])
        self.assertEqual(goaledit.named(None), [])
        self.assertEqual(goaledit.named({"named": ["nope", 7, None, "1.0"]}), [])
        self.assertEqual(goaledit.named({"said": ["exchange 1.2 ideas"]}), [])

    def test_parse_answer_reads_the_id_part(self):
        answer = goaltalk.parse_answer(answer_text("N1", (("Count pill",
                                                           "Show the new count.",
                                                           "src/cart.ts", "src/cart.test.ts",
                                                           "yes", "1.1"),)), "N1")
        self.assertEqual(answer["nodes"][0]["id"], "1.1")

    def test_parse_answer_refuses_a_bad_id_part(self):
        self.assertIsNone(goaltalk.parse_answer(
            "%s N1 node|T|A|src/cart.ts|c|yes|id xx\n" % goaltalk.TAG, "N1"))
        self.assertIsNone(goaltalk.parse_answer(
            "%s N1 node|T|A|src/cart.ts|c|yes|id 1.1|extra\n" % goaltalk.TAG, "N1"))

    def test_a_talk_record_carries_named_from_the_panel_and_the_owner(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            made, record, _shown = run_with(make_tree(), code_map, FakePanel(),
                                            ["change 1.2 smaller"], max_rounds=1)
            self.assertEqual(record["outcome"], "rounds")
            self.assertEqual(record["named"], ["1.2"])
            self.assertEqual(json.dumps(made, sort_keys=True),
                             json.dumps(make_tree(), sort_keys=True))
        finally:
            tmp.cleanup()


class ExistingTalkTests(unittest.TestCase):
    NODES = (("Count pill", "Show the new count on the page.",
              "src/cart.ts", "src/cart.test.ts", "yes", "1.1"),
             ("Side idea", "Something else for later.",
              "db/schema.sql", "run the base test", "yes", None))

    def test_existing_agree_changes_only_the_named_node(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            before = {node["id"]: blob(node) for node in tree["nodes"]}
            made, record, shown = run_with(tree, code_map, FakePanel(self.NODES),
                                           ["agree"], existing=True)
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual(record["named"], ["1.1"])
            self.assertEqual(record["dropped"], 1)
            self.assertEqual(record["waiting"], [])
            self.assertEqual([node["id"] for node in made["nodes"]], ["1", "1.1", "1.2"])
            self.assertEqual(by_id(made)["1.1"]["title"], "Count pill")
            self.assertEqual(by_id(made)["1.1"]["state"], "draft")
            self.assertEqual(blob(by_id(made)["1.2"]), before["1.2"])
            self.assertEqual(blob(by_id(made)["1"]), before["1"])
            self.assertTrue(any("left out" in line for line in shown))
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()

    def test_existing_agree_waits_on_a_building_node(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = move(make_tree(), "1.1", "queued", "building")
            frozen = blob(tree)
            made, record, shown = run_with(tree, code_map, FakePanel(self.NODES),
                                           ["agree"], existing=True)
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual(record["dropped"], 1)
            self.assertEqual([change["id"] for change in record["waiting"]], ["1.1"])
            self.assertEqual(blob(made), frozen)
            self.assertTrue(any("waits" in line for line in shown))
        finally:
            tmp.cleanup()

    def test_default_agree_still_builds_new_children(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            made, record, _shown = run_with(
                tree, code_map, FakePanel(self.NODES), ["agree"],
                judge=lambda t, nid, cmap: [])
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual(record["named"], ["1.1"])
            self.assertIn("1.3", [node["id"] for node in made["nodes"]])
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()


class RealMapTests(unittest.TestCase):
    def test_an_edit_applies_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        self.assertTrue(code_map["areas"])
        tree = goaltree.new_tree("edit", "Edit in place", "Change only the named leaves.",
                                 ["docs/"], TODAY)
        tree = goaltree.add_child(tree, "1", "Read the page", "Read the page of limits.",
                                  ["docs/"], checks=["python3"])
        tree = goaltree.set_state(tree, "1.1", "vetted")
        made, result = goaledit.apply_change(tree, [{"id": "1.1", "title": "Read the page twice"}])
        self.assertEqual(result["words"], {"1.1": "applied"})
        self.assertEqual(by_id(made)["1.1"]["state"], "draft")
        self.assertIsNone(goaltree.validate(made))

    def test_an_existing_talk_runs_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        tree = goaltree.new_tree("edit", "Edit in place", "Change only the named leaves.",
                                 ["docs/"], TODAY)
        tree = goaltree.add_child(tree, "1", "Read the page", "Read the page of limits.",
                                  ["docs/"], checks=["python3"])
        tree = goaltree.set_state(tree, "1.1", "vetted")
        nodes = (("Read the page twice", "Read the page of limits twice.",
                  "docs/", "python3", "yes", "1.1"),)
        made, record, _shown = run_with(tree, code_map, FakePanel(nodes),
                                        ["agree"], existing=True)
        self.assertEqual(record["outcome"], "agreed")
        self.assertEqual(record["named"], ["1.1"])
        self.assertEqual(record["dropped"], 0)
        self.assertEqual(by_id(made)["1.1"]["title"], "Read the page twice")
        self.assertIsNone(goaltree.validate(made))


class Step16SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goaledit.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goaledit.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goaledit.py").read_text(encoding="utf-8")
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

    def test_the_module_writes_nothing_and_starts_no_helper(self):
        source = (REPO / "umwayi" / "goaledit.py").read_text(encoding="utf-8")
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.ImportFrom) and each.level == 0:
                self.assertNotEqual((each.module or "").split(".")[0], "deploy")
        for word in ("subprocess", "os.system", "open(", "atomic_write"):
            self.assertNotIn(word, source)

    def test_goaltalk_keeps_its_old_shape_with_the_named_key(self):
        self.assertFalse(inspect.signature(goaltalk.run_talk).parameters["existing"].default)
        self.assertIn("named", goaltalk.run_talk.__doc__)


if __name__ == "__main__":
    unittest.main()
