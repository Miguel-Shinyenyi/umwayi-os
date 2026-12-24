"""G-0577: one end to end proof that the parallel work of PR 555 works together (owner order 2026-12-24: recreate the problems
to understand them). Real git in a temp root, real child processes for the fake helpers (tests/goal/fake_agent.py) and one real
process for each loop (a logbook write must run in the main thread, so a loop cannot be a thread). No real helper, no Modal,
no network.

The fake builders meet at a rendezvous (`wait_for`): a builder writes its own start marker and waits for the markers of the
builders it must overlap with before it works. Builders that did not run side by side would time out and the task would fail.
Nothing is timed by the wall clock.

  1. goal A: T-01 and T-02 start side by side, T-03 waits for T-01 (shared file), then builds on its tip
  2. goal B starts beside goal A, goal C (shares a file with A) waits and says the fixed line
  3. two starts in the same instant against a goal budget for one: one starts
  4. a fix try of T-01 beside the builds of T-03 and T-04; the task stacked on T-01 is restacked
  5. the combined goal merges through the gate in plan order; a failed check of T-02 requeues T-02 and its dependants only
"""
import json
import multiprocessing
import os
import re
import threading
import time
import unittest
from dataclasses import asdict, is_dataclass
from unittest import mock

from tests.goal import runsupport as rs
from tests.test_g0563_parallel_tasks import ParallelCase
from tests.test_g0564_cross_goal import GoalLoopCase
from tests.test_g0569_gate import GateCase  # noqa: F401  (the same git seam as the gate tests: see `gate_run`)
from umwayi import agents, goalgate, goalloop
from umwayi import goal as gl
from umwayi import goalgit as gg
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

A1, B1, C1, D1 = "umwayi/a.py", "umwayi/b.py", "umwayi/c.py", "umwayi/d.py"
PLAN = [[A1], [B1], [A1, C1], [B1, D1]]  # T-03 shares a file with T-01, T-04 with T-02
ROLES = {"claude-build": "builder", "kiro-test": "tester", "claude-guide": "check"}
LIMIT = 40  # seconds a fake builder or a loop waits at a rendezvous (real time, reached only when the proof fails)
A_TEXT = "head = 1\nm1 = 0\nm2 = 0\nm3 = 0\ntail = 1\n"  # a fix of the head and a change of the tail merge without a conflict
A_FIX = A_TEXT.replace("head = 1", "head = 2")
A_T03 = A_TEXT.replace("tail = 1", "tail = 3")


def wait_marker(path, limit=LIMIT):
    """A loop process waits for a marker file (a rendezvous, not a delay)."""
    end = time.monotonic() + limit
    while not os.path.exists(path):
        if time.monotonic() > end:
            raise AssertionError(f"no marker {path}")
        time.sleep(0.01)


class RoutedDouble(rs.ChildDouble):
    """The spawn of the tests, but the script comes from the (task, role) of the child, so loops in processes cannot take each
    other's scripts. The task is read from the working folder of the child. Each start leaves a marker file."""

    def __init__(self, case, table):
        super().__init__(case, [])
        self.table = {k: list(v) for k, v in table.items()}
        self.lock = threading.Lock()
        self.use_run_id = True  # side by side, the spend of a run is counted from its own run id (without it: every run of the agent)

    def spawn(self, argv, cwd, environ):
        workdir = argv[argv.index("--workdir") + 1] if "--workdir" in argv else str(cwd)
        m = re.search(r"-(t-\d+)$", workdir.rstrip("/"))
        key = (m.group(1).upper() if m else "plan", ROLES.get(argv[5], argv[5]))
        with self.lock:
            if environ.get("UMWAYI_FINAL_LOOK") != "1":
                self.scripts = [self.table[key].pop(0)] if self.table.get(key) else []
            proc = super().spawn(argv, cwd, environ)
        (self.case.marks / f"spawned-{key[0]}-{key[1]}-{os.getpid()}").write_text("1", encoding="ascii")
        return proc


def rendezvous(marks, task, others, goal, files, extra=()):
    """A builder that says it started, waits until each of `others` started, then does its work and says it ended."""
    steps = [{"write": f"{marks}/start-{task}", "text": "1"}]
    steps += [{"wait_for": f"{marks}/start-{o}", "timeout": LIMIT} for o in others]
    return steps + rs.builder_steps(goal=goal, task=task, files=files, extra=[{"write": f"{marks}/end-{task}", "text": "1"}, *extra])


