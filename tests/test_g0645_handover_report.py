"""G-0645 (R14 of the e2e29 review): the report of a task whose builder handed a diff over and then ended with no commit.

The line `Hand over: ... the diff (2895 bytes)` counted the whole hand over text, not the diff. The report then said `Branch:
none`, `Files changed: 0` and `builder unmeasured` with no word on where the handed diff went. The diff was not dropped: its files
stay in the worktree, uncommitted, because no helper committed them. Now the report says so, and says why a role is unmeasured."""
import unittest

from tests.goal import test_failed_report as tfr
from umwayi import goal, handover


class NoCommitReportTests(tfr.FailedReportCase):
    def test_a_builder_that_left_a_file_of_its_scope_has_it_in_the_wip_commit(self):
        # G-0708: since G-0706e a file of the task's scope is kept in one WIP commit, so the branch and tip are recorded and nothing waits uncommitted
        # G-0716p (E42-55): an exit 0 with this file is now committed for by umwayi and goes on to the tester (the old run ended at once as no commit and
        # the WIP commit held the file). The tester fails it here, so the report still names the branch and tip and nothing waits uncommitted.
        from tests.goal import runsupport as rs
        goal_id, code = self.run_goal([{"steps": [{"write": "umwayi/piece1.py", "text": "x\n"}, {"exit": 0}], "spend": 1},
                                       {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual(code, 2, self.err)
        text = self.report(goal_id)
        self.assertIn("- Branch: umwayi/g-0001-t-01, tip ", text)
        self.assertNotIn("- Uncommitted:", text)

    def test_a_builder_that_left_files_uncommitted_says_where_they_are(self):
        # G-0708: a file outside the scope is never put in the WIP commit, so it still waits in the worktree and the report says where
        # G-0716p (E42-55): an exit 0 is committed for by umwayi, so this builder exits 1: only then is no commit made and the out of scope file left
        goal_id, code = self.run_goal([{"steps": [{"write": "docs/outside-scope.md", "text": "x\n"}, {"exit": 1}], "spend": 1}])
        self.assertEqual(code, 2, self.err)
        text = self.report(goal_id)
        self.assertIn("- Branch: (none), tip (none) (no commit was recorded)", text)
        line = next(x for x in text.splitlines() if x.startswith("- Uncommitted:"))
        self.assertIn("1 file(s) stay in the worktree, not committed", line)
        self.assertIn("docs/outside-scope.md", line)
        self.assertIn("not dropped", line)
        self.assertIn("Files changed 0", line)

    def test_a_task_with_a_commit_has_no_uncommitted_line(self):
        goal_id, _ = self.failed_by_the_tester()
        self.assertNotIn("- Uncommitted:", self.report(goal_id))

    def failed_by_the_tester(self):
        from tests.goal import runsupport as rs
        return self.run_goal([{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                              {"steps": rs.tester_steps(("fail",)), "spend": 2}])


class UnmeasuredTests(unittest.TestCase):
    def test_a_role_without_a_number_gets_its_reason(self):
        got = goal._unmeasured_line({"measured_uu": {"builder": None, "tester": 5}})
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("- Unmeasured: builder: the ledger holds no measured settle"))
        self.assertNotIn("tester", got[0].split(":")[1])

    def test_all_measured_or_none_kept_says_nothing(self):
        self.assertEqual(goal._unmeasured_line({"measured_uu": {"builder": 3}}), [])
        self.assertEqual(goal._unmeasured_line({}), [])


class HandoverLineTests(unittest.TestCase):
    def test_the_size_in_the_sent_line_is_the_whole_text(self):
        self.assertIn("(2895 bytes in all)", handover.LINE_SENT % ("a", handover.cause_words(None), "b", 2895))

    def test_the_diff_line_names_the_diff_part_and_the_files_left(self):
        line = handover.LINE_DIFF % (1200, 3)
        self.assertTrue(line.startswith("The diff part is 1200 bytes"))
        self.assertIn("3 file(s) are not committed and stay in the worktree", line)


if __name__ == "__main__":
    unittest.main()
