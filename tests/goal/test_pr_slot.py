"""A pull request from outside does not hold the publish slot of umwayi-os (owner, 2026-12-11)."""
import json
import unittest
from unittest import mock

from umwayi import goalpr


class SlotTests(unittest.TestCase):
    def numbers(self, rows):
        with mock.patch.object(goalpr.shutil, "which", lambda name: "/usr/bin/gh"), \
                mock.patch.object(goalpr, "_gh", lambda argv: (0, json.dumps(rows).encode())):
            return goalpr.open_numbers("owner/project")

    def test_an_outside_pull_request_does_not_count(self):
        self.assertEqual(self.numbers([{"number": 2, "headRefName": "fix/by-hand"}]), [])

    def test_a_pull_request_of_umwayi_counts_beside_an_outside_one(self):
        rows = [{"number": 2, "headRefName": "fix/by-hand"}, {"number": 3, "headRefName": "umwayi/g-0001-t-01"}]
        self.assertEqual(self.numbers(rows), [3])

    def test_a_pull_request_with_no_readable_head_counts(self):
        self.assertEqual(self.numbers([{"number": 4}, {"number": 5, "headRefName": ""}]), [4, 5])

    def test_the_head_is_asked_for(self):
        self.assertIn("number,headRefName", goalpr.list_argv("/usr/bin/gh", "owner/project"))


if __name__ == "__main__":
    unittest.main()
