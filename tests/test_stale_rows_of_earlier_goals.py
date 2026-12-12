"""G-0146: a planning run whose guide starts also closes the open `worktree_cap` and `main_behind_origin` start rows of
earlier goals, and the `needs you` rows of tasks that no longer need the owner, each with one logbook line that gives the
reason."""

import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import kill, logbook, taskqueue


def title(goal, word):
    return f"Goal {goal} could not start its planning run ({word})"


def needs_you(goal, task, word="config"):
    return f"Goal {goal} task {task} needs you ({word})"


class StaleRowsTests(cs.CmdCase):
    def seed(self, text, kind="decision"):
        return taskqueue.add(self.root, kind, text, "Read it.", self.when).id

    def run_start(self, script=None, spawn=None):
        """`goal start` with a good plan by default; `spawn` wraps the fake agent's spawn. Returns the exit code."""
        del self.out[:]
        script = {"steps": [cs.plan_line()], "spend": 5} if script is None else script
        c = self.ctx([script])
        if spawn is not None:
            c.env_kw["spawn"] = spawn(self.children.spawn)
        return cs.gl.dispatch(c, cs.ARGS["start"](cs.GOAL_TEXT, "claude-guide", 20))

    def status_of(self, row_id):
        return next(r.status for r in taskqueue.list_rows(self.root) if r.id == row_id)

    def line_of(self, row_id):
        lines = (self.root / "queue.md").read_bytes().split(b"\n")
        return next(x for x in lines if x.startswith(f"| {row_id} |".encode()))

    def closes(self):
        return [e for e in logbook.read_checked(self.root) if e.source == "umwayi queue close"]

    def closes_of(self, row_id):
        return [e for e in self.closes() if e.added.split()[0] == row_id]

    def move(self, task, new, reason):
        gs.change_state(self.root, "G-0001", task, new, reason, when=self.when, now=int(self.clock()))

    def row_titled(self, text):
        return next(r.id for r in taskqueue.list_rows(self.root) if r.title == text)

    def two_needs_you_rows(self):
        """G-0001 with two tasks that asked for the owner. T-01 has since been stopped and left its row open; T-02 still
        needs the owner. Returns (row of T-01, row of T-02)."""
        self.g_approved(tasks=2)
        for task in ("T-01", "T-02"):
            self.move(task, "needs owner", "config")
        self.move("T-01", "stopped", "owner")
        rows = self.row_titled(needs_you("G-0001", "T-01")), self.row_titled(needs_you("G-0001", "T-02"))
        self.assertEqual([self.status_of(r) for r in rows], ["open", "open"])
        return rows

    def test_a_good_run_closes_the_passing_start_rows_of_an_earlier_goal(self):
        self.assertEqual(self.run_start(), 0, self.err)
        rows = [self.seed(title("G-0001", w)) for w in ("worktree_cap", "main_behind_origin")]
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual(gs.list_goals(self.root), ["G-0001", "G-0002"])
        self.assertEqual([self.status_of(r) for r in rows], ["closed", "closed"])

    def test_other_causes_later_goals_and_other_rows_stay_byte_for_byte(self):
        self.assertEqual(self.run_start(), 0, self.err)
        keep = [self.seed(title("G-0001", w)) for w in
                ("rules_said_ask", "worktree_leftover", "worktree_not_clean", "budget_said_ask", "run_lock_busy")]
        keep += [self.seed(title(g, w)) for g in ("G-0003", "G-0099") for w in ("worktree_cap", "main_behind_origin")]
        keep.append(self.seed(title("G-0001", "worktree_cap"), kind="task"))
        keep.append(self.seed(title("G-0001", "worktree_cap") + " again"))
        keep.append(self.seed(needs_you("G-0050", "T-01")))  # no such task can be read
        before = {r: self.line_of(r) for r in keep}
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual({r: self.line_of(r) for r in keep}, before)
        self.assertNotIn(gr.STALE_NOT_CLOSED, self.out)

    def test_the_needs_you_row_of_a_task_that_moved_on_is_closed_and_of_a_waiting_task_stays(self):
        moved, waiting = self.two_needs_you_rows()
        before = self.line_of(waiting)
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual(self.status_of(moved), "closed")
        self.assertEqual(self.line_of(waiting), before)

    def test_each_closed_row_gets_exactly_one_logbook_entry_with_the_row_and_a_reason(self):
        moved, _waiting = self.two_needs_you_rows()
        cap = self.seed(title("G-0001", "worktree_cap"))
        behind = self.seed(title("G-0001", "main_behind_origin"))
        seen = len(self.closes())
        self.assertEqual(self.run_start(), 0, self.err)
        reasons = {
            cap: "the guide of goal G-0002 started, so the worktree_cap row of earlier goal G-0001 no longer holds",
            behind: "the guide of goal G-0002 started, so the main_behind_origin row of earlier goal G-0001 no longer holds",
            moved: "task T-01 of goal G-0001 is stopped, not needs owner, so its needs you row no longer holds",
        }
        for row, reason in reasons.items():
            with self.subTest(row):
                entries = self.closes_of(row)
                self.assertEqual(len(entries), 1)
                self.assertTrue(entries[0].added.startswith(f"{row} closed on "), entries[0].added)
                self.assertTrue(entries[0].added.endswith("; reason: " + reason), entries[0].added)
        self.assertEqual(len(self.closes()), seen + len(reasons))

    def stale_rows(self):
        """One row of each new kind, open. Returns their ids."""
        moved, _waiting = self.two_needs_you_rows()
        return [moved, self.seed(title("G-0001", "worktree_cap")), self.seed(title("G-0001", "main_behind_origin"))]

    def assert_untouched(self, before):
        self.assertEqual({r: self.line_of(r) for r in before}, before)
        self.assertEqual([e for r in before for e in self.closes_of(r)], [])

    def test_with_the_kill_switch_on_nothing_is_closed(self):
        before = {r: self.line_of(r) for r in self.stale_rows()}
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_start(), 3)
        self.assert_untouched(before)

    def test_a_kill_switch_turned_on_after_one_close_stops_the_closing(self):
        rows = self.stale_rows()
        real = taskqueue.close

        def close_then_kill(*args, **kwargs):
            done = real(*args, **kwargs)
            kill.turn_on(self.root, self.when)
            return done

        with mock.patch.object(taskqueue, "close", side_effect=close_then_kill):
            self.run_start()
        self.assertEqual(sorted(self.status_of(r) for r in rows), ["closed", "open", "open"])

    def test_nothing_is_closed_when_the_guide_did_not_start(self):
        before = {r: self.line_of(r) for r in self.stale_rows()}
        with self.subTest("refused by the gate"):
            self.gate_code = 2
            self.assertEqual(self.run_start(), 3, self.err)
            self.assertEqual(self.children.started(), 0)
            self.assert_untouched(before)
            self.gate_code = 0
        with self.subTest("reserved, then a failing exit with no plan line"):
            self.assertEqual(self.run_start({"steps": [{"exit": 2}], "spend": None}), 2, self.err)
            self.assert_untouched(before)

    def test_a_queue_that_cannot_be_read_leaves_the_exit_code_as_before(self):
        def broken_run():
            (self.root / "queue.md").write_text("not a table\n", encoding="utf-8")
            code = self.run_start()
            self.assertEqual((self.root / "queue.md").read_text(encoding="utf-8"), "not a table\n")
            return code

        with mock.patch.object(gr._PlanRun, "after_started", gr._Run.after_started):
            without = broken_run()
        self.assertEqual(broken_run(), without)
        self.assertIn(gr.STALE_NOT_CLOSED, self.out)

    def test_a_queue_that_cannot_be_written_leaves_the_exit_code_as_before(self):
        rows = self.stale_rows()
        for error in (gr.UmwayiError("queue.md cannot be written, nothing was changed"), OSError("no")):
            with self.subTest(type(error).__name__), mock.patch.object(taskqueue, "close", side_effect=error):
                self.assertEqual(self.run_start(), 0, self.err)
                self.assertEqual([self.status_of(r) for r in rows], ["open"] * 3)
                self.assertIn(gr.STALE_NOT_CLOSED, self.out)


if __name__ == "__main__":
    unittest.main()
