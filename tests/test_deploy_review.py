"""deploy/review.py (G-0256 T-09): the read-only end review of a root."""
import tempfile
import unittest
from pathlib import Path

from deploy import review
from tests.goal import goalsupport
from umwayi import budget, kill, logbook, taskqueue, units, usagepause

DAY = "2026-12-11"


def tree(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size) for p in Path(root).rglob("*") if p.is_file())


class EmptyTests(unittest.TestCase):
    def test_an_empty_root_is_a_whole_page_and_usage_is_64(self):
        with tempfile.TemporaryDirectory() as d:
            said = []
            self.assertEqual(review.main([d, "--day", DAY, "--cap", "100"], out=said.append), 0)
            text = "\n".join(said)
            self.assertIn("Logbook chain: whole, 0 entries", text)
            self.assertIn("Spent on 2026-12-11: 0 UU of a daily cap of 100 UU", text)
            self.assertIn("Waiting for the owner: nothing", text)
            self.assertEqual(tree(d), [])  # it wrote nothing
            for bad in ([], [d, d], [d, "--cap", "0"], [d, "--cap"], [d, "--day", "soon"], [d + "/missing"], ["--x"]):
                self.assertEqual(review.main(bad, out=said.append), 64, bad)


class GoalTests(goalsupport.GoalCase):
    def test_the_page_names_states_reasons_spend_pauses_and_what_waits(self):
        goal = self.approved(4, goal_budget=200)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "tests")
        self.move(goal, "T-02", "running", "start")
        self.move(goal, "T-02", "stopped", "supervisor")
        self.move(goal, "T-03", "needs owner", "ask")
        run = "a" * 16
        logbook.append(self.root, budget.entry(self.when, budget.reserve_text(run, "x", "claude-code", 70 * units.MICROS_PER_UU), "x", "x"))
        logbook.append(self.root, usagepause.entry(self.when, int(self.clock()), goal, "T-04", "builder", 1, 1800))
        logbook.append(self.root, logbook.Entry(self.when, "umwayi check", "a check", "x" + logbook.supervised_mark(run), "x"))
        logbook.append(self.root, logbook.Entry(self.when, "umwayi check", "a check by hand", "x", "x"))
        row = taskqueue.add(self.root, "decision", "Decide a thing", "Recommended: yes.", self.when)
        kill.turn_on(self.root, self.when)
        before = tree(self.root)
        said = []
        self.assertEqual(review.main([str(self.root), "--day", self.when, "--cap", "100"], out=said.append), 0)
        text = "\n".join(said)
        self.assertIn("Tasks: merged 0, in review 0, running 0, queued 1, needs owner 1, failed 1, stopped 1 (of 4)", text)
        for line in (f"  {goal} T-01: failed (tests)", f"  {goal} T-02: stopped (supervisor)", f"  {goal} T-03: needs owner (ask)",
                     "Spent on " + self.when + ": 70 UU of a daily cap of 100 UU", "Usage limit pauses seen: 1",
                     "the kill switch is on", row.id, "Modal's own charges are not counted here",
                     "Check and run entries on the day that name no run: 1 of 2"):
            self.assertIn(line, text)
        self.assertEqual(tree(self.root), before)  # read only

    def test_a_logbook_that_does_not_pass_its_check_is_said_and_is_exit_2(self):
        self.approved(1)
        with open(self.root / "LOGBOOK.md", "a", encoding="utf-8") as f:
            f.write("\nedited by hand\n")
        said = []
        self.assertEqual(review.main([str(self.root), "--day", self.when], out=said.append), 2)
        self.assertIn("NOT whole", "\n".join(said))


if __name__ == "__main__":
    unittest.main()
