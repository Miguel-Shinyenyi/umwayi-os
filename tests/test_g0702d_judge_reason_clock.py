"""G-0702d: E36-02 (a judge that rejects with `unsafe` and no reason), E36-05 (a resumed vibe session read an earlier vote's reply),
E36-08, E36-18 and E36-33 (one first look at the unfinished CI of a pull request, in every process). Fakes only: no Modal run, no CLI."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, panelstep
from tests.test_g0415_judge_why import Fake, N, line, prompt
from umwayi import clisession, diligence, goalci, panel, routeplatform, verdictwhy

UNSAFE = {"verdict": "reject", "codes": ["unsafe"], "line": "not safe"}
WITH = line(UNSAFE) + "\nreason: it would push to main without the owner"


class ReasonTests(unittest.TestCase):
    def log(self, fake):
        self.lines = []
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=time.monotonic)

    def test_a_reason_line_before_the_verdict_line_is_read(self):  # the local codex run wrote it first
        text = "reason: the row spends money\n\n" + line(UNSAFE)
        self.assertEqual(panel.parse_verdict(text, N).reason, "the row spends money")
        self.assertEqual(panel.parse_verdict(line(UNSAFE), N).reason, "")

    def test_the_prompt_no_longer_says_a_reply_with_no_reason_counts(self):
        self.assertNotIn("still counts", panel.REASON_ASK)
        self.assertIn("A reject must give it", panel.REASON_ASK)

    def test_a_queue_decision_prompt_does_not_ask_for_read_and_research_lines(self):
        seen = []
        panelstep._vote_text(tempfile.mkdtemp(), "queue decision Q-1", "Accept?", panel.Roles("b", ("j1", "j2")),
                             lambda r, a, p, *x, **k: seen.append(p) or "", data="row", out=lambda t: None, single=True)
        self.assertIn(diligence.JUDGE_BLOCK_QUEUE.rstrip("\n"), seen[0])
        self.assertNotIn(diligence.JUDGE_BLOCK.rstrip("\n"), seen[0])
        self.assertNotIn(chr(0x2014), diligence.JUDGE_BLOCK_QUEUE)

    def test_a_reject_unsafe_with_no_reason_is_asked_once_then_the_verdict_is_kept(self):  # G-0705k (E37-16): was counted as unclear and benched the judge
        fake = Fake([line(UNSAFE), line(UNSAFE)])
        log = self.log(fake)
        out = log.run("/nowhere", "u-codex", prompt())
        self.assertEqual(len(fake.prompts), 2)
        self.assertIn(judgelog.REASON_REMINDER, fake.prompts[1])
        got = panel.parse_verdict(out, N)
        self.assertEqual((got.verdict, got.codes), ("reject", ("unsafe",)))
        self.assertNotIn("u-codex", log.silent)
        self.assertNotIn("u-codex", log.unavailable)
        self.assertTrue(any(x.startswith("Panel judge u-codex: reject without a reason after a second ask, the verdict is kept") for x in self.lines), self.lines)

    def test_three_reasonless_rejects_in_a_row_do_not_bench_the_judge(self):
        root = tempfile.mkdtemp()
        for _ in range(3):
            log = self.log(Fake([line(UNSAFE), line(UNSAFE)]))
            log.run(root, "u-codex", prompt())
        self.assertFalse(any("out for one hour" in x for x in self.lines), self.lines)
        from deploy import judgelimit
        self.assertNotIn("u-codex", judgelimit.out_today(root))

    def test_the_second_ask_with_a_reason_is_a_real_reject(self):
        fake = Fake([line(UNSAFE), WITH])
        out = self.log(fake).run("/nowhere", "u-codex", prompt())
        self.assertEqual(panel.parse_verdict(out, N).verdict, "reject")
        self.assertEqual(len(fake.prompts), 2)

    def test_a_reject_with_a_reason_and_an_accept_are_asked_once(self):
        fake = Fake([WITH])
        self.log(fake).run("/nowhere", "u-codex", prompt())
        self.assertEqual(len(fake.prompts), 1)
        fake = Fake([line({"verdict": "accept", "codes": ["ok"], "line": "fine"})])
        self.log(fake).run("/nowhere", "u-vibe", prompt())
        self.assertEqual(len(fake.prompts), 1)


def vibe_stdout(*messages):
    return json.dumps(list(messages))


def msg(role, text):
    return {"role": role, "type": "message", "content": [{"type": "text", "text": text}] if text is not None else []}


class VibeResumeTests(unittest.TestCase):
    OLD, NEW = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"
    OLD_LINE = f'{panel.TAG} {OLD} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'
    NEW_LINE = f'{panel.TAG} {NEW} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'

    def test_a_turn_with_no_assistant_text_does_not_read_the_earlier_vote(self):  # E36-05: wrong_nonce
        out = vibe_stdout(msg("user", "vote one"), msg("assistant", self.OLD_LINE), msg("user", "vote two\nNonce: " + self.NEW),
                          {"role": None, "type": "reasoning", "content": [{"type": "text", "text": "thinking"}]})
        got = routeplatform.reply_text("vibe", out)
        self.assertIsNone(got)
        self.assertNotIn(self.OLD, got or "")

    def test_the_reply_of_this_turn_is_read(self):
        out = vibe_stdout(msg("user", "vote one"), msg("assistant", self.OLD_LINE), msg("user", "vote two"), msg("assistant", self.NEW_LINE))
        self.assertEqual(panel.parse_verdict(routeplatform.reply_text("vibe", out), self.NEW).verdict, "accept")

    def test_the_old_reading_gave_wrong_nonce(self):
        text = clisession.answer_text("vibe", vibe_stdout(msg("user", "one"), msg("assistant", self.OLD_LINE), msg("user", "two")))
        self.assertIsNone(text)
        self.assertEqual(verdictwhy.why_not(self.OLD_LINE, self.NEW), "wrong_nonce")


class CiFirstLookTests(unittest.TestCase):
    def test_two_processes_and_a_restart_say_the_same_age(self):  # E36-18, E36-33
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".umwayi" / "goals").mkdir(parents=True)
            clock = {"t": 1_800_000_000}
            with mock.patch.object(goalci.time, "time", lambda: clock["t"]):
                self.assertEqual(goalci._shared_first_look(d, 573, "h1"), 0)
                clock["t"] += 251
                a = goalci._shared_first_look(d, 573, "h1")  # loop process 1
                goalci._CI_FIRST.clear()  # loop process 2, or a restart: its own clock is gone
                b = goalci._shared_first_look(d, 573, "h1")
                self.assertEqual((a, b), (251, 251))
                self.assertEqual(goalci._shared_first_look(d, 573, "h2"), 0, "a new head starts its own first look")
                clock["t"] += 90000
                self.assertEqual(goalci._shared_first_look(d, 573, "h1"), 0, "a day later the first look is forgotten")

    def test_no_goals_folder_is_no_shared_clock(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(goalci._shared_first_look(d, 573, "h1"))


if __name__ == "__main__":
    unittest.main()
