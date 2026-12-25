"""G-0677q (second part): a leftover branch that holds commits main lacks is retried until 24 h, then parked under a kept name with a gap
row for the panel. Fakes only: no git, no network, no subprocess."""
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import gapfeed, goalrun as gr, needsyou


class AgedLeftoverTests(unittest.TestCase):
    BRANCH = "umwayi/g-0001-t-01"

    def run_park(self, age, renamed=True):
        said, fed = [], []
        fake = NS(root="r", goal="G-0001", task="T-01", branch=self.BRANCH, say=said.append, task_or_none=lambda: "T-01",
                  env=NS(when=lambda: "2026-12-25"))
        fake.leftover_age = lambda: age
        fake.feed_parked_work = lambda b, k: gr._Run.feed_parked_work(fake, b, k)
        git = NS(branch_tip=lambda root, b: "a" * 40, is_ancestor=lambda root, t: False)
        rename = mock.Mock(return_value=renamed)
        with mock.patch.object(gr, "GIT", git), mock.patch.object(gr.gg, "first_free_kept", lambda *a: "umwayi/kept/g-0001-t-01-1"), \
                mock.patch.object(gr.gg, "rename_kept", rename), mock.patch.object(gapfeed, "feed", lambda *a: fed.append(a)):
            got = gr._Run.park_leftover_branch(fake, [("task-branch", self.BRANCH)])
        return got, said, fed, rename

    def test_under_24_h_the_branch_stays_and_the_loop_retries(self):
        got, said, fed, rename = self.run_park(gr.LEFTOVER_PARK_AFTER_S - 1)
        self.assertFalse(got)
        rename.assert_not_called()
        self.assertEqual(fed, [])
        self.assertIn("automatic path: the loop retries the task", said[0])

    def test_an_unknown_age_is_treated_as_young(self):
        got, said, fed, rename = self.run_park(None)
        self.assertFalse(got)
        rename.assert_not_called()

    def test_after_24_h_it_is_parked_with_the_restore_command_and_a_gap_row(self):
        got, said, fed, rename = self.run_park(gr.LEFTOVER_PARK_AFTER_S)
        self.assertTrue(got)
        rename.assert_called_once()
        self.assertEqual(len(said), 1)
        self.assertIn(f"git branch {self.BRANCH} umwayi/kept/g-0001-t-01-1", said[0])
        self.assertIn("nothing was deleted", said[0])
        self.assertEqual(len(fed), 1)
        self.assertEqual(fed[0][3], "leftover")

    def test_a_failed_rename_parks_nothing_and_feeds_nothing(self):
        got, said, fed, rename = self.run_park(gr.LEFTOVER_PARK_AFTER_S * 2, renamed=False)
        self.assertFalse(got)
        self.assertEqual(fed, [])

    def test_the_gap_feed_accepts_the_leftover_word(self):
        self.assertTrue(gapfeed.feedable("leftover"), needsyou.who("leftover"))


class LeftoverAgeReadTests(unittest.TestCase):
    def test_an_unreadable_event_file_gives_none(self):
        fake = NS(root="/nonexistent", goal="G-0001", task="T-01")
        self.assertIsNone(gr._Run.leftover_age(fake))


if __name__ == "__main__":
    unittest.main()
