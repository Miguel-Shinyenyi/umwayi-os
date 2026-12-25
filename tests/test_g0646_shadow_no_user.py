"""G-0646: shadow mode needs no user. The seal of a backup, the resolvers of the owner list classes, and the table of what still needs the user. Fakes only."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from deploy import panelstep
from tests.goal.goalsupport import GoalCase
from umwayi import panel, panelbackup as pb, queuedecide, shadowresolve as sr
from umwayi import goalstate as gs
from umwayi import taskqueue

NOW = datetime(2026, 12, 25, 10, 0, 0)
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
ASK = {"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "todowrite"}


class SealTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "a.txt").write_bytes(b"old")

    def test_backup_change_seal_revert_restores(self):
        bid = pb.backup(self.root, "pr", "pull request #1", pb.read_old(self.root, ["a.txt", "n.txt"]), "panel vote", "w", NOW)
        self.assertEqual(pb.seal_changed(self.root), [])  # nothing landed yet: stays open
        (self.root / "a.txt").write_bytes(b"new")
        (self.root / "n.txt").write_bytes(b"made")
        self.assertEqual(pb.seal_changed(self.root), [bid])
        self.assertEqual(pb.seal_changed(self.root), [])  # once
        self.assertEqual(sorted(pb.revert(self.root, bid)), ["a.txt", "n.txt"])
        self.assertEqual((self.root / "a.txt").read_bytes(), b"old")
        self.assertFalse((self.root / "n.txt").exists())

    def test_revert_refuses_after_a_further_change(self):
        bid = pb.backup(self.root, "pr", "r", pb.read_old(self.root, ["a.txt"]), "w", "w", NOW)
        (self.root / "a.txt").write_bytes(b"new")
        pb.seal_changed(self.root)
        (self.root / "a.txt").write_bytes(b"newer")
        with self.assertRaises(pb.BackupError) as e:
            pb.revert(self.root, bid)
        self.assertIn("changed again", str(e.exception))
        self.assertEqual((self.root / "a.txt").read_bytes(), b"newer")

    def test_a_backup_with_no_file_is_sealed_at_once(self):
        bid = pb.backup(self.root, "task", "goal G task T", {}, "w", "w", NOW)
        self.assertEqual(pb.seal_changed(self.root), [bid])


class AskTests(unittest.TestCase):
    def test_ask_ok_words(self):
        self.assertTrue(sr.ask_ok(ASK))
        self.assertTrue(sr.ask_ok({"rule": "cc-ask-shell", "answer": "Ask me first", "type": "tool_bash"}))
        self.assertTrue(sr.ask_ok({"rule": "oc-ask-write", "answer": "Ask me first", "type": "tool_write"}))
        for bad in ({"rule": "cc-no-money", "answer": "No", "type": "tool_bash"}, {"rule": "publish-ask", "answer": "Ask me first", "type": "tool_other"},
                    {"rule": "stdio-ask-deploy", "answer": "Ask me first", "type": "tool_bash"}, {"rule": "unlisted", "answer": "Ask me first", "type": "tool_other"},
                    None, "x", {"rule": "none", "answer": "No", "type": "tool_other"}):
            self.assertFalse(sr.ask_ok(bad), bad)

    def test_may_answer_in_shadow_only(self):
        self.assertFalse(panel.may_answer("ask", ASK, 0, shadow=False))
        self.assertTrue(panel.may_answer("ask", ASK, 0, shadow=True))
        self.assertFalse(panel.may_answer("ask", ASK, 1, shadow=True))  # once
        self.assertFalse(panel.may_answer("ask", dict(ASK, answer="No"), 0, shadow=True))
        self.assertFalse(panel.may_answer("ask", dict(ASK, rule="no-money"), 0, shadow=True))

    def test_unclear_with_a_tester_that_did_not_pass(self):
        self.assertFalse(panel.may_answer("unclear", None, 0, tester_passed=False, unanimous=True, shadow=False))
        self.assertTrue(panel.may_answer("unclear", None, 0, tester_passed=False, unanimous=True, shadow=True))
        self.assertFalse(panel.may_answer("unclear", None, 0, tester_passed=False, unanimous=False, shadow=True))
        self.assertFalse(panel.may_answer("unclear", None, 1, tester_passed=False, unanimous=True, shadow=True))

    def test_shadow_only_answer_names_the_waits_that_get_a_backup_and_a_line(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(panelstep.shadow_only_answer(d, "ask", ASK, False))
            (Path(d) / "main-goal.md").write_text(SHADOW, encoding="utf-8")
            self.assertTrue(panelstep.shadow_only_answer(d, "ask", ASK, False))
            self.assertTrue(panelstep.shadow_only_answer(d, "unclear", None, False))
            self.assertFalse(panelstep.shadow_only_answer(d, "unclear", None, True))
            self.assertFalse(panelstep.shadow_only_answer(d, "ask", dict(ASK, answer="No"), False))
            self.assertIn("no user", sr.LINE_ANSWER_BY)
            self.assertTrue(panelstep.shadow_backup(d, "task", "goal G task T", (), "w", lambda s: None, clock=lambda: NOW))
            self.assertEqual(len(pb.listing(d)), 1)


class Row:
    def __init__(self, title, rec="x"):
        self.id, self.title, self.recommendation = "Q-1000", title, rec


class V:
    def __init__(self, v, line="ok"):
        self.verdict, self.line = v, line


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_kept_word(self):
        guard = Row("Change the guard file list")
        self.assertEqual(queuedecide.kept_word(guard, False), "guard")
        self.assertIsNone(queuedecide.kept_word(guard, True))
        self.assertEqual(queuedecide.kept_word(Row("Publish the guard note"), True), "publish")
        self.assertEqual(queuedecide.kept_word(Row("Pay the bill, guard it"), True), "payment")

    def test_a_soft_row_is_a_recommendation_outside_shadow_and_answered_in_it(self):
        out = []
        row = Row("Change the guard file list")
        got = queuedecide.settle(self.root, row, V("accept"), V("accept"), ("a", "b"), "2026-12-25", out.append, lambda i: True)
        self.assertEqual(got, "recommended")

    def test_a_hard_row_stays_a_recommendation_in_shadow(self):
        out = []
        got = queuedecide.settle(self.root, Row("Publish the post"), V("accept"), V("accept"), ("a", "b"), "2026-12-25", out.append, lambda i: True,
                                 shadow=True, backup=lambda r: "B")
        self.assertEqual(got, "recommended")

    def test_a_soft_row_with_no_backup_goes_to_the_owner(self):
        out = []
        got = queuedecide.settle(self.root, Row("Change the guard file list"), V("accept"), V("accept"), ("a", "b"), "2026-12-25", out.append,
                                 lambda i: True, shadow=True, backup=lambda r: None)
        self.assertEqual(got, "owner")
        self.assertIn("backup of the queue", out[-1])

    def test_a_soft_row_is_answered_with_a_backup_and_a_line(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        (self.root / "umwayi.json").write_text("{}", encoding="utf-8")
        taskqueue.add_row(self.root, "decision", "Change the guard file list", "Do it.", "2026-12-25", False)
        row = taskqueue.list_rows(self.root, status="open", kind="decision")[0]
        out = []
        got = queuedecide.settle(self.root, row, V("accept"), V("accept"), ("a", "b"), "2026-12-25", out.append, lambda i: True, shadow=True,
                                 backup=lambda r: panelstep._queue_backup(self.root, r))
        self.assertEqual(got, "answered")
        self.assertTrue(any("decided by two judges with backup" in line for line in out))
        self.assertEqual(len(pb.listing(self.root)), 1)
        self.assertEqual(taskqueue.list_rows(self.root, status="open", kind="decision"), [])
        self.assertEqual(pb.seal_changed(self.root), [pb.listing(self.root)[0]["id"]])  # queue.md changed, so the backup seals


class StaleGoalTests(GoalCase):
    def halted(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        return goal

    def run_closer(self, on=True, age=100 * 3600, fed=None):
        out, seals = [], []
        got = sr.close_stale_goals(self.root, self.clock(), self.when, on, out.append,
                                   lambda goal, rels: pb.backup(self.root, "file", f"goal {goal}", pb.read_old(self.root, rels), "panel", "w", NOW),
                                   lambda bid, after: (seals.append(bid), pb.seal(self.root, bid, after)), feed=(lambda g, t: fed.append((g, t["id"]))) if fed is not None else None,
                                   age_of=lambda f, now: age)
        return got, out, seals

    def test_closed_with_a_backup_a_line_and_a_revert(self):
        goal = self.halted()
        fed = []
        got, out, seals = self.run_closer(fed=fed)
        self.assertEqual(got, [goal])
        self.assertEqual(fed, [(goal, "T-01")])
        self.assertEqual(gs.read_goal(self.root, goal)["stopped"], "supervisor")
        self.assertIn("closed by the panel", out[0])
        self.assertIn("python3 -m umwayi panel revert", out[0])
        pb.revert(self.root, seals[0])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])

    def test_young_goal_and_shadow_off_are_left(self):
        goal = self.halted()
        self.assertEqual(self.run_closer(age=3600)[0], [])
        self.assertEqual(self.run_closer(on=False)[0], [])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])

    def test_a_goal_with_work_left_is_not_closed(self):
        goal = self.approved(n=2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        self.assertEqual(self.run_closer()[0], [])

    def test_a_backup_that_fails_closes_nothing(self):
        goal = self.halted()

        def boom(g, rels):
            raise pb.BackupError("no")
        got = sr.close_stale_goals(self.root, self.clock(), self.when, True, lambda s: None, boom, lambda b, a: None, age_of=lambda f, n: 10 ** 7)
        self.assertEqual(got, [])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])


class DocsTests(unittest.TestCase):
    def test_the_docs_table_names_every_class_that_needs_the_user(self):
        text = (Path(__file__).resolve().parent.parent / "docs" / "panel.md").read_text(encoding="utf-8")
        self.assertIn("What still needs the user in shadow mode", text)
        for word, _why in sr.STILL_USER:
            self.assertIn(f"| {word} |", text)


if __name__ == "__main__":
    unittest.main()
