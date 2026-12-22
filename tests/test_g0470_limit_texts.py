"""G-0470 (guide review G-0362 points 3 and 7): real limit texts as fixtures, a 24 hour cap on a parsed wait, the raw text logged once per
agent per day, and the verdict line instruction at both ends of a pull request vote prompt with a very long diff. Fake clock, temp folders."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import judgeprime, shadow
from umwayi import limitwindows as lw, modelturn, roleseats

T0 = 1_800_000_000
FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "limit_texts.json").read_text(encoding="utf-8"))


class FixtureTests(unittest.TestCase):
    def test_four_real_texts_are_saved_and_parse_as_recorded(self):
        self.assertGreaterEqual(len(FIXTURES), 4)
        for fx in FIXTURES:
            got = lw.parse_reset(fx["text"], T0)
            want = fx["parsed_wait_s"]
            self.assertEqual(None if got is None else got - T0, want, fx["helper"])
            self.assertNotIn("@", fx["text"])

    def test_the_antigravity_text_names_69_hours_and_is_cut_to_24(self):
        fx = next(f for f in FIXTURES if f["helper"] == "agy")
        self.assertEqual(fx["named_wait_s"], 69 * 3600 + 19 * 60 + 14)
        self.assertEqual(lw.until_for("agy", fx["text"], T0), T0 + lw.MAX_WAIT_S)

    def test_a_compact_time_under_a_day_is_kept_whole(self):
        self.assertEqual(lw.parse_reset("Resets in 2h19m14s.", T0), T0 + 2 * 3600 + 19 * 60 + 14)

    def test_the_droid_text_gets_the_helper_window(self):
        fx = next(f for f in FIXTURES if f["helper"] == "droid")
        self.assertEqual(lw.until_for("droid", fx["text"], T0), T0 + 3600)


class CapTests(unittest.TestCase):
    def test_a_parsed_wait_over_24_hours_is_cut(self):
        for text in ("resets in 30 hours", "retry after 200000 seconds", "try again in 3 days"):
            self.assertEqual(lw.parse_reset(text, T0), T0 + 86400, text)

    def test_exactly_24_hours_and_less_are_unchanged(self):
        self.assertEqual(lw.parse_reset("resets in 24 hours", T0), T0 + 86400)
        self.assertEqual(lw.parse_reset("resets in 23 hours", T0), T0 + 23 * 3600)

    def test_a_time_over_35_days_is_still_not_trusted(self):
        self.assertIsNone(lw.parse_reset("resets in 100 days", T0))


class LogTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.log = Path(self.root) / roleseats.TEXT_LOG

    def lines(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def test_the_first_text_of_an_agent_each_day_is_logged_once(self):
        self.assertTrue(roleseats.log_limit_text(self.root, "u-agy", "Resets in 69h19m14s.", T0))
        self.assertFalse(roleseats.log_limit_text(self.root, "u-agy", "a second text the same day", T0 + 600))
        self.assertTrue(roleseats.log_limit_text(self.root, "u-droid", "out of free usage", T0 + 700))
        self.assertTrue(roleseats.log_limit_text(self.root, "u-agy", "next day text", T0 + 86400 + 5))
        got = self.lines()
        self.assertEqual(len(got), 3)
        self.assertTrue(got[0].endswith("u-agy Resets in 69h19m14s."))

    def test_the_file_is_private_and_a_line_is_at_most_300_characters(self):
        roleseats.log_limit_text(self.root, "u-agy", "limit " * 200, T0)
        self.assertEqual(stat.S_IMODE(os.stat(self.log).st_mode), 0o600)
        self.assertLessEqual(max(len(x) for x in self.lines()), 300)

    def test_a_key_an_email_and_a_path_are_scrubbed(self):
        text = "limit reached for me@example.com token ghp_" + "a" * 36 + " sk-" + "b" * 30 + " at /Users/someone/secret/file"
        roleseats.log_limit_text(self.root, "u-agy", text, T0)
        body = self.log.read_text(encoding="utf-8")
        for bad in ("me@example.com", "ghp_" + "a" * 36, "sk-" + "b" * 30, "/Users/someone"):
            self.assertNotIn(bad, body)

    def test_a_note_with_no_text_or_a_bad_name_writes_nothing(self):
        self.assertFalse(roleseats.log_limit_text(self.root, "u-agy", "  ", T0))
        self.assertFalse(roleseats.log_limit_text(self.root, "../x", "text", T0))
        self.assertFalse(self.log.exists())

    def test_a_usage_limit_note_writes_the_log_once_and_marks_the_agent(self):
        self.assertTrue(modelturn.note_usage_limit(self.root, "u-agy", "2026-12-22", "agy", "Resets in 69h19m14s.", now=T0))
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-agy"], T0 + 86400)
        modelturn.note_usage_limit(self.root, "u-agy", "2026-12-22", "agy", "Resets in 69h19m14s.", now=T0 + 3700)
        self.assertEqual(len(self.lines()), 1)
        self.assertLessEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-agy"], T0 + 3700 + 86400)


class LongDiffVoteTests(unittest.TestCase):
    def test_a_very_long_diff_keeps_the_verdict_line_instruction_at_both_ends(self):
        diff = "+ line of change\n" * (shadow.MAX_DIFF_CHARS // 17)
        prompt = shadow.judge_prompt(7, "n123", diff=diff)
        self.assertTrue(len(prompt) > shadow.MAX_DIFF_CHARS - 100)
        head, tail = prompt.splitlines()[:3], prompt.splitlines()[-4:]
        self.assertIn(judgeprime.TOP_LINE, head)
        self.assertTrue(prompt.startswith(judgeprime.VOTE_START))
        self.assertTrue(any(line.startswith("End with exactly one line") for line in tail))
        self.assertEqual(tail[-1], "Nonce: n123")

    def test_the_instruction_after_the_data_does_not_depend_on_the_context_cap(self):
        context = judgeprime.cap_data("c" * 50000, "copilot")
        prompt = shadow.judge_prompt(7, "n9", diff="d" * 1000, context=context)
        self.assertLess(len(context.encode("utf-8")), judgeprime.ARGV_DATA_CAP + 100)
        self.assertIn(judgeprime.TOP_LINE, prompt.splitlines()[:3])
        self.assertEqual(prompt.splitlines()[-1], "Nonce: n9")


if __name__ == "__main__":
    unittest.main()
