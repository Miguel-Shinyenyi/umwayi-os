"""F3 of G-0012: the date the goal test helpers write with is never behind the system date the commands use.

On 2026-12-08 between 00:00 and 03:00 Nairobi (UTC+3) the helpers wrote the UTC date (2026-12-07) after the commands had written the local
date (2026-12-08), the logbook refused the older entry, and 11 tests of tests/goal/test_status.py failed on main."""
import unittest
from datetime import datetime, timezone

from tests.goal import fakeroot
from umwayi import rules


class FakeDateTests(unittest.TestCase):
    def test_the_helper_date_is_not_behind_the_system_date(self):
        self.assertGreaterEqual(fakeroot.DATE, rules.system_today())

    def test_the_helper_date_is_not_behind_the_utc_date(self):
        self.assertGreaterEqual(fakeroot.DATE, datetime.now(timezone.utc).date().isoformat())


if __name__ == "__main__":
    unittest.main()
