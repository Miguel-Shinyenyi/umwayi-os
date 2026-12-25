"""G-0421: the main goal pass honours the owner's limits pause (2026-12-21: pause all limits while testing). The day bounds on asks
and calls are counted and printed, not enforced, while the pause holds. The bound of one pass (32 asks) always holds."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.test_muse_try_07_grow import TODAY, FakePanel, planted_root  # noqa: E402
from umwayi import goalgrow  # noqa: E402

# G-0682b: the pass checks a Sources line by default and the fake panel gives none; this test is about the limits pause, so the
# research check is off here (the research check has its own tests in test_g0682b_growresearch.py).
PAUSED = {"UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "2026-12-30", "UMWAYI_RESEARCH": "0"}


class LimitsPauseWordTests(unittest.TestCase):
    def test_the_word(self):
        self.assertEqual(goalgrow.limits_pause(PAUSED, TODAY), "2026-12-30")
        self.assertEqual(goalgrow.limits_pause({"UMWAYI_LIMITS_PAUSED": "1"}, TODAY), "")
        self.assertIsNone(goalgrow.limits_pause({"UMWAYI_LIMITS_PAUSED": "0"}, TODAY))
        self.assertIsNone(goalgrow.limits_pause({}, TODAY))

    def test_an_expired_pause_is_not_a_pause(self):
        self.assertIsNone(goalgrow.limits_pause({"UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "2026-12-01"}, TODAY))

    def test_a_bad_day_word_keeps_the_pause_without_a_day(self):
        self.assertEqual(goalgrow.limits_pause({"UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "soon"}, TODAY), "")


class GrowPassTests(unittest.TestCase):
    def _used_day(self, root):
        state = goalgrow.load_state(root)
        state["day"] = TODAY
        state["asked_today"] = goalgrow.DEFAULT_MAX_PER_DAY
        goalgrow._save_state(root, state)

    def test_the_day_bound_stops_a_pass_when_limits_are_not_paused(self):
        tmp, root = planted_root()
        try:
            self._used_day(root)
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, environ={})
            self.assertEqual(found["stopped"], "limit")
            self.assertIn("The day is at its bound on asks.", found["line"])
        finally:
            tmp.cleanup()

    def test_a_paused_pass_runs_past_the_day_bound_and_says_so(self):
        tmp, root = planted_root()
        try:
            self._used_day(root)
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, environ=PAUSED)
            self.assertNotEqual(found["stopped"], "limit")
            self.assertTrue(found["line"].startswith(goalgrow.LINE_PAUSED % "2026-12-30"))
        finally:
            tmp.cleanup()

    def test_an_expired_pause_enforces_the_day_bound_again(self):
        tmp, root = planted_root()
        try:
            self._used_day(root)
            env = {"UMWAYI_LIMITS_PAUSED": "1", "UMWAYI_LIMITS_PAUSED_UNTIL": "2026-12-01"}
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, environ=env)
            self.assertEqual(found["stopped"], "limit")
        finally:
            tmp.cleanup()

    def test_the_bound_of_one_pass_still_holds_while_paused(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=3, environ=PAUSED)
            self.assertEqual(found["stopped"], "bound")
            self.assertLessEqual(found["asks"], 3)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
