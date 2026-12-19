"""G-0351: a queue row made on Modal reads Q-M0969, so it never collides with the owner's Q-0969."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import taskqueue


def root_with(rows):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    (root / "queue.md").write_text(taskqueue.TEMPLATE)
    return tmp, root


class SideTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root = root_with([])
        self.addCleanup(self.tmp.cleanup)

    def add(self, side, title):
        env = {taskqueue.SIDE_ENV: side} if side else {}
        with mock.patch.dict(os.environ, env, clear=False):
            if not side:
                os.environ.pop(taskqueue.SIDE_ENV, None)
            return taskqueue.add(self.root, "task", title, "", "2026-12-19")

    def test_a_mac_row_is_plain_and_a_modal_row_has_the_letter(self):
        self.assertEqual(self.add("", "one").id, "Q-0001")
        self.assertEqual(self.add("M", "two").id, "Q-M0001")
        self.assertEqual(self.add("", "three").id, "Q-0002")
        self.assertEqual(self.add("M", "four").id, "Q-M0002")

    def test_each_side_counts_only_its_own_rows(self):
        for _ in range(3):
            self.add("", "mac")
        self.assertEqual(self.add("M", "modal").id, "Q-M0001")
        doc = taskqueue.parse((self.root / "queue.md").read_text())
        self.assertEqual(taskqueue.next_id(doc, side=""), "Q-0004")
        self.assertEqual(taskqueue.next_id(doc, side="M"), "Q-M0002")

    def test_the_two_ids_of_one_number_sort_in_a_fixed_order(self):
        self.assertLess(taskqueue._id_key("Q-0969"), taskqueue._id_key("Q-M0969"))
        self.assertLess(taskqueue._id_key("Q-0969"), taskqueue._id_key("Q-0970"))

    def test_a_bad_side_word_is_no_side(self):
        for word in ("m", "MM", "1", "", "Q-"):
            self.assertEqual(taskqueue.side_letter({taskqueue.SIDE_ENV: word}), "")
        self.assertEqual(taskqueue.side_letter({taskqueue.SIDE_ENV: "M"}), "M")

    def test_the_old_id_form_still_parses_and_a_bad_one_is_refused(self):
        self.assertTrue(taskqueue._ID.match("Q-0969"))
        self.assertTrue(taskqueue._ID.match("Q-M0969"))
        self.assertFalse(taskqueue._ID.match("Q-m0969"))
        self.assertFalse(taskqueue._ID.match("Q-MM0969"))

    def test_an_answer_and_a_close_find_a_side_row(self):
        row = self.add("M", "decide")
        self.assertEqual(taskqueue.answer(self.root, row.id, "yes", "2026-12-19").status, "answered")
        self.assertEqual(taskqueue.close(self.root, row.id, "2026-12-19").status, "closed")
        self.assertEqual(taskqueue._check_id(row.id), row.id)

    def test_the_logbook_counts_a_side_by_itself(self):
        (self.root / "LOGBOOK.md").write_text("- Added: Q-0007 (task) as open: a\n- Added: Q-M0012 (task) as open: b\n")
        from umwayi import logbook
        self.assertEqual(logbook.logged_ids(self.root), {7})
        self.assertEqual(logbook.logged_ids(self.root, side="M"), {12})


class ContainerTests(unittest.TestCase):
    def test_the_child_environment_names_the_side(self):
        p = type("P", (), {"home": "/h", "user": "u", "owner": None})()
        env = container.child_environ(p, {})
        self.assertEqual(env[taskqueue.SIDE_ENV], "M")
        self.assertEqual(taskqueue.side_letter(env), "M")


if __name__ == "__main__":
    unittest.main()
