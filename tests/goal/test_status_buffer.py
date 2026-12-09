"""G-0052: `umwayi goal status` shows the ready buffer.

`Ready: N` counts the tasks in review with no draft pull request in the logbook. `Queue low` is printed when that count
is zero and a published task is still in review (its pull request is open, not merged). Status still writes nothing,
takes no lock and starts no process, and its exit code is never 1.
"""

import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalstate as gs


class BufferCase(cs.CmdCase):
    def in_review(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "in review", "checked", when=self.when, now=self.clock(),
                        branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40, spent_uu=17)
        return goal

    def text(self, goal, published=()):
        c = self.ctx()
        with mock.patch.object(gl, "_published", lambda ctx, g, t: t in published):
            return gl.status_lines(c, goal)


class BufferTests(BufferCase):
    def test_ready_counts_the_tasks_in_review_with_no_draft(self):
        goal = self.in_review()
        text = self.text(goal)
        self.assertIn("  Ready: 1 task in review, not yet published.", text)
        self.assertFalse(any("Queue low" in l for l in text))

    def test_queue_low_when_none_is_ready_and_a_published_one_is_open(self):
        goal = self.in_review()
        text = self.text(goal, published=("T-01",))
        self.assertIn("  Ready: 0 tasks in review, not yet published.", text)
        self.assertTrue(any(l.startswith("  Queue low:") and "T-01" in l for l in text))

    def test_no_queue_low_when_no_published_pull_request_is_open(self):
        goal = self.g_approved()
        text = self.text(goal)
        self.assertFalse(any("Queue low" in l or "Ready:" in l for l in text))

    def test_no_queue_low_once_the_published_task_is_merged(self):
        goal = self.in_review()
        gs.change_state(self.root, goal, "T-01", "merged", "declared", when=self.when, now=self.clock(), commit="c" * 40)
        text = self.text(goal, published=("T-01",))
        self.assertFalse(any("Queue low" in l for l in text))

    def test_status_with_the_buffer_writes_nothing_takes_no_lock_starts_no_process_and_is_never_1(self):
        goal = self.in_review()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and ".git" not in p.parts}
        with mock.patch("subprocess.Popen", side_effect=AssertionError("a process was started")), \
                mock.patch("subprocess.run", side_effect=AssertionError("a process was started")):
            with gs.lock(self.root):  # a supervisor holds it; status still works
                code = self.call("status")
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and ".git" not in p.parts}
        self.assertEqual(after, before)
        self.assertIn(code, (0, 2, 3, 64))
        self.assertEqual(code, 0, self.err)
        self.assertTrue(any("Ready:" in l for l in self.out))


if __name__ == "__main__":
    unittest.main()
