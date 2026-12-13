"""G-0256: a helper that stops at its usage limit is paused and started again; no try is counted (umwayi/usagepause.py)."""
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goalfix as gf
from umwayi import goallog, goalstate as gs, kill, logbook, usagepause

LIMIT_LINE = "You've hit your limit · resets 3pm"


def at_limit(line=LIMIT_LINE, code=1, spend=1):
    return {"steps": [{"print": line}, {"exit": code}], "spend": spend}


class PatternTests(unittest.TestCase):
    def test_only_the_fixed_lines_name_a_limit(self):
        for text in (LIMIT_LINE, "Claude AI usage limit reached|1765476000", "5-hour limit reached ∙ resets 9pm",
                     "Weekly limit reached", "You're out of extra usage", "error: Usage limit reached for this model"):
            self.assertIsNotNone(usagepause.seen(text), text)
        for text in ("", "the rate limit of the API", "limit", "per_day limit of 500 UU", None, 7):
            self.assertIsNone(usagepause.seen(text), text)
        self.assertEqual(usagepause.seen("Claude AI usage limit reached|1765476000"), 1765476000)
        self.assertEqual(usagepause.seen(LIMIT_LINE), 0)

    def test_the_wait_follows_a_named_reset_time_only_when_it_is_near_and_ahead(self):
        now = 1_765_000_000
        self.assertEqual(usagepause.wait_s(0, now), usagepause.PAUSE_S)
        self.assertEqual(usagepause.wait_s(None, now), usagepause.PAUSE_S)
        self.assertEqual(usagepause.wait_s(now + 600, now), 600 + usagepause.SLACK_S)
        self.assertEqual(usagepause.wait_s(now - 5, now), usagepause.PAUSE_S)
        self.assertEqual(usagepause.wait_s(now + usagepause.MAX_PAUSE_S + 1, now), usagepause.PAUSE_S)

    def test_a_pause_needs_an_exit_that_is_not_0_and_a_child_that_ended_by_itself(self):
        self.assertTrue(usagepause.paused(1, None, 0))
        for code, why, usage in ((0, None, 0), (None, None, 0), (1, "kill", 0), (1, None, None)):
            self.assertFalse(usagepause.paused(code, why, usage))

    def test_the_entry_holds_ids_a_count_and_times_only(self):
        e = usagepause.entry("2026-12-11", 1_765_476_000, "G-0001", "T-01", "builder", 2, 1800)
        self.assertEqual(e.source, usagepause.SOURCE)
        self.assertIn("Usage limit pause 2 of 8: goal G-0001 task T-01, role builder", e.added)
        self.assertIn("planning", usagepause.entry("2026-12-11", 1, "G-0001", None, "guide", 1, 60).added)


