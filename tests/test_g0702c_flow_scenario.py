"""G-0702c (E36-11, Q-1402): the owner flow on a planted project that is not umwayi, from the main goal to the module move.

e2e36 never saw the flow: every goal had one task, no goal combined, no two unrelated goals built at once. The planted package
(`pkg/a.py`, `pkg/b.py`, `pkg/c.py`, see tests/test_g0694f_owner_flow.py) is grown into two leaves: goal 1 has three tasks
(a combined goal, one pull request), goal 2 has one task on other files. Each step is asserted with the real function and its fixed line:

  1. the grown tree and the drawn rows make two goals (`Main goal` grow pass, `treedraw`, `goal next`)
  2. three build lanes pick: two tasks of goal 1 and the task of goal 2, so two unrelated goals build at once (`Parallel:` line)
  3. goal 1's three tasks build, merge in order and publish as ONE pull request (the combine gate and `goalcombine.publish`)
  4. the tasks merge: the tree sync marks both leaves done and says so (`Loop: tree sync: 2 leaf(s) done, 0 sent back for vetting.`)
  5. the same run with goal 2 halted (its task stopped, unanswered): the sync sends its leaf back, the grow pass vets it again and
     says so, and the module is not stuck at "the goal tree still has open leaves" (E36-03, E36-14). On the old code the first missing
     step is the sync: `0 sent back` and the leaf stays queued for ever.

Helpers are the made up ones of the flow test; no network, no real helper CLI."""
import datetime
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import maingoal
from tests import test_g0694f_owner_flow as flow
from tests.goal import runsupport as rs
from umwayi import goalcombine, goalloop, goaltree, treesync
from umwayi import goalstate as gs


class Scenario(flow.FlowCase):
    goals_made = flow.BuildSteps.goals_made
    approved = flow.BuildSteps.approved
    build_goal_one = flow.BuildSteps.build_goal_one

    def merged(self, goal, tasks):
        for task in tasks:
            for state, reason, kw in (("running", "start", {}),
                                      ("in review", "checked", {"branch": f"umwayi/{goal.lower()}-{task.lower()}", "tip": "b" * 40, "spent_uu": 5}),
                                      ("merged", "observed", {"commit": "b" * 40})):
                self.move(goal, task, state, reason, **kw)

    def move(self, goal, task, state, reason, **kw):
        gs.change_state(self.root, goal, task, state, reason, when=self.when, now=self.clock(), **kw)

    def sync_lines(self):
        said = []
        goalloop._tree_sync(SimpleNamespace(root=self.root, when=flow.WHEN), SimpleNamespace(note=lambda ctx, line: said.append(line),
                                                                        note_once=lambda ctx, key, line: said.append(line)))  # G-0708: _tree_sync says the leaf send back once (G-0705f)
        return said

    def test_1_two_unrelated_goals_build_at_once_beside_a_goal_of_three_tasks(self):
        g1, g2 = self.goals_made()
        self.approved(g1)
        self.approved(g2, 100)
        self.route({})  # the loop context needs a child double; no helper starts in this test
        st = goalloop._State()
        picks = []
        for _lane in range(3):  # three build lanes, one pick each; a lane that got a task starts it
            picked = goalloop._guarded_pick(flow.ProofCase.ctx(self), st, None, ())
            picks.append(picked)
            self.assertIsNotNone(picked, picks)
            self.move(picked[0], picked[1], "running", "start")
        self.assertEqual(sorted(picks), [(g1, "T-01"), (g1, "T-02"), (g2, "T-01")])  # T-03 shares pkg/a.py with T-01 and waits
        self.assertEqual(len({g for g, _t in picks}), 2)  # two goals with no shared file at once
        self.assertTrue(any(line.startswith("Parallel: goal") and "no shared file" in line for line in st.parallel.values()), st.parallel)

    def test_2_the_three_tasks_make_one_pull_request_and_the_merges_mark_both_leaves_done(self):
        g1, g2 = self.build_goal_one()
        self.assertTrue(goalcombine.is_combined(gs.read_goal(self.root, g1)))
        word, calls = flow.BuildSteps.combine(self, g1)
        self.assertEqual((word[0], calls), ("ok", ["T-01", "T-02", "T-03"]))
        self.assertEqual(goalcombine.ready_to_combine(self.root, g1), (True, ["T-01", "T-02", "T-03"]))  # one pull request for the goal
        self.approved(g2, 100)
        self.merged(g2, ["T-01"])
        for task in ("T-01", "T-02", "T-03"):  # the pull request of goal 1 is merged
            self.move(g1, task, "merged", "observed", commit="b" * 40)
        self.assertEqual(self.sync_lines()[0], "Loop: tree sync: 2 leaf(s) done, 0 sent back for vetting.")
        self.assertTrue(all(n["state"] == "done" for n in goaltree.leaves(goaltree.read(self.root))))

    def test_3_a_halted_goal_does_not_hold_the_module(self):
        g1, g2 = self.build_goal_one()
        self.approved(g2, 100)
        for task in ("T-01", "T-02", "T-03"):
            self.move(g1, task, "merged", "observed", commit="b" * 40)
        self.move(g2, "T-01", "stopped", "unanswered")  # goal 2 halted: nobody answers in shadow mode
        lines = self.sync_lines()
        self.assertEqual(lines[0], "Loop: tree sync: 1 leaf(s) done, 1 sent back for vetting.")  # old code: 1 done, 0 sent back, leaf 1.2 stays queued
        self.assertTrue(any(line.startswith("Loop: leaf 1.2 is back") for line in lines), lines)
        said = []

        def grow(base, *a, **k):  # what the real pass does for a kept leaf
            goaltree.write(base, goaltree.set_state(goaltree.read(base), "1.2", "vetted"))
            return {"stopped": "", "line": "ok"}
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=SimpleNamespace(judges=["j1", "j2"])), mock.patch.object(maingoal, "grow", grow):
            result = maingoal.grow_due(self.root, when=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"), out=said.append, make_tree=True)  # the logbook never takes a date before its last entry, so the real day
        self.assertTrue(result["ran"], said)  # old code: "the goal tree still has open leaves"
        self.assertIn("Main goal: leaf 1.2 vetted again (count 1 of 3), now vetted.", said)


if __name__ == "__main__":
    unittest.main()
