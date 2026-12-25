"""G-0658: the one tester retry of G-0653 end to end through the real `panelstep.answer` (judges, `_needs_you_step`, `may_answer`,
`_give_after`, the real answer command). Shadow mode, every recorded check unclear: the task gets another tester and is queued again.
A mixed result is not retried. Fakes: the judges, the list of tester verdicts, the next tester."""
from unittest import mock

from deploy import panelstep
from tests.test_g0437_panel_answers_needs_you import Base
from umwayi import goalstate as gs, needsyou

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class TesterRetryEndToEnd(Base):
    def go(self, verdicts):
        goal = self.needs_owner("unclear")
        self.roles(goal)
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        with mock.patch.object(panelstep, "tester_verdicts", lambda root, g, t: verdicts), \
                mock.patch.object(needsyou, "next_tester", lambda *a, **k: "muse-test"):
            got = self.vote(goal)
        return goal, got

    def test_all_unclear_checks_end_queued_again_with_another_tester(self):
        goal, got = self.go(["unclear", "unclear"])
        self.assertEqual(got, "answered_yes", self.out)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["state"], "queued", self.out)
        self.assertEqual(gs.task_roles(gs.read_goal(self.root, goal), t)["tester"], "muse-test")
        self.assertTrue(any("tester muse-test" in o for o in self.out), self.out)

    def test_a_mixed_result_gets_no_other_tester(self):
        goal, got = self.go(["unclear", "fail"])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertNotEqual(gs.task_roles(gs.read_goal(self.root, goal), t)["tester"], "muse-test", self.out)
        self.assertFalse(any("tester muse-test" in o for o in self.out), self.out)
