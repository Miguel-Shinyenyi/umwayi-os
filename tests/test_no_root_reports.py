"""No build reports at the repository root.

Our reports live outside the repository. A file named MUSE-REPORT*.md
tracked at the repository root is a leftover and fails this test.
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class NoRootReportsTests(unittest.TestCase):
    def test_no_muse_report_is_tracked_at_the_root(self):
        found = subprocess.run(["git", "ls-files", "MUSE-REPORT*.md"],
                               cwd=REPO, capture_output=True, text=True, check=True)
        tracked = [line for line in found.stdout.splitlines() if line and "/" not in line]
        self.assertEqual(tracked, [])


if __name__ == "__main__":
    unittest.main()
