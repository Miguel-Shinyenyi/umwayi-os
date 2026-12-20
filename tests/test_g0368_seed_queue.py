"""G-0368: the open task rows of a seeded queue go through goal creation (`goal next`), after the main goal, before Boot."""
from __future__ import annotations

import inspect
import json
import tempfile
import unittest
from pathlib import Path

from deploy import driver, seed, seedqueue
from umwayi import taskqueue

NO_ROW = "No: queue.md has no open task row. Nothing was made."


def row_text(rid):
    return f"Planning from queue row {rid}.\nGoal G-X made. The guide plans it now.\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lines, self.argvs = [], []
        self.clock = [0.0]

    def titles(self, n):
        return {f"Q-{i:04d}": f"Row number {i}" for i in range(1, n + 1)}

    def runner(self, ids, end=NO_ROW, code=0):
        """A fake `goal next`: plans from the next id of `ids`, then says there is no row left."""
        queue = list(ids)

        def run(argv, timeout_s):
            self.argvs.append((argv, timeout_s))
            self.clock[0] += 60
            if queue:
                return code, row_text(queue.pop(0))
            return 2, end
        return run

    def go(self, titles, ids=None, **kw):
        seedqueue.mark(self.root, "2026-12-20")
        kw.setdefault("run", self.runner(list(titles) if ids is None else ids))
        kw.setdefault("guide_of", lambda root: "u-guide2")
        kw.setdefault("cap_uu", 300)
        kw.setdefault("spent_uu", 0)
        kw.setdefault("mono", lambda: self.clock[0])
        kw.setdefault("environ", {"UMWAYI_SEED_QUEUE": "1"})
        return seedqueue.step(self.root, out=self.lines.append, titles_of=lambda root: titles, **kw)


class PushTests(Base):
    def test_twelve_rows_push_ten_then_the_two_next_slice(self):
        titles = self.titles(12)
        self.assertEqual(self.go(titles, budget_s=36000), "pushed")
        self.assertEqual(len(self.argvs), 10)
        self.assertTrue(seedqueue.pending(self.root), "rows remain: the marker stays")
        self.assertEqual(len(seedqueue.ledger(self.root)), 10)
        self.assertTrue(any("about 2 open task rows remain" in line for line in self.lines))
        self.lines.clear()
        self.argvs.clear()
        self.assertEqual(self.go(titles, ids=["Q-0011", "Q-0012"], budget_s=36000), "pushed")
        self.assertEqual(len(seedqueue.ledger(self.root)), 12)
        self.assertFalse(seedqueue.pending(self.root))

    def test_the_success_line_names_ids_only(self):
        self.go(self.titles(2), budget_s=36000)
        line = next(line for line in self.lines if line.startswith("Queue: 2 open tasks pushed through goal creation"))
        self.assertIn("Q-0001, Q-0002", line)
        self.assertNotIn("Row number", " ".join(self.lines))

    def test_the_command_is_goal_next_with_the_plan_budget(self):
        self.go(self.titles(1), budget_s=36000)
        argv = self.argvs[0][0]
        self.assertEqual(argv[argv.index("goal") + 1], "next")
        self.assertEqual(argv[argv.index("--guide") + 1], "u-guide2")
        self.assertEqual(argv[argv.index("--plan-budget-uu") + 1], str(seedqueue.PLAN_UU))

    def test_a_row_already_pushed_is_not_counted_twice(self):
        titles = self.titles(3)
        seedqueue.mark(self.root, "2026-12-20")
        (self.root / seedqueue.LEDGER).write_text(json.dumps({"Q-0001": seedqueue._sha(titles["Q-0001"])}))
        self.go(titles, ids=["Q-0001", "Q-0002"], budget_s=36000)
        self.assertTrue(any("came back to row Q-0001" in line for line in self.lines))
        self.assertEqual(len(self.argvs), 1, "the repeat stops the slice's pushes")
        self.assertEqual(list(seedqueue.ledger(self.root)), ["Q-0001"], "a repeat adds nothing to the record")

    def test_a_changed_title_counts_as_remaining_again(self):
        titles = {"Q-0001": "Old words"}
        done = {"Q-0001": seedqueue._sha("Old words")}
        self.assertEqual(seedqueue.remaining(self.root, done, titles), 0)
        self.assertEqual(seedqueue.remaining(self.root, done, {"Q-0001": "New words"}), 1)

    def test_nothing_remaining_clears_the_marker_without_a_start(self):
        titles = self.titles(2)
        seedqueue.mark(self.root, "2026-12-20")
        (self.root / seedqueue.LEDGER).write_text(json.dumps({k: seedqueue._sha(v) for k, v in titles.items()}))
        self.assertEqual(self.go(titles), "done")
        self.assertEqual(self.argvs, [])
        self.assertFalse(seedqueue.pending(self.root))


class OnlyOpenTaskRows(Base):
    def test_only_open_task_rows_that_do_not_ask_the_owner_count(self):
        when = "2026-12-20"
        taskqueue.add(self.root, "task", "Build the cart page", "", when)
        taskqueue.add(self.root, "decision", "Which colour is the cart", "", when)
        closed = taskqueue.add(self.root, "task", "Already done work", "", when)
        taskqueue.close(self.root, closed.id, when, reason="done")
        titles = seedqueue._titles(self.root)
        self.assertEqual(list(titles.values()), ["Build the cart page"])


