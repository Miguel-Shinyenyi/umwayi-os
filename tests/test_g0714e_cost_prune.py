"""G-0714e (e2e39 and e2e40 readers, Q-1611 to Q-1617): cost lines, the main thread hop, the roster line, the amendment line, the boot lines
and the automatic prune. Scratch roots, fake clocks, no network, no helper. Each test fails on the old code (proven on a git archive)."""
from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy as bp
from deploy import container, driver, judgeslice, prune, shadow, votepool
from tests import test_g0433_helpers_in_use as t433
from tests import test_g0437b_role_rotation as t437
from tests import test_g0702f_driver_budget as t702
from tests.goal import test_goal_loop_all as ta
from umwayi import agents, budget, goalloop, panel, proxyaccess, units
from umwayi import routeplatform


class ReserveSeat(t437.Planted):
    def test_with_three_helpers_every_helper_sits_as_a_judge_about_equally(self):  # E39-16, Q-1611
        names = ["p-muse", "p-opencode", "p-copilot"]
        sat = {n: 0 for n in names}
        for i in range(30):
            r = self.vote(names=names, key=f"G-1/{i}")
            for n in r.judges:
                sat[n] += 1
        self.assertEqual(sum(sat.values()), 60)
        self.assertTrue(all(18 <= v <= 22 for v in sat.values()), sat)  # old code: the reserve never rotated, one helper sat 0 times

    def test_the_seat_counter_counts_votes_and_no_vote_seats_one_agent_twice(self):  # Q-1616
        for i in range(4):
            self.vote(names=["p-muse", "p-opencode", "p-copilot"], key=f"G-2/{i}")
        got = judgeslice.tallies(self.root)
        self.assertEqual((got.get("seated"), got.get("twice", 0)), (4, 0))
        shadow.note_seats(self.root, panel.Roles("a", ("b", "b"), reserve="c"))
        self.assertEqual(judgeslice.tallies(self.root).get("twice"), 1)


LEDGER_RUN = {"m": "a" * 16, "d": "b" * 16, "u": "c" * 16, "n": "d" * 16}


def _led():
    led = budget.Ledger()
    for run, agent in (("a" * 16, "u-codex"), ("b" * 16, "u-opencode"), ("c" * 16, "u-bedrock-aider-gptoss20b"), ("d" * 16, "u-vibe")):
        led.reserves[run] = budget.Reserve(run, agent, "opencode", 600 * units.MICROS_PER_UU, "2026-12-26")
    for run, agent, tag, uu in (("a" * 16, "u-codex", "measured", 11), ("b" * 16, "u-opencode", "declared", 100), ("c" * 16, "u-bedrock-aider-gptoss20b", "unknown", 100)):
        led.settles[run] = budget.Settle(run, agent, "opencode", tag, uu * units.MICROS_PER_UU, (), (0, 0, 0, 0), 1, 0)
    return led


def _row(task, run, seconds, role, uu=600, cause="failed (builder)"):
    return {"task": task, "run": run, "role": role, "seconds": seconds, "uu": uu, "cause": cause}