def pack(o):
    if is_dataclass(o):
        return asdict(o)
    return o


class ProofCase(ParallelCase):
    def setUp(self):
        super().setUp()
        self.marks = self.root.parent / "marks"
        self.marks.mkdir()
        self.double = None

    # ---- the scripts

    def goal4(self, budget=400):
        return self.goal_with(*PLAN, goal_budget=budget)

    def route(self, table):
        full = dict(table)
        for key in [k for k in table if k[1] == "builder"]:
            full.setdefault((key[0], "tester"), [{"steps": rs.tester_steps(), "spend": 2}])
            full.setdefault((key[0], "check"), [{"steps": rs.check_steps(), "spend": 2}])
        self.double = RoutedDouble(self, full)
        self.children = self.double
        return self.double

    def spawned(self, task, role="builder"):
        return list(self.marks.glob(f"spawned-{task}-{role}-*"))

    # ---- one process for each loop

    def env_kw(self):
        return dict(clock=self.clock, mono=self.clock, sleep=self.sleep, spawn=self.double.spawn,
                    gate=lambda root, name, workdir=None: agents.Result(0, []), busy_wait=1.0)

    def env_of(self):
        self.env = gr.Env(root=self.root, out=self.out.append, **self.env_kw())
        return self.env

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.out.append, env_kw=self.env_kw())

    def start(self, name, fn):
        """Run `fn` in its own process (a fork of this one: the fake clock, the root and the double come along). The result and the
        lines it said come back as a file."""
        result = self.marks / f"result-{name}.json"

        def child():
            code = 0
            try:
                value = {"value": pack(fn()), "out": list(self.out)}
            except BaseException as e:  # the parent reads it
                value = {"error": repr(e), "out": list(self.out)}
                code = 1
            result.write_text(json.dumps(value), encoding="utf-8")
            os._exit(code)

        proc = multiprocessing.get_context("fork").Process(target=child, name=name)
        proc.start()
        self.addCleanup(lambda: proc.is_alive() and proc.kill())
        return name, proc

    def join(self, *procs):
        """The results of the loops, by name. A loop that died or took too long fails the test."""
        got = {}
        for name, proc in procs:
            proc.join(LIMIT * 3)
            self.assertFalse(proc.is_alive(), f"loop {name} did not end")
            data = json.loads((self.marks / f"result-{name}.json").read_text(encoding="utf-8"))
            self.assertNotIn("error", data, (name, data))
            got[name] = data
        return got

    def outcome(self, data):
        return gr.Outcome(**data["value"])

    def pick(self, goal):
        """What the loop would start now: its own pick, with the window and the cross goal file guard."""
        return goalloop._guarded_pick(self.ctx(), goalloop._State(), goal, ())

    def second_loop(self, goal, first, second, others=()):
        """The second loop: it sees `first` held by the first loop, picks `second` (the real pick) and supervises it."""
        def run():
            wait_marker(self.marks / f"start-{first}")
            assert self.pick(goal) == (goal, second), self.pick(goal)
            return gr.supervise(self.env_of(), goal, second)
        return self.start(f"loop-{second}", run)

    def first_loop(self, goal, first):
        return self.start(f"loop-{first}", lambda: gr.supervise(self.env_of(), goal, first))

    def pair(self, goal, first, second):
        p1 = self.first_loop(goal, first)
        p2 = self.second_loop(goal, first, second)
        return self.join(p1, p2)

    # ---- the phases of goal A

    def phase1(self, goal):
        """T-01 and T-02 side by side."""
        self.route({("T-01", "builder"): [{"steps": rendezvous(self.marks, "T-01", ["T-02"], goal, {A1: A_TEXT}), "spend": 5}],
                    ("T-02", "builder"): [{"steps": rendezvous(self.marks, "T-02", ["T-01"], goal, {B1: "y = 1\n"}), "spend": 5}]})
        return self.pair(goal, "T-01", "T-02")

    def phase2(self, goal, also=(), fix=None):
        """T-03 (on the tip of T-01) and T-04 (on the tip of T-02) side by side, with `also` (the fix try) in the rendezvous."""
        table = {("T-03", "builder"): [{"steps": rendezvous(self.marks, "T-03", ["T-04", *also], goal, {A1: A_T03, C1: "z = 3\n"}), "spend": 5}],
                 ("T-04", "builder"): [{"steps": rendezvous(self.marks, "T-04", ["T-03", *also], goal, {B1: "y = 4\n", D1: "w = 4\n"}), "spend": 5}]}
        table.update(fix or {})
        self.route(table)
        procs = [self.first_loop(goal, "T-03"), self.second_loop(goal, "T-03", "T-04")]
        return procs

    # ---- a fix try of T-01 beside the builds of T-03 and T-04

    def fix_table(self, goal):
        marks = self.marks
        steps = ([{"write": f"{marks}/start-fix", "text": "1"}, {"wait_for": f"{marks}/start-T-03", "timeout": LIMIT},
                  {"wait_for": f"{marks}/start-T-04", "timeout": LIMIT}]
                 + rs.builder_steps(goal=goal, task="T-01", files={A1: A_FIX}))
        return {("T-01", "builder"): [{"steps": steps, "spend": 1}], ("T-01", "tester"): [{"steps": rs.tester_steps(), "spend": 1}],
                ("T-01", "check"): [{"steps": rs.check_steps(), "spend": 1}]}

    def fix_beside(self, goal):
        """The builds of T-03 and T-04 and a fix try of T-01, all three in the air at once (each waits for the others' markers)."""
        procs = self.phase2(goal, also=["fix"], fix=self.fix_table(goal))

        def run_fix():
            wait_marker(self.marks / "start-T-03")  # the builds are under way
            with gr.task_try_locks(self.root, goal, "T-01"):
                return gr.run_fix_try(self.env_of(), goal, "T-01")
        procs.append(self.start("fix", run_fix))
        return self.join(*procs)

    def states(self, goal):
        return [self.task_state(goal, f"T-0{i}")[0] for i in range(1, 5)]

    def build_all(self, goal):
        got = self.phase1(goal)
        for t in ("T-01", "T-02"):
            self.assertEqual(self.outcome(got[f"loop-{t}"]).state, "in review", got)
        got = self.join(*self.phase2(goal))
        for t in ("T-03", "T-04"):
            self.assertEqual(self.outcome(got[f"loop-{t}"]).state, "in review", got)
        self.assertEqual(self.states(goal), ["in review"] * 4)


