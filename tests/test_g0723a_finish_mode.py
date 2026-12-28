"""G-0723a (owner order 2026-12-28): the FINISH flag. No new work is taken in; the pipeline runs to its end and is merged; an empty
pipeline ends the run in order; the cap falls back to STOP; STOP wins. Fake clock, fake loop process, fake state: no network, no helper."""
from __future__ import annotations

import os
import signal
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests import test_deploy_driver as base
from tests.goal import test_goal_loop as loop_tests
from umwayi import finish, goalloop

needs_usr1 = unittest.skipUnless(hasattr(signal, "SIGUSR1"), "no SIGUSR1 on this platform")
G = "G-1"


class PureTests(unittest.TestCase):
    def test_no_tasks_is_an_empty_pipeline(self):
        self.assertTrue(finish.pipeline({}).empty)

    def test_running_and_in_review_tasks_are_in_the_pipeline(self):
        p = finish.pipeline({(G, "T-1"): "merged", (G, "T-2"): "running", (G, "T-3"): "in review"})
        self.assertEqual(p.active, ("goal G-1 task T-2", "goal G-1 task T-3"))

    def test_a_queued_task_counts_only_when_its_goal_started_a_task(self):
        p = finish.pipeline({(G, "T-1"): "queued", (G, "T-2"): "queued", ("G-2", "T-1"): "merged", ("G-2", "T-2"): "queued"})
        self.assertEqual(p.active, ("goal G-2 task T-2",))
        self.assertEqual(p.not_taken, ("goal G-1 task T-1", "goal G-1 task T-2"))

    def test_a_task_that_stopped_for_good_is_finished_and_one_with_a_fix_try_is_not(self):
        tasks = {(G, "T-1"): "failed", (G, "T-2"): "stopped", (G, "T-3"): "dropped", (G, "T-4"): "failed"}
        p = finish.pipeline(tasks, fix_ready={(G, "T-4")})
        self.assertEqual(p.active, ("goal G-1 task T-4",))

    def test_an_owner_wait_counts_for_the_grace_then_is_left_over(self):
        tasks = {(G, "T-1"): "needs owner", (G, "T-2"): "needs owner"}
        p = finish.pipeline(tasks, owner_waited={(G, "T-1"): 10, (G, "T-2"): finish.OWNER_GRACE_S})
        self.assertEqual((p.active, p.left_over), (("goal G-1 task T-1",), ("goal G-1 task T-2",)))
        self.assertTrue(finish.pipeline(tasks, owner_waited={(G, "T-1"): 9999, (G, "T-2"): 9999}).empty)

    def test_an_open_goal_pull_request_is_in_the_pipeline_and_a_closed_one_is_not(self):
        self.assertEqual(finish.pipeline({}, open_prs=[596]).active, ("pull request #596",))
        self.assertTrue(finish.pipeline({}, open_prs=[]).empty)

    def test_the_cap_hours_come_from_the_environment_and_a_bad_value_keeps_six(self):
        self.assertEqual(finish.max_hours({}), 6.0)
        self.assertEqual(finish.max_hours({finish.MAX_HOURS_ENV: "2"}), 2.0)
        for bad in ("x", "0", "-1", ""):
            self.assertEqual(finish.max_hours({finish.MAX_HOURS_ENV: bad}), 6.0)
        self.assertTrue(finish.cap_reached(0, 3600 * 6, 6))
        self.assertFalse(finish.cap_reached(0, 3600 * 6 - 1, 6))

    def test_asked_reads_the_file_named_by_the_variable(self):
        self.assertFalse(finish.asked({}))
        self.assertFalse(finish.asked({finish.FILE_ENV: "/nonexistent/FINISH"}))
        self.assertTrue(finish.asked({finish.FILE_ENV: __file__}))


class Fake:
    def __init__(self, case, end):
        self.case, self.end, self.signals, self.returncode = case, end, [], None
        import io
        self.stdout = io.StringIO("")

    def poll(self):
        if self.returncode is None and self.case.clock >= self.end:
            self.returncode = 0
        return self.returncode

    def send_signal(self, sig):
        self.signals.append((sig, self.case.clock))

    def kill(self):
        self.returncode = 0

    terminate = kill

    def wait(self, timeout=None):
        return self.returncode


