"""N21 (Q-1904, Q-1902). Fixtures of two faults seen in e2e54.

Q-1904 (G-M0206 T-02): an `already_done` answer where the task's files were not on main was a free try three times, then counted three times:
six builder runs. Now the second answer counts at once when the files are not on main and the branch holds no commit past the base. The real
`_FixRun.move` and `already_done_again_unproven` run on a planted repo.

Q-1902 (G-M0203 T-01): the line `waits: pull request #605 from outside is open` was said at every pass. Now it is said once for the same open list.
A real `goal publish`, `gh` is a double (as in tests/test_one_pull_request_at_a_time.py)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_n12_already_done_allowance import PlainGit, git
from tests import test_one_pull_request_at_a_time as opr
from umwayi import goalrun as gr

listed = opr.listed


def free_restart(n):
    return {"kind": "free_restart", "data": {"cause": "already_done", "n": n}}


class Q1904(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wt = Path(os.path.realpath(tmp.name)) / "wt"
        self.wt.mkdir()
        git(self.wt, "init", "-q", "-b", "main")
        (self.wt / "a.py").write_text("one\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "base")
        self.base = git(self.wt, "rev-parse", "HEAD").strip()
        self.events = []
        self.on_main = False

    def counted(self, events=None):
        """The real `_FixRun.move` for an already_done try; True when the try counted (one `fix_try` event)."""
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=("failed", "empty"), blocked_failed=False, no_change_swap=False,
                            satisfied_swap=True, repair=False, capped=False, goal="G-0001", task="T-01", try_n=1,
                            base=self.base, worktree=self.wt, root="/r", t={"base": self.base})
        shown = self.events if events is None else events
        run.read_fix_events = lambda: shown
        run.record_event, run.note_failed_try, run.say = mock.Mock(), mock.Mock(), mock.Mock()
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        run.satisfied_on_main = lambda: self.on_main
        with mock.patch.object(gr, "GIT", PlainGit()), mock.patch.object(gr._Run, "move", return_value="moved"):
            gr._FixRun.move(run, "failed", "empty", facts=[("cause", {"word": "already_done"})])
        return run.record_event.call_count == 1

    def test_the_first_answer_with_files_off_main_counts_at_once(self):
        self.assertTrue(self.counted([]), "N48: the first already_done, files off main, no work on the branch: counted at once")
        self.assertTrue(self.counted([free_restart(1)]), "and so is a later one")

    def test_the_e2e54_shape_has_no_free_try(self):
        free = 0
        events = []
        for _ in range(3):  # three already_done answers in a row, files never on main
            if self.counted(list(events)):
                break
            free += 1
            events.append(free_restart(free))
        self.assertEqual(free, 0, "no free try (the old code: three free, then counted)")

    def test_work_on_the_branch_keeps_the_free_bound(self):
        (self.wt / "b.py").write_text("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "work")
        self.assertFalse(self.counted([free_restart(1)]), "the branch holds work: the publish path handles it, the old bound stands")
        self.assertFalse(self.counted([]), "N48: a first claim with work on the branch is free too")

    def test_files_on_main_stay_free_without_a_bound(self):
        self.on_main = True
        self.assertFalse(self.counted([free_restart(1), free_restart(2), free_restart(3)]))

    def test_an_unreadable_fact_keeps_the_n12_bound(self):
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(base="", t={}, worktree=self.wt, root="/r")
        run.read_fix_events = lambda: [free_restart(1)]
        run.satisfied_on_main = lambda: False
        self.assertFalse(run.already_done_again_unproven(), "no base: unreadable")
        run.base = self.base
        with mock.patch.object(gr, "GIT", mock.Mock(count_ahead=mock.Mock(side_effect=OSError("x")))):
            self.assertFalse(run.already_done_again_unproven(), "git failed: unreadable")


class Q1902(opr.PublishTests):
    def said(self, err):
        return err.count("from outside is open")

    def test_the_wait_line_is_said_once_for_the_same_open_list(self):
        self.open_now = listed((605, "fix/outside"))
        self.in_review()
        first = self.publish()
        second = self.publish()
        third = self.publish()
        self.assertEqual(self.said(first[2]), 1, first)
        self.assertNotEqual(first[0], 0)
        self.assertEqual(self.said(second[2]), 0, second)
        self.assertNotEqual(second[0], 0, "the publish still waits and asks GitHub each pass")
        self.assertEqual(self.said(third[2]), 0, third)

    def test_a_changed_list_says_it_again(self):
        self.open_now = listed((605, "fix/outside"))
        self.in_review()
        self.assertEqual(self.said(self.publish()[2]), 1)
        self.open_now = listed((606, "fix/other"))
        self.assertEqual(self.said(self.publish()[2]), 1)

    def test_the_publish_happens_as_soon_as_the_slot_is_free(self):
        self.open_now = listed((605, "fix/outside"))
        self.in_review()
        self.publish()
        self.open_now = listed()
        self.gh_calls.clear()
        self.publish()
        self.assertIn(["pr", "create"], self.kinds())
        self.open_now = listed((605, "fix/outside"))
        self.assertEqual(self.said(self.publish()[2]), 1, "after a free slot the same wait is said again")


# the base class tests would run twice here, so they are removed from this subclass
for _name in [n for n in dir(opr.PublishTests) if n.startswith("test_") and n not in vars(Q1902)]:
    setattr(Q1902, _name, None)

if __name__ == "__main__":
    unittest.main()
