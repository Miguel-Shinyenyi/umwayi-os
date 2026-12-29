"""N44 (audit 6).

R1: an old guessed month end return time (the last second of a UTC month) kept in a mark file reads as at most one day away; stated times stay.
R2: a closed task branch that never changed a listed file is no proof that the work is on main (the auditor's scratch repo case).
"""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from tests.test_n43_closed_pr_content import FILES, ContentProof
from tests.test_n40_closed_pr_parked import TASK
from umwayi import goal as gl, goalgit as gg, goalpacket as gp, limitwindows, roleseats

NOW = 1798563600  # 2026-12-29 17:00:00 UTC
WRITTEN = NOW - 3600  # the file was last written an hour before the reads
CAP = WRITTEN + 86400  # a guessed mark ends one day after that
MONTH_GUESS = 1798761599  # 2026-12-31 23:59:59 UTC, what the old MONTH guess wrote


class MonthGuess(unittest.TestCase):
    def put(self, rel, key, marks):
        root = Path(self.root)
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(json.dumps({"until": marks}), encoding="utf-8")
        os.utime(root / rel, (WRITTEN, WRITTEN))

    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_the_signature(self):
        self.assertTrue(limitwindows.is_month_guess(MONTH_GUESS))
        self.assertTrue(limitwindows.is_month_guess(NOW + limitwindows.window_s("copilot", NOW) - 1))  # what the old guess wrote
        for v in (NOW, NOW + 86400, 1798731120, 1798761598, 1798761600, 0, -1, None, True, "x"):
            self.assertFalse(limitwindows.is_month_guess(v), v)

    def test_a_legacy_month_mark_returns_within_a_day(self):
        self.put(roleseats.LIMIT_FILE, "names", {"u-copilot": MONTH_GUESS, "u-copilot-build": MONTH_GUESS})
        self.put(roleseats.PLATFORM_LIMIT_FILE, "names", {"copilot.any": MONTH_GUESS})
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names", NOW)["u-copilot"], CAP)
        self.assertEqual(roleseats.out_today(self.root, now=NOW), {"u-copilot", "u-copilot-build"})
        self.assertEqual(roleseats.out_today(self.root, now=CAP + 1), set())
        self.assertEqual(roleseats.read_until(self.root, roleseats.PLATFORM_LIMIT_FILE, "names", NOW)["copilot.any"], CAP)

    def test_the_helper_file_is_capped_too(self):
        self.put(roleseats.HELPER_FILE, "helpers", {"copilot": MONTH_GUESS})
        self.assertEqual(roleseats.helpers_out(self.root, now=NOW), {"copilot"})
        self.assertEqual(roleseats.helpers_out(self.root, now=CAP + 1), set())
        self.assertEqual(roleseats.helpers_out(self.root, now=CAP + 100000), set(), "the cap does not slide with the read time")

    def test_stated_times_stay(self):
        agy = 1798731120  # 2026-12-31 15:32 UTC
        droid = NOW - 3 * 3600 + 86400 + 0
        self.put(roleseats.LIMIT_FILE, "names", {"u-agy": agy, "u-droid": droid, "u-old": NOW - 5})
        got = roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names", NOW)
        self.assertEqual(got, {"u-agy": agy, "u-droid": droid, "u-old": NOW - 5})
        self.assertEqual(roleseats.out_today(self.root, now=NOW), {"u-agy", "u-droid"})

    def test_a_month_mark_in_the_past_stays_expired(self):
        self.put(roleseats.LIMIT_FILE, "names", {"u-x": 1796083199})  # 2026-11-30 23:59:59
        later = 1796083199 + 100
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names", later)["u-x"], 1796083199)
        self.assertEqual(roleseats.out_today(self.root, now=later), set())

    def test_reading_rewrites_nothing(self):
        self.put(roleseats.LIMIT_FILE, "names", {"u-copilot": MONTH_GUESS})
        path = Path(self.root) / roleseats.LIMIT_FILE
        before = path.read_bytes()
        roleseats.out_today(self.root, now=NOW)
        roleseats.return_time(self.root, "u-copilot", loaded=[], now=NOW)
        self.assertEqual(path.read_bytes(), before)

    def test_return_time_reads_the_cap(self):
        self.put(roleseats.LIMIT_FILE, "names", {"u-copilot": MONTH_GUESS})
        self.assertEqual(roleseats.return_time(self.root, "u-copilot", loaded=[], now=NOW), CAP)


class BranchMustChange(ContentProof):
    def test_a_branch_that_never_touched_the_files_is_no_proof(self):
        goal = self.build({f: "same\n" for f in FILES}, {})  # the auditor's case: branch tip equals main, listed files untouched
        got, said = self.run_step(goal)
        self.assertNotEqual(got[0], "answered_yes", got)
        self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_a_squash_merge_closes_it(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "new\n" for f in FILES})
        for f in FILES:  # main gets the same content by another commit (a squash)
            self.write(f, "new\n")
        self.git("commit", "-q", "-m", "squash")
        got, said = self.run_step(goal)
        self.assertEqual(got[0], "answered_yes")
        self.assertEqual(self.state(goal, TASK), "merged")

    def test_one_changed_file_is_enough(self):
        goal = self.build({f: "old\n" for f in FILES}, {FILES[0]: "new\n"})
        self.write(FILES[0], "new\n")
        self.git("commit", "-q", "-m", "squash")
        got, _ = self.run_step(goal)
        self.assertEqual(got[0], "answered_yes")

    def test_the_helper_reads(self):
        goal = self.build({f: "old\n" for f in FILES}, {FILES[0]: "new\n"})
        branch = gp.branch_name(goal, TASK)
        sha = self.git("rev-parse", "main")
        self.assertTrue(gg.branch_changed_file(self.root, branch, sha, FILES[0]))
        self.assertFalse(gg.branch_changed_file(self.root, branch, sha, FILES[1]))
        self.assertFalse(gg.branch_changed_file(self.root, branch, sha, "missing.py"))
        self.assertFalse(gg.branch_changed_file(self.root, "no-such-branch", sha, FILES[0]))
        self.assertFalse(gg.branch_changed_file(self.root, branch, sha, "../x"))
        self.git("branch", "-D", branch)
        self.assertFalse(gg.branch_changed_file(self.root, branch, sha, FILES[0]))


if __name__ == "__main__":
    unittest.main()
