"""G-M0040: the remeasure path end to end, from shard reports to mean times to a balanced assignment.

The shard reports are synthetic. `times` reads them and writes the mean seconds map. Files that no report measured
keep the seconds they had in the old assignment, so the input for `balance` is the measured means together with
those old seconds. `balance` writes the assignment, and `check-balance` and `rebalance` prove it is a fixed point.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEST_BODY = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"

SHARDS = 3
OLD_AVERAGE = 12.0
HEAVY = "tests/test_heavy.py"
UNMEASURED = "tests/test_unmeasured.py"
FILES = {
    "tests/test_a.py": 1,
    "tests/test_b.py": 1,
    "tests/test_c.py": 1,
    "tests/test_d.py": 1,
    "tests/test_e.py": 1,
    HEAVY: 1,
    UNMEASURED: 1,
}
OLD_SECONDS = {
    "tests/test_a.py": 11.4,
    "tests/test_b.py": 11.4,
    "tests/test_c.py": 11.4,
    "tests/test_d.py": 11.4,
    "tests/test_e.py": 11.4,
    HEAVY: OLD_AVERAGE,
    UNMEASURED: 15.0,
}
OLD_SHARDS = {
    "tests/test_a.py": 2,
    "tests/test_b.py": 3,
    "tests/test_c.py": 1,
    "tests/test_d.py": 1,
    "tests/test_e.py": 3,
    HEAVY: 2,
    UNMEASURED: 3,
}
# Two reports measured the heavy file; its mean is (28 + 32) / 2 = 30. No report measured UNMEASURED.
REPORTS = {
    "report-3.10-1.json": {"tests/test_c.py": 4.0, "tests/test_d.py": 5.0},
    "report-3.10-2.json": {HEAVY: 28.0, "tests/test_a.py": 2.0},
    "report-3.10-3.json": {"tests/test_b.py": 3.0, "tests/test_e.py": 6.0},
    "report-3.13-2.json": {HEAVY: 32.0, "tests/test_a.py": 2.0},
    "report-3.13-3.json": {"tests/test_b.py": 3.0, "tests/test_e.py": 6.0},
}


def run_cli(cwd, *args):
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("CI_PLAN", None)
    return subprocess.run([sys.executable, "-m", "tools.ci_shards", *args], cwd=cwd, capture_output=True, text=True,
                          env=env, timeout=120)


def shard_totals(data):
    totals = {k: 0.0 for k in range(1, data["shards"] + 1)}
    for entry in data["files"].values():
        totals[entry["shard"]] += entry["seconds"]
    return totals


class RemeasurePathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-remeasure-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("")
        for name in FILES:
            (self.root / name).write_text(TEST_BODY)
        old = {"shards": SHARDS,
               "files": {f: {"shard": OLD_SHARDS[f], "seconds": OLD_SECONDS[f]} for f in sorted(FILES)}}
        self.old = old
        self.assign = self.root / "assign.json"
        self.assign.write_text(json.dumps(old, indent=1, sort_keys=True) + "\n")
        self.reports = self.root / "reports"
        self.reports.mkdir()
        for name, seconds in REPORTS.items():
            rep = {"schema": 1, "python": name.split("-")[1], "shard": int(name.split("-")[2].split(".")[0]),
                   "ok": True, "seconds": seconds}
            (self.reports / name).write_text(json.dumps(rep))

    def times(self, out_name="times.json"):
        out = self.root / out_name
        r = run_cli(self.root, "times", "--reports", str(self.reports), "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, json.loads(out.read_text())

    def remeasure_times(self):
        measured_file, measured = self.times()
        unmeasured = set(FILES) - set(measured)
        self.assertEqual(unmeasured, {UNMEASURED})
        combined = {f: measured.get(f, OLD_SECONDS[f]) for f in FILES}
        out = self.root / "remeasure-times.json"
        out.write_text(json.dumps(combined, indent=1, sort_keys=True) + "\n")
        return out, measured_file, measured, combined

    def balanced(self, source="assign.json", target="balanced.json"):
        times_path, _, _, combined = self.remeasure_times()
        out = self.root / target
        r = run_cli(self.root, "balance", "--times", str(times_path), "--shards", str(SHARDS),
                    "--root", str(self.root), "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, json.loads(out.read_text()), combined

    def test_times_turns_shard_reports_into_mean_seconds_with_the_heavy_time(self):
        times_file, times = self.times()
        self.assertEqual(times[HEAVY], 30.0)
        average = sum(times.values()) / len(times)
        self.assertGreater(times[HEAVY], average)
        self.assertGreater(times[HEAVY], OLD_AVERAGE)
        self.assertNotIn(UNMEASURED, times)
        self.assertEqual(times, {
            "tests/test_a.py": 2.0,
            "tests/test_b.py": 3.0,
            "tests/test_c.py": 4.0,
            "tests/test_d.py": 5.0,
            "tests/test_e.py": 6.0,
            HEAVY: 30.0,
        })
        r = run_cli(self.root, "times", "--reports", str(self.reports), "--out", str(self.root / "again.json"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("6 test files from 5 reports", r.stdout)
        self.assertTrue(times_file.is_file())

    def test_balance_moves_the_heavy_file_and_makes_the_heaviest_shard_lighter(self):
        out, data, _ = self.balanced()
        old_totals = shard_totals(self.old)
        new_totals = shard_totals(data)
        self.assertEqual(max(old_totals.values()), 37.8)
        self.assertEqual(max(new_totals.values()), 30.0)
        self.assertLess(max(new_totals.values()), max(old_totals.values()))
        self.assertNotEqual(data["files"][HEAVY]["shard"], self.old["files"][HEAVY]["shard"])
        self.assertEqual(data["files"][HEAVY]["shard"], 1)
        self.assertEqual(data["files"][HEAVY]["seconds"], 30.0)
        self.assertTrue(out.is_file())

    def test_the_balanced_assignment_is_a_fixed_point_and_rebalance_does_nothing(self):
        out, data, combined = self.balanced()
        first = out.read_bytes()
        times_path, _, _, _ = self.remeasure_times()
        again = self.root / "balanced-again.json"
        r = run_cli(self.root, "balance", "--times", str(times_path), "--shards", str(SHARDS),
                    "--root", str(self.root), "--out", str(again))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(again.read_bytes(), first)
        r = run_cli(self.root, "check-balance", "--assignments", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "ci_shards: the assignment is balanced")
        r = run_cli(self.root, "rebalance", "--assignments", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "ci_shards: nothing to rebalance")
        self.assertEqual(out.read_bytes(), first)
        self.assertEqual(set(data["files"]), set(combined))

    def test_an_unmeasured_file_keeps_its_old_seconds_and_stays_in_one_shard(self):
        _, measured_file, measured, combined = self.remeasure_times()
        self.assertNotIn(UNMEASURED, measured)
        self.assertEqual(combined[UNMEASURED], OLD_SECONDS[UNMEASURED])
        self.assertEqual(OLD_SECONDS[UNMEASURED], 15.0)
        times_path = self.root / "remeasure-times.json"
        out = self.root / "balanced.json"
        r = run_cli(self.root, "balance", "--times", str(times_path), "--shards", str(SHARDS),
                    "--root", str(self.root), "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        files = json.loads(out.read_text())["files"]
        self.assertEqual(set(files), set(FILES))
        self.assertEqual(files[UNMEASURED]["seconds"], 15.0)
        self.assertIn(files[UNMEASURED]["shard"], range(1, SHARDS + 1))
        r = run_cli(self.root, "check", "--assignments", str(out), "--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "ci_shards: every test file is in exactly one shard")
        self.assertTrue(measured_file.is_file())


if __name__ == "__main__":
    unittest.main()
