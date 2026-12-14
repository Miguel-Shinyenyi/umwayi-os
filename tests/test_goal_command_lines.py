"""GOAL_COMMANDS in umwayi/cli.py is written one name per line, so adding a goal command only adds a line."""

import ast
import unittest
from pathlib import Path

from umwayi import cli

NAMES = ("start", "next", "show", "approve", "accept-plan", "run", "loop", "status", "answer", "merged", "stop", "report", "map",
         "publish", "fix", "sync")


def layout_problems(source: str) -> list[str]:
    """The names of GOAL_COMMANDS whose source line is not exactly the name and a comma."""
    found = [node.value for node in ast.parse(source).body
             if isinstance(node, ast.Assign)
             and [getattr(t, "id", None) for t in node.targets] == ["GOAL_COMMANDS"]]
    if len(found) != 1 or not isinstance(found[0], ast.Tuple) or not found[0].elts:
        raise AssertionError("expected one GOAL_COMMANDS tuple at the top level")
    lines = source.splitlines()
    return [e.value for e in found[0].elts
            if lines[e.lineno - 1].strip() != ast.get_source_segment(source, e) + ","]


class GoalCommandLines(unittest.TestCase):
    def test_same_names_in_the_same_order(self):
        self.assertEqual(cli.GOAL_COMMANDS, NAMES)

    def test_each_name_is_alone_on_its_line_with_a_comma(self):
        self.assertEqual(layout_problems(Path(cli.__file__).read_text(encoding="utf-8")), [])

    def test_the_check_accepts_one_name_per_line(self):
        self.assertEqual(layout_problems('GOAL_COMMANDS = (\n    "a",\n    "b",\n)\n'), [])

    def test_the_check_finds_two_names_on_one_line(self):
        self.assertEqual(layout_problems('GOAL_COMMANDS = (\n    "a", "b",\n    "c",\n)\n'), ["a", "b"])

    def test_the_check_finds_a_name_line_with_no_comma(self):
        self.assertEqual(layout_problems('GOAL_COMMANDS = (\n    "a",\n    "b"\n)\n'), ["b"])


if __name__ == "__main__":
    unittest.main()
