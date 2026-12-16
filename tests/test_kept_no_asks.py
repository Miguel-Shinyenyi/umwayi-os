"""The helper ask and the agent start and login asks use the owner's kept No (`taskqueue.add_once`)."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from umwayi import agents, logbook, taskqueue
from umwayi.helpers.base import Helper, Outcome, Stop

TODAY = "2026-11-07"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def answer_no(self, row_id="Q-0001"):
        taskqueue.answer(self.root, row_id, "No", TODAY, revisit_if="none")

    def ids(self):
        return [r.id for r in taskqueue.list_rows(self.root)]


class HelperAskTests(Case):
    def setUp(self):
        super().setUp()
        (self.root / "rules.yaml").write_text(
            "rules:\n  - id: other\n    title: t\n    text: Something else.\n    verdict: yes\n"
            "    matchers:\n      type: read_queue\n", encoding="utf-8")
        (self.root / "umwayi.json").write_text(json.dumps({"memory_dir": "memory"}), encoding="utf-8")

    def stop(self):
        h = Helper(self.root, "steward", TODAY)
        calls = []
        try:
            h.start()
            with self.assertRaises(Stop) as cm:
                h.step("read_calendar", lambda: calls.append(1) or Outcome("x", "y"))
        finally:
            h.finish()
        self.assertEqual(calls, [])
        return cm.exception

    def last_entry(self):
        return logbook.read_checked(self.root)[-1]

    def test_no_with_revisit_if_none_adds_no_row_and_stops_with_3(self):
        self.stop()
        self.answer_no()
        before = (self.root / "queue.md").read_bytes()
        for _ in range(2):
            self.assertEqual(self.stop().code, 3)
        self.assertEqual(self.ids(), ["Q-0001"])
        self.assertEqual((self.root / "queue.md").read_bytes(), before)

    def test_lines_and_entry_name_the_kept_row_and_the_no(self):
        self.stop()
        self.answer_no()
        e = self.stop()
        self.assertEqual(
            e.lines[-1], "The owner answered No to this in queue item Q-0001, and that No still stands. Nothing was added.")
        self.assertNotIn("already", "\n".join(e.lines))
        self.assertEqual(self.last_entry().added,
                         "Step 1 (read_calendar) stopped: no rule gave Ask me first; the owner answered No in queue item Q-0001")

    def test_an_open_ask_is_pointed_to_with_the_same_words_as_before(self):
        self.stop()
        e = self.stop()
        self.assertEqual(e.code, 3)
        self.assertEqual(e.lines[-1], "Queue item Q-0001 already asks the owner about this. Nothing was added.")
        self.assertEqual(self.last_entry().added,
                         "Step 1 (read_calendar) stopped: no rule gave Ask me first; queue item Q-0001 was already open")
        self.assertEqual(self.ids(), ["Q-0001"])


class AgentAskTests(Case):
    def ask(self, mode):
        run = SimpleNamespace(root=self.root, mode=mode, agent=SimpleNamespace(name="asker"), clock=lambda: TODAY)
        owner = next(c for c in vars(agents).values() if isinstance(c, type) and "_ask_owner" in vars(c))
        return owner._ask_owner(run)

    def check(self, mode, title):
        self.assertIn("Added queue item Q-0001", self.ask(mode))
        self.assertEqual([r.title for r in taskqueue.list_rows(self.root)], [title])
        self.assertEqual(self.ask(mode), "Queue item Q-0001 already asks the owner about this. Nothing was added.")
        self.answer_no()
        before = (self.root / "queue.md").read_bytes()
        self.assertEqual(self.ask(mode),
                         "The owner answered No to this in queue item Q-0001, and that No still stands. Nothing was added.")
        self.assertEqual(self.ids(), ["Q-0001"])
        self.assertEqual((self.root / "queue.md").read_bytes(), before)

    def test_the_start_ask_answered_no(self):
        self.check(agents.RUN, "Start agent asker (run)?")

    def test_the_login_ask_answered_no(self):
        self.check(agents.LOGIN, "Log in agent asker?")


if __name__ == "__main__":
    unittest.main()
