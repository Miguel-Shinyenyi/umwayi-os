"""Muse try 7, step Opt-9: the ratchet on the bare `origin/main` string.

`docs/any-host-map.md` lists every file that names the default setup.
This test pins the `origin/main` count of each `umwayi/goal*.py` file
from that map. A new bare use in those files fails the test, and the
count per listed file may only go down as later builds replace the
names with the `umwayi.json` keys. Standard library only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# Script-produced counts of the bare string `origin/main` per file.
BASELINE = {
    "goal.py": 11,
    "goalcombine.py": 2,
    "goalcommit.py": 3,
    "goalconflict.py": 3,
    "goalgit.py": 19,  # 17 static table words plus the 2 _substitute match lines, which resolve every use at run time
    "goallog.py": 2,
    "goalloop.py": 14,
    "goalpush.py": 19,
    "goalrun.py": 6,
    "goalstate.py": 1,
    "goalsync.py": 13,
}


def count_origin_main(path: Path) -> int:
    return path.read_text(encoding="utf-8").count("origin/main")


class RatchetTests(unittest.TestCase):
    def test_no_new_bare_origin_main_in_goal_files(self):
        over = {}
        for path in sorted((REPO / "umwayi").glob("goal*.py")):
            if not path.is_file():
                continue
            found = count_origin_main(path)
            allowed = BASELINE.get(path.name, 0)
            if found > allowed:
                over[path.name] = (found, allowed)
        self.assertEqual(over, {}, f"new bare origin/main uses: {over}")


if __name__ == "__main__":
    unittest.main()
