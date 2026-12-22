"""G-0482: a bare clock time in a limit text (`resets 3pm`, `resets 4:30pm (Asia/Calcutta)`) gives a return time, and `hit your limit` is a
usage limit. Fake clock. Source texts (real Claude Code lines as users pasted them in bug reports; no account data):
https://claudeissues.com/issue/47878-youve-hit-your-limit-resets-7pm
https://claudeissues.com/issue/42042-youve-hit-your-limit-resets-8pm-europe-berlin
https://claudeissues.com/issue/46156-youve-hit-your-limit-resets-4-30pm-asia-calcutta
https://code.claude.com/docs/en/errors (lists `You've hit your session limit`, `weekly limit`, `Opus limit`, `Sonnet limit`)
OpenCode (`Free usage exceeded, subscribe to Go`, no time named): https://github.com/anomalyco/opencode/issues/32391"""
import json
import unittest
from unittest import mock
from pathlib import Path

from umwayi import limitwindows as lw, verdictwhy

T0 = 1_800_000_000  # 2027-01-15 08:00:00 UTC
FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "limit_texts.json").read_text(encoding="utf-8"))


class ClockTests(unittest.TestCase):
    def wait(self, text):
        got = lw.parse_reset(text, T0)
        return None if got is None else got - T0

    def test_bare_pm_without_a_zone_is_the_next_utc_time(self):
        self.assertEqual(self.wait("You've hit your limit \u00b7 resets 3pm"), 7 * 3600)

    def test_at_and_minutes(self):
        self.assertEqual(self.wait("resets at 3:30pm"), 7 * 3600 + 1800)

    def test_24_hour_clock(self):
        self.assertEqual(self.wait("resets 15:00"), 7 * 3600)

    def test_a_time_already_past_today_is_tomorrow(self):
        self.assertEqual(self.wait("resets 7am"), 23 * 3600)

    def test_zone_in_brackets(self):
        self.assertEqual(self.wait("You've hit your limit \u00b7 resets 8pm (Europe/Berlin)"), 11 * 3600)  # 19:00 UTC in January
        self.assertEqual(self.wait("You've hit your limit \u00b7 resets 4:30pm (Asia/Calcutta)"), 3 * 3600)  # 16:30 IST is 11:00 UTC

    def test_a_legacy_zone_name_is_read_when_the_machine_has_only_the_new_name(self):
        import zoneinfo
        real = zoneinfo.ZoneInfo

        def only_new(name, *a, **k):
            if name == "Asia/Calcutta":
                raise zoneinfo.ZoneInfoNotFoundError(name)  # a tz data without the legacy links
            return real(name, *a, **k)
        with mock.patch("zoneinfo.ZoneInfo", only_new):
            self.assertEqual(self.wait("resets 4:30pm (Asia/Calcutta)"), 3 * 3600)

    def test_utc_word(self):
        self.assertEqual(self.wait("resets 3pm UTC"), 7 * 3600)

    def test_unknown_zone_and_bare_number_give_none(self):
        self.assertIsNone(self.wait("resets 8pm (Nope/Zone)"))
        self.assertIsNone(self.wait("resets 15"))

    def test_in_form_still_works(self):
        self.assertEqual(self.wait("resets in 3 hours"), 3 * 3600)

    def test_until_for_uses_the_clock_not_the_window(self):
        self.assertEqual(lw.until_for("claude-code", "You've hit your limit \u00b7 resets 3pm", T0), T0 + 7 * 3600)


class ClassTests(unittest.TestCase):
    def test_every_fixture_is_a_usage_limit_except_the_droid_no_plan_case(self):
        for fx in FIXTURES:
            self.assertEqual(verdictwhy.exit_class(fx["text"]), "usage_limit", fx["helper"])

    def test_claude_code_variants(self):
        for t in ("You've hit your limit", "You've hit your session limit", "You've hit your weekly limit", "You've hit your Opus limit"):
            self.assertEqual(verdictwhy.exit_class(t), "usage_limit", t)

    def test_opencode_free_usage_exceeded(self):
        self.assertEqual(verdictwhy.exit_class("Free usage exceeded, subscribe to Go"), "usage_limit")


if __name__ == "__main__":
    unittest.main()
