"""deploy/review.py (G-0256 T-09): the read-only end review of a root."""
import tempfile
import unittest
from pathlib import Path

from deploy import review
from tests.goal import goalsupport
from umwayi import budget, kill, logbook, taskqueue, units, usagepause

DAY = "2026-12-11"


def tree(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size) for p in Path(root).rglob("*") if p.is_file())


class EmptyTests(unittest.TestCase):
    def test_an_empty_root_is_a_whole_page_and_usage_is_64(self):
        with tempfile.TemporaryDirectory() as d:
            said = []
            self.assertEqual(review.main([d, "--day", DAY, "--cap", "100"], out=said.append), 0)
            text = "\n".join(said)
            self.assertIn("Logbook chain: whole, 0 entries", text)
            self.assertIn("Spent on 2026-12-11: 0 UU of a daily cap of 100 UU", text)
            self.assertIn("Waiting for the owner: nothing", text)
            self.assertEqual(tree(d), [])  # it wrote nothing
            for bad in ([], [d, d], [d, "--cap", "0"], [d, "--cap"], [d, "--day", "soon"], [d + "/missing"], ["--x"]):
                self.assertEqual(review.main(bad, out=said.append), 64, bad)


class MuseLineTests(unittest.TestCase):
    """The one Muse credits line of the page. DAY is 2026-12-11."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def reading(self, read):
        (self.root / "credits.yaml").write_text(
            f"version: 1\ncredits:\n  muse:\n    left_uu: 14000\n    read: {read}\n", encoding="utf-8")

    def marker(self, data: bytes):
        (self.root / ".umwayi").mkdir(exist_ok=True)
        (self.root / ".umwayi" / "muse-no-credits").write_bytes(data)

    def run_page(self, day=DAY):
        """(the whole page, its one Muse line); it also checks exit 0 and that nothing was written."""
        before, said = tree(self.root), []
        self.assertEqual(review.main([str(self.root), "--day", day], out=said.append), 0)
        self.assertEqual(tree(self.root), before)
        muse_lines = [line for line in said if line.startswith("Muse credits:")]
        self.assertEqual(len(muse_lines), 1, said)
        return said, muse_lines[0]

    def test_a_reading_9_days_old_says_the_age_and_that_the_weekly_notice_is_due(self):
        self.reading("2026-12-02")
        self.assertEqual(self.run_page()[1], "Muse credits: the reading is 9 days old, the weekly notice is due; "
                                             "no day of ended credits is recorded")

    def test_a_reading_3_days_old_says_the_age_and_no_notice_is_due(self):
        self.reading("2026-12-08")
        line = self.run_page()[1]
        self.assertIn("the reading is 3 days old, the weekly notice is not due", line)
        self.assertNotIn("is due", line)

    def test_the_notice_is_due_from_7_days_and_a_future_reading_is_not_used(self):
        for read, words in (("2026-12-05", "6 days old, the weekly notice is not due"),
                            ("2026-12-04", "7 days old, the weekly notice is due"),
                            ("2026-12-10", "1 day old, the weekly notice is not due"),
                            ("2026-12-12", "dated in the future and is not used")):
            self.reading(read)
            self.assertIn(words, self.run_page()[1], read)

    def test_a_day_written_without_leading_zeros_is_taken(self):
        self.reading("2026-12-02")
        self.assertIn("34 days old", self.run_page("2027-1-5")[1])

    def test_no_credits_file_or_no_muse_reading_is_said_and_is_exit_0(self):
        self.assertIn("there is no Muse reading", self.run_page()[1])
        (self.root / "credits.yaml").write_text(  # a file with another provider only
            "version: 1\ncredits:\n  other:\n    left_uu: 1\n    read: 2026-12-02\n", encoding="utf-8")
        self.assertIn("there is no Muse reading", self.run_page()[1])

    def test_a_broken_credits_file_is_said_and_the_page_is_printed_in_full(self):
        whole = [line for line in self.run_page()[0] if not line.startswith("Muse credits:")]
        for data in (b"version: 1\ncredits:\n  muse:\n    left_uu: SECRETWORD\n    read: 2026-12-02\n",
                     b"not a mapping SECRETWORD", b"\xff\xfe"):
            (self.root / "credits.yaml").write_bytes(data)
            said, line = self.run_page()
            self.assertEqual(line, "Muse credits: the reading cannot be read; no day of ended credits is recorded")
            self.assertEqual([x for x in said if x != line], whole)

    def test_the_page_names_the_day_the_credits_ended(self):
        self.marker(b"2026-12-09\n")
        self.assertEqual(self.run_page()[1], "Muse credits: there is no Muse reading; the credits ended on 2026-12-09")

    def test_a_marker_that_holds_no_day_is_said_and_its_text_is_not_printed(self):
        for data in (b"SECRETWORD\n", b"2026-13-45\n", b"\xff\xfe"):
            self.marker(data)
            self.assertEqual(self.run_page()[1],
                             "Muse credits: there is no Muse reading; the day the credits ended cannot be read", data)


class GoalTests(goalsupport.GoalCase):
    def test_the_page_names_states_reasons_spend_pauses_and_what_waits(self):
        goal = self.approved(4, goal_budget=200)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "tests")
        self.move(goal, "T-02", "running", "start")
        self.move(goal, "T-02", "stopped", "supervisor")
        self.move(goal, "T-03", "needs owner", "ask")
        run = "a" * 16
        logbook.append(self.root, budget.entry(self.when, budget.reserve_text(run, "x", "claude-code", 70 * units.MICROS_PER_UU), "x", "x"))
        logbook.append(self.root, usagepause.entry(self.when, int(self.clock()), goal, "T-04", "builder", 1, 1800))
        logbook.append(self.root, logbook.Entry(self.when, "umwayi check", "a check", "x" + logbook.supervised_mark(run), "x"))
        logbook.append(self.root, logbook.Entry(self.when, "umwayi check", "a check by hand", "x", "x"))
        row = taskqueue.add(self.root, "decision", "Decide a thing", "Recommended: yes.", self.when)
        kill.turn_on(self.root, self.when)
        before = tree(self.root)
        said = []
        self.assertEqual(review.main([str(self.root), "--day", self.when, "--cap", "100"], out=said.append), 0)
        text = "\n".join(said)
        self.assertIn("Tasks: merged 0, in review 0, running 0, queued 1, needs owner 1, failed 1, stopped 1 (of 4)", text)
        for line in (f"  {goal} T-01: failed (tests)", f"  {goal} T-02: stopped (supervisor)", f"  {goal} T-03: needs owner (ask)",
                     "Spent on " + self.when + ": 70 UU of a daily cap of 100 UU", "Usage limit pauses seen: 1",
                     "the kill switch is on", row.id, "Modal's own charges are not counted here",
                     "Check and run entries on the day that name no run: 1 of 2"):
            self.assertIn(line, text)
        self.assertEqual(tree(self.root), before)  # read only

    def test_a_logbook_that_does_not_pass_its_check_is_said_and_is_exit_2(self):
        self.approved(1)
        with open(self.root / "LOGBOOK.md", "a", encoding="utf-8") as f:
            f.write("\nedited by hand\n")
        said = []
        self.assertEqual(review.main([str(self.root), "--day", self.when], out=said.append), 2)
        self.assertIn("NOT whole", "\n".join(said))


class QueueFirstLineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ids = [taskqueue.add(self.root, "task", f"task {n}", "", DAY).id for n in range(1, 5)]

    def page_lines(self):
        said = []
        code = review.main([str(self.root), "--day", DAY], out=said.append)
        return code, said

    def queue_first_lines(self, said):
        return [line for line in said if line.startswith("Queue first:")]

    def test_the_page_has_one_line_with_put_first_ids_in_open_tasks_order(self):
        taskqueue.put_first(self.root, self.ids[2], DAY)
        taskqueue.put_first(self.root, self.ids[3], DAY)
        expected = [r.id for r in taskqueue.open_tasks(self.root)]
        wanted = set(taskqueue.first_ids(self.root))
        expected = [i for i in expected if i in wanted]
        self.assertEqual(expected, [self.ids[3], self.ids[2]])
        code, said = self.page_lines()
        self.assertEqual(code, 0)
        found = self.queue_first_lines(said)
        self.assertEqual(len(found), 1, said)
        self.assertEqual(found[0], "Queue first: " + ", ".join(expected))
        for row_id in expected:
            self.assertIn(row_id, found[0])

    def test_a_put_first_row_that_is_closed_is_not_named(self):
        taskqueue.put_first(self.root, self.ids[1], DAY)
        taskqueue.close(self.root, self.ids[1], DAY)
        code, said = self.page_lines()
        self.assertEqual(code, 0)
        found = self.queue_first_lines(said)
        self.assertEqual(len(found), 1, said)
        self.assertEqual(found[0], "Queue first: none")
        self.assertNotIn(self.ids[1], found[0])

    def test_the_line_says_none_when_no_row_is_put_first(self):
        code, said = self.page_lines()
        self.assertEqual(code, 0)
        found = self.queue_first_lines(said)
        self.assertEqual(len(found), 1, said)
        self.assertEqual(found[0], "Queue first: none")

    def test_the_line_says_none_when_the_first_file_is_missing_or_unreadable(self):
        taskqueue.put_first(self.root, self.ids[0], DAY)
        first_path = self.root / taskqueue.FIRST_FILE
        self.assertTrue(first_path.exists())
        first_path.unlink()
        code, said = self.page_lines()
        self.assertEqual(found_line(said), "Queue first: none")
        self.assertEqual(code, 0)
        first_path.parent.mkdir(parents=True, exist_ok=True)
        for bad in ("not json", '{"a": 1}', '["x", 7, "Q-00"]'):
            first_path.write_text(bad, encoding="utf-8")
            code, said = self.page_lines()
            self.assertEqual(code, 0, bad)
            self.assertEqual(found_line(said), "Queue first: none", bad)

    def test_the_page_exits_0_and_writes_no_file_when_rows_are_put_first(self):
        taskqueue.put_first(self.root, self.ids[2], DAY)
        taskqueue.put_first(self.root, self.ids[0], DAY)
        before = tree(self.root)
        said = []
        self.assertEqual(review.main([str(self.root), "--day", DAY], out=said.append), 0)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(len(self.queue_first_lines(said)), 1)

    def test_the_docstring_names_the_queue_first_order(self):
        self.assertIn("queue first order", (review.__doc__ or "").lower())


def found_line(said):
    found = [line for line in said if line.startswith("Queue first:")]
    assert len(found) == 1, said
    return found[0]


if __name__ == "__main__":
    unittest.main()
