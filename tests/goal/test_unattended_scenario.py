"""G-M0213 T-01: one unattended scenario of the goal loop (shadow mode).

One queue row is seeded in queue.md and the goal's queue holds exactly one task. The loop then runs with the fakes of
test_goal_loop and with standard input and output not a terminal: it runs the task, publishes the pull request on the
fake GitHub, the merge arrives while the loop waits, the loop observes it and ends with the pull request merged in the
fake GitHub and the task merged in the goal records, its merge written in the logbook.
"""

import os
import unittest
from unittest import mock

from tests.goal import test_goal_loop as tl
from umwayi import goalstate as gs, logbook, taskqueue


class UnattendedCase(tl.LoopCase):
    def setUp(self):
        super().setUp()
        # the driver's slice sets UMWAYI_* words (UMWAYI_CLAIM, UMWAYI_LANE, UMWAYI_LOOP_LEFT_S and others); this test
        # runs its own fake world, so the words are taken out. The three defaults of tests/__init__.py stay.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        test_defaults = {"UMWAYI_ORIENT", "UMWAYI_PRIOR_ART", "UMWAYI_RESEARCH"}
        for key in [k for k in os.environ if k.startswith(("UMWAYI_", "FAKE_")) and k not in test_defaults]:
            os.environ.pop(key, None)
        self.prs = {}  # the fake GitHub: pull request number -> open or merged


class ScenarioTests(UnattendedCase):
    def test_a_task_goes_from_the_queue_to_a_merged_pull_request_with_no_terminal(self):
        goal = self.g_ready(1)  # the goal's queue holds exactly one row: task T-01, queued
        row = taskqueue.add(self.root, "task", "Add a thing", "Check it.", self.when)  # exactly one queue row is seeded
        self.assertEqual([r.id for r in taskqueue.open_tasks(self.root)], [row.id])
        self.terminal = False  # the loop starts with standard input and output not a terminal

        def publish(ctx, g, only=None):
            if self.open_prs:  # one pull request at a time, as the real publish
                return {}
            waiting = [(gg, t) for gg in gs.list_goals(self.root) for t in gs.list_tasks(self.root, gg)
                       if gs.read_task(self.root, gg, t)["state"] == "in review"]
            for gg, t in waiting:
                if gg == g and (gg, t) not in self.published and only in (None, t):
                    number = len(self.published) + 1
                    self.published.append((gg, t))
                    self.prs[number] = "open"  # the fake GitHub opens the pull request
                    self.open_prs = [number]
                    self.trace.append(f"publish {t}")
                    return {}
            return {}

        def owner_merges(n):  # the merge of the one open pull request arrives while the loop waits for it
            if n == 1 and self.prs.get(1) == "open":
                self.prs[1] = "merged"  # the fake GitHub shows the pull request as merged
                self.open_prs = []
                self.merge_next.append("T-01")  # the loop's observation records the merge of the task

        self.fake_publish = publish
        self.on_nap = owner_merges
        self.assertEqual(self.loop(goal, passes=10), 0, self.err)
        self.assertEqual(self.prs, {1: "merged"})  # after the loop ends the fake GitHub shows the pull request as merged
        self.assertEqual(self.open_prs, [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")  # the goal records say merged
        entries = logbook.read_checked_chain(self.root)[0]
        merge_lines = [e.added for e in entries if e.source == gs.SOURCE and "to merged" in e.added]
        self.assertTrue(any(f"Goal {goal} task T-01: in review to merged" in line for line in merge_lines), merge_lines)


if __name__ == "__main__":
    unittest.main()
