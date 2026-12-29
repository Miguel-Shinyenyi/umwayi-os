"""G-0702c (E36-15): "Goal creation pass: took 5 row(s)" is said only when a plan can follow.

e2e36 said "took 5 row(s), 20 waiting", then 21, then 22, three times, and no goal was made: 15 rows "taken", the backlog grew. The pass
line was printed before the gates that stop the fill (no fresh plan, a failed plan lately, an open pull request, goals already
runnable at the cap). Flow place: modules -> goals, goal creation. A taken row must end as a goal or be held with a reason."""
from unittest import mock

from tests.test_g0681c_gaps import Base, T0
from tests.test_g0556_gap_waits import fill
from umwayi import goalloop, rowpass


class PassLine(Base):
    def run_fill(self, prior="made", ready=0, cap=3, plan_misses=0, pr_open=False):
        lines = []
        st = mock.Mock(plan_misses=plan_misses)
        st.note_once = lambda c, key, line: lines.append(line)
        ctx = self.qc(T0)
        with mock.patch.object(goalloop, "lane", return_value="plan"), mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[]), \
                mock.patch.object(goalloop, "_ready_total", return_value=ready), mock.patch.object(goalloop, "_fill_cap", return_value=cap), \
                mock.patch.object(goalloop, "_pr_open", return_value=pr_open), \
                mock.patch.object(goalloop, "_wants_extra_plan", return_value=None) as wants:
            goalloop._fill_ready(ctx, "G-1", st, prior)
        return lines, wants

    def test_rows_at_the_runnable_cap_are_held_with_the_reason_not_taken(self):
        fill(self.root, self.when, 4)
        lines, wants = self.run_fill(ready=3, cap=3)  # the e2e36 shape: "3 of at most 3 ready (+3 already runnable)"
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("Goal creation pass: held, ", lines[0])  # old code: "took N row(s)"
        self.assertIn("3 goal(s) are already runnable or waiting for the panel, at the cap of 3", lines[0])
        self.assertNotIn("took", lines[0])
        wants.assert_not_called()

    def test_an_unreadable_pull_request_list_and_a_failed_plan_are_named(self):
        fill(self.root, self.when, 2)
        lines, _w = self.run_fill(pr_open=None)  # Q-1864: an open pull request no longer holds planning (tests/test_n19_plan_while_pr_open.py)
        self.assertIn("the pull requests could not be read", lines[0])
        lines, _w = self.run_fill(plan_misses=2)
        self.assertIn("a plan failed lately", lines[0])

    def test_no_plannable_goal_is_named(self):
        fill(self.root, self.when, 2)
        lines, _w = self.run_fill(ready=0, cap=3)  # `_wants_extra_plan` is None in run_fill
        self.assertIn("no goal can be planned now", lines[0])

    def test_rows_are_taken_when_a_plan_can_follow(self):
        fill(self.root, self.when, 2)
        lines = []
        st = mock.Mock(plan_misses=0)
        st.note_once = lambda c, key, line: lines.append(line)
        with mock.patch.object(goalloop, "lane", return_value="plan"), mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[]), \
                mock.patch.object(goalloop, "_ready_total", return_value=0), mock.patch.object(goalloop, "_pr_open", return_value=False), \
                mock.patch.object(goalloop, "_wants_extra_plan", return_value={"id": "G-2"}), mock.patch.object(goalloop, "_plan_once", return_value="made"):
            goalloop._fill_ready(self.qc(T0), "G-1", st, "made")
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^Goal creation pass: took \d+ row\(s\), \d+ waiting\.$")

    def test_the_held_line_is_fixed_and_counts_all_rows(self):
        self.assertEqual(rowpass.held_line(["A"], ["B", "C"], "a  pull request\nis open"),
                         "Goal creation pass: held, 3 row(s) wait, no goal is planned now: a pull request is open.")
