"""deploy/driver.py (G-0256 T-03, T-06): one slice of a project's goal loop, with a stand-in for the loop."""
import calendar
import dataclasses
import io
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from deploy import driver, notify, projects as pj, rootstate
from umwayi import budget, logbook, trouble, units

FAKE = Path(__file__).resolve().parent / "data" / "fake_loop.py"
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
TOPIC = "t" * 24
needs_usr1 = unittest.skipUnless(hasattr(signal, "SIGUSR1"), "no SIGUSR1 on this platform")


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.script = Path(self.tmp.name) / "modes"
        self.out, self.posts, self.spawned, self.cloned, self.clock = [], [], [], [], 0.0
        self.procs = []
        self.addCleanup(self.reap)
        self.on_tick = None
        self.ci_runs = set()  # pull request numbers whose checks still run; no test asks GitHub
        from deploy import shadow as _sh
        self.heads = {}  # pull request number -> its head; "h1" when not given
        from deploy import panelstep as _ps
        for asked in (mock.patch.object(_sh, "ci_running", lambda root, number: number in self.ci_runs),
                      mock.patch.object(_ps, "_gh_head", lambda root, number: self.heads.get(number, "h1"))):
            asked.start()
            self.addCleanup(asked.stop)

    def reap(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdout.close()

    def modes(self, *modes):
        self.script.write_text("\n".join(modes), encoding="utf-8")

    def spawn(self, argv, environ):
        self.spawned.append((argv, environ))
        p = subprocess.Popen([sys.executable, str(FAKE), *argv[3:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=dict(os.environ, FAKE_LOOP=str(self.script)), start_new_session=True, text=True)
        self.procs.append(p)
        return p

    def clone(self, repo, root):
        self.cloned.append(repo)
        os.makedirs(os.path.join(root, ".git"))
        return True

    def sleep(self, seconds):
        self.clock += seconds
        if self.on_tick:
            self.on_tick()
        time.sleep(0.02)

    def post(self, url, data, headers):
        self.posts.append((url, data.decode(), headers))
        return 200

    def driver(self, project=PROJECT, slice_s=400, **kw):
        args = dict(out=self.out.append, spawn=self.spawn, clone=self.clone, mono=lambda: self.clock, sleep=self.sleep,
                    today=lambda: "2026-12-11", environ={notify.TOPIC_ENV: TOPIC}, post=self.post)
        args.update(kw)
        return driver.Driver(project, self.home, slice_s, **args)

    def spend(self, uu):
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        run = f"{len(self.out) + uu:016x}"
        logbook.append(root, budget.entry("2026-12-11", budget.reserve_text(run, "a", "claude-code", uu * units.MICROS_PER_UU),
                                          "x", "x"))


class GateTests(Case):
    def budget_line(self, mode):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        (d.root / "units.yaml").write_text(f"version: 1\nlimits:\n  per_run: 600\n  mode: {mode}\n", encoding="utf-8")
        d.print_budget_mode()
        return [l for l in self.out if l.startswith("Budget mode:")]

    def test_the_budget_mode_is_printed_once_open_and_capped(self):
        """G-0510 (guide G-0371 point 1)."""
        got = self.budget_line("open")
        self.assertEqual(len(got), 1, self.out)
        self.assertEqual(got[0], "Budget mode: open (limits.mode in units.yaml); a task may end over its limit by up to one run, "
                                 "the per run ceiling is 600 UU; worst case of panel renewals: 6594 UU for one task of 500 UU "
                                 "(6 allowances, each ends at most one run of 600 UU over), 32970 UU for a slice with 5 open gap rows; "
                                 "with 3 fix tries in each allowance (a paper bound: a yes of the panel does not give counted fix tries again, "
                                 "a task with its tries used ends at fix_cap): 26376 UU")  # Q-1410: the old text said a yes starts the tries again, the code does not; G-0690h: the figure now also says the fix tries; G-0676v: on purpose; G-0684b: the old figure, 3000, left the task budget out
        self.out.clear()
        got = self.budget_line("capped")
        self.assertEqual(len(got), 1, self.out)
        self.assertTrue(got[0].startswith("Budget mode: capped (limits.mode in units.yaml)"), got)

    def test_the_refusal_of_a_disabled_project_names_the_one_setting(self):
        self.driver(dataclasses.replace(PROJECT, enabled=False)).run()
        self.assertTrue(any("is not enabled in the projects file. Nothing was started." in l
                            and "The owner enables the project in deploy/projects.json (one setting) before a slice runs." in l
                            for l in self.out), self.out)

    def test_a_project_that_is_not_enabled_starts_nothing(self):
        r = self.driver(dataclasses.replace(PROJECT, enabled=False)).run()
        self.assertEqual((r.exit, r.reason, self.spawned, self.cloned), (3, "not_enabled", [], []))

    def test_the_stop_flag_starts_nothing_and_the_commands_set_and_clear_it(self):
        file = Path(self.tmp.name) / "projects.json"
        raw = {"version": 1, "projects": [dataclasses.asdict(dataclasses.replace(PROJECT, id="self", kind="self", licence=None))]}
        raw["projects"][0].pop("licence")
        raw["projects"][0].pop("deadline")
        import json
        file.write_text(json.dumps(raw))
        base = ["self", "--home", str(self.home), "--projects", str(file)]
        self.assertEqual(driver.main(["stop", *base], out=self.out.append), 0)
        self.assertTrue((self.home / driver.STOP_FLAG).exists())
        self.assertEqual(driver.main(["run", *base], out=self.out.append, spawn=self.spawn, clone=self.clone), 0)
        self.assertEqual(self.spawned, [])
        self.assertEqual(driver.main(["go", *base], out=self.out.append), 0)
        self.assertFalse((self.home / driver.STOP_FLAG).exists())
        for bad in (["run"], ["nope", "self"], ["run", "other", "--projects", str(file)],
                    ["run", *base, "--slice-seconds", "5"]):
            self.assertEqual(driver.main(bad, out=self.out.append), 64, bad)

    def test_a_project_past_its_deadline_starts_nothing(self):
        r = self.driver(dataclasses.replace(PROJECT, deadline="2026-12-10")).run()
        self.assertEqual((r.exit, r.reason, self.spawned, self.cloned), (3, "deadline_passed", [], []))
        self.modes("exit 0")
        self.assertEqual(self.driver(dataclasses.replace(PROJECT, deadline="2026-12-11")).run().exit, 0)  # its last day

    def test_the_first_start_clones_into_the_home_and_installs_the_hook(self):
        self.modes("exit 0")
        r = self.driver().run()
        self.assertEqual((r.exit, r.reason), (0, "loop_ended"), self.out)
        self.assertEqual(self.cloned, [PROJECT.repo])
        hook = self.home / "root" / ".git" / "hooks" / "pre-push"
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertIn("deploy.safety prepush hackathon", hook.read_text())
        self.modes("exit 0")
        self.driver().run()
        self.assertEqual(len(self.cloned), 1)  # not again

    def test_a_repo_that_is_not_public_or_a_failed_clone_starts_nothing(self):
        r = self.driver(fetch=lambda url: (404, {})).run()
        self.assertEqual((r.exit, r.reason, self.cloned, self.spawned), (2, "repo_not_public", [], []))
        r = self.driver(clone=lambda repo, root: False).run()
        self.assertEqual((r.exit, r.reason, self.spawned), (2, "clone_failed", []))

    def test_at_the_daily_cap_or_with_an_unreadable_ledger_nothing_starts(self):
        self.spend(50)
        (self.home / "root" / ".git").mkdir()
        r = self.driver().run()
        self.assertEqual((r.exit, r.reason, self.spawned), (3, "daily_cap", []))
        with mock.patch.object(rootstate, "spent_today_uu", return_value=None):
            self.assertEqual(self.driver().run().reason, "ledger_unreadable")  # G-0716w (E43-04)


class HelperLogTests(Case):
    """G-0263: the helper versions the container read are one logbook entry at every slice start."""

    def test_the_versions_and_the_pin_are_one_entry_and_a_laptop_run_writes_none(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(environ={"UMWAYI_HELPER_VERSIONS": "claude 2.1.346, muse 1.4.28", "UMWAYI_HELPER_PIN": "2.1.346"})
        self.assertTrue(d.log_helpers())
        text = (self.home / "root" / "LOGBOOK.md").read_text(encoding="utf-8")
        self.assertIn("Slice start of project toy: helper versions: claude 2.1.346, muse 1.4.28; pin: 2.1.346", text)
        self.assertFalse(self.driver().log_helpers())  # nothing was read: nothing is written
        self.assertEqual(text, (self.home / "root" / "LOGBOOK.md").read_text(encoding="utf-8"))

    def test_text_that_is_not_plain_versions_never_reaches_the_logbook(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(environ={"UMWAYI_HELPER_VERSIONS": "claude 1.0.0\n## 2026-12-11 planted", "UMWAYI_HELPER_PIN": "x"})
        self.assertFalse(d.log_helpers())
        self.assertFalse((self.home / "root" / "LOGBOOK.md").exists())


class SliceTests(Case):
    def test_the_loop_is_started_with_the_tool_and_the_projects_root(self):
        self.modes("exit 0")
        self.driver().run()
        argv, environ = self.spawned[0]
        self.assertEqual(argv[1:], ["-m", "umwayi", "--root", str(self.home / "root"), "goal", "loop", "all",
                                    "--wait-seconds", "60"])
        self.assertEqual(environ["PYTHONPATH"], driver.TOOL)
        self.assertTrue(any(line.startswith("[toy] fake loop: exit 0") for line in self.out))

    def test_a_loop_that_asks_to_be_started_again_is_started_again(self):
        self.modes("restart", "restart", "exit 0")
        r = self.driver().run()
        self.assertEqual((r.exit, r.reason, r.restarts, len(self.spawned)), (0, "loop_ended", 2, 3), self.out)

    def test_restarts_are_bounded_and_an_exit_3_without_the_line_is_not_one(self):
        self.modes(*["restart"] * 5)
        with mock.patch.object(driver, "MAX_RESTARTS", 2):
            r = self.driver().run()
        self.assertEqual((r.exit, r.reason, r.restarts, len(self.spawned)), (3, "loop_asked", 2, 3))
        self.spawned.clear()
        self.modes("exit 3", "exit 0")
        r = self.driver().run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (3, "loop_asked", 1))

    def logged_lines(self, modes):
        """How many `[toy] ...` lines every spawned loop child has logged once `modes` children started. A
        `restart` child logs three lines (its start, the fast forward line and the restart line); any other mode
        logs one. The driver's reader thread appends each line to the tail before it reaches the log, so when the
        log holds them the restart check sees them too."""
        return sum(3 if mode == "restart" else 1 for mode in modes[:len(self.spawned)])

    def draining_sleep(self, modes):
        """Q-0628: `Case.sleep` with the same fake clock, but each call also waits (bounded, real time) until
        every line of every spawned loop child reached the log. The restart check reads the reader thread's
        tail, so without the wait a slow machine misses a restart by timing. The fake clock still moves by
        exactly the asked seconds per call and nothing else reads the wait."""
        real = self.sleep

        def sleep(seconds):
            real(seconds)
            end = time.monotonic() + 30
            while sum(1 for line in self.out if line.startswith("[toy]")) < self.logged_lines(modes):
                if time.monotonic() >= end:
                    break
                time.sleep(0.005)
        return sleep

    def test_the_restart_cap_is_a_rate_over_an_hour_and_not_a_count_for_the_slice(self):
        # scan 16 (Q-0382): restarts spread over the day never used up the slice's count; a burst still is bounded
        modes = ["restart"] * 5 + ["exit 0"]
        self.modes(*modes)
        self.sleep = self.draining_sleep(modes)  # the driver's clock stays fake; only this test waits out the readers
        with mock.patch.object(driver, "MAX_RESTARTS", 2), mock.patch.object(driver, "RESTART_WINDOW_S", 0):
            r = self.driver().run()  # with no window nothing is recent, so every restart is taken
        self.assertEqual((r.exit, r.reason, r.restarts, len(self.spawned)), (0, "loop_ended", 5, 6), self.out)

    def test_the_watchdog_bites_only_when_nothing_moved_for_long_and_no_task_runs(self):
        # scan 12 (Q-0378): a loop that could move nothing held its slice to the end, up to six hours
        d = self.driver()
        clock, marks = [0], [((), (), (), ())]
        d.mono = lambda: clock[0]
        d.mark = lambda: marks[0]
        watch = {}
        self.assertFalse(d.stuck(watch))                      # first seen
        clock[0] = driver.WATCHDOG_S - 1
        self.assertFalse(d.stuck(watch))
        clock[0] = driver.WATCHDOG_S
        self.assertTrue(d.stuck(watch))                       # the same mark for the whole time
        marks[0] = ((), ((("G-0001", "T-01"), "in review"),), (), ())
        self.assertFalse(d.stuck(watch))                      # something moved: the time starts again
        clock[0] += driver.WATCHDOG_S * 3
        marks[0] = ((), ((("G-0001", "T-01"), "running"),), (), ())
        self.assertFalse(d.stuck(watch))                      # a task is being built: never cut
        clock[0] += driver.WATCHDOG_S * 3
        self.assertFalse(d.stuck(watch))
        marks[0] = None
        self.assertFalse(d.stuck(watch))                      # a root that cannot be read is not stuck
        self.assertIn("watchdog", driver.ENDED)

    def test_a_state_file_is_written_whole_or_not_at_all(self):
        # scan 14 (Q-0380): a rename, so a kill in the middle leaves the old file and no temporary file is left behind
        d = self.driver()
        self.home.mkdir(parents=True, exist_ok=True)
        d._write_json(driver.MERGE_ASKED, {"7": "h1"})
        with mock.patch.object(driver.fsutil.os, "replace", side_effect=OSError("cut")):
            d._write_json(driver.MERGE_ASKED, {"7": "h2", "9": "h1"})
        self.assertEqual(json.loads((self.home / driver.MERGE_ASKED).read_text(encoding="utf-8")), {"7": "h1"})
        self.assertEqual(sorted(p.name for p in self.home.iterdir() if p.name.endswith(".tmp")), [])

    def test_a_failed_loop_is_exit_2(self):
        self.modes("exit 2")
        r = self.driver().run()
        self.assertEqual((r.exit, r.reason, r.loop_code), (2, "loop_failed", 2))

    @needs_usr1
    def test_before_the_end_of_the_slice_the_loop_is_asked_to_drain_and_ends_in_order(self):
        self.modes("drain")
        r = self.driver(slice_s=400).run()
        self.assertEqual((r.exit, r.reason, r.loop_code), (0, "slice_end", 0), self.out)
        self.assertGreaterEqual(self.clock, 400 - driver.drain_window(400))
        self.assertLess(self.clock, 400)
        self.assertTrue(any("asked to end after the work in hand" in line for line in self.out))

    @needs_usr1
    def test_the_stop_flag_drains_a_running_loop_within_a_second(self):
        self.modes("drain")
        self.on_tick = lambda: (self.home / driver.STOP_FLAG).touch() if self.clock == 5 else None
        r = self.driver(slice_s=4000).run()
        self.assertEqual((r.exit, r.reason), (0, "stop_flag"))
        self.assertLess(self.clock, 30)

    @needs_usr1
    def test_spend_that_reaches_the_cap_during_a_slice_drains_the_loop(self):
        self.modes("drain")
        self.on_tick = lambda: self.spend(60) if self.clock == 3 else None
        r = self.driver(slice_s=20000).run()
        self.assertEqual((r.exit, r.reason), (0, "daily_cap"))
        self.assertLess(self.clock, 200)

    def test_a_loop_that_does_not_end_is_cut_at_the_end_of_the_slice(self):
        self.modes("deaf")
        with mock.patch.object(driver, "TERM_GRACE_S", 2):
            r = self.driver(slice_s=100).run()
        self.assertEqual((r.exit, r.reason), (2, "cut"))
        self.assertIsNotNone(self.procs[0].poll())
        self.assertTrue(any("found lost by the next start and goes on" in line for line in self.out))


class ParallelTests(Case):
    def two(self, **kw):
        return self.driver(dataclasses.replace(PROJECT, loops=2), **kw)

    def test_a_project_with_two_loops_runs_two_side_by_side_and_ends_when_both_ended(self):
        self.modes("exit 0", "exit 0")
        r = self.two().run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 2), self.out)

    def test_the_worst_exit_of_the_loops_is_the_slices_and_one_that_asks_is_started_again_alone(self):
        self.modes("exit 0", "exit 2")
        self.assertEqual(self.two().run().exit, 2)
        self.spawned.clear()
        self.modes("restart", "exit 0", "exit 0")
        r = self.two().run()
        self.assertEqual((r.exit, r.restarts, len(self.spawned)), (0, 1, 3), self.out)

    @needs_usr1
    def test_a_drain_reaches_every_loop(self):
        self.modes("drain", "drain")
        r = self.two(slice_s=400).run()
        self.assertEqual((r.exit, r.reason), (0, "slice_end"), self.out)
        self.assertEqual(len([line for line in self.out if "asked to end after the work in hand" in line]), 2)


class LaneTests(Case):
    """The owner, 2026-12-13: planning, building and review are separate lanes that go side by side."""

    def lanes(self, loops=1, **kw):
        return self.driver(dataclasses.replace(PROJECT, loops=loops, lanes=True), **kw)

    def spawn_in_order(self, argv, environ):
        """Start one stand-in and wait until it has taken its line of the script, so the next one takes the next line."""
        before = self.script.read_text(encoding="utf-8")
        p = self.spawn(argv, environ)
        for _ in range(500):
            if self.script.read_text(encoding="utf-8") != before or p.poll() is not None:
                break
            time.sleep(0.01)
        return p

    def lane_words(self):
        return [environ.get(driver.LANE_ENV) for _argv, environ in self.spawned]

    def test_a_project_with_lanes_starts_its_build_loops_and_one_plan_loop_and_names_each_lane(self):
        self.modes("exit 0", "exit 0", "exit 0")
        r = self.lanes(loops=2).run()
        self.assertEqual((r.exit, r.reason), (0, "loop_ended"), self.out)
        self.assertEqual(self.lane_words(), ["build", "build", "plan"])

    def test_three_build_loops_and_one_plan_loop_start_together_and_each_has_a_name_with_a_number(self):
        # G-0564: the five minute digest tells the loops of one project apart by these names
        self.modes("exit 0", "exit 0", "exit 0", "exit 0")
        r = self.lanes(loops=3).run()
        self.assertEqual((r.exit, r.reason), (0, "loop_ended"), self.out)
        self.assertEqual(self.lane_words(), ["build", "build", "build", "plan"])
        self.assertEqual([environ.get(driver.LOOP_ENV) for _argv, environ in self.spawned],
                         ["build-1", "build-2", "build-3", "plan-1"])
        said = [line for line in self.out if "Loop " in line and " started" in line]
        self.assertEqual([line.split("] ", 1)[1] for line in said],
                         ["Loop build-1 started", "Loop build-2 started", "Loop build-3 started", "Loop plan-1 started"])

    def test_a_project_without_lanes_names_its_loops_loop_and_a_number_and_ignores_the_drivers_own_name(self):
        self.modes("exit 0")
        self.driver(environ={driver.LOOP_ENV: "plan-9"}).run()
        self.assertEqual([environ.get(driver.LOOP_ENV) for _argv, environ in self.spawned], ["loop-1"])

    def test_a_project_without_lanes_names_no_lane_whatever_the_drivers_own_environment_says(self):
        self.modes("exit 0")
        self.driver(environ={driver.LANE_ENV: "plan"}).run()
        self.assertEqual(self.lane_words(), [None])

    @needs_usr1
    def test_when_every_build_loop_ended_the_plan_lane_is_asked_to_end_and_the_slice_ends(self):
        self.modes("exit 0", "drain")  # the build loop ends; the plan loop goes on until it is asked
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order  # two stand-ins that start at once may take each other's line
        r = d.run()
        self.assertEqual((r.exit, r.reason), (0, "loop_ended"), self.out)
        self.assertEqual(len([line for line in self.out if "Loop: asked to end after the work in hand" in line]), 1)
        self.assertEqual(len([line for line in self.out if "every build loop ended" in line]), 1)

    @needs_usr1
    def test_the_panel_acts_during_the_slice_in_a_program_of_its_own_and_the_loops_are_not_asked_to_end(self):
        steps = []
        for lanes, want in ((True, "slice_end"), (False, "panel_work")):
            drv = self.lanes(slice_s=400) if lanes else self.driver(slice_s=400)
            drv.projects_file = "/the/projects.json"
            self.spawned.clear()
            work = [True]
            self.modes("drain", "drain", "exit 0")  # the two loops, then the review lane's program
            with mock.patch.object(drv, "panel_work", lambda: bool(work and work.pop())), \
                    mock.patch.object(drv, "judge_new", lambda: steps.append("judge")), \
                    mock.patch.object(drv, "merge_judged", lambda: steps.append("merge")), \
                    mock.patch.object(drv, "vote_waiting", lambda **kw: steps.append("vote")):
                r = drv.run()
            self.assertEqual(r.reason, want, self.out)
            self.assertFalse(drv.review_going())
            reviews = [argv for argv, _env in self.spawned if "review" in argv]
            self.assertEqual(len(reviews), 1 if lanes else 0)
            if lanes:
                # G-0711a (E38-43): the lane is told the slice and its end. G-0715g: the whole command, the one number left is the deadline's epoch
                self.assertEqual(len(reviews[0]), 13, reviews[0])
                self.assertEqual(reviews[0][:11], [sys.executable, "-m", "deploy.driver", "review", "toy", "--home", str(self.home),
                                                   "--projects", "/the/projects.json", "--slice-seconds", "400"])
                self.assertEqual(reviews[0][11], "--deadline")
                self.assertTrue(time.time() - 5 < float(reviews[0][12]) <= time.time() + 405, reviews[0])
        # in this program the steps run only after a slice: during it they are the review program's, never a thread's
        self.assertEqual(steps, ["vote", "judge", "merge", "vote", "vote"] * 2)  # G-0476: the answers, the pull requests, the plans and queue, the rechecks
        self.assertEqual(len([line for line in self.out if "in the review lane, while the loops go on" in line]), 1)
        self.assertTrue(any("(review pass 1 of this slice)" in line for line in self.out), self.out)  # G-0618 7h: each start says its own pass

    @needs_usr1
    def test_with_no_projects_file_the_review_lane_cannot_start_and_the_loops_end_as_without_lanes(self):
        drv = self.lanes(slice_s=400)  # a driver that was not started from a projects file
        self.modes("drain", "drain")
        with mock.patch.object(drv, "panel_work", lambda: True), mock.patch.object(drv, "judge_new", lambda: 0), \
                mock.patch.object(drv, "merge_judged", lambda: 0), mock.patch.object(drv, "vote_waiting", lambda **kw: 0):
            r = drv.run()
        self.assertEqual(r.reason, "panel_work", self.out)
        self.assertEqual(len(self.spawned), 2)

    @needs_usr1
    def test_a_second_review_never_starts_while_one_is_going(self):
        d = self.lanes()
        d.projects_file = "/the/projects.json"
        self.modes("drain")
        self.assertTrue(d.review_beside())
        self.assertTrue(d.review_going())
        self.assertFalse(d.review_beside())
        self.assertEqual(len(self.spawned), 1)
        d._end(d._review[0])
        d.review_wait()
        self.assertFalse(d.review_going())

    def test_the_review_command_runs_the_panels_steps_once_in_its_own_main_thread(self):
        # 2026-12-13, the first run with lanes: as a thread, every logbook write of the panel failed (the logbook sets
        # signal handlers, which Python allows in the main thread only), so an accepted plan was never approved
        import json
        import threading
        from deploy import shadow as sh
        self.addCleanup(setattr, sh, "BESIDE", sh.BESIDE)
        seen = []
        file = Path(self.tmp.name) / "projects.json"
        for lanes in (True, False):
            raw = dataclasses.asdict(dataclasses.replace(PROJECT, id="self", kind="self", licence=None, lanes=lanes))
            raw.pop("licence")
            raw.pop("deadline")
            file.write_text(json.dumps({"version": 1, "projects": [raw]}))
            with mock.patch.object(driver.Driver, "judge_new",
                                   lambda d: seen.append(("judge", threading.current_thread() is threading.main_thread(), sh.BESIDE))), \
                    mock.patch.object(driver.Driver, "merge_judged", lambda d: seen.append("merge")), \
                    mock.patch.object(driver.Driver, "vote_waiting", lambda d: seen.append("vote")):
                self.assertEqual(driver.main(["review", "self", "--home", str(self.home), "--projects", str(file)],
                                             out=self.out.append), 0)
        self.assertEqual(seen, [("judge", True, True), "merge", "vote", ("judge", True, False), "merge", "vote"])
        self.assertEqual(self.spawned, [])  # the command starts no loop
        source = Path(driver.__file__).read_text(encoding="utf-8")
        self.assertNotIn("Thread(target=self.review_steps", source)

    def test_an_error_in_the_review_steps_is_said_and_ends_nothing(self):
        d = self.lanes()
        with mock.patch.object(d, "judge_new", mock.Mock(side_effect=RuntimeError("a judge broke"))):
            d.review_steps()
        self.assertTrue(any("the review lane met an error" in line for line in self.out))

    @needs_usr1
    def test_a_wanted_fix_try_does_not_end_the_loops(self):  # G-0568: it runs beside them, on its task's own worktree
        d = self.lanes(slice_s=400)
        self.modes("drain", "drain")
        with mock.patch.object(d, "fix_wanted", lambda: {"7": {"goal": "G-0001", "task": "T-01", "head": "h"}}), \
                mock.patch.object(d, "merge_judged", lambda: 0), mock.patch.object(d, "judge_new", lambda: 0), \
                mock.patch.object(d, "vote_waiting", lambda **kw: 0):
            r = d.run()
        self.assertNotEqual(r.reason, "panel_work", self.out)

    def test_a_judge_of_a_project_with_lanes_is_started_with_a_run_id_so_it_runs_beside_a_build(self):
        from deploy import shadow as sh
        plain = sh.judge_argv("/r", "a", beside=False)
        self.assertEqual(plain[1:], ["-m", "umwayi", "--root", "/r", "agent", "run", "a", "-"])
        beside = sh.judge_argv("/r", "a", beside=True)
        self.assertEqual(beside[:-2], plain)
        self.assertEqual(beside[-2], "--run-id")
        self.assertRegex(beside[-1], r"^[0-9a-f]{16}$")
        self.assertNotEqual(beside[-1], sh.judge_argv("/r", "a", beside=True)[-1])  # a fresh id for each run
        self.addCleanup(setattr, sh, "BESIDE", sh.BESIDE)
        for drv, want in ((self.lanes(), True), (self.driver(), False)):
            self.modes("exit 0", "exit 0")
            drv.run()
            self.assertIs(sh.BESIDE, want)
            self.assertEqual("--run-id" in sh.judge_argv("/r", "a"), want)


class ShadowTests(Case):
    def setUp(self):
        super().setUp()
        from deploy import shadow as sh
        table = {"a": "claude-code", "b": "muse", "c": "opencode", "a-guide": "claude-code"}
        ok = mock.patch.object(sh, "platforms_of", lambda root, names: [table.get(n) for n in names])
        ok.start()
        self.addCleanup(ok.stop)
        self.judged = []
        self.pulls = {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9}

    def judge(self, root, number, builder, names, file, **kw):
        self.judged.append((number, builder, tuple(names)))
        with open(file, "a", encoding="utf-8") as f:
            import json
            from umwayi import panel
            f.write(json.dumps(panel.shadow_row(number, "docs", "merge", False)) + "\n")

    def run_shadow(self, project, builder="b"):
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {}, (), dict(self.pulls))
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"builder": builder}):
            return d.judge_new(judge=self.judge)

    def test_a_project_with_a_panel_has_each_new_pull_request_judged_once(self):
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(self.run_shadow(project), 2)
        self.assertEqual(self.judged, [(7, "b", ("a", "b", "c")), (9, "b", ("a", "b", "c"))])
        self.assertEqual(self.run_shadow(project), 0)  # both have a row now
        self.assertEqual(len(self.judged), 2)

    def test_an_author_of_the_same_helper_as_a_member_is_judged_by_the_two_others(self):
        """The owner, 2026-12-12: the guide and the builder share the Claude Code seat, so a pull request built by an
        agent that is not one of the three names is still judged, as long as its helper has a seat."""
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(self.run_shadow(project, builder="a-guide"), 2)
        self.assertEqual([j[1] for j in self.judged], ["a-guide", "a-guide"])
        from deploy import shadow as sh
        self.assertEqual(sh.seat_of(self.home / "root", "a-guide", ["a", "b", "c"]), "a")
        roles = sh.judges_for("a-guide", ["a", "b", "c"], "ab" * 16, "pr 7", root=self.home / "root")
        self.assertEqual((roles.builder, sorted(roles.judges)), ("a-guide", ["b", "c"]))

    def test_no_panel_a_builder_outside_it_the_stop_flag_or_the_cap_judge_nothing(self):
        self.assertEqual(self.run_shadow(PROJECT), 0)
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(self.run_shadow(project, builder="someone-else"), 0)
        self.assertTrue(any("no seat in the panel" in line for line in self.out))
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.STOP_FLAG).touch()
        self.assertEqual(self.run_shadow(project), 0)
        (self.home / driver.STOP_FLAG).unlink()
        self.spend(50)
        self.assertEqual(self.run_shadow(project), 0)
        self.assertEqual(self.judged, [])

    def test_a_pull_request_whose_checks_still_run_is_passed_over_and_the_next_one_is_looked_at(self):
        # the owner, 2026-12-12: CI takes long; it is waited for in the background and no helper run is spent early
        from deploy import shadow as sh
        self.assertTrue(sh.checks_running([{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "IN_PROGRESS", "conclusion": ""}]))
        self.assertTrue(sh.checks_running([{"state": "PENDING"}]))
        self.assertTrue(sh.checks_running([{"status": "QUEUED"}]))
        self.assertFalse(sh.checks_running([{"status": "COMPLETED", "conclusion": "FAILURE"}, {"state": "SUCCESS"}]))
        self.assertFalse(sh.checks_running([]))
        # green: a check run has a conclusion, a commit status (a deploy preview) has only a state. Pull request 375 had
        # every check passed and was not green, because the commit status has no conclusion.
        run_ok = {"name": "plan", "status": "COMPLETED", "conclusion": "SUCCESS", "state": None}
        status_ok = {"context": "preview", "status": None, "conclusion": None, "state": "SUCCESS"}
        result_ok = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
        self.assertTrue(sh.checks_green([run_ok, status_ok, {"status": "COMPLETED", "conclusion": "SKIPPED"}, result_ok]))
        self.assertFalse(sh.checks_green([run_ok, status_ok, {"status": "COMPLETED", "conclusion": "SKIPPED"}]))
        for bad in ({"status": "COMPLETED", "conclusion": "FAILURE"}, {"status": "IN_PROGRESS", "conclusion": ""},
                    {"status": None, "conclusion": None, "state": "PENDING"}, {"state": "FAILURE"}, {"state": "ERROR"},
                    {"status": "COMPLETED", "conclusion": "CANCELLED"}, {}, "x"):
            self.assertFalse(sh.checks_green([run_ok, bad]), bad)
        self.assertFalse(sh.checks_green([]))
        # Pull request 385, 2026-12-13: a draft's test jobs are skipped, which read as green and as not running, so the
        # panel voted before one test had run. Skipped jobs alone are CI that is still to come.
        skipped = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SKIPPED"}
        ran = {"workflowName": "tests", "name": "plan", "status": "COMPLETED", "conclusion": "SUCCESS"}
        preview = {"workflowName": "", "name": "Preview Comments", "status": "COMPLETED", "conclusion": "SUCCESS"}
        deploy_ok = {"context": "preview", "state": "SUCCESS"}  # a commit status as GitHub lists it: no status, no conclusion
        draft_list = [skipped, dict(skipped, name="plan"), deploy_ok, preview]
        self.assertTrue(sh.checks_not_started(draft_list))
        self.assertFalse(sh.checks_green(draft_list))
        self.assertFalse(sh.checks_running(draft_list))  # nothing runs, and still it is not judged: ci_running says so
        after = draft_list + [ran, dict(ran, name="result")]  # the real run ended; the draft's skipped jobs stay in the list
        self.assertFalse(sh.checks_not_started(after))
        self.assertTrue(sh.checks_green(after))
        self.assertFalse(sh.checks_not_started([deploy_ok, preview]))  # no workflow job at all: not held back here
        self.assertFalse(sh.checks_not_started([]))
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.ci_runs = {7}
        self.assertEqual(self.run_shadow(project), 1)
        self.assertEqual([n for n, _b, _names in self.judged], [9])  # 7 still runs: only 9 was judged
        self.assertTrue(any("the checks of pull request #7 still run" in line for line in self.out))
        self.ci_runs = set()
        self.assertEqual(self.run_shadow(project), 1)  # its checks ended: now it is judged
        self.assertEqual([n for n, _b, _names in self.judged], [9, 7])
        asked = []
        self.ci_runs = {7}
        d = self.driver(project)
        state = rootstate.RootState(False, 0, (), {}, (), dict(self.pulls))
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), mock.patch.object(gs, "read_goal", return_value={"builder": "b"}):
            self.assertEqual(d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number)), 1)
        self.assertEqual(asked, [9])  # the merge step went on to the next pull request and did not vote on 7

    def panel_state(self, tasks=None, plans=(), pulls=None):
        return rootstate.RootState(False, 0, (), dict(tasks or {}), tuple(plans), dict(self.pulls if pulls is None else pulls))

    def test_the_veto_window_is_a_recorded_time_and_the_merge_is_finished_after_it_with_no_new_vote(self):
        # the owner, 2026-12-12: the driver slept 30 minutes inside the merge step and did nothing else
        import json
        from deploy import panelstep
        from umwayi import goalstate as gs, panel
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.run_shadow(project)
        d = self.driver(project)
        clock = [1000.0]
        d.now = lambda: clock[0]
        votes, finished = [], []
        pulls = {("G-0001", "T-01"): 7}

        def merge(root, number, *a, defer=False, **kw):
            votes.append((number, defer))
            return panelstep.WAITING, self.heads.get(number, "h1")

        def finish(root, number, head, **kw):
            finished.append((number, head))
            return panelstep.MERGED, "agree"

        def go():
            with mock.patch.object(rootstate, "read", return_value=self.panel_state(tasks={k: "in review" for k in pulls}, pulls=pulls)), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
                return d.merge_judged(merge=merge, finish=finish), d.panel_work()

        self.assertEqual(go(), (1, False))                       # voted once; the window is open: no panel work, slices go on
        self.assertEqual(votes, [(7, True)])                     # asked not to sleep
        wait = json.loads((self.home / driver.MERGE_WAITS).read_text())["7"]
        self.assertEqual(wait, {"head": "h1", "at": 1000.0 + panel.VETO_MINUTES * 60})
        clock[0] += 60
        self.assertEqual((go(), votes, finished), ((0, False), [(7, True)], []))   # inside the window: no vote, no merge
        clock[0] += panel.VETO_MINUTES * 60
        with mock.patch.object(rootstate, "read", return_value=self.panel_state(tasks={k: "in review" for k in pulls}, pulls=pulls)), \
                mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
            self.assertTrue(d.panel_work())                      # the window has passed: the loop is told to hand over
        self.assertEqual(go()[0], 1)
        self.assertEqual((votes, finished), ([(7, True)], [(7, "h1")]))            # finished with no new vote
        self.assertEqual(json.loads((self.home / driver.MERGE_WAITS).read_text()), {})
        # a head that moved inside the window is judged again, never merged on the old vote
        self.assertEqual(go()[0], 1)
        self.heads[7] = "h2"
        clock[0] += panel.VETO_MINUTES * 60 + 1
        self.assertEqual(go()[0], 1)
        self.assertEqual((len(votes), finished), (3, [(7, "h1")]))
        # a restart keeps the window: a new driver reads the same file
        again = self.driver(project)
        again.now = lambda: clock[0]
        self.assertEqual(again._merge_waits()["7"]["head"], "h2")

    def test_a_fix_try_that_could_not_start_beside_a_build_is_started_later_with_no_new_vote(self):
        # with lanes the judges vote while a task is being built, and a fix try needs the root to itself
        from deploy import panelstep
        from umwayi import goalstate as gs
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True, lanes=True)
        self.run_shadow(project)
        self.pulls = {("G-0001", "T-01"): 7}
        votes, starts, left = [], [], ["not_started"]
        d = self.driver(project)

        def merge(root, number, *a, **kw):
            votes.append((number, kw.get("fix_waits")))
            return panelstep.REFUSED, panelstep.FIX_WAITS + "tests_missing"

        def start(root, goal, task, at, out):
            starts.append((goal, task, at))
            return left[0]

        def go():
            with mock.patch.object(rootstate, "read", return_value=self.panel_state()), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}), \
                    mock.patch.object(panelstep, "fix_after_reject", start):
                return d.merge_judged(merge=merge)

        self.assertEqual((go(), votes), (1, [(7, True)]))
        head = d.fix_wanted()["7"]["head"]                  # two rejects, and the fix try could not start
        self.assertEqual((go(), len(votes)), (0, 1))        # asked to start again: no new vote at this head
        self.assertEqual((starts, d.fix_wanted()["7"]["tries"]), ([("G-0001", "T-01", head)], 1))
        left[0] = "in review"                               # the root is free now: the try runs
        go()
        self.assertEqual((len(starts), d.fix_wanted()), (2, {}))
        self.assertTrue(any("after the reject of pull request #7 ended as in review" in line for line in self.out))
        # a head that moved meanwhile drops the wish; so does a try that could not start three times
        d._write_json(driver.FIX_WANTED, {"7": {"goal": "G-0001", "task": "T-01", "head": "older", "tries": 0}})
        go()
        self.assertEqual((d.fix_wanted(), len(starts)), ({}, 2))
        left[0] = "not_started"
        d._write_json(driver.FIX_WANTED, {"7": {"goal": "G-0001", "task": "T-01", "head": head, "tries": 0}})
        for _ in range(driver.MAX_FIX_STARTS):
            go()
        self.assertEqual(d.fix_wanted(), {})
        # Q-0320: a try that a rule blocked left the task in review at the same head, so it is tried again, and after
        # three it is left to the owner and said
        left[0] = panelstep.BLOCKED
        d._write_json(driver.FIX_WANTED, {"7": {"goal": "G-0001", "task": "T-01", "head": head, "tries": 0}})
        go()
        self.assertEqual(d.fix_wanted()["7"]["tries"], 1)
        for _ in range(driver.MAX_FIX_STARTS - 1):
            go()
        self.assertEqual(d.fix_wanted(), {})
        self.assertTrue(any("did not get through 3 times. It is left to the owner." in line for line in self.out))
        self.assertTrue(any("It is left to the owner." in line for line in self.out))

    def test_a_refused_merge_is_not_asked_again_at_the_same_head_and_is_asked_again_when_the_head_moves(self):
        # each ask costs two helper runs; under `keep` the same refused pull request would be voted on every few minutes
        from deploy import panelstep
        from umwayi import goalstate as gs
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.run_shadow(project)  # both pull requests have a shadow row now
        asked, answer = [], [(panelstep.REFUSED, "guard_list")]
        d = self.driver(project)

        def go():
            with mock.patch.object(rootstate, "read", return_value=self.panel_state()), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number) or answer[0])

        self.assertEqual((go(), asked), (2, [7, 9]))     # H-06: a refusal goes on to the next pull request in the same pass
        self.assertEqual((go(), asked), (0, [7, 9]))     # both refused at their heads: nobody is asked, nothing is spent
        self.heads[7] = "h2"                              # a fix was pushed
        self.assertEqual((go(), asked), (1, [7, 9, 7]))
        answer[0] = (panelstep.MERGED, "agree")
        self.heads[9] = "h3"
        self.assertEqual((go(), asked), (1, [7, 9, 7, 9]))
        self.assertNotIn("9", d._merge_asked())           # a merged pull request is not remembered as refused

    def test_a_merge_refused_for_red_checks_is_asked_again_at_the_same_head_once_the_checks_are_green(self):
        # pull request 402, 2026-12-14: refused for ci_not_green while a failed shard was run again; the rerun passed at
        # the same head and nothing ever asked again, so a green pull request with two accepts stayed open
        from deploy import panelstep
        from umwayi import goalstate as gs
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.run_shadow(project)
        asked, answer, green, reads = [], [(panelstep.REFUSED, "ci_not_green")], [False], []
        d = self.driver(project)

        def is_green(root, number):
            reads.append(number)
            return green[0]

        def go():
            with mock.patch.object(rootstate, "read", return_value=self.panel_state()), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number) or answer[0], green=is_green)

        self.assertEqual((go(), asked), (2, [7, 9]))        # H-06: both are refused in one pass
        self.assertEqual(d._merge_asked()["7:why"], "ci_not_green")
        answer[0] = (panelstep.REFUSED, "guard_list")
        self.assertEqual((go(), asked, reads), (0, [7, 9], [7, 9]))  # the checks of both are still red: nobody is asked
        green[0] = None                                      # GitHub does not answer: still refused
        self.assertEqual((go(), asked), (0, [7, 9]))
        green[0] = True                                      # the rerun passed, the head did not move
        answer[0] = (panelstep.WAITING, self.heads.get(7, "h"))
        self.assertEqual((go(), asked), (1, [7, 9, 7]))
        self.assertEqual(d._merge_asked()["9"], self.heads.get(9, d._merge_asked()["9"]))  # the other refusal stands

    def test_a_refusal_for_another_reason_does_not_read_github_for_its_checks(self):
        # n02 (guide note 1): PR 598 changed a test that pinned "9 was refused for another reason: GitHub is not read"; this keeps that pin
        from deploy import panelstep
        from umwayi import goalstate as gs
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.run_shadow(project)
        asked, reads = [], []
        words = {7: (panelstep.REFUSED, "ci_not_green"), 9: (panelstep.REFUSED, "guard_list")}
        d = self.driver(project)

        def is_green(root, number):
            reads.append(number)
            return False

        def go():
            with mock.patch.object(rootstate, "read", return_value=self.panel_state()), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
                return d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number) or words[number], green=is_green)

        self.assertEqual((go(), asked), (2, [7, 9]))
        self.assertEqual((go(), asked, reads), (0, [7, 9], [7]))  # only the red checks of 7 are read again; 9 was refused for another reason

    def test_a_refusal_for_red_checks_that_turned_green_is_work_for_the_panel(self):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True))
        for why, green, stands in (("ci_not_green", False, True), ("ci_not_green", True, False), ("ci_not_green", None, True),
                                   ("checks_not_passed", True, False), ("guard_list", True, True), ("", True, True)):
            with self.subTest(why=why, green=green):
                asked = {"7": "h1", "7:why": why}
                self.assertIs(d.refused_here(7, "h1", asked, green=lambda root, number: green), stands)
        self.assertFalse(d.refused_here(7, "h2", {"7": "h1", "7:why": "guard_list"}))   # the head moved
        self.assertFalse(d.refused_here(7, None, {"7": "h1"}))
        self.assertTrue(d.refused_here(7, "h1", {"7": "h1"}))                           # a file written before this change

        def boom(root, number):
            raise OSError("no gh")
        self.assertTrue(d.refused_here(7, "h1", {"7": "h1", "7:why": "ci_not_green"}, green=boom))

    def test_the_panel_has_work_only_for_what_it_has_not_done_yet(self):
        # the owner, 2026-12-12: the loop does not sit out a slice while a green pull request waits for the panel
        from umwayi import goalstate as gs
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        review = {("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "in review"}

        def work(state, p=None):
            dd = d if p is None else self.driver(p)
            with mock.patch.object(rootstate, "read", return_value=state), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}):
                return dd.panel_work()

        self.assertFalse(work(self.panel_state(pulls={})))                      # nothing waits
        self.assertTrue(work(self.panel_state(review)))                         # two pull requests nobody judged
        self.ci_runs = {7, 9}
        self.assertTrue(work(self.panel_state(review)))                         # their checks run: the judges read them meanwhile
        from deploy import shadow as sh
        ok = {"verdict": "accept", "codes": ["ok"], "line": ""}
        (self.home / sh.VOTES).write_text("".join(json.dumps({"pr": n, "head": "h1", "round": 1, "votes": [ok, ok]}) + "\n"
                                                  for n in (7, 9)), encoding="utf-8")
        self.assertFalse(work(self.panel_state(review)))                        # a vote is kept at each head: wait in the background
        self.ci_runs = set()
        self.run_shadow(project)                                                # judged
        self.assertTrue(work(self.panel_state(review)))                         # the merge step was not asked yet
        self.assertFalse(work(self.panel_state(review), dataclasses.replace(project, panel_merges=False)))  # a panel that only votes is done
        (self.home / driver.MERGE_ASKED).write_text('{"7": "h1", "9": "h1"}', encoding="utf-8")
        self.assertFalse(work(self.panel_state(review)))                        # refused at these heads: nothing new to do
        self.heads[9] = "h2"
        self.assertTrue(work(self.panel_state(review)))                         # a head moved
        self.assertFalse(work(self.panel_state({k: "merged" for k in review}))) # merged tasks are not work
        self.assertTrue(work(self.panel_state(plans=("G-0005",), pulls={})))    # a plan with no vote
        self.assertTrue(work(self.panel_state({("G-0002", "T-01"): "needs owner"}, pulls={})))  # a question with no vote
        self.assertFalse(work(self.panel_state(plans=("G-0005",), pulls={}), PROJECT))  # no panel: no panel work

    def test_the_merge_step_is_asked_only_for_a_project_that_says_so_and_only_for_a_judged_pull_request(self):
        asked = []

        def merge(root, number, builder, names, goal, task, **kw):
            asked.append((number, goal, task, kw.get("start_fix")))

        def go(project):
            d = self.driver(project)
            self.home.mkdir(parents=True, exist_ok=True)
            state = rootstate.RootState(False, 0, (), {}, (), dict(self.pulls))
            from umwayi import goalstate as gs
            with mock.patch.object(rootstate, "read", return_value=state), \
                    mock.patch.object(gs, "read_goal", return_value={"builder": "b"}):
                return d.merge_judged(merge=merge)

        with_panel = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(go(with_panel), 0)  # a panel alone is shadow mode only
        merging = dataclasses.replace(with_panel, panel_merges=True)
        self.assertEqual(go(merging), 0)  # no pull request has a shadow row yet
        self.run_shadow(merging)
        self.assertEqual(go(merging), 1)
        self.assertEqual(asked, [(7, "G-0001", "T-01", True)])  # one after a slice: the veto window is waited for

    def test_plans_and_tasks_that_wait_are_voted_on_once_and_the_panel_acts_only_when_the_project_says_so(self):
        votes = []

        def plan(root, goal, guide, names, **kw):
            votes.append(("plan", goal, guide, kw["auto"]))
            from deploy import shadow as sh
            from umwayi import panel
            sh.append_row(kw["shadow_file"], panel.vote_row("plan", goal, None, "merge", None))

        def answer(root, goal, task, builder, names, **kw):
            votes.append(("answer", goal, task, kw["auto"]))

        def go(project):
            d = self.driver(project)
            self.home.mkdir(parents=True, exist_ok=True)
            state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "needs owner", ("G-0001", "T-02"): "queued"},
                                        ("G-0007",), {})
            from umwayi import goalstate as gs
            with mock.patch.object(rootstate, "read", return_value=state), \
                    mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
                return d.vote_waiting(plan=plan, answer=answer)

        self.assertEqual(go(PROJECT), 0)  # no panel: nothing
        with_panel = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(go(with_panel), 2)
        self.assertEqual(votes, [("answer", "G-0001", "T-01", False), ("plan", "G-0007", "a", False)])  # votes only; G-0476: the answer first
        votes.clear()
        self.assertEqual(go(dataclasses.replace(with_panel, panel_approves=True)), 1)  # the plan has its row; the answer again
        self.assertEqual(votes, [("answer", "G-0001", "T-01", True)])

    def test_the_slice_says_how_many_votes_the_panel_took(self):
        # G-0344 point 4: each vote spends helper allowance, so the count is printed after the votes
        def plan(root, goal, guide, names, **kw):
            from deploy import shadow as sh
            from umwayi import panel
            sh.append_row(kw["shadow_file"], panel.vote_row("plan", goal, None, "merge", None))

        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")))
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
            self.assertEqual(d.vote_waiting(plan=plan, answer=lambda *a, **kw: None), 1)
        self.assertIn("Panel: 1 votes this slice", self.out)
        self.out.clear()
        d = self.driver(PROJECT)  # no panel: nothing is voted and no count is printed
        self.assertEqual(d.vote_waiting(), 0)
        self.assertFalse([line for line in self.out if line.startswith("Panel:")])

    def test_an_accepted_plan_that_still_waits_is_approved_again_with_no_new_vote_a_few_times(self):
        from deploy import panelstep, shadow as sh
        from umwayi import goalstate as gs, panel
        votes, tries = [], []
        self.home.mkdir(parents=True, exist_ok=True)
        file = self.home / driver.SHADOW_FILE
        sh.append_row(file, panel.vote_row("plan", "G-0007", None, "merge", None))  # both accepted; it still waits
        sh.append_row(file, panel.vote_row("plan", "G-0006", None, "fix", None))    # both refused: never approved
        state = rootstate.RootState(False, 0, (), {}, ("G-0006", "G-0007"), {})

        def go(d):
            with mock.patch.object(rootstate, "read", return_value=state), \
                    mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}), \
                    mock.patch.object(sh, "settle", lambda root, f: 0), \
                    mock.patch.object(panelstep, "approve_voted", lambda root, goal, **kw: tries.append((goal, kw["needed"]))):
                return d.vote_waiting(plan=lambda *a, **kw: votes.append(a), answer=lambda *a, **kw: votes.append(a))

        with_panel = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual((go(self.driver(with_panel)), tries), (0, []))  # the panel only votes: nothing is approved
        d = self.driver(dataclasses.replace(with_panel, panel_approves=True, panel_after=0))
        for _ in range(driver.MAX_PLAN_TRIES + 2):
            self.assertEqual(go(d), 0)
        self.assertEqual(tries, [("G-0007", 0)] * driver.MAX_PLAN_TRIES)
        self.assertEqual(votes, [])  # no new vote

    def test_a_panel_of_one_helper_does_nothing_and_says_why(self):
        from deploy import shadow as sh
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True, panel_approves=True)
        with mock.patch.object(sh, "platforms_of", lambda root, names: ["claude-code"] * 3):
            self.assertEqual(self.run_shadow(project), 0)
            d = self.driver(project)
            self.assertEqual((d.merge_judged(merge=lambda *a, **k: self.judged.append(a)), d.vote_waiting()), (0, 0))
        self.assertEqual(self.judged, [])
        self.assertTrue(any("the panel does nothing (not_three_platforms)" in line and "of at least two of the helpers Claude Code, Muse Code and OpenCode" in line
                            for line in self.out), self.out)

    def test_at_most_three_are_judged_after_one_slice_and_an_error_changes_nothing(self):
        self.pulls = {("G-0001", f"T-{n:02d}"): n for n in range(1, 8)}
        project = dataclasses.replace(PROJECT, panel=("a", "b", "c"))
        self.assertEqual(self.run_shadow(project), 3)

        def boom(*a, **k):
            raise RuntimeError("a judge fell over")

        d = self.driver(project)
        self.assertEqual(d.judge_new(judge=boom), 0)


GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


class GoesOnTests(Case):
    """The owner, 2026-12-12: the work goes on by itself while the queue has tasks, and a refused plan never ends it."""

    def setUp(self):
        super().setUp()
        from deploy import shadow as sh
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        ok = mock.patch.object(sh, "platforms_of", lambda root, names: [table.get(n) for n in names])
        ok.start()
        self.addCleanup(ok.stop)

    def test_a_plan_the_acting_panel_refuses_is_stopped_so_the_loop_can_plan_again(self):
        stops = []

        def go(project, verdict):
            d = self.driver(project, goal_stop=lambda root, goal: stops.append(goal) or True)
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / driver.SHADOW_FILE).unlink(missing_ok=True)  # each call votes anew
            state = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
            from umwayi import goalstate as gs
            with mock.patch.object(rootstate, "read", return_value=state), \
                    mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
                return d.vote_waiting(plan=lambda *a, **kw: verdict, answer=lambda *a, **kw: None)

        acts = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True)
        self.assertEqual(go(dataclasses.replace(acts, panel_approves=False), "refuse"), 1)
        self.assertEqual(stops, [])  # a panel that only votes stops nothing
        for verdict in ("approve", "approved", "owner"):
            go(acts, verdict)
        self.assertEqual(stops, [])  # only a refusal stops the goal; a plan for the owner still waits for the owner
        go(acts, "refuse")
        self.assertEqual(stops, ["G-0007"])
        self.assertTrue(any("the panel refused the plan of goal G-0007, so the goal was stopped" in line for line in self.out))

    def test_a_refused_plan_that_cannot_be_stopped_says_why(self):
        """Q-1988 (e2e61, e2e62): the stop of a refused plan failed with no line, so the plan stayed and nothing was planned."""
        def boom(root, goal):
            raise RuntimeError("a umwayi goal entry does not follow the entries before it")
        d = self.driver(goal_stop=boom)
        self.assertFalse(d.stop_refused_plan("G-0007"))
        self.assertTrue(any("goal G-0007 was not stopped: RuntimeError: a umwayi goal entry does not follow" in line for line in self.out), self.out)
        self.out.clear()
        d = self.driver(goal_stop=lambda root, goal: False)
        self.assertFalse(d.stop_refused_plan("G-0007"))
        self.assertTrue(any("goal G-0007 was not stopped: the stop was refused" in line for line in self.out), self.out)

    def stale_plan(self, project, row, stops, answer=None):
        """Q-1990: one waiting plan G-0007 with a vote row of an earlier run; returns the number of votes of vote_waiting."""
        import json
        d = self.driver(project, goal_stop=lambda root, goal: stops.append(goal) or True)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(dict({"id": "plan:G-0007", "class": "plan", "match": None}, **row)) + "\n")
        state = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}), \
                mock.patch.object(driver.shadow, "settle", return_value=0):
            return d.vote_waiting(plan=lambda *a, **kw: self.fail("the voted plan must not be voted again"), answer=lambda *a, **kw: None)

    def test_a_plan_both_judges_refused_that_was_never_stopped_is_stopped_once_and_named(self):
        """Q-1990 (e2e61 to e2e63: four plans waited three runs as already_voted and held ready slots)."""
        acts = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True)
        stops = []
        self.stale_plan(acts, {"panel": "fix", "word": "judges_refuse", "round": 1}, stops)
        self.assertEqual(stops, ["G-0007"])
        self.assertTrue(any("the plan of goal G-0007 (judges_refuse, never answered) was stopped" in line for line in self.out), self.out)

    def test_a_split_plan_that_went_to_the_owner_is_stopped_but_a_split_still_rechecked_is_not(self):
        acts = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True)
        stops = []
        self.stale_plan(acts, {"panel": "owner", "word": "judges_split", "round": 2}, stops)
        self.assertEqual(stops, ["G-0007"])
        stops2 = []
        self.stale_plan(acts, {"panel": "wait", "word": "judges_split", "round": 1}, stops2)
        self.assertEqual(stops2, [])

    def test_a_voted_plan_is_left_alone_when_the_panel_only_votes_or_the_vote_was_answered_or_approved(self):
        acts = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True)
        stops = []
        self.stale_plan(dataclasses.replace(acts, panel_approves=False), {"panel": "fix", "word": "judges_refuse"}, stops)
        self.stale_plan(acts, {"panel": "fix", "word": "judges_refuse", "match": False}, stops)
        self.stale_plan(acts, {"panel": "merge", "word": "approve"}, stops)
        self.assertEqual(stops, [])

    def keeping(self, reasons, stop_after=None, **kw):
        """`keep` over made up rounds: each round ends with the next reason. Returns (result, rounds run, seconds waited)."""
        d = self.driver()
        reasons, ran, waited = list(reasons), [], []
        d.run_many = lambda slices: ran.append(slices) or driver.Result(0, reasons.pop(0))
        d.sleep = waited.append
        d.stop_asked = lambda: stop_after is not None and sum(waited) >= stop_after
        return d.keep(**kw), ran, sum(waited)

    def test_keep_starts_the_next_round_by_itself_whatever_ended_the_last_one(self):
        # the owner, 2026-12-12: no slice is started or restarted by hand
        result, ran, waited = self.keeping(["loop_ended", "daily_cap", "ledger_unreadable", "loop_asked", "repo_not_public", "loop_ended"],
                                           pause_s=600, rounds=6)  # Q-1771: a torn ledger ends the slice, not `keep`: the next round reads it again
        self.assertEqual((ran, waited), ([driver.MAX_SLICES] * 6, 5 * 600))
        self.assertTrue(any("The next one starts in 600 seconds" in line for line in self.out))

    def pausing(self, marks=None, work=None):
        """Two rounds of `keep` with a wait of 600 seconds between them. `marks(seconds waited)` is the root's state
        and `work(seconds waited)` whether the panel has something to do. Returns the seconds waited."""
        d = self.driver()
        ran, waited = [], []
        d.run_many = lambda slices: ran.append(slices) or driver.Result(0, "loop_ended")
        d.sleep = waited.append
        d.stop_asked = lambda: False
        d.pause_mark = lambda: (marks or (lambda t: "same"))(sum(waited))
        d.panel_work = lambda: (work or (lambda t: False))(sum(waited))
        d.keep(pause_s=600, rounds=2)
        self.assertEqual(len(ran), 2)
        return sum(waited)

    def test_the_wait_between_two_rounds_ends_as_soon_as_the_root_changed_and_says_why(self):
        # the owner, 2026-12-13: a goal was approved seconds after a round ended, and its task waited ten minutes
        waited = self.pausing(marks=lambda t: "one task queued" if t >= 30 else "none")
        self.assertEqual(waited, 30)
        self.assertTrue(any("the root's tasks, plans or open questions changed, so the wait ends after 30 seconds and the "
                            "next round starts now." in line for line in self.out))

    def test_the_wait_ends_when_the_panel_got_something_to_do_that_it_did_not_have_before(self):
        waited = self.pausing(work=lambda t: t >= 50)  # the checks of a pull request ended during the wait
        self.assertEqual(waited, driver.PANEL_LOOK_S)
        self.assertTrue(any(f"the panel has something to do, so the wait ends after {driver.PANEL_LOOK_S} seconds" in line
                            for line in self.out))

    def test_work_the_last_round_saw_and_left_does_not_end_the_wait_so_the_rounds_never_spin(self):
        self.assertEqual(self.pausing(work=lambda t: True), 600)
        self.assertEqual(self.pausing(), 600)  # nothing changed: the whole wait

    def test_a_root_that_cannot_be_read_waits_the_whole_time(self):
        self.assertEqual(self.pausing(marks=lambda t: None if t < 30 else "now readable"), 600)
        d = self.driver()
        with mock.patch.object(rootstate, "read", side_effect=OSError("no")):
            self.assertIsNone(d.pause_mark())

    def test_the_mark_of_the_wait_holds_the_tasks_the_plans_the_open_questions_and_the_kill_switch(self):
        d = self.driver()
        state = rootstate.RootState(kill=False, spent_uu=1, owner_rows=("Q-0001",), tasks={("G-0002", "T-01"): "queued"},
                                    plans=("G-0003",))
        with mock.patch.object(rootstate, "read", return_value=state):
            first = d.pause_mark()
        self.assertEqual(first, (((("G-0002", "T-01"), "queued"),), ("G-0003",), ("Q-0001",), False))
        import dataclasses
        more = dataclasses.replace(state, spent_uu=99)  # spend alone is no change: it would end every wait during a run
        with mock.patch.object(rootstate, "read", return_value=more):
            self.assertEqual(d.pause_mark(), first)

    def test_keep_ends_on_the_stop_flag_also_during_the_wait_and_on_what_only_a_person_changes(self):
        result, ran, waited = self.keeping(["loop_ended", "loop_ended"], stop_after=30, pause_s=600)
        self.assertEqual((len(ran), waited), (1, 30))  # the flag was seen during the wait: no second round
        result, ran, _ = self.keeping(["stop_flag"], pause_s=600)
        self.assertEqual((result.reason, len(ran)), ("stop_flag", 1))
        for reason in driver.GIVES_UP:
            result, ran, waited = self.keeping([reason, "loop_ended"], pause_s=600)
            self.assertEqual((result.reason, len(ran), waited), (reason, 1, 0))

    def test_keep_gives_up_after_six_failed_rounds_in_a_row_and_one_good_round_starts_the_count_again(self):
        reasons = ["loop_failed"] * 5 + ["loop_ended"] + ["loop_failed"] * driver.MAX_KEEP_FAILS + ["loop_ended"]
        result, ran, _ = self.keeping(reasons, pause_s=60)
        self.assertEqual((result.reason, len(ran)), ("loop_failed", 6 + driver.MAX_KEEP_FAILS))
        self.assertTrue(any("failed in 6 rounds in a row" in line for line in self.out))

    def new_code_driver(self, heads, own=True):
        """A driver whose root answers rev-parse with the next of `heads` (the last one stays)."""
        heads = list(heads)

        def git(root, *args):
            if args[:2] == ("rev-parse", "HEAD"):
                return subprocess.CompletedProcess(args, 0, (heads.pop(0) if len(heads) > 1 else heads[0]) + "\n", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        d = self.driver(git=git)
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d.code_root = d.root.resolve() if own else Path(self.tmp.name) / "elsewhere"
        self.restarts, self.rounds = [], []
        d.restart = lambda: self.restarts.append(1)
        d.run_many = lambda n: self.rounds.append(1) or driver.Result(0, "loop_ended", 0, 0)
        d.sleep = lambda s: None
        return d

    def test_the_driver_reads_the_credit_reading_and_the_day_the_credits_ended_for_its_notices(self):
        d = self.driver()
        root = d.root
        root.mkdir(parents=True, exist_ok=True)
        self.assertEqual(d.credit_notes(), [])  # no reading: nothing to say
        d.today = lambda: "2026-12-12"
        (root / "credits.yaml").write_text("version: 1\ncredits:\n  muse:\n    left_uu: 9000\n    read: 2026-12-01\n", encoding="utf-8")
        (note,) = d.credit_notes()
        self.assertIn("11 days old", note.text)
        (root / ".umwayi").mkdir(exist_ok=True)
        (root / ".umwayi" / "muse-no-credits").write_text("2026-12-12\n", encoding="utf-8")
        (note,) = d.credit_notes()
        self.assertIn("no usage credits left", note.text)
        (root / "credits.yaml").write_text("not yaml: [", encoding="utf-8")
        self.assertEqual(d.credit_notes(), [])  # a broken file never stops a slice

    def test_keep_starts_itself_again_when_the_root_took_new_code_of_the_driver(self):
        # the owner, 2026-12-12: a driver started before a merge ran the old merge step for hours; only a restart by hand helped
        old, new = "a" * 40, "b" * 40
        d = self.new_code_driver([old, new])           # the pull before the first round moves the root
        self.assertEqual(d.keep(pause_s=60, rounds=3).reason, "new_code")
        self.assertEqual((self.restarts, self.rounds), ([1], []))   # started again before any round ran on old code
        self.assertTrue(any("starts again on it now" in line for line in self.out))
        d = self.new_code_driver([old, old, new])   # the root moves during the first round
        self.assertEqual(d.keep(pause_s=60, rounds=3).reason, "new_code")
        self.assertEqual((self.restarts, len(self.rounds)), ([1], 1))
        self.assertFalse(any("The next one starts in 60 seconds" in line for line in self.out[-2:]))  # no pause first
        d = self.new_code_driver([old])                 # nothing new: rounds go on, nothing starts again
        self.assertEqual(d.keep(pause_s=60, rounds=2).reason, "loop_ended")
        self.assertEqual((self.restarts, len(self.rounds)), ([], 2))
        d = self.new_code_driver([old, new], own=False)  # the driver's code is not the root's (a hackathon project)
        self.assertEqual(d.keep(pause_s=60, rounds=2).reason, "loop_ended")
        self.assertEqual(self.restarts, [])

    def test_a_restart_that_cannot_be_done_goes_on_with_the_code_it_has(self):
        d = self.new_code_driver(["a" * 40, "b" * 40])

        def fail():
            raise OSError("no")

        d.restart = fail
        self.assertEqual(d.keep(pause_s=60, rounds=2).reason, "loop_ended")
        self.assertEqual(len(self.rounds), 2)
        self.assertTrue(any("could not start again" in line for line in self.out))

    def test_a_round_ends_before_its_next_slice_when_new_code_came(self):
        d = self.driver()
        results = [driver.Result(0, "loop_ended", 0, 0)] * 3
        marks = ["m0", "m1", "m2", "m3"]
        ran = []
        d.run = lambda: ran.append(1) or results.pop(0)
        d.mark = lambda: marks.pop(0)
        d.stop_asked = lambda: False
        d.over_cap = lambda: False
        d.new_code = lambda: len(ran) >= 2
        d.run_many(5)
        self.assertEqual(len(ran), 2)

    def test_the_keep_command_takes_a_pause_inside_its_bounds(self):
        for bad in ("59", "3601", "x"):
            self.assertEqual(driver.main(["keep", "self", "--pause-seconds", bad], out=self.out.append), 64)

    def many(self, results, marks, slices=5, stop=False, cap=False):
        d = self.driver()
        results, marks = list(results), list(marks)
        ran = []
        d.run = lambda: ran.append(1) or results.pop(0)
        d.mark = lambda: marks.pop(0)
        d.stop_asked = lambda: stop
        d.over_cap = lambda: cap
        return d.run_many(slices), len(ran)

    def test_slices_follow_each_other_while_each_one_moves_something(self):
        ended = driver.Result(0, "loop_ended", 0, 0)
        asked = driver.Result(3, "loop_asked", 3, 0)
        result, ran = self.many([asked, ended, ended], ["m0", "m1", "m2", "m2"])
        self.assertEqual((result, ran), (ended, 3))  # the third slice moved nothing: no fourth
        self.assertTrue(any("the last slice moved nothing" in line for line in self.out))
        self.assertTrue(any("slice 2 of at most 5 starts" in line for line in self.out))

    def test_no_further_slice_at_the_limit_on_a_gate_on_the_stop_flag_on_the_cap_or_with_an_unreadable_root(self):
        ended = driver.Result(0, "loop_ended", 0, 0)
        self.assertEqual(self.many([ended, ended, ended], ["a", "b", "c", "d"], slices=2)[1], 2)
        for word in ("not_enabled", "stop_flag", "deadline_passed", "daily_cap", "ledger_unreadable", "repo_not_public", "kill"):  # Q-1771: the ledger word too
            self.assertEqual(self.many([driver.Result(3, word), ended], ["a", "b"])[1], 1, word)
        self.assertEqual(self.many([ended, ended], ["a", "b"], stop=True)[1], 1)
        self.assertEqual(self.many([ended, ended], ["a", "b"], cap=True)[1], 1)
        self.assertEqual(self.many([ended, ended], ["a", None])[1], 1)

    def test_the_command_line_takes_slices_and_one_slice_is_the_run_as_before(self):
        said = []
        self.assertEqual(driver.main(["run", "self", "--slices", "0"], out=said.append), 64)
        self.assertEqual(driver.main(["run", "self", "--slices", str(driver.MAX_SLICES + 1)], out=said.append), 64)
        self.assertIn(f"usage: --slices is a whole number from 1 to {driver.MAX_SLICES}", said)


class MergedRecordTests(Case):
    """Q-0238: at slice start a task in review whose pull request is merged on GitHub is recorded as merged."""

    def go(self, tasks, pulls, merged, ok=True, stop=False):
        d = self.driver(PROJECT)
        self.home.mkdir(parents=True, exist_ok=True)
        if stop:
            (self.home / driver.STOP_FLAG).touch()
        asked = []
        state = rootstate.RootState(False, 0, (), tasks, (), pulls)

        def record(root, goal, task, sha, out):
            asked.append((goal, task, sha))
            return ok

        with mock.patch.object(rootstate, "read", return_value=state):
            n = d.record_merged(view=lambda root, number: merged.get(number), record=record)
        return n, asked

    def test_only_a_task_in_review_with_a_merged_pull_request_is_recorded(self):
        tasks = {("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "in review", ("G-0002", "T-01"): "merged"}
        pulls = {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9, ("G-0002", "T-01"): 5}
        n, asked = self.go(tasks, pulls, {7: "a" * 40, 5: "b" * 40})
        self.assertEqual((n, asked), (1, [("G-0001", "T-01", "a" * 40)]))
        self.assertTrue(any("pull request #7 is merged on GitHub; goal G-0001 task T-01 is recorded as merged" in line for line in self.out))

    def test_a_task_that_needs_the_owner_is_recorded_too_once_its_own_pull_request_is_merged(self):
        # Q-0446: G-0179 T-03 and T-04 went on asking the owner after pull requests 401 and 403 were merged
        d = self.driver(PROJECT)
        self.home.mkdir(parents=True, exist_ok=True)
        tasks = {("G-0001", "T-01"): "needs owner", ("G-0001", "T-02"): "needs owner", ("G-0001", "T-03"): "needs owner",
                 ("G-0001", "T-04"): "failed", ("G-0002", "T-01"): "in review"}
        state = rootstate.RootState(False, 0, (), tasks, (), {("G-0002", "T-01"): 9})
        numbers = {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8, ("G-0001", "T-04"): 6}  # T-03 never had a pull request
        asked = []

        def number_of(root, goal, task):
            if (goal, task) == ("G-0001", "T-03"):
                raise OSError("no logbook")
            return numbers.get((goal, task))

        self.assertEqual(d.waiting_pulls(state, number_of), {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 8})
        with mock.patch.object(rootstate, "read", return_value=state):
            n = d.record_merged(view=lambda root, number: {7: "a" * 40, 9: "c" * 40}.get(number),
                                record=lambda root, goal, task, sha, out: asked.append((goal, task, sha)) or True,
                                number_of=number_of)
        # 7 is merged and its task waited: recorded. 8 is still open: left. 6 belongs to a failed task: never asked about
        self.assertEqual((n, asked), (2, [("G-0001", "T-01", "a" * 40), ("G-0002", "T-01", "c" * 40)]))

    def test_a_record_that_is_refused_says_so_and_the_stop_flag_asks_nobody(self):
        tasks, pulls = {("G-0001", "T-01"): "in review"}, {("G-0001", "T-01"): 7}
        n, asked = self.go(tasks, pulls, {7: "a" * 40}, ok=False)
        self.assertEqual((n, len(asked)), (0, 1))
        self.assertTrue(any("could not be recorded as merged" in line and "waits for the owner" in line for line in self.out))
        self.assertEqual(self.go(tasks, pulls, {7: "a" * 40}, stop=True), (0, []))


class RootCareTests(Case):
    """The root care step: a clean root is fast forwarded to main; anything else is left as it was, with one line."""

    def git(self, where, *args):
        p = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=GIT_ENV, check=True)
        return p.stdout.strip()

    def commit(self, where, name, text="x"):
        (Path(where) / name).write_text(text, encoding="utf-8")
        self.git(where, "add", name)
        self.git(where, "commit", "--quiet", "-m", name)
        return self.git(where, "rev-parse", "HEAD")

    def setUp(self):
        super().setUp()
        self.origin = Path(self.tmp.name) / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "--quiet", "-b", "main")
        self.first = self.commit(self.origin, "a.txt")
        self.home.mkdir()
        self.root = self.home / "root"
        subprocess.run(["git", "clone", "--quiet", str(self.origin), str(self.root)], check=True, env=GIT_ENV)
        self.second = self.commit(self.origin, "b.txt")  # main moves on after the clone
        self.d = self.driver(git=lambda root, *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True,
                                                                  env=GIT_ENV, timeout=60, check=False))

    def lines(self):
        return [line for line in self.out if "fast forwarded" in line]

    def test_a_clean_root_behind_main_is_at_main_after_the_step(self):
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.first)
        self.assertTrue(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.second)
        self.assertEqual(self.lines(), [])

    def test_a_root_with_an_uncommitted_change_keeps_its_commit_and_its_change_and_one_line_says_why(self):
        (self.root / "a.txt").write_text("changed", encoding="utf-8")
        self.assertFalse(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.first)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "changed")
        self.assertEqual(len(self.lines()), 1, self.out)
        self.assertIn("not committed", self.lines()[0])

    def test_a_new_credit_reading_alone_does_not_hold_the_root_on_an_old_main(self):
        (self.origin / "credits.yaml").write_text("reading: 1000\n", encoding="utf-8")
        self.git(self.origin, "add", "credits.yaml")
        self.git(self.origin, "commit", "--quiet", "-m", "reading")
        self.assertTrue(self.d.care_root())  # clean: the root now has main's reading
        third = self.commit(self.origin, "c.txt")
        (self.root / "credits.yaml").write_text("reading: 2000\n", encoding="utf-8")  # the owner's new reading
        self.assertTrue(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), third)
        self.assertEqual((self.root / "credits.yaml").read_text(encoding="utf-8"), "reading: 2000\n")
        self.assertEqual(self.lines(), [])
        (self.root / "a.txt").write_text("changed", encoding="utf-8")  # any other change still holds it
        self.commit(self.origin, "d.txt")
        self.assertFalse(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), third)

    def test_a_slice_starts_on_a_root_behind_main_with_local_edits_and_leaves_it_alone(self):
        (self.root / "a.txt").write_text("changed", encoding="utf-8")
        self.modes("exit 0")
        r = self.d.run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.first)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "changed")
        self.assertEqual(self.lines(), ["Project toy: the root was not fast forwarded: it has changes that are not committed."])

    def test_a_reading_that_main_changed_too_is_left_alone_even_with_autostash_and_the_line_names_the_change(self):
        self.commit(self.origin, "credits.yaml", "reading: 1000\n")
        self.assertTrue(self.d.care_root())
        before = self.git(self.root, "rev-parse", "HEAD")
        self.commit(self.origin, "credits.yaml", "reading: 1500\n")
        self.git(self.root, "config", "merge.autostash", "true")  # git would set the change aside and put it back
        (self.root / "credits.yaml").write_text("reading: 2000\n", encoding="utf-8")
        self.assertFalse(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), before)
        self.assertEqual((self.root / "credits.yaml").read_text(encoding="utf-8"), "reading: 2000\n")
        self.assertEqual(self.git(self.root, "stash", "list"), "")
        self.assertEqual(self.lines(), ["Project toy: the root was not fast forwarded: git refused to move past its changes "
                                        "that are not committed."])

    def test_the_step_makes_no_merge_commit_and_leaves_a_work_branch_without_main(self):
        self.git(self.root, "config", "merge.ff", "false")  # a setting that would ask for a merge commit
        work = Path(self.tmp.name) / "work"
        self.git(self.root, "worktree", "add", "--quiet", "-b", "umwayi/g-0001-t-01", str(work), "HEAD")
        tip = self.commit(work, "work.txt")
        self.assertTrue(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.second)
        self.assertEqual(self.git(self.root, "rev-list", "--merges", "--all"), "")
        self.assertEqual(self.git(self.root, "rev-parse", "umwayi/g-0001-t-01"), tip)
        self.assertFalse((work / "b.txt").exists())

    def test_what_a_retried_task_left_is_cleared_when_it_holds_no_work_and_kept_when_it_does(self):
        """Seen with a real helper, 2026-12-12: after a retry answer the next start stopped as leftover."""
        from umwayi import goalgit as gg
        base = gg.real_root(self.root)

        def tree(goal, task):
            path = gg.worktree_path(base, goal, task)
            self.git(self.root, "worktree", "add", "--quiet", "-b", gg.task_branch(goal, task), path, "HEAD")
            return Path(path)

        def branches():
            return self.git(self.root, "branch", "--list", "umwayi/*").split()

        empty = tree("G-0001", "T-01")  # a try that wrote nothing: both go
        self.assertTrue(self.d.clear_task("G-0001", "T-01"))
        self.assertFalse(empty.exists())
        self.assertNotIn("umwayi/g-0001-t-01", branches())
        dirty = tree("G-0002", "T-01")  # a try that left a change that is not committed: all is kept
        (dirty / "a.txt").write_text("half done", encoding="utf-8")
        self.assertFalse(self.d.clear_task("G-0002", "T-01"))
        self.assertEqual((dirty / "a.txt").read_text(encoding="utf-8"), "half done")
        self.assertIn("umwayi/g-0002-t-01", branches())
        work = tree("G-0003", "T-01")  # a try that committed: the worktree goes, the branch and its commit stay
        tip = self.commit(work, "work.txt")
        self.assertFalse(self.d.clear_task("G-0003", "T-01"))
        self.assertEqual(self.git(self.root, "rev-parse", "umwayi/g-0003-t-01"), tip)
        self.assertTrue(self.d.clear_task("G-0009", "T-01"))  # nothing was left: nothing to do
        self.assertEqual(sum("waits for the owner" in line for line in self.out), 2)
        shutil.rmtree(str(base) + "-worktrees", ignore_errors=True)

    def test_a_root_whose_history_diverged_is_left_as_it_was_and_one_line_says_why(self):
        mine = self.commit(self.root, "mine.txt")
        self.assertFalse(self.d.care_root())
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), mine)
        self.assertFalse((self.root / "b.txt").exists())
        self.assertEqual(len(self.lines()), 1, self.out)
        self.assertIn("history differs", self.lines()[0])

    def test_a_git_call_that_fails_or_raises_does_not_keep_run_from_reaching_the_slice(self):
        def failing(root, *args):
            return subprocess.CompletedProcess(args, 128, "", "fatal")

        def raising(root, *args):
            raise subprocess.TimeoutExpired("git", 1)

        for fake in (failing, raising):
            self.spawned.clear()
            self.out.clear()
            self.modes("exit 0")
            r = self.driver(git=fake).run()
            self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)
            self.assertEqual(len(self.lines()), 1, self.out)

    def test_the_step_runs_after_prepare_and_before_the_slice_and_only_fetches_and_fast_forwards(self):
        calls = []
        d = self.driver(git=lambda root, *a: calls.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
        order = []
        for name in ("prepare", "care_root", "slice"):
            real = getattr(d, name)
            setattr(d, name, lambda real=real, name=name: order.append(name) or real())
        self.modes("exit 0")
        d.run()
        self.assertEqual(order, ["prepare", "care_root", "slice"])
        self.assertIn(("fetch", "--quiet", "origin", "main"), calls)
        self.assertIn(("merge", "--ff-only", "--no-autostash", "--quiet", "FETCH_HEAD"), calls)
        words = {w for a in calls for w in a}
        self.assertFalse(words & {"--force", "-f", "reset", "rebase", "--hard"})


class TellTests(Case):
    def test_after_a_slice_the_owner_gets_ids_and_counts_and_the_topic_is_never_printed(self):
        self.modes("exit 0")
        self.spend(30)
        (self.home / "root" / ".git").mkdir()
        self.driver().run()
        kinds = sorted(h["Title"] for _u, _t, h in self.posts)
        self.assertEqual(kinds, ["umwayi: Budget", "umwayi: Daily digest"])
        self.assertTrue(all(u == f"https://ntfy.sh/{TOPIC}" for u, _t, _h in self.posts))
        self.assertTrue(all(notify.safe(t) for _u, t, _h in self.posts))
        self.assertNotIn(TOPIC, "\n".join(self.out))
        self.assertIn("[toy]", "\n".join(self.out))
        self.posts.clear()
        self.modes("exit 0")
        self.driver().run()
        self.assertEqual(self.posts, [])  # the same news is not sent twice

    def test_a_send_that_fails_changes_nothing_about_the_slice(self):
        self.modes("exit 0")

        def post(url, data, headers):
            raise OSError(f"cannot reach {url}")

        r = self.driver(post=post).run()
        self.assertEqual(r.exit, 0)
        self.assertNotIn(TOPIC, "\n".join(self.out))
        self.assertTrue(any("not sent" in line for line in self.out))


class StaleGoalTests(Case):
    """The stale goal stop and the worktree removal, before the loop starts."""

    def setUp(self):
        super().setUp()
        self.root = self.home / "root"
        self.root.mkdir(parents=True)
        self.stops, self.order, self.tasks = [], [], {}
        patch = mock.patch.object(rootstate, "read", lambda root, day: rootstate.RootState(False, 0, (), dict(self.tasks), (), {}))
        patch.start()
        self.addCleanup(patch.stop)

    def event(self, day, goal):
        logbook.append(self.root, logbook.Entry(day, "umwayi goal run", f"Goal {goal} task T-01: state changed", "x", "x"))

    def created(self, goal, day, value=None):
        """Write the goal file of `goal` as umwayi shapes it, created at noon UTC of `day` (or with `value` as given)."""
        from umwayi import goalstate as gs
        if value is None:
            value = calendar.timegm(time.strptime(f"{day} 12", "%Y-%m-%d %H"))
        obj = dict.fromkeys(gs.GOAL_KEYS)
        obj.update(version=1, goal=goal, created=value)
        gs.goal_dir(self.root, goal, create=True)
        gs.write_goal(self.root, goal, obj)

    def test_a_goal_with_no_event_that_was_created_under_14_days_ago_is_not_stopped(self):
        self.tasks = {("G-0001", "T-01"): "failed"}
        self.created("G-0001", "2026-11-28")  # 13 days ago
        self.assertEqual(self.stale().stop_stale(), [])
        self.assertEqual(self.stops, [])

    def test_a_goal_with_no_event_that_was_created_14_days_ago_or_more_is_stopped(self):
        self.tasks = {("G-0001", "T-01"): "failed", ("G-0002", "T-01"): "failed"}
        self.created("G-0001", "2026-11-27")  # exactly 14 days ago
        self.created("G-0002", "2026-10-01")
        self.assertEqual(self.stale().stop_stale(), ["G-0001", "G-0002"])
        self.assertEqual(self.stops, ["G-0001", "G-0002"])

    def test_a_goal_with_no_event_whose_creation_time_cannot_be_read_is_not_stopped(self):
        from umwayi import goalstate as gs
        self.tasks = {(f"G-{n:04d}", "T-01"): "failed" for n in range(1, 6)}
        # G-0001 has no goal file at all
        gs.goal_dir(self.root, "G-0002", create=True).joinpath("goal.json").write_text("not json", encoding="utf-8")
        self.created("G-0003", None, value="2026-10-01")  # not a number
        self.created("G-0004", None, value=True)          # not a time, although Python counts it as a number
        self.created("G-0005", None, value=10 ** 20)      # no such day
        self.assertEqual(self.stale().stop_stale(), [])
        self.assertEqual(self.stops, [])

    def test_a_goal_id_of_five_digits_is_stopped_at_14_days_without_an_event_and_left_alone_at_13(self):
        self.tasks = {("G-10000", "T-01"): "failed", ("G-10001", "T-01"): "failed"}
        self.event("2026-11-27", "G-10000")  # exactly 14 days ago
        self.event("2026-11-28", "G-10001")  # 13 days ago
        self.created("G-10000", "2026-10-01")
        self.created("G-10001", "2026-10-01")  # old: only the event keeps it
        self.assertEqual(self.stale().stop_stale(), ["G-10000"])
        self.assertEqual(self.stops, ["G-10000"])

    def test_an_event_that_names_a_longer_goal_id_is_not_an_event_of_the_shorter_one(self):
        self.tasks = {("G-0001", "T-01"): "failed"}
        self.created("G-0001", "2026-11-01")
        self.event("2026-12-10", "G-00011")  # yesterday: it would keep G-0001 if it counted
        self.assertEqual(self.stale().stop_stale(), ["G-0001"])

    def goal_stop(self, root, goal):
        self.order.append(("stop", goal))
        self.stops.append(goal)
        return True

    def stale(self, **kw):
        return self.driver(goal_stop=self.goal_stop, **kw)

    def entries(self):
        return logbook.read_checked(self.root)

    def test_a_goal_with_a_stopped_or_failed_task_and_no_event_for_14_days_is_stopped_with_goal_stop(self):
        self.tasks = {("G-0001", "T-01"): "failed", ("G-0002", "T-01"): "stopped"}
        self.event("2026-11-20", "G-0001")  # 21 days ago
        self.event("2026-11-27", "G-0002")  # exactly 14 days ago
        self.assertEqual(self.stale().stop_stale(), ["G-0001", "G-0002"])
        self.assertEqual(self.stops, ["G-0001", "G-0002"])

    def test_an_old_plan_that_was_never_approved_is_stopped_once_a_later_goal_was_approved(self):
        """Seen 2026-12-12: about thirty plans from G-0004 on still waited, and the panel votes on each plan that waits."""
        from umwayi import goalstate as gs
        approved = {"G-0001": False, "G-0002": False, "G-0003": True, "G-0004": False}
        state = rootstate.RootState(False, 0, (), {}, ("G-0001", "G-0002", "G-0004"), {})
        with mock.patch.object(rootstate, "read", lambda root, day: state), \
                mock.patch.object(gs, "list_goals", lambda root: sorted(approved)), \
                mock.patch.object(gs, "read_goal", lambda root, name: {"approved": approved[name]}):
            d = self.stale()
            self.assertEqual(d.old_plans(), ["G-0001", "G-0002"])  # G-0004 is newer than the newest approved goal
            self.assertEqual(d.stop_old_plans(), ["G-0001", "G-0002"])
        self.assertEqual(self.stops, ["G-0001", "G-0002"])
        self.assertEqual(sum("Old plan stop of project" in e.added for e in self.entries()), 2)
        self.assertTrue(any("2 old plan(s) that were never approved were stopped" in line for line in self.out))
        approved["G-0003"] = False
        with mock.patch.object(rootstate, "read", lambda root, day: state), \
                mock.patch.object(gs, "list_goals", lambda root: sorted(approved)), \
                mock.patch.object(gs, "read_goal", lambda root, name: {"approved": approved[name]}):
            self.assertEqual(self.stale().stop_old_plans(), [])  # no goal was approved: every plan may still be the one

    def test_the_default_stop_is_umwayis_own_goal_stop_and_nothing_else(self):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")) as run:
            self.assertTrue(driver._goal_stop("/r", "G-0001"))
        self.assertEqual(run.call_args.args[0][1:], ["-m", "umwayi", "--root", "/r", "goal", "stop", "G-0001"])
        source = Path(driver.__file__).read_text(encoding="utf-8")
        new = source[source.index("# ---- stale goals"):source.index("# ---- the loop child")] + source[source.index("def _goal_stop"):source.index("def _today")]
        for word in ("approve", "answer", "merge"):
            self.assertNotIn(word, new.lower())

    def test_a_goal_with_a_recent_event_and_a_goal_with_no_stopped_or_failed_task_are_left_as_they_were(self):
        self.tasks = {("G-0001", "T-01"): "failed", ("G-0002", "T-01"): "running", ("G-0002", "T-02"): "queued"}
        self.event("2026-11-28", "G-0001")  # 13 days ago
        self.assertEqual(self.stale().stop_stale(), [])
        self.assertEqual(self.stops, [])
        self.assertEqual(len(self.entries()), 1)  # only the event: no entry was added

    def test_with_25_stale_goals_exactly_20_are_stopped_in_one_slice(self):
        self.tasks = {(f"G-{n:04d}", "T-01"): "failed" for n in range(101, 126)}
        for goal, _task in self.tasks:
            self.created(goal, "2026-11-01")
        self.modes("exit 0")
        r = self.stale().run()
        self.assertEqual(r.exit, 0, self.out)
        self.assertEqual(self.stops, [f"G-{n:04d}" for n in range(101, 121)])

    def test_each_stop_writes_one_entry_and_one_message_with_ids_and_counts_is_sent(self):
        self.tasks = {("G-0001", "T-01"): "failed", ("G-0002", "T-01"): "stopped", ("G-0003", "T-01"): "failed"}
        for goal, _task in self.tasks:
            self.created(goal, "2026-11-01")
        before = len(self.entries())
        self.stale().care_goals()
        entries = self.entries()[before:]
        self.assertEqual(len(entries), 3)
        for goal, e in zip(self.stops, entries):
            self.assertIn(goal, e.added)
        self.assertEqual(len(self.posts), 1, self.posts)
        url, text, headers = self.posts[0]
        self.assertEqual(text, "Project toy: 3 stale goal(s) stopped (G-0001, G-0002, G-0003), 0 worktree(s) removed.")
        self.assertTrue(notify.safe(text))
        self.assertEqual(len([line for line in self.out if "stale goal(s) stopped" in line]), 1)

    def test_nothing_stopped_sends_nothing(self):
        self.stale().care_goals()
        self.assertEqual((self.posts, self.stops), ([], []))

    def worktrees(self, dirty):
        paths = {}
        for goal in ("G-0001", "G-0002"):
            paths[goal] = Path(self.tmp.name) / f"wt-{goal}"
            paths[goal].mkdir()
        calls = []

        def git(where, *args):
            calls.append((where, args))
            out = " M file.txt\n" if args[0] == "status" and Path(where) == paths[dirty] else ""
            return subprocess.CompletedProcess(args, 0, out, "")

        return paths, calls, git

    def test_a_clean_worktree_of_a_stopped_goal_is_removed_a_dirty_one_is_kept_and_no_git_call_forces(self):
        paths, calls, git = self.worktrees(dirty="G-0002")
        d = self.driver(git=git)
        from umwayi import goalgit as gg, goalstate as gs
        with mock.patch.object(gs, "list_tasks", return_value=["T-01"]), \
                mock.patch.object(gg, "real_root", lambda root: root), \
                mock.patch.object(gg, "worktree_path", lambda root, goal, task: paths[goal]):
            self.assertEqual(d.clear_worktrees(["G-0001", "G-0002"]), (1, 1))
        removes = [c for c in calls if c[1][0] == "worktree"]
        self.assertEqual(removes, [(str(self.root), ("worktree", "remove", str(paths["G-0001"])))])
        self.assertFalse({"--force", "-f", "-ff"} & {a for _w, args in calls for a in args})

    def test_an_error_in_the_stop_step_or_in_the_worktree_step_does_not_keep_run_from_the_slice(self):
        self.tasks = {("G-0001", "T-01"): "failed"}
        self.created("G-0001", "2026-11-01")

        def boom(root, goal):
            raise OSError("no process")

        self.modes("exit 0")
        r = self.driver(goal_stop=boom).run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)
        self.assertEqual([p for p in self.posts if "stale" in p[1]], [])  # nothing was stopped, so nothing is told
        self.spawned.clear()
        self.modes("exit 0")
        with mock.patch.object(driver.Driver, "clear_worktrees", side_effect=RuntimeError("git fell over")):
            r = self.stale().run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)
        self.assertTrue(any("worktrees of stopped goals could not be removed" in line for line in self.out))
        self.spawned.clear()
        with mock.patch.object(driver.Driver, "stale_goals", side_effect=ValueError("unreadable")):
            self.modes("exit 0")
            r = self.stale().run()
        self.assertEqual((r.exit, len(self.spawned)), (0, 1), self.out)
        self.assertTrue(any("stale goals could not be stopped" in line for line in self.out))

    def troubles(self):
        """The words of trouble.log. Each line is a date, a time and one fixed word, so no path, goal text or message."""
        log = self.root / trouble.LOG_REL
        if not log.exists():
            return []
        lines = log.read_text(encoding="ascii").splitlines()
        for line in lines:
            self.assertRegex(line, r"\A2026-12-11 \d\d:\d\d:\d\dZ [a-z_]+\Z")
            self.assertIn(line.split()[-1], trouble.KINDS)
        return [line.split()[-1] for line in lines]

    def one_stale(self):
        self.tasks = {("G-0001", "T-01"): "failed"}
        self.created("G-0001", "2026-11-01")
        self.modes("exit 0")

    def assert_slice_started(self, r):
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)

    def test_an_error_in_the_stop_step_is_one_line_in_trouble_log_and_the_slice_starts(self):
        def boom(root, goal):
            raise OSError("/a/secret/path: no process")

        self.one_stale()
        self.assert_slice_started(self.driver(goal_stop=boom).run())
        self.assertEqual(self.troubles(), ["stale_stop_failed"])

    def test_a_goal_stop_that_fails_and_a_goal_list_that_cannot_be_read_are_one_line_each(self):
        self.one_stale()
        self.driver(goal_stop=lambda root, goal: False).care_goals()
        self.assertEqual(self.troubles(), ["stale_stop_failed"])
        with mock.patch.object(driver.Driver, "stale_goals", side_effect=ValueError("/a/secret/path")):
            self.stale().care_goals()
        self.assertEqual(self.troubles(), ["stale_stop_failed"] * 2)

    def test_a_stop_that_cannot_be_logged_is_one_line_in_trouble_log(self):
        self.one_stale()
        with mock.patch.object(logbook, "append", side_effect=OSError("/a/secret/path")):
            self.assertEqual(self.stale().stop_stale(), ["G-0001"])
        self.assertEqual(self.troubles(), ["stale_stop_failed"])

    def test_an_error_in_the_worktree_step_is_one_line_in_trouble_log_and_the_slice_starts(self):
        self.one_stale()
        with mock.patch.object(driver.Driver, "clear_worktrees", side_effect=RuntimeError("/a/secret/path")):
            self.assert_slice_started(self.stale().run())
        self.assertEqual(self.troubles(), ["stale_worktree_failed"])

    def test_a_git_call_that_fails_on_a_worktree_is_one_line_and_a_dirty_worktree_is_none(self):
        from umwayi import goalgit as gg, goalstate as gs
        (self.root / ".umwayi").mkdir()
        path = Path(self.tmp.name) / "wt"
        path.mkdir()
        cases = (((1, ""), (0, ""), 1), ((0, ""), (1, ""), 1), ((0, " M file.txt\n"), (0, ""), 0))
        expected = 0
        for status, remove, lines in cases:
            def git(where, *args):
                code, out = status if args[0] == "status" else remove
                return subprocess.CompletedProcess(args, code, out, "/a/secret/path")

            with mock.patch.object(gs, "list_tasks", return_value=["T-01"]), \
                    mock.patch.object(gg, "real_root", lambda root: root), \
                    mock.patch.object(gg, "worktree_path", lambda root, goal, task: path):
                self.assertEqual(self.driver(git=git).clear_worktrees(["G-0001"]), (0, 1))
            expected += lines
            self.assertEqual(self.troubles(), ["stale_worktree_failed"] * expected)

    def test_an_error_in_the_notify_step_is_one_line_in_trouble_log_and_the_printed_line_stays(self):
        self.one_stale()
        with mock.patch.object(notify, "send", side_effect=RuntimeError("/a/secret/path")):
            self.assert_slice_started(self.stale().run())
        self.assertEqual(self.troubles(), ["stale_notify_failed"])
        self.assertIn("Project toy: 1 stale goal(s) stopped, 0 worktree(s) removed.", self.out)
        self.assertIn("Project toy: the owner could not be told.", self.out)

    def test_a_message_the_server_does_not_take_is_one_line_and_no_topic_is_none(self):
        self.one_stale()
        self.stale(environ={}).care_goals()
        self.assertEqual(self.troubles(), [])
        self.tasks = {("G-0002", "T-01"): "failed"}  # G-0001 has an event of today now, so it is not stale again
        self.created("G-0002", "2026-11-01")
        self.stale(post=lambda url, data, headers: 500).care_goals()
        self.assertEqual(self.troubles(), ["stale_notify_failed"])

    def test_each_failing_step_of_one_slice_is_one_line_with_its_own_word_and_no_queue_row(self):
        self.tasks = {("G-0001", "T-01"): "failed", ("G-0002", "T-01"): "failed"}
        for goal, _task in self.tasks:
            self.created(goal, "2026-11-01")
        self.modes("exit 0")
        stop = lambda root, goal: goal != "G-0001" and self.goal_stop(root, goal)
        with mock.patch.object(driver.Driver, "clear_worktrees", side_effect=RuntimeError("/a/secret/path")):
            self.assert_slice_started(self.driver(goal_stop=stop, post=lambda url, data, headers: 500).run())
        self.assertEqual(self.troubles(), ["stale_stop_failed", "stale_worktree_failed", "stale_notify_failed"])
        queue = self.root / "queue.md"
        self.assertNotIn("Concurrency: stale_", queue.read_text(encoding="utf-8") if queue.exists() else "")

    def test_the_stops_happen_before_the_loop_starts(self):
        self.tasks = {("G-0001", "T-01"): "failed"}
        self.created("G-0001", "2026-11-01")
        self.modes("exit 0")
        spawn = self.spawn
        r = self.driver(goal_stop=self.goal_stop, spawn=lambda a, e: self.order.append(("spawn",)) or spawn(a, e)).run()
        self.assertEqual(r.exit, 0, self.out)
        self.assertEqual(self.order, [("stop", "G-0001"), ("spawn",)])


