"""G-0415: a silent judge says WHY (one fixed word) and gets one more ask with the exact line shape. Never reply text in a line."""
import json
import unittest

from deploy import judgelog, shadow
from umwayi import panel, verdictwhy

N = "ab12cd34"
SECRET = "SECRET-REPLY-TEXT-9876"


def prompt(n=N):
    return f"You are a judge.\nNonce: {n}"


def line(data, n=N):
    return f"{panel.TAG} {n} {json.dumps(data)}"


GOOD = {"verdict": "accept", "codes": ["ok"], "line": "fine"}


class WhyWords(unittest.TestCase):
    def check(self, text, word):
        self.assertEqual(verdictwhy.why_not(text, N), word)

    def test_a_good_verdict_has_no_reason(self):
        self.check(f"{SECRET}\n{line(GOOD)}", None)
        self.check(line({"verdict": "reject", "codes": ["scope", "tests_fail"], "line": "no"}), None)

    def test_each_word(self):
        self.check("", "empty_reply")
        self.check("   \n", "empty_reply")
        self.check(None, "empty_reply")
        self.check("I think it is fine.", "no_tag_line")
        self.check(line(GOOD) + "\n" + line(GOOD), "tag_line_twice")
        self.check(line(GOOD, "ffffffff"), "wrong_nonce")
        self.check(f"{panel.TAG} {N} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "x" * 3000}), "too_long")
        self.check(f"{panel.TAG} {N} not json", "bad_json")
        self.check(line({"verdict": "accept", "codes": ["ok"]}), "wrong_keys")
        self.check(line([1]), "wrong_keys")
        self.check(line({"verdict": "maybe", "codes": ["ok"], "line": "x"}), "bad_verdict")
        self.check(line({"verdict": "reject", "codes": ["nope"], "line": "x"}), "bad_codes")
        self.check(line({"verdict": "reject", "codes": [], "line": "x"}), "bad_codes")
        self.check(line({"verdict": "reject", "codes": ["scope", "scope"], "line": "x"}), "bad_codes")
        self.check(f"{panel.TAG} {N} " + '{"verdict": "accept", "codes": ["ok"], "line": "caf\\u00e9"}', "line_not_printable")
        self.check(line({"verdict": "accept", "codes": ["style"], "line": "x"}), "accept_codes_not_ok")
        self.check(line({"verdict": "reject", "codes": ["ok"], "line": "x"}), "accept_codes_not_ok")

    def test_the_words_agree_with_the_real_parser(self):
        samples = [line(GOOD), "", "x", line(GOOD) * 2, line(GOOD, "ffffffff"), line({"verdict": "accept", "codes": ["style"], "line": "x"})]
        for text in samples:
            self.assertEqual(verdictwhy.why_not(text, N) is None, panel.parse_verdict(text, N) is not None, text)

    def test_every_word_is_listed(self):
        for word in ("empty_reply", "no_tag_line", "tag_line_twice", "wrong_nonce", "too_long", "bad_json", "wrong_keys",
                     "bad_verdict", "bad_codes", "line_not_printable", "accept_codes_not_ok"):
            self.assertIn(word, verdictwhy.WORDS)

    def test_the_reminder_holds_the_shape_and_the_nonce_and_no_reply(self):
        text = verdictwhy.reminder(N)
        self.assertIn(f"{panel.TAG} {N} ", text)
        self.assertIn("scope", text)
        self.assertNotIn("Nonce:", text)  # the prompt's own Nonce line stays the last one


class Fake:
    """A judge run that notes how it ended, the way `shadow._agent_run` does, and answers from a list."""
    def __init__(self, answers, why="ran", code=0, limit=False):
        self.answers, self.why, self.code, self.limit = list(answers), why, code, limit
        self.prompts = []

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        shadow._note(self.why, self.code, self.limit)
        return self.answers.pop(0)


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.ticks = iter(range(100, 400))

    def log(self, fake, **kw):
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: float(next(self.ticks)), **kw)

    def test_the_no_verdict_line_names_the_word_and_no_reply_text(self):
        fake = Fake([f"{SECRET} prose only", f"{SECRET} more prose"])
        self.log(fake).run("/r", "u-copilot", prompt())
        # G-0441: text with no verdict line is a reject (unclear) with a fixed line; the reply text is never printed
        # G-0618: the count is said after the last ask, not before the retry
        self.assertIn("gave no verdict line on this ask, it is asked again", self.lines[0])
        self.assertNotIn(SECRET, " ".join(self.lines))

    def test_one_more_ask_with_the_shape_and_its_answer_is_used(self):
        fake = Fake(["prose", f"words\n{line(GOOD)}"])
        log = self.log(fake)
        text = log.run("/r", "u-copilot", prompt())
        self.assertIn(line(GOOD), text)
        self.assertEqual(len(fake.prompts), 2)
        self.assertTrue(fake.prompts[1].startswith(prompt()))
        self.assertIn(f"{panel.TAG} {N} ", fake.prompts[1].split(prompt(), 1)[1])
        self.assertIn("asking once more with the verdict line shape (why no_tag_line)", " ".join(self.lines))
        self.assertIn("answered with a verdict (accept, ok)", " ".join(self.lines))
        self.assertEqual(log.asks, 2)  # every ask is counted

    def test_at_most_one_more_ask_per_judge_per_vote(self):
        fake = Fake(["a", "b", "c", "d"])
        log = self.log(fake)
        log.run("/r", "u-copilot", prompt())
        log.run("/r", "u-copilot", prompt())
        self.assertEqual(len(fake.prompts), 3)  # G-0681d on purpose: 3 for the first call (shape, one word); it then abstains and is out for this vote, so the second call asks nothing
        self.assertEqual(log.asks, 3)

    def test_no_second_ask_after_a_usage_limit_a_fault_or_a_failed_run(self):
        for fake in (Fake([""], limit=True), Fake([""], why="no_finish", code=None), Fake([""], why="seat_fault")):
            self.lines.clear()
            self.log(fake).run("/r", "u-droid", prompt())
            self.assertEqual(len(fake.prompts), 1, fake.why)  # G-0446: out for this vote, the rotation seats another
        fake = Fake([""], code=1)
        self.log(fake).run("/r", "u-droid", prompt())
        self.assertEqual(len(fake.prompts), 2, "a failed run of no special class is asked once for one word")

        def boom(root, agent, p, *a, **kw):
            raise OSError("x")
        with self.assertRaises(OSError):
            self.log(boom).run("/r", "u-droid", prompt())

    def test_a_judge_that_answered_is_not_asked_again(self):
        fake = Fake([line(GOOD)])
        self.log(fake).run("/r", "u-droid", prompt())
        self.assertEqual(len(fake.prompts), 1)

    def test_a_failing_extra_ask_keeps_the_first_answer(self):
        calls = []

        def inner(root, agent, p, *a, **kw):
            calls.append(p)
            shadow._note("ran", 0, False)
            if len(calls) == 2:
                raise OSError("down")
            return "prose"
        self.assertEqual(self.log(inner).run("/r", "u-muse", prompt()), "")  # G-0681d on purpose: "prose" has no verdict word: an abstention (no text for the vote to read as a reject), not a reject

    def test_retry_can_be_turned_off(self):
        fake = Fake(["prose", line(GOOD)])
        self.log(fake, retry=False).run("/r", "u-muse", prompt())
        self.assertEqual(len(fake.prompts), 1)

    def test_no_line_holds_reply_text(self):
        fake = Fake([f"{SECRET}", f"{SECRET} {SECRET}"])
        log = self.log(fake)
        log.run("/r", "u-muse", prompt())
        log.summary("goal G-M0001")
        self.assertNotIn(SECRET, " ".join(self.lines))


if __name__ == "__main__":
    unittest.main()
