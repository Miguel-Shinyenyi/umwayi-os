"""Q-1864 (owner decision 2026-12-29): goal creation PLANNING goes on while a pull request is open; building and publishing still wait.

Flow place: modules -> goals, goal creation (the plan lane). A plan writes no pull request and waits for the panel's vote, so an open pull
request need not hold it. The one pull request rule stays at publish. A merge queue and Zuul test ahead and serialize only the merge."""
import types
import unittest
from unittest import mock

from tests.test_g0681c_gaps import Base, T0
from tests.test_g0556_gap_waits import fill
from tests.test_one_pull_request_at_a_time import PublishTests, listed
from umwayi import goalloop, goalpr, goalpush

LINE = "Goal creation: planning goes on while pull request #{n} is open (planning writes no pull request)."


class PlanWhilePrOpen(Base):
    def run_fill(self, ready=0, cap=3, numbers=(7,), plans=2, lines=None):
        lines = [] if lines is None else lines
        st = mock.Mock(plan_misses=0)
        seen = set()
        st.note_once = lambda c, key, line: None if key in seen or seen.add(key) else lines.append(line)
        ctx = self.qc(T0)
        made = mock.Mock(return_value="made")
        with mock.patch.object(goalloop, "lane", return_value="plan"), mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[]), \
                mock.patch.object(goalloop, "_ready_total", return_value=ready), mock.patch.object(goalloop, "_fill_cap", return_value=cap), \
                mock.patch.object(goalloop, "_pr_open", return_value=bool(numbers)), mock.patch.object(goalpush, "origin_repo", return_value="o/p"), \
                mock.patch.object(goalpr, "open_numbers", return_value=list(numbers)), \
                mock.patch.object(goalloop, "_wants_extra_plan", side_effect=[{"id": "G-2"}] * plans + [None]), mock.patch.object(goalloop, "_plan_once", made):
            goalloop._fill_ready(ctx, "G-1", st, "made")
        return lines, made, ctx, st

    def test_1_with_an_open_pull_request_the_plan_lane_plans(self):
        fill(self.root, self.when, 2)
        lines, made, _c, _s = self.run_fill()
        self.assertTrue(made.called, lines)
        self.assertNotIn("held", " ".join(lines))

    def test_3_the_cap_of_three_ready_plans_holds(self):
        fill(self.root, self.when, 2)
        lines, made, _c, _s = self.run_fill(ready=3, cap=3)
        made.assert_not_called()
        self.assertIn("at the cap of 3", " ".join(lines))

    def test_4_the_line_is_said_once_per_pull_request(self):
        fill(self.root, self.when, 2)
        st = mock.Mock(plan_misses=0)
        seen, lines = set(), []

        def once(c, key, line):
            if key not in seen:
                seen.add(key)
                lines.append(line)
        st.note_once = once
        ctx = self.qc(T0)
        with mock.patch.object(goalloop, "_pr_open", return_value=True), mock.patch.object(goalpush, "origin_repo", return_value="o/p"), \
                mock.patch.object(goalloop, "_ready_total", return_value=0), mock.patch.object(goalloop, "_fill_cap", return_value=3), \
                mock.patch.object(goalloop, "_wants_extra_plan", return_value={"id": "G-2"}):
            for numbers in ([7], [7], [7, 8]):
                with mock.patch.object(goalpr, "open_numbers", return_value=numbers):
                    self.assertIsNone(goalloop._fill_hold(ctx, "G-1", st, "made"))
        said = [x for x in lines if x.startswith("Goal creation: planning goes on")]
        self.assertEqual(said, [LINE.format(n=7), LINE.format(n=8)])

    def test_unreadable_pull_requests_still_hold(self):
        st = types.SimpleNamespace(plan_misses=0)
        with mock.patch.object(goalloop, "_pr_open", return_value=None):
            self.assertIn("could not be read", goalloop._fill_hold(self.qc(T0), "G-1", st, "made"))


class PublishStillWaits(PublishTests):
    def test_2_a_task_is_not_published_while_a_pull_request_is_open(self):
        self.open_now = listed((9, "umwayi/g-0001-t-01"))
        code, out, err = self.publish_now()
        self.assertNotEqual(code, 0)
        self.assertIn("Nothing was pushed", err)
        self.assertEqual(self.kinds(), [["pr", "list"]], "no pull request was opened")


if __name__ == "__main__":
    unittest.main()