class RunTable(t702.Case):
    ROWS = [_row("G-M0137 T-01", "a" * 16, 174, "builder"), _row("G-M0137 T-01", "b" * 16, 174, "tester", 100),
            _row("G-M0142 T-01", "c" * 16, 130, "builder"), _row("G-M0143 T-01", "d" * 16, 503, "builder", 600, "fix try 2")]

    def test_each_run_has_a_line_with_task_role_agent_seconds_declared_and_measured_or_unknown(self):  # Q-1613
        lines = budget.run_table(self.ROWS, _led())
        self.assertEqual(lines, [
            "Run G-M0137 T-01 run aaaaaaaaaaaaaaaa builder u-codex 174 s: declared none, measured 11 UU.",
            "Run G-M0137 T-01 run bbbbbbbbbbbbbbbb tester u-opencode 174 s: declared 100 UU, measured unknown.",
            "Run G-M0142 T-01 run cccccccccccccccc builder u-bedrock-aider-gptoss20b 130 s: declared none, measured unknown.",
            "Run G-M0143 T-01 run dddddddddddddddd builder u-vibe 503 s: declared none, measured unknown (not settled)."])
        self.assertEqual(budget.run_table([], _led()), [])

    def test_a_long_table_is_cut_and_says_how_many_more(self):
        rows = [_row(f"G-M{i:04d} T-01", f"{i:016x}", 5, "builder") for i in range(45)]
        lines = budget.run_table(rows, None)
        self.assertEqual(len(lines), 41)
        self.assertEqual(lines[-1], "Run table: 5 more run(s) not listed.")

    def test_the_slice_end_prints_the_table_after_the_spent_line(self):  # Q-1613
        d = self.make()
        d._ids_before = frozenset()
        d.run_log = [dict(r) for r in self.ROWS]
        printed = []
        d.out = printed.append
        with mock.patch.object(budget, "read_ledger", lambda root: _led()):
            d.say_end_lines()
        runs = [x for x in printed if x.startswith("Project toy: Run ")]
        self.assertEqual(len(runs), 4, printed)
        self.assertIn("Run G-M0142 T-01 run cccccccccccccccc builder u-bedrock-aider-gptoss20b 130 s: declared none, measured unknown.", runs[2])


MODEL = "openai.gpt-oss-120b-1:0"
RATES = "".join(f"    {t}:\n      value: {v}\n      date: 2026-12-23\n      source: https://aws.amazon.com/bedrock/pricing/\n" for t, v in (("input", 1_000_000), ("output", 2_000_000)))
UNITS = ("version: 1\npublic: true\nplatforms:\n  bedrock-aider:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: us-east-1\n"
         f"    limit:\n      cap_uu: 11400\nmodels:\n  {MODEL}:\n{RATES}")


class AiderMeasured(unittest.TestCase):
    RUN = "run1234567890abc"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0714e-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.tokens = self.dir / "tokens.json"

    def agent_run(self, route_usage):
        run = agents._Run.__new__(agents._Run)
        run.agent = agents.Agent(name="u-bedrock-aider-gptoss120b", platform="bedrock-aider", command="aider", transport="cli", workdir=str(self.dir), model=MODEL)
        run.route_usage, run.budget = route_usage, {"run": self.RUN}
        return run

    def proxy(self):
        return bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=(MODEL,), log=lambda text: None, tokens_file=str(self.tokens))

    def read_report(self, run):
        with mock.patch.dict(os.environ, {proxyaccess.TOKENS_ENV: str(self.tokens)}):
            return run._bedrock_report()

    def test_a_run_whose_every_call_was_refused_is_measured_at_zero_and_not_unknown(self):  # E39-35: `unknown 100 UU` of a 413 run
        self.proxy().refused_body(413, 1106495, 512000, MODEL, run=self.RUN)
        self.assertEqual(json.loads(self.tokens.read_text()).get(self.RUN), [0, 0])  # G-0714c adds a refused-RUN row beside it
        report = self.read_report(self.agent_run(None))
        self.assertIsNotNone(report)
        reading = units.reading(units.parse(UNITS, "units.yaml") if hasattr(units, "parse") else _load(UNITS, self.dir), "bedrock-aider", report, True, 600 * units.MICROS_PER_UU)
        self.assertEqual((reading.tag, reading.micros), (units.MEASURED, 0))

    def test_the_proxy_count_is_used_before_the_rounded_count_aider_printed(self):  # E39-35
        p = self.proxy()
        p.write_tokens(self.RUN, (4321, 777))
        report = self.read_report(self.agent_run({"input": 5000, "output": 1000}))  # Aider prints the upper end of a rounded display
        self.assertEqual(report["by_type"]["input"], 4321)
        self.assertEqual(report["by_type"]["output"], 777)
        self.assertEqual(self.read_report(self.agent_run(None))["by_type"]["input"], 4321)  # no printed count: the proxy's, as before

    def test_a_text_route_keeps_its_own_count_first(self):
        agent = self.agent_run({"input": 9, "output": 3})
        agent.agent = dataclasses.replace(agent.agent, platform="bedrock", model=MODEL)
        self.proxy().write_tokens(self.RUN, (4321, 777))
        self.assertEqual(self.read_report(agent)["by_type"]["input"], 9)


