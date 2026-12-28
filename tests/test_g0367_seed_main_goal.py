"""G-0367: a seeded main goal goes through main goal creation, after the helpers got the context and the code map."""
from __future__ import annotations

import hashlib
import tempfile
import re
import unittest
from pathlib import Path

from deploy import seedgoal


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lines = []
        self.calls = []

    def goal(self, text="Make a toy.\n"):
        (self.root / "main-goal.md").write_text(text, encoding="utf-8")

    def warm(self, words=("ran", "skipped")):
        def run(root, out=print):
            self.calls.append("warm")
            return list(words)
        return run

    def grow(self, stopped=""):
        def run(root, guide, judges, day, out=print):
            self.calls.append(("grow", guide, tuple(judges)))
            return {"stopped": stopped}
        return run

    def seat(self, guides=("g",), panel=("g", "a", "b"), source="agents"):
        return lambda root, a, b, c: (list(guides), list(panel), source)

    def step(self, **kw):
        kw.setdefault("warm", self.warm())
        kw.setdefault("grow", self.grow())
        kw.setdefault("resolve", self.seat())
        kw.setdefault("environ", {"UMWAYI_SEED_GOAL": "1"})
        return seedgoal.step(self.root, out=self.lines.append, today="2026-12-20", **kw)


class MarkTests(Base):
    def test_a_changed_main_goal_writes_a_marker_with_the_sha_and_no_text(self):
        self.goal("Secret sounding words.\n")
        self.assertEqual(seedgoal.mark(self.root), sha("Secret sounding words.\n"))
        marker = (self.root / seedgoal.MARK).read_text()
        self.assertNotIn("Secret", marker)
        self.assertEqual(marker.strip(), sha("Secret sounding words.\n"))

    def test_the_same_text_that_was_pushed_writes_no_marker(self):
        self.goal()
        self.assertEqual(self.step(), "none")
        seedgoal.mark(self.root)
        self.assertEqual(self.step(), "pushed")
        self.assertIsNone(seedgoal.mark(self.root))
        self.assertFalse((self.root / seedgoal.MARK).exists())

    def test_no_main_goal_file_writes_no_marker(self):
        self.assertIsNone(seedgoal.mark(self.root))


class StepTests(Base):
    def test_no_marker_does_nothing(self):
        self.goal()
        self.assertEqual(self.step(), "none")
        self.assertEqual(self.calls, [])

    def test_helpers_are_warmed_before_the_grow_pass_and_the_marker_goes(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(), "pushed")
        self.assertEqual(self.calls[0], "warm")
        self.assertEqual(self.calls[1], ("grow", "g", ("a", "b")))
        self.assertFalse((self.root / seedgoal.MARK).exists())
        self.assertTrue(any(line.startswith("Orientation: warmed 1, skipped 1") for line in self.lines))
        self.assertIn(seedgoal.LINE_PUSHED % sha("Make a toy.\n")[:8], self.lines)

    def test_a_busy_helper_is_counted_as_skipped_and_the_push_goes_on(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(warm=self.warm(("ran", "skipped", "skipped"))), "pushed")
        self.assertTrue(any("skipped 2" in line for line in self.lines))

    def test_the_same_sha_is_never_pushed_twice(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(), "pushed")
        (self.root / seedgoal.MARK).write_text(sha("Make a toy.\n") + "\n")  # a stale marker for the same text
        self.calls.clear()
        self.assertEqual(self.step(), "same")
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / seedgoal.MARK).exists())

    def test_a_creation_fault_keeps_the_marker_and_prints_one_line(self):
        self.goal()
        seedgoal.mark(self.root)

        def boom(*a, **k):
            raise RuntimeError("no")
        self.assertEqual(self.step(grow=boom), "failed")
        self.assertTrue((self.root / seedgoal.MARK).exists())
        self.assertFalse((self.root / seedgoal.PUSHED).exists())
        failed = [line for line in self.lines if line.startswith("Main goal: the seeded main goal was not pushed")]
        self.assertEqual(len(failed), 1)

    def test_a_grow_pass_that_stopped_keeps_the_marker(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(grow=self.grow("locked")), "failed")
        self.assertTrue((self.root / seedgoal.MARK).exists())

    def test_a_project_with_no_guide_and_two_judges_keeps_the_marker_and_warms_nobody(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(resolve=self.seat(guides=("g",), panel=("g", "a"))), "no_panel")
        self.assertEqual(self.calls, [])
        self.assertTrue((self.root / seedgoal.MARK).exists())
        self.assertEqual(len([x for x in self.lines if x.startswith("Main goal:")]), 1)

    def test_a_changed_text_after_a_push_is_pushed_again(self):
        self.goal("one\n")
        seedgoal.mark(self.root)
        self.step()
        self.goal("two\n")
        self.assertEqual(seedgoal.mark(self.root), sha("two\n"))
        self.assertEqual(self.step(), "pushed")

    def test_the_off_word_does_nothing_and_keeps_the_marker(self):
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(environ={"UMWAYI_SEED_GOAL": "0"}), "none")
        self.assertTrue((self.root / seedgoal.MARK).exists())

    def test_unset_means_off_and_keeps_the_marker(self):  # G-0375: the owner turns the step on
        self.goal()
        seedgoal.mark(self.root)
        self.assertEqual(self.step(environ={}), "none")
        self.assertTrue((self.root / seedgoal.MARK).exists())

    def test_no_line_holds_the_main_goal_text(self):
        self.goal("Private plan words.\n")
        seedgoal.mark(self.root)
        self.step()
        self.assertFalse(any("Private" in line for line in self.lines))


class WiringTests(unittest.TestCase):
    def test_the_driver_pushes_before_boot(self):
        text = (Path(__file__).resolve().parents[1] / "deploy" / "driver.py").read_text()
        # G-0723a: in finish mode the two calls sit under `if not finishing:`, so the indent is not pinned
        boot = re.search(r"self\.boot_first_goal\(\)\n\s+self\.ask_main_goal\(\)", text)
        self.assertIsNotNone(boot)
        self.assertLess(text.index("self.push_seeded_main_goal()"), boot.start())

    def test_the_seed_marks_instead_of_saying_the_helpers_are_not_warmed(self):
        text = (Path(__file__).resolve().parents[1] / "deploy" / "seed.py").read_text()
        self.assertIn("seedgoal.mark(root)", text)
        self.assertNotIn("does not warm them", text)

    def test_the_new_file_starts_no_process(self):
        text = (Path(__file__).resolve().parents[1] / "deploy" / "seedgoal.py").read_text()
        self.assertNotIn("import subprocess", text)


if __name__ == "__main__":
    unittest.main()