class PauseCase(rs.RunCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(usagepause, "PAUSE_S", 7)
        p.start()
        self.addCleanup(p.stop)

    def pauses(self):
        return [e.added for e in logbook.read_checked(self.root) if e.source == usagepause.SOURCE]

    def events(self, goal, task="T-01"):
        return goallog.read(gs.events_path(self.root, goal, task).read_bytes())[0]


class TaskPauseTests(PauseCase):
    def test_a_builder_at_its_limit_is_started_again_and_the_task_goes_on(self):
        goal = self.approved(1)
        start = self.clock()
        out = self.run_task(goal, "T-01", [at_limit()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.children.started(), 4)
        self.assertEqual(len(self.pauses()), 1)
        self.assertGreaterEqual(self.clock() - start, 7)
        self.assertEqual(gf.try_results(self.events(goal)), [])  # no try was counted
        self.assertTrue(any(line.startswith("Usage limit: the builder helper") for line in self.out), self.out)
        first, second = (c[0] for c in self.children.calls[:2])
        self.assertNotEqual(first[first.index("--run-id") + 1], second[second.index("--run-id") + 1])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["spent_uu"], 1 + 10 + 4 + 3)  # the paused run's spend counts

    def test_a_tester_at_its_limit_is_started_again(self):
        goal = self.approved(1)
        b, t, c = self.good_scripts()
        out = self.run_task(goal, "T-01", [b, at_limit(), at_limit("Weekly limit reached"), t, c])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(len(self.pauses()), 2)
        self.assertIn("role tester", self.pauses()[0])

    def test_after_the_last_pause_the_exit_is_an_ordinary_failed_run(self):
        goal = self.approved(1)
        with mock.patch.object(usagepause, "MAX_PAUSES", 2):
            out = self.run_task(goal, "T-01", [at_limit(), at_limit(), at_limit()])
        self.assertEqual((out.exit, self.task_state(goal)), (2, ("failed", "builder")))
        self.assertEqual((self.children.started(), len(self.pauses())), (3, 2))

    def test_a_limit_line_with_exit_0_or_without_the_line_changes_nothing(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [{"steps": [{"print": "an ordinary error"}, {"exit": 1}], "spend": 1}])
        self.assertEqual((out.exit, self.task_state(goal)), (2, ("failed", "builder")))
        self.assertEqual((self.children.started(), self.pauses()), (1, []))

    def test_the_kill_switch_ends_the_pause_and_stops_the_task(self):
        goal = self.approved(1)

        def sleep(seconds):
            if self.pauses() and not kill.stopped(kill.state(self.root)):
                kill.turn_on(self.root, self.when)
            self.sleep(seconds)

        out = self.run_task(goal, "T-01", [at_limit()] + self.good_scripts(), sleep=sleep)
        self.assertEqual((out.exit, self.task_state(goal)), (2, ("stopped", "kill")))
        self.assertEqual(self.children.started(), 1)

    def test_a_stop_of_the_goal_ends_the_pause(self):
        goal = self.approved(1)

        def sleep(seconds):
            if self.pauses() and not gs.read_goal(self.root, goal)["stopped"]:
                gs.stop_goal(self.root, goal, "owner", when=self.when, now=self.clock())
            self.sleep(seconds)

        out = self.run_task(goal, "T-01", [at_limit()] + self.good_scripts(), sleep=sleep)
        self.assertEqual((out.exit, self.task_state(goal)), (2, ("stopped", "owner")))
        self.assertEqual(self.children.started(), 1)


class BudgetRaceTests(PauseCase):
    """The guide's review point on pull request 357: a budget race is looked at again, not handed to the owner."""

    RACE = "Refused agent claude-build: per_day. Agent claude-build was not started. (exit 3) See umwayi budget status."

    def raced(self):
        return {"steps": [{"print": self.RACE}, {"exit": 3}], "spend": None, "ledger": False}

    def test_a_race_at_the_reservation_is_tried_again_and_the_task_goes_on(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [self.raced()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.children.started(), 4)
        self.assertTrue(any(line.startswith("Budget: another run took the room") for line in self.out))
        self.assertEqual(self.pauses(), [])  # not a usage pause

    def test_after_two_races_the_third_is_the_owners_as_before(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [self.raced(), self.raced(), self.raced()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (3, ("needs owner", "ask")))
        self.assertEqual(self.children.started(), 3)

    def test_an_exit_3_without_that_line_is_not_tried_again(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [{"steps": [{"print": "Ask me first"}, {"exit": 3}], "spend": 1}] + self.good_scripts())
        self.assertEqual((self.task_state(goal), self.children.started()), (("needs owner", "ask"), 1))


class LockRaceTests(PauseCase):
    """Scan 15 (Q-0381): the supervisor probes the run lock and lets it go; the child takes it a moment later. A taker
    in between ended the child with exit 3 and the task needed the owner. It is started again, as after a budget race."""

    LOST = ("Ask me first\nRule: (none)\nReason: Another umwayi run (an AI helper, a job or a workflow) holds the run lock "
            "(.umwayi/run.lock). Nothing was done. Try again when it has finished.")

    def lost(self):
        return {"steps": [{"print": self.LOST}, {"exit": 3}], "spend": None, "ledger": False}

    def test_a_child_that_lost_the_run_lock_is_started_again_and_the_task_goes_on(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [self.lost()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.children.started(), 4)
        self.assertTrue(any(line.startswith("Run lock: another run took the lock") for line in self.out))
        self.assertEqual(self.pauses(), [])

    def test_after_three_lost_races_the_next_is_the_owners_as_before(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [self.lost()] * 4 + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (3, ("needs owner", "ask")))
        self.assertEqual(self.children.started(), 4)


class PlanPauseTests(cs.CmdCase):
    def test_a_guide_at_its_limit_is_started_again_and_the_plan_arrives(self):
        with mock.patch.object(usagepause, "PAUSE_S", 5):
            code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20,
                             scripts=[at_limit(), {"steps": [cs.plan_line(1, 40)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        pauses = [e.added for e in logbook.read_checked(self.root) if e.source == usagepause.SOURCE]
        self.assertEqual(len(pauses), 1)
        self.assertIn("planning, role guide", pauses[0])
        goal = gs.list_goals(self.root)[-1]
        self.assertIsNotNone(gs.read_goal(self.root, goal)["plan"])


if __name__ == "__main__":
    unittest.main()
