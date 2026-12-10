"""G-0036 T-01: the state moves, cause words and event kind of a fix try (docs/goal-fix-loop-design.md, part 2)."""

import unittest

from umwayi import goalfix, goallog
from umwayi import goalpacket as gp

AT = "2026-12-09T10:00:00Z"


class FixMoveTests(unittest.TestCase):
    def test_failed_to_running_as_fix_try(self):
        self.assertTrue(gp.can_move("failed", "running", fix_try=True))

    def test_in_review_to_running_as_fix_try(self):
        self.assertTrue(gp.can_move("in review", "running", fix_try=True))

    def test_failed_to_running_without_fix_try_refused(self):
        self.assertFalse(gp.can_move("failed", "running"))
        self.assertFalse(gp.can_move("failed", "running", fix_try=False))

    def test_in_review_to_running_without_fix_try_refused(self):
        self.assertFalse(gp.can_move("in review", "running"))

    def test_only_exactly_true_marks_a_fix_try(self):
        for mark in (1, "yes", "true", [True], None):
            self.assertFalse(gp.can_move("failed", "running", fix_try=mark))

    def test_fix_try_opens_no_other_move(self):
        for old in gp.STATES:
            for new in gp.STATES:
                if gp.can_move(old, new, fix_try=True) and not gp.can_move(old, new):
                    self.assertIn((old, new), (("failed", "running"), ("in review", "running"), ("in review", "failed"),
                                               ("in review", "needs owner")))
        self.assertFalse(gp.can_move("failed", "queued", fix_try=True))
        self.assertFalse(gp.can_move("merged", "running", fix_try=True))
        self.assertFalse(gp.can_move("stopped", "running", fix_try=True))

    def test_in_review_may_fail_only_as_a_fix_try(self):
        for new in ("failed", "needs owner"):
            self.assertTrue(gp.can_move("in review", new, fix_try=True))
            self.assertFalse(gp.can_move("in review", new))

    def test_earlier_moves_unchanged(self):
        self.assertTrue(gp.can_move("in review", "merged"))
        self.assertTrue(gp.can_move("running", "failed"))
        self.assertTrue(gp.can_move("plan", "queued"))
        self.assertFalse(gp.can_move("plan", "running", fix_try=True))


class FixCauseTests(unittest.TestCase):
    def test_fix_scope_and_no_branch_are_failed_causes(self):
        for cause in ("fix_scope", "no_branch"):
            state, reason = gp.reason_for(cause)
            self.assertEqual(state, "failed")
            self.assertIn(reason, gp.REASONS["failed"])
        self.assertEqual(gp.reason_for("fix_scope"), ("failed", "scope"))
        self.assertEqual(gp.reason_for("no_branch"), ("failed", "outcome"))

    def test_reason_words_fit_a_state_event(self):
        for cause in ("fix_scope", "no_branch"):
            state, reason = gp.reason_for(cause)
            line = goallog.make_line(1, AT, "state", {"from": "running", "to": state, "reason": reason,
                                                      "recovered": False})
            events, skipped = goallog.read(line)
            self.assertEqual((len(events), skipped), (1, []))


class FixTryEventTests(unittest.TestCase):
    def test_fix_try_event_accepted(self):
        for result in ("failed", "passed"):
            line = goallog.make_line(1, AT, "fix_try", {"try_n": 2, "result": result})
            events, skipped = goallog.read(line)
            self.assertEqual(skipped, [])
            self.assertEqual(events[0]["data"], {"try_n": 2, "result": result})
            self.assertTrue(goallog.is_real(events[0]))

    def test_fix_try_needs_exactly_try_n_and_result(self):
        for data in ({"try_n": 1}, {"result": "failed"}, {"try_n": 1, "result": "failed", "extra": 1},
                     {"try_n": 0, "result": "failed"}, {"try_n": True, "result": "failed"},
                     {"try_n": "1", "result": "failed"}, {"try_n": 1, "result": "maybe"}):
            with self.assertRaises(ValueError):
                goallog.make_line(1, AT, "fix_try", data)

    def test_goalfix_counts_written_fix_try_events(self):
        data = b"".join(goallog.make_line(n, AT, "fix_try", {"try_n": n, "result": r})
                        for n, r in ((1, "failed"), (2, "failed"), (3, "passed")))
        events, skipped = goallog.read(data)
        self.assertEqual(skipped, [])
        self.assertEqual(goalfix.failed_tries(events), 2)
        self.assertEqual(goallog.FIX_TRY_RESULTS, goalfix.FIX_TRY_RESULTS)


if __name__ == "__main__":
    unittest.main()
