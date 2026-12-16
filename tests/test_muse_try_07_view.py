"""Muse try 7, step 19 (2026-12-15): the view of the tree with states.

`umwayi/goalview.py` counts the leaves by state, prints the one fixed
status line and the indented view lines with the state beside each node,
and `umwayi tree status` prints the view lines then the status line.
These tests run on the planted web front and database of
tests/planted.py, except one test that runs view_lines on this
repository real map with a made up tree.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, goaltree, goalview  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def make_tree():
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               ["src/", "db/"], TODAY)
    record = goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Cart type work", "Type the cart.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Base work", "Do the base work.",
                                ["db/schema.sql"], checks=["true"])
    return record


def drive(record, node_id, *states):
    for state in states:
        record = goaltree.set_state(record, node_id, state)
    return record


def six_state_tree():
    """One parent with six leaves, one in each state."""
    record = make_tree()
    record = goaltree.add_child(record, "1", "Page work", "Do the page work.",
                                ["src/cart.ts"], checks=["true"])
    record = goaltree.add_child(record, "1", "Index work", "Do the index work.",
                                ["db/schema.sql"], checks=["true"])
    record = goaltree.add_child(record, "1", "Extra work", "Do the extra work.",
                                ["db/schema.sql"], checks=["true"])
    record = drive(record, "1.1", "vetted", "queued", "building", "done")
    record = drive(record, "1.2", "vetted", "queued", "building")
    record = drive(record, "1.3", "vetted", "queued")
    record = drive(record, "1.4", "vetted")
    record = drive(record, "1.5", "vetted", "queued", "back")
    return record


class Step19CountsTests(unittest.TestCase):
    def test_counts_cover_every_state_over_leaves_only(self):
        found = goalview.counts(six_state_tree())
        self.assertEqual(found, {"draft": 1, "vetted": 1, "queued": 1,
                                 "building": 1, "done": 1, "back": 1,
                                 "leaves": 6})

    def test_a_parent_and_children_count_only_leaves(self):
        found = goalview.counts(make_tree())
        self.assertEqual(found, {"draft": 3, "vetted": 0, "queued": 0,
                                 "building": 0, "done": 0, "back": 0,
                                 "leaves": 3})

    def test_module_names_the_module(self):
        self.assertEqual(goalview.module(make_tree()), "shop")

    def test_status_line_is_the_one_fixed_line(self):
        self.assertEqual(goalview.status_line(six_state_tree()),
                         "Tree of module shop: 6 leaves, 1 vetted, 1 queued, "
                         "1 building, 1 done, 1 back.")

    def test_status_line_holds_no_path_or_title(self):
        record = six_state_tree()
        line = goalview.status_line(record)
        for node in record["nodes"]:
            self.assertNotIn(node["title"], line)
        for claim in ("src/", "db/", "src/cart.ts"):
            self.assertNotIn(claim, line)

    def test_status_line_is_none_when_there_is_no_tree(self):
        self.assertIsNone(goalview.status_line(None))

    def test_driver_line_is_none_when_there_is_no_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(goalview.driver_line(tmp))

    def test_driver_line_reads_the_planted_tree(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            record = six_state_tree()
            goaltree.write(root, record)
            commit_all(root, "hold the tree")
            self.assertEqual(goalview.driver_line(root), goalview.status_line(record))
        finally:
            tmp.cleanup()


class Step19ViewTests(unittest.TestCase):
    def test_view_lines_match_show_lines_without_a_map(self):
        record = six_state_tree()
        self.assertEqual(goalview.view_lines(record), goaltree.show_lines(record))

    def test_one_line_per_node_with_the_state_beside_each(self):
        record = six_state_tree()
        lines = goalview.view_lines(record)
        self.assertEqual(len(lines), len(record["nodes"]))
        for line in lines:
            self.assertEqual(len(line.splitlines()), 1)
        for node in record["nodes"]:
            found = [line for line in lines if line.strip().startswith(node["id"] + " ")]
            self.assertEqual(len(found), 1, node["id"])
            self.assertIn(f"{node['id']} {node['state']} {node['title']}", found[0])

    def test_view_lines_name_each_claim_with_its_file_count(self):
        record = make_tree()
        code_map = {"areas": [
            {"area": "src", "files": [{"path": "src/cart.ts"}, {"path": "src/other.ts"}]},
            {"area": "db", "files": [{"path": "db/schema.sql"}]},
        ]}
        lines = goalview.view_lines(record, code_map)
        self.assertEqual(len(lines), len(record["nodes"]))
        self.assertIn("src/cart.ts 1 file", lines[1])
        self.assertIn("db/schema.sql 1 file", lines[3])
        self.assertIn("src/ 2 files", lines[0])

    def test_view_lines_stay_bounded(self):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                   ["src/"], TODAY)
        record = goaltree.add_child(record, "1", "Wide work", "Do the wide work.",
                                    [f"src/f{n}.ts" for n in range(40)], checks=["true"])
        files = {f"src/f{n}.ts": {} for n in range(40)}
        lines = goalview.view_lines(record, {"areas": [{"area": "src", "files": [
            {"path": path} for path in files]}]})
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(len(line), goalview.MAX_LINE)

    def test_view_lines_on_the_real_map_with_a_made_up_tree(self):
        code_map = codemap.build(REPO)
        paths = [entry["path"] for area in code_map.get("areas", [])
                 for entry in area.get("files", []) if "/" in entry.get("path", "")]
        self.assertTrue(paths)
        first = sorted(paths)[0]
        folder = first.rpartition("/")[0] + "/"
        tree = {"version": 1, "module": "shop", "made": TODAY, "nodes": [
            {"id": "1", "title": "Root", "aim": "Hold the module.",
             "area": [folder], "new": [], "checks": [], "depends": [],
             "parent": None, "state": "draft"},
            {"id": "1.1", "title": "Leaf", "aim": "Do the work.",
             "area": [first], "new": [], "checks": ["true"], "depends": [],
             "parent": "1", "state": "vetted"},
        ]}
        goaltree.validate(tree)
        lines = goalview.view_lines(tree, code_map)
        self.assertEqual(len(lines), 2)
        self.assertIn(f"{first} 1 file", lines[1])
        self.assertEqual(goalview.status_line(tree),
                         "Tree of module shop: 1 leaves, 1 vetted, 0 queued, "
                         "0 building, 0 done, 0 back.")


class Step19SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalview.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalview.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalview.py").read_text(encoding="utf-8")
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


class Step19CommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        import subprocess
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root),
                               *argv], cwd=REPO, capture_output=True, text=True)

    def test_status_with_no_tree_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            shown = self.run_umwayi(tmp, "tree", "status")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "No tree yet.\n")

    def test_status_prints_the_planted_tree_and_reads_only(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            record = six_state_tree()
            goaltree.write(root, record)
            commit_all(root, "hold the tree")
            before = goaltree.record_path(root).read_bytes()
            shown = self.run_umwayi(root, "tree", "status")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            lines = shown.stdout.splitlines()
            self.assertEqual(lines, goalview.view_lines(record, codemap.build(root))
                             + [goalview.status_line(record)])
            self.assertTrue(lines[-1].startswith("Tree of module shop: 6 leaves, "))
            self.assertIn("1.1 done Cart work", shown.stdout)
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)
            self.assertFalse((root / ".umwayi" / "code-map.json").exists())
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