def _load(text, folder):
    path = Path(folder) / "units.yaml"
    path.write_text(text, encoding="utf-8")
    return units.load(Path(folder), "2026-12-24")


class StalledMainThread(unittest.TestCase):
    def test_a_worker_waiting_for_a_busy_main_thread_gets_a_named_error_not_a_hang(self):  # Q-1615
        started, order = threading.Event(), []

        def holder(out):
            from umwayi import logbook
            def busy():
                started.set()
                time.sleep(2.5)  # the main thread is busy with this call
                return "done"
            return logbook.MAIN_HOP(busy)

        def waiter(out):
            from umwayi import logbook
            started.wait(5)
            t0 = time.monotonic()
            try:
                logbook.MAIN_HOP(lambda: order.append("late write") or "x")
            except votepool.HopTimeout as e:
                return (str(e), time.monotonic() - t0)
            return ("no error", time.monotonic() - t0)

        with mock.patch.dict(os.environ, {votepool.HOP_ENV: "1"}):
            got = votepool.run([holder, waiter], 2, lambda line="": None)
        self.assertEqual(got[0], "done")
        self.assertEqual(got[1][0], "logbook hop timed out after 1 s (the main thread was busy)")
        self.assertLess(got[1][1], 2.2)
        self.assertEqual(order, [], "the call that was given up is not made late")

    def test_the_timeout_word_and_its_default(self):
        self.assertEqual(votepool.hop_timeout_s({}), 60.0)
        self.assertEqual(votepool.hop_timeout_s({votepool.HOP_ENV: "7"}), 7.0)
        self.assertEqual(votepool.hop_timeout_s({votepool.HOP_ENV: "no"}), 60.0)

    def test_the_fault_is_a_log_fault_and_the_driver_says_it_is_not_counted(self):  # Q-1615
        def boom(out):
            raise votepool.HopTimeout("logbook hop timed out after 60 s (the main thread was busy)")
        faults: list = []
        got = votepool.run([boom, lambda out: "ok"], 2, lambda line="": None, faults=faults)
        self.assertIs(got[0], votepool.FAULT)
        self.assertTrue(faults[0].log_fault)
        text = driver.LINE_VOTE_LOG_FAULT % ("plan", faults[0])
        self.assertIn("log_fault (logbook hop timed out after 60 s (the main thread was busy))", text)
        self.assertIn("NOT counted as a turn and starts again in the next pass (free restart)", text)


class RosterAndAmendLines(t702.Case):
    def test_the_roster_line_counts_agents_helpers_and_names_outside_the_panel(self):  # Q-1616
        d = self.make()
        d.p = dataclasses.replace(d.p, panel=("a1", "a2"))
        with mock.patch.object(type(d), "judge_names", lambda self: ["a1", "a2", "x3"]), \
                mock.patch.object(shadow, "platforms_of", lambda root, names: ["muse", "opencode", "muse"]):
            lines = d.roster_lines()
        self.assertEqual(lines[0], "Judge roster: 3 agents of 2 helpers, 1 outside the projects.json panel.")
        self.assertEqual(lines[1], "Judge seats: 0 votes seated, no vote seated one agent twice.")

    def test_the_seat_line_names_a_vote_that_seated_one_agent_twice(self):  # Q-1616
        d = self.make()
        judgeslice.tally(d.root, "seated", 5)
        judgeslice.tally(d.root, "twice", 1)
        self.assertEqual(d.roster_lines()[-1], "Judge seats: 5 votes seated, 1 vote(s) seated one agent twice.")

    def test_the_slice_end_names_why_no_amendment_was_applied(self):  # Q-1617
        d = self.make()
        d.note_vote("Amendment A-0004 for rule r1: the panel voted, result refused.")
        d.note_vote("Amendment A-0006 for rule r2: the panel voted, result refused.")
        d.note_vote("Amendment A-0007 for rule r3: the vote did not finish (the vote on answer G-M1 T-01 has no free judge seat). Nothing was changed.")
        d.note_vote("Amendment A-0006 for rule r2: the panel voted, result refused.")  # the same line again is counted once
        self.assertIn("Amendments applied: none (voted 2: refused 2, no seat 1; nothing filed).", d.slice_end_lines())

    def test_a_filed_proposal_is_counted_and_nothing_at_all_says_so(self):  # Q-1617
        d = self.make()
        self.assertIn("Amendments applied: none (voted 0; nothing filed).", d.slice_end_lines())
        d.note_vote("Amendment A-0008 proposed for rule r9 (5 unmatched calls on 3 runs of opencode ls).")
        self.assertIn("Amendments applied: none (voted 0; filed 1).", d.slice_end_lines())


