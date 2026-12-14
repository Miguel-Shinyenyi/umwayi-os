"""G-0187 T-01: the planning prompt states the per task context limit in kilobytes and lists each file that the owner's
text names with its size, so the guide can count before it names a context.

The prompt is the real one, built by `goalrun.planning_prompt`; the last class runs it through `goal start`. Standard
library only.
"""

import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goalpacket as gp
from umwayi import goalrun as gr

NONCE = "0123456789abcdef"
SIZES = {"umwayi/goalrun.py": 250 * 1024, "docs/goals.md": 1025, "umwayi/one.py": 1, "umwayi/empty.py": 0,
         "secret/key.txt": 40}


def named(text):
    return gr.named_file_sizes(text, SIZES.get, lambda rel: rel.startswith("secret/"))


class LimitTests(unittest.TestCase):
    def test_the_prompt_states_the_limit_of_one_task_in_kilobytes(self):
        self.assertIn("The context of one task is at most 12 files and 200 KB in all",
                      gr.planning_prompt("Make the thing.", NONCE))

    def test_the_limit_shown_is_the_one_the_plan_check_uses(self):
        with mock.patch.object(gp, "MAX_CONTEXT_BYTES", 300 * 1024):
            text = gr.planning_prompt("Make the thing.", NONCE, sizes=["- a.py: 1 KB"])
        self.assertIn("300 KB in all", text)
        self.assertIn("300 KB context limit", text)


class NamedFileTests(unittest.TestCase):
    def test_each_named_file_is_listed_with_its_size_rounded_up(self):
        self.assertEqual(named("Change umwayi/goalrun.py, `docs/goals.md`, (umwayi/one.py) and umwayi/empty.py."),
                         ["- umwayi/goalrun.py: 250 KB", "- docs/goals.md: 2 KB", "- umwayi/one.py: 1 KB",
                          "- umwayi/empty.py: 0 KB"])

    def test_a_file_named_twice_is_listed_once(self):
        self.assertEqual(named("Read umwayi/one.py then ./umwayi/one.py."), ["- umwayi/one.py: 1 KB"])

    def test_a_missing_private_or_outside_path_gives_no_line(self):
        self.assertEqual(named("Change umwayi/none.py, secret/key.txt, ./secret//key.txt, ../docs/goals.md and "
                               "/docs/goals.md now."), [])

    def test_the_lines_come_before_the_owner_text_and_the_nonce_stays_last(self):
        text = gr.planning_prompt("Make the thing.", NONCE, sizes=["- a.py: 1 KB", "- b.py: 2 KB"])
        self.assertLess(text.index("- a.py: 1 KB\n- b.py: 2 KB\n"), text.index("-----BEGIN OWNER TEXT-----"))
        self.assertTrue(text.endswith("Nonce: " + NONCE + "\n"))

    def test_with_no_named_file_there_is_no_list(self):
        self.assertNotIn("Size of each file", gr.planning_prompt("Make the thing.", NONCE))


class RunTests(cs.CmdCase):
    def test_goal_start_gives_the_guide_the_size_of_a_file_the_goal_names(self):
        seen, real = [], gr.planning_prompt

        def spy(*a, **k):
            seen.append(real(*a, **k))
            return seen[-1]

        goal = "Change the words of umwayi/notes.md in small safe steps."
        with mock.patch.object(gr, "planning_prompt", spy):
            code = self.call("start", goal, "claude-guide", 20, scripts=[{"steps": [cs.plan_line()], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        self.assertIn("- umwayi/notes.md: 1 KB\n", seen[-1])


if __name__ == "__main__":
    unittest.main()
