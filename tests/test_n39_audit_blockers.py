"""n39 (third audit of the e56 integration branch). A stale in-review task no longer holds a judge seat (the n38 filter is shared), the hold
expires after one slice with the same votes waited for, a restarted loop clears the drain flag, a builder dropped by the hold has the cause
`standby`, and ten files say in their first sentence what they do. Real code on scratch roots; the goal records, the open pull request list and
the clock are the stand-ins."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import test_goal_loop as loop_tests
from tests.test_n31_diagnostics_and_reads import Cause
from umwayi import codegraph, gapfeed, goalloop, goalstate, roleseats

REPO = Path(__file__).resolve().parents[1]
FILES = ("umwayi/roleseats.py", "umwayi/pool.py", "umwayi/goal.py", "umwayi/goalcombine.py", "umwayi/goalpr.py", "umwayi/goalstate.py",
         "umwayi/orient.py", "deploy/container.py", "deploy/panelstep.py", "deploy/snapshot.py")


class Need(unittest.TestCase):
    def setUp(self):
        self.clock = [1000.0]
        self.goal = {"stopped": False, "refused": False, "approved": True, "guide": "u-guide", "plan": {"answer": "yes"}}
        self.tasks = {"T-01": "in review"}
        self.heads = []
        self.reset()
        self.addCleanup(self.reset)
        for p in (mock.patch.object(goalstate, "list_goals", lambda root: ["G-0001"]), mock.patch.object(goalstate, "read_goal", lambda root, g: self.goal),
                  mock.patch.object(goalstate, "list_tasks", lambda root, g: list(self.tasks)),
                  mock.patch.object(goalstate, "read_task", lambda root, g, t: {"state": self.tasks[t]}),
                  mock.patch.object(goalstate, "builder_of", lambda root, g, t: "u-builder"),
                  mock.patch("umwayi.goalpush.origin_repo", lambda root: "o/r"),
                  mock.patch("umwayi.goalpr.open_heads", lambda repo: self.heads),
                  mock.patch("umwayi.goalpr.own_number_read", lambda root, g, t: (None, True)),
                  mock.patch("time.monotonic", lambda: self.clock[0])):
            p.start()
            self.addCleanup(p.stop)

    def reset(self):
        roleseats._DRAINING.clear()
        roleseats._NEED_MEMO.clear()
        getattr(roleseats, "_HOLD", {}).clear()
        getattr(roleseats, "_RELEASED", {}).clear()
        roleseats._STANDBY_SAID.clear()

    def need(self):
        roleseats._NEED_MEMO.clear()
        return roleseats.standby_need("r")

    def test_a_stale_in_review_task_with_no_open_pull_request_holds_nothing(self):
        self.heads = []
        self.assertEqual(self.need(), (False, set()))

    def test_an_open_pull_request_of_the_task_holds(self):
        self.heads = [(7, "umwayi/g-0001-t-01")]
        self.assertEqual(self.need(), (True, {"u-builder"}))

    def test_a_plan_that_waits_holds_with_an_empty_open_list(self):
        self.goal.update(approved=False, plan={"answer": None})
        self.tasks = {}
        self.heads = []
        self.assertEqual(self.need(), (True, {"u-guide"}))

    def test_a_list_that_cannot_be_read_keeps_the_hold(self):
        self.heads = None
        self.assertEqual(self.need(), (True, {"u-builder"}))

    def test_the_hold_ends_after_one_slice_with_the_same_votes_and_says_so_once(self):
        self.heads = [(7, "umwayi/g-0001-t-01")]
        self.assertTrue(self.need()[0])
        self.clock[0] += roleseats.STANDBY_MAX_S - 1
        self.assertTrue(self.need()[0])
        self.clock[0] += 2
        self.assertEqual(self.need(), (False, set()))
        with mock.patch.object(roleseats, "standby_helpers", lambda *a, **k: []):
            first = roleseats.standby_lines("r", "G-0001/T-01")
            again = roleseats.standby_lines("r", "G-0001/T-01")
        self.assertEqual(first, [roleseats.LINE_STANDBY_END % roleseats.STANDBY_MAX_S])
        self.assertEqual(again, [])

    def test_a_new_vote_renews_the_hold(self):
        self.heads = [(7, "umwayi/g-0001-t-01")]
        self.need()
        self.clock[0] += roleseats.STANDBY_MAX_S + 1
        self.assertFalse(self.need()[0])
        self.tasks = {"T-02": "in review"}
        self.heads = [(8, "umwayi/g-0001-t-02")]
        self.assertTrue(self.need()[0])

    def test_the_limit_is_one_slice(self):
        self.assertEqual(roleseats.STANDBY_MAX_S, gapfeed.DEFAULT_SLICE_S)


class Restart(loop_tests.LoopCase):
    def test_a_loop_started_after_a_drain_holds_again(self):
        goal = self.g_ready(1)
        roleseats.release_standby()
        self.addCleanup(roleseats._DRAINING.clear)
        self.loop(goal)
        self.assertFalse(roleseats._DRAINING.is_set())


class Standby(Cause):
    def test_a_builder_dropped_by_the_hold_has_the_cause_standby(self):
        self.assertIn("standby", __import__("umwayi.goalrun", fromlist=["x"]).START_CAUSES)
        self.assertEqual(self.cause([(roleseats, "standby_helpers", ["codex"])]), "standby")

    def test_another_helper_is_not_standby(self):
        self.assertEqual(self.cause([(roleseats, "standby_helpers", ["opencode"])]), "not_free")


class Purposes(unittest.TestCase):
    def test_each_purpose_is_one_short_plain_sentence(self):
        for rel in FILES:
            purpose = codegraph.analyze(rel, (REPO / rel).read_text(encoding="utf-8"))["purpose"]
            self.assertTrue(purpose and len(purpose) <= 160, (rel, purpose))
            for tag in ("G-0", "G-M", "Q-1", "(W9", "N3"):
                self.assertNotIn(tag, purpose, rel)
            self.assertEqual(purpose, (REPO / rel).read_text(encoding="utf-8").split('"""', 2)[1].split("\n", 1)[0].strip(), rel)


if __name__ == "__main__":
    unittest.main()
