"""G-0672 (Q-1311, Q-1315, Q-1353, Q-1314): the helper's own last lines in the logs, `no answer (exit N)`, and the tester's one shell command."""
from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import judgelog, shadow
from umwayi import goalrun, goalstate as gs, goalwhy, routeplatform


class SlowGit:
    def status(self, root, path):
        return []  # no change at all


class SlowNoCommitTests(unittest.TestCase):
    def run_note(self, seconds, code, lines):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gs.goal_dir(root, "G-0001", create=True)
            fake = SimpleNamespace(root=root, goal="G-0001", task="T-01", env=SimpleNamespace(when=lambda: "2026-12-25T00:00:00Z"), said=[])
            fake._last_run = {"builder": (seconds, SimpleNamespace(code=code, reader=SimpleNamespace(tail=lines[-8:], out=lines[-40:])))}
            fake.builder_now = lambda: "fakehelper"
            fake.say = fake.said.append
            fake.keep_why = lambda ls: goalrun._Run.keep_why(fake, ls)
            with mock.patch("umwayi.roleseats.mark_out") as out:
                goalrun._Run.note_fast_no_commit(fake, SlowGit(), root, root)
            p = goalwhy.path(root, "G-0001", "T-01")
            return (p.read_text() if p.exists() else ""), out.called

    def test_a_slow_exit_zero_with_no_commit_keeps_the_helper_lines_and_is_marked_out(self):
        text, marked = self.run_note(900, 0, [f"l{i}" for i in range(50)])
        self.assertIn("ended after 900 s with exit code 0 and no commit", text)
        self.assertIn("helper output: l49", text)
        self.assertTrue(marked)  # G-0686a (R1-06, R3-10): an exit 0 with no change is out after the first such run, whatever its length

    def test_a_slow_bad_exit_stays_silent(self):
        text, _ = self.run_note(900, 1, ["boom"])
        self.assertEqual(text, "")

    def test_a_fast_exit_zero_with_no_change_is_still_marked_out(self):
        _, marked = self.run_note(5, 0, ["x"])
        self.assertTrue(marked)


class TailTests(unittest.TestCase):
    def test_the_tail_is_redacted_and_short(self):
        lines = [f"row {i}" for i in range(9)] + ["mail a@example.com sk-abcdefghijklmnopqrstuvwxyz0123456789"]
        got = shadow._tail_lines("\n".join(lines))
        self.assertEqual(len(got), shadow.TAIL_LINES)
        self.assertNotIn("a@example.com", " ".join(got))
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123456789", " ".join(got))

    def test_a_bad_exit_keeps_the_tail_and_a_good_one_does_not(self):
        for code, has in ((3, True), (0, False)):
            done = mock.Mock(returncode=code, stdout="", stderr="first\nlast words here")
            with mock.patch.object(shadow.subprocess, "run", return_value=done), mock.patch.object(shadow, "judge_argv", return_value=["x"]), \
                    mock.patch.dict("sys.modules", {"deploy.seatwire": mock.Mock(pick=mock.Mock(return_value=None))}):
                shadow._agent_run("/r", "u-copilot", "p")
            self.assertEqual("tail" in shadow.last_outcome(), has)


class JudgeLineTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.log = judgelog.JudgeLog(self.lines.append, inner=None, clock=iter([1.0, 2.0, 3.0, 4.0]).__next__)

    def ask(self, platform, code, tail, reply=""):
        def inner(root, agent, p):
            shadow._note("ran", code, False, klass="other")
            if tail:
                shadow._LAST["tail"] = tail
            return reply
        self.log.inner = inner
        with tempfile.TemporaryDirectory() as d, mock.patch.object(shadow, "cli_platforms_of", return_value=[platform]), \
                mock.patch.object(judgelog.JudgeLog, "_not_ready", return_value=True) as nr:
            self.log.run(d, "u-x", "You are a judge.\nNonce: ab12cd34")
        return nr

    def test_copilot_exit_3_with_no_reply_is_no_answer_with_lines_and_a_readiness_mark(self):
        nr = self.ask("copilot", 3, ["cannot start", "see log"])
        self.assertIn(", no answer (exit 3)", self.lines[0])
        self.assertIn("Helper's last lines: cannot start | see log", self.lines[0])
        self.assertEqual(len([x for x in self.lines if "silent ask" not in x]), 1)  # not asked again; G-0706b (E37-12) adds one `silent ask` line per silent ask (same filter as test_g0385)
        nr.assert_called_once_with("u-x", "exit_2", code=3)  # G-0677u: the mark keeps the helper's real exit code for the seat line (a pin updated on purpose)

    def test_another_platform_is_not_labelled_but_still_shows_the_lines(self):
        nr = self.ask("droid", 3, ["oops"])
        self.assertNotIn("no answer", self.lines[0])
        self.assertIn("Helper's last lines: oops", self.lines[0])
        nr.assert_not_called()

    def test_an_exit_zero_gets_no_label_and_no_lines(self):
        nr = self.ask("codex", 0, None)
        self.assertNotIn("no answer", self.lines[0])
        self.assertNotIn("last lines", self.lines[0])
        nr.assert_not_called()


class TesterShellTests(unittest.TestCase):
    def test_a_reader_keeps_the_shell_denied_by_default(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "P")
        self.assertIn("--deny-tool=shell", argv)

    def test_a_tester_may_run_the_named_command_and_still_not_write(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "P", shell_allow="python3 -m unittest")
        self.assertIn("--allow-tool=shell(python3 -m unittest)", argv)
        self.assertIn("--deny-tool=write", argv)
        self.assertNotIn("--deny-tool=shell", argv)
        self.assertNotIn("--allow-tool=write", argv)
        self.assertEqual(argv[-2:], ["-p", "P"])

    def test_a_command_with_chain_or_quote_characters_is_ignored(self):
        for bad in ("pytest; rm -rf x", "a && b", "a $(b)", "a|b", "'a'", "", None):
            argv = routeplatform.exec_argv("copilot", "/x/copilot", "P", shell_allow=bad)
            self.assertIn("--deny-tool=shell", argv, bad)

    def test_a_builder_is_unchanged(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "P", write=True, shell_allow="python3 -m unittest")
        self.assertIn("--allow-tool=shell", argv)
        self.assertNotIn("--allow-tool=shell(python3 -m unittest)", argv)


if __name__ == "__main__":
    unittest.main()
