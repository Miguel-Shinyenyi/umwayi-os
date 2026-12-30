"""G-0472: a judge run that `umwayi agent run` itself refuses or stops (exit 2 and one sentence, no model reply) is named by that sentence.

The e2e ten log (Modal) read `reply 0 chars, took 58.2 s, exit 2, limit words: no, exit class other, why empty_reply` for droid judges. The
real child call (`deploy.shadow._agent_run` with a fake `agent run` process) is run for each refusal sentence of umwayi/agents.py.
Also: the vote prompts for a helper that takes its prompt as one argv word (copilot) are measured against the 12 KB budget of docs/panel.md.
"""
import calendar
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from deploy import judgelog, judgeprime, judgeslice, panelstep, shadow
from tests.test_g0415_judge_why import N, prompt
from umwayi import limitwindows, panel, verdictwhy

UNTIL = "2026-12-23 04:30 UTC"
SENTENCES = {  # the sentences of umwayi/agents.py, with the stream they come on
    "used_up": ("stdout", f"Agent u-droid: every model is used up until {UNTIL}. Nothing was started. (exit 2)", "usage_limit", "every_model_used_up"),
    "gate": ("stdout", "no: login: droid is not signed in\nRefused: agent u-droid cannot be gated, so it was not started (exit 2).", "refused", "gate"),
    "kill": ("stdout", "Kill switch on. Nothing was started (exit 2).", "refused", "kill_switch"),
    "rules": ("stderr", "Ask me first\nRule: (none)\nAgent u-droid was not started. Nothing was started (exit 2).", "refused", "rules"),
    "limit": ("stderr", "Unit budget reached before agent u-droid started. Nothing was started (exit 2).", "refused", "limit"),
    "stopped": ("stderr", "Umwayi got SIGTERM, so agent u-droid was stopped (exit 2).", "refused", "stopped"),
    "bare": ("stdout", "Agent u-droid did not start. Nothing was started (exit 2).", "refused", "not_started"),
}


def child(text, stream, code=2):
    return [sys.executable, "-c", f"import sys; print({text!r}, file={'sys.' + stream}); sys.exit({code})"]


class Real(unittest.TestCase):
    """The real `_agent_run` with a fake `agent run` child process."""

    def run_judge(self, text, stream, code=2, root=None):
        root = root or tempfile.mkdtemp()
        judgeslice.begin(root, "s1")
        lines = []
        log = judgelog.JudgeLog(lines.append, retry=True)
        seat = mock.patch("deploy.seatwire.pick", lambda *a, **k: None)
        argv = mock.patch.object(shadow, "judge_argv", lambda r, a, beside=None: child(text, stream, code))
        with seat, argv:
            reply = log.run(root, "u-droid", prompt(), False)
        return root, lines, log, reply

    def test_each_sentence_is_named_by_its_class_and_words(self):
        for name, (stream, text, klass, words) in SENTENCES.items():
            with self.subTest(name):
                self.assertEqual(verdictwhy.refusal(text)["klass"], klass)
                self.assertEqual(verdictwhy.refusal(text)["words"], words)
                root, lines, log, reply = self.run_judge(text, stream)
                self.assertEqual(reply, "")
                self.assertEqual(shadow.last_outcome().get("klass"), klass)
                self.assertTrue(any("exit class " + klass in x for x in lines), lines)
                self.assertFalse(any("exit class other" in x for x in lines), lines)
                self.assertIn("u-droid", log.unavailable)
                self.assertEqual(log.asks, 1, "a refusal is never asked again")
                if klass == "refused":
                    self.assertIn(f"Panel judge u-droid: its run was refused by agent run ({words}).", lines)
                    self.assertIn("u-droid", judgeslice.out_slice(root), "the first refusal ends the judge for the slice")
                    self.assertFalse(any("asking once more" in x for x in lines))
                    with open(os.path.join(root, judgeprime.WHY_FILE), encoding="utf-8") as fh:
                        note = fh.read()
                    self.assertIn(f"refused by agent run ({words})", note)
                    self.assertIn("class refused", note)

    def test_used_up_until_marks_the_return_time(self):
        stream, text, _k, _w = SENTENCES["used_up"]
        want = calendar.timegm((2026, 12, 23, 4, 30, 0))
        # The clock is fixed an hour before the return time: a real clock would pass it and the test would fail.
        with mock.patch("time.time", return_value=want - 3600):
            root, lines, log, _r = self.run_judge(text, stream)
            self.assertEqual(verdictwhy.refusal(text)["until"], want)
            from umwayi import roleseats
            self.assertEqual(roleseats.back_at(root, "u-droid"), want)
        self.assertTrue(any("2026-12-23 04:30 UTC" in x for x in lines), lines)

    def test_a_model_reply_that_says_nothing_is_still_empty_reply_with_exit_zero(self):
        root, lines, log, _r = self.run_judge("", "stdout", code=0)
        self.assertFalse(any("refused by agent run" in x for x in lines))

    def test_the_elapsed_split_is_in_the_line_when_a_primer_turn_ran(self):
        self.assertEqual(judgelog._split({"primer": 55.04, "run": 3.16}), " (primer 55.0 s, ask 3.2 s)")
        self.assertEqual(judgelog._split({"run": 3.0}), "")
        self.assertEqual(judgelog._split(None), "")
        stream, text, _k, _w = SENTENCES["gate"]
        root = tempfile.mkdtemp()
        with mock.patch("deploy.seatwire.pick", lambda *a, **k: None), \
                mock.patch.object(shadow, "judge_argv", lambda r, a, beside=None: child(text, stream)), \
                mock.patch.object(judgeprime, "before_vote", lambda root, name, helper, p, turn, plats, out=print, ended=None: (turn("x"), p)[1]):
            lines = []
            judgelog.JudgeLog(lines.append, retry=False).run(root, "u-droid", prompt(), False)
        self.assertTrue(any("took" in x and "(primer " in x and " s, ask " in x for x in lines), lines)
        self.assertIn("primer", shadow.last_outcome()["split"])


