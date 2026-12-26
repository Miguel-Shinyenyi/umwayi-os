"""G-0705g (E37-04, E36-14): a stopped or failed leaf has an exit while other leaves are still building.

e2e37 line 115: `Owner list (4): G-M0071 T-01 (stopped unanswered), G-M0096, G-M0107, G-M0108` in shadow mode, where no user reads the
list. Cause, found by running the pieces on a planted tree: (1) `maingoal.grow_due` ran the grow pass (the only place a back leaf is
refined, G-0703c) only when EVERY open leaf was `back`; one queued or building leaf (35 goals in e2e37) kept it at
`the goal tree still has open leaves`, so the refine never started; (2) `goal.shadow_failed` knew only `failed`, so a stopped task stayed
on the owner list; (3) a goal with no tree leaf (a gap row goal) had no exit at all; (4) E36-14: a back leaf the refine cannot change was
vetted again as it was, never split.

Flow place: modules -> goals (the grow pass, goal creation). The fix makes the exit automatic: a back leaf is refined or split by a
back pass beside the running goals; a goal with no leaf gets one replan queue row; the owner list names neither.
Real functions on a planted root; only the helpers are made up."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import maingoal
from tests.test_g0694f_owner_flow import FlowCase, GAPS, WHEN
from tests.test_g0703c_refine_stopped import RefinePanel, REFINED, StoppedCase
from tests.test_muse_try_07_connect import make_goal_files
from umwayi import goal as gl
from umwayi import goalgrow, goalloop, goaltree, taskqueue, treedraw, treesync
from umwayi import goalstate as gs

SPLIT_REPLY = ("child|Base first half|Do the first half of the base work.|pkg/a.py|no|python3 -m unittest tests.test_a passes\n"
               "child|Base second half|Do the second half of the base work.|pkg/a.py|no|python3 -m unittest tests.test_a passes\n")


class SplitPanel(RefinePanel):
    """The refine panel plus the split role (the reply lines of `goalsplit.split_prompt`)."""
    def __init__(self, split=SPLIT_REPLY, **kw):
        super().__init__(**kw)
        self.split, self.split_calls = split, 0

    def __call__(self, role, prompt):
        if role == "split":
            self.calls.append(role)
            self.split_calls += 1
            return "thinking.\n" + self.split
        return super().__call__(role, prompt)


class Beside(StoppedCase):
    """1.1 is back (its goal stopped) and 1.2 is still queued: the e2e37 shape (one leaf back, others in flight)."""
    def back_beside_queued(self, reason="unanswered"):
        rows = self.stop_first_leaf(reason)
        tree = goaltree.read(self.root)
        for state in ("back", "vetted", "queued"):  # 1.2 was merged by `stop_first_leaf`; put it in flight again
            tree = goaltree.set_state(tree, "1.2", state)
        goaltree.write(self.root, tree)
        return rows

    def due(self, **kw):
        said = []
        pair = SimpleNamespace(judges=["j1", "j2"])
        grow = mock.Mock(return_value={"stopped": "", "line": "ok"})
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=pair), mock.patch.object(maingoal, "grow", grow):
            result = maingoal.grow_due(self.root, when="2026-12-27", out=said.append, **kw)
        return result, said, grow


class BackPassBesideBuildingLeaves(Beside):
    def test_a_back_leaf_is_passed_while_another_leaf_is_queued(self):
        self.back_beside_queued()
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(result["ran"], said)  # old code: word open_leaves, nothing ran
        grow.assert_called_once()
        self.assertTrue(grow.call_args.kwargs.get("back_only"), grow.call_args)
        self.assertTrue(any("1 back leaf(s) go through goal creation now" in s and "1 other leaf(s)" in s for s in said), said)

    def test_outside_shadow_mode_the_owner_decides_so_the_wait_stays(self):
        self.back_beside_queued()
        result, said, grow = self.due()
        self.assertEqual(result["word"], "open_leaves")
        grow.assert_not_called()

    def test_the_back_pass_is_not_held_by_the_day_bound_of_whole_passes(self):
        self.back_beside_queued()
        state = goalgrow.load_state(self.root)
        state.update(day="2026-12-27", asked_today=goalgrow.DEFAULT_MAX_PER_DAY)
        goalgrow._save_state(self.root, state)
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(result["ran"], said)

    def test_a_leaf_vetted_three_times_is_closed_stuck_and_the_queued_leaf_still_blocks_a_whole_pass(self):
        self.back_beside_queued()
        (self.root / maingoal.BACK_FILE).write_text(json.dumps({"1.1": maingoal.BACK_REVETS}), encoding="utf-8")
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(any("closed as stuck" in s for s in said), said)
        self.assertEqual(result["word"], "open_leaves")  # 1.2 is still queued: no whole pass
        grow.assert_not_called()
        self.assertTrue([r for r in taskqueue.open_tasks(self.root) if r.title.startswith("Stuck leaf 1.1")])


class RealBackPass(Beside):
    def test_the_back_leaf_is_refined_and_voted_and_the_queued_leaf_is_untouched(self):
        self.back_beside_queued()
        panel = RefinePanel()
        keys = goalgrow.load_state(self.root)["asked_keys"]
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["stopped"], "", found)
        self.assertEqual(found["refined"], {"1.1": "refined"})
        tree = goaltree.read(self.root)
        self.assertEqual({n["id"]: n["state"] for n in tree["nodes"] if n["id"] != "1"}, {"1.1": "vetted", "1.2": "queued"})
        self.assertEqual(panel.judge_calls.count("1.1"), 2)
        self.assertEqual([r for r in panel.calls if r in ("there", "gaps", "proven")], [], panel.calls)  # no whole pass stage
        self.assertEqual(goalgrow.load_state(self.root)["asked_keys"], keys)  # the ask key of a whole pass is not set

    def test_a_back_pass_leaves_the_checkpoint_of_a_whole_pass_alone(self):
        self.back_beside_queued()
        state = goalgrow.load_state(self.root)
        state["checkpoint"] = {"key": "x" * 8, "stage": "gaps", "gaps_areas": [], "proven": {}, "voted": []}
        goalgrow._save_state(self.root, state)
        goalgrow.grow(self.root, RefinePanel(), "2026-12-27", back_only=True)
        self.assertEqual(goalgrow.load_state(self.root)["checkpoint"].get("stage"), "gaps")

    def test_a_refine_that_changes_nothing_splits_the_leaf_into_two_goals(self):
        self.back_beside_queued("owner")
        panel = SplitPanel(refine="no idea")
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "split"}, found)  # old code: "same", the same text was voted on again
        self.assertEqual(panel.split_calls, 1)
        tree = goaltree.read(self.root)
        kids = [n for n in tree["nodes"] if n["parent"] == "1.1"]
        self.assertEqual(len(kids), 2, tree)
        self.assertEqual({n["state"] for n in kids}, {"vetted"}, found)  # both children passed the vet and the two judges
        self.assertIn("split 1 back leaf(s) into goals (1.1)", found["line"])
        drawn = treedraw.run(self.root, now=WHEN)
        self.assertEqual([r["id"] for r in drawn["rows"]], ["1.1.1"], drawn)  # the first child is a new goal now
        self.assertEqual(drawn["held"], {"1.1.2": "depends"})  # the second claims the same file, so it follows the first (chained by the pass)

    def test_a_split_that_gives_one_child_is_no_split(self):
        self.back_beside_queued("owner")
        panel = SplitPanel(refine="no idea", split=SPLIT_REPLY.splitlines()[0] + "\n")
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "same"})
        self.assertEqual([n["id"] for n in goaltree.read(self.root)["nodes"] if n["parent"] == "1.1"], [])

    def test_judges_that_refuse_the_children_drop_them(self):
        self.back_beside_queued("owner")
        panel = SplitPanel(refine="no idea", rejects=["1.1.1", "1.1.2"])
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["vote"]["kept"], [])
        self.assertEqual(sorted(found["vote"]["dropped"]), ["1.1.1", "1.1.2"])


class OwnerListInShadowMode(FlowCase):
    def stopped_goal(self, goal="G-0001", row="Q-0001", reason="unanswered"):
        make_goal_files(self.root, goal, row, "Do the first part", "stopped", reason)

    def shadow(self):
        """Shadow mode on for the root (the main goal of the grown tree stays: the tree module is Alpha)."""
        patch = mock.patch("umwayi.panelbackup.shadow_on", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def ctx_lines(self):
        ctx = SimpleNamespace(root=self.root, now=1_700_000_100, when=WHEN)
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=True):
            return goalloop.waiting_for_owner(ctx), goalloop.handled_lines(ctx)

    def test_a_stopped_task_is_the_panels_in_shadow_mode(self):
        self.shadow()
        self.stopped_goal()
        owner, handled = self.ctx_lines()
        self.assertEqual([l for l in owner if "stopped" in l], [], owner)  # old code: `goal G-0001 task T-01 is stopped (unanswered)`
        self.assertTrue(any("G-0001 task T-01 (stopped unanswered): the panel holds it (shadow mode, no user)" in l for l in handled), handled)

    def test_outside_shadow_mode_it_stays_on_the_owner_list(self):
        self.stopped_goal()
        self.assertIsNone(gl.shadow_failed(self.root, "G-0001", "T-01", "stopped", "unanswered"))

    def test_the_kill_switch_stop_stays_the_owners(self):
        self.shadow()
        self.stopped_goal(reason="kill")
        self.assertIsNone(gl.shadow_failed(self.root, "G-0001", "T-01", "stopped", "kill"))

    def test_a_goal_with_a_leaf_is_held_by_its_leaf(self):
        self.grown()
        self.shadow()
        treedraw.run(self.root, now=WHEN)
        row = [r for r in taskqueue.list_rows(self.root) if treesync.node_of_row(r) == "1.1"][0]
        self.stopped_goal("G-0001", row.id)
        self.assertEqual(treesync.leaf_of_goal(self.root, "G-0001"), "1.1")
        self.assertIn("leaf 1.1 goes back to goal creation", gl.shadow_failed(self.root, "G-0001", "T-01", "stopped", "unanswered"))

    def test_four_stopped_goals_with_no_leaf_get_one_replan_row_each_and_leave_the_owner_list(self):
        self.grown()
        self.shadow()
        goals = ["G-0001", "G-0002", "G-0003", "G-0004"]
        for n, goal in enumerate(goals, 1):
            make_goal_files(self.root, goal, "Q-9%03d" % n, "Do part number %d of the work" % n, "stopped", "unanswered")  # rows that name no leaf
        said = []
        with mock.patch("umwayi.gapfeed.say", said.append):
            found = treesync.run(self.root)
            again = treesync.run(self.root)  # idempotent: no second row
        self.assertEqual(len(found["replanned"]), 4, found)
        self.assertEqual(again["replanned"], [])
        self.assertEqual(len(said), 4)
        self.assertIn("goal G-0001 task T-01 stopped (unanswered) and its goal has no leaf", said[0])
        rows = [r for r in taskqueue.open_tasks(self.root) if r.title.startswith("Replan stopped goal")]
        self.assertEqual(len(rows), 4)
        owner, handled = self.ctx_lines()
        self.assertEqual([l for l in owner if "stopped" in l], [], owner)  # the owner list shows none of the four
        self.assertEqual(len([l for l in handled if "replan row" in l]), 4, handled)

    def test_a_closed_replan_row_is_not_filed_again(self):
        self.grown()
        self.shadow()
        make_goal_files(self.root, "G-0001", "Q-9001", "Do the other part of the work", "stopped", "unanswered")
        row = treesync.file_replan_rows(self.root, WHEN)[0]
        taskqueue.close(self.root, row, WHEN, reason="done")
        self.assertEqual(treesync.file_replan_rows(self.root, WHEN), [])


if __name__ == "__main__":
    unittest.main()


class OneLeafOnce(FlowCase):
    def test_a_stopped_goal_and_its_stopped_task_send_one_leaf_back_once(self):
        """DF report: `applied` held the leaf twice (two goals of one leaf, different stop words), so the log said `2 sent back`."""
        self.grown()
        treedraw.run(self.root, now=WHEN)
        row = [r for r in taskqueue.list_rows(self.root) if treesync.node_of_row(r) == "1.1"][0]
        make_goal_files(self.root, "G-0001", row.id, "Do the first part", "stopped", "unanswered")
        make_goal_files(self.root, "G-0002", row.id, "Do the first part again", "stopped", "owner")
        found = treesync.run(self.root)
        self.assertEqual([(a["node"], a["word"]) for a in found["applied"]], [("1.1", "back")], found)
