"""G-0681c (e2e 33: five gap rows sat at `round 1 of 6` for a whole slice, the cap read `7 of 5`, four more rows were queued for goals blocked on
the full cap, and no `Goal creation pass` line was said). Real code in planted roots (the Deadlock fixture of tests/test_g0641_gap_deadlock.py);
only the clock and the lane are stood in. Methods copied from proven systems (docs/research-g0681c.md): a work queue with bounded concurrency
(the oldest MAX_OPEN rows hold the slots, the rest wait in line), the Kubernetes workqueue rate limited retry (a failed attempt that never ran is
no attempt), and a lease with a timeout (a holder that does not renew loses its slot)."""
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0536_answer_seat import Wired
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, roundloop, taskqueue

T0 = 1_800_000_000


class Base(Deadlock):
    def qc(self, now, said=None):
        return gl.make_ctx(self.root, out=(said if said is not None else []).append, now=now)

    def open_rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]

    def ghost(self, row, now):
        """What a planning start leaves when the run did not start (worktree_cap): a goal of the row with no plan."""
        text = "Plan the queue task %s: %s" % (row.id, row.title)
        return gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=now)


class Ghost(Base):
    def test_recreate_a_start_that_made_no_plan_does_not_spend_a_round_and_the_row_is_planned_again(self):
        fill(self.root, self.when, 1)
        row = self.open_rows()[0]
        for i in range(4):
            self.ghost(row, T0 + i)
        now = T0 + 10_000
        ctx = self.qc(now)
        goals = gl._row_goals(ctx)[row.id]
        self.assertEqual(len(goals), 4)
        self.assertEqual(gl._counted_goals(ctx, goals), [], "four starts that made no plan are no round")
        self.assertEqual(set(gl._row_words(ctx, goals)), {"ghost"})
        said = []
        picked = gl._next_row(self.qc(now, said))
        self.assertEqual(picked.id, row.id, "the row is planned again, it is not 'in work'")
        self.assertIn(roundloop.round_line(row.id, 0, roundloop.ROUNDS), said)

    def test_a_young_start_is_still_a_run_in_work(self):
        fill(self.root, self.when, 1)
        row = self.open_rows()[0]
        self.ghost(row, T0)
        ctx = self.qc(T0 + 5)
        self.assertEqual(gl._row_words(ctx, gl._row_goals(ctx)[row.id]), ["plan"])
        self.assertIsNone(gl._next_row(self.qc(T0 + 5)))

    def test_free_starts_are_bounded_by_the_rounds(self):
        fill(self.root, self.when, 1)
        row = self.open_rows()[0]
        for i in range(roundloop.ROUNDS + 2):
            self.ghost(row, T0 + i)
        ctx = self.qc(T0 + 10_000)
        self.assertEqual(len(gl._counted_goals(ctx, gl._row_goals(ctx)[row.id])), 2)

    def test_a_start_with_no_plan_is_not_a_plan_that_waits_and_holds_its_slot(self):
        fill(self.root, self.when, 1)
        self.ghost(self.open_rows()[0], T0)
        self.assertEqual(gapfeed.open_count(self.root), 1)

    def test_new_starts_do_not_reset_the_rounds_of_the_row_so_it_is_parked(self):
        fill(self.root, self.when, 2)
        rows = self.open_rows()
        said = []
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 1):
            now = T0 + 10_000 + i * gapfeed.ROUND_S
            self.ghost(rows[0], now - 400)  # one more start that made no plan, each round
            gl.park_stale_rows(self.qc(now, said))
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        self.assertEqual(sum("parked" in s for s in said), 2, said)


class Lease(Base):
    def test_a_row_whose_state_keeps_changing_is_parked_when_its_lease_is_over(self):
        fill(self.root, self.when, 1)
        row = self.open_rows()[0]
        for i in range(3):  # the state text changes each time: no round is ever counted
            gapfeed.stale_rounds(self.root, row.id, "state %d" % i, T0 + i * 60)
        self.assertEqual(gapfeed.stale_rounds(self.root, row.id, "state 9", T0 + 200), 0)
        late = gapfeed.stale_rounds(self.root, row.id, "state 10", T0 + gapfeed.LEASE_S + 1)
        self.assertGreaterEqual(late, gapfeed.ROUNDS_BEFORE_PARK)

    def test_a_row_that_worked_starts_a_new_lease(self):
        fill(self.root, self.when, 1)
        row = self.open_rows()[0]
        gapfeed.stale_rounds(self.root, row.id, "a", T0)
        gapfeed.stale_clear(self.root, row.id)
        self.assertEqual(gapfeed.stale_rounds(self.root, row.id, "a", T0 + gapfeed.LEASE_S + 5), 0)