class BootLines(t433.Base):
    def test_a_program_with_no_login_line_is_named_and_not_counted_signed_in_or_out(self):  # Q-1612: gemini
        which = lambda name: "/usr/bin/" + name if name in t433.PROGRAMS | {"gemini"} else None  # noqa: E731
        container.helpers_in_use(self.p, {"claude": True, "codex": True}, which, {}, self.out.append, now=t433.NOW)
        line = next(x for x in self.out if "helpers in use" in x)
        self.assertIn("with no login line, not counted (", line)
        self.assertIn("gemini", line.split("with no login line, not counted (")[1])
        self.assertNotIn("not signed in (gemini", line)

    def test_a_helper_in_a_login_line_is_not_dropped(self):
        container.helpers_in_use(self.p, {"claude": True, "agy": True, "hermes": True}, t433.WHICH, {}, self.out.append, now=t433.NOW)
        line = next(x for x in self.out if "helpers in use" in x)
        self.assertNotIn("hermes", line.split("with no login line, not counted (")[1] if "with no login line" in line else "")


class SigninResult(t702.Case):
    def test_the_driver_says_the_final_state_of_each_helper_once(self):  # Q-1612: the start line counted hermes working, the probe said not known
        d = self.make()
        lines = ["project self: Sign-in check: claude signed in", "project self: Sign-in check: hermes not known (its status command gave no clear answer)",
                 "project self: Sign-in check: cursor out of free usage (not a sign in problem); its agents are not drawn until the usage comes back",
                 "project self: Sign-in check: codex signed in"]
        self.assertEqual(d.signin_result_line(lines),
                         "Project toy: Sign-in result after the probes: signed in (claude, codex); not known (hermes); out of usage (cursor).")
        self.assertEqual(d.signin_result_line(["nothing"]), "")