class Case(base.Case):
    def make(self):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        self.home.mkdir(parents=True, exist_ok=True)
        return d

    def pipe(self, d, active=(), left=()):
        got = (finish.Pipeline(tuple(active), tuple(left)), {})
        return mock.patch.object(d, "finish_pipeline", lambda: got)

    def run_once(self, d, deadline=200, drain_at=150, end=None):
        proc = Fake(self, end=deadline - 20 if end is None else end)
        d.spawn = lambda argv, env: proc
        with mock.patch.object(d, "fix_ready_count", lambda: 0), mock.patch.object(d, "over_cap", lambda: False), \
                mock.patch.object(d, "stuck", lambda watch: False), mock.patch.object(d, "_collect_research", lambda: None), \
                mock.patch.object(d, "_end", lambda p: p.terminate()), \
                mock.patch.object(d, "_end_all", lambda procs: [p.terminate() for p in procs]):  # Q-1873: the end of all loops at once
            result = d.once(deadline, drain_at)
        return result, [t for sig, t in proc.signals if sig == signal.SIGUSR1]


class OnceTests(Case):
    def test_without_the_flag_the_drain_comes_at_the_drain_time_as_before(self):
        d = self.make()
        (_code, why, _n), sent = self.run_once(d)
        self.assertEqual(why, "slice_end")
        self.assertLessEqual(sent[0], 151)

    def test_finish_with_work_in_the_pipeline_holds_the_drain_to_the_hard_deadline(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        with self.pipe(d, ["goal G-1 task T-1"]):
            (_code, why, _n), sent = self.run_once(d, end=9999)
        self.assertEqual(why, "cut")  # the hard deadline, not the drain
        self.assertEqual(sent, [])
        self.assertTrue(any("slice end held: finish mode" in line for line in self.out), self.out)

    def test_finish_with_an_empty_pipeline_ends_the_loop_in_order_within_one_look(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        with self.pipe(d, []):
            (_code, why, _n), sent = self.run_once(d)
        self.assertEqual(why, "finish_empty")
        self.assertLessEqual(sent[0], driver.FINISH_LOOK_S + 1)

    def test_stop_wins_over_finish(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        (self.home / driver.STOP_FLAG).touch()
        self.assertFalse(d.finish_mode())
        with self.pipe(d, ["goal G-1 task T-1"]):
            (_code, why, _n), sent = self.run_once(d)
        self.assertEqual(why, "stop_flag")
        self.assertTrue(sent)

    def test_the_loops_get_the_flag_path_in_their_environment(self):
        d = self.make()
        seen = []
        proc = Fake(self, end=5)
        d.spawn = lambda argv, env: (seen.append(env), proc)[1]
        with mock.patch.object(d, "_collect_research", lambda: None), mock.patch.object(d, "over_cap", lambda: False):
            d.once(100, 90)
        self.assertEqual(seen[0][finish.FILE_ENV], str(self.home / driver.FINISH_FLAG))


class CapTests(Case):
    def test_at_the_cap_with_items_left_the_run_falls_back_to_stop_and_says_the_ids(self):
        d = self.make()
        d.environ = {finish.MAX_HOURS_ENV: "2"}
        (self.home / driver.FINISH_FLAG).touch()
        d.save_finish_state({"since": d.now() - 2 * 3600 - 5})
        with self.pipe(d, ["goal G-1 task T-1", "goal G-1 task T-2"]):
            self.assertTrue(d.finish_cap_check())
        self.assertTrue(d.stop_asked())
        self.assertFalse(d.finish_mode())
        line = [x for x in self.out if "the cap of 2 hours was reached" in x][0]
        self.assertIn("with 2 item(s) left: goal G-1 task T-1, goal G-1 task T-2. The run stops as with STOP.", line)
        self.assertTrue(d.finish_state()["capped"])

    def test_before_the_cap_nothing_changes_and_an_empty_pipeline_never_caps(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        d.save_finish_state({"since": d.now() - 100})
        with self.pipe(d, ["x"]):
            self.assertFalse(d.finish_cap_check())
        d.save_finish_state({"since": d.now() - 99 * 3600})
        with self.pipe(d, []):
            self.assertFalse(d.finish_cap_check())
        self.assertFalse(d.stop_asked())


class RunTests(Case):
    def run_slice(self, d, active):
        self.modes("drain")
        calls = []
        patches = [mock.patch.object(d, name, lambda *a, _n=name, **k: calls.append(_n)) for name in
                   ("revet_plans", "push_seeded_main_goal", "push_seeded_queue", "boot_first_goal", "ask_main_goal", "shadow_flow",
                    "maybe_scan", "maybe_scan_dead")]
        got = (finish.Pipeline(tuple(active), ()), {})
        patches.append(mock.patch.object(d, "finish_pipeline", lambda: got))
        patches.append(mock.patch.object(d, "once", lambda deadline, drain_at, restarts=0: (0, None, 0)))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return d.run(), calls

    def test_without_the_flag_every_step_that_takes_in_work_runs(self):
        d = self.driver(slice_s=4000)
        result, calls = self.run_slice(d, [])
        self.assertIn("push_seeded_queue", calls)
        self.assertIn("boot_first_goal", calls)
        self.assertNotEqual(result.reason, "finish_empty")
        self.assertFalse(any(line.startswith("Project toy: Finish:") for line in self.out))

    def test_finish_with_queue_rows_and_an_empty_pipeline_makes_no_goal_and_ends_in_order(self):
        d = self.driver(slice_s=4000)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.FINISH_FLAG).touch()
        result, calls = self.run_slice(d, [])
        self.assertEqual((result.exit, result.reason), (0, "finish_empty"))
        self.assertEqual(calls, [])
        self.assertEqual(self.spawned, [])
        self.assertIn("Project toy: " + finish.EMPTY_LINE, self.out)

    def test_finish_with_work_left_takes_in_nothing_new_and_prints_the_status_line_once(self):
        d = self.driver(slice_s=4000)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.FINISH_FLAG).touch()
        result, calls = self.run_slice(d, ["goal G-1 task T-2"])
        for name in ("revet_plans", "push_seeded_main_goal", "push_seeded_queue", "boot_first_goal", "ask_main_goal", "shadow_flow"):
            self.assertNotIn(name, calls)
        self.assertNotEqual(result.reason, "finish_empty")  # the slice ends in order, the pipeline is not empty: no empty line
        self.assertNotIn("Project toy: " + finish.EMPTY_LINE, self.out)
        status = [x for x in self.out if "new work is not taken in" in x]
        self.assertEqual(status, ["Project toy: Finish: new work is not taken in; 1 item(s) in the pipeline: goal G-1 task T-2."])

    def test_the_scans_that_file_queue_rows_do_nothing_in_finish_mode(self):
        d = self.driver(slice_s=4000)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.FINISH_FLAG).touch()
        from umwayi import scan, scan_dead
        with mock.patch.object(scan, "maybe_scan", side_effect=AssertionError("scan ran")), \
                mock.patch.object(scan_dead, "maybe_run", side_effect=AssertionError("dead scan ran")):
            self.assertFalse(d.maybe_scan())
            self.assertFalse(d.maybe_scan_dead())

    def test_the_next_slice_starts_in_finish_mode_again_because_the_flag_persists(self):
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.FINISH_FLAG).touch()
        for _ in range(2):
            d = self.driver(slice_s=4000)
            self.run_slice(d, ["goal G-1 task T-2"])
            self.assertTrue((self.home / driver.FINISH_FLAG).exists())
        self.assertEqual(len([x for x in self.out if "new work is not taken in" in x]), 2)

    def test_stop_wins_a_slice_with_both_flags_starts_nothing(self):
        d = self.driver(slice_s=4000)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.FINISH_FLAG).touch()
        (self.home / driver.STOP_FLAG).touch()
        result, calls = self.run_slice(d, [])
        self.assertEqual(result.reason, "stop_flag")

    def test_the_commands_set_and_clear_the_flag(self):
        import dataclasses
        import json
        from pathlib import Path
        file = Path(self.tmp.name) / "projects.json"
        raw = {"version": 1, "projects": [dataclasses.asdict(dataclasses.replace(base.PROJECT, id="self", kind="self", licence=None))]}
        raw["projects"][0].pop("licence")
        raw["projects"][0].pop("deadline")
        file.write_text(json.dumps(raw))
        args = ["self", "--home", str(self.home), "--projects", str(file)]
        self.assertEqual(driver.main(["finish", *args], out=self.out.append), 0)
        self.assertTrue((self.home / driver.FINISH_FLAG).exists())
        self.assertEqual(driver.main(["unfinish", *args], out=self.out.append), 0)
        self.assertFalse((self.home / driver.FINISH_FLAG).exists())

    def test_the_container_copies_the_finish_flag_like_stop(self):
        import tempfile
        from deploy import container, snapshot
        from pathlib import Path
        with tempfile.TemporaryDirectory() as store:
            project = mock.Mock(home=str(self.home))
            self.home.mkdir(parents=True, exist_ok=True)
            (Path(store) / snapshot.FINISH).write_text("")
            container.mirror_flag(project, store)
            self.assertTrue((self.home / driver.FINISH_FLAG).exists())
            (Path(store) / snapshot.FINISH).unlink()
            container.mirror_flag(project, store)
            self.assertFalse((self.home / driver.FINISH_FLAG).exists())


