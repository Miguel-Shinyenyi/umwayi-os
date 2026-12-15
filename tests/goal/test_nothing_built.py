"""A build that made nothing fails at once, and its next try is a first build (the outside builder, 2026-12-14).

Seen live on 2026-12-14 (goal G-0193 task T-02): a builder changed none of the task's files and wrote only its two docs
parts. A file the task had to make, its test file, was not there. The run still paid for a tester, and each of the
three fix tries that made the test file was refused by the fix scope, so the task could not pass and went to the owner.

Fake agents are real child processes and git is real, as in test_fix_try_runner.py.
"""

import os
import tempfile
import unittest

from tests.goal import runsupport as rs
from tests.goal import test_fix_try_runner as base
from umwayi import goalpacket as gp
from umwayi import goalrun as gr

T1 = base.T1
CODE, TEST = "umwayi/piece1.py", "tests/goal/test_piece1.py"
OWN = ("docs-parts/status-log/G-0001-T-01.md", "docs-parts/known-limits/G-0001-T-01.md")


class RuleTests(unittest.TestCase):
    """`nothing_built` alone: plain values in, a bool out."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tree = self.tmp.name

    def make(self, *paths):
        for p in paths:
            full = os.path.join(self.tree, p)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write("x\n")

    def test_only_the_docs_parts_changed_and_a_listed_file_is_missing(self):
        self.make(CODE)
        self.assertTrue(gr.nothing_built([OWN[0], OWN[1]], (CODE, TEST), OWN, self.tree))

    def test_a_changed_listed_file_is_work(self):
        self.make(CODE)
        self.assertFalse(gr.nothing_built([OWN[0], CODE], (CODE, TEST), OWN, self.tree))

    def test_every_listed_file_there_and_none_changed_is_left_to_the_tester(self):
        # the work may already be on main: the tester decides, as before
        self.make(CODE, TEST)
        self.assertFalse(gr.nothing_built([OWN[0]], (CODE, TEST), OWN, self.tree))

    def test_a_path_under_a_listed_folder_is_work(self):
        self.assertFalse(gr.nothing_built(["docs/new/a.md"], ("docs/new/", TEST), OWN, self.tree))

    def test_a_missing_listed_folder_alone_is_not_a_missing_file(self):
        self.assertFalse(gr.nothing_built([OWN[0]], ("docs/new/",), OWN, self.tree))

    def test_a_packet_that_lists_only_the_own_parts_is_not_judged(self):
        self.assertFalse(gr.nothing_built([OWN[0]], OWN, OWN, self.tree))

    def test_values_that_cannot_be_read_are_false(self):
        for changed, files in ((None, (CODE,)), ([OWN[0]], None), ([OWN[0]], (7, None, ""))):
            with self.subTest(changed=changed, files=files):
                self.assertFalse(gr.nothing_built(changed, files, OWN, self.tree))

    def test_the_cause_and_its_reason(self):
        self.assertEqual(gp.reason_for("nothing_built"), ("failed", "empty"))
        self.assertEqual(gr.EMPTY_REASON, "empty")
        self.assertIn("empty", gp.REASONS["failed"])


class RunTests(base.FixCase):
    """A real task run and real fix tries."""

    def empty_task(self):
        """The first build writes only its status part: no file of the packet."""
        goal = self.approved(n=1)
        files = gp.packet_from_dict(self.record_of(goal)["packet"]).files
        self.assertIn(CODE, files)
        self.assertIn(TEST, files)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(files={}), "spend": 2},
                                       {"steps": rs.tester_steps(), "spend": 1}])
        return goal, out

    def record_of(self, goal):
        return self.record(goal)

    def test_the_build_fails_at_once_and_no_tester_starts(self):
        goal, out = self.empty_task()
        self.assertEqual((out.state, out.reason, out.word), ("failed", "empty", "nothing_built"))
        self.assertEqual(self.children.started(), 1, "only the builder started: no tester was paid for")
        self.assertIn("Cause: nothing_built.", self.last_state_entry().checked)

    def test_the_next_try_may_make_the_listed_test_file_and_passes(self):
        goal, _out = self.empty_task()
        out = self.fix(goal, [{"steps": base.fix_builder(1, files={CODE: "x = 2\n", TEST: "assert True\n"}), "spend": 1},
                              {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.state, "in review")
        self.assertEqual(self.tries(goal), [(1, "passed")])

    def test_the_next_try_is_still_held_to_the_files_of_the_packet(self):
        goal, _out = self.empty_task()
        out = self.fix(goal, [{"steps": base.fix_builder(1, files={CODE: "x = 2\n", "umwayi/other.py": "y = 1\n"}),
                               "spend": 1}])
        self.assertEqual((out.state, out.reason), ("failed", "scope"))
        self.assertEqual(out.word, "file_outside_packet")

    def test_a_next_try_that_makes_nothing_again_is_empty_again(self):
        goal, _out = self.empty_task()
        out = self.fix(goal, [{"steps": base.fix_builder(1, files={}, extra=[
            {"write": "docs-parts/status-log/G-0001-T-01.md", "text": rs.STATUS_PART + "\nAgain.\n"}]), "spend": 1}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "empty", "nothing_built"))

    def test_after_a_failed_check_a_fix_try_still_may_not_make_a_test_file(self):
        # only a test file the plan lists is open: a build that made nothing, or a plan listed file
        goal = self.failed_task()
        out = self.fix(goal, [{"steps": base.fix_builder(1, files={"tests/goal/test_unplanned.py": "assert True\n"}),
                               "spend": 1},
                              {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.word, "fix_scope")


if __name__ == "__main__":
    unittest.main()
