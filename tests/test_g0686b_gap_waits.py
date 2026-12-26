"""G-0686b (Modal run e2e34: five gap rows held every slot for 19 passes, 13 tasks waited, `Blocked, the panel cannot free it` was said every pass
for every goal, `leftover` made rows the loop's sweep then cleared, `fix_cap` was answered `yes as a retry` up to 5 times). Real code in planted
roots (the Deadlock fixture of tests/test_g0641_gap_deadlock.py); only the clock, the git leftover read and the judges are stood in.
Each test fails on the code before G-0686b."""
from pathlib import Path
from unittest import mock

from deploy import notify, panelstep
from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, needsyou, taskqueue

T0 = 1_800_000_000
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class Passes(Deadlock):
    def sweep(self, now):
        said = []
        gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def test_a_row_with_no_progress_is_parked_by_passes_inside_one_slice(self):  # R1-15, R3-03
        fill(self.root, self.when, 2)
        said = []
        for i in range(gapfeed.PASSES_BEFORE_PARK + 1):
            said += self.sweep(T0 + i * (gapfeed.PASS_S + 10))  # 70 s apart: less than one round (600 s), far less than the lease (3600 s)
            if i < gapfeed.PASSES_BEFORE_PARK:
                self.assertEqual(gapfeed.open_count(self.root), 2, "pass %d" % i)
        self.assertLess((gapfeed.PASSES_BEFORE_PARK + 1) * (gapfeed.PASS_S + 10), gapfeed.LEASE_S)
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        self.assertEqual(len(said), 2, said)

    def test_many_calls_in_one_pass_count_once(self):  # the sweep runs for each waiting task
        fill(self.root, self.when, 1)
        for i in range(60):
            self.sweep(T0 + i)
        self.assertEqual(gapfeed.open_count(self.root), 1)

    def test_a_plan_made_for_another_row_does_not_reset_the_passes(self):  # R3-03: `planned N` changed every pass
        fill(self.root, self.when, 1)
        row = taskqueue.open_tasks(self.root)[0]
        got = 0
        for i in range(gapfeed.PASSES_BEFORE_PARK + 1):
            got = gapfeed.stale_rounds(self.root, row.id, "planned %d; G-M0900 T-01 needs owner fix_cap" % i, T0 + i * 70,
                                       "G-M0900 T-01 needs owner fix_cap")
        self.assertGreaterEqual(got, gapfeed.ROUNDS_BEFORE_PARK)

    def test_a_change_of_the_rows_own_state_restarts_the_passes(self):
        fill(self.root, self.when, 1)
        row = taskqueue.open_tasks(self.root)[0]
        for i in range(3 * gapfeed.PASSES_BEFORE_PARK):
            self.assertEqual(gapfeed.stale_rounds(self.root, row.id, "state %d" % i, T0 + i * 70), 0)

    def test_the_parking_line_says_minutes_and_passes_not_rounds(self):  # R1-17: `no change for 3 rounds` within 11 s of the start
        fill(self.root, self.when, 1)
        said = []
        for i in range(gapfeed.PASSES_BEFORE_PARK + 1):
            said += self.sweep(T0 + i * 70)
        self.assertEqual(len(said), 1, said)
        self.assertIn("min over", said[0])
        self.assertIn("passes", said[0])
        self.assertNotIn("rounds", said[0])


