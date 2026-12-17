"""Muse try 7, capacity (2026-12-17): the tree root holds every top folder.

The root claim list held 40 entries and dropped tests/, tools/,
umwayi/ and ui/, so leaves claiming those folders went over capacity
as outside the parent. The tree cap is now 200, the root builder keeps
every top folder first, and an old cut list refreshes to the full list.

These tests run on the planted project of tests/planted.py, on a
synthetic project with many root files, and on a code map built by
hand from the saved real 40 entry list in
tests/data/old_root_area_40.json. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import (  # noqa: E402
    codemap,
    goalgaps,
    goalgrow,
    goaltree,
)

TODAY = "2026-12-15"


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    return tmp, root


def synthetic_root(count):
    """A project with 8 top folders and count files at the root."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name) / "synth"
    root.mkdir(parents=True)
    for num in range(8):
        folder = root / ("dir%d" % num)
        folder.mkdir()
        (folder / "mod.txt").write_text("mod %d\n" % num,
                                        encoding="utf-8")
    for num in range(count):
        (root / ("root-%03d.txt" % num)).write_text(
            "root %d\n" % num, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=synth",
                    "-c", "user.email=synth@example.invalid",
                    "commit", "-qm", "plant the synthetic project"],
                   cwd=root, check=True)
    return tmp, root


def map_for(files):
    return {"areas": [{"area": ".", "files": [{"path": path}
                                              for path in files]}]}


def old_area():
    with open(REPO / "tests" / "data" / "old_root_area_40.json",
              encoding="utf-8") as handle:
        return json.load(handle)


def stage_found(**extra):
    found = {"gaps": {"proposals": 0, "fixed": 0, "added": []},
             "proven": {"proposals": 0, "fixed": 0, "added": [],
                        "dropped": 0, "skipped": 0, "refused": []},
             "vet": {"passed": [], "refused": {}},
             "vote": {"kept": [], "dropped": {}},
             "over_capacity": [], "over_capacity_causes": {},
             "root_cut": 0}
    found.update(extra)
    return found


def goal(title, area):
    return {"title": title, "aim": "Do %s." % title.lower(),
            "area": area, "checks": ["true"]}


class RootAreaTests(unittest.TestCase):
    def test_sixty_root_files_keep_every_folder_first(self):
        tmp, root = synthetic_root(60)
        try:
            code_map = codemap.build(root)
            claims, dropped = goalgrow._root_area_cut(code_map)
            self.assertEqual(dropped, 0)
            self.assertEqual(len(claims), 68)
            folders = sorted("dir%d/" % num for num in range(8))
            files = sorted("root-%03d.txt" % num for num in range(60))
            self.assertEqual(claims, folders + files)
            self.assertEqual(goalgrow._root_area(code_map), claims)
        finally:
            tmp.cleanup()

    def test_a_small_cap_cuts_files_never_folders(self):
        tmp, root = synthetic_root(60)
        try:
            code_map = codemap.build(root)
            claims, dropped = goalgrow._root_area_cut(code_map, cap=40)
            folders = sorted("dir%d/" % num for num in range(8))
            files = sorted("root-%03d.txt" % num for num in range(60))
            self.assertEqual(claims, folders + files[:32])
            self.assertEqual(dropped, 28)
        finally:
            tmp.cleanup()

    def test_many_root_files_cut_with_the_fixed_note(self):
        tmp, root = synthetic_root(210)
        try:
            code_map = codemap.build(root)
            claims, dropped = goalgrow._root_area_cut(code_map)
            self.assertEqual(len(claims), 200)
            for num in range(8):
                self.assertIn("dir%d/" % num, claims)
            self.assertEqual(dropped, 18)
            lines = goalgrow._stage_lines(stage_found(root_cut=dropped))
            self.assertEqual(lines[-1],
                             "root claims cut: 18 root files left out.")
            self.assertNotIn("root claims cut",
                             " ".join(goalgrow._stage_lines(
                                 stage_found(root_cut=0))))
        finally:
            tmp.cleanup()


