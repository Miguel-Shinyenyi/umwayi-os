"""Q-1301: planner waste. Two refusals for owner files close the row whatever the files, a row whose tests and names are already in the
tree is closed with no plan, the off-module line is said once, a long defined list is a count, and the queue decision wording."""
from pathlib import Path
from unittest import mock

from tests.test_g0600_plan_refusal_file import PROT, RULED, Park
from umwayi import goal as gl, goalrun as gr, planfiles, queuedecide, refusalnote, roundloop, taskqueue


class OwnerFile(Park):
    def test_protected_then_ruled_closes_after_two_and_names_the_file(self):
        self.refused_goal("protected", refusalnote.describe("claude-guide", "claude-code", "protected", detail=refusalnote.protected_words(PROT)))
        self.assertEqual(gl._next_row(self.ctx()).id, self.row)
        self.refused_goal("ruled", refusalnote.describe("claude-guide", "claude-code", "ruled", detail=refusalnote.ruled_words(RULED)))
        self.assertIsNone(gl._next_row(self.ctx()))
        self.assertIn(roundloop.discard_line(self.row, 2, roundloop.OWNER_FILE_WORD), self.said)
        self.assertIn(f"Goal creation: row {self.row} needs an owner file: tools/ci_map.py", self.said)

    def test_one_owner_file_refusal_then_another_kind_keeps_going(self):
        self.refused_goal("protected", refusalnote.describe("claude-guide", "claude-code", "protected", detail=refusalnote.protected_words(PROT)))
        self.refused_goal("unclear", refusalnote.describe("claude-guide", "claude-code", "unclear"))
        self.assertEqual(gl._next_row(self.ctx()).id, self.row)

    def test_owner_file_reads_the_entry_and_the_file(self):
        self.assertEqual(refusalnote.owner_file(refusalnote.describe("a", "b", "protected", detail=refusalnote.protected_words(PROT))), "docs-parts/")
        self.assertEqual(refusalnote.owner_file(refusalnote.describe("a", "b", "ruled", detail=refusalnote.ruled_words(RULED))), "tools/ci_map.py")
        self.assertEqual(refusalnote.owner_file("nothing"), "")

    def test_the_planning_prompt_lists_the_protected_files(self):
        self.assertIn(".github/", gr.planning_prompt("Do it.", "0" * 16))


class AlreadyDone(Park):
    def test_a_row_naming_present_tests_and_names_closes_with_no_plan(self):
        Path(self.root, "tests").mkdir(exist_ok=True)
        Path(self.root, "tests", "test_fast.py").write_text("x = 1\n", encoding="utf-8")
        Path(self.root, "umwayi").mkdir(exist_ok=True)
        Path(self.root, "umwayi", "units.py").write_text("FAST_FAIL_S = 5\n", encoding="utf-8")
        row = taskqueue.add(self.root, "task", "Shadow: settle fast fails", "Use `FAST_FAIL_S`; test in tests/test_fast.py.", self.when).id
        self.said.clear()
        self.assertIn(self.row, [gl._next_row(self.ctx()).id])  # the older plain row is still planned first
        taskqueue.close(self.root, self.row, self.when, reason="x")
        self.assertIsNone(gl._next_row(self.ctx()))
        self.assertEqual({r.id: r for r in taskqueue.list_rows(self.root)}[row].status, "closed")
        self.assertTrue(any("is closed: already on main" in x for x in self.said), self.said)

    def test_a_missing_test_or_name_or_no_names_is_planned(self):
        r = Path(self.root)
        (r / "umwayi").mkdir(exist_ok=True)
        (r / "umwayi" / "units.py").write_text("FAST_FAIL_S = 5\n", encoding="utf-8")
        self.assertEqual(planfiles.already_done(r, "Use `FAST_FAIL_S`; tests/test_none.py"), "")
        self.assertEqual(planfiles.already_done(r, "Fix the thing in a file."), "")
        (r / "tests").mkdir(exist_ok=True)
        (r / "tests" / "test_a.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(planfiles.already_done(r, "`NOT_THERE_YET` in tests/test_a.py"), "")
        self.assertNotEqual(planfiles.already_done(r, "`FAST_FAIL_S` in tests/test_a.py"), "")


class Wording(Park):
    def test_off_module_line_is_said_once_per_count(self):
        gl._OFF_SAID.clear()
        ctx = self.ctx()
        for _ in range(3):
            gl._say_off_module(ctx, 208, "Shadow mode")
        gl._say_off_module(ctx, 209, "Shadow mode")
        self.assertEqual(len([x for x in self.said if "are not of module" in x]), 2)

    def test_recheck_is_singular_for_one(self):
        self.assertIn("after %d %s", queuedecide.LINE_RECOMMENDS)

    def test_a_never_panel_row_told_to_the_owner_gives_its_cause_not_a_fake_count(self):
        row = taskqueue.add(self.root, "decision", "Spend money on x", "Pay it.", self.when)
        queuedecide.bump(self.root, row.id)
        for _ in range(queuedecide.MAX_RECHECKS):
            queuedecide.bump(self.root, row.id)
        lines = queuedecide.owner_lines(self.root)
        self.assertTrue(lines and "never-panel" in lines[0] and "rechecks used" not in lines[0], lines)