class StopsAndFaults(Base):
    def test_no_marker_does_nothing(self):
        out = seedqueue.step(self.root, out=self.lines.append, run=self.runner([]), guide_of=lambda r: "g", cap_uu=300, spent_uu=0)
        self.assertEqual((out, self.lines, self.argvs), ("none", [], []))

    def test_unset_means_off_and_keeps_the_marker(self):  # G-0375: the owner turns the step on
        self.assertEqual(self.go(self.titles(1), environ={}), "off")
        self.assertTrue(seedqueue.pending(self.root))
        self.assertEqual(self.argvs, [])

    def test_off_word_keeps_the_marker(self):
        self.assertEqual(self.go(self.titles(1), environ={"UMWAYI_SEED_QUEUE": "0"}), "off")
        self.assertTrue(seedqueue.pending(self.root))
        self.assertEqual(self.argvs, [])

    def test_the_kill_switch_and_the_stop_flag_start_nothing(self):
        self.assertEqual(self.go(self.titles(1), kill_stopped=True), "stopped")
        self.assertEqual(self.go(self.titles(1), stop_asked=True), "stopped")
        self.assertEqual(self.argvs, [])

    def test_a_failed_main_goal_push_makes_the_rows_wait_with_one_line(self):
        self.assertEqual(self.go(self.titles(1), main_word="failed"), "waits")
        self.assertEqual(len(self.lines), 1)
        self.assertTrue(seedqueue.pending(self.root))
        self.assertEqual(self.argvs, [])

    def test_a_pushed_main_goal_lets_the_rows_go(self):
        self.assertEqual(self.go(self.titles(1), main_word="pushed", budget_s=36000), "pushed")

    def test_the_daily_cap_bounds_the_starts_and_fails_closed(self):
        self.assertEqual(self.go(self.titles(5), cap_uu=300, spent_uu=250, budget_s=36000), "pushed")
        self.assertEqual(len(self.argvs), 2, "50 UU left allows two planning goals of 20 UU")
        self.assertEqual(self.go(self.titles(5), spent_uu=None), "no_room")
        self.assertEqual(self.go(self.titles(5), cap_uu=300, spent_uu=290), "no_room")

    def test_the_time_share_ends_the_pushes_with_the_marker_kept(self):
        out = self.go(self.titles(6), budget_s=300 + 120)
        self.assertEqual(out, "pushed")
        self.assertLess(len(self.argvs), 6)
        self.assertTrue(seedqueue.pending(self.root))
        self.lines.clear()
        self.assertEqual(self.go(self.titles(6), ids=[], budget_s=100), "no_time")

    def test_no_guide_waits_with_one_line(self):
        self.assertEqual(self.go(self.titles(1), guide_of=lambda root: None), "no_guide")
        self.assertTrue(seedqueue.pending(self.root))

    def test_a_refused_goal_next_keeps_the_marker_and_the_record(self):
        run = self.runner(["Q-0001"])
        calls = []

        def faulty(argv, timeout_s):
            calls.append(1)
            if len(calls) == 1:
                return run(argv, timeout_s)
            return 3, "Ask me first: the kill switch is on."
        self.assertEqual(self.go(self.titles(3), run=faulty, budget_s=36000), "pushed")
        self.assertTrue(seedqueue.pending(self.root))
        self.assertIn("Q-0001", seedqueue.ledger(self.root))
        self.assertTrue(any("code 3" in line for line in self.lines))

    def test_a_fault_in_the_start_seam_is_one_line_and_never_raises(self):
        def boom(argv, timeout_s):
            raise RuntimeError("secret words")
        self.assertEqual(self.go(self.titles(1), run=boom, budget_s=36000), "failed")
        self.assertEqual(len(self.lines), 1)
        self.assertNotIn("secret words", self.lines[0])
        self.assertTrue(seedqueue.pending(self.root))

    def test_queue_md_is_never_written(self):
        (self.root / "queue.md").write_text("# queue\n", encoding="utf-8")
        before = (self.root / "queue.md").read_bytes()
        self.go(self.titles(2), budget_s=36000)
        self.assertEqual((self.root / "queue.md").read_bytes(), before)


class Order(unittest.TestCase):
    def test_the_driver_pushes_rows_after_the_main_goal_and_before_boot(self):
        source = inspect.getsource(driver.Driver.run)
        self.assertLess(source.index("push_seeded_main_goal"), source.index("push_seeded_queue"))
        self.assertLess(source.index("push_seeded_queue"), source.index("boot_first_goal"))
        self.assertIn("main_word=main_word", source)

    def test_the_seed_asks_for_the_push_when_it_placed_the_queue_or_a_new_main_goal(self):
        source = inspect.getsource(seed.place)
        self.assertIn('queue_written = queue_written or rel == "queue.md"', source)
        self.assertIn("seedqueue.mark", source)

    def test_the_module_starts_no_process_and_writes_only_its_two_files(self):
        text = inspect.getsource(seedqueue)
        for word in ("subprocess", "socket", "urllib", "import requests"):
            self.assertNotIn(word, text)
        self.assertEqual({seedqueue.MARK, seedqueue.LEDGER}, {".umwayi/queue-pending", ".umwayi/queue-pushed.json"})


if __name__ == "__main__":
    unittest.main()
