"""G-0047 T-01: the fix try mark of goalstate.change_state. Under the mark a task moves only along goalpacket
FIX_TRANSITIONS (docs/goal-fix-loop-design.md, part 2). Without it the moves are those of TRANSITIONS, as before."""

import unittest

from tests.goal.goalsupport import GoalCase
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

T1 = "T-01"


class FixTryMarkCase(GoalCase):
    def snapshot(self, goal, task=T1):
        """The bytes of the task record, its events and the logbook, and the state the logbook says."""
        d = gs.goal_dir(self.root, goal)
        events = gs.events_path(self.root, goal, task)
        return ((d / f"{task}.json").read_bytes(), events.read_bytes() if events.exists() else b"", self.logbook_text(),
                gs.view(self.root)[goal].tasks[task].state)

    def failed_task(self):
        goal = self.approved()
        self.move(goal, T1, "running", "start")
        self.move(goal, T1, "failed", "tests")
        return goal

    def in_review_task(self):
        goal = self.approved()
        self.move(goal, T1, "running", "start")
        self.move(goal, T1, "in review", "checked")
        return goal

    def refused(self, goal, new, reason, **kw):
        before = self.snapshot(goal)
        with self.assertRaises(gs.GoalError):
            self.move(goal, T1, new, reason, **kw)
        self.assertEqual(self.snapshot(goal), before)


class RefusedUnderMarkTests(FixTryMarkCase):
    def test_a_normal_move_not_in_fix_transitions_is_refused(self):
        goal = self.approved()
        self.refused(goal, "stopped", "owner", fix_try=True)  # queued to stopped is in TRANSITIONS only
        self.assertEqual(self.state(goal, T1), "queued")

    def test_a_queued_task_may_start_under_the_mark_and_only_start(self):
        # 2026-12-13: an answered task with work on its branch is worked on by a fix try (`goalfix.holds_work` decides
        # which queued task; `tests/goal/test_rejects_reach_builder.py` class AnsweredHolderTests). The table only says
        # that the move, one of the usual table, may carry the mark.
        self.assertEqual(gp.FIX_TRANSITIONS["queued"], ("running",))
        goal = self.approved()
        self.move(goal, T1, "running", "start", fix_try=True)
        self.assertEqual(self.state(goal, T1), "running")

    def test_a_running_task_cannot_fail_under_the_mark(self):
        goal = self.approved()
        self.move(goal, T1, "running", "start")
        self.refused(goal, "failed", "tests", fix_try=True)
        self.assertEqual(self.state(goal, T1), "running")

    def test_failed_to_any_other_state_is_refused(self):
        goal = self.failed_task()
        for new, reason in (("queued", "answered"), ("needs owner", "fix_cap"), ("in review", "checked"),
                            ("stopped", "owner"), ("merged", "declared")):
            with self.subTest(new=new):
                self.refused(goal, new, reason, fix_try=True)
        self.assertEqual(self.state(goal, T1), "failed")

    def test_a_listed_move_with_a_wrong_reason_is_refused(self):
        goal = self.failed_task()
        self.refused(goal, "running", "checked", fix_try=True)

    def test_a_mark_that_is_not_exactly_true_or_false_is_refused(self):
        goal = self.failed_task()
        for mark in (1, 0, "yes", None, [True]):
            with self.subTest(mark=mark):
                self.refused(goal, "running", "start", fix_try=mark)


