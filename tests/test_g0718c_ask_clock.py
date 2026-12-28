"""G-0718c (E44-16): an ask is counted over the slices that ran, not over the wall clock (`umwayi/askclock.py`).

e2e44: the Modal app was stopped for hours; asks reached `deadline_passed` before the panel ran once."""
import json
import unittest
from types import SimpleNamespace as NS

from tests.goal.goalsupport import GoalCase
from tests.test_g0644_unanswered_ask import SHADOW
from deploy import driver
from umwayi import askclock, goalstate as gs
from umwayi import taskqueue

H = 3600


class ClockFileTests(GoalCase):
    def test_a_short_gap_is_no_stop_and_a_long_one_is(self):
        self.assertIsNone(askclock.mark(self.root, 1000))
        self.assertIsNone(askclock.mark(self.root, 1000 + 600))  # a `keep` pause
        self.assertEqual(askclock.mark(self.root, 1600 + 8 * H), (1600, 1600 + 8 * H))
        self.assertEqual(askclock.paused_s(self.root, 0, 1600 + 9 * H), 8 * H)
        self.assertEqual(askclock.paused_s(self.root, 1600 + 4 * H, 1600 + 5 * H), H)  # only the part inside the window

    def test_a_stop_that_has_no_end_yet_counts(self):
        askclock.mark(self.root, 1000)
        self.assertEqual(askclock.paused_s(self.root, 1000, 1000 + 5 * H), 5 * H)

    def test_a_missing_or_bad_file_is_the_wall_clock(self):
        self.assertEqual(askclock.paused_s(self.root, 0, 10 * H), 0)
        p = self.root / ".umwayi" / "goals"
        p.mkdir(parents=True, exist_ok=True)
        (p / askclock.FILE).write_text("{not json", encoding="utf-8")
        self.assertEqual(askclock.paused_s(self.root, 0, 10 * H), 0)
        self.assertIsNotNone(json.loads(json.dumps(askclock.read(self.root))))

    def test_the_line_names_the_stop(self):
        self.assertIn("no slice ran for 8 h 0 min", askclock.line((0, 8 * H)))


class AskAgesOverSlicesThatRanTests(GoalCase):
    def waiting(self, shadow=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "ask")
        self.close_rows()
        return goal

    def ran(self, seconds):  # slices run for this long: the driver marks the clock about every 30 minutes
        end = self.clock() + seconds
        while self.clock() < end:
            self.clock.advance(min(1800, end - self.clock()))
            askclock.mark(self.root, self.clock())

    def close_rows(self):  # the gap row of the wait is closed, so only the age decides
        for r in taskqueue.open_tasks(self.root):
            taskqueue.close(self.root, r.id, self.when, reason="test: the age alone decides")

    def test_eight_hours_with_no_slice_do_not_expire_or_hand_the_ask_to_the_panel_late(self):
        goal = self.waiting()
        askclock.mark(self.root, self.clock())  # the last slice ended here
        self.clock.advance(8 * H)  # the app is stopped
        askclock.mark(self.root, self.clock())  # one slice starts
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["state"], "needs owner")
        self.assertFalse(t["approval"].get("renewed"))  # not renewed yet either: its wait has barely begun
        self.assertEqual(gs.with_panel(self.root, self.clock()), [])  # still inside the 2 h wait

    def test_the_wait_and_the_window_are_then_counted_over_the_slices_that_ran(self):
        goal = self.waiting()
        askclock.mark(self.root, self.clock())
        self.clock.advance(8 * H)
        askclock.mark(self.root, self.clock())
        self.ran(gs.SHADOW_WAIT_HOURS * H + 5)  # slices ran for the 2 h wait
        self.assertEqual(gs.with_panel(self.root, self.clock()), [(goal, "T-01")])  # the panel's window opens
        self.ran(gs.PANEL_GRACE_S // 2)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock(), panel=True)  # the panel answers inside its window
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")

    def test_after_its_full_windows_it_is_renewed_once_and_then_stops(self):
        goal = self.waiting()
        askclock.mark(self.root, self.clock())
        self.clock.advance(8 * H)
        askclock.mark(self.root, self.clock())
        for _ in range(2):  # the wait, the window, then the renewal; the second round ends the ask
            self.ran(gs.SHADOW_WAIT_HOURS * H + gs.PANEL_GRACE_S + 5)
            done = gs.deny_expired(self.root, when=self.when, now=self.clock())
        self.assertEqual(done, [(goal, "T-01")])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "unanswered"))

    def test_the_second_renewal_is_still_refused(self):
        goal = self.waiting()
        askclock.mark(self.root, self.clock())
        self.ran(gs.SHADOW_WAIT_HOURS * H + gs.PANEL_GRACE_S + 5)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])  # renewed once
        self.assertTrue(gs.read_task(self.root, goal, "T-01")["approval"]["renewed"])
        self.clock.advance(8 * H)  # stopped again
        askclock.mark(self.root, self.clock())
        self.ran(gs.SHADOW_WAIT_HOURS * H + gs.PANEL_GRACE_S + 5)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])

    def test_outside_shadow_mode_the_wall_clock_stays(self):
        goal = self.waiting(shadow=False)
        askclock.mark(self.root, self.clock())
        self.clock.advance(24 * H)
        askclock.mark(self.root, self.clock())
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])


