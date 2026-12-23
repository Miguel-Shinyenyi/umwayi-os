"""G-0498 (guide review G-0369 of merged PR 547, points 2, 3 and 4): who can set the open budget mode, the gap feed cap
across slices with every cause word, and the one logbook line and one notice of a plan that the judges refused and the
panel stopped. Planted roots, no network, no helper."""
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, notify, panelstep
from tests import test_g0437_panel_answers_needs_you as t37
from tests.test_panel_approves import Case
from umwayi import budget, gapfeed, goalstate as gs, needsyou, taskqueue, units

REPO = Path(__file__).resolve().parents[1]
UNITS = "version: 1\nlimits:\n  per_run: 100\n  per_day: 500\n"
PLANTED = ("limits: {mode: open}", "limits:\n  mode: open", "mode: open", "UMWAYI_LIMITS_MODE=open")


class BudgetModeOwnerOnlyTests(Case):
    """Point 2: the one reader is units.load of the root's units.yaml; the only way to `open` is the owner's text in that file."""

    def write_units(self, extra=""):
        (self.root / "units.yaml").write_text(UNITS + extra, encoding="utf-8")

    def mode(self):
        return units.load(self.root, self.when).mode

    def test_the_shipped_copy_does_not_name_open(self):
        text = (REPO / "units.yaml").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^\s*mode:\s*open\b")
        parsed, problems = units.check_text(text, self.when, "0" * 64)
        self.assertEqual(problems, [])
        self.assertEqual(parsed.mode, units.CAPPED_MODE)

    def test_no_file_and_no_key_are_capped(self):
        self.assertEqual(self.mode(), units.CAPPED_MODE)
        self.write_units()
        self.assertEqual(self.mode(), units.CAPPED_MODE)
        self.assertFalse(budget.open_mode(self.root))

    def test_the_owner_file_alone_turns_open_on_and_removing_it_turns_it_off(self):
        self.write_units("  mode: open\n")
        self.assertTrue(budget.open_mode(self.root))
        self.write_units("  mode: capped\n")
        self.assertFalse(budget.open_mode(self.root))

    def test_an_environment_variable_does_not_turn_open_on(self):
        self.write_units("  mode: capped\n")
        env = {k: "open" for k in ("UMWAYI_MODE", "UMWAYI_LIMITS_MODE", "LIMITS_MODE", "UMWAYI_BUDGET_MODE", "BUDGET_MODE", "MODE")}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(self.mode(), units.CAPPED_MODE)
            self.assertFalse(budget.open_mode(self.root))

    def test_a_goal_text_and_a_task_packet_with_the_key_leave_the_mode_capped(self):
        self.write_units()
        goal = self.g_approved()
        before = (self.root / "units.yaml").read_text(encoding="utf-8")
        for text in PLANTED:
            g = gs.read_goal(self.root, goal)
            text_goal = "Make the thing small.\n" + text
            gs.write_goal(self.root, goal, dict(g, text=text_goal, length=len(text_goal)))  # the text rides in the goal text
            with self.subTest(text=text):
                self.assertEqual(self.mode(), units.CAPPED_MODE)
                self.assertFalse(budget.open_mode(self.root))
        # and the goal file and the task file refuse a key of their own: a `limits` or `mode` key cannot be stored
        g, t = gs.read_goal(self.root, goal), gs.read_task(self.root, goal, "T-01")
        for extra in ({"limits": {"mode": "open"}}, {"mode": "open"}):
            with self.assertRaises(gs.GoalError):
                gs.write_goal(self.root, goal, dict(g, **extra))
            with self.assertRaises(gs.GoalError):
                gs.write_task(self.root, goal, "T-01", dict(t, **extra))
        self.assertEqual(self.mode(), units.CAPPED_MODE)
        self.assertEqual((self.root / "units.yaml").read_text(encoding="utf-8"), before)

    def test_a_file_that_is_not_valid_is_never_open(self):
        self.write_units("  mode: wide\n")
        self.assertFalse(budget.open_mode(self.root))

    def test_no_code_reads_the_mode_from_the_environment_or_writes_units_yaml(self):
        """The readers of the mode are units.py (parses the file) and budget.py (reads the parsed value). Neither reads the
        environment, and only the seeder writes a units.yaml (the owner's own personal file, copied in)."""
        for name in ("umwayi/units.py", "umwayi/budget.py"):
            self.assertNotRegex((REPO / name).read_text(encoding="utf-8"), r"environ|getenv", name)
        writers = []
        for folder in ("umwayi", "deploy"):
            for path in sorted((REPO / folder).rglob("*.py")):
                text = path.read_text(encoding="utf-8")
                if re.search(r"units\.UNITS_FILE|[\"']units\.yaml[\"']", text) and re.search(r"write_text|write_bytes|open\([^)]*[\"'][wax]", text):
                    writers.append(str(path.relative_to(REPO)))
        self.assertLessEqual(set(writers), {"deploy/seed.py", "umwayi/projectstart.py"}, writers)
        from umwayi import projectstart
        self.assertNotIn("mode", projectstart.UNITS_TEXT)  # a new project starts with the placeholders, capped


