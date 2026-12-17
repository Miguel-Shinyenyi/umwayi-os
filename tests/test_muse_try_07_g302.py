"""Muse try 7, G-0302 (guide points on pull request 480): fail closed fixes.

Unreadable project or agents files, the allowance record write, the
claim extension on an unreadable new list, the excerpts true override
line, and the two new public names. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from tests.goal import cmdsupport as cs  # noqa: E402
from umwayi import goalgrow  # noqa: E402
from umwayi import goalrun  # noqa: E402
from umwayi import goalstate as gs  # noqa: E402
from umwayi import panel  # noqa: E402
from deploy import maingoal  # noqa: E402

TODAY = "2026-12-15"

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

PUBLIC_UNITS = "version: 1\npublic: true\n"

OVERRIDE_LINE = ("Main goal: excerpts are on for a root that is not public, "
                 "because the project allowed it.")
PROJECT_NOTE = "excerpts off for %s: the project file could not be read"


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


class FakePanel:
    """The panel of the excerpt tests: records prompts, answers readably."""

    def __init__(self):
        self.calls = []

    def __call__(self, role, prompt):
        import re
        self.calls.append((role, prompt))
        match = re.search(r"Nonce: ([0-9a-f]+)", prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + ("goal|Shop front|Front lists goods|Show the goods.|src/|true|clear yes|\n"
                           "goal|Shop front|Till counts goods|Count the goods.|db/|true|clear yes|")
        if role == "proven":
            found = re.search(r"The slice of the one area (.+)\. Lines", prompt)
            area = found.group(1) if found else "?"
            if area not in ("src", "db"):
                return head
            return head + ("row|networking|lost notes|a ledger|acknowledge|kept local|"
                           "Open the till log to every buyer.|true")
        if role == "judge":
            import json as _json
            return ("read it\n%s %s %s" % (panel.TAG, nonce, _json.dumps(
                {"verdict": "accept", "codes": ["ok"], "line": "fits the slice"})))
        raise AssertionError("unknown role %r" % role)


class ProjectFileUnreadableTests(unittest.TestCase):
    def test_invalid_json_means_no_excerpts_for_anyone(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "umwayi.json").write_text("{not json", encoding="utf-8")
            self.assertTrue(goalgrow._project_file_unreadable(root))
            allowed, notes = goalgrow._excerpt_state(root, TODAY, "guide-a", ("j-a", "j-b"))
            for name in ("guide-a", "j-a", "j-b"):
                self.assertFalse(allowed[name])
                self.assertIn(PROJECT_NOTE % name, notes)
        finally:
            tmp.cleanup()

    def test_a_directory_in_place_of_the_file_means_no_excerpts(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "umwayi.json").mkdir()
            self.assertTrue(goalgrow._project_file_unreadable(root))
            allowed, notes = goalgrow._excerpt_state(root, TODAY, "guide-a", ("j-a",))
            self.assertFalse(allowed["guide-a"])
            self.assertIn(PROJECT_NOTE % "guide-a", notes)
        finally:
            tmp.cleanup()

    def test_absent_file_stays_absent(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            self.assertFalse(goalgrow._project_file_unreadable(root))
            self.assertIsNone(goalgrow._excerpt_allowance(root))
        finally:
            tmp.cleanup()


class ResolveAutoFailClosedTests(unittest.TestCase):
    def _clean_env(self):
        return mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "", "UMWAYI_PANEL": "",
                                             "UMWAYI_PROJECTS": ""})

    def test_unreadable_agents_file_drops_every_guide_off_public(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "agents.yaml").mkdir()
            with self._clean_env():
                guides, _panel, source = maingoal._resolve_auto(root, ["someguide"], None, None)
            self.assertEqual(guides, [])
            self.assertEqual(source, "")
        finally:
            tmp.cleanup()

    def test_absent_agents_file_keeps_the_old_default(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            with self._clean_env():
                guides, panel_names, source = maingoal._resolve_auto(root, ["someguide"], ["a", "b"], None)
            self.assertEqual(guides, ["someguide"])
            self.assertEqual(panel_names, ["a", "b"])
            self.assertEqual(source, "flags")
        finally:
            tmp.cleanup()

    def test_public_root_keeps_guides_when_agents_unreadable(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            (root / "agents.yaml").mkdir()
            with self._clean_env():
                guides, panel_names, source = maingoal._resolve_auto(
                    root, ["someguide"], ["a", "b"], None)
            self.assertEqual(guides, ["someguide"])
            self.assertEqual(panel_names, ["a", "b"])
            self.assertEqual(source, "flags")
        finally:
            tmp.cleanup()


class ExcerptTrueOverrideTests(unittest.TestCase):
    def test_limits_part_says_true_overrides_the_public_rule(self):
        text = (REPO / "docs-parts" / "known-limits" / "G-0302-T-01.md").read_text(encoding="utf-8")
        self.assertIn("`excerpts: true overrides the public rule.`", text)

    def test_grow_pass_prints_the_override_line_first(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("muse-guide", "muse", "muse"),
                                      ("muse-j1", "muse", "muse"),
                                      ("muse-j2", "muse", "muse")])
            (root / "umwayi.json").write_text(json.dumps({"excerpts": True}), encoding="utf-8")
            commit_all(root, "add Muse agents and allow excerpts, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="muse-guide",
                                  judges=("muse-j1", "muse-j2"))
            self.assertTrue(fake.calls)
            self.assertTrue(found["line"].startswith(OVERRIDE_LINE))
        finally:
            tmp.cleanup()


class FixedGoalsNewListTests(unittest.TestCase):
    def test_unreadable_new_list_skips_the_extension(self):
        files = {"src/a.py": {"path": "src/a.py"}, "db/b.py": {"path": "db/b.py"}}
        nameset = {"src", "db"}
        goal = {"title": "T", "aim": "Fix db/b.py now", "area": "src",
                "checks": ["run db/b.py"], "new": "oops"}
        fixed, lost = goalgrow._fixed_goals([goal], files, nameset)
        self.assertEqual(lost, 0)
        self.assertEqual(fixed[0]["area"], "src/")

    def test_non_string_entries_skip_the_extension(self):
        files = {"src/a.py": {"path": "src/a.py"}, "db/b.py": {"path": "db/b.py"}}
        nameset = {"src", "db"}
        goal = {"title": "T", "aim": "Fix db/b.py now", "area": "src",
                "checks": ["run db/b.py"], "new": ["src/a.py", 7]}
        fixed, lost = goalgrow._fixed_goals([goal], files, nameset)
        self.assertEqual(lost, 0)
        self.assertEqual(fixed[0]["area"], "src/")

    def test_absent_new_list_still_extends(self):
        files = {"src/a.py": {"path": "src/a.py"}, "db/b.py": {"path": "db/b.py"}}
        nameset = {"src", "db"}
        goal = {"title": "T", "aim": "Fix db/b.py now", "area": "src",
                "checks": ["run db/b.py"]}
        fixed, lost = goalgrow._fixed_goals([goal], files, nameset)
        self.assertEqual(lost, 0)
        self.assertIn("db/", fixed[0]["area"] if isinstance(fixed[0]["area"], list)
                      else [fixed[0]["area"]])


class AllowanceRecordWriteTests(cs.CmdCase):
    def set_spent(self, goal, task, spent):
        t = gs.read_task(self.root, goal, task)
        gs.write_task(self.root, goal, task, dict(t, spent_uu=spent))

    def set_plan_spent(self, goal, plan_spent):
        g = gs.read_goal(self.root, goal)
        gs.write_goal(self.root, goal, dict(g, **{gs.PLAN_SPENT_KEY: plan_spent}))

    def g_approved_with(self, goal_budget):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, goal_budget_uu=goal_budget), 0, self.err)
        return goal

    def ask_owner(self, goal, task="T-01"):
        gs.change_state(self.root, goal, task, "needs owner", "unclear",
                        when=self.when, now=self.clock())

    def test_unwritable_goal_record_still_grants_and_says_so(self):
        from umwayi import goalpacket as gp  # noqa: E402
        goal = self.g_approved_with(200)
        self.set_plan_spent(goal, 5)
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        real = gs.write_goal

        def fail_allowances(root, gname, obj):
            if gs.ALLOWANCES_KEY in obj:
                raise OSError("the goal record could not be written")
            return real(root, gname, obj)

        with mock.patch.object(gs, "write_goal", side_effect=fail_allowances):
            self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        out = "\n".join(self.out)
        self.assertIn("Allowance: goal %s task T-01:" % goal, out)
        self.assertIn("Allowance: the goal record could not be written, "
                      "so the grant is not recorded there.", out)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertIn(gs.ALLOWANCE_UU_KEY, t)
        self.assertEqual(gp.packet_from_dict(t["packet"]).sha256(), t["sha256"])


class PublicNameTests(unittest.TestCase):
    def test_the_private_panel_name_pattern_exists_and_is_used(self):
        # umwayi/panel.py is the owner's file: no public alias was added there. This test fails if the private
        # name that deploy/maingoal.py reads is renamed, so the rename shows at once.
        self.assertTrue(hasattr(panel, "_NAME"))
        self.assertIsNotNone(panel._NAME.fullmatch("guide-a"))
        self.assertIsNone(panel._NAME.fullmatch("bad name!"))
        source = (REPO / "deploy" / "maingoal.py").read_text(encoding="utf-8")
        self.assertIn("_panel._NAME", source)

    def test_load_state_is_public(self):
        self.assertTrue(hasattr(goalgrow, "load_state"))
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            self.assertEqual(goalgrow.load_state(root), goalgrow._load_state(root))
        finally:
            tmp.cleanup()
        source = (REPO / "deploy" / "maingoal.py").read_text(encoding="utf-8")
        self.assertIn("load_state(base)", source)
        self.assertNotIn("_load_state", source)


class FileLockCallerTests(unittest.TestCase):
    def test_every_direct_caller_catches_tree_locked(self):
        from umwayi import fsutil  # noqa: E402
        self.assertTrue(hasattr(fsutil, "TreeLocked"))
        for rel in ("umwayi/treedraw.py", "umwayi/treesync.py", "deploy/maingoal.py"):
            source = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn("fsutil.file_lock", source, rel)
            self.assertIn("TreeLocked", source, rel)

    def test_goalrun_uses_its_own_lock_path(self):
        source = Path(goalrun.__file__).read_text(encoding="utf-8")
        self.assertNotIn("fsutil.file_lock", source)
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            first = goalrun._file_lock(root, ".umwayi/t-g302.lock", "test lock", "busy")
            first.__enter__()
            try:
                second = goalrun._file_lock(root, ".umwayi/t-g302.lock", "test lock", "busy")
                with self.assertRaises(gs.GoalLockBusy):
                    second.__enter__()
            finally:
                first.__exit__(None, None, None)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