class PlanAskTests(GoalCase):
    """Owner 2026-12-27: the plan ask (168 h) pauses over a stop too, in shadow mode."""

    def planned_goal(self, shadow=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        askclock.mark(self.root, self.clock())
        return self.planned(plan_hours=8)

    def test_a_plan_ask_with_an_8_hour_stop_is_not_expired(self):
        goal = self.planned_goal()
        self.clock.advance(8 * H + 60)  # no slice ran in this time
        askclock.mark(self.root, self.clock())
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        g = gs.read_goal(self.root, goal)
        self.assertIsNone(g["stopped"])
        self.assertIsNone(g["plan"]["answer"])

    def test_a_plan_ask_still_ends_after_its_hours_over_slices_that_ran(self):
        goal = self.planned_goal()
        self.clock.advance(8 * H)
        askclock.mark(self.root, self.clock())
        for _ in range(17):
            self.clock.advance(1800)
            askclock.mark(self.root, self.clock())
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "")])

    def test_outside_shadow_mode_the_plan_keeps_the_wall_clock(self):
        goal = self.planned_goal(shadow=False)
        self.clock.advance(8 * H + 60)
        askclock.mark(self.root, self.clock())
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "")])


class DriverMarksTests(unittest.TestCase):
    def test_a_slice_start_after_a_stop_says_the_stop_once_and_a_close_one_says_nothing(self):
        from pathlib import Path
        from tests.test_deploy_driver import Case
        case = Case("setUp")
        case.setUp()
        self.addCleanup(case.tmp.cleanup)
        d = case.driver()
        root = Path(case.tmp.name) / "root"
        root.mkdir()
        d.root, now = root, [1_000_000.0]
        d.now = lambda: now[0]
        d.ask_clock_mark(start=True)
        now[0] += 600
        d.ask_clock_mark(start=True)
        self.assertEqual([l for l in case.out if "Ask clock" in l], [])
        now[0] += 8 * H
        d.ask_clock_mark(start=True)
        d.ask_clock_mark()
        self.assertEqual(len([l for l in case.out if "no slice ran for 8 h 0 min" in l]), 1, case.out)
        self.assertEqual(askclock.paused_s(root, 0, now[0] + 1), 8 * H)



class PauseCapTests(GoalCase):
    """G-0719b (guide G-0413 note 2): one pause is capped, and the paused time is said in the slice end line."""

    def test_one_stop_holds_an_ask_for_at_most_the_cap(self):
        askclock.mark(self.root, 1000)
        askclock.mark(self.root, 1000 + 70 * H)  # a dead run: 70 h
        self.assertEqual(askclock.paused_s(self.root, 0, 1000 + 70 * H), askclock.MAX_PAUSE_S)
        self.assertEqual(askclock.ran_now(self.root, 0, 1000 + 70 * H), 1000 + 70 * H - 24 * H)

    def test_an_open_stop_is_capped_too(self):
        askclock.mark(self.root, 1000)
        self.assertEqual(askclock.paused_s(self.root, 1000, 1000 + 90 * H), 24 * H)

    def test_a_stop_inside_the_cap_counts_whole(self):
        askclock.mark(self.root, 1000)
        askclock.mark(self.root, 1000 + 23 * H)
        self.assertEqual(askclock.paused_s(self.root, 0, 1000 + 23 * H), 23 * H)

    def test_a_line_when_the_cap_bites_and_none_below_it(self):
        self.assertIn("counted for 24 h only", askclock.cap_line((0, 70 * H)))
        self.assertEqual(askclock.cap_line((0, 8 * H)), "")

    def test_the_end_line_says_hours_or_minutes_and_the_cap(self):
        self.assertEqual(askclock.end_line((0, 8 * H)), "Ask clock: paused 8 h at the start of this slice, held for the asks.")
        self.assertIn("paused 58 min", askclock.end_line((0, 3500)))
        self.assertIn("paused 24 h", askclock.end_line((0, 70 * H)))
        self.assertEqual(askclock.end_line(None), "")

    def fake(self):
        said = []
        d = NS(root=self.root, p=NS(id="p"), out=said.append, mono=lambda: 10, _slice_from_mono=0, _end_said=False,
               now=lambda: 1000 + 70 * H)
        d.ask_clock_mark = lambda start=False: driver.Driver.ask_clock_mark(d, start)
        d.spent_line = lambda minutes: "Slice spent: 1 runs."
        d.top_cost_line = lambda: ""
        d.run_table_lines = lambda: []
        d.slice_end_lines = lambda: []
        d.pool_end_line = lambda: ""
        return d, said

    def test_the_driver_says_the_cap_at_the_start_and_the_paused_time_in_the_end_lines(self):
        askclock.mark(self.root, 1000)
        d, said = self.fake()
        driver.Driver.ask_clock_mark(d, True)
        self.assertTrue(any("counted for 24 h only" in x for x in said), said)
        driver.Driver.say_end_lines(d)
        self.assertTrue(any("Ask clock: paused 24 h at the start of this slice" in x for x in said), said)


if __name__ == "__main__":
    unittest.main()
