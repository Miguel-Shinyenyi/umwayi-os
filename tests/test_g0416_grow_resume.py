"""G-0416: a grow pass that stops halfway resumes from a checkpoint (the pattern of LangGraph checkpoints and Temporal replay:
a step that finished is never paid for twice). Planted project and fake panel of tests/test_muse_try_07_grow.py."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.test_muse_try_07_grow import TODAY, FakePanel, planted_root  # noqa: E402
from umwayi import goalgrow, panel  # noqa: E402

NEXT_DAY = "2026-12-16"


def state_of(root) -> dict:
    return json.loads((Path(root) / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))


class ResumeTests(unittest.TestCase):
    def test_a_pass_stopped_by_the_bound_resumes_and_finishes_with_fewer_asks(self):
        tmp, root = planted_root()
        try:
            first = FakePanel(proven_area="public")
            found = goalgrow.grow(root, first, TODAY, max_asks=12)
            self.assertEqual(found["stopped"], "bound")
            self.assertTrue(found["line"].startswith(goalgrow.LINE_FRESH))
            cp = state_of(root)["checkpoint"]
            self.assertEqual(cp["stage"], "vote")
            self.assertEqual(len(cp["voted"]), 1)
            self.assertGreaterEqual(state_of(root)["asked_today"], goalgrow.DEFAULT_MAX_PER_DAY)  # the old day gate would refuse now
            second = FakePanel(proven_area="public")
            again = goalgrow.grow(root, second, TODAY)
            self.assertEqual(again["stopped"], "")
            self.assertTrue(again["line"].startswith(goalgrow.LINE_RESUMED % (len(cp["proven"]) + 2)))
            self.assertNotIn("there", second.calls)
            self.assertNotIn("gaps", second.calls)
            self.assertNotIn("proven", second.calls)
            self.assertEqual(sorted(set(second.judge_calls)), ["1.2", "1.3"])
            self.assertEqual(again["vetted"], ["1.1", "1.2", "1.3"])
            self.assertEqual(again["asks"], 4)
            self.assertLess(again["asks"], 16)
        finally:
            tmp.cleanup()

    def test_a_pass_stopped_in_the_proven_stage_keeps_its_rows_and_asks_only_the_rest(self):
        tmp, root = planted_root()
        try:
            first = FakePanel(proven_area="public")
            goalgrow.grow(root, first, TODAY, max_asks=6)
            self.assertEqual(first.calls.count("proven"), 4)
            cp = state_of(root)["checkpoint"]
            self.assertEqual(cp["stage"], "gaps")
            self.assertEqual(len(cp["proven"]), 4)
            second = FakePanel(proven_area="public")
            again = goalgrow.grow(root, second, TODAY)
            self.assertEqual(again["stopped"], "")
            self.assertEqual(second.calls.count("proven"), 4)  # 8 areas in all, never asked twice
            self.assertNotIn("there", second.calls)
            self.assertNotIn("gaps", second.calls)
            self.assertEqual(again["vetted"], ["1.1", "1.2", "1.3"])
        finally:
            tmp.cleanup()

    def test_a_changed_main_goal_drops_the_checkpoint(self):
        tmp, root = planted_root()
        try:
            goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=12)
            self.assertTrue(goalgrow.has_checkpoint(goalgrow.load_state(root)))
            path = Path(root) / "main-goal.md"
            path.write_text(path.read_text(encoding="utf-8") + "\nA new line about the shop.\n", encoding="utf-8")
            second = FakePanel(proven_area="public")
            again = goalgrow.grow(root, second, NEXT_DAY)
            self.assertTrue(again["line"].startswith(goalgrow.LINE_DROPPED))
            self.assertIn("there", second.calls)
            self.assertIn("gaps", second.calls)
        finally:
            tmp.cleanup()

    def test_a_finished_pass_clears_the_checkpoint(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(state_of(root)["checkpoint"], {})
            self.assertFalse(goalgrow.has_checkpoint(goalgrow.load_state(root)))
            self.assertNotIn(goalgrow.LINE_FRESH, found["line"])  # a whole pass keeps its pinned lines
        finally:
            tmp.cleanup()

    def test_the_day_cap_on_calls_counts_only_the_new_asks(self):
        tmp, root = planted_root()
        try:
            goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=12)
            before = state_of(root)["calls_today"]
            self.assertEqual(before, 12)
            again = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY)
            self.assertEqual(state_of(root)["calls_today"], before + again["asks"])
            self.assertEqual(again["asks"], 4)
        finally:
            tmp.cleanup()

    def test_the_day_cap_on_calls_still_stops_a_resumed_pass(self):
        tmp, root = planted_root()
        try:
            goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=12)
            raw = state_of(root)
            raw["calls_today"] = goalgrow.MAX_CALLS_PER_DAY
            (Path(root) / ".umwayi" / "goal-grow.json").write_text(json.dumps(raw), encoding="utf-8")
            again = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY)
            self.assertEqual(again["stopped"], "calls")
        finally:
            tmp.cleanup()

    def test_the_checkpoint_holds_no_judge_text(self):
        tmp, root = planted_root()
        try:
            goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=12)
            text = json.dumps(state_of(root)["checkpoint"])
            for word in ("fits the slice", "names a file outside", "verdict", panel.TAG):
                self.assertNotIn(word, text)
            for digest in state_of(root)["checkpoint"]["voted"]:
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
        finally:
            tmp.cleanup()

    def test_a_checkpoint_out_of_shape_reads_as_none(self):
        for raw in ("x", {"key": "k", "stage": "other"}, {"stage": "vote"}, {"key": 1, "stage": "vote"}, None):
            self.assertEqual(goalgrow._clean_checkpoint(raw), {})
        good = goalgrow._clean_checkpoint({"key": "k", "stage": "vote", "voted": ["a", 3, "b"], "proven": {"x": {}, "y": 1},
                                           "gaps_areas": ["a", None]})
        self.assertEqual(good["voted"], ["a", "b"])
        self.assertEqual(good["proven"], {"x": {}})
        self.assertEqual(good["gaps_areas"], ["a"])

    def test_the_main_goal_gate_lets_a_checkpoint_through(self):
        state = {"day": TODAY, "asked_today": 32, "calls_today": 12,
                 "checkpoint": {"key": "k", "stage": "vote", "voted": [], "proven": {}, "gaps_areas": []}}
        self.assertTrue(goalgrow.has_checkpoint(state))
        self.assertFalse(goalgrow.has_checkpoint({"checkpoint": {}}))
        self.assertFalse(goalgrow.has_checkpoint(None))


if __name__ == "__main__":
    unittest.main()
