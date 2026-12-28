"""h02b (e2e49 Q-1820, Q-1821, Q-1825, Q-1809, Q-1812): a queue answer that cannot be written says its cause and does not go to the owner in shadow mode; the first judge prompt
states the Sources rule with an example id; a queue seat with no verdict line is asked once more; a fresh ask is not held back by the ask clock. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep, shadow
from umwayi import panel, queuedecide, research, taskqueue
from umwayi.errors import UmwayiError

WHEN = "2026-12-28"


def V(verdict="accept", line="ok", codes=("ok",)):
    return panel.Verdict(verdict, tuple(codes), line)


class QueueWriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "umwayi.json").write_text("{}", encoding="utf-8")
        taskqueue.add_row(self.root, "decision", "Tidy the notes", "Do it.", WHEN, False)
        self.row = taskqueue.list_rows(self.root, status="open", kind="decision")[0]
        self.out = []

    def settle(self, shadow_on):
        return queuedecide.settle(self.root, self.row, V(), V(), ("a", "b"), WHEN, self.out.append, lambda i: True, shadow=shadow_on)

    def test_a_failed_write_in_shadow_mode_is_a_counted_try_with_its_cause(self):
        with mock.patch.object(taskqueue, "answer", side_effect=UmwayiError("the logbook write failed, so the queue change was undone")):
            self.assertEqual(self.settle(True), "recheck")
        self.assertIn("the logbook write failed", self.out[-1])
        self.assertNotIn("goes to the owner", self.out[-1])

    def test_a_failed_write_outside_shadow_mode_goes_to_the_owner_with_its_cause(self):
        with mock.patch.object(taskqueue, "answer", side_effect=UmwayiError("queue.md cannot be written, nothing was changed")):
            self.assertEqual(self.settle(False), "owner")
        self.assertIn("goes to the owner (the row could not be answered: queue.md cannot be written", self.out[-1])

    def test_the_last_try_in_shadow_mode_goes_to_the_owner_with_its_cause(self):
        with mock.patch.object(taskqueue, "answer", side_effect=UmwayiError("boom")):
            got = [self.settle(True) for _ in range(queuedecide.MAX_RECHECKS)]
        self.assertEqual(got[-1], "owner")
        self.assertIn("boom", self.out[-1])

    def test_a_row_that_is_no_longer_open_is_not_sent_to_the_owner(self):
        real = taskqueue.answer

        def answered_meanwhile(*a, **k):
            real(self.root, self.row.id, "By hand.", WHEN, revisit_if="none")
            raise UmwayiError("only an open row can be answered")
        with mock.patch.object(taskqueue, "answer", side_effect=answered_meanwhile):
            self.assertEqual(self.settle(True), "waits")
        self.assertIn("already answered", self.out[-1])


class SourcesRuleTests(unittest.TestCase):
    def test_the_first_prompt_rule_names_a_stored_id(self):
        item = {"id": "R-0007", "topic": "queue decision", "date": WHEN, "source": "x", "excerpt": "e"}
        with mock.patch.object(research, "enabled", return_value=True), mock.patch.object(research, "matching", return_value=[item]):
            text = panelstep._sources_rule("/nowhere", "queue decision", WHEN)
        self.assertIn("`Sources: R-0007`", text)
        self.assertIn("just above the verdict line", text)

    def test_no_topic_or_no_research_adds_no_rule(self):
        with mock.patch.object(research, "enabled", return_value=True), mock.patch.object(research, "matching", return_value=[]), \
                mock.patch.object(research, "impossible_reason", return_value=None):
            self.assertEqual(panelstep._sources_rule("/nowhere", "queue decision", WHEN), "")
        self.assertEqual(panelstep._sources_rule("/nowhere", None, WHEN), "")


class QueueUnclearTests(unittest.TestCase):
    ROLES = panel.Roles("b", ("j1", "j2"), False, "r")

    def unclear(self):
        return V("reject", panel.UNCLEAR_LINE, ("unclear",))

    def test_a_seat_with_no_verdict_line_is_asked_once_more_and_the_new_verdict_counts(self):
        asked, out = [], []
        first, second = panelstep._queue_unclear(self.ROLES, self.unclear(), V(), "Q-1", lambda r: asked.append(r.judges[0]) or V(), out.append)
        self.assertEqual((asked, first.verdict, second.verdict), (["j1"], "accept", "accept"))
        self.assertIn("j1", out[0])

    def test_a_seat_that_stays_unclear_is_no_verdict_and_never_a_reject(self):
        first, second = panelstep._queue_unclear(self.ROLES, self.unclear(), self.unclear(), "Q-1", lambda r: self.unclear(), [].append)
        self.assertEqual((first, second), (None, None))
        self.assertIsNone(queuedecide.meaning(first, second))

    def test_a_clean_vote_is_not_asked_again(self):
        asked = []
        got = panelstep._queue_unclear(self.ROLES, V(), V("reject", "no", ("scope",)), "Q-1", lambda r: asked.append(r) or V(), [].append)
        self.assertEqual(asked, [])
        self.assertEqual(got[0].verdict, "accept")


class AskClockTests(unittest.TestCase):
    def test_a_fresh_ask_is_not_held_back_by_the_clock(self):
        from deploy import driver
        d = driver.Driver.__new__(driver.Driver)
        d.root = "/nowhere"
        d.now = lambda: 100
        d.answer_rank = lambda g, t: 3
        with mock.patch("umwayi.goalstate.read_task", return_value={"approval": {"deadline": 10 ** 9}}):
            self.assertEqual(d.answer_order("G-1", "T-01"), (1, 0, 3))  # sorted after the overdue ones, but still in the list the loop walks


if __name__ == "__main__":
    unittest.main()
