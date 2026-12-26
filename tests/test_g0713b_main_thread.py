"""G-0713b Y2 (e2e39 E39-36, 37, 38, 41, 44): logbook writes of the plan votes run on the main thread, the holder of the logbook lock is named,
a busy judge is counted `busy`, a plan whose vote did not finish goes before the queue rows, the Panel phases line says what the lane is.
Scratch roots only: no network, no helper."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgelog, rootstate, shadow, votepool
from tests import test_deploy_driver as base
from umwayi import agentresults, logbook

DAY = "2026-12-26"


def entry(n: int = 0) -> logbook.Entry:
    return logbook.Entry(DAY, "umwayi panel", f"approved plan {n} " + "x" * 100, "none " * 9 + "none", "none")


class PoolWrites(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0713b-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        logbook.append(self.root, logbook.Entry(DAY, "t", "a", "b", "c"))

    def test_two_plan_votes_in_a_real_pool_write_the_logbook(self):  # old tree: "logbook: a logbook write must run in the main thread"
        threads = []

        def job(n):
            def run(out):
                import threading
                threads.append(threading.current_thread() is threading.main_thread())
                logbook.append(self.root, entry(n))  # what `approve` does at the end of a plan vote
                return "approved"
            return run

        faults: list = []
        got = votepool.run([job(1), job(2)], 2, lambda line="": None, faults=faults)
        self.assertEqual(faults, [])
        self.assertEqual(got, ["approved", "approved"])
        text = (self.root / "LOGBOOK.md").read_text() if (self.root / "LOGBOOK.md").exists() else "".join(
            p.read_text() for p in self.root.glob("*.md"))
        self.assertIn("approved plan 1", text)
        self.assertIn("approved plan 2", text)
        self.assertEqual(logbook.MAIN_HOP, None)  # the hand-off is taken down when the pool ends

    def test_a_write_error_comes_back_to_the_job_that_asked(self):
        def job(out):
            logbook.append(self.root, "not an entry")
        faults: list = []
        got = votepool.run([job, job], 2, lambda line="": None, faults=faults)
        self.assertEqual(got, [votepool.FAULT, votepool.FAULT])
        self.assertEqual(len(faults), 2)


class Holder(unittest.TestCase):
    def test_the_command_word_is_the_subcommand(self):  # old: "__main__.py --root"
        for argv, want in ((["__main__.py", "--root", "/x/y", "agent", "run", "u"], "agent"), (["umwayi", "goal", "run"], "goal"),
                           (["umwayi", "--root=/x", "panel"], "panel"), (["umwayi"], ""), (["umwayi", "--root", "/x"], ""),
                           (["umwayi", "Bad Word"], "")):
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(logbook._command_word(), want, argv)

    def test_the_judge_line_regex_reads_the_holder_with_its_command(self):  # old regex: no match
        text = "logbook: another umwayi command (PID 27126, step append, command agent) holds the logbook lock (.umwayi/logbook.lock)"
        self.assertEqual(shadow.LOGBOOK_HOLDER.search(text).group(1), "PID 27126, step append, command agent")
        older = "(PID 5, step append) holds the logbook lock"
        self.assertEqual(shadow.LOGBOOK_HOLDER.search(older).group(1), "PID 5, step append")

    def test_a_hold_line_of_a_child_reaches_the_run_log(self):
        said = []
        err = "logbook: the lock was held 7.3 s by check_writable (PID 3477, command agent)\n"
        with mock.patch.object(shadow, "SAY", said.append):
            for sec, step, who in shadow.HOLD_NOTE.findall(err):
                shadow._say_hold(sec, step, who)
        self.assertEqual(said, ["Logbook: the lock was held 7.3 s by check_writable (PID 3477, command agent)."])


class BusyJudge(unittest.TestCase):
    def test_a_busy_judge_run_is_counted_busy_not_unclear(self):  # old: `unclear`
        with tempfile.TemporaryDirectory(prefix="umwayi-g0713b-") as d:
            j = judgelog.JudgeLog(lambda line="": None)
            j.root = d
            j.per["u-codex"] = 1
            j.last["u-codex"] = None
            j.unavailable.add("u-codex")
            j.busy.add("u-codex")
            j._record_result(d, "u-codex", 0, 0.0)
            runs = agentresults.read(d)
            self.assertEqual([r["o"] for r in runs], ["busy"])
            tab = agentresults.table(runs, [("u-codex", "codex")])
            self.assertEqual(tab["faulty"], [])  # no fault of the agent
            self.assertIn("busy 1", "\n".join(agentresults.render(tab)))


class LaneOrder(base.Case):
    def state(self, plans=()):
        return rootstate.RootState(False, 0, (), {}, tuple(plans), {})

    def test_a_plan_voted_without_a_row_stops_the_queue_step_twice(self):  # old: only a plan that is new stopped it
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=self.state(plans=("G-M0146",))):
            d._in_review_lane = True
            d._lane_pulls = d.open_pull_numbers()
            d._lane_attempted, d._lane_plan_rounds = set(), {}
            self.assertFalse(d.pull_waits_in_lane())  # not voted yet in this round: the plan step comes first by itself
            d._lane_attempted = {"plan:G-M0146"}  # the vote of this round ended with no row (a judge lost to the logbook lock)
            self.assertTrue(d.pull_waits_in_lane())
            d._lane_plan_rounds["plan:G-M0146"] = 2  # two rounds went to it: the queue is voted as before
            self.assertFalse(d.pull_waits_in_lane())


class Phases(base.Case):
    def test_the_lane_is_named_whole_with_its_wall_time(self):  # old: "(inside review wait)"
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        lane = self.driver()
        lane._phase_s = {"plans": 258, "queue": 531}
        lane._lane_wall_s = 2342
        lane.save_review_phases()
        d._phase_s = {"review wait": 571}
        line = d.phases_line(676)
        self.assertIn("review lane (whole lane, 2342 s): plans 258 s, queue 531 s", line)
        self.assertNotIn("inside review wait", line)


if __name__ == "__main__":
    unittest.main()