class ParallelStartTests(ProofCase):
    def test_1_two_tasks_with_disjoint_files_run_at_the_same_time_and_the_overlapping_one_waits(self):
        goal = self.goal4()
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01", "T-02"])  # T-03 and T-04 overlap an earlier task
        self.assertEqual(gr.start_past(self.root, goal, "T-03"), (False, ("order", "T-01", "queued", "approved")))
        got = self.phase1(goal)
        for t in ("T-01", "T-02"):
            out = self.outcome(got[f"loop-{t}"])
            self.assertEqual((out.state, out.reason), ("in review", "checked"), got)
            self.assertTrue((self.marks / f"end-{t}").exists())  # a builder ends only after the other one started
        self.assertEqual(self.states(goal), ["in review", "in review", "queued", "queued"])
        self.assertEqual(self.spawned("T-03"), [])  # T-03 never started while T-01 ran
        base = rs.git(self.root, "rev-parse", "main")  # both builds were separate branches on the same base
        self.assertEqual([gs.read_task(self.root, goal, t)["base"] for t in ("T-01", "T-02")], [base, base])

    def test_1b_the_later_tasks_start_side_by_side_on_the_tips_of_the_tasks_they_overlap(self):
        goal = self.goal4()
        self.phase1(goal)
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-03", "T-04"])
        self.assertEqual(gr.stack_base_task(self.root, goal, "T-03"), "T-01")
        self.assertEqual(gr.stack_base_task(self.root, goal, "T-04"), "T-02")
        got = self.join(*self.phase2(goal))
        for t in ("T-03", "T-04"):
            out = self.outcome(got[f"loop-{t}"])
            self.assertEqual((out.state, out.reason), ("in review", "checked"), got)
        for later, earlier in (("T-03", "T-01"), ("T-04", "T-02")):
            self.assertEqual(gs.read_task(self.root, goal, later)["base"], gs.read_task(self.root, goal, earlier)["tip"])

    def test_the_window_of_two_holds_a_third_start_of_the_same_goal(self):
        goal = self.goal_with([A1], [B1], [C1])
        self.route({})
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-02", "running", "start")
        self.assertEqual(goalloop._start_block(self.ctx(), goalloop._State(), goal, "T-03", []), "window")


