"""G-0418 (the owner, 2026-12-21): the panel counts the newest `needed` shadow rows of a class, not every row ever."""
import unittest

from umwayi import panel


def plan(n, match, silent=False):
    row = panel.shadow_row(n, "plan", "merge", match)
    if silent:
        row["votes"] = [{"agent": "a", "verdict": "none", "codes": [], "line": ""}, {"agent": "b", "verdict": "accept", "codes": ["ok"], "line": "x"}]
    return row


class WindowTests(unittest.TestCase):
    def test_old_disagreements_do_not_block_when_the_newest_rows_agree(self):
        rows = [plan(n, n % 3 != 0) for n in range(1, 10)] + [plan(n, True) for n in range(10, 13)]
        ok, good = panel.may_turn_on(rows, "plan", 3)
        self.assertTrue(ok)
        self.assertEqual(good, sum(1 for r in rows if r["match"]))

    def test_a_new_disagreement_resets_the_count(self):
        rows = [plan(n, True) for n in range(1, 6)] + [plan(6, False)]
        self.assertFalse(panel.may_turn_on(rows, "plan", 3)[0])
        rows += [plan(7, True), plan(8, True)]
        self.assertFalse(panel.may_turn_on(rows, "plan", 3)[0])
        rows += [plan(9, True)]
        self.assertTrue(panel.may_turn_on(rows, "plan", 3)[0])

    def test_fewer_rows_than_needed_never_turn_it_on(self):
        self.assertFalse(panel.may_turn_on([plan(1, True), plan(2, True)], "plan", 3)[0])

    def test_silent_rows_are_not_counted_and_do_not_fill_the_window(self):
        rows = [plan(1, True), plan(2, True), plan(3, True, silent=True)]
        self.assertFalse(panel.may_turn_on(rows, "plan", 3)[0])
        self.assertTrue(panel.may_turn_on(rows + [plan(4, True)], "plan", 3)[0])

    def test_a_merge_that_needed_a_fix_blocks_even_when_old(self):
        old = panel.shadow_row(1, "plan", "merge", True, fixed_later=True)
        rows = [old] + [plan(n, True) for n in range(2, 6)]
        self.assertFalse(panel.may_turn_on(rows, "plan", 3)[0])

    def test_zero_needed_and_bad_numbers_keep_their_old_meaning(self):
        rows = [plan(1, False)]
        self.assertEqual(panel.may_turn_on(rows, "plan", 0), (True, 0))
        self.assertEqual(panel.may_turn_on([plan(n, True) for n in range(1, 4)], "plan", 21), (False, 3))


if __name__ == "__main__":
    unittest.main()