class AcceptedUnderMarkTests(FixTryMarkCase):
    def check_saved(self, goal, old):
        seq = gs.read_task(self.root, goal, T1)["seq"]
        obj = self.move(goal, T1, "running", "start", fix_try=True)
        self.assertEqual((obj["state"], obj["reason"], obj["seq"]), ("running", "start", seq + 1))
        t = gs.read_task(self.root, goal, T1)
        self.assertEqual((t["state"], t["reason"], t["seq"]), ("running", "start", seq + 1))
        tv = gs.view(self.root)[goal].tasks[T1]
        self.assertEqual((tv.prev, tv.state, tv.seq), (old, "running", seq + 1))
        last = [e for e in self.entries() if e.source == gs.SOURCE][-1]
        self.assertTrue(last.added.endswith(gs.FIX_MARK))
        rec = gs.parse_entry(last)
        self.assertEqual((rec.old, rec.new, rec.fix_try), (old, "running", True))
        self.assertEqual(gs.behind(self.root), [])

    def test_failed_to_running_is_saved(self):
        self.assertIn("running", gp.FIX_TRANSITIONS["failed"])
        self.check_saved(self.failed_task(), "failed")

    def test_in_review_to_running_is_saved(self):
        self.assertIn("running", gp.FIX_TRANSITIONS["in review"])
        self.check_saved(self.in_review_task(), "in review")

    def test_a_fix_try_task_then_moves_as_before(self):
        goal = self.failed_task()
        self.move(goal, T1, "running", "start", fix_try=True)
        self.move(goal, T1, "in review", "checked")
        self.assertEqual(self.state(goal, T1), "in review")
        self.assertEqual(gs.view(self.root)[goal].tasks[T1].state, "in review")

    def test_every_listed_move_and_only_those_pass_under_the_mark(self):
        for old in gp.STATES + ("plan", "dropped"):
            for new in gp.STATES:
                self.assertEqual(gs.fix_move_ok(old, new), new in gp.FIX_TRANSITIONS.get(old, ()), (old, new))


class WithoutMarkTests(FixTryMarkCase):
    def test_failed_to_running_without_the_mark_is_refused(self):
        goal = self.failed_task()
        self.refused(goal, "running", "start")
        self.refused(goal, "running", "start", fix_try=False)

    def test_in_review_to_running_without_the_mark_is_refused(self):
        goal = self.in_review_task()
        self.refused(goal, "running", "start")

    def test_normal_moves_still_pass(self):
        goal = self.approved()
        self.move(goal, T1, "running", "start")
        self.move(goal, T1, "in review", "checked")
        self.move(goal, T1, "merged", "declared")
        self.assertEqual(self.state(goal, T1), "merged")
        last = [e for e in self.entries() if e.source == gs.SOURCE][-1]
        self.assertFalse(last.added.endswith(gs.FIX_MARK))
        self.assertFalse(gs.parse_entry(last).fix_try)

    def test_a_move_out_of_the_table_is_still_refused(self):
        goal = self.approved()
        self.refused(goal, "merged", "declared")
        self.refused(goal, "failed", "nonsense")


class EntryShapeTests(unittest.TestCase):
    def test_state_entry_under_the_mark_follows_fix_transitions_only(self):
        e = gs.state_entry("2026-12-09", "G-0001", T1, "failed", "running", "start", fix_try=True)
        self.assertEqual(e.added, "Goal G-0001 task T-01: failed to running (reason start), fix try")
        with self.assertRaises(ValueError):
            gs.state_entry("2026-12-09", "G-0001", T1, "queued", "stopped", "owner", fix_try=True)
        with self.assertRaises(ValueError):
            gs.state_entry("2026-12-09", "G-0001", T1, "failed", "running", "start")

    def test_a_parsed_fix_entry_outside_fix_transitions_is_refused(self):
        for old in ("queued", "running", "needs owner"):
            new, reason = "stopped", "owner"
            added = f"Goal G-0001 task T-01: {old} to {new} (reason {reason}){gs.FIX_MARK}"
            with self.subTest(old=old), self.assertRaises(gs.EntryError):
                gs.parse_entry(gs._entry("2026-12-09", added, [("none", {})], "text"))

    def test_an_unmarked_entry_reads_as_before(self):
        e = gs.state_entry("2026-12-09", "G-0001", T1, "queued", "running", "start")
        self.assertEqual(e.added, "Goal G-0001 task T-01: queued to running (reason start)")
        rec = gs.parse_entry(e)
        self.assertEqual((rec.old, rec.new, rec.fix_try), ("queued", "running", False))


if __name__ == "__main__":
    unittest.main()