class BehindEscalationTests(Case):
    """A root that stays behind twice in a row is escalated; a single stay only prints one line."""

    def failing_git(self, *a, **kw):
        import subprocess
        return subprocess.CompletedProcess(a, 128, "", "fatal")

    def test_a_single_stay_behind_prints_one_line_and_starts_the_slice(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=lambda root, *a: self.failing_git(root, *a))
        self.assertFalse(d.care_root())
        stayed = [line for line in self.out if "was not fast forwarded" in line]
        self.assertEqual(len(stayed), 1, self.out)
        self.assertEqual([line for line in self.out if "stayed behind twice" in line], [])
        self.assertEqual(self.posts, [])
        from umwayi import logbook
        rows = logbook.read_checked(self.home / "root") if (self.home / "root" / "LOGBOOK.md").exists() else []
        self.assertEqual(rows, [])

    def ignoring_git(self, root, *a):
        """git fails as in `failing_git`, but answers that it ignores LOGBOOK.md in the root."""
        import subprocess
        return subprocess.CompletedProcess(a, 0 if a[:1] == ("check-ignore",) else 128, "", "")

    def test_two_stays_behind_in_a_row_raise_a_trouble_log_entry_or_an_owner_notice(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=self.ignoring_git)
        self.assertFalse(d.care_root())
        self.assertFalse(d.care_root())
        behind = [line for line in self.out if "stayed behind twice" in line]
        self.assertTrue(behind, self.out)
        self.assertGreater(len(self.out), 2)
        from umwayi import logbook
        rows = logbook.read_checked(self.home / "root")
        logged = any("twice in a row" in e.added for e in rows)
        self.assertTrue(logged or self.posts, (logged, self.posts))

    def test_a_third_and_a_fourth_stay_behind_say_nothing_more(self):
        """The reject of pull request 420: the escalation repeated at every slice of a streak."""
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=self.ignoring_git)
        for _ in range(4):
            self.assertFalse(d.care_root())
        self.assertEqual(d._behind_count(), 4)
        self.assertEqual(len([line for line in self.out if "stayed behind twice" in line]), 1, self.out)
        log = (self.home / "root" / ".umwayi" / "trouble.log").read_text(encoding="ascii").splitlines()
        self.assertEqual([line.split()[-1] for line in log], ["root_behind"])
        from umwayi import logbook
        self.assertEqual(len([e for e in logbook.read_checked(self.home / "root") if "twice in a row" in e.added]), 1)

    def test_a_new_streak_after_a_fast_forward_is_said_again(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=self.ignoring_git)
        self.assertFalse(d.care_root())
        self.assertFalse(d.care_root())
        with mock.patch.object(d, "git", lambda root, *a: mock.Mock(returncode=0, stdout="", stderr="")):
            self.assertTrue(d.care_root())
        self.assertFalse(d.care_root())
        self.assertFalse(d.care_root())
        self.assertEqual(len([line for line in self.out if "stayed behind twice" in line]), 2, self.out)

    def test_no_logbook_file_is_made_in_a_root_where_git_does_not_ignore_it(self):
        """The reject of pull request 420: a new LOGBOOK.md in the root is a change that is not committed, and the root
        care step would then refuse every later fast forward. The printed lines and the trouble word still come."""
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=lambda root, *a: self.failing_git(root, *a))
        self.assertFalse(d.care_root())
        self.assertFalse(d.care_root())
        self.assertTrue([line for line in self.out if "stayed behind twice" in line], self.out)
        self.assertFalse((self.home / "root" / "LOGBOOK.md").exists())
        self.assertTrue((self.home / "root" / ".umwayi" / "trouble.log").exists())

    def test_a_clean_root_clears_the_streak(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=lambda root, *a: self.failing_git(root, *a))
        self.assertFalse(d.care_root())
        with mock.patch.object(d, "git", lambda root, *a: mock.Mock(returncode=0, stdout="", stderr="")):
            self.assertTrue(d.care_root())
        self.assertEqual(d._behind_count(), 0)


