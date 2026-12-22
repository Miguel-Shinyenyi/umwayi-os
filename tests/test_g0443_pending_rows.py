"""G-0443 (the owner, 2026-12-22): a plan vote the owner has not decided yet (`match` is None) is pending, not a disagreement.
It must not sit in the newest window of `may_turn_on`. In e2e six the panel held two plans with `shadow_not_enough` although 73
agreeing plan rows were on the Volume: the newest rows alternated True and None, and the None rows blocked the window."""
import unittest

from umwayi import panel


def row(match, cls="plan", votes=None):
    return {"class": cls, "match": match, "votes": votes if votes is not None else [{"verdict": "accept"}, {"verdict": "accept"}]}


class PendingRowTests(unittest.TestCase):
    def test_pending_rows_between_agreeing_rows_do_not_block(self):
        rows = [row(True), row(None), row(True), row(None), row(True), row(None)]
        ok, count = panel.may_turn_on(rows, "plan", 3)
        self.assertTrue(ok)
        self.assertEqual(count, 3)

    def test_too_few_settled_rows_still_waits(self):
        rows = [row(True), row(None), row(True), row(None)]
        self.assertEqual(panel.may_turn_on(rows, "plan", 3)[0], False)

    def test_a_new_disagreement_still_resets_the_count(self):
        rows = [row(True), row(True), row(True), row(False), row(None)]
        self.assertEqual(panel.may_turn_on(rows, "plan", 3)[0], False)

    def test_rows_of_other_classes_and_silent_rows_are_not_counted(self):
        rows = [row(True), row(True), row(True, cls="code"), row(True, votes=[{"verdict": "none"}, {"verdict": "accept"}])]
        self.assertEqual(panel.may_turn_on(rows, "plan", 3)[0], False)

    def test_zero_needed_still_acts_from_the_first_vote(self):
        self.assertTrue(panel.may_turn_on([], "plan", 0)[0])


if __name__ == "__main__":
    unittest.main()
