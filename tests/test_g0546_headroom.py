"""G-0546: the headroom draw. Real ledger files in a temp folder, fake agents (names and platforms only)."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from umwayi import headroom, limitwindows, modelturn, roleseats, rolerotation

H = 3600
T = 1_800_000_000
PLAT = {"a": "claude-code", "b": "opencode", "c": "grok", "d": "codex"}


def plat(n):
    return PLAT.get(n)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_count_expiry_and_mode(self):
        for i in range(3):
            self.assertTrue(headroom.note_run(self.d, "opencode", T + i))
        self.assertEqual(headroom.used(self.d, "opencode", T + 10), 3)
        self.assertEqual(headroom.used(self.d, "opencode", T + H + 5), 0)  # a 1 hour window: the runs expired
        self.assertEqual(headroom.used(self.d, "claude-code", T + 10), 0)
        self.assertEqual(stat.S_IMODE(os.stat(Path(self.d) / headroom.FILE).st_mode), 0o600)

    def test_capped(self):
        for i in range(headroom.MAX_RUNS + 20):
            headroom.note_run(self.d, "claude-code", T + i)
        runs = json.loads((Path(self.d) / headroom.FILE).read_text())["runs"]["claude-code"]
        self.assertEqual(len(runs), headroom.MAX_RUNS)

    def test_reset_clears_until_return(self):
        for i in range(4):
            headroom.note_run(self.d, "claude-code", T + i)
        headroom.reset(self.d, "claude-code", until=T + 100, now=T + 10)
        self.assertEqual(headroom.used(self.d, "claude-code", T + 20), 0)
        headroom.note_run(self.d, "claude-code", T + 200)
        self.assertEqual(headroom.used(self.d, "claude-code", T + 300), 1)

    def test_unreadable_is_zero(self):
        p = Path(self.d) / headroom.FILE
        p.parent.mkdir(parents=True)
        p.write_text("not json")
        self.assertEqual(headroom.used(self.d, "grok", T), 0)
        self.assertEqual(headroom.counts(self.d, ["a"], T), {"a": 0})
        self.assertTrue(headroom.note_run(self.d, "grok", T))  # and it is written whole again
        self.assertEqual(headroom.used(self.d, "grok", T + 1), 1)

    def test_use_line(self):
        self.assertIsNone(headroom.use_line(self.d, T))
        headroom.note_run(self.d, "claude-code", T)
        headroom.note_run(self.d, "opencode", T)
        headroom.note_run(self.d, "opencode", T + 1)
        self.assertEqual(headroom.use_line(self.d, T + 5),
                         "Helper window use: opencode 2 runs in the last 1 h, claude-code 1 runs in the last 5 h")


class Draw(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.now = __import__("time").time()

    def runs(self, helper, n):
        for i in range(n):
            headroom.note_run(self.d, helper, self.now - 5 - i)

    def test_headroom_per_hour_of_window(self):
        self.runs("claude-code", 5)  # 5 in 5 h = 1 per hour
        self.runs("opencode", 2)  # 2 in 1 h = 2 per hour
        got = roleseats.lru(self.d, "builder", ["b", "a"], plat)
        self.assertEqual(got, ["a", "b"])  # claude-code has more headroom although it has more runs

    def test_tie_by_lru(self):
        rolerotation.mark_used(self.d, "builder", ["opencode"])
        rolerotation.mark_used(self.d, "builder", ["claude-code"])
        self.assertEqual(roleseats.lru(self.d, "builder", ["a", "b"], plat), ["b", "a"])  # no runs: the helper seated longest ago first
        self.assertEqual(roleseats.lru(self.d, "builder", ["c", "b", "a"], plat), ["c", "b", "a"])  # never seated first, then lru

    def test_returned_helper_sorts_first(self):
        self.runs("claude-code", 9)
        self.runs("opencode", 1)
        headroom.reset(self.d, "claude-code", until=self.now - 1, now=self.now - 1)
        self.assertEqual(roleseats.lru(self.d, "tester", ["b", "a"], plat)[0], "a")

    def test_reserve_with_three_helpers(self):
        self.runs("claude-code", 10)  # the most used, but the longest window: lowest rate
        self.runs("opencode", 6)
        self.runs("grok", 1)
        got = roleseats.lru(self.d, "builder", ["a", "b", "c"], plat)
        self.assertEqual(got[-1], "a")
        self.assertEqual(got[0], "c")
        self.assertEqual(headroom.kept_lines(self.d, 0), [headroom.LINE_KEPT % ("claude-code", 10)])

    def test_reserve_is_soft_and_needs_three(self):
        self.runs("claude-code", 10)
        self.runs("opencode", 1)
        got = roleseats.lru(self.d, "builder", ["a", "b"], plat)
        self.assertEqual(sorted(got), ["a", "b"])
        self.assertEqual(roleseats.lru(self.d, "builder", ["a"], plat), ["a"])  # a single one is drawn
        self.assertEqual(headroom.kept_lines(self.d, 0), [])
        # three helpers with near equal counts: no reserve
        self.runs("grok", 9)
        self.runs("opencode", 8)
        self.assertEqual(headroom.order(self.d, ["claude-code", "opencode", "grok"], {})[1], None)

    def test_same_helper_names_stay_together(self):
        self.runs("opencode", 3)
        self.assertEqual(roleseats.lru(self.d, "guide", ["b", "a", "c"], lambda n: {"a": "claude-code", "b": "opencode", "c": "claude-code"}[n])[:2], ["a", "c"])

    def test_limit_marks_out_as_before_and_resets(self):
        self.runs("claude-code", 5)
        t = int(self.now)
        self.assertTrue(modelturn.note_helper_limit(self.d, "claude-code", text="try again in 2 hours", now=t))
        self.assertIn("claude-code", roleseats.helpers_out(self.d, now=t + 1))
        self.assertEqual(headroom.used(self.d, "claude-code", t + 2 * H + 10), 0)
        self.assertTrue(modelturn.note_usage_limit(self.d, "x", "2026-12-23", platform="grok", text="", now=t))
        self.assertIn("x", roleseats.out_today_names(self.d, now=t + 1))

    def test_nothing_refused_by_the_estimate(self):
        self.runs("claude-code", 150)
        self.assertEqual(roleseats.lru(self.d, "builder", ["a"], plat), ["a"])
        self.assertEqual(headroom.used(self.d, "claude-code", self.now), 150)

    def test_month_window_span(self):
        self.assertEqual(headroom.span_s("copilot"), 30 * 86400)
        self.assertEqual(headroom.span_s("claude-code"), limitwindows.window_s("claude-code"))


if __name__ == "__main__":
    unittest.main()
