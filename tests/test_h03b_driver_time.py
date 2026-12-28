"""h03b (Q-1798, Q-1799, Q-1800, Q-1826, Q-1830): time wasting code of the driver. Fakes only: no network, no helper.

1. One `gh pr list` answers the checks of every pull request of a poll (a fake runner counts the calls).
2. Two pull requests are judged at the same time (a fake judge records the overlap).
3. A second `rootstate.read` with no changed file is free; a changed file (mtime or size) is read again.
4. A repeated log line is printed once; a changed line prints.
5. The wait for checks says a progress line while it waits.
"""
import dataclasses
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import ghbatch, quietlog, rootstate, shadow
from tests.test_deploy_driver import Case, PROJECT

RUNNING = {"status": "IN_PROGRESS", "conclusion": "", "name": "tests", "workflowName": "ci"}
DONE = {"status": "COMPLETED", "conclusion": "SUCCESS", "name": "tests", "workflowName": "ci"}


def listing(*prs):
    return json.dumps([{"number": n, "state": "OPEN", "isDraft": False, "mergeStateStatus": "CLEAN", "statusCheckRollup": checks}
                       for n, checks in prs])


class Runner:
    def __init__(self, text):
        self.text, self.calls = text, []

    def __call__(self, argv, cwd):
        self.calls.append(argv)
        return 0, self.text


class Batch(unittest.TestCase):
    def test_n_pull_requests_take_one_call_not_n(self):
        run = Runner(listing((1, [RUNNING]), (2, [DONE]), (3, [RUNNING]), (4, [DONE])))
        b = ghbatch.PrBatch(clock=lambda: 0.0, run=run)
        got = [b.ci_running("/r", n) for n in (1, 2, 3, 4)]
        self.assertEqual(got, [True, False, True, False])
        self.assertEqual(len(run.calls), 1)
        self.assertEqual(run.calls[0][:3], ["gh", "pr", "list"])

    def test_the_old_way_took_one_call_each(self):
        calls = []

        def fake(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"statusCheckRollup": [RUNNING], "isDraft": False}), "")
        with mock.patch.object(subprocess, "run", fake):
            for n in (1, 2, 3, 4):
                shadow.ci_running("/r", n)
        self.assertEqual(len(calls), 4)

    def test_a_poll_after_the_ttl_reads_again_and_drop_forgets(self):
        t = [0.0]
        run = Runner(listing((1, [RUNNING])))
        b = ghbatch.PrBatch(clock=lambda: t[0], run=run, ttl=5.0)
        b.ci_running("/r", 1)
        b.ci_running("/r", 1)
        self.assertEqual(len(run.calls), 1)
        t[0] = 30.0
        b.ci_running("/r", 1)
        self.assertEqual(len(run.calls), 2)
        b.drop()
        b.ci_running("/r", 1)
        self.assertEqual(len(run.calls), 3)

    def test_a_number_that_is_not_open_is_asked_once_by_itself(self):
        run = Runner(listing((1, [DONE])))
        b = ghbatch.PrBatch(clock=lambda: 0.0, run=run)
        b.ci_running("/r", 1)
        b.ci_running("/r", 9)
        b.ci_running("/r", 9)
        self.assertEqual([c[2] for c in run.calls], ["list", "view"])

    def test_an_unreadable_answer_is_none_and_asked_again(self):
        run = Runner("not json")
        b = ghbatch.PrBatch(clock=lambda: 0.0, run=run)
        self.assertIsNone(b.ci_running("/r", 1))
        self.assertIsNone(b.own_pr_facts("/r", 1))
        self.assertEqual(len(run.calls), 2)

    def test_the_answers_equal_the_single_reads(self):
        cases = [[RUNNING], [DONE], [], [{"status": "COMPLETED", "conclusion": "FAILURE", "name": "x", "workflowName": "ci"}],
                 [{"status": "COMPLETED", "conclusion": "SKIPPED", "name": "s", "workflowName": "ci"}]]
        for checks in cases:
            for draft in (False, True):
                d = {"number": 5, "state": "OPEN", "isDraft": draft, "mergeStateStatus": "CLEAN", "statusCheckRollup": checks}

                def fake(argv, **kw):
                    return subprocess.CompletedProcess(argv, 0, json.dumps(d), "")
                with mock.patch.object(subprocess, "run", fake):
                    one_running, one_facts = shadow.ci_running("/r", 5), shadow.own_pr_facts("/r", 5)
                self.assertEqual(ghbatch.ci_running_from(d), one_running, (checks, draft))
                self.assertEqual(ghbatch.own_pr_facts_from(d), one_facts, (checks, draft))

    def test_a_replaced_reader_is_honoured(self):
        run = Runner(listing((1, [RUNNING])))
        b = ghbatch.PrBatch(clock=lambda: 0.0, run=run)
        with mock.patch.object(shadow, "ci_running", lambda root, n: False):
            self.assertFalse(b.ci_running("/r", 1))
        self.assertEqual(run.calls, [])


