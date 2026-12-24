"""Scan 5 (Q-0371): the task runs take the run lock shared, and a step that needs the root to itself lost to them every
time. As a readers and writers lock that prefers the writer: while a step waits (a small, fresh file), no new task run
takes the lock; the step's own process is not held back, and an old wish holds nothing."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalrun as gr
from umwayi import goalstate as gs


class WantedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".umwayi").mkdir()
        self.want = self.root / gr.RUN_WANT_REL

    def other_wants(self):
        self.want.write_text("1", encoding="ascii")  # another process

    def test_with_no_wish_task_runs_share_the_lock_as_before(self):
        with gr.run_lock(self.root, shared=True), gr.run_lock(self.root, shared=True):
            self.assertFalse(gr.run_wanted(self.root))

    def test_while_another_process_waits_no_new_task_run_takes_the_lock(self):
        self.other_wants()
        self.assertTrue(gr.run_wanted(self.root))
        with self.assertRaises(gs.GoalLockBusy) as cm:
            with gr.run_lock(self.root, shared=True):
                pass
        self.assertIn("waits for the running tasks to end", str(cm.exception))

    def test_the_process_that_waits_is_not_held_back_by_its_own_wish(self):
        gr.want_run(self.root)
        self.assertEqual(self.want.read_text(encoding="ascii").split()[0], str(os.getpid()))
        self.assertFalse(gr.run_wanted(self.root))
        with gr.run_lock(self.root, shared=True):
            pass

    def test_a_wish_older_than_its_time_holds_nothing(self):
        self.other_wants()
        st = os.stat(self.want)
        self.assertFalse(gr.run_wanted(self.root, now=st.st_mtime + gr.RUN_WANT_S + 1))
        self.assertTrue(gr.run_wanted(self.root, now=st.st_mtime + gr.RUN_WANT_S - 1))

    def test_taking_the_lock_alone_ends_the_wish(self):
        self.other_wants()
        with gr.run_lock(self.root):
            self.assertFalse(self.want.exists())
        with gr.run_lock(self.root, shared=True):
            pass

    def test_the_lock_alone_is_still_refused_while_a_task_run_holds_it_and_the_wish_stays(self):
        with gr.run_lock(self.root, shared=True):
            self.other_wants()
            with self.assertRaises(gs.GoalLockBusy):
                with gr.run_lock(self.root):
                    pass
            self.assertTrue(self.want.exists())

    def test_a_wish_that_is_a_link_or_cannot_be_read_holds_nothing(self):
        (self.root / "elsewhere").write_text("1", encoding="ascii")
        os.symlink(self.root / "elsewhere", self.want)
        self.assertFalse(gr.run_wanted(self.root))

    def test_a_wish_that_cannot_be_written_changes_nothing(self):
        with mock.patch.object(gr.fsutil, "atomic_write", side_effect=OSError("full")):
            gr.want_run(self.root)
        self.assertFalse(self.want.exists())


if __name__ == "__main__":
    unittest.main()
