"""E36-14 residual (g0706e): a leaf that is too wide for one goal is split by the guide BEFORE the refine ask, not only after a refine that
gave nothing usable (g0705g). A leaf is too wide when its goal stopped for a size reason (scope, budget, timeout, stalled, looping) or when
it claims more files or areas than one pull request holds (`goalsplit.too_large`). Real functions on a planted tree; only the panel is made up.
Flow place: modules -> goals (the back pass of the grow pass)."""
from __future__ import annotations

import unittest
from unittest import mock

from tests.test_g0705g_stopped_exit import Beside, SPLIT_REPLY, SplitPanel
from umwayi import goalgrow, goalrefine, goalsplit, goaltree


class SizeStop(unittest.TestCase):
    def test_a_size_reason_word_is_a_size_stop(self):
        for word in ("scope", "budget", "timeout", "stalled", "looping"):
            self.assertTrue(goalrefine.size_stop({"state": "back", "reason": word + " extra"}), word)

    def test_other_reasons_and_other_states_are_not(self):
        for node in ({"state": "back", "reason": "owner"}, {"state": "back", "reason": "conflict"}, {"state": "back", "reason": ""},
                     {"state": "queued", "reason": "scope"}, None, {"state": "back"}):
            self.assertFalse(goalrefine.size_stop(node), node)


class SplitBeforeRefine(Beside):
    def test_a_leaf_that_stopped_for_size_is_split_and_no_refine_is_asked(self):
        self.back_beside_queued("budget")  # the goal stopped on its budget: its work did not fit
        panel = SplitPanel()  # its refine reply is a usable one: old code refined the leaf and never split it
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "split"}, found)
        self.assertEqual(panel.split_calls, 1)
        self.assertEqual(panel.calls.count("refine"), 0, panel.calls)
        kids = [n for n in goaltree.read(self.root)["nodes"] if n["parent"] == "1.1"]
        self.assertEqual(len(kids), 2)

    def test_a_leaf_that_claims_too_much_is_split_first(self):
        self.back_beside_queued("owner")
        panel = SplitPanel()
        real = goalsplit.too_large
        with mock.patch.object(goalsplit, "too_large", side_effect=lambda node, *a, **k: "files" if node.get("id") == "1.1" else real(node, *a, **k)):
            found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "split"}, found)
        self.assertEqual(panel.calls.count("refine"), 0, panel.calls)

    def test_a_split_that_gives_one_child_falls_back_to_the_refine(self):
        self.back_beside_queued("budget")
        panel = SplitPanel(split=SPLIT_REPLY.splitlines()[0] + "\n")
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "refined"}, found)
        self.assertEqual(panel.calls.count("refine"), 1)

    def test_a_leaf_that_stopped_for_another_reason_is_refined_as_before(self):
        self.back_beside_queued("owner")
        panel = SplitPanel()
        found = goalgrow.grow(self.root, panel, "2026-12-27", back_only=True)
        self.assertEqual(found["refined"], {"1.1": "refined"}, found)
        self.assertEqual(panel.split_calls, 0)


if __name__ == "__main__":
    unittest.main()