class RefreshTests(unittest.TestCase):
    def test_the_old_40_list_is_real(self):
        area = old_area()
        self.assertEqual(len(area), 40)
        self.assertEqual(area[-1], "site/test/")
        for missing in ("tests/", "tools/", "umwayi/", "ui/"):
            self.assertNotIn(missing, area)

    def test_the_old_list_refreshes_to_the_full_list(self):
        area = old_area()
        files = [(claim + "f.txt" if claim.endswith("/") else claim)
                 for claim in area]
        files += ["tests/t.py", "tools/t.py", "umwayi/t.py", "ui/t.py"]
        code_map = map_for(files)
        full = goalgrow._root_area(code_map)
        for missing in ("tests/", "tools/", "umwayi/", "ui/"):
            self.assertIn(missing, full)
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 area, TODAY)
        tree = goaltree.add_child(tree, "1", "Adapter work",
                                 "Do adapter work.", ["adapters/"],
                                 checks=["true"])
        before = copy.deepcopy(tree)
        made = goalgrow.refresh_root_area(tree, code_map)
        self.assertEqual(goaltree.node(made, "1")["area"], full)
        self.assertEqual(tree, before)
        kids = [node for node in made["nodes"] if node["id"] != "1"]
        old_kids = [node for node in before["nodes"] if node["id"] != "1"]
        self.assertEqual(kids, old_kids)
        self.assertIsNone(goaltree.validate(made))

    def test_a_custom_claim_is_left_alone(self):
        area = old_area() + ["custom-xyz/"]
        code_map = map_for(
            ["custom-kept/f.txt", "other/f.txt"])
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 area, TODAY)
        self.assertIs(goalgrow.refresh_root_area(tree, code_map), tree)

    def test_a_leaf_beyond_the_old_cut_places_after_refresh(self):
        area = old_area()
        files = [(claim + "f.txt" if claim.endswith("/") else claim)
                 for claim in area]
        files += ["tests/t.py", "tools/t.py", "umwayi/t.py", "ui/t.py"]
        code_map = map_for(files)
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 area, TODAY)
        leaf = [goal("U work", "umwayi/")]
        _made, ids, over, _note, causes = goalgaps.place_grouped_causes(
            tree, "1", leaf)
        self.assertEqual(ids, [])
        self.assertEqual(over, ["U work"])
        self.assertEqual(causes, ["outside"])
        made = goalgrow.refresh_root_area(tree, code_map)
        _made, ids, over, _note = goalgaps.place_grouped(
            made, "1", leaf)
        self.assertEqual(ids, ["1.1"])
        self.assertEqual(over, [])


class CauseCountTests(unittest.TestCase):
    def test_outside_and_width_counts_are_right(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = goaltree.new_tree("Shop", "Sell goods.", "Run the shop.",
                                     goalgrow._root_area(code_map), TODAY)
            for num in range(5):
                tree = goaltree.add_child(tree, "1", "Old %d" % num,
                                          "Do old work %d." % num,
                                          ["src/"], checks=["true"])
            goals = [goal("A one", "missing-xyz/"), goal("A two", "src/"),
                     goal("B one", "src/"), goal("B two", "db/"),
                     goal("C one", "public/"), goal("C two", "py/"),
                     goal("D one", "go/"), goal("D two", "js/")]
            fams = ["a", "a", "b", "b", "c", "c", "d", "d"]
            plain = goalgaps.place_grouped(tree, "1", goals, fams)
            made, ids, over, note, causes = \
                goalgaps.place_grouped_causes(tree, "1", goals, fams)
            self.assertEqual((made, ids, over, note), plain)
            self.assertEqual(len(ids), 4)
            self.assertEqual(over, ["A one", "A two", "D one", "D two"])
            self.assertEqual(causes,
                             ["outside", "outside", "width", "width"])
            self.assertEqual(note, "width")
            self.assertIsNone(goaltree.validate(made))
            counts = goalgrow._count_causes(causes)
            self.assertEqual(counts, {"outside": 2, "width": 2})
            lines = goalgrow._stage_lines(stage_found(
                over_capacity=over, over_capacity_causes=counts))
            self.assertEqual(lines[3],
                             "over capacity 4 (width 2, outside 2)")
            self.assertTrue(lines[3].startswith("over capacity 4"))
        finally:
            tmp.cleanup()


class ShapeLimitTests(unittest.TestCase):
    def test_41_claims_fit_in_a_tree_file_201_do_not(self):
        claims41 = ["d%02d/" % num for num in range(41)]
        tree = goaltree.new_tree("Module", "Goals of the module.",
                                 "Goals of the module from the main goal.",
                                 claims41, TODAY)
        tmp = tempfile.TemporaryDirectory()
        try:
            goaltree.write(Path(tmp.name), tree)
            back = goaltree.read(Path(tmp.name))
            self.assertEqual(back["nodes"][0]["area"], claims41)
        finally:
            tmp.cleanup()
        claims201 = ["d%03d/" % num for num in range(201)]
        with self.assertRaises(goaltree.TreeError) as ctx:
            goaltree.new_tree("Module", "Goals of the module.",
                              "Goals of the module from the main goal.",
                              claims201, TODAY)
        self.assertEqual(ctx.exception.word, "shape")
        bad = copy.deepcopy(tree)
        bad["nodes"][0]["area"] = claims201
        with self.assertRaises(goaltree.TreeError) as ctx:
            goaltree.validate(bad)
        self.assertEqual(ctx.exception.word, "shape")


class CapacitySourceTests(unittest.TestCase):
    def test_the_capacity_tests_use_only_the_standard_library_and_umwayi(self):
        source = (REPO / "tests" / "test_muse_try_07_capacity.py").read_text(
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


if __name__ == "__main__":
    unittest.main()