class Cap(Base):
    def test_recreate_seven_open_rows_read_five_of_five(self):
        fill(self.root, self.when, 7)
        self.assertEqual(len(self.open_rows()), 7)
        self.assertEqual(gapfeed.open_count(self.root), gapfeed.MAX_OPEN)
        self.assertEqual(len(gapfeed.holders(self.root).split(", ")), gapfeed.MAX_OPEN)
        self.assertTrue(gapfeed.is_full(self.root))
        oldest = [r.id for r in self.open_rows()][:gapfeed.MAX_OPEN]
        self.assertEqual(gapfeed.holders(self.root), ", ".join(oldest))

    def test_four_blocked_tasks_make_one_row(self):
        fill(self.root, self.when)
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            ids = {gapfeed.feed_blocked(self.root, "G-M0%d" % (106 + i), "T-01", self.when) for i in range(4)}
        self.assertEqual(len(ids), 1, ids)
        rows = [r for r in taskqueue.open_tasks(self.root) if gapfeed.BLOCKED_WORD in r.title]
        self.assertEqual(len(rows), 1)
        self.assertEqual(sum(s.startswith("Gap queued") for s in said), 1, said)
        self.assertEqual(sum("already asks" in s for s in said), 3, said)


class PassLine(Base):
    def test_the_pass_runs_when_no_plan_was_made(self):
        calls = []  # G-0702c: _row_batch takes a fourth argument, the hold reason
        st = mock.Mock(plan_misses=0)
        ctx = self.qc(T0)
        with mock.patch.object(goalloop, "_row_batch", side_effect=lambda c, s, m, h=None: calls.append(1) or set()), \
                mock.patch.object(goalloop, "lane", return_value="plan"):
            goalloop._fill_ready(ctx, "G-1", st, "nothing")
            goalloop._fill_ready(ctx, "G-1", st, "failed")
        self.assertEqual(calls, [1, 1])

    def test_the_pass_says_its_fixed_line_with_open_rows(self):
        fill(self.root, self.when, 2)
        lines = []
        st = mock.Mock(plan_misses=0)
        st.note_once = lambda c, key, line: lines.append(line)
        ctx = self.qc(T0)
        with mock.patch.object(goalloop, "lane", return_value="plan"), mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[]):
            goalloop._fill_ready(ctx, "G-1", st, "nothing")
        self.assertEqual(len(lines), 1, lines)
        # G-0702c (E36-15): no plan was made, so no row was "taken": the line says the hold and its reason
        self.assertRegex(lines[0], r"^Goal creation pass: held, \d+ row\(s\) wait, no goal is planned now: the plan lane made no new plan in this pass \(nothing\)\.$")


class RefillBudgetHold(Base):
    def test_the_hold_is_the_spent_task_rule_not_the_budget_block(self):
        """B9: `Refill: ... would pass its task budget` for G-M0094 comes from `task_budget_spent` (G-0666a): in open mode a task with nothing
        left stops at once (`task_cap_crossed`), so it waits for the panel's allowance. `budget_block` itself is silent in open mode."""
        from umwayi import budget, goalrun
        goal = self.new_wait()
        with mock.patch.object(budget, "open_mode", return_value=True):
            self.assertIsNone(goalrun.budget_block(self.root, goal, "T-01"))  # budget_block itself is silent in open mode
            t = gs.read_task(self.root, goal, "T-01")
            total = t["packet"].get("budget_uu")
            self.assertIsInstance(total, int)
            with mock.patch.object(gs, "read_task", return_value=dict(t, spent_uu=total)):
                self.assertFalse(goalrun.task_budget_spent(self.root, goal, "T-01"))  # G-0694a (owner decision 2026-12-26): nothing left, still no hold in open mode
            with mock.patch.object(gs, "read_task", return_value=dict(t, spent_uu=total - 1)):
                self.assertFalse(goalrun.task_budget_spent(self.root, goal, "T-01"))  # one UU left: no hold
        with mock.patch.object(budget, "open_mode", return_value=False):
            self.assertFalse(goalrun.task_budget_spent(self.root, goal, "T-01"))  # outside open mode this hold is not used


class DriverBeforeVote(Wired):
    """RC-15: the driver asks `gapfeed.cannot_move` before it takes a vote: a full wait is skipped with one line and no judge is run."""

    def run_with(self, full):
        with mock.patch.object(gapfeed, "cannot_move", return_value=full):
            self.d.vote_waiting(answer=self.answer, phase="answers")
        return getattr(self.d, "_answer_skips", [])

    def skip_lines(self):
        return [l for l in self.out if l.startswith("Vote skipped: goal G-0007 task T-01")]

    def test_a_wait_with_every_slot_held_is_skipped_and_never_voted(self):
        self.assertEqual(self.run_with("gap_slots_full"), ["G-0007 T-01 gap_slots_full"])
        self.assertEqual(self.asked, [])  # no vote was asked
        self.assertEqual(len(self.skip_lines()), 1)

    def test_the_skip_line_is_said_once_for_a_wait(self):
        self.run_with("gap_slots_full")
        self.run_with("gap_slots_full")
        self.assertEqual(len(self.skip_lines()), 1)

    def test_a_wait_that_can_move_is_voted(self):
        self.assertEqual(self.run_with(None), [])
        self.assertEqual(self.asked, [("G-0007", "T-01")])
        self.assertEqual(self.skip_lines(), [])


