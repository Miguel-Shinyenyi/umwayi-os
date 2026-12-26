"""G-0385 (Q-1129): each judge of a panel vote is said in the log, with fixed words and never the reply."""
import unittest
from unittest import mock

import dataclasses

from deploy import judgelog, rootstate, shadow
from tests import test_deploy_driver as base
from umwayi import goalstate as gs, panel

SECRET = "SECRET-REPLY-TEXT-1234"


def prompt(n="ab12cd34"):
    return f"You are a judge.\nNonce: {n}"


def verdict(n="ab12cd34", word="accept", codes='["ok"]'):
    return f'{SECRET}\n{panel.TAG} {n} {{"verdict": "{word}", "codes": {codes}, "line": "fine"}}'


class JudgeLogTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.clock = iter([10.0, 12.5, 20.0, 21.0, 30.0, 31.0, 40.0, 41.0])
        self.log = judgelog.JudgeLog(self.lines.append, inner=None, clock=lambda: next(self.clock))

    def use(self, fake):
        self.log.inner = fake
        return self.log

    def test_an_answering_judge_says_its_verdict_and_codes(self):
        value = self.use(lambda root, agent, p: verdict()).run("/r", "u-guide", prompt())
        self.assertEqual(value, verdict())
        self.assertEqual(self.lines, ["Panel judge u-guide: answered with a verdict (accept, ok)."])

    def test_a_silent_judge_with_a_limit_phrase_says_limit_words_yes_and_never_the_reply(self):
        def inner(root, agent, p):
            shadow._note("ran", 1, True)
            return ""
        self.use(inner).run("/r", "u-opencode", prompt())
        self.assertEqual(len([x for x in self.lines if "silent ask" not in x]), 1)  # G-0706b (E37-12): one more line per silent ask, with the cause and the seconds
        self.assertIn("no verdict line (reply 0 chars, took 2.5 s, exit 1, run ran, limit words: yes, error class none)", self.lines[0])

    def test_a_reply_with_limit_words_and_no_verdict_is_a_limit_and_is_not_printed(self):
        self.use(lambda root, agent, p: f"{SECRET} Free usage limit reached").run("/r", "u-opencode", prompt())
        self.assertIn("limit words: yes", self.lines[0])
        self.assertNotIn(SECRET, self.lines[0])
        self.assertNotIn("Free usage", self.lines[0])

    def test_a_silent_judge_with_an_empty_reply_says_limit_words_no(self):
        self.use(lambda root, agent, p: "").run("/r", "u-muse", prompt())
        self.assertIn("reply 0 chars", self.lines[0])
        self.assertIn("limit words: no", self.lines[0])
        self.assertIn("exit none", self.lines[0])

    def test_a_judge_call_that_raises_is_said_with_its_class_and_raised_unchanged(self):
        boom = OSError("path with a secret")

        def inner(root, agent, p):
            raise boom
        with self.assertRaises(OSError) as ctx:
            self.use(inner).run("/r", "u-muse", prompt())
        self.assertIs(ctx.exception, boom)
        self.assertIn("error class OSError", self.lines[0])
        self.assertNotIn("secret", self.lines[0])

    def test_a_wrong_nonce_is_no_verdict(self):
        self.use(lambda root, agent, p: verdict(n="ffffffff")).run("/r", "u-guide", prompt())
        self.assertIn("no verdict line", self.lines[0])
        self.assertNotIn(SECRET, " ".join(self.lines))

    def test_an_old_outcome_is_not_read_for_the_next_run(self):
        shadow._note("ran", 7, True)
        self.use(lambda root, agent, p: "").run("/r", "u-muse", prompt())
        self.assertIn("exit none", self.lines[0])
        self.assertIn("limit words: no", self.lines[0])

    def test_the_vote_line_names_both_judges_and_the_asks(self):
        self.log.inner = lambda root, agent, p: verdict() if agent == "u-guide" else ""
        self.log.run("/r", "u-guide", prompt())
        self.log.run("/r", "u-opencode", prompt())
        self.log.summary("goal G-M0006")
        self.assertEqual(self.lines[-1], "Panel vote of goal G-M0006: u-guide accept (ok), u-opencode silent; 3 asks.")  # G-0681d on purpose: an empty reply is asked for one word, then it is an abstention (the reserve sits in), never a reject

    def test_no_vote_line_when_no_judge_was_asked(self):
        self.log.summary("goal G-M0006")
        self.assertEqual(self.lines, [])

    def test_a_broken_out_never_breaks_a_vote(self):
        def bad(_line):
            raise RuntimeError("x")
        log = judgelog.JudgeLog(bad, inner=lambda r, a, p: verdict())
        self.assertEqual(log.run("/r", "u-guide", prompt()), verdict())
        silent = judgelog.JudgeLog(bad, inner=lambda r, a, p: "kept")  # G-0446: a broken out never breaks the one word ask either
        self.assertEqual(silent.run("/r", "u-guide", prompt()), "")  # G-0681d on purpose: an abstention, not a reject
        log.summary("goal G-1")