class Plain(unittest.TestCase):
    def test_words_never_carry_the_sentence(self):
        for _s, text, klass, words in SENTENCES.values():
            got = verdictwhy.refusal(text)
            if got:
                self.assertIn(got["words"], verdictwhy.REFUSAL_WORDS)
                self.assertNotIn("u-droid", repr(got))

    def test_bad_input(self):
        for bad in (None, 5, "", "everything fine"):
            self.assertIsNone(verdictwhy.refusal(bad))
        self.assertIsNone(verdictwhy.refusal("every model is used up until nonsense. Nothing"))


class PromptBytes(unittest.TestCase):
    """The prompt of a vote for copilot (one argv word) with the context blocks at their cap, per kind."""
    BUDGET = 12 * 1024
    BIG = "context line of the main goal, the context file and the code map\n" * 2000  # about 120 KB: far over the cap

    def measure(self):
        got = {}
        seen = []
        roles = type("R", (), {"judges": ("u-copilot", "u-x")})()
        with mock.patch.object(shadow, "context_facts", lambda r, a, c: (self.BIG, "l")), \
                mock.patch.object(shadow, "cli_platforms_of", lambda r, names: ["copilot"] * len(names)), \
                mock.patch.object(panelstep, "_platform_of", lambda r, a: "copilot"), \
                mock.patch.object(shadow, "open_goals_block", lambda r: ""):
            root = tempfile.mkdtemp()
            for kind, question, data in (("queue", panelstep.QUEUE_QUESTION, "row text " * 150), ("plan", "Accept only when each task is small.", "task line " * 300)):
                seen.clear()
                panelstep._vote_text(root, kind, question, roles, lambda r, a, p: seen.append(p) or "", data=data, out=lambda x: None, single=True)
                got[kind] = (len(seen[0].encode("utf-8")), seen[0])
            seen.clear()
            shadow.vote(root, 7, panel.Roles("b", ("u-copilot", "u-x")) if hasattr(panel, "Roles") else roles, run=lambda r, a, p: seen.append(p) or "", goals="")
            got["pr"] = (len(seen[0].encode("utf-8")), seen[0])
        return got

    def test_every_vote_prompt_is_under_the_budget_with_the_verdict_line_at_both_ends(self):
        got = self.measure()
        for kind, (size, text) in got.items():
            with self.subTest(kind):
                print(f"vote prompt {kind} for copilot: {size} bytes")
                self.assertLess(size, self.BUDGET)
                self.assertLessEqual(text.count("(cut: this helper takes a short prompt)"), 1)
                self.assertIn(panel.TAG, text.splitlines()[-4] + text.splitlines()[-3] + text.splitlines()[-2], "the verdict line instruction is near the end")
                if kind != "pr":
                    self.assertIn(judgeprime.TOP_LINE, text, "and at the top")

    def test_the_context_block_of_a_pr_vote_is_cut_for_an_argv_helper_and_whole_for_another(self):
        with mock.patch.object(shadow, "context_facts", lambda r, a, c: (self.BIG, "l")):
            with mock.patch.object(shadow, "cli_platforms_of", lambda r, names: ["copilot"]):
                cut = shadow.context_block("r", "u-copilot", {})
            with mock.patch.object(shadow, "cli_platforms_of", lambda r, names: ["claude-code"]):
                whole = shadow.context_block("r", "u-claude", {})
        self.assertLessEqual(len(cut.encode()), judgeprime.ARGV_DATA_CAP + 60)
        self.assertEqual(whole, self.BIG)


if __name__ == "__main__":
    unittest.main()