class Rows(Base):
    """Cycle 8 rows: RB-26 slot order, RB-06 the 24 h denial, RC-15 votes on waits that cannot move."""

    def wait(self):
        goal = self.new_wait()
        return goal, "T-01"

    def test_rc15_a_wait_with_every_slot_held_is_not_voted(self):
        fill(self.root, self.when)
        goal, task = self.wait()
        self.assertEqual(gapfeed.cannot_move(self.root, goal, task), "gap_slots_full")
        line = gapfeed.LINE_CANNOT_MOVE % (goal, task, 5, 5, gapfeed.holders(self.root))
        self.assertTrue(line.startswith("Vote skipped: goal "))

    def test_rc15_with_a_free_slot_the_vote_is_taken(self):
        goal, task = self.wait()
        self.assertIsNone(gapfeed.cannot_move(self.root, goal, task))

    def test_rb26_the_oldest_waiting_task_gets_the_freed_slot(self):
        fill(self.root, self.when)
        old, new = self.wait()[0], None
        with mock.patch.object(gapfeed.time, "time", return_value=T0):
            gapfeed.take(self.root, old, "T-01", "failed_x", gapfeed.FULL)
        other = "G-M0777"
        with mock.patch.object(gapfeed.time, "time", return_value=T0 + 500):
            gapfeed.take(self.root, other, "T-01", "failed_x", gapfeed.FULL)
        self.assertFalse(gapfeed.older_waiter(self.root, old, "T-01", "failed_x"))
        # the newer one is not older than anybody who waits and is alive; make the older one count as alive
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertTrue(gapfeed.older_waiter(self.root, other, "T-01", "failed_x"))
            self.assertFalse(gapfeed.older_waiter(self.root, old, "T-01", "failed_x"))
            self.assertTrue(gapfeed.older_waiter(self.root, "G-M0888", "T-01", "failed_x"), "no record yet is the newest")

    def test_rb26_a_free_slot_is_kept_for_the_oldest_wait(self):
        with mock.patch.object(gapfeed.time, "time", return_value=1000):  # long ago: older than the real clock the newer wait is stamped with
            gapfeed.take(self.root, "G-M0111", "T-01", "failed_scope", gapfeed.FULL)
        gapfeed.take(self.root, "G-M0111", "T-01", "failed_scope", gapfeed.FULL)  # G-0705h: a live head was taken a moment ago (a head not taken for WAIT_STALE_S is skipped)
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0222", "T-01", "scope", False, self.when), "the newer wait leaves the slot")
            self.assertEqual(gapfeed.open_count(self.root), 0)
            self.assertEqual(gapfeed.diagnose(self.root, "G-M0222", "T-01", "failed_scope"), gapfeed.FULL)
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0111", "T-01", "scope", False, self.when), "the oldest takes it")

    def test_rb06_a_wait_the_panel_holds_is_not_denied_at_48_hours(self):
        fill(self.root, self.when)
        goal, task = self.wait()
        t = gs.read_task(self.root, goal, task)
        late = t["approval"]["deadline"] + gs.PANEL_GRACE_S + 5
        gapfeed.take(self.root, goal, task, t["reason"], gapfeed.FULL)
        with mock.patch.object(gs, "grace_s", return_value=gs.PANEL_GRACE_S):
            self.assertEqual(gs.deny_expired(self.root, when=self.when, now=late), [])
            self.assertEqual(gs.read_task(self.root, goal, task)["state"], "needs owner")
            # the record is used up: the old denial comes back (bounded)
            for _ in range(gapfeed.MAX_FULL_PASSES + 1):
                gapfeed.take(self.root, goal, task, t["reason"], gapfeed.FULL)
            # Q-1437 (on purpose): the first expiry renews the ask once; G-0706b: the second one is the old denial only for a wait that is the owner's alone
            self.assertEqual(gs.deny_expired(self.root, when=self.when, now=late), [])
            with mock.patch("umwayi.needsyou.owner_cause", lambda root, goal, task, reason, shadow=False: "money"):
                self.assertEqual(gs.deny_expired(self.root, when=self.when, now=late + 3 * 86400), [(goal, task)])

    def test_rb06_a_wait_with_no_panel_work_is_denied_as_before(self):
        goal, task = self.wait()
        late = gs.read_task(self.root, goal, task)["approval"]["deadline"] + gs.PANEL_GRACE_S + 5
        with mock.patch.object(gs, "grace_s", return_value=gs.PANEL_GRACE_S):
            self.assertEqual(gs.deny_expired(self.root, when=self.when, now=late), [])  # Q-1437: renewed once
            with mock.patch("umwayi.needsyou.owner_cause", lambda root, goal, task, reason, shadow=False: "money"):  # G-0706b: only a wait of the owner's alone is denied again
                self.assertEqual(gs.deny_expired(self.root, when=self.when, now=late + 3 * 86400), [(goal, task)])


if __name__ == "__main__":
    import unittest
    unittest.main()
