"""G-0096, narrowed by G-0130: a goal planning run whose guide starts closes the open `could not start` rows of its own
goal. These tests hold the gates of that step. `tests/test_goal_own_rows.py` holds which rows close and why."""

import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import kill, logbook, taskqueue

LATER_S = 400 * 86400  # moves the fake clock past today, so a run date differs from the day a row was added


def title(goal, word="rules_said_ask"):
    return f"Goal {goal} could not start its planning run ({word})"


class CloseStaleStartRowsTests(cs.CmdCase):
    def seed(self, text, kind="decision"):
        return taskqueue.add(self.root, kind, text, "Read it.", self.when).id

    def run_start(self, spawn=None, scripts=None, budget=20):
        """`goal start` with a good plan by default; `spawn` wraps the fake agent's spawn. Returns the exit code."""
        del self.out[:]
        c = self.ctx([{"steps": [cs.plan_line()], "spend": 5}] if scripts is None else scripts)
        if spawn is not None:
            c.env_kw["spawn"] = spawn(self.children.spawn)
        return cs.gl.dispatch(c, cs.ARGS["start"](cs.GOAL_TEXT, "claude-guide", budget))  # Q-1822: the same text, guide and budget after a refused run is the same goal

    def next_goal(self):
        """Make goal G-0001 so that rows of an earlier goal can be seeded and the next run is G-0002."""
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual(gs.list_goals(self.root), ["G-0001"])

    def queue_bytes(self):
        return (self.root / "queue.md").read_bytes()

    def line_of(self, row_id):
        return next(x for x in self.queue_bytes().split(b"\n") if x.startswith(f"| {row_id} |".encode()))

    def status_of(self, row_id):
        return next(r.status for r in taskqueue.list_rows(self.root) if r.id == row_id)

    def closes(self):
        return [e for e in logbook.read_checked(self.root) if e.source == "umwayi queue close"]

    def test_a_started_run_closes_its_rows_with_the_run_date(self):
        self.next_goal()
        rows = [self.seed(title("G-0002", w)) for w in ("rules_said_ask", "run_lock_busy", "agent_cannot_be_gated")]
        self.clock.advance(LATER_S)
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual([self.status_of(r) for r in rows], ["closed"] * 3)
        when = self.env.when()
        self.assertGreater(when, self.when)
        entries = [e for e in self.closes() if e.added.split()[0] in rows]  # an expired plan row is closed elsewhere
        self.assertEqual([(e.added.split()[0], e.date) for e in entries], [(r, when) for r in rows])

    def test_each_row_goes_through_taskqueue_close(self):
        self.next_goal()
        rows = [self.seed(title("G-0002")), self.seed(title("G-0002", "worktree_leftover"))]
        with mock.patch.object(taskqueue, "close", wraps=taskqueue.close) as close:
            self.assertEqual(self.run_start(), 0, self.err)
        reason = gr.STARTED_REASON.format(goal="G-0002")
        self.assertEqual(close.call_args_list, [mock.call(self.env.root, r, self.env.when(), reason=reason) for r in rows])

    def test_a_row_the_planning_run_itself_added_stays_open_after_a_later_goal_starts(self):
        good = (self.root / "rules.yaml").read_text(encoding="utf-8")
        (self.root / "rules.yaml").write_text(good.replace("type: goal_start", "type: nothing"), encoding="utf-8")
        self.assertEqual(self.run_start(), 3, self.err)
        row = taskqueue.list_rows(self.root, status="open")[0]
        self.assertEqual(row.title, title("G-0001"))
        (self.root / "rules.yaml").write_text(good, encoding="utf-8")
        self.assertEqual(self.run_start(budget=21), 0, self.err)  # another budget: a later goal, not the retry of G-0001 (Q-1822)
        self.assertEqual(self.status_of(row.id), "open")

    def test_other_rows_stay_byte_for_byte(self):
        self.next_goal()
        keep = [
            self.seed(title("G-0002"), kind="task"),
            self.seed("Goal G-0002 task T-01: pull request #3 conflicts with main"),
            self.seed("Goal G-0002 stopped: its budget is spent"),
            self.seed(title("G-0002") + " again"),
            self.seed("Note: " + title("G-0002")),
            self.seed(title("G-0001")),
            self.seed(title("G-0099")),
        ]
        answered, closed = self.seed(title("G-0002", "answered_one")), self.seed(title("G-0002", "closed_one"))
        taskqueue.answer(self.root, answered, "Seen.", self.when, revisit_if="none")
        taskqueue.close(self.root, closed, self.when)
        own = self.seed(title("G-0002"))
        before = {r: self.line_of(r) for r in keep + [answered, closed]}
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual({r: self.line_of(r) for r in before}, before)
        self.assertEqual(self.status_of(own), "closed")
        self.assertEqual([e.added.split()[0] for e in self.closes()], [closed, own])

    def test_with_the_kill_switch_on_nothing_is_closed(self):
        self.next_goal()
        self.seed(title("G-0002"))
        before = self.queue_bytes()
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_start(), 3)
        self.assertEqual(self.queue_bytes(), before)
        self.assertEqual(self.closes(), [])

    def test_a_kill_switch_turned_on_as_the_guide_starts_closes_nothing(self):
        self.next_goal()
        row = self.seed(title("G-0002"))
        before = self.line_of(row)

        def spawn(real):
            def go(argv, cwd, environ):
                proc = real(argv, cwd, environ)
                kill.turn_on(self.root, self.when)
                return proc
            return go

        self.assertEqual(self.run_start(spawn=spawn), 3)
        self.assertEqual(self.line_of(row), before)  # the stop of the goals closes their own plan rows, not this one
        self.assertNotIn(row, [e.added.split()[0] for e in self.closes()])

    def test_a_run_refused_before_the_guide_starts_closes_nothing(self):
        self.next_goal()
        good = (self.root / "rules.yaml").read_text(encoding="utf-8")
        gate = self.gate
        refusals = {
            "rules": lambda: (self.root / "rules.yaml").write_text(
                good.replace("type: goal_start", "type: nothing"), encoding="utf-8"),
            "gate": lambda: setattr(self, "gate_code", 2),
            "gate of the plan worktree": lambda: setattr(
                self, "gate", lambda root, name, workdir=None: gr.agents.Result(0 if workdir is None else 2, [])),
        }
        for number, (name, refuse) in enumerate(refusals.items(), 2):
            with self.subTest(name):
                row = self.seed(title(f"G-{number:04d}", "seeded"))  # a row of the goal this run makes
                before = self.line_of(row)
                refuse()
                self.assertEqual(self.run_start(budget=18 + number), 3, self.err)  # a budget of its own, so each refused run is a new goal (Q-1822 reuses one for the same budget)
                self.assertEqual(gs.list_goals(self.root)[-1], f"G-{number:04d}")
                self.assertEqual(self.children.started(), 0)
                self.assertEqual(self.line_of(row), before)
                self.assertEqual(self.closes(), [])
                (self.root / "rules.yaml").write_text(good, encoding="utf-8")
                self.gate_code, self.gate = 0, gate

    def test_a_queue_that_cannot_be_read_leaves_the_outcome_as_before(self):
        def broken_run(close_rows):
            (self.root / "queue.md").write_text("not a table\n", encoding="utf-8")
            patch = mock.patch.object(gr._PlanRun, "after_started", gr._Run.after_started)
            if close_rows:
                code = self.run_start()
            else:
                with patch:
                    code = self.run_start()
            self.assertEqual((self.root / "queue.md").read_text(encoding="utf-8"), "not a table\n")
            return code, self.children.started()

        without = broken_run(False)
        self.assertEqual(broken_run(True), without)
        self.assertIn(gr.STALE_NOT_CLOSED, self.out)

    def test_a_queue_that_cannot_be_written_leaves_the_outcome_as_before(self):
        self.next_goal()
        errors = (gr.UmwayiError("queue.md cannot be written, nothing was changed"), OSError("no"))
        for number, error in enumerate(errors, 2):
            row = self.seed(title(f"G-{number:04d}"))
            with self.subTest(error=type(error).__name__), mock.patch.object(taskqueue, "close", side_effect=error):
                self.assertEqual(self.run_start(), 0, self.err)
                self.assertEqual(self.status_of(row), "open")
                self.assertIn(gr.STALE_NOT_CLOSED, self.out)

    def test_a_missing_queue_says_nothing(self):
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertNotIn(gr.STALE_NOT_CLOSED, self.out)


if __name__ == "__main__":
    unittest.main()
