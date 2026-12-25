"""G-0619: gaps the audit of PR 562 found after the first builders: the panel short line, the lock pass over line, the lane line that
names a refusal, the report of a goal that never ran, and a blocked row that stays within 400 characters."""
import unittest
from unittest import mock

from deploy import container
from umwayi import goal, goalloop, goalrun, goalstate as gs
from umwayi.errors import UmwayiError


class PanelShortLine(unittest.TestCase):
    def test_some_signed_in_the_panel_goes_on(self):
        self.assertEqual(container.panel_short_line("self", 2, platforms=("claude-code", "muse", "opencode")),
                         "project self: 2 of 3 panel platforms signed in: the panel needs one helper each of claude-code, muse and opencode. "
                         "It goes on with the platforms that are signed in; a platform that is not signed in sits out its seats.")

    def test_none_signed_in_keeps_the_old_words(self):
        self.assertEqual(container.panel_short_line("self", 0, platforms=("claude-code", "muse", "opencode")),
                         "project self: 0 of 3 panel platforms signed in: the panel needs one helper each of claude-code, muse and opencode "
                         "and will do nothing in this container.")


class VersionRead(unittest.TestCase):
    def test_a_version_that_ends_a_sentence_is_read(self):  # 8b: copilot printed `1.0.128.` and the log said unknown
        for text, want in (("GitHub Copilot CLI 1.0.128.\nRun 'copilot update'", "1.0.128"), ("v2.3.0", "2.3.0"), ("amp 0.0.1797508834", "0.0.1797508834")):
            self.assertEqual(container._VERSION.search(text).group(1), want)

    def test_four_numbers_are_still_not_a_version(self):
        self.assertIsNone(container._VERSION.search("1.2.3.4"))


class RolesWords(unittest.TestCase):
    def test_the_approval_line_says_where_the_roles_came_from(self):
        from deploy import panelstep
        self.assertEqual(panelstep.roles_words(("a",), ()), "the roles drawn for it")
        self.assertEqual(panelstep.roles_words((), ("t",)), "the roles drawn for it")
        self.assertEqual(panelstep.roles_words((), ()), "the roles")


class LockPassedOver(unittest.TestCase):
    def test_a_held_task_lock_is_named_once_per_run(self):
        said, skipped = [], set()
        ctx = mock.Mock(root="r", say=said.append)
        with mock.patch.object(gs, "list_goals", return_value=["G-0001"]), \
                mock.patch.object(gs, "read_goal", return_value={"approved": True, "stopped": False}), \
                mock.patch.object(goalrun, "queued_candidates", return_value=["T-01"]), \
                mock.patch.object(gs, "task_free", return_value=False):
            self.assertIsNone(goal._next_runnable(ctx, None, skipped))
            self.assertIsNone(goal._next_runnable(ctx, None, skipped))
        self.assertEqual(said, ["Refill: goal G-0001 task T-01 is passed over: another run holds its task lock."])


class LaneLine(unittest.TestCase):
    def line(self, cause):
        ctx = mock.Mock(root="r")
        with mock.patch.object(goalloop, "_owner_waiting_count", return_value=0), \
                mock.patch.object(goalloop, "_ready_total", return_value=0), \
                mock.patch.object(goalloop, "_max_ready_plans", return_value=3), \
                mock.patch.object(goal, "_main_module", return_value=""), \
                mock.patch.object(gs, "list_goals", return_value=["G-0001"]), \
                mock.patch.object(gs, "read_goal", return_value={"refused": bool(cause)}), \
                mock.patch.object(goalloop.refusalnote, "cause_of", return_value=cause):
            return goalloop._lane_line(ctx, "failed")

    def test_a_refused_plan_names_its_cause_not_a_failed_run(self):
        line = self.line("protected: task 1, a file of the plan is under the protected entry .github/")
        self.assertIn("the plan of goal G-0001 was refused (protected: task 1", line)
        self.assertNotIn("the planning run failed", line)

    def test_a_failed_run_with_no_refusal_keeps_the_old_words(self):
        self.assertIn("the planning run failed", self.line(""))


class BlockRow(unittest.TestCase):
    def test_the_row_stays_within_400_characters_with_or_without_the_helper(self):
        b = {"rule": "none", "answer": "Ask me first", "type": "tool_str_replace_editor"}
        long = goalrun.block_recommendation("G-M0094", "T-01", b, "u-bedrock-opencode-gptoss20b", "opencode")
        self.assertLessEqual(len(long), 400)
        short = goalrun.block_recommendation("G-0001", "T-01", {"rule": "none", "answer": "Ask me first", "type": "tool_edit"},
                                             "claude-build", "claude-code")
        self.assertIn("builder claude-build on claude-code", short)
        self.assertLessEqual(len(short), 400)


class NoRunReport(unittest.TestCase):
    def test_a_goal_that_never_ran_does_not_say_docs_current(self):
        from tests.goal import test_blocked as tb

        class T(tb.BlockedBuilderTests):
            def test_x(self):
                goal_id = self.approved(1)
                text = "\n".join(goal.report_lines(self.ctx(), goal_id))
                assert "Docs: not checked, no task of this goal has run" in text, text
                assert "Docs: current" not in text
                assert "No task has run yet, so it holds no run either." in text

        result = unittest.TextTestRunner(stream=open("/dev/null", "w")).run(unittest.TestSuite([T("test_x")]))
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)


if __name__ == "__main__":
    unittest.main()
