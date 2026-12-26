"""G-0695a: a leaf sent back (two refusals or a conflict) must not stop a shadow run for ever.

e2e35 stayed on its old module with 35 open leaves. `back` is not `done`, so `grow_due` said "the goal tree still has open leaves" and the
grow pass that vets a back leaf again never started. In shadow mode (`make_tree=True`, the driver's call) the pass now runs when every open
leaf is done or back; a leaf is vetted again at most `maingoal.BACK_REVETS` times, then it is closed as stuck with a queue row. Outside
shadow mode the owner decides, so the wait stays. A leaf that is vetted, queued or building still blocks."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import maingoal
from tests.test_g0694f_owner_flow import FlowCase, WHEN
from umwayi import goalback, goaltree, taskqueue, treedraw


class BackLeafCase(FlowCase):
    def back_one(self):
        """Grown tree of two leaves; 1.1 goes back, 1.2 is merged."""
        self.grown()
        tree = goaltree.read(self.root)
        tree, result = goalback.apply_event(tree, {"node": "1.1", "text": "x", "kind": "refused", "count": 2, "reason": "tests"})
        self.assertEqual(result["word"], "back")
        tree, _r = goalback.apply_event(tree, {"node": "1.2", "text": "x", "kind": "merged", "count": 0, "reason": ""})
        goaltree.write(self.root, tree)

    def due(self, **kw):
        """grow_due with a seated panel and a made up pass; returns (result, said, grow mock)."""
        said = []
        pair = SimpleNamespace(judges=["j1", "j2"])
        grow = mock.Mock(return_value={"stopped": "", "line": "ok"})
        with mock.patch.object(maingoal, "_resolve_auto", return_value=(["g"], ["g", "j1", "j2"], "agents")), \
                mock.patch("deploy.shadow.judges_for", return_value=pair), mock.patch.object(maingoal, "grow", grow):
            result = maingoal.grow_due(self.root, when="2026-12-26", out=said.append, **kw)  # the next day: the day bound of WHEN is used up
        return result, said, grow

    def test_a_back_leaf_is_vetted_again_in_shadow_mode(self):
        self.back_one()
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(result["ran"], said)
        grow.assert_called_once()
        self.assertTrue(any("leaf 1.1 was sent back; the grow pass vets it again (try 1 of 3)" in s for s in said), said)
        counts = json.loads((self.root / maingoal.BACK_FILE).read_text(encoding="utf-8"))
        self.assertEqual(counts, {"1.1": 1})

    def test_outside_shadow_mode_the_owner_decides_so_the_wait_stays(self):
        self.back_one()
        result, said, grow = self.due()
        self.assertEqual(result["word"], "open_leaves")
        grow.assert_not_called()

    def test_a_leaf_that_is_queued_or_building_still_blocks_a_whole_pass_in_shadow_mode(self):
        """G-0705g (E37-04, E36-14) changed this pin on purpose: a queued leaf still blocks a WHOLE pass, but the back leaf beside it is no longer
        held: the back pass (`back_only`) takes it (tests/test_g0705g_stopped_exit.py). With no back leaf the wait is unchanged."""
        self.back_one()
        tree = goaltree.read(self.root)
        tree = goaltree.set_state(tree, "1.2", "back")  # done to back is the only move out of done; then vetted, queued
        tree = goaltree.set_state(tree, "1.2", "vetted")
        tree = goaltree.set_state(tree, "1.2", "queued")
        tree = goaltree.set_state(tree, "1.1", "vetted")  # no back leaf is left: only the queued and the vetted one
        goaltree.write(self.root, tree)
        result, said, grow = self.due(make_tree=True)
        self.assertEqual(result["word"], "open_leaves")
        grow.assert_not_called()

    def test_a_leaf_vetted_three_times_is_closed_as_stuck_with_a_queue_row(self):
        self.back_one()
        (self.root / maingoal.BACK_FILE).write_text(json.dumps({"1.1": maingoal.BACK_REVETS}), encoding="utf-8")
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(any("closed as stuck" in s for s in said), said)
        ids = [n["id"] for n in goaltree.read(self.root)["nodes"]]
        self.assertNotIn("1.1", ids)
        self.assertTrue([r for r in taskqueue.open_tasks(self.root) if r.title.startswith("Stuck leaf 1.1")])

    def test_the_old_row_is_closed_so_the_vetted_again_leaf_is_drawn_again(self):
        self.grown()
        drawn = treedraw.run(self.root, now=WHEN)
        self.assertEqual(sorted(r["id"] for r in drawn["rows"]), ["1.1", "1.2"])
        tree = goaltree.read(self.root)
        tree, _r = goalback.apply_event(tree, {"node": "1.1", "text": "x", "kind": "refused", "count": 2, "reason": "tests"})
        tree, _r = goalback.apply_event(tree, {"node": "1.2", "text": "x", "kind": "merged", "count": 0, "reason": ""})
        goaltree.write(self.root, tree)
        result, said, grow = self.due(make_tree=True)
        self.assertTrue(result["ran"], said)
        tree = goaltree.set_state(goaltree.read(self.root), "1.1", "vetted")  # what the real pass does for a kept leaf
        goaltree.write(self.root, tree)
        again = treedraw.run(self.root, now=WHEN)
        self.assertEqual([r["id"] for r in again["rows"]], ["1.1"], again)


if __name__ == "__main__":
    unittest.main()
