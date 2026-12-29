"""G-0422 (the owner, 2026-12-21): the project has been running; its approvals live on another machine. A root with no approved goal
of its own copies the facts of the approval template (names, words, one budget) as `_approve_as_before` copies an approved goal.
The commands are the real `goal approve`; the judges are not asked here."""
import json
import os
from unittest import mock

from deploy import panelstep
from tests.test_panel_approves import MORE_AGENTS, Case
from umwayi import approvaltemplate as at
from umwayi import goalstate as gs


def template(**kw):
    base = {"version": 1, "goal": "G-0329", "guide": "claude-guide", "builder": "claude-build", "tester": "kiro-test",
            "last_builder": "claude-build", "last_tester": "kiro-test", "builder_model": "sonnet", "builder_effort": "high",
            "tester_model": "", "tester_effort": "", "task_uu": 30, "built": 1000}
    base.update(kw)
    return base


class TemplateTests(Case):
    def setUp(self):
        super().setUp()
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + MORE_AGENTS.replace("{work}", str(self.work)),
                        encoding="utf-8")
        self.allow("panel_approve")
        self.said = []
        patch = mock.patch.dict(os.environ, {"UMWAYI_STANDBY_JUDGE": "0"})  # N37: these tests pin the template words and the turn order, not the judge seats the hold keeps free
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, **kw):
        at.write(template(**kw), self._target())

    def _target(self):
        target = at.path_of(self.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def first(self, **kw):
        goal = self.g_start()
        return goal, panelstep._approve_as_before(str(self.root), goal, self.said.append, **kw)

    def test_no_template_says_so_and_approves_nothing(self):
        goal, ok = self.first(builders=("claude-build",), testers=("kiro-test",))
        self.assertFalse(ok)
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        self.assertTrue(any("no_template" in line for line in self.said), self.said)

    def test_a_bad_template_is_no_template(self):
        self._target().write_text(json.dumps(dict(template(), text="a plan")), encoding="utf-8")
        goal, ok = self.first(builders=("claude-build",), testers=("kiro-test",))
        self.assertFalse(ok)
        self.assertTrue(any("no_template" in line for line in self.said), self.said)

    def test_the_template_words_and_budget_are_copied(self):
        self.put()
        goal, ok = self.first()
        self.assertTrue(ok, self.said)
        g = gs.read_goal(self.root, goal)
        self.assertTrue(g["approved"])
        self.assertEqual((g["builder"], g["tester"]), ("claude-build", "kiro-test"))
        packet = gs.read_task(self.root, goal, "T-01")["packet"]
        self.assertEqual((packet["model"], packet["effort"], packet["budget_uu"]), ("sonnet", "high", 150))  # G-0681f: no past task, so the size class table (150 UU for 1-3 files) replaces the floor of 30

    def test_the_builders_take_their_turn_after_the_last_builder_of_the_template(self):
        self.put(last_builder="claude-build")
        goal, ok = self.first(builders=("claude-build", "oc-build"), testers=("kiro-test",))
        self.assertTrue(ok, self.said)
        self.assertEqual(gs.read_goal(self.root, goal)["builder"], "oc-build")

    def test_a_builder_of_a_helper_that_needs_words_the_template_lacks_is_passed_over(self):
        self.put(builder_model="", builder_effort="", builder="oc-build", last_builder="oc-build")
        goal, ok = self.first(builders=("claude-build", "oc-build"), testers=("kiro-test",))
        self.assertTrue(ok, self.said)
        self.assertEqual(gs.read_goal(self.root, goal)["builder"], "oc-build")

    def test_a_root_with_an_approved_goal_ignores_the_template(self):
        self.put(task_uu=999)
        self.g_approved()
        goal, ok = self.first(builders=("claude-build", "oc-build"))
        self.assertTrue(ok, self.said)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["packet"]["budget_uu"], 999)
