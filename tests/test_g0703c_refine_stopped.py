"""G-0703c: a stopped goal is refined through the goal creation loop, and the judges decide.

Owner decision 2026-12-26: "a stopped goal can be refined into something acceptable in the project through the goal creation loop as long as
the judges agree". Before: the leaf of a stopped goal went back and the grow pass vetted the SAME text again; the stop reason was never used.
Now: the guide is asked once for a refined leaf that knows the stop reason, the refined text goes through the same vet and the two judge vote,
and it is vetted only when both judges accept. The stopped goal itself stays stopped (the owner's stop is never undone); the refined leaf is a
new queue row and so a new goal. When the judges do not agree the leaf is dropped, and after BACK_REVETS passes it is closed stuck with a queue row.

Flow place: modules -> goals (the grow pass, goal creation)."""
import json
import unittest
from unittest import mock

from deploy import maingoal
from tests.test_g0694f_owner_flow import FlowCase, GAPS, WHEN
from tests.test_muse_try_07_connect import make_goal_files
from tests.test_muse_try_07_grow import FakePanel
from umwayi import goalgrow, goalrefine, goaltree, taskqueue, treedraw, treesync
from umwayi import goalstate as gs

REFINED = "Title: Do the first part in a smaller step\nAim: Change only the first function of the base module.\n"


class RefinePanel(FakePanel):
    """The made up panel plus the refine role. `refine` is the reply text; `rejects` names nodes the judges reject."""
    def __init__(self, refine=REFINED, rejects=(), **kw):
        super().__init__(gaps_lines=GAPS, **kw)
        self.refine, self.rejects, self.prompts = refine, set(rejects), []

    def __call__(self, role, prompt):
        if role == "refine":
            self.calls.append(role)
            self.prompts.append(prompt)
            return self.refine
        if role == "judge":
            self.judge = {n: "reject" for n in self.rejects}
        return super().__call__(role, prompt)


class StoppedCase(FlowCase):
    def stop_first_leaf(self, reason="owner"):
        """Grown tree of two leaves, both drawn into goals; the goal of 1.1 is stopped by `reason`, the goal of 1.2 merged."""
        self.grown()
        drawn = treedraw.run(self.root, now=WHEN)
        rows = {treesync.node_of_row(r): r for r in taskqueue.list_rows(self.root) if r.kind == "task"}
        self.assertEqual(sorted(r["id"] for r in drawn["rows"]), ["1.1", "1.2"])
        make_goal_files(self.root, "G-0001", rows["1.1"].id, "Do the first part", "queued", "plan")
        gs.stop_goal(self.root, "G-0001", reason, when=WHEN, now=1_700_000_100)
        make_goal_files(self.root, "G-0002", rows["1.2"].id, "Do the second part", "merged", "observed")
        found = treesync.run(self.root)
        self.assertEqual({a["node"]: a["word"] for a in found["applied"]}, {"1.1": "back", "1.2": "done"}, found)
        return rows

    def pass_(self, panel):
        return goalgrow.grow(self.root, panel, "2026-12-26")

    def leaf(self, node_id):
        return goaltree.node(goaltree.read(self.root), node_id)


class RefinedBeforeVote(StoppedCase):
    def test_the_stopped_leaf_is_refined_with_its_reason_and_the_judges_keep_it(self):
        self.stop_first_leaf("owner")
        old = self.leaf("1.1")
        self.assertEqual((old["state"], old["reason"]), ("back", "owner"))
        panel = RefinePanel()
        found = self.pass_(panel)
        self.assertEqual(panel.calls.count("refine"), 1, panel.calls)  # old code: no refine ask, the same text was voted on
        self.assertIn("The goal stopped because: owner", panel.prompts[0])
        self.assertEqual(found["refined"], {"1.1": "refined"}, found)
        new = self.leaf("1.1")
        self.assertEqual(new["title"], "Do the first part in a smaller step")  # old code: the old title stayed
        self.assertEqual(new["state"], "vetted", found)
        self.assertEqual(panel.judge_calls.count("1.1"), 2)  # two judges voted on the refined text
        self.assertIn("refined 1 leaf(s) of stopped goals (1.1); judges kept 1.1", found["line"])

    def test_the_owners_stop_is_never_undone_and_the_refined_leaf_is_a_new_goal(self):
        rows = self.stop_first_leaf("owner")
        taskqueue.close(self.root, rows["1.1"].id, WHEN, reason="leaf_sent_back")  # what `maingoal._back_gate` does before the pass
        self.pass_(RefinePanel())
        self.assertEqual(gs.read_goal(self.root, "G-0001")["stopped"], "owner")  # the stop stays
        again = treedraw.run(self.root, now=WHEN)
        self.assertIn("1.1", [r["id"] for r in again["rows"]], again)  # the refined leaf is drawn as a NEW queue row
        fresh = [r for r in taskqueue.list_rows(self.root) if r.kind == "task" and r.status == "open" and "smaller step" in r.recommendation + r.title]
        self.assertEqual(len(fresh), 1, taskqueue.list_rows(self.root))
        self.assertNotEqual(fresh[0].id, rows["1.1"].id)
        self.assertEqual(gs.read_goal(self.root, "G-0001")["stopped"], "owner")

    def test_judges_that_do_not_agree_drop_the_refined_leaf_and_it_is_not_vetted(self):
        self.stop_first_leaf("budget")
        panel = RefinePanel(rejects=["1.1"])
        found = self.pass_(panel)
        self.assertEqual(found["refined"], {"1.1": "refined"})
        self.assertNotIn("1.1", found["vetted"])
        self.assertIsNone(self.leaf("1.1"))  # dropped from the tree as any rejected leaf

    def test_an_unreadable_refine_reply_leaves_the_text_to_the_vote_as_before(self):
        self.stop_first_leaf("owner")
        found = self.pass_(RefinePanel(refine="no idea"))
        self.assertEqual(found["refined"], {"1.1": "same"})
        self.assertEqual(self.leaf("1.1")["title"], "Base work")

    def test_a_conflict_leaf_is_not_refined(self):
        self.assertFalse(goalrefine.wants_refine({"state": "back", "reason": "conflict"}))
        self.assertTrue(goalrefine.wants_refine({"state": "back", "reason": "unanswered"}))
        self.assertFalse(goalrefine.wants_refine({"state": "vetted", "reason": "owner"}))


class AfterThreeRevets(StoppedCase):
    def test_the_leaf_is_closed_stuck_with_a_queue_row_when_the_judges_never_agree(self):
        self.stop_first_leaf("owner")
        (self.root / maingoal.BACK_FILE).write_text(json.dumps({"1.1": maingoal.BACK_REVETS}), encoding="utf-8")
        said = []
        from types import SimpleNamespace
        pair = SimpleNamespace(judges=["j1", "j2"])
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=pair), mock.patch.object(maingoal, "grow", mock.Mock()):
            maingoal.grow_due(self.root, when="2026-12-26", out=said.append, make_tree=True)
        self.assertTrue(any("closed as stuck" in s for s in said), said)
        self.assertTrue([r for r in taskqueue.open_tasks(self.root) if r.title.startswith("Stuck leaf 1.1")])


if __name__ == "__main__":
    unittest.main()