class CrossGoalTests(GoalLoopCase):
    """Goal B beside goal A, goal C waits for goal A. The loop is the real `loop all`, with the supervisor replaced as in
    tests/test_g0564_cross_goal.py: the pick, the guard and the line are the real code."""

    def test_2_a_goal_with_other_files_starts_beside_goal_a_and_a_goal_that_shares_a_file_waits(self):
        a, c, b = self.g_ready(1), self.g_ready(1), self.disjoint(1)  # A and C name the same files, B has files of its own
        self.to_review(a, "T-01")  # goal A has a finished task that is not merged
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertIn((b, "T-01"), self.started)  # B starts beside A
        self.assertNotIn((c, "T-01"), self.started)  # C waits
        waits = self.lines("waits: its files overlap")
        self.assertEqual(len(waits), 1, waits)
        self.assertTrue(waits[0].startswith(f"Loop: goal {c} task T-01 waits: its files overlap goal {a} task T-01 ("), waits)


class BudgetRaceTests(ProofCase):
    def test_3_two_starts_in_the_same_instant_against_a_budget_for_one_start_one(self):
        goal = self.goal_with([A1], [B1], goal_budget=60)  # the plan used 20 and a task may use 30: room for one (a supervisor repairs a hand edited goal file)
        self.route({("T-01", "builder"): [{"steps": rs.builder_steps(goal=goal, task="T-01", files={A1: "x\n"}), "spend": 5}],
                    ("T-02", "builder"): [{"steps": rs.builder_steps(goal=goal, task="T-02", files={B1: "y\n"}), "spend": 5}]})
        barrier = multiprocessing.get_context("fork").Barrier(2)
        real = gr.reserve_start

        def meet(root, g, t):
            barrier.wait(LIMIT)  # both supervisors are at the reserve step at once
            return real(root, g, t)

        def run(task):
            with mock.patch.object(gr, "reserve_start", meet):
                return gr.supervise(self.env_of(), goal, task)

        got = self.join(self.start("a", lambda: run("T-01")), self.start("b", lambda: run("T-02")))
        started = sorted(p.name.split("-")[1] for p in self.marks.glob("spawned-*-builder-*"))
        self.assertEqual(len(started), 1, (started, got))
        self.assertEqual(sorted(self.task_state(goal, t)[0] for t in ("T-01", "T-02")), ["in review", "queued"], got)


class FixBesideBuildTests(ProofCase):
    def test_4_a_fix_try_of_t01_runs_beside_the_builds_of_t03_and_t04_and_the_stacked_task_is_restacked(self):
        goal = self.goal4()
        self.phase1(goal)
        old = gs.read_task(self.root, goal, "T-01")["tip"]
        got = self.fix_beside(goal)
        fix = self.outcome(got["fix"])
        self.assertEqual((fix.exit, fix.state), (0, "in review"), got)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["tip"], old)  # the tip of T-01 moved
        self.assertTrue((self.marks / "start-fix").exists() and (self.marks / "end-T-03").exists())
        self.assertEqual(self.states(goal), ["in review"] * 4, got)
        t3 = gs.read_task(self.root, goal, "T-03")
        self.assertEqual(t3.get(gs.RESTACK_KEY), ["T-01"], got)  # T-03 was built on the old tip of T-01: it wants a restack
        for task in ("T-01", "T-02", "T-04"):  # T-02 and T-04 have files of their own: they were built from main, not on T-01
            self.assertNotIn(gs.RESTACK_KEY, gs.read_task(self.root, goal, task), task)
        self.assertEqual(gr.stacked_on(self.root, goal, "T-01"), {"T-03"})

    def test_4b_a_task_that_is_running_when_the_tip_moves_is_marked_and_a_task_with_files_of_its_own_is_not(self):
        goal = self.goal4()
        self.phase1(goal)
        self.move(goal, "T-03", "running", "start")  # started on the old tip of T-01, no tip of its own yet
        self.assertEqual(gs.mark_restack(self.root, goal, "T-01", only=gr.stacked_on(self.root, goal, "T-01")), ["T-03"])
        self.assertEqual(gs.mark_restack(self.root, goal, "T-01", only=gr.stacked_on(self.root, goal, "T-01")), [])  # once
        self.assertEqual(gs.mark_restack(self.root, goal, "T-01"), ["T-02"])  # without `only`: the old rule marks every built task


