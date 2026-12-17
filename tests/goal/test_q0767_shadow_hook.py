"""Q-0767: goalrun reads the builder's diff with the shadow guard before the tester starts.

Fake agents are real child processes and git is real, as in test_fix_try_runner.py. The diff the guard reads is
replaced in two tests, so a test file that the base commit never had can still be said to lose a test name.
"""

import inspect
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_fix_try_runner as base
from umwayi import goalci
from umwayi import goalrun as gr

T1 = base.T1

DIFF_DROP = """diff --git a/tests/goal/test_sample.py b/tests/goal/test_sample.py
--- a/tests/goal/test_sample.py
+++ b/tests/goal/test_sample.py
@@ -1,4 +1,2 @@
 import unittest
-def test_one():
-    assert True
 def test_two():
"""

DIFF_KEEP = """diff --git a/tests/goal/test_sample.py b/tests/goal/test_sample.py
--- a/tests/goal/test_sample.py
+++ b/tests/goal/test_sample.py
@@ -1,3 +1,4 @@
 import unittest
 def test_one():
     assert True
+    assert True
"""


class RunTests(base.FixCase):
    def run_with(self, diff):
        goal = self.approved(n=1)
        scripts = [{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                   {"steps": rs.check_steps(), "spend": 1}]
        with mock.patch.object(gr.GIT, "fix_diff", return_value=diff):
            out = self.run_task(goal, T1, scripts)
        return goal, out

    def test_a_shadow_flagged_task_fails_before_the_tester_starts(self):
        _goal, out = self.run_with(DIFF_DROP)
        self.assertEqual((out.state, out.reason, out.word), ("failed", "tests", "check_failed"))
        self.assertEqual(self.children.started(), 1)  # the builder only

    def test_a_task_that_passes_the_guard_starts_the_tester(self):
        _goal, out = self.run_with(DIFF_KEEP)
        self.assertEqual(out.state, "in review")
        self.assertGreaterEqual(self.children.started(), 2)

    def test_a_real_clean_diff_passes_the_guard(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.state, "in review")


class StopTests(unittest.TestCase):
    def test_review_runs_neither_helper_when_the_guard_flags_the_diff(self):
        run = gr._Run.__new__(gr._Run)
        run.shadow_check = lambda: True
        run.tester_run = mock.Mock()
        run.check_run = mock.Mock()
        run.review_side_by_side = mock.Mock()
        run.review()
        run.tester_run.assert_not_called()
        run.check_run.assert_not_called()
        run.review_side_by_side.assert_not_called()


class NoWorktreeTests(unittest.TestCase):
    def test_a_run_with_no_worktree_reads_as_a_pass(self):
        run = gr._Run.__new__(gr._Run)
        run.root, run.worktree, run.base = "root", None, "base"
        with mock.patch.object(gr.GIT, "fix_diff", side_effect=ValueError("this command needs a worktree")):
            self.assertFalse(run.shadow_check())

    def test_a_refused_diff_reads_as_a_pass(self):
        run = gr._Run.__new__(gr._Run)
        run.root, run.worktree, run.base = "root", "wt", "base"
        with mock.patch.object(gr.GIT, "fix_diff", side_effect=gr.gg.Refused("dirty")):
            self.assertFalse(run.shadow_check())


class NoAliasTests(unittest.TestCase):
    def test_goalrun_names_the_guard_and_defines_no_alias(self):
        source = inspect.getsource(gr)
        self.assertIn("goalci.shadow_guard(", source)
        self.assertFalse([n for n in vars(gr) if n.startswith("shadow_") or n == "shadow_guard"])
        self.assertIs(gr.goalci, goalci)


if __name__ == "__main__":
    unittest.main()