class BehindTroubleTests(Case):
    """The second stay behind in a row writes the trouble log; the first writes nothing."""

    def failing_git(self, *a, **kw):
        import subprocess
        return subprocess.CompletedProcess(a, 128, "", "fatal")

    def troubles(self):
        log = self.home / "root" / ".umwayi" / "trouble.log"
        if not log.exists():
            return []
        return log.read_text(encoding="ascii").splitlines()

    def test_second_stay_behind_writes_a_trouble_log_entry_while_first_writes_none(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(git=lambda root, *a: self.failing_git(root, *a))
        self.assertFalse(d.care_root())
        self.assertEqual(d._behind_count(), 1)
        self.assertEqual(self.troubles(), [])
        self.assertEqual(self.posts, [])
        self.assertFalse(d.care_root())
        self.assertEqual(d._behind_count(), 2)
        words = [line.split()[-1] for line in self.troubles()]
        self.assertEqual(words, ["root_behind"])


class BehindSliceEscalationTests(Case):
    """Two slices in a row behind escalate through run; one slice only prints one line and starts the loop."""

    def failing_git(self, *a, **kw):
        import subprocess
        return subprocess.CompletedProcess(a, 128, "", "fatal")

    def troubles(self):
        log = self.home / "root" / ".umwayi" / "trouble.log"
        if not log.exists():
            return []
        return log.read_text(encoding="ascii").splitlines()

    def test_two_slices_behind_in_a_row_raise_trouble_entry_while_one_slice_starts_it(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        self.modes("exit 0", "exit 0")
        r = self.driver(git=lambda root, *a: self.failing_git(root, *a)).run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 1), self.out)
        self.assertEqual(len([line for line in self.out if "was not fast forwarded" in line]), 1)
        self.assertEqual([line for line in self.out if "stayed behind twice" in line], [])
        self.assertEqual(self.troubles(), [])
        r = self.driver(git=lambda root, *a: self.failing_git(root, *a)).run()
        self.assertEqual((r.exit, r.reason, len(self.spawned)), (0, "loop_ended", 2), self.out)
        self.assertEqual(len([line for line in self.out if "was not fast forwarded" in line]), 2)
        self.assertTrue([line for line in self.out if "stayed behind twice" in line], self.out)
        self.assertEqual([line.split()[-1] for line in self.troubles()], ["root_behind"])


