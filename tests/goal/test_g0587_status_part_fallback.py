"""G-0587 (e2e 22, G-M0087 T-01): the helper did the real change and left the status part missing or invalid, and the task failed. A
status part holds only what umwayi knows, so umwayi writes it (the way towncrier and release-please make their entries) when every
other check of the scope check passed."""
import subprocess
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalcommit, goaldocs, goalrun as gr

LINE = "the status part was missing; umwayi wrote it from its own facts"


class TextTests(unittest.TestCase):
    def test_the_text_is_read_by_the_reader_and_holds_no_helper_text(self):
        for n in (0, 1, 2, 30):
            text = goalcommit.status_part_text("2026-12-24", "G-M0087", "T-01", n)
            part = goaldocs.read_status_part("G-M0087-T-01.md", text.encode("utf-8"))
            self.assertEqual((part.pr, part.tests, part.text), ("none", "none", ""))
            self.assertIn("G-M0087 T-01", part.what)

    def test_a_bad_path_writes_nothing(self):
        with mock.patch.object(goalcommit.gg, "check_path", lambda root, w: "/w/t"), \
                mock.patch.object(goalcommit, "_git", side_effect=AssertionError("git must not run")):
            for rel in ("../x.md", "/abs.md", "a/../b.md", ".git/x"):
                self.assertFalse(goalcommit.write_status_part("/r", "/w/t", "umwayi/g-0001-t-01", rel, "x\n"), rel)


class FallbackTests(StartCase):
    def go(self, status, files=None):
        goal = self.approved(1)
        steps = rs.builder_steps(goal, "T-01", status=status, files=files)
        seen = []
        with mock.patch.object(gr._Run, "say", lambda self, text: seen.append(text)):
            out = self.run_task(goal, "T-01", [{"steps": steps, "spend": 5}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}])
        return goal, out, seen

    def part_on_branch(self, goal):
        return subprocess.run(["git", "-C", str(self.root), "show", f"refs/heads/umwayi/{goal.lower()}-t-01:docs-parts/status-log/{goal}-T-01.md"],
                              capture_output=True, text=True).stdout

    def test_a_missing_part_is_written_by_umwayi_and_the_task_goes_on(self):
        goal, out, seen = self.go(None)
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        self.assertEqual(len([t for t in seen if LINE in t]), 1, seen)
        goaldocs.read_status_part(f"{goal}-T-01.md", self.part_on_branch(goal).encode("utf-8"))
        who = subprocess.run(["git", "-C", str(self.root), "log", "-1", "--format=%an|%s", f"refs/heads/umwayi/{goal.lower()}-t-01"],
                             capture_output=True, text=True).stdout.strip()
        self.assertTrue(who.startswith("umwayi-os supervisor|umwayi-os supervisor: the status part of"), who)

    def test_an_invalid_part_is_replaced_and_no_helper_text_is_kept(self):
        goal, out, seen = self.go("what: no date line here\nHelper words that must not stay.\n")
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.assertNotIn("Helper words", self.part_on_branch(goal))

    def test_a_good_part_is_left_alone_and_no_line_is_said(self):
        goal, out, seen = self.go(rs.STATUS_PART)
        self.assertEqual(out.state, "in review", out)
        self.assertEqual([t for t in seen if LINE in t], [])
        self.assertEqual(self.part_on_branch(goal), rs.STATUS_PART)

    def test_a_file_outside_the_packet_still_fails_with_no_part(self):
        goal, out, seen = self.go(None, files={"umwayi/other.py": "x\n"})
        self.assertEqual((out.exit, out.state, out.reason), (2, "failed", "scope"), out)
        self.assertEqual([t for t in seen if LINE in t], [])

    def test_when_umwayi_cannot_write_it_the_task_fails_with_the_missing_line(self):
        with mock.patch.object(goalcommit, "write_status_part", lambda *a: False):
            goal, out, seen = self.go(None)
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "outcome", "status_file_missing"), out)


if __name__ == "__main__":
    unittest.main()
