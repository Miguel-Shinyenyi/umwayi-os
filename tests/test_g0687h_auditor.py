"""G-0687h (Q-1378): the standing auditor. Real `umwayi/auditor.py` and the real queue in a temp root; only the derived views, the goal texts and the
window are stood in. Each test fails on the code before G-0687h (the module does not exist)."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import auditor, gapfeed, taskqueue

WHEN = "2026-12-26"


def task(state, reason, cause=None):
    return types.SimpleNamespace(state=state, reason=reason, cause=cause)


def goal(*tasks, stopped=None):
    return types.SimpleNamespace(approved=True, stopped=stopped, tasks={"T-%02d" % (i + 1): t for i, t in enumerate(tasks)})


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)
        self.said = []

    def go(self, views, **kw):
        kw.setdefault("limit", lambda root, g: 2)
        kw.setdefault("planned", set())
        return auditor.audit(self.root, WHEN, say=self.said.append, views=views, **kw)

    def rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if r.title.startswith(auditor.PREFIX)]


class GradeTests(Base):
    def test_a_merged_goal_is_done_and_queues_nothing(self):
        for _ in range(4):
            self.assertEqual(self.go({"G-0001": goal(task("merged", "observed"), task("merged", "declared"))}), [])
        self.assertEqual(self.rows(), [])
        self.assertIn("done 1, partial 0", self.said[-1])

    def test_a_goal_with_a_failed_task_is_partial_and_queued_at_the_second_read(self):
        views = {"G-0001": goal(task("merged", "observed"), task("failed", "fix_cap", "fix_cap"))}
        self.assertEqual(self.go(views), [])  # first read: not yet
        got = self.go(views)
        self.assertEqual(len(got), 1)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].title.startswith("Shadow: audit: goal G-0001 is not done"), rows[0].title)
        self.assertIn("T-02 failed", rows[0].title)
        self.assertIn("partial 1 (G-0001)", self.said[-1])
        self.assertIn("blocked with cause 1", self.said[-1])

    def test_a_failed_task_with_a_cause_names_the_cause_after_its_state(self):
        views = {"G-0001": goal(task("merged", "observed"), task("failed", "fix_cap", "fix_cap"))}
        self.go(views)
        self.assertEqual(len(self.go(views)), 1)
        self.assertIn("T-02 failed, fix_cap", self.rows()[0].title)

    def test_a_failed_task_with_no_cause_falls_back_to_its_recorded_reason(self):
        views = {"G-0001": goal(task("merged", "observed"), task("failed", "scope", None))}
        self.go(views)
        self.assertEqual(len(self.go(views)), 1)
        title = self.rows()[0].title
        self.assertIn("T-02 failed, scope", title)

    def test_a_failed_task_with_no_cause_and_no_reason_shows_only_its_state(self):
        views = {"G-0001": goal(task("merged", "observed"), task("failed", None, None))}
        self.go(views)
        self.assertEqual(len(self.go(views)), 1)
        title = self.rows()[0].title
        self.assertIn("T-02 failed", title)
        self.assertNotIn("T-02 failed,", title)

    def test_the_partial_title_keeps_its_prefix_and_ending(self):
        views = {"G-0001": goal(task("failed", "fix_cap", "fix_cap"))}
        self.go(views)
        self.assertEqual(len(self.go(views)), 1)
        title = self.rows()[0].title
        self.assertTrue(title.startswith("Shadow: audit: goal"), title)
        self.assertTrue(title.endswith("plan the missing work"), title)

    def test_a_task_in_review_with_no_check_record_is_partial(self):
        views = {"G-0001": goal(task("in review", "published"), task("queued", "approved"))}
        self.go(views)
        self.assertEqual(len(self.go(views)), 1)
        self.assertIn("task T-01 is in review with no check recorded", self.rows()[0].title)

    def test_a_task_in_review_with_its_checks_is_not_partial(self):
        views = {"G-0001": goal(task("in review", "checked"), task("queued", "approved"))}
        for _ in range(3):
            self.go(views)
        self.assertEqual(self.rows(), [])

    def test_work_that_is_moving_is_not_partial(self):
        views = {"G-0001": goal(task("merged", "observed"), task("running", "start"))}
        for _ in range(3):
            self.go(views)
        self.assertEqual(self.rows(), [])


class IdleTests(Base):
    def test_a_runnable_goal_with_a_free_lane_is_queued_at_the_third_read(self):
        views = {"G-0001": goal(task("queued", "approved"))}
        self.assertEqual(self.go(views, runnable=1), [])
        self.assertEqual(self.go(views, runnable=1), [])
        self.assertEqual(len(self.go(views, runnable=1)), 1)
        self.assertIn("runnable work waits while a build lane is free", self.rows()[0].title)
        self.assertIn("idle 1", self.said[-1])

    def test_no_free_lane_is_not_idle(self):
        views = {"G-0001": goal(task("running", "start"), task("running", "start"), task("queued", "approved"))}
        for _ in range(4):
            self.go(views, runnable=1)
        self.assertEqual(self.rows(), [])

    def test_a_read_that_is_not_idle_resets_the_count(self):
        views = {"G-0001": goal(task("queued", "approved"))}
        self.go(views, runnable=1)
        self.go(views, runnable=1)
        self.go(views, runnable=0)
        self.go(views, runnable=1)
        self.assertEqual(self.go(views, runnable=1), [])

    def test_an_open_row_no_goal_was_planned_from_is_idle_while_the_plan_lane_is_free(self):
        taskqueue.add_row(self.root, "task", "Build the thing", "r", WHEN, True)
        taskqueue.add_row(self.root, "task", "Build the other", "r", WHEN, True)
        first = taskqueue.open_tasks(self.root)[0].id
        for _ in range(3):
            self.go({}, plan_free=True, planned={first})
        titles = [r.title for r in self.rows()]
        self.assertEqual(len(titles), 1, titles)
        self.assertNotIn(first, titles[0])
        self.assertIn("was not planned while the plan lane is free", titles[0])


class RuleTests(Base):
    def test_one_row_per_finding_never_twice(self):
        views = {"G-0001": goal(task("failed", "fix_cap", "fix_cap"))}
        for _ in range(6):
            self.go(views)
        self.assertEqual(len(self.rows()), 1)

    def test_a_closed_row_is_not_queued_again(self):
        views = {"G-0001": goal(task("failed", "fix_cap", "fix_cap"))}
        self.go(views)
        self.go(views)
        row = self.rows()[0]
        taskqueue.close(self.root, row.id, WHEN, reason="done")
        (self.root / auditor.FILE).unlink()  # even with no memory of it
        for _ in range(3):
            self.go(views)
        self.assertEqual(self.rows(), [])

    def test_the_cap_holds(self):
        views = {"G-%04d" % i: goal(task("failed", "fix_cap", "fix_cap")) for i in range(1, 12)}
        for _ in range(5):
            self.go(views)
        self.assertEqual(len(self.rows()), gapfeed.MAX_OPEN)
        self.assertIn("held back by the cap", self.said[-1])

    def test_a_full_gap_feed_holds_every_row(self):
        views = {"G-0001": goal(task("failed", "fix_cap", "fix_cap"))}
        with mock.patch.object(gapfeed, "is_full", lambda root: True):
            for _ in range(3):
                self.go(views)
        self.assertEqual(self.rows(), [])

    def test_one_line_per_audit_and_never_a_list_over_eight_names(self):
        views = {"G-%04d" % i: goal(task("failed", "fix_cap", "fix_cap")) for i in range(1, 15)}
        self.go(views)
        self.assertEqual(len(self.said), 1)
        self.assertIn("and 6 more", self.said[0])
        self.assertLessEqual(self.said[0].count("G-"), auditor.MAX_NAMES)

    def test_a_failing_read_raises_nothing_and_says_one_line(self):
        class Boom(dict):
            def __iter__(self):
                raise RuntimeError("x")
        self.assertEqual(self.go(Boom()), [])
        self.assertEqual(self.said, [auditor.LINE_FAILED])

    def test_a_failing_say_raises_nothing(self):
        def bad(_line):
            raise OSError("closed")
        self.assertEqual(auditor.audit(self.root, WHEN, say=bad, views={}, limit=lambda r, g: 1, planned=set()), [])


class LoopTests(unittest.TestCase):
    def test_the_loop_audits_once_per_run_and_never_raises(self):
        from umwayi import goalloop
        ctx = types.SimpleNamespace(root=Path("/nonexistent"), when=WHEN, say=lambda _l: None)
        st = types.SimpleNamespace(said=set())
        with mock.patch.object(goalloop, "_runnable_goal_count", lambda c: 1), \
                mock.patch.object(auditor, "audit") as audit:
            goalloop._audit(ctx, st)
            goalloop._audit(ctx, st)
        self.assertEqual(audit.call_count, 1)
        self.assertEqual(audit.call_args.kwargs["runnable"], 1)
        with mock.patch.object(goalloop, "_runnable_goal_count", side_effect=RuntimeError("x")):
            goalloop._audit(ctx, types.SimpleNamespace(said=set()))


if __name__ == "__main__":
    unittest.main()
