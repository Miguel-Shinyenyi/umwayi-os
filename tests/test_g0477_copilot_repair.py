"""G-0477: a copilot judge that said no verdict line. Real run on the Mac (copilot, 2026-12-22, `-p PROMPT --output-format json`, a vote
prompt of 10942 bytes): a new session and a resumed one both answered with a strict verdict line, and a 562 byte repair of the vote held
in the session did too. So the repair of a judge with a resumed session is short, and the reply of a JSON turn is read past 64 KB."""
import json
import unittest
from unittest import mock

from deploy import judgelog, shadow
from umwayi import clisession, panel, routeplatform, verdictwhy

N = "ab12cd34ab12cd34"
GOOD = {"verdict": "accept", "codes": ["ok"], "line": "fine"}


def prompt():
    return "You are a judge.\n" + "data " * 2000 + f"\nNonce: {N}"


class Fake:
    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        shadow._note("ran", 0, False)
        return self.answers.pop(0)


def run(fake, platform="copilot", state="resumed"):
    log = judgelog.JudgeLog([].append, inner=fake, clock=iter(float(i) for i in range(100, 400)).__next__)
    with mock.patch.object(shadow, "cli_platforms_of", return_value=[platform]), \
            mock.patch.object(judgelog.judgeprime, "session_state", return_value=state):
        return log, log.run("/r", "u-copilot", prompt())


class ShortRepair(unittest.TestCase):
    def test_the_first_repair_is_short_and_holds_the_shape_and_the_nonce(self):
        fake = Fake(["prose", f"{panel.TAG} {N} {json.dumps(GOOD)}"])
        _log, text = run(fake)
        self.assertEqual(len(fake.prompts), 2)
        second = fake.prompts[1]
        self.assertLess(len(second), 1200)
        self.assertNotIn("data data", second)
        self.assertFalse(second.startswith(judgelog.judgeprime.VOTE_START), "a repair never starts the primer turn")
        self.assertIn(verdictwhy.reminder(N), second)
        self.assertTrue(second.rstrip().endswith(f"Nonce: {N}"))
        self.assertIn(N, text)

    def test_the_one_word_repair_is_short_and_has_no_second_ask(self):
        fake = Fake(["a", "b", "reject"])
        run(fake)
        third = fake.prompts[2]
        self.assertLess(len(third), 1200)
        self.assertIn(judgelog.ONE_WORD, third)
        self.assertNotIn(panel.TAG, third.replace(verdictwhy.reminder(N), ""))

    def test_a_judge_with_no_resumed_session_gets_the_full_prompt_again(self):
        for platform, state in (("copilot", "new"), ("copilot", None), ("hermes", "resumed")):
            fake = Fake(["prose", "prose", "prose"])
            run(fake, platform, state)
            self.assertTrue(fake.prompts[1].startswith(prompt()), (platform, state))
            self.assertTrue(fake.prompts[2].startswith(prompt()))

    def test_no_root_path_means_the_full_prompt(self):
        fake = Fake(["prose", "prose", "prose"])
        log = judgelog.JudgeLog([].append, inner=fake, clock=iter(float(i) for i in range(100, 400)).__next__)
        log.run(None, "u-copilot", prompt())
        self.assertTrue(fake.prompts[1].startswith(prompt()))


def event(kind, **data):
    return json.dumps({"type": kind, "data": data})


class LongOutput(unittest.TestCase):
    def out(self, deltas, reply):
        lines = [event("user.message", content="x" * 22000)]
        lines += [event("assistant.message_delta", deltaContent="word " * 20)] * deltas
        lines += [event("assistant.message", content=reply, reasoningOpaque="r" * 15000), event("session.usage_checkpoint", n="c" * 9000)]
        return "\n".join(lines) + "\n"

    def test_the_reply_is_found_when_the_events_before_it_pass_64_kb(self):
        reply = f"{panel.TAG} {N} {json.dumps(GOOD)}"
        out = self.out(500, reply)
        self.assertGreater(out.index('"type": "assistant.message",'), clisession.MAX_TEXT)
        self.assertEqual(routeplatform.reply_text("copilot", out), reply)
        self.assertEqual(clisession.answer_text("copilot", out), reply)

    def test_a_later_message_with_no_words_keeps_the_earlier_words(self):
        out = event("assistant.message", content="the words") + "\n" + event("assistant.message", content="") + "\n"
        self.assertEqual(clisession.answer_text("copilot", out), "the words")
        self.assertEqual(clisession.answer_text("copilot", event("assistant.message", content="")), "")


if __name__ == "__main__":
    unittest.main()
