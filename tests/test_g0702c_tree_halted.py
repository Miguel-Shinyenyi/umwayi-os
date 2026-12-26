"""G-0702c (E36-03, E36-14): halted goals end their leaf, so the tree can grow and a sent back leaf says what the grow pass did.

e2e36: module "Shadow mode" had 35 goals and none finished. Six goals were `stopped (unanswered)`, others `failed (budget)` or
`failed (outcome)` with their fix tries used. The tree sync only sent back a leaf whose task was `failed` with two failed fix tries, so
the stopped leaves stayed `queued` for ever and `grow_due` said "the goal tree still has open leaves" for the rest of the run. The
line "tree sync: 0 leaf(s) done, 1 sent back" repeated each pass for a leaf that was back already, and no line said that the leaf was
vetted again.

Flow place: modules -> goals. The grow pass makes the next module only when every leaf is terminal (done, or closed as stuck)."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import maingoal
from tests.test_g0694f_owner_flow import FlowCase, WHEN
from tests.test_muse_try_07_connect import make_goal_files
from umwayi import goalstate as gs
from umwayi import goaltree, taskqueue, treedraw, treesync


class HaltedCase(FlowCase):
    def drawn_rows(self):
        self.grown()
        drawn = treedraw.run(self.root, now=WHEN)
        self.assertEqual(sorted(r["id"] for r in drawn["rows"]), ["1.1", "1.2"])
        return {treesync.node_of_row(r): r for r in taskqueue.list_rows(self.root) if r.kind == "task"}

    def due(self, **kw):
        said = []
        pair = SimpleNamespace(judges=["j1", "j2"])
        grow = mock.Mock(return_value={"stopped": "", "line": "ok"})
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=pair), mock.patch.object(maingoal, "grow", grow):
            result = maingoal.grow_due(self.root, when="2026-12-26", out=said.append, **kw)
        return result, said, grow


class HaltedGoalsEndTheirLeaf(HaltedCase):
    def test_a_stopped_task_sends_its_leaf_back_and_grow_due_then_runs(self):
        rows = self.drawn_rows()
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "stopped", "unanswered")
        make_goal_files(self.root, "G-0002", rows["1.2"].id, "Do the second part", "failed", "budget", fix_fails=3)
        before, said, _grow = self.due(make_tree=True)
        self.assertEqual(before["word"], "open_leaves")  # the sync has not run yet: the leaves are still queued
        found = treesync.run(self.root)
        self.assertEqual(sorted(a["node"] for a in found["applied"] if a["word"] == "back"), ["1.1", "1.2"], found)
        states = {n["id"]: (n["state"], n.get("reason")) for n in goaltree.leaves(goaltree.read(self.root))}
        self.assertEqual(states, {"1.1": ("back", "unanswered"), "1.2": ("back", "budget")})
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(result["ran"], said)  # old code: "the goal tree still has open leaves"
        grow.assert_called_once()
        self.assertTrue(any("leaf 1.1 vetted again" not in s and "sent back; the grow pass vets it again" in s for s in said), said)

    def test_a_stopped_goal_sends_its_unmerged_leaf_back(self):
        rows = self.drawn_rows()
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "queued", "plan")
        gs.stop_goal(self.root, "G-0001", "budget", when=WHEN, now=1_700_000_100)
        make_goal_files(self.root, "G-0002", rows["1.2"].id, "Do the second part", "merged", "observed")
        found = treesync.run(self.root)
        by = {a["node"]: a["word"] for a in found["applied"]}
        self.assertEqual(by, {"1.1": "back", "1.2": "done"}, found)

    def test_a_sent_back_leaf_is_counted_once_not_every_pass(self):
        rows = self.drawn_rows()
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "stopped", "unanswered")
        self.assertEqual(len(treesync.run(self.root)["applied"]), 1)
        self.assertEqual(treesync.run(self.root)["applied"], [])  # old code: the same leaf "sent back" again

    def test_the_loop_line_names_a_leaf_only_when_it_changed(self):
        from umwayi import goalloop
        rows = self.drawn_rows()
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "stopped", "unanswered")
        noted = []
        st = goalloop._State()  # G-0705f: the leaf line goes through `note_once`, so the real loop state is used
        ctx = SimpleNamespace(root=self.root, when=WHEN, say=noted.append)
        goalloop._tree_sync(ctx, st)
        st.begin()
        goalloop._tree_sync(ctx, st)
        self.assertEqual([n for n in noted if "1 sent back" in n], ["Loop: tree sync: 0 leaf(s) done, 1 sent back for vetting."], noted)  # old code: twice
        self.assertEqual([n for n in noted if "is back" in n],
                         ["Loop: leaf 1.1 is back: its goal is halted. The grow pass vets it again, then it is planned as a new goal."])


class VettedAgainLine(HaltedCase):
    def test_the_pass_says_each_leaf_it_vetted_again_with_its_count(self):
        rows = self.drawn_rows()
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "stopped", "unanswered")
        make_goal_files(self.root, "G-0002", rows["1.2"].id, "Do the second part", "merged", "observed")
        treesync.run(self.root)

        def grow(base, *a, **k):  # what the real pass does for a kept leaf
            tree = goaltree.set_state(goaltree.read(base), "1.1", "vetted")
            goaltree.write(base, tree)
            return {"stopped": "", "line": "ok"}
        said = []
        pair = SimpleNamespace(judges=["j1", "j2"])
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=pair), mock.patch.object(maingoal, "grow", grow):
            maingoal.grow_due(self.root, when="2026-12-26", out=said.append, make_tree=True)
        self.assertIn("Main goal: leaf 1.1 vetted again (count 1 of 3), now vetted.", said)
        counts = json.loads((self.root / maingoal.BACK_FILE).read_text(encoding="utf-8"))
        self.assertEqual(counts, {"1.1": 1})


if __name__ == "__main__":
    unittest.main()
