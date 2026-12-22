"""G-0471: the verdict reader takes the shapes a chat helper really prints (code fence, quote, bold), a judge's one line reason is
read, scrubbed and kept in the private note and, short, in the vote entry; a missing reason is fine; a sign in or plan fault takes a judge
out for the slice after one run. Fakes only: no helper CLI, no network.

Real replies (Mac, 2026-12-22, one run each, a fixed vote shaped prompt with no personal data):
  copilot -p ... --silent: exit 0, stdout one line `UMWAYI-VERDICT 0123456789abcdef {"verdict":"accept","codes":["ok"],"line":"..."}` and a blank line.
  droid exec ...: exit 1, stdout empty, stderr `Error during droid execution: 402 {"detail":"No active subscription found. ...","code":"no_active_subscription",...}`."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import judgelog, judgeprime, judgeslice, shadow
from tests.test_g0415_judge_why import Fake, N, prompt
from umwayi import logbook, panel, verdictwhy

V = '{"verdict":"accept","codes":["ok"],"line":"The change does what it says."}'
REAL_COPILOT = f"{panel.TAG} 0123456789abcdef {V}\n\n"
REAL_DROID_ERR = ('Error during droid execution: 402 {"detail":"No active subscription found.\\nAdd your own model key or start a plan to keep using Droid.",'
                  '"status":402,"title":"Payment Required","code":"no_active_subscription","displayToUser":true}')


def tag(body=V, n=N):
    return f"{panel.TAG} {n} {body}"


class Shapes(unittest.TestCase):
    def ok(self, text):
        v = panel.parse_verdict(text, N)
        self.assertIsNotNone(v, text)
        self.assertEqual((v.verdict, v.codes), ("accept", ("ok",)))
        self.assertIsNone(verdictwhy.why_not(text, N))
        return v

    def test_the_real_copilot_reply_is_read(self):
        v = panel.parse_verdict(REAL_COPILOT, "0123456789abcdef")
        self.assertEqual(v.verdict, "accept")
        self.assertEqual(v.reason, "")

    def test_fence_quote_bold_bullet_and_summary_shapes(self):
        self.ok(f"Looks fine.\n```\n{tag()}\n```\nSummary: all good.")
        self.ok(f"Looks fine.\n```text\n{tag()}\n```")
        self.ok(f"> {tag()}")
        self.ok(f"**{tag()}**")
        self.ok(f"- `{tag()}`")
        self.ok(f"  {tag()}  ")

    def test_a_line_quoted_twice_is_still_two_lines(self):
        self.assertIsNone(panel.parse_verdict(f"{tag()}\nAgain:\n`{tag()}`", N))
        self.assertEqual(verdictwhy.why_not(f"{tag()}\n`{tag()}`", N), "tag_line_twice")
        other = tag('{"verdict":"reject","codes":["scope"],"line":"x"}')
        self.assertIsNone(panel.parse_verdict(f"{tag()}\n{other}", N))

    def test_a_wrong_nonce_or_a_line_in_the_middle_of_prose_is_still_none(self):
        self.assertIsNone(panel.parse_verdict(tag(n="ffffffff"), N))
        self.assertIsNone(panel.parse_verdict(f"I answer: {tag()}", N))
        self.assertEqual(verdictwhy.why_not(tag(n="ffffffff"), N), "wrong_nonce")
        self.assertEqual(verdictwhy.why_not("**fine**", N), "no_tag_line")


class Reason(unittest.TestCase):
    def test_a_reason_line_after_the_verdict_is_read(self):
        for after in ("reason: The test fails without the change.", "**reason:** The test fails without the change.",
                      "\n> Reason: The test fails without the change.", "`reason: The test fails without the change.`"):
            v = panel.parse_verdict(tag() + "\n" + after + "\n", N)
            self.assertEqual(v.reason, "The test fails without the change.", after)

    def test_a_reason_key_in_the_json_is_read(self):
        v = panel.parse_verdict(tag('{"verdict":"accept","codes":["ok"],"line":"x","reason":"read the diff"}'), N)
        self.assertEqual(v.reason, "read the diff")

    def test_a_missing_reason_is_allowed_and_the_verdict_stays_a_verdict(self):
        for text in (tag(), tag() + "\nThat is all.", tag() + "\nreason:"):
            v = panel.parse_verdict(text, N)
            self.assertEqual((v.verdict, v.reason), ("accept", ""))

    def test_scrub_drops_emails_keys_control_characters_and_caps(self):
        dirty = "mail me at someone@example.com\x00 key sk-abcdefghijklmnop1234 ghp_abcdefghijklmnopqrstuv tok " + "A" * 40 + "\x1b[31m red | pipe"
        out = panel.scrub_reason(dirty)
        for bad in ("@", "sk-abc", "ghp_", "A" * 40, "\x00", "\x1b", "|"):
            self.assertNotIn(bad, out)
        self.assertIn("[email]", out)
        self.assertLessEqual(len(panel.scrub_reason("word " * 200)), panel.MAX_REASON)
        self.assertEqual(panel.scrub_reason(None), "")
        v = panel.parse_verdict(tag() + "\nreason: " + "x " * 300, N)
        self.assertLessEqual(len(v.reason), panel.MAX_REASON)

    def test_the_prompts_ask_for_the_reason_and_stay_short(self):
        p = shadow.judge_prompt(7, N)
        self.assertIn("reason:", p)
        self.assertIn("at most 200 characters", p)
        self.assertIn(panel.TAG, p)

    def test_the_vote_entry_carries_a_short_scrubbed_reason_and_none_when_missing(self):
        roles = panel.Roles("b", ("j1", "j2"))
        a = panel.Verdict("accept", ("ok",), "fine", "ok. mail x@y.org; " + "z" * 300)
        b = panel.Verdict("accept", ("ok",), "fine")
        e = panel.vote_entry("2026-12-22", "pull request #1", roles, a, b, 1, "merge")
        text = str(e)
        self.assertIn("[reason: ok. mail [email],", text)
        self.assertNotIn("x@y.org", text)
        self.assertEqual(text.count("[reason:"), 1)
        e2 = panel.vote_entry("2026-12-22", "pull request #1", roles, b, b, 1, "merge")
        self.assertNotIn("reason", str(e2).split("round")[0])


class PrivateNote(unittest.TestCase):
    def test_the_reason_goes_to_the_private_note_scrubbed_and_0600(self):
        root = tempfile.mkdtemp()
        v = panel.Verdict("reject", ("scope",), "x", "wrong file, see someone@example.com")
        self.assertTrue(judgeprime.keep_reason(root, "u-copilot", v, now=0))
        path = Path(root) / judgeprime.WHY_FILE
        text = path.read_text()
        self.assertIn("judge u-copilot: reject, reason: wrong file", text)
        self.assertNotIn("someone@example.com", text)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_no_reason_writes_nothing(self):
        root = tempfile.mkdtemp()
        self.assertFalse(judgeprime.keep_reason(root, "u-x", panel.Verdict("accept", ("ok",), "x")))
        self.assertFalse((Path(root) / judgeprime.WHY_FILE).exists())

    def test_the_judge_log_keeps_the_reason_and_a_missing_reason_is_not_silent(self):
        root = tempfile.mkdtemp()
        lines = []
        with_reason = Fake([tag() + "\nreason: the test covers it"])
        jl = judgelog.JudgeLog(lines.append, inner=with_reason)
        jl.run(root, "u-copilot", prompt())
        self.assertIn("reason: the test covers it", (Path(root) / judgeprime.WHY_FILE).read_text())
        self.assertTrue(any("answered with a verdict" in x for x in lines))
        lines.clear()
        jl2 = judgelog.JudgeLog(lines.append, inner=Fake([tag()]))
        jl2.run(root, "u-other", prompt())
        self.assertTrue(any("answered with a verdict" in x for x in lines))
        self.assertNotIn("u-other", (Path(root) / judgeprime.WHY_FILE).read_text())


class Faults(unittest.TestCase):
    def test_the_real_droid_402_is_an_account_fault_not_other(self):
        self.assertEqual(verdictwhy.exit_class(REAL_DROID_ERR), "no_login")
        self.assertEqual(verdictwhy.exit_class("You're out of free usage. free_droid_core_unavailable"), "usage_limit")
        self.assertEqual(verdictwhy.run_class(""), "no_output")
        self.assertEqual(verdictwhy.run_class("\n  \n"), "no_output")
        self.assertEqual(verdictwhy.run_class("boom"), "other")
        self.assertIn("no_output", verdictwhy.EXIT_CLASSES)

    def test_one_sign_in_fault_puts_the_judge_out_for_the_slice_but_one_other_bad_run_does_not(self):
        root = tempfile.mkdtemp()
        judgeslice.begin(root, "s1")

        class Run(Fake):
            def __init__(self, klass):
                super().__init__([""], code=2)
                self.klass = klass

            def __call__(self, root, agent, p, *a, **kw):
                self.prompts.append(p)
                shadow._note(self.why, self.code, self.limit, klass=self.klass)
                return ""
        lines = []
        judgelog.JudgeLog(lines.append, inner=Run("no_login"), retry=False).run(root, "u-droid", prompt())
        self.assertIn("u-droid", judgeslice.out_slice(root))
        self.assertTrue(any("out for this slice" in x for x in lines))
        judgelog.JudgeLog(lines.append, inner=Run("other"), retry=False).run(root, "u-x", prompt())
        self.assertNotIn("u-x", judgeslice.out_slice(root))


if __name__ == "__main__":
    unittest.main()