class ProofLineTests(Case):
    def test_an_item_that_leaves_the_pipeline_prints_a_proof_line_with_its_state(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        first = (finish.Pipeline(("goal G-1 task T-1", "goal G-1 task T-2")), {("G-1", "T-1"): "in review", ("G-1", "T-2"): "queued"})
        second = (finish.Pipeline(("goal G-1 task T-2",)), {("G-1", "T-1"): "merged", ("G-1", "T-2"): "running"})
        with mock.patch.object(d, "finish_pipeline", side_effect=[first, second]):
            d.finish_report()
            d.finish_report()
        self.assertIn("Project toy: Finish: goal G-1 task T-1 is finished (merged).", self.out)


class LoopTests(loop_tests.LoopCase):
    """The goal loop in finish mode: a goal that started nothing is not taken in; a started goal's next task starts."""

    def setUp(self):
        super().setUp()
        flag = os.path.join(self.tmp_dir if hasattr(self, "tmp_dir") else os.path.dirname(__file__), "FINISH-test")
        self.flag = flag
        self.addCleanup(lambda: os.path.exists(flag) and os.unlink(flag))
        self.addCleanup(lambda: os.environ.pop(finish.FILE_ENV, None))

    def finish_on(self):
        open(self.flag, "a").close()
        os.environ[finish.FILE_ENV] = self.flag

    def test_no_flag_starts_the_task_as_before(self):
        goal = self.g_ready(2)
        self.loop(goal, passes=1)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_finish_with_a_goal_that_started_no_task_starts_none_and_says_why_once(self):
        goal = self.g_ready(3)
        self.finish_on()
        self.loop(goal, passes=3)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(goal), ["queued"] * 3)
        self.assertEqual(sum(1 for x in self.out if "finish mode" in x and "started no task" in x), 1, self.out)

    def test_finish_with_a_started_goal_still_starts_its_next_task(self):
        goal = self.g_ready(3)
        self.loop(goal, passes=1)  # without the flag: T-01 starts, so the goal is in the pipeline
        self.assertEqual(self.started, [(goal, "T-01")])
        self.finish_on()
        self.loop(goal, passes=1)
        self.assertEqual(self.started[:2], [(goal, "T-01"), (goal, "T-02")], self.text())

    def test_finish_plans_nothing_from_queue_rows(self):
        from umwayi import taskqueue  # noqa: F401
        self.finish_on()
        st = goalloop._State()
        self.assertEqual(goalloop._keep_ready(self.ctx(), goalloop.ALL, st), "skipped")
        self.assertIsNone(goalloop._fill_ready(self.ctx(), goalloop.ALL, st, "made"))


if __name__ == "__main__":
    unittest.main()
