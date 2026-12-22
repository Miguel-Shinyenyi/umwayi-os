"""G-0456 (the owner, 2026-12-22: a usage limit is lifted after a time per helper, so a mark has a return time and not a day; probe again after it).
All with a fake clock (the `now` argument) and temporary folders: no network, no helper CLI."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from deploy import judgelimit, judgelog, shadow
from umwayi import limitwindows as lw, modelturn, roleseats

T0 = 1_800_000_000


class ParserTests(unittest.TestCase):
    def test_the_reset_forms(self):
        for text, secs in (("Usage limit reached. It resets in 3 hours.", 10800), ("try again in 2h 15m", 8100), ("retry after 90 seconds", 90),
                           ("HTTP 429 Retry-After: 120", 120), ("limit resets in 45 minutes", 2700)):
            self.assertEqual(lw.parse_reset(text, T0), T0 + secs, text)

    def test_a_clock_time_is_the_next_such_time_in_utc(self):
        base = T0 - T0 % 86400  # midnight UTC
        self.assertEqual(lw.parse_reset("resets at 14:00 UTC", base + 3600), base + 14 * 3600)
        self.assertEqual(lw.parse_reset("try again at 2:30 pm", base + 3600), base + 14 * 3600 + 1800)
        self.assertEqual(lw.parse_reset("resets at 00:30", base + 3600 * 5), base + 86400 + 1800, "a time already past is tomorrow's")

    def test_a_date_and_an_epoch(self):
        want = 1_800_000_000 + 86400  # a day after T0
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(want))
        self.assertEqual(lw.parse_reset("limit resets " + stamp, T0), want)
        self.assertEqual(lw.parse_reset("reset at %d" % (T0 + 7200), T0), T0 + 7200)

    def test_no_time_and_an_untrusted_time_give_none(self):
        for text in ("", None, 5, "You're out of free usage.", "resets in 100 days", "resets in 5 seconds", "retry after 0 seconds"):
            self.assertIsNone(lw.parse_reset(text, T0), text)

    def test_until_for_prefers_the_message_then_a_failed_probe_then_the_window(self):
        self.assertEqual(lw.until_for("droid", "resets in 3 hours", T0), T0 + 10800)
        self.assertEqual(lw.until_for("droid", "out of free usage", T0), T0 + 3600)
        self.assertEqual(lw.until_for("claude-code", "limit", T0), T0 + 18000)
        self.assertEqual(lw.until_for("claude-code", "limit", T0, again=True), T0 + 3600)


class TableTests(unittest.TestCase):
    def test_every_helper_has_a_window_and_a_source_and_an_unknown_one_waits_an_hour(self):
        for name in ("droid", "opencode", "copilot", "cursor", "grok", "hermes", "claude-code", "codex", "muse", "vibe", "agy", "kimi", "amp"):
            self.assertIn(name, lw.WINDOWS)
        for platform, (value, source) in lw.WINDOWS.items():
            self.assertTrue(value == lw.MONTH or (isinstance(value, int) and 60 <= value <= 7 * 86400), platform)
            self.assertGreater(len(source), 20, platform)
        self.assertEqual(lw.window_s("no-such-helper"), 3600)
        self.assertEqual(lw.window_s(None), 3600)

    def test_copilot_is_back_at_the_start_of_the_next_month_utc(self):
        mid = 1_797_292_800 + 14 * 86400  # mid December 2026
        after = time.gmtime(mid + lw.window_s("copilot", mid))
        self.assertEqual((after.tm_mon, after.tm_mday, after.tm_hour, after.tm_min), (1, 1, 0, 0))


class MarkTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_out_until_the_return_time_then_back(self):
        self.assertTrue(roleseats.mark_out(self.root, "u-droid", until=T0 + 600, now=T0))
        self.assertEqual(roleseats.out_today(self.root, now=T0 + 599), {"u-droid"})
        self.assertEqual(roleseats.out_today(self.root, now=T0 + 600), set())
        self.assertEqual(oct((Path(self.root) / roleseats.LIMIT_FILE).stat().st_mode & 0o777), "0o600")

    def test_a_probe_that_fails_again_waits_one_hour_and_a_parsed_time_wins(self):
        roleseats.mark_out(self.root, "u-droid", until=T0 + 600, now=T0)
        roleseats.mark_out(self.root, "u-droid", now=T0 + 700, window=18000)  # back at T0+600; its probe at T0+700 failed again
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-droid"], T0 + 700 + 3600)
        roleseats.mark_out(self.root, "u-other", now=T0, window=18000)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-other"], T0 + 18000)
        roleseats.mark_out(self.root, "u-third", until=T0 + 4000, now=T0)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-third"], T0 + 4000)

    def test_an_old_day_record_reads_as_out_until_the_end_of_that_day_and_never_crashes(self):
        path = Path(self.root) / roleseats.LIMIT_FILE
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"day": "2026-12-01", "names": ["u-old", "bad name!"]}))
        end = lw.end_of_day("2026-12-01")
        self.assertEqual(roleseats.out_today(self.root, now=end - 5), {"u-old"})
        self.assertEqual(roleseats.out_today(self.root, now=end + 5), set())
        self.assertEqual(roleseats.out_today(self.root, "2026-12-01"), {"u-old"})
        self.assertEqual(roleseats.out_today(self.root, "2026-12-02"), set())
        path.write_text("not json")
        self.assertEqual(roleseats.out_today(self.root, now=T0), set())
        roleseats.mark_out(self.root, "u-new", until=T0 + 60, now=T0)
        self.assertEqual(roleseats.out_today(self.root, now=T0), {"u-new"})

    def test_the_judge_wrapper_marks_with_a_return_time_and_says_when(self):
        lines = []

        def inner(root, agent, prompt, *a, **k):
            shadow._note("ran", 2, True, klass="usage_limit")
            return "Usage limit reached. It resets in 3 hours."
        log = judgelog.JudgeLog(lines.append, inner=inner, clock=lambda: 1.0)
        before = time.time()
        log.run(self.root, "u-droid", "You are a judge.\nNonce: ab12cd34")
        until = roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["u-droid"]
        self.assertAlmostEqual(until, before + 10800, delta=30)
        said = [x for x in lines if x.startswith("Panel: judge u-droid is at its usage limit, back in the rotation at ")]
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].endswith(" UTC, the reserve sits in."))
        self.assertEqual(judgelimit.out_today(self.root), {"u-droid"})
        self.assertEqual(judgelimit.out_today(self.root, now=until + 1), set())


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        (Path(self.root) / ".umwayi").mkdir()
        self.agent = SimpleNamespace(name="d", platform="droid", model="m1", models=("m2", "m3"), workdir=self.root)

    def test_a_model_is_out_until_its_time_and_the_helper_until_the_earliest(self):
        day = "2026-12-22"
        modelturn.mark_used_up(self.root, self.agent, "m1", day, until=T0 + 3000, now=T0)
        self.assertEqual(modelturn.model_now(self.root, self.agent, day, T0 + 1), "m2")
        modelturn.mark_used_up(self.root, self.agent, "m2", day, until=T0 + 1000, now=T0)
        modelturn.mark_used_up(self.root, self.agent, "m3", day, until=T0 + 2000, now=T0)
        self.assertTrue(modelturn.all_used_up(self.root, self.agent, "x", T0 + 999))
        self.assertEqual(modelturn.back_at(self.root, self.agent, "x", T0 + 999), T0 + 1000)
        self.assertTrue(modelturn.mark_helper_limit(self.root, self.agent, "x", T0 + 999))
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 999), {"droid"})
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 1000), set(), "the helper is back at the earliest return time of its models")
        self.assertFalse(modelturn.all_used_up(self.root, self.agent, "x", T0 + 1000))
        self.assertEqual(modelturn.model_now(self.root, self.agent, "x", T0 + 1000), "m2", "the first model that is back takes the probe")

    def test_a_model_that_fails_its_probe_again_waits_one_hour(self):
        modelturn.mark_used_up(self.root, self.agent, "m1", "x", until=T0 + 100, now=T0)
        modelturn.mark_used_up(self.root, self.agent, "m1", "x", now=T0 + 200, text="out of free usage")
        data = json.loads((Path(self.root) / ".umwayi" / modelturn.MODELS_USED_UP).read_text())
        self.assertEqual(data["d"]["m1"], T0 + 200 + 3600)

    def test_an_old_day_value_reads_as_out_that_day_and_never_crashes(self):
        path = Path(self.root) / ".umwayi" / modelturn.MODELS_USED_UP
        path.write_text(json.dumps({"d": {"m1": "2026-12-22", "m2": 5.5, "m3": None}}))
        self.assertEqual(modelturn.model_now(self.root, self.agent, "2026-12-22", T0), "m2")
        self.assertFalse(modelturn.all_used_up(self.root, self.agent, "2026-12-22", T0))
        self.assertEqual(modelturn.model_now(self.root, self.agent, "2026-12-23", lw.end_of_day("2026-12-22") + 1), "m1")


if __name__ == "__main__":
    unittest.main()
