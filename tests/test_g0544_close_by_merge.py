"""G-0544: a merged pull request that names queue rows closes them; a decision row told to the owner is not told or voted on again.
Real taskqueue in a temp root, a fake gh list."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep
from umwayi import queuedecide, taskqueue

DAY = "2026-12-23"


class CloseByMergeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.t = taskqueue.add(self.root, "task", "Build the thing", "do it", DAY).id
        self.d = taskqueue.add(self.root, "decision", "Choose the colour", "blue", DAY).id
        self.k = taskqueue.add(self.root, "task", "Rotate the key", "rotate", DAY).id  # a never-panel word
        self.out = []

    def status(self, rid):
        return next(r.status for r in taskqueue.list_rows(self.root) if r.id == rid)

    def test_named_open_rows_close_with_one_fixed_line_each(self):
        body = f"Text\nCloses queue rows: {self.t}, {self.d}, Q-9999, junk\nmore"
        got = panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(77, body)])
        self.assertEqual(got, [self.t, self.d])
        self.assertEqual(self.out, [f"Queue row {self.t} closed: pull request 77 merged and named it.",
                                    f"Queue row {self.d} closed: pull request 77 merged and named it."])
        self.assertEqual((self.status(self.t), self.status(self.d), self.status(self.k)), ("closed", "closed", "open"))

    def test_second_look_closes_nothing_and_a_never_word_row_stays_open(self):
        body = f"Closes queue rows: {self.t}, {self.k}"
        panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(5, body)])
        self.out.clear()
        self.assertEqual(panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(5, body)]), [])
        self.assertEqual(self.out, [])  # Q-1260: the never-word row was said once in the first look, so the second look is silent
        self.assertEqual(self.status(self.k), "open")

    def test_a_never_word_row_named_by_a_merged_pr_says_why_once(self):
        body = f"Closes queue rows: {self.k}"
        self.assertEqual(panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(5, body)]), [])
        self.assertEqual(self.out, [f"Row {self.k} named by merged PR #5 is left open: it holds the owner's word key"])
        self.out.clear()
        for number in (5, 6):  # the same row again, in a later slice, even named by another pull request
            panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(number, body)])
        self.assertEqual(self.out, [])
        self.assertEqual(self.status(self.k), "open")

    def test_a_body_with_no_line_or_text_in_the_middle_closes_nothing(self):
        for body in ("", None, f"see {self.t}", f"I said Closes queue rows: {self.t}"):
            self.assertEqual(panelstep.close_by_merge(self.root, DAY, self.out.append, pulls=[(1, body)]), [], body)

    def test_the_gh_read_is_used_when_no_list_is_given(self):
        body = f"Closes queue rows: {self.t}"
        with mock.patch.object(panelstep, "merged_pulls", return_value=[(9, body)]):
            self.assertEqual(panelstep.close_by_merge(self.root, DAY, self.out.append), [self.t])

    def test_merged_pulls_reads_gh_json_and_survives_a_failure(self):
        ok = mock.Mock(returncode=0, stdout='[{"number": 3, "body": "x"}, {"number": "no"}]')
        with mock.patch.object(panelstep.subprocess, "run", return_value=ok):
            self.assertEqual(panelstep.merged_pulls(self.root), [(3, "x")])
        with mock.patch.object(panelstep.subprocess, "run", side_effect=OSError):
            self.assertEqual(panelstep.merged_pulls(self.root), [])


class TellOnceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.d = taskqueue.add(self.root, "decision", "Choose the colour", "blue", DAY).id
        for _ in range(queuedecide.MAX_RECHECKS):
            queuedecide.bump(self.root, self.d)

    def test_told_once_then_silent_and_never_a_candidate(self):
        self.assertEqual(len(queuedecide.owner_lines(self.root)), 1)
        self.assertEqual(queuedecide.owner_lines(self.root), [])
        self.assertEqual(queuedecide.candidates(self.root), [])

    def test_a_changed_row_returns_with_its_rechecks(self):
        queuedecide.owner_lines(self.root)
        p = self.root / "queue.md"
        p.write_text(p.read_text().replace("blue", "green"))
        self.assertEqual(queuedecide.owner_lines(self.root), [])
        self.assertEqual([r.id for r in queuedecide.candidates(self.root)], [self.d])
        self.assertEqual(queuedecide.count(self.root, self.d), 0)


if __name__ == "__main__":
    unittest.main()
