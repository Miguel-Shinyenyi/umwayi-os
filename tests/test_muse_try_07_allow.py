"""Muse try 7, allow pass (2026-12-17): the replay key knows the code,
and a leaf area holds the files its aim names.

The replay key carries a short hash of the prompt template texts one
grow pass sends, so a changed prompt asks again instead of reading as
asked before. The claim step extends each fixed claim with the areas
of the paths the aim or checks name, never an owner or protected
area, at most four extra areas, never a path of the new list.

These tests run on the planted web front and database of
tests/planted.py with a real map from `codemap.build`, and on full
grow passes with a fake panel. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import add_rules_file, commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, goalevidence, goalgrow, goalproven, goaltree, panel  # noqa: E402

TODAY = "2026-12-15"
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
PUBLIC_UNITS = "version: 1\npublic: true\n"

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


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    work = Path(tmp.name) / "work"
    work.mkdir()
    return tmp, root, work


def write_agents(root, work, specs):
    lines = ["agents:"]
    for name, platform, command in specs:
        lines.append("  - name: %s" % name)
        lines.append("    platform: %s" % platform)
        lines.append("    command: %s" % command)
        lines.append("    workdir: %s" % work)
    (Path(root) / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def files_and_names(code_map):
    files, names = {}, set()
    for entry in code_map.get("areas") or ():
        if not isinstance(entry, dict):
            continue
        name = entry.get("area")
        if isinstance(name, str) and name:
            names.add(name)
        for found in entry.get("files") or ():
            if isinstance(found, dict) and isinstance(found.get("path"), str):
                files[found["path"]] = found
    return files, names


class AllMetPanel:
    """A made up panel whose there answers meet every row with proof."""

    def __init__(self):
        self.calls = []

    def __call__(self, role, prompt):
        self.calls.append((role, prompt))
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if role == "there":
            return head + ("row 1|yes|src/cart.ts|python3 -m unittest tests.shop|holds today\n"
                           "row 2|yes|db/schema.sql|python3 -m unittest tests.shop|holds today")
        raise AssertionError("unexpected role %r" % role)


class PromptVersionTests(unittest.TestCase):
    def test_prompt_version_is_a_short_stable_hex(self):
        first = goalgrow.prompt_version()
        self.assertEqual(len(first), 12)
        int(first, 16)
        self.assertEqual(first, goalgrow.prompt_version())

    def test_ask_key_carries_the_code_version(self):
        base = goalevidence.ask_key("Sell goods", None, [])
        self.assertEqual(base, goalevidence.ask_key("Sell goods", None, []))
        self.assertEqual(base, goalevidence.ask_key("Sell goods", None, [], ""))
        keyed = goalevidence.ask_key("Sell goods", None, [], "404e118a9bb6")
        self.assertEqual(keyed, goalevidence.ask_key("Sell goods", None, [], "404e118a9bb6"))
        self.assertNotEqual(base, keyed)
        self.assertNotEqual(keyed, goalevidence.ask_key("Sell goods", None, [], "other"))

    def test_same_inputs_and_same_prompts_are_refused(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "add known agents and mark public")
            first = goalgrow.grow(root, AllMetPanel(), TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            self.assertEqual(first["stopped"], "")
            self.assertIn("All 2 row(s)", first["line"])
            fake = AllMetPanel()
            second = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                   judges=("judge-a", "judge-b"))
            self.assertEqual(second["stopped"], "same")
            self.assertEqual(second["asks"], 0)
            self.assertEqual(fake.calls, [])
            self.assertIn("asked before", second["line"])
        finally:
            tmp.cleanup()

    def test_a_changed_prompt_constant_asks_again(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "add known agents and mark public")
            first = goalgrow.grow(root, AllMetPanel(), TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            self.assertEqual(first["stopped"], "")
            before = goalgrow.prompt_version()
            fake = AllMetPanel()
            with mock.patch.object(goalproven, "FREE_MAX", 81):
                self.assertNotEqual(goalgrow.prompt_version(), before)
                second = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                       judges=("judge-a", "judge-b"))
            self.assertEqual(second["stopped"], "")
            self.assertGreater(len(fake.calls), 0)
        finally:
            tmp.cleanup()


class ClaimExtendTests(unittest.TestCase):
    def test_a_claim_gains_the_area_of_a_path_the_aim_names(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            (root / "ui" / "dist").mkdir(parents=True)
            (root / "ui" / "dist" / "bundle.js").write_text("var built = true;\n",
                                                            encoding="utf-8")
            (root / "ui" / "src" / "api").mkdir(parents=True)
            (root / "ui" / "src" / "api" / "client.js").write_text(
                "export function send() {}\n", encoding="utf-8")
            commit_all(root, "add the built page and its client")
            files, names = files_and_names(codemap.build(root))
            self.assertIn("ui/src/api/client.js", files)
            goals = [{"title": "Serve the page",
                      "aim": "Serve the built page through ui/src/api/client.js.",
                      "area": "ui/dist",
                      "checks": ["python3 -m unittest"]}]
            fixed, lost = goalgrow._fixed_goals(goals, files, names)
            self.assertEqual(lost, 0)
            self.assertEqual(fixed[0]["area"], ["ui/dist/", "ui/src/api/"])
        finally:
            tmp.cleanup()

    def test_a_protected_path_is_not_added(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            (root / "workflows").mkdir(parents=True)
            (root / "workflows" / "demo.md").write_text("# Demo\n", encoding="utf-8")
            commit_all(root, "add a protected workflow file")
            files, names = files_and_names(codemap.build(root))
            self.assertIn("workflows/demo.md", files)
            goals = [{"title": "Tune the till",
                      "aim": "Tune the till as workflows/demo.md shows.",
                      "area": "src/",
                      "checks": ["python3 -m unittest"]}]
            fixed, lost = goalgrow._fixed_goals(goals, files, names)
            self.assertEqual(lost, 0)
            self.assertEqual(fixed[0]["area"], "src/")
        finally:
            tmp.cleanup()

    def test_an_owner_area_is_not_added(self):
        files = {"own/a.py": {"path": "own/a.py", "rules": "no"},
                 "src/app.ts": {"path": "src/app.ts", "rules": "yes"}}
        names = {"own", "src"}
        goals = [{"title": "Tune the till",
                  "aim": "Tune the till behind own/a.py.",
                  "area": "src/",
                  "checks": []}]
        fixed, lost = goalgrow._fixed_goals(goals, files, names)
        self.assertEqual(lost, 0)
        self.assertEqual(fixed[0]["area"], "src/")

    def test_a_path_of_the_new_list_is_not_looked_up(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            files, names = files_and_names(codemap.build(root))
            goals = [{"title": "Count goods",
                      "aim": "Count the goods; the new front in src/cart.ts shows the count.",
                      "area": "db/",
                      "checks": ["python3 -m unittest"],
                      "new": ["src/cart.ts"]}]
            fixed, lost = goalgrow._fixed_goals(goals, files, names)
            self.assertEqual(lost, 0)
            self.assertEqual(fixed[0]["area"], "db/")
        finally:
            tmp.cleanup()

    def test_at_most_four_extra_areas_are_added(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            files, names = files_and_names(codemap.build(root))
            aim = ("Touch src/cart.ts and public/index.html and py/cart.py and go/shop.go "
                   "and js/shop.js and tests/data/pipe.py.")
            goals = [{"title": "Touch the shop",
                      "aim": aim,
                      "area": "db/",
                      "checks": ["python3 -m unittest"]}]
            fixed, lost = goalgrow._fixed_goals(goals, files, names)
            self.assertEqual(lost, 0)
            self.assertEqual(fixed[0]["area"], ["db/", "src/", "public/", "py/", "go/"])
        finally:
            tmp.cleanup()

    def test_a_bare_file_name_with_no_folder_is_not_added(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            add_rules_file(root)
            files, names = files_and_names(codemap.build(root))
            goals = [{"title": "Tune the till",
                      "aim": "Tune the till.",
                      "area": "src/",
                      "checks": ["python3 -m unittest", "see rules.yaml for the shop rules"]}]
            fixed, lost = goalgrow._fixed_goals(goals, files, names)
            self.assertEqual(lost, 0)
            self.assertEqual(fixed[0]["area"], "src/")
        finally:
            tmp.cleanup()


class RepairFake:
    """A made up panel whose gaps leaves hold prose checks and whose
    repair answer holds the one command."""

    GAPS_ONE = (
        "goal|Shop front|Count goods|Count every good on the shelf.|src/|"
        "On the next start, find every reservation with no settlement|clear yes|"
    )
    GAPS_FOUR = (
        "goal|Shop front|Count goods|Count every good on the shelf.|src/|"
        "On Monday count every shelf|clear yes|\n"
        "goal|Shop front|Store goods|Store every good in the back room.|db/|"
        "On Tuesday store every box|clear yes|\n"
        "goal|Shop front|Show goods|Show every good in the window.|public/|"
        "On Wednesday show every box|clear yes|\n"
        "goal|Shop front|Ship goods|Ship every good to the buyer.|py/|"
        "On Thursday ship every box|clear yes|"
    )

    def __init__(self, repair, gaps=None):
        self.calls = []
        self.repair = repair
        self.gaps = gaps if gaps is not None else self.GAPS_ONE

    def __call__(self, role, prompt):
        self.calls.append((role, prompt))
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + self.gaps
        if role == "proven":
            return head
        if role == "repair":
            return head + self.repair
        if role == "judge":
            return ("read it\n%s %s %s" % (panel.TAG, nonce, json.dumps(
                {"verdict": "accept", "codes": ["ok"], "line": "fits the slice"})))
        raise AssertionError("unknown role %r" % role)


def repair_root():
    tmp, root, work = planted_root()
    write_agents(root, work, [("guide-a", "claude-code", "claude"),
                              ("judge-a", "claude-code", "claude"),
                              ("judge-b", "claude-code", "claude")])
    (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
    (root / "umwayi.json").write_text(json.dumps({"excerpts": True}), encoding="utf-8")
    commit_all(root, "add known agents, mark public, allow excerpts")
    return tmp, root


class RepairTests(unittest.TestCase):
    def test_a_repaired_leaf_stays(self):
        tmp, root = repair_root()
        try:
            fake = RepairFake("python3 -m unittest tests.shop")
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            repairs = [p for role, p in fake.calls if role == "repair"]
            self.assertEqual(len(repairs), 1)
            self.assertIn("Count goods", repairs[0])
            self.assertIn("On the next start, find every reservation with no settlement",
                          repairs[0])
            self.assertIn(goalgrow.REPAIR_LINE, repairs[0])
            self.assertIn("1.1", found["vet"]["passed"])
            self.assertIn("1.1", found["vote"]["kept"])
            node = goaltree.node(goaltree.read(root), "1.1")
            self.assertIn("python3 -m unittest tests.shop", node["checks"])
        finally:
            tmp.cleanup()

    def test_a_failed_repair_drops_the_leaf_as_today(self):
        tmp, root = repair_root()
        try:
            fake = RepairFake("On second thought, look at every shelf with care")
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            repairs = [p for role, p in fake.calls if role == "repair"]
            self.assertEqual(len(repairs), 1)
            self.assertEqual(found["vet"]["refused"], {"1.1": ["nocheck"]})
            self.assertEqual(found["vote"]["kept"], [])
        finally:
            tmp.cleanup()

    def test_at_most_three_repairs_run_per_pass(self):
        tmp, root = repair_root()
        try:
            fake = RepairFake("python3 -m unittest tests.shop",
                              gaps=RepairFake.GAPS_FOUR)
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            repairs = [p for role, p in fake.calls if role == "repair"]
            self.assertEqual(len(repairs), 3)
            self.assertEqual(found["vet"]["refused"], {"1.4": ["nocheck"]})
            self.assertEqual(found["vote"]["kept"], ["1.1", "1.2", "1.3"])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