class TimedOutputTests(Case):
    """The default output puts the UTC date and time in front of each line, once."""

    def setUp(self):
        super().setUp()
        self.printed = io.StringIO()
        for patch in (mock.patch.object(driver, "_now", lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc)),
                      mock.patch("sys.stdout", self.printed)):
            patch.start()
            self.addCleanup(patch.stop)

    def lines(self):
        return self.printed.getvalue().splitlines()

    def default_driver(self):
        return driver.Driver(dataclasses.replace(PROJECT, enabled=False), self.home, environ={})

    def test_a_driver_line_through_the_default_output_starts_with_the_time(self):
        self.default_driver().run()
        self.assertEqual(self.lines(), ["2026-12-16T09:05:07Z [toy] Ask me first: project toy is not enabled in the projects "
                                        "file. Nothing was started. The owner enables the project in deploy/projects.json "
                                        "(one setting) before a slice runs."])

    def test_main_uses_the_timed_output_by_default(self):
        self.assertEqual(driver.main(["run", "self", "--slices", "0"]), 64)
        self.assertEqual(self.lines(), [f"2026-12-16T09:05:07Z usage: --slices is a whole number from 1 to {driver.MAX_SLICES}"])

    def test_each_line_of_a_text_with_line_breaks_gets_the_time(self):
        self.default_driver().out("one\ntwo")
        self.assertEqual(self.lines(), ["2026-12-16T09:05:07Z [toy] one", "2026-12-16T09:05:07Z [toy] two"])  # G-0686e: the default printer adds the one tag form

    def test_a_line_that_starts_with_a_time_is_unchanged(self):
        self.default_driver().out("2026-12-15T23:59:58Z something happened")
        self.assertEqual(self.lines(), ["2026-12-15T23:59:58Z [toy] something happened"])

    def test_a_line_logged_by_notify_send_has_one_time_direct_and_relayed(self):
        logged = []
        sent = notify.send(notify.Message("k", "done", "All good."), {notify.TOPIC_ENV: TOPIC}, self.post, logged.append,
                           lambda: datetime(2026, 12, 15, 8, 0, 1, tzinfo=timezone.utc))
        self.assertTrue(sent)
        d = self.default_driver()
        d.out(logged[0])
        d._read(mock.Mock(stdout=[logged[0] + "\n"]), [])
        self.assertEqual(self.lines(), ["2026-12-15T08:00:01Z [toy] notify sent: Done: All good.",
                                        "2026-12-15T08:00:01Z [toy] notify sent: Done: All good."])

    def test_a_relayed_child_line_with_no_time_gets_exactly_one(self):
        self.default_driver()._read(mock.Mock(stdout=["a task started\n"]), [])
        self.assertEqual(self.lines(), ["2026-12-16T09:05:07Z [toy] a task started"])

    def test_an_explicit_out_function_gets_the_lines_unchanged(self):
        said = []
        self.assertEqual(driver.main(["run", "self", "--slices", "0"], out=said.append), 64)
        self.assertEqual(said, [f"usage: --slices is a whole number from 1 to {driver.MAX_SLICES}"])
        self.assertEqual(self.lines(), [])


