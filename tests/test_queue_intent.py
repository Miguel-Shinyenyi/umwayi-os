"""Scan 13 (Q-0379): a queue change is two writes, queue.md and then the logbook. A kill between them left a row that
no logbook entry knows. The intent of the change is written first and taken away last, as a write ahead log, and the
next change settles one that was cut: it keeps a change the logbook holds and undoes one it does not."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import logbook, taskqueue

WHEN = "2026-12-13"


class IntentCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".umwayi").mkdir()
        self.path = self.root / "queue.md"
        self.intent = self.root / taskqueue.INTENT_REL

    def add(self, title):
        return taskqueue.add(self.root, "task", title, "", WHEN)

    def titles(self):
        return [r.title for r in taskqueue.list_rows(self.root)]

    def cut(self, title):
        """The state a kill leaves between the two writes: the intent and the new queue.md, and no logbook entry."""
        seen = {}

        def killed(root, entry):
            seen["text"] = self.path.read_text(encoding="utf-8")
            seen["intent"] = self.intent.read_text(encoding="utf-8")
            raise RuntimeError("killed")

        with mock.patch.object(logbook, "append", killed):
            with self.assertRaises(RuntimeError):
                self.add(title)
        self.path.write_text(seen["text"], encoding="utf-8")  # as the kill left it: the undo never ran
        self.intent.write_text(seen["intent"], encoding="utf-8")


class IntentTests(IntentCase):
    def test_a_whole_change_leaves_no_intent(self):
        self.add("one")
        self.assertFalse(self.intent.exists())
        self.assertEqual(self.titles(), ["one"])

    def test_the_intent_is_there_between_the_two_writes_and_names_the_entry_and_the_text_before(self):
        self.add("one")
        before = self.path.read_text(encoding="utf-8")
        self.cut("two")
        data = json.loads(self.intent.read_text(encoding="utf-8"))
        self.assertEqual((data["old"], data["count"]), (before, len(logbook.read_checked(self.root))))
        self.assertIn("two", data["added"])

    def test_a_change_cut_before_its_logbook_entry_is_undone_by_the_next_change(self):
        self.add("one")
        self.cut("two")
        self.assertEqual(self.titles(), ["one", "two"])  # the row no entry knows
        self.add("three")
        self.assertEqual(self.titles(), ["one", "three"])
        self.assertFalse(self.intent.exists())
        self.assertEqual(sum("two" in e.added for e in logbook.read_checked(self.root)), 0)

    def test_a_first_change_that_was_cut_takes_queue_md_away_again(self):
        self.cut("one")
        self.assertEqual(taskqueue.recover(self.root, self.path), "undone")
        self.assertFalse(self.path.exists())

    def test_a_change_cut_after_its_logbook_entry_is_kept(self):
        self.add("one")
        count = len(logbook.read_checked(self.root))
        row = self.add("two")
        added = logbook.read_checked(self.root)[-1].added
        self.intent.write_text(json.dumps({"added": added, "count": count, "old": "gone"}), encoding="utf-8")
        self.assertEqual(taskqueue.recover(self.root, self.path), "kept")
        self.assertEqual((self.titles(), self.intent.exists()), (["one", "two"], False))
        self.assertTrue(row.id)

    def test_an_intent_that_cannot_be_read_or_a_logbook_that_cannot_be_read_touches_nothing(self):
        self.add("one")
        text = self.path.read_text(encoding="utf-8")
        self.intent.write_text("not json", encoding="utf-8")
        self.assertIsNone(taskqueue.recover(self.root, self.path))
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)
        self.add("two")  # and the bad intent is not written over
        self.assertEqual(self.intent.read_text(encoding="utf-8"), "not json")
        self.assertEqual(self.titles(), ["one", "two"])

    def test_a_root_with_no_umwayi_folder_changes_as_before_with_no_intent(self):
        (self.root / ".umwayi").rmdir()
        self.add("one")
        self.assertEqual(self.titles(), ["one"])
        self.assertIsNone(taskqueue.recover(self.root, self.path))


if __name__ == "__main__":
    unittest.main()