class Said(Deadlock):
    def test_a_line_is_said_again_only_when_its_state_changes(self):  # R3-14, R2-04
        self.assertEqual(gapfeed.said_change(self.root, "k", "A"), 1)
        self.assertEqual(gapfeed.said_change(self.root, "k", "A"), 0)
        self.assertEqual(gapfeed.said_change(self.root, "k", "B"), 2, "a changed state is said with its count")
        self.assertEqual(gapfeed.said_change(self.root, "other", "A"), 1)

    def test_the_record_is_bounded(self):
        for i in range(gapfeed.MAX_SAID + 20):
            gapfeed.said_change(self.root, "k%d" % i, "s")
        self.assertEqual(gapfeed.said_change(self.root, "k%d" % (gapfeed.MAX_SAID + 19), "s"), 0)
        self.assertEqual(gapfeed.said_change(self.root, "k0", "s"), 1, "the oldest was forgotten")

    def test_the_blocked_line_is_said_once_for_a_goal_while_the_holders_stay(self):
        fill(self.root, self.when)
        goal = self.new_wait()
        every = []
        for _ in range(gapfeed.MAX_FULL_PASSES + 6):
            self.hand(goal)
            every += self.out
        blocked = [x for x in every if x.startswith("Blocked, the panel cannot free it")]
        self.assertEqual(len(blocked), 1, blocked)
        self.assertNotIn("no held row has used", blocked[0])

    def test_the_full_line_is_said_once_across_processes(self):  # a set in memory is one process's
        fill(self.root, self.when)
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            for _ in range(3):
                gapfeed._FULL_SAID.clear()  # a new pass is a new process
                gapfeed.feed_failed(self.root, "G-M0121", "T-01", "x", True, self.when)
        self.assertEqual(len([x for x in said if x.startswith("Gap not queued")]), 1, said)


class Served(Deadlock):
    def test_a_freed_slot_goes_to_the_oldest_waiter_in_the_same_pass(self):  # R3-03: `4 of 5 open ... when a slot frees`
        fill(self.root, self.when)
        goal = self.new_wait()
        self.hand(goal)
        self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))
        taskqueue.close(self.root, taskqueue.open_tasks(self.root)[0].id, self.when, reason="gap_goal_missing")
        out = []
        self.assertEqual(panelstep.serve_waiters(self.root, self.when, out.append), 1, out)
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))

    def test_nothing_is_served_while_every_slot_is_held(self):
        fill(self.root, self.when)
        goal = self.new_wait()
        self.hand(goal)
        self.assertEqual(panelstep.serve_waiters(self.root, self.when, [].append), 0)
        self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))


class SweepClears(Deadlock):
    def test_a_clean_leftover_the_loop_gives_back_makes_no_gap_row(self):  # R1-16
        goal = self.new_wait()
        with mock.patch.object(gapfeed, "sweep_clears", return_value=True):
            self.assertIsNone(gapfeed.feed(self.root, goal, "T-01", "leftover", (("cause", {"word": "leftover"}),), self.when))
        self.assertEqual(gapfeed.open_count(self.root), 0)
        with mock.patch.object(gapfeed, "sweep_clears", return_value=False):
            self.assertIsNotNone(gapfeed.feed(self.root, goal, "T-01", "leftover", (("cause", {"word": "leftover"}),), self.when))

    def test_sweep_clears_uses_the_same_tests_as_the_loops_sweep(self):
        goal = self.new_wait()
        from umwayi import goalgit
        with mock.patch.object(goalgit, "leftover", return_value=[("task-branch", "b")]):
            self.assertTrue(gapfeed.sweep_clears(self.root, goal, "T-01"))
        with mock.patch.object(goalgit, "leftover", return_value=[("task-branch", "b"), ("other", "x")]):
            self.assertFalse(gapfeed.sweep_clears(self.root, goal, "T-01"))
        with mock.patch.object(goalgit, "leftover", return_value=[]):
            self.assertFalse(gapfeed.sweep_clears(self.root, goal, "T-01"))
        with mock.patch.object(goalgit, "leftover", return_value=[("folder", "f")]), mock.patch.object(needsyou, "clean_leftover", return_value=False):
            self.assertFalse(gapfeed.sweep_clears(self.root, goal, "T-01"), "a folder that holds work needs a plan")


