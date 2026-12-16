"""add_once keeps the owner's No for an ask title until its revisit-if has come or the decision is reopened."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True

from umwayi import cli, decisions, logbook, taskqueue  # noqa: E402

D1, D2, D3 = "2026-11-01", "2026-11-02", "2026-11-03"
ASK = "Start agent x (build)?"


class KeptNoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-kept-no-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def answered(self, answer="No", revisit="none", title=ASK, when=D1):
        row = taskqueue.add(self.root, "decision", title, "", when)
        return taskqueue.answer(self.root, row.id, answer, when, revisit_if=revisit)

    def once(self, when=D2, title=ASK):
        return taskqueue.add_once(self.root, "decision", title, "", when)

    def assert_new(self, when=D2, title=ASK):
        before = len(taskqueue.list_rows(self.root))
        row, added = self.once(when, title)
        self.assertTrue(added)
        self.assertEqual((row.status, row.title), ("open", title))
        self.assertEqual(len(taskqueue.list_rows(self.root)), before + 1)

    def test_no_with_revisit_none_is_kept(self):
        old = self.answered()
        queue = (self.root / "queue.md").read_bytes()
        row, added = self.once("2030-01-01")
        self.assertEqual((row.id, added), (old.id, False))
        self.assertEqual((self.root / "queue.md").read_bytes(), queue)

    def test_no_with_words_after_it_is_kept(self):
        old = self.answered("No, not this month.")
        self.assertEqual(self.once(), (old, False))

    def test_revisit_date_keeps_the_day_before(self):
        old = self.answered(revisit="after 2026-12-10")
        self.assertEqual(self.once("2026-12-09"), (old, False))
        self.assertEqual(len(taskqueue.list_rows(self.root)), 1)

    def test_revisit_date_opens_on_the_date(self):
        self.answered(revisit="2026-12-10")
        self.assert_new("2026-12-10")

    def test_reopened_no_opens_a_new_row(self):
        old = self.answered()
        logbook.seal(self.root, D1, "owner", start_chain=True)
        chained = self.answered(title="Log in agent x?")
        self.assertEqual(self.once(title=chained.title), (chained, False))
        decisions.reopen(self.root, chained.id, "things changed", "owner", D2)
        self.assert_new(D3, title=chained.title)
        self.assertEqual(self.once(D3), (old, False))

    def test_yes_opens_a_new_row(self):
        self.answered("Yes")
        self.assert_new()

    def test_newer_yes_beats_older_no(self):
        self.answered()
        second = taskqueue.add(self.root, "decision", ASK, "", D2)
        taskqueue.answer(self.root, second.id, "Yes", D2, revisit_if="none")
        self.assert_new(D3)

    def test_newer_yes_on_the_same_day_beats_older_no(self):
        first = taskqueue.add(self.root, "decision", ASK, "", D1)
        second = taskqueue.add(self.root, "decision", ASK, "", D1)
        taskqueue.answer(self.root, second.id, "No", D1, revisit_if="none")
        taskqueue.answer(self.root, first.id, "Yes", D1, revisit_if="none")
        self.assert_new()

    def test_non_ask_title_opens_a_new_row(self):
        title = "Guard files changed during a run of agent x"
        self.answered(title=title)
        self.assert_new(title=title)

    def test_an_answer_the_logbook_does_not_know_keeps_nothing(self):
        (self.root / "queue.md").write_text(
            taskqueue.TEMPLATE + f"| Q-0001 | decision | {ASK} | answered |  | No | {D1} |\n", encoding="utf-8")
        self.assert_new()

    def cli_add(self, *extra):
        out = io.StringIO()
        argv = ["--root", str(self.root), "queue", "add", "--kind", "decision", ASK, "--date", D2, *extra]
        with redirect_stdout(out):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_queue_add_if_not_open_says_the_owner_answered_no(self):
        old = self.answered()
        code, text = self.cli_add("--if-not-open")
        self.assertEqual(code, 0)
        self.assertEqual(text, f"The owner answered No, nothing added: {old.id} (decision): {ASK}\n")
        self.assertEqual(len(taskqueue.list_rows(self.root)), 1)

    def test_plain_queue_add_still_adds(self):
        self.answered()
        code, text = self.cli_add()
        self.assertEqual(code, 0)
        self.assertIn("Added Q-0002", text)
        self.assertEqual(len(taskqueue.list_rows(self.root, status="open")), 1)


if __name__ == "__main__":
    unittest.main()
