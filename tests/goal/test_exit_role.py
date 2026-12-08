"""F2 of G-0012: the tester of G-0012 exited 1 after its calls were refused, and the task was reported as `failed (builder: agent_exit_2)`.
A failing exit of the tester or of the guide's check is now named by its role: `failed (tester)` or `failed (check)`. The builder's
causes, a timeout, a budget stop and a config exit are unchanged."""
import re
import unittest
from pathlib import Path

from umwayi import goalpacket as gp
from umwayi import goalrun as gr


class ExitRoleTests(unittest.TestCase):
    def test_a_failing_tester_or_check_exit_names_its_role(self):
        for role in ("tester", "check"):
            for code in (2, 1, -9, None):
                with self.subTest(role=role, code=code):
                    self.assertEqual(gp.reason_for(gr.cause_of_exit(code, role=role)), ("failed", role))

    def test_the_builder_and_the_shared_causes_are_unchanged(self):
        self.assertEqual(gr.cause_of_exit(2), "agent_exit_2")
        self.assertEqual(gr.cause_of_exit(1), "agent_exit_nonzero")
        for role in ("builder", "tester", "check"):
            with self.subTest(role=role):
                self.assertEqual(gr.cause_of_exit(3, role=role), "agent_exit_3")
                self.assertEqual(gr.cause_of_exit(64, role=role), "agent_exit_64")
                self.assertEqual(gr.cause_of_exit(2, saw_timeout=True, role=role), "agent_timeout")
                self.assertEqual(gr.cause_of_exit(3, saw_budget=True, role=role), "task_budget_spent")

    def test_the_new_reasons_are_failed_reasons_and_every_new_cause_is_in_the_table(self):
        self.assertIn("tester", gp.REASONS["failed"])
        self.assertIn("check", gp.REASONS["failed"])
        for cause in ("tester_exit_2", "tester_exit_nonzero", "check_exit_2", "check_exit_nonzero"):
            self.assertIn(cause, gp.CAUSES)

    def test_the_tester_and_the_check_pass_their_role(self):
        src = Path(gr.__file__).read_text(encoding="utf-8")
        tester = src.split("    def tester_run(self):", 1)[1].split("    def check_run(self):", 1)[0]
        check = src.split("    def check_run(self):", 1)[1].split("def _feed(", 1)[0]
        self.assertEqual(re.findall(r"self\.after_exit\(res[^)]*\)", tester), ['self.after_exit(res, "tester")'])
        self.assertEqual(re.findall(r"self\.after_exit\(res[^)]*\)", check), ['self.after_exit(res, "check")'])


if __name__ == "__main__":
    unittest.main()