class DriverCalls(Case):
    def test_three_passed_over_pull_requests_are_one_call_per_poll(self):
        run = Runner(listing((1, [RUNNING]), (2, [RUNNING]), (3, [DONE])))
        d = self.driver()
        d.__dict__["_pr_batch"] = ghbatch.PrBatch(clock=lambda: self.clock, run=run)
        with mock.patch.object(shadow, "ci_running", ghbatch._ORIG_CI_RUNNING):  # the Case fake is taken off: the real reader path runs
            d._passed_over = {1: "h", 2: "h", 3: "h"}
            d.home.mkdir(parents=True, exist_ok=True)
            d.own_ci_done()
        self.assertEqual(len(run.calls), 1)


class Judged(Case):
    def test_two_pull_requests_are_judged_at_the_same_time(self):
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        live, peak, lock = [0], [0], threading.Lock()

        def judge(root, number, builder, names, file, **kw):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.15)
            with lock:
                live[0] -= 1
            kw["out"](f"judged {number}")
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {}, (), {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9})
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), mock.patch.object(gs, "read_goal", return_value={"builder": "b"}), \
                mock.patch.object(shadow, "platforms_of", lambda root, names: [table.get(n) for n in names]):
            got = d.judge_new(judge=judge)
        self.assertEqual(got, 2)
        self.assertEqual(peak[0], 2)
        self.assertEqual([l for l in self.out if l.startswith("judged")], ["judged 7", "judged 9"])  # the lines keep the order of the pull requests


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi" / "goals").mkdir(parents=True)
        self.goal = self.root / ".umwayi" / "goals" / "x.txt"
        self.goal.write_text("one", encoding="utf-8")
        old = time.time() - 100
        for p in (self.goal, self.root / ".umwayi" / "goals", self.root / ".umwayi", self.root):
            os.utime(p, (old, old))
        rootstate._SNAP.clear()
        self.reads = []
        real = rootstate._read_now

        def counting(root, day):
            self.reads.append(day)
            return real(root, day)
        p = mock.patch.object(rootstate, "_read_now", counting)
        p.start()
        self.addCleanup(p.stop)

    def test_a_second_read_is_free_and_a_changed_file_is_read_again(self):
        rootstate.read(self.root, "2026-12-28")
        rootstate.read(self.root, "2026-12-28")
        self.assertEqual(len(self.reads), 1)
        self.goal.write_text("two!", encoding="utf-8")  # the size and the time changed
        os.utime(self.goal, (time.time() - 50, time.time() - 50))
        rootstate.read(self.root, "2026-12-28")
        self.assertEqual(len(self.reads), 2)

    def test_a_change_of_the_same_size_and_time_but_a_new_file_is_seen(self):
        rootstate.read(self.root, "2026-12-28")
        stat = os.stat(self.goal)
        new = self.goal.with_name("y.txt")
        new.write_text("one", encoding="utf-8")
        os.utime(new, ns=(stat.st_mtime_ns, stat.st_mtime_ns))
        self.goal.unlink()
        new.rename(self.goal)  # same name, size and mtime; a new inode
        os.utime(self.root / ".umwayi" / "goals", (time.time() - 90, time.time() - 90))
        rootstate.read(self.root, "2026-12-28")
        self.assertEqual(len(self.reads), 2)

    def test_a_file_changed_a_moment_ago_is_never_trusted(self):
        self.goal.write_text("fresh", encoding="utf-8")  # mtime is now: racy
        rootstate.read(self.root, "2026-12-28")
        rootstate.read(self.root, "2026-12-28")
        self.assertEqual(len(self.reads), 2)

    def test_the_day_is_part_of_the_key_and_the_switch_turns_it_off(self):
        rootstate.read(self.root, "2026-12-28")
        rootstate.read(self.root, "2026-12-29")
        self.assertEqual(len(self.reads), 2)
        with mock.patch.dict(os.environ, {rootstate.SNAPSHOT_ENV: "0"}):
            rootstate.read(self.root, "2026-12-28")
            rootstate.read(self.root, "2026-12-28")
        self.assertEqual(len(self.reads), 4)

    def test_the_answer_is_a_copy(self):
        a = rootstate.read(self.root, "2026-12-28")
        a.pulls[("g", "t")] = 1
        self.assertEqual(rootstate.read(self.root, "2026-12-28").pulls, {})