class AgentRunOutcomeTests(unittest.TestCase):
    def test_a_run_that_printed_a_limit_word_notes_it_and_returns_empty(self):
        done = mock.Mock(returncode=1, stdout="", stderr="Free usage limit reached")
        patches = [mock.patch.object(shadow.subprocess, "run", return_value=done),
                   mock.patch.object(shadow, "judge_argv", return_value=["x"]),
                   mock.patch.dict("sys.modules", {"deploy.seatwire": mock.Mock(pick=mock.Mock(return_value=None))})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(shadow._agent_run("/r", "u-opencode", "p"), "")
        self.assertEqual({k: v for k, v in shadow.last_outcome().items() if k not in ("split", "tail")}, {"why": "ran", "exit": 1, "limit": True, "klass": "usage_limit"})  # G-0672: a bad exit also keeps the redacted last lines under `tail` (own test: test_g0672r_helpers)  # G-0425: a bad exit also names its class; G-0430: a limit word is the class usage_limit

    def test_a_run_that_cannot_finish_notes_it_and_raises(self):
        patches = [mock.patch.object(shadow.subprocess, "run", side_effect=OSError("x")),
                   mock.patch.object(shadow, "judge_argv", return_value=["x"]),
                   mock.patch.dict("sys.modules", {"deploy.seatwire": mock.Mock(pick=mock.Mock(return_value=None))})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with self.assertRaises(OSError):
            shadow._agent_run("/r", "u-opencode", "p")
        self.assertEqual(shadow.last_outcome()["why"], "no_finish")


class DriverWiringTests(base.Case):
    def setUp(self):
        super().setUp()
        self.d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")))
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}),
                  mock.patch.object(self.d, "panel_ok", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_default_plan_vote_gets_the_wrapper_and_a_summary_line(self):
        seen = {}

        def plan(root, goal, guide, names, **kw):
            seen.update(kw)
            kw["run"](root, "a", prompt())
            kw["run"](root, "b", prompt())
            return "owner"
        with mock.patch("deploy.panelstep.plan", plan), mock.patch.object(shadow, "_agent_run", lambda r, a, p: verdict() if a == "a" else ""):
            self.assertEqual(self.d.vote_waiting(), 1)
        self.assertIn("run", seen)
        self.assertIn("Panel judge a: answered with a verdict (accept, ok).", self.out)
        self.assertTrue(any(line.startswith("Panel judge b: no verdict line") for line in self.out))
        self.assertIn("Panel vote of goal G-0007: a accept (ok), b silent; 3 asks.", self.out)  # G-0681d on purpose: an abstention

    def test_a_fake_plan_is_given_no_run_and_no_summary_line_is_made(self):
        seen = {}
        self.assertEqual(self.d.vote_waiting(plan=lambda *a, **kw: seen.update(kw), answer=lambda *a, **kw: None), 1)
        self.assertNotIn("run", seen)
        self.assertFalse(any("Panel vote of" in line for line in self.out))


if __name__ == "__main__":
    unittest.main()
