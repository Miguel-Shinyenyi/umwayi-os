"""Q-1278 (G-0589): a helper run that exits non-zero in under 90 s with no request settles at limits.failed_fast_share of its declared reading."""
import unittest
from pathlib import Path

from umwayi import units

TODAY = "2026-12-24"
FILE = """version: 1
platforms:
  codex:
    reading: runs
    run_micros:
      value: 1000000
      date: 2026-12-01
      source: owner
limits:
  per_run: 100
"""
SHARE = FILE + "  failed_fast_share: 0.1\n"


def load(text):
    u, p = units.check_text(text, TODAY)
    assert not p, [x.message for x in p]
    return u


def declared(u):
    return units.reading(u, "codex", None, True, 1000000)


class FastFailureTests(unittest.TestCase):
    def test_share_applied_for_a_fast_non_zero_run_with_no_request(self):
        u = load(SHARE)
        r = units.fast_failure(u, declared(u), None, 1, 30)
        self.assertEqual((r.tag, r.micros), (units.DECLARED, 100000))
        self.assertIn("fast failure share 0.1", r.why)
        r = units.fast_failure(u, declared(u), {"requests": 0, "tokens": {}}, 2, 89)
        self.assertEqual(r.micros, 100000)

    def test_not_applied_at_90_s_or_more(self):
        u = load(SHARE)
        for s in (90, 91, 600):
            self.assertEqual(units.fast_failure(u, declared(u), None, 1, s).micros, 1000000)

    def test_not_applied_with_exit_zero(self):
        u = load(SHARE)
        self.assertEqual(units.fast_failure(u, declared(u), None, 0, 5).micros, 1000000)

    def test_not_applied_when_requests_were_made(self):
        u = load(SHARE)
        self.assertEqual(units.fast_failure(u, declared(u), {"requests": 2}, 1, 5).micros, 1000000)

    def test_unknown_reading_cut_for_a_very_fast_failure(self):
        u = load(SHARE)
        unk = units.Reading(units.UNKNOWN, 1000000, "no report arrived")
        r = units.fast_failure(u, unk, None, 1, 3)
        self.assertEqual((r.tag, r.micros), (units.UNKNOWN, 100000))
        r = units.fast_failure(u, unk, {"requests": 0}, 1, 3)
        self.assertEqual((r.tag, r.micros), (units.UNKNOWN, 100000))

    def test_unknown_reading_unchanged_at_5_s_or_more(self):
        u = load(SHARE)
        unk = units.Reading(units.UNKNOWN, 1000000, "no report arrived")
        for s in (5, 6, 60):
            self.assertIs(units.fast_failure(u, unk, None, 1, s), unk)

    def test_unknown_reading_unchanged_with_exit_zero_or_requests(self):
        u = load(SHARE)
        unk = units.Reading(units.UNKNOWN, 1000000, "no report arrived")
        self.assertIs(units.fast_failure(u, unk, None, 0, 3), unk)
        self.assertIs(units.fast_failure(u, unk, {"requests": 2}, 1, 3), unk)

    def test_unknown_reading_unchanged_without_the_share(self):
        u = load(FILE)
        unk = units.Reading(units.UNKNOWN, 1000000, "no report arrived")
        self.assertIs(units.fast_failure(u, unk, None, 1, 3), unk)

    def test_declared_reading_still_cut_under_90_s(self):
        u = load(SHARE)
        self.assertEqual(units.fast_failure(u, declared(u), None, 1, 60).micros, 100000)
        self.assertEqual(units.fast_failure(u, declared(u), None, 1, 90).micros, 1000000)

    def test_a_measured_reading_is_never_lowered(self):
        u = load(SHARE)
        m = units.Reading(units.MEASURED, 800000, "x")
        self.assertIs(units.fast_failure(u, m, None, 1, 5), m)

    def test_never_below_what_was_measured(self):
        u = load(SHARE)
        rep = {"requests": 0, "metric_seen": True, "metric_micros": 400000}
        self.assertEqual(units.fast_failure(u, declared(u), rep, 1, 5).micros, 400000)

    def test_missing_key_is_the_old_behaviour(self):
        u = load(FILE)
        self.assertEqual(u.failed_fast_share, 1)
        self.assertEqual(units.fast_failure(u, declared(u), None, 1, 5).micros, 1000000)
        self.assertNotIn("limits.failed_fast_share", u.state())

    def test_the_key_is_not_a_uu_limit(self):
        u = load(SHARE)
        self.assertNotIn("failed_fast_share", u.limits)
        self.assertNotIn("failed_fast_share", u.given_limits)
        self.assertEqual(u.state()["limits.failed_fast_share"], "0.1")

    def test_a_bad_value_is_a_problem_with_its_line(self):
        for bad in ("0", "-0.5", "1.5", "2", "yes", "true", "'0.1'"):
            u, p = units.check_text(FILE + f"  failed_fast_share: {bad}\n", TODAY)
            self.assertIsNone(u, bad)
            self.assertEqual(len(p), 1, bad)
            self.assertEqual(p[0].line, 11, bad)
            self.assertIn("failed_fast_share must be a number more than 0 and at most 1", p[0].message)

    def test_one_is_allowed(self):
        self.assertEqual(load(FILE + "  failed_fast_share: 1\n").failed_fast_share, 1)

    def test_the_live_style_file_still_loads(self):
        text = (Path(__file__).resolve().parents[2] / "units.yaml").read_text(encoding="utf-8")
        u, p = units.check_text(text, TODAY)
        self.assertEqual([x.message for x in p], [])


if __name__ == "__main__":
    unittest.main()
