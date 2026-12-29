"""n14: tools/runclock.py moves the clock and so catches a planted date bomb."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

BOMB = (
    "import unittest\n"
    "from datetime import date\n\n\n"
    "class Bomb(unittest.TestCase):\n"
    "    def test_deadline(self):\n"
    "        self.assertLess(date.today().isoformat(), '2026-12-31')\n\n\n"
    "class Fixed(unittest.TestCase):\n"
    "    def test_fixed_argument(self):\n"
    "        self.assertEqual(date(2026, 12, 29).isoformat(), '2026-12-29')\n"
)
CLOCK = (
    "import time, unittest\n"
    "from datetime import datetime\n\n\n"
    "class Clock(unittest.TestCase):\n"
    "    def test_year(self):\n"
    "        self.assertEqual(time.strftime('%Y'), '2027')\n"
    "        self.assertEqual(time.gmtime().tm_year, 2027)\n"
    "        self.assertEqual(datetime.utcnow().year, 2027)\n"
    "        self.assertEqual(datetime.now().year, 2027)\n"
    "        self.assertGreater(time.time(), 1798000000)\n"
)


def run(day, module, tmp):
    env = dict(os.environ, PYTHONPATH=tmp, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "tools.runclock", day, module], cwd=str(REPO), env=env,
                          capture_output=True, text=True, timeout=120)


class RunClockTest(unittest.TestCase):
    def test_planted_bomb_passes_before_and_fails_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "n14_bomb_mod.py").write_text(BOMB, encoding="utf-8")
            before = run("2026-12-29", "n14_bomb_mod", tmp)
            after = run("2027-02-15", "n14_bomb_mod", tmp)
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertNotEqual(after.returncode, 0)
        self.assertIn("test_deadline", after.stderr)
        self.assertNotIn("test_fixed_argument", after.stderr)

    def test_all_clock_functions_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "n14_clock_mod.py").write_text(CLOCK, encoding="utf-8")
            res = run("2027-01-02", "n14_clock_mod", tmp)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_several_dates_report_each_and_fail_if_one_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "n14_bomb_mod.py").write_text(BOMB, encoding="utf-8")
            res = run("2026-12-29,2027-02-15", "n14_bomb_mod", tmp)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("runclock 2026-12-29 n14_bomb_mod exit 0", res.stdout)
        self.assertIn("runclock 2027-02-15 n14_bomb_mod exit 1", res.stdout)


if __name__ == "__main__":
    unittest.main()