class LoopBeforePanelTests(Case):
    """G-0468 (e2e ten): the panel took the slice and no builder ran. The loop has its share; the queue has its reserved end."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(driver, "MAX_LOOP_RESTARTS", 0)  # G-0496: these tests pin the first interrupt; restarts have their own tests
        patch.start()
        self.addCleanup(patch.stop)

    def quiet(self, d, kind, queued):
        def work():
            d._work_kind = kind
            return True
        return (mock.patch.object(d, "panel_work", work), mock.patch.object(d, "build_waits", lambda: queued),
                mock.patch.object(d, "judge_new", lambda: 0), mock.patch.object(d, "merge_judged", lambda: 0),
                mock.patch.object(d, "vote_waiting", lambda **kw: 0))

    def run_with(self, kind, queued, slice_s=400):
        d = self.driver(slice_s=slice_s)
        self.modes("drain")
        patches = self.quiet(d, kind, queued)
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        r = d.run()
        return r, self.clock

    @needs_usr1
    def test_a_plan_that_waits_does_not_end_a_loop_that_has_a_task_to_build_before_half_the_slice(self):
        r, clock = self.run_with("plan", True)
        self.assertEqual(r.reason, "panel_work", self.out)
        self.assertGreaterEqual(clock, 0.5 * 400)  # the first look at or after 200 s: 240 s

    @needs_usr1
    def test_a_pull_request_with_finished_checks_still_ends_the_loop_at_the_first_look(self):
        r, clock = self.run_with("pull", True)
        self.assertEqual(r.reason, "panel_work", self.out)
        self.assertLess(clock, 0.5 * 400)

    @needs_usr1
    def test_a_plan_ends_the_loop_at_the_first_look_when_no_task_waits_to_be_built(self):
        r, clock = self.run_with("plan", False)
        self.assertEqual(r.reason, "panel_work", self.out)
        self.assertLess(clock, 0.5 * 400)

    def test_queue_rows_and_votes_taken_again_are_not_panel_work(self):
        d = self.driver()
        d._work_kind = "stale"
        d.panel_ok = lambda: False
        self.assertFalse(d.panel_work())
        self.assertIsNone(d._work_kind)

    def test_the_queue_decisions_wait_for_the_reserved_end_then_run_with_only_their_own_share(self):
        d = self.driver(slice_s=1000)
        d._reserve_start, d._reserve_s, d._slice_why = 700.0, 300, "panel_work"
        self.clock = 100.0
        self.assertFalse(d.queue_turn())
        self.assertFalse(d.queue_turn())
        self.assertEqual(len([line for line in self.out if "queue decisions wait for the reserved end" in line]), 2)
        d._step_until = None
        self.assertTrue(d.queue_turn())  # aged: it runs, with the length of its own share counted from now
        self.assertAlmostEqual(d._step_until - self.clock, driver.QUEUE_AGED_SHARE * 300)
        self.assertFalse(d.queue_turn())  # the count started again
        d._slice_why = "loop_ended"
        self.assertTrue(d.queue_turn())  # the loop ended on its own: the reserved end is the queue's
        d._slice_why, self.clock = "panel_work", 750.0
        self.assertTrue(d.queue_turn())  # the loop was ended early but the reserved end has come

    def test_the_driver_warms_opencode_after_prepare_in_run(self):
        d = self.driver()
        order = []
        d.prepare = lambda: order.append("prepare")
        d.warm_opencode = lambda: order.append("warm")
        d.start_judge_slice = d.care_root = d.record_merged = d.care_goals = d.stop_old_plans = d.revet_plans = lambda: None
        d.push_seeded_main_goal = lambda: "none"
        d.push_seeded_queue = d.print_spent = d.ask_main_goal = d.log_helpers = d.make_clip = d.maybe_scan = lambda *a, **k: None
        d.boot_first_goal = d.print_boot_today = d.tell = d.seat_summary = d.review_wait = lambda *a, **k: None
        d.slice = lambda: order.append("slice") or driver.Result(0, "loop_ended")
        d.vote_waiting = lambda **kw: 0
        d.judge_new = d.merge_judged = lambda: 0
        d.run()
        self.assertEqual(order[:3], ["prepare", "warm", "slice"])


if __name__ == "__main__":
    unittest.main()