class GapFeedAcrossSlicesTests(Case):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gapfeed, "say", lambda line: None)
        p.start()
        self.addCleanup(p.stop)

    def gaps(self):
        return [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]

    def test_the_cap_is_five_in_total_across_slices_and_a_closed_row_frees_one(self):
        for i in range(5):
            self.assertIsNotNone(gapfeed.feed(self.root, "G-%04d" % (7100 + i), "T-01", "leftover", None, self.when))
        self.assertEqual(len(self.gaps()), 5)
        next_day = "2099-12-31"
        for i in range(3):  # a second slice on another day
            self.assertIsNone(gapfeed.feed(self.root, "G-%04d" % (7200 + i), "T-01", "fix_cap", None, next_day))
        self.assertEqual(len(self.gaps()), 5)
        taskqueue.close(self.root, self.gaps()[0].id, self.when)
        self.assertEqual(len(self.gaps()), 4)
        self.assertIsNotNone(gapfeed.feed(self.root, "G-7300", "T-01", "fix_cap", None, next_day))
        self.assertIsNone(gapfeed.feed(self.root, "G-7301", "T-01", "fix_cap", None, next_day))
        self.assertEqual(len(self.gaps()), 5)

    def test_every_feedable_word_gives_a_title_with_the_cause_the_goal_and_the_task(self):
        words = sorted((set(gapfeed.FIX) | set(needsyou.TABLE)))
        seen = 0
        for word in words:
            if not gapfeed.feedable(word) or word == "unclear":  # `unclear` with no cause names nothing and feeds nothing
                continue
            seen += 1
            goal = "G-%04d" % (7400 + seen)
            with self.subTest(word=word):
                row = gapfeed.feed(self.root, goal, "T-02", word, None, self.when)
                self.assertIsNotNone(row)
                title = [r.title for r in self.gaps() if r.id == row][0]
                self.assertTrue(title.startswith(f"{goal} T-02 parked as {word}: "), title)
                taskqueue.close(self.root, row, self.when)  # keep the cap out of the way
        self.assertGreaterEqual(seen, 5)


class PlanRefusalTraceTests(t37.RoundCase):
    """Point 4: a refused plan that the panel stops leaves one logbook line and one owner notice."""

    def lines(self, goal):
        text = (self.root / "LOGBOOK.md").read_text(encoding="utf-8")
        return [x for x in text.splitlines() if f"Panel vote on the plan of goal {goal}:" in x and "result refuse (judges_refuse)" in x]

    def test_a_stopped_refusal_leaves_one_logbook_line_and_one_notice(self):
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}
        goal = self.row_goal()
        folder = self.root / autocount.MARKER_DIR  # the day ceiling is reached: no replan, the refusal is stopped
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{autocount.COUNT_PREFIX}{autocount.today()}").write_text("12\n", encoding="ascii")
        posted = []

        def post(url, data, headers):
            posted.append(data.decode("ascii"))
            return 200
        env = {notify.TOPIC_ENV: "abcdefghijklmnop1234", notify.SERVER_ENV: "http://127.0.0.1:9"}
        self.assertEqual(self.vote(goal, environ=env, post=post), "refuse", self.out)
        self.assertTrue(self.said(f"the judges refused the plan of goal {goal} (judges_refuse), so the goal is stopped."), self.out)
        self.assertEqual(len(self.lines(goal)), 1, self.lines(goal))
        self.assertEqual(len(posted), 1, posted)
        self.assertIn(f"the judges refused the plan of goal {goal} (judges_refuse), so the goal was stopped. Its queue row stays open.", posted[0])


if __name__ == "__main__":
    unittest.main()
