"""n04 (guide G-0418 note 5). Q-1873 (e2e51: build-3 sat inside one builder run past the end ask and was cut at the slice end, exit 2) and
Q-1887 (a fix try began with 566 s left, ran 544 s and was cut). Real git in a planted root, fake helpers, a fake clock.
Each test fails on the code before: the builder watch never read the end ask, and the floors were a flat 420 s."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import test_g0702f_driver_budget as budget_base
from tests.goal import runsupport as rs
from umwayi import goalfix, goalloop, goalrun as gr, goalwatch as gw


class EndAskStopsABuilder(rs.RunCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(gr.END_ASK.clear)
        gr.END_ASK.clear()

    def long_builder(self):
        return [{"steps": [{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"silent": 60}], "spend": 1}]

    def ask_after_write(self, goal):
        path = Path(self.port.worktree_path(self.root, goal, "T-01")) / "umwayi/piece1.py"

        def fire():
            import time
            end = time.monotonic() + 30
            while time.monotonic() < end and not path.exists():
                time.sleep(0.01)
            gr.END_ASK.set()
        self.at_tick(3, fire)

    def test_a_builder_in_a_long_run_is_stopped_at_the_end_cut_and_its_work_is_kept(self):
        goal = self.approved(1)
        self.make_env(self.long_builder(), policy=gw.Policy(stall_s=10_000))
        cut = self.clock() + 6
        self.ask_after_write(goal)
        with mock.patch.object(gr, "END_CUT", [cut], create=True):
            out = gr.run_task(self.env, goal, "T-01")
        self.assertLessEqual(self.clock() - cut, 12)  # the stop (SIGTERM, the grace of STOP_GRACE_S) is inside the driver's own grace
        self.assertEqual((out.state, out.word), ("queued", "signal_received"))
        self.assertIn("umwayi/piece1.py", rs.git(self.root, "show", "--name-only", "--format=", "umwayi/g-0001-t-01"))
        self.assertEqual(rs.git(Path(self.port.worktree_path(self.root, goal, "T-01")), "status", "--porcelain"), "")

    def test_before_the_cut_the_builder_goes_on(self):
        goal = self.approved(1)
        self.make_env([{"steps": rs.builder_steps(), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                       {"steps": rs.check_steps(), "spend": 1}])
        gr.END_ASK.set()
        with mock.patch.object(gr, "END_CUT", [self.clock() + 100000], create=True):
            out = gr.run_task(self.env, goal, "T-01")
        self.assertNotEqual(out.word, "signal_received")

    def test_with_no_cut_known_the_end_ask_changes_nothing(self):
        goal = self.approved(1)
        self.make_env([{"steps": rs.builder_steps(), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                       {"steps": rs.check_steps(), "spend": 1}])
        gr.END_ASK.set()
        with mock.patch.object(gr, "END_CUT", [None], create=True):
            out = gr.run_task(self.env, goal, "T-01")
        self.assertNotEqual(out.word, "signal_received")


class HistoryFloor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def note(self, kind, *secs):
        for s in secs:
            goalfix.note_history(self.root, kind, s)

    def test_fewer_than_three_runs_keep_the_flat_floor(self):
        self.note("fix", 900, 900)
        self.assertEqual(goalfix.history_floor(self.root, "fix"), 420)

    def test_the_floor_is_the_p90_of_the_past_runs_of_the_kind(self):
        self.note("fix", *range(100, 1100, 100))  # ten runs: 100 .. 1000
        self.note("build", 1400, 1400, 1400)
        self.assertEqual(goalfix.history_floor(self.root, "fix"), 900)
        self.assertEqual(goalfix.history_floor(self.root, "build"), 1400)

    def test_the_floor_is_held_between_420_and_1500(self):
        self.note("fix", 50, 60, 70)
        self.assertEqual(goalfix.history_floor(self.root, "fix"), 420)
        self.note("build", 4000, 4100, 4200)
        self.assertEqual(goalfix.history_floor(self.root, "build"), 1500)

    def test_a_bad_line_is_skipped(self):
        self.note("fix", 700, 710, 720)
        with open(self.root / goalfix.HISTORY_FILE, "a") as f:
            f.write("not json\n")
        self.assertEqual(goalfix.read_history(self.root, "fix"), [700, 710, 720])

    def test_the_loop_floors_follow_the_history(self):
        self.note("fix", 640, 660, 700)
        self.note("build", 800, 820, 840)
        with mock.patch.object(goalloop, "_HIST_ROOT", [self.root]), mock.patch.object(goalloop, "_RUNS", []), \
                mock.patch.object(goalloop, "_BEGUN", [2400, 0.0]):
            self.assertEqual(goalloop.fix_floor(), 700)
            self.assertEqual(goalloop.start_floor(), 840)
        with mock.patch.object(goalloop, "_HIST_ROOT", [None]), mock.patch.object(goalloop, "_RUNS", []):
            self.assertEqual(goalloop.fix_floor(), goalloop.MIN_BUILD_START_S)
            self.assertEqual(goalloop.start_floor(), goalloop.MIN_BUILD_START_S)

    def test_a_fix_try_with_566_s_left_does_not_start_when_the_past_runs_took_about_600(self):  # e2e51: started with 566 s, ran 544 s
        self.note("fix", 520, 560, 590, 600)
        said = []
        with mock.patch.object(goalloop, "_HIST_ROOT", [self.root]), mock.patch.object(goalloop, "_RUNS", []), \
                mock.patch.object(goalloop, "_BEGUN", [2400, 0.0]), mock.patch.object(goalloop, "_build_left", return_value=566):
            self.assertFalse(goalloop.build_may_start(said.append, "fix try", floor=goalloop.fix_floor()))
        self.assertTrue(said)


class DriverFloor(budget_base.Case):
    def test_the_driver_end_floor_follows_the_history(self):
        d = self.make()
        d.slice_s = 2460
        for secs in (700, 760, 800):
            goalfix.note_history(d.root, "build", secs)
        self.assertEqual(d.end_floor(), 800)


class UpperRun(unittest.TestCase):
    def test_few_runs_give_the_longest(self):  # e2e51: 95, 142, 202, 416, 862 gave 416 and a fix try began with 566 s left
        self.assertEqual(goalfix.upper_run([95, 142, 202, 416, 862]), 862)
        self.assertEqual(goalfix.upper_run([95, 142]), None)

    def test_eight_runs_or_more_give_the_p90(self):
        self.assertEqual(goalfix.upper_run(list(range(100, 1100, 100))), 900)

    def test_the_loop_floors_use_it(self):
        with mock.patch.object(goalloop, "_HIST_ROOT", [None]), mock.patch.object(goalloop, "_RUNS", [95, 142, 202, 416, 862]), \
                mock.patch.object(goalloop, "_BEGUN", [2400, 0.0]):
            self.assertEqual(goalloop.fix_floor(), 862)
            self.assertEqual(goalloop.start_floor(), 862)


class FakeProc:
    def __init__(self, pid, ends_on=None, log=None):
        self.pid, self.ends_on, self.log, self.code = pid, ends_on, log, None

    def poll(self):
        return self.code


class EndAllLoops(budget_base.Case):
    def test_every_loop_gets_sigterm_before_any_wait(self):
        import signal
        d = self.make()
        sent, clock = [], [0.0]
        a, b = FakeProc(101), FakeProc(102)

        def killpg(pid, sig):
            sent.append((pid, sig, clock[0]))
            if sig == signal.SIGTERM and pid == 101:
                a.code = -15  # the first loop answers; the second does not
            if sig == signal.SIGKILL:
                b.code = -9
        d.mono = lambda: clock[0]
        d.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
        with mock.patch("os.killpg", killpg):
            d._end_all([a, b])
        terms = [x for x in sent if x[1] == signal.SIGTERM]
        self.assertEqual([(t[0], t[2]) for t in terms], [(101, 0.0), (102, 0.0)])  # old code: the second at 0 s only after the first was done, and the first got 30 s
        self.assertEqual([x[0] for x in sent if x[1] == signal.SIGKILL], [102])

    def test_the_cut_names_the_last_line_of_a_loop_that_did_not_end(self):
        d = self.make()
        out = []
        d.out = out.append
        d._say_unended([(FakeProc(1), ["first", "Goal G-M0191 task T-01: Orientation (builder)"], None)])
        self.assertIn("did not end; its last line: Goal G-M0191 task T-01", out[0])


if __name__ == "__main__":
    unittest.main()