class FixCap(Deadlock):
    def test_in_shadow_mode_a_fix_cap_task_is_retried_at_most_twice(self):  # R1-25, R2-03
        Path(self.root, "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.new_wait()
        self.assertEqual(needsyou.recheck_limit(self.root, "fix_cap"), needsyou.SHADOW_FIX_CAP_RETRIES)
        self.assertEqual(needsyou.recheck_limit(self.root, "leftover"), needsyou.MAX_RECHECKS)
        for _ in range(needsyou.SHADOW_FIX_CAP_RETRIES):
            self.assertTrue(needsyou.recheck_left(self.root, goal, "T-01", "fix_cap"))
            needsyou.bump(self.root, goal, "T-01", "fix_cap")
        self.assertFalse(needsyou.recheck_left(self.root, goal, "T-01", "fix_cap"))

    def test_without_shadow_mode_the_limit_is_the_old_one(self):
        self.assertEqual(needsyou.recheck_limit(self.root, "fix_cap"), needsyou.MAX_RECHECKS)


class Grace(Deadlock):
    def test_the_panels_extra_time_is_six_hours(self):  # R2-06
        self.assertEqual(gs.PANEL_GRACE_S, 6 * 3600)


class Words(Deadlock):
    def test_every_handled_item_is_named_by_its_cause_in_words(self):  # R1-26, R2-33
        items = ([f"goal G-M{n:04d} task T-01 (fix_cap): x" for n in range(5)] + ["goal G-M0071 task T-01 (ask): x", "goal G-M0120 task T-01 (config_no_row): x",
                 "goal G-M0087 task T-01 (stale): x", "the plan of goal G-M0001 waits for the panel, which decides first"])
        text = goalloop._grouped_items(items)
        self.assertNotIn(" and 1 more", text, "nothing is cut off")
        self.assertNotRegex(text, r"and \d+ more")
        for n in range(5):
            self.assertIn(f"G-M{n:04d} T-01", text)
        # the stale words say "the remote main": the any host ratchet (tests/test_any_host_map.py) allows no new bare origin/main in umwayi/goal*.py
        for word in ("fix cap reached", "an ask the panel answers", "no gap row yet", "the remote main", "a plan that waits"):
            self.assertIn(word, text)

    def test_stale_is_no_notice_to_the_owner_in_shadow_mode(self):  # R3-13
        self.assertIn("stale", notify.SHADOW_ROUTED)
        self.assertIn("busy", notify.SHADOW_ROUTED)


class Remaining(Deadlock):
    def test_the_shadow_cap_line_asks_no_person(self):  # R2-05, R1-25, R2-03: it said `needs you` while the list said `Handled by the panel`
        line = gl.LINE_CAP_SHADOW % ("Fix try 3 of task T-01 of goal G-M1", "no_commit", 3, 3, 3)
        self.assertNotIn("needs you", line)
        self.assertIn("gap row", line)
        self.assertIn("No person is asked", line)

    def test_the_waiting_rows_of_a_pass_drop_when_stale_rows_are_parked(self):  # R2-19: `took 3 row(s), 15 waiting` never dropped
        from umwayi import rowpass
        fill(self.root, self.when, 5)

        def waiting():
            ids = [r.id for r in taskqueue.open_tasks(self.root)]
            return len(rowpass.batch(ids, lambda i: (), 1)[1])
        before = waiting()
        # G-0694b: a row ages only inside the DELIVER_WINDOW rows goal creation picks next, so the rows park in waves, none starves
        for i in range(2 * (gapfeed.PASSES_BEFORE_PARK + 1)):
            gl.park_stale_rows(gl.make_ctx(self.root, out=[].append, now=T0 + i * 70))
        self.assertEqual((before, waiting()), (4, 0))

    def test_the_shadow_grace_after_the_shadow_wait_is_bounded(self):  # R2-06 (G-0688a: the wait is SHADOW_WAIT_HOURS, 2 h, not 24 h): the wait, then at most 6 h, then the old denial
        Path(self.root, "main-goal.md").write_text(SHADOW, encoding="utf-8")
        self.assertEqual(gs.grace_s(self.root), gs.PANEL_GRACE_S)
        self.assertLessEqual(gs.PANEL_GRACE_S, 6 * 3600)