E49 = [
    "Loop: goal G-M0083 task T-01 is stopped (unanswered), so goal G-M0083 is halted. No later task. [UU slice 0, day 9669]",
    "Loop: goal G-M0087 task T-01 is stopped (unanswered), so goal G-M0087 is halted. No later task. [UU slice 0, day 9669]",
    "Handled by the panel (shadow mode, no user), no action for you (19): stopped (12): G-M0083 T-01",
    "Goal G-M0166 task T-01: the goal budget is spent (0 UU left of 169 UU), and the budget mode is open",
    "Blame trace: rule none entry run 61794185b2530a59 entry platform claude-code; this run 61794185b2530a59 platform claude-code",
]


class Quiet(unittest.TestCase):
    def test_repeats_print_once_and_a_change_prints(self):
        q = quietlog.Quiet()
        slices = [E49 for _ in range(4)]
        slices[1] = [l.replace("[UU slice 0", "[UU slice 5") for l in E49]  # only the money tail differs
        slices[3] = slices[3][:2] + ["Handled by the panel (shadow mode, no user), no action for you (20): stopped (12): G-M0083 T-01"] + slices[3][3:]
        shown = [l for batch in slices for l in batch if q.show(l)]
        self.assertEqual(len(shown), len(E49) + 1)  # the first four slices say 20 lines; the digest changed once
        self.assertIn("(20)", shown[-1])
        self.assertIn("left out", q.summary())
        self.assertEqual(q.summary(), "")

    def test_a_line_that_no_rule_covers_always_prints(self):
        q = quietlog.Quiet()
        self.assertTrue(all(q.show("Session: u-x resumed (judge run)") for _ in range(3)))

    def test_the_driver_reads_the_lines_of_a_child_quietly(self):
        class Proc:
            stdout = iter(l + "\n" for l in E49 * 3)
        out = []

        class D(Case):
            def runTest(self):
                pass
        c = D()
        c.setUp()
        try:
            d = c.driver()
            d.out = out.append
            d._read(Proc, [])
            d.say_quiet_summary()
        finally:
            c.tmp.cleanup()
        self.assertEqual(len(out), len(E49) + 1)
        self.assertTrue(out[-1].startswith("Log: "))


class Waiting(Case):
    def test_a_long_wait_says_a_progress_line(self):
        d = self.driver()
        d._slice_deadline = 1000
        self.clock = 0
        d._wait_for_checks(7, running=lambda root, n: True)
        said = [l for l in self.out if "still waiting for the checks of pull request #7" in l]
        self.assertGreaterEqual(len(said), 3)
        self.assertLess(len(said), 9)


if __name__ == "__main__":
    unittest.main()
