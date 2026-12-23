"""Q-1233: every UMWAYI_ environment name read in umwayi/ or deploy/ is listed in docs/environment.md."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NAME = re.compile(r"(?<![A-Z_0-9])UMWAYI_[A-Z_0-9]+")


def names_in(folder: str) -> set:
    found = set()
    for path in (REPO / folder).rglob("*.py"):
        found.update(NAME.findall(path.read_text(encoding="utf-8")))
    return found


def listed() -> set:
    return set(NAME.findall((REPO / "docs" / "environment.md").read_text(encoding="utf-8")))


class EnvironmentDocTests(unittest.TestCase):
    def test_every_name_in_the_code_is_listed(self):
        in_code = names_in("umwayi") | names_in("deploy")
        self.assertTrue(in_code)
        missing = sorted(in_code - listed())
        self.assertEqual(missing, [], "docs/environment.md does not list: " + ", ".join(missing))

    def test_a_name_that_is_missing_is_named(self):
        self.assertIn("UMWAYI_NOT_A_REAL_NAME", sorted({"UMWAYI_NOT_A_REAL_NAME"} - listed()))


if __name__ == "__main__":
    unittest.main()