def gate_run(case):
    """The git seam of the gate tests: real git, a fake check worktree."""
    def run(name, **params):
        if name in ("goal_worktree", "worktree_remove"):
            return 0, ""
        r = gg.run_git(name, case.root, **params)
        return r.code, r.text()
    return run


class GateTests(ProofCase):
    def setUp(self):
        super().setUp()
        rs.git(self.root, "config", "user.name", "t")  # the merge commits of the gate need an identity; a CI machine has none
        rs.git(self.root, "config", "user.email", "t@example.invalid")

    def combine(self, goal, verdicts=None, say=None):
        obj = json.loads((gs.goal_dir(self.root, goal) / "goal.json").read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)
        calls, verdicts = [], verdicts or {}

        def tester(task, checks, tip, branch, worktree):
            calls.append(task)
            return [(i, verdicts.get(task, "pass"), "") for i in range(1, len(checks) + 1)], 0, None

        word = goalgate.combine(self.root, goal, ["T-01", "T-02", "T-03", "T-04"], rs.git(self.root, "rev-parse", "main"),
                                run=gate_run(self), when=self.when, run_tester=tester, say=say, now=self.clock())
        return word, calls

    def show(self, ref, path):
        return rs.git(self.root, "show", f"{ref}:{path}")

    def test_5a_the_combined_goal_merges_in_plan_order_after_a_restack_with_a_check_after_each_merge(self):
        goal = self.goal4()
        self.phase1(goal)
        self.fix_beside(goal)
        self.assertEqual(self.states(goal), ["in review"] * 4)
        old3 = gs.read_task(self.root, goal, "T-03")["tip"]
        word, calls = self.combine(goal)
        self.assertEqual(word[0], "ok", word)
        self.assertEqual(calls, ["T-01", "T-02", "T-03", "T-04"])  # the checks ran after each merge, in plan order
        self.assertNotEqual(gs.read_task(self.root, goal, "T-03")["tip"], old3)  # the stacked task was restacked first
        self.assertNotIn(gs.RESTACK_KEY, gs.read_task(self.root, goal, "T-03"))
        name = f"umwayi/{goal.lower()}"
        self.assertEqual(self.show(name, A1), A_FIX.replace("tail = 1", "tail = 3").strip())  # the fix of T-01 and the change of T-03 both
        self.assertEqual(self.show(name, D1), "w = 4")
        self.assertEqual(rs.git(self.root, "log", "--first-parent", "--format=%s", name).splitlines()[:4],
                         [f"Combine {goal} T-04", f"Combine {goal} T-03", f"Combine {goal} T-02", f"Combine {goal} T-01"])

    def test_5b_a_failed_check_of_t02_requeues_t02_and_its_dependant_and_nothing_else(self):
        goal = self.goal4()
        self.build_all(goal)
        said = []
        word, calls = self.combine(goal, verdicts={"T-02": "fail"}, say=said.append)
        self.assertEqual(word[:3], ("gate", "T-02", "gate_failed"), word)
        self.assertEqual(calls, ["T-01", "T-02"])
        self.assertEqual(self.states(goal), ["in review", "queued", "in review", "queued"])  # T-04 shares b.py with T-02; T-03 does not
        self.assertEqual(gs.read_task(self.root, goal, "T-02")["reason"], "gate_failed")
        self.assertEqual(said, [f"Gate: goal {goal} stopped at task T-02 (gate_failed): tasks before it are kept"])
        name = f"umwayi/{goal.lower()}"
        self.assertEqual(self.show(name, A1), A_TEXT.strip())  # T-01 is kept
        self.assertEqual(gp.branch_name(goal, "T-03"), gs.read_task(self.root, goal, "T-03")["branch"])


if __name__ == "__main__":
    unittest.main()
