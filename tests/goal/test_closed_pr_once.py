"""G-0295: a close without a merge is recorded once, also when its state change fails and a later pass retries it."""

import types
import unittest
from unittest import mock

from tests.goal.goalsupport import GoalCase
from umwayi import goalci, goallog, goalpacket as gp, goalpr
from umwayi import goalstate as gs

TASK = "T-01"
PR = 7


class ClosedPrOnceTests(GoalCase):
    def test_a_failed_state_change_is_retried_with_one_event(self):
        goal = self.approved()
        branch = gp.branch_name(goal, TASK)
        self.move(goal, TASK, "running", "start")
        self.move(goal, TASK, "in review", "checked", branch=branch, tip="b" * 40)
        ctx = types.SimpleNamespace(root=self.root, when=self.when, now=self.clock())
        mine = [(goal, TASK, PR, branch)]
        said = []

        def closes():
            events = goalci._events(ctx, goal, TASK)
            return [e["data"] for e in events if e["kind"] == goallog.PR_CLOSED_KIND]

        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            with mock.patch.object(gs, "change_state", side_effect=gs.GoalError("no")) as failing:
                left = goalci.note_closed_without_merge(ctx, said.append, "o/r", mine, set())
            failing.assert_called_once()
            self.assertEqual(left, mine)
            self.assertEqual(self.state(goal, TASK), "in review")
            self.assertEqual(said, [])

            left = goalci.note_closed_without_merge(ctx, said.append, "o/r", mine, set())

        self.assertEqual(left, [])
        self.assertEqual(closes(), [{"pr": PR}])
        task = gs.read_task(self.root, goal, TASK)
        self.assertEqual((task["state"], task["reason"]), ("needs owner", "pr_closed"))
        self.assertEqual(said, [f"Loop: pull request #{PR} was closed without being merged. Goal {goal} task {TASK} "
                                "needs you (reason pr_closed)."])


if __name__ == "__main__":
    unittest.main()