class HaltAfterAnEarlierPass(ta.AllCase):
    def test_a_fix_try_that_ended_since_an_earlier_pass_is_no_longer_called_running(self):  # E39-20
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "outcome")
        real = goalloop._State

        class Remembering(real):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.running_fix.add((goal, "T-01"))  # left from an earlier pass: no lane holds the claim now
                self.nostart.add((goal, "T-01"))  # what the refused claim of that pass also set
        from umwayi import goalfix
        with mock.patch.object(goalloop, "_State", Remembering), mock.patch.object(goalfix, "failed_tries", lambda events: goalfix.MAX_TRIES):  # the tries are used up: no try starts now
            self.loop_all()
        lines = [x for x in self.out if "is halted" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertNotIn("after the running fix try", lines[0])
        self.assertIn("Nothing more of goal", lines[0])

    def test_the_claim_check_follows_the_flock(self):
        goal = self.g_ready(1)
        self.assertFalse(goalloop._fix_running_now(self.root, goal, "T-01"))
        with goalloop._fix_claim(self.root, goal, "T-01") as free:
            self.assertTrue(free)
            self.assertTrue(goalloop._fix_running_now(self.root, goal, "T-01"))


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0714e-prune-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store, self.home, self.root = self.base / "store", self.base / "home", self.base / "home" / "root"
        for d in (self.store / "sessions" / "u-a", self.home, self.root / ".umwayi" / "goals" / "G-M0001"):
            d.mkdir(parents=True)
        self.now = 2_000_000_000.0
        self.out = []

    def make(self, path, size=1000, days=0):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        os.utime(path, (self.now - days * 86400, self.now - days * 86400))
        return path


class PruneSessionsSnapshots(Scratch):
    def test_old_session_files_go_and_young_ones_logins_and_links_stay(self):  # Q-1614
        old = self.make(self.store / "sessions" / "u-a" / "old.db", 2048, 40)
        young = self.make(self.store / "sessions" / "u-a" / "young.db", 2048, 3)
        auth = self.make(self.store / "sessions" / "u-a" / "auth.json", 10, 400)
        link = self.store / "sessions" / "u-a" / "link.db"
        os.symlink(self.base / "outside", link)
        self.make(self.base / "outside", 5, 400)
        plan = prune.plan_sessions(self.store, self.now)
        self.assertEqual([p for p, _n in plan], [str(old)])
        self.assertTrue(old.exists())  # a plan removes nothing
        total = prune.run_store(self.store, self.home, self.out.append, now=self.now)
        self.assertEqual(total, 2048)
        self.assertEqual(self.out, ["Prune: removed 1 files 0.0 MB (2048 bytes) of kind sessions"])
        self.assertFalse(old.exists())
        for keep in (young, auth, self.base / "outside"):
            self.assertTrue(keep.exists(), keep)

    def test_snapshots_beyond_the_newest_three_go_with_their_checksums(self):
        for n in range(1, 6):
            self.make(self.store / f"snap-{n:08d}.tar", 100)
            self.make(self.store / f"snap-{n:08d}.tar.sha256", 65)
        self.make(self.store / "snap-00000006.tar.tmp", 50, 3)
        self.make(self.store / "LEASE", 5, 90)
        names = sorted(Path(p).name for p, _n in prune.plan_snapshots(self.store, self.now))
        self.assertEqual(names, ["snap-00000001.tar", "snap-00000001.tar.sha256", "snap-00000002.tar", "snap-00000002.tar.sha256", "snap-00000006.tar.tmp"])
        prune.run_store(self.store, self.home, self.out.append, now=self.now)
        self.assertTrue((self.store / "snap-00000005.tar").exists() and (self.store / "snap-00000003.tar.sha256").exists())
        self.assertFalse((self.store / "snap-00000002.tar").exists())
        self.assertTrue((self.store / "LEASE").exists())

    def test_env_zero_turns_it_off(self):
        old = self.make(self.store / "sessions" / "u-a" / "old.db", 2048, 90)
        self.assertEqual(prune.run_store(self.store, self.home, self.out.append, now=self.now, environ={"UMWAYI_PRUNE": "0"}), 0)
        self.assertTrue(old.exists())
        self.assertEqual(self.out, [])

    def test_the_session_days_word_moves_the_line(self):
        self.make(self.store / "sessions" / "u-a" / "a.db", 10, 10)
        self.assertEqual(prune.plan_sessions(self.store, self.now), [])
        self.assertEqual(len(prune.plan_sessions(self.store, self.now, {"UMWAYI_PRUNE_SESSION_DAYS": "5"})), 1)


class PruneHome(Scratch):
    def goal(self):
        return self.root / ".umwayi" / "goals" / "G-M0001"

    def test_outside_patches_older_than_fourteen_days_go_with_their_folder(self):  # Q-1614
        old = self.make(self.goal() / "T-01.outside.patch", 300, 20)
        self.make(self.goal() / "T-01.outside" / "new.py", 50, 20)
        keep = self.make(self.goal() / "T-02.outside.patch", 300, 2)
        task = self.make(self.goal() / "T-01.json", 300, 90)  # the task file is never in the list
        total = prune.run_home(self.root, self.home, self.out.append, now=self.now, environ={"MODAL_IS_REMOTE": "1"})
        self.assertEqual(total, 350)
        self.assertEqual(self.out, ["Prune: removed 2 files 0.0 MB (350 bytes) of kind outside"])
        self.assertFalse(old.exists() or (self.goal() / "T-01.outside").exists())
        self.assertTrue(keep.exists() and task.exists())

    def test_crash_files_older_than_thirty_days_go_and_a_new_one_stays(self):  # G-0720a, guide note 6
        crashes = self.root / ".umwayi" / "crashes"
        old = self.make(crashes / "20261001T101010Z-123.txt", 400, 40)
        new = self.make(crashes / "20261220T101010Z-124.txt", 400, 2)
        other = self.make(crashes / "notes.md", 400, 90)  # not a crash file name: never touched
        total = prune.run_home(self.root, self.home, self.out.append, now=self.now, environ={"MODAL_IS_REMOTE": "1"})
        self.assertEqual(total, 400)
        self.assertEqual(self.out, ["Prune: removed 1 files 0.0 MB (400 bytes) of kind crashes"])
        self.assertFalse(old.exists())
        self.assertTrue(new.exists() and other.exists())
        self.assertEqual(len(prune.plan_crashes(self.root, self.now, {"UMWAYI_PRUNE_CRASH_DAYS": "1"})), 1)

    def test_docker_is_skipped_in_the_modal_container_and_where_there_is_none(self):
        calls = []
        self.assertEqual(prune.run_docker(self.out.append, {"MODAL_IS_REMOTE": "1"}, runner=calls.append), 0)
        with mock.patch.object(prune.shutil, "which", lambda name: None):
            self.assertEqual(prune.run_docker(self.out.append, {}, runner=calls.append), 0)
        self.assertEqual((calls, self.out), ([], []))

    def test_docker_prune_reads_the_reclaimed_space_and_says_one_line(self):
        calls = []
        runner = lambda argv: (calls.append(argv), "Total reclaimed space: 12.5MB")[1]  # noqa: E731
        with mock.patch.object(prune.shutil, "which", lambda name: "/usr/bin/docker"):
            got = prune.run_docker(self.out.append, {}, runner=runner)
        self.assertEqual(calls, [["docker", "image", "prune", "-f"], ["docker", "builder", "prune", "-f", "--filter", "until=168h"]])
        self.assertEqual(got, 25_000_000)
        self.assertEqual(self.out, ["Prune: removed unused docker images and build cache 23.8 MB (25000000 bytes) of kind docker"])

    def test_the_slice_total_is_noted_and_taken_once(self):
        self.make(self.store / "sessions" / "u-a" / "old.db", 1048576, 90)
        prune.run_store(self.store, self.home, self.out.append, now=self.now)
        self.assertEqual(prune.take(self.home), 1048576)
        self.assertEqual(prune.take(self.home), 0)

    def test_the_total_line_words(self):
        self.assertEqual(prune.LINE_TOTAL % prune.mb(1048576 * 3), "Pruned: 3.0 MB")


class DriverPrune(t702.Case):
    def test_the_slice_end_line_pruned_mb(self):
        d = self.make()
        d._pruned = 5 * 1048576
        self.assertIn("Pruned: 5.0 MB.", d.slice_end_lines())
        d.environ = {**d.environ, "UMWAYI_PRUNE": "0"}
        self.assertIn("Pruned: 5.0 MB (UMWAYI_PRUNE=0, the housekeeping is off).", d.slice_end_lines())

    def test_the_prune_step_removes_old_patches_and_keeps_the_bytes_for_the_end_line(self):
        d = self.make()
        goal = d.root / ".umwayi" / "goals" / "G-M0001"
        goal.mkdir(parents=True)
        old = goal / "T-01.outside.patch"
        old.write_bytes(b"x" * 2048)
        past = time.time() - 30 * 86400
        os.utime(old, (past, past))
        d.environ = {**d.environ, "MODAL_IS_REMOTE": "1"}
        printed = []
        d.out = printed.append
        d.prune_step()
        self.assertFalse(old.exists())
        self.assertEqual(d._pruned, 2048)
        self.assertIn("Prune: removed 1 files 0.0 MB (2048 bytes) of kind outside", printed)


if __name__ == "__main__":
    unittest.main()
