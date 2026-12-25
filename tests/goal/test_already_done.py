"""A build that changed no file of its task, with every listed file already there, ends as `already_done` (G-M0110)."""

import os
import tempfile
import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import fsutil, goalloop, goalpacket as gp, goalrun as gr, goalstate as gs, goalwhy
from umwayi import goal as gl

CODE, TEST = "umwayi/piece1.py", "tests/goal/test_piece1.py"
OWN = ("docs-parts/status-log/G-0001-T-01.md", "docs-parts/known-limits/G-0001-T-01.md")


class AlreadyDoneTests(unittest.TestCase):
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

    def test_only_own_files_changed_and_every_listed_file_exists(self):
        self.make(CODE, TEST)
        self.assertTrue(gr.already_done([OWN[0], OWN[1]], (CODE, TEST), OWN, self.tree))

    def test_nothing_changed_at_all_and_every_listed_file_exists(self):
        self.make(CODE, TEST)
        self.assertTrue(gr.already_done([], (CODE, TEST), OWN, self.tree))

    def test_a_changed_listed_file_is_work(self):
        self.make(CODE, TEST)
        self.assertFalse(gr.already_done([OWN[0], CODE], (CODE, TEST), OWN, self.tree))

    def test_a_missing_listed_file_is_left_to_nothing_built(self):
        self.make(CODE)
        self.assertFalse(gr.already_done([OWN[0]], (CODE, TEST), OWN, self.tree))
        self.assertTrue(gr.nothing_built([OWN[0]], (CODE, TEST), OWN, self.tree))

    def test_a_path_under_a_listed_folder_is_work(self):
        self.make(CODE)
        self.assertFalse(gr.already_done(["docs/new/a.md"], (CODE, "docs/new/"), OWN, self.tree))

    def test_a_packet_of_only_a_folder_is_not_judged(self):
        self.assertFalse(gr.already_done([], ("docs/new/",), OWN, self.tree))

    def test_values_that_cannot_be_read_are_false(self):
        for changed, files in ((None, (CODE,)), ([], None), ([], (7, None, ""))):
            with self.subTest(changed=changed, files=files):
                self.assertFalse(gr.already_done(changed, files, OWN, self.tree))

    def test_the_cause_is_failed_with_the_reason_empty(self):
        self.assertEqual(gp.CAUSES["already_done"], ("failed", "empty"))
        self.assertEqual(gp.reason_for("already_done"), ("failed", "empty"))


class RunTests(cs.CmdCase):
    """A real task run: every listed file exists on main (right or wrong), the builder changes none of them."""

    def exists_on_main(self, content):
        for rel in ("umwayi/piece1.py", "tests/goal/test_piece1.py"):
            full = self.root / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")
        rs.git(self.root, "add", "umwayi/piece1.py", "tests/goal")
        rs.git(self.root, "commit", "-q", "-m", "files already there")

    def run_idle_builder(self, content):
        self.exists_on_main(content)
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(files={}), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1}]
        code = self.call("run", goal, scripts=scripts)
        return goal, code

    def test_a_task_whose_files_exist_ends_failed_already_done_and_no_tester_starts(self):
        goal, code = self.run_idle_builder("x = 1\n")
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.task_state(goal), ("failed", "empty"))
        self.assertEqual(self.children.started(), 1, "only the builder started: the tester never saw the task")

    def test_files_that_exist_with_wrong_content_are_not_passed(self):
        goal, _code = self.run_idle_builder("this is not the code the task asks for\n")
        self.assertEqual(self.task_state(goal), ("failed", "empty"))
        self.assertNotIn(self.task_state(goal)[0], ("in review", "merged"))
        self.assertEqual(self.children.started(), 1)
        self.assertIn("Cause: already_done.", self.last_entry())

    def last_entry(self):
        from umwayi import logbook
        return [e.checked for e in logbook.read_checked_chain(self.root)[0] if e.source == gs.SOURCE][-1]

    def test_the_owner_list_the_why_file_and_the_report_say_already_done_in_words(self):
        goal, _code = self.run_idle_builder("x = 1\n")
        listed = [x for x in goalloop.waiting_for_owner(gl.make_ctx(self.root, out=self.out.append)) if goal in x]
        self.assertEqual(len(listed), 1, listed)
        self.assertIn("already_done", listed[0])
        self.assertIn("every file the task lists was already there", listed[0])
        why = fsutil.read_regular(goalwhy.path(self.root, goal, "T-01"), goalwhy.MAX_BYTES + 1).decode("utf-8")
        self.assertIn("already_done", why)
        self.assertIn("every file the task lists was already there", why)
        self.out.clear()
        self.assertEqual(self.call("report", goal), 0, self.err)
        report = "\n".join(self.out)
        self.assertIn("- Cause: already_done", report)
        self.assertIn(gp.ALREADY_DONE_SENTENCE, report)
        self.assertIn("did not check that those files are right", report)


if __name__ == "__main__":
    unittest.main()
