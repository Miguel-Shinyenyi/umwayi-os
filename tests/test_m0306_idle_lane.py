"""M0306: the audit reports idle only when a goal holding runnable work has a free window of its own."""
import tempfile
import types
import unittest
from pathlib import Path

from umwayi import auditor, taskqueue

WHEN = "2026-12-28"


def task(state, reason="start"):
    return types.SimpleNamespace(state=state, reason=reason, cause=None)


def goal(*tasks):
    return types.SimpleNamespace(approved=True, stopped=None, tasks={"T-%02d" % (i + 1): t for i, t in enumerate(tasks)})


class IdleLaneTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)
        self.said = []
        self.views = {
            "G-0001": goal(task("running"), task("running"), task("queued", "approved")),  # window 2 is full
            "G-0002": goal(task("merged", "observed")),  # live, free window, no runnable work
        }

    def go(self, views, **kw):
        kw.setdefault("limit", lambda root, g: 2)
        kw.setdefault("planned", set())
        return auditor.audit(self.root, WHEN, say=self.said.append, views=views, **kw)

    def rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if r.title.startswith(auditor.PREFIX)]

    def test_full_window_beside_a_free_goal_queues_no_idle_row(self):
        for _ in range(4):
            self.go(self.views, runnable=1, runnable_goals=["G-0001"])
        self.assertEqual(self.rows(), [])
        self.assertIn("idle 0", self.said[-1])

    def test_the_summed_lanes_would_have_called_it_idle(self):
        for _ in range(3):
            self.go(self.views, runnable=1)
        self.assertEqual(len(self.rows()), 1)

    def test_a_free_window_of_its_own_queues_the_idle_row_at_the_third_read(self):
        views = {"G-0001": goal(task("running"), task("queued", "approved"))}
        self.assertEqual(self.go(views, runnable=1, runnable_goals=["G-0001"]), [])
        self.assertEqual(self.go(views, runnable=1, runnable_goals=["G-0001"]), [])
        self.assertEqual(len(self.go(views, runnable=1, runnable_goals=["G-0001"])), 1)
        self.assertIn("runnable work waits while a build lane is free", self.rows()[0].title)

    def test_without_a_goal_list_the_summed_lanes_decide(self):
        views = {"G-0001": goal(task("queued", "approved"))}
        for _ in range(2):
            self.go(views, runnable=1)
        self.assertEqual(len(self.go(views, runnable=1)), 1)
        full = {"G-0001": goal(task("running"), task("running"), task("queued", "approved"))}
        self.go(full, runnable=1)
        self.assertIn("idle 0", self.said[-1])


if __name__ == "__main__":
    unittest.main()
