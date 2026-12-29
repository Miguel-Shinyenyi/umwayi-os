"""G-0052 T-03: `umwayi goal loop`, the goal loop (umwayi/goalloop.py, umwayi/goal.py, umwayi/cli.py).

The supervisor is replaced by a small fake that moves the next queued task to a state and says how it ended, the merge
observation by a fake that merges the tasks a test names, and the auto publish by a fake that records a publish and opens
a pull request in a list. What is tested is the loop: its passes, its stops, its owner gate, its exit codes and the things
it must never do.
"""

import contextlib
import inspect
import io
import os
import re
import stat
import subprocess
import sys
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import cli
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalpr, goalpush
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import guidance, kill


def args(goal, wait=1):
    return cs.ns(goal_command="loop", goal=goal, wait_seconds=wait)


class LoopCase(cs.CmdCase):
    ending = "in review"  # how the fake supervisor ends each task it starts
    publishing = True  # whether the fake auto publish opens a draft pull request

    def setUp(self):
        super().setUp()
        # G-0698: run_loop stamps the module wide _BEGUN and _RUNS; an earlier test of the same process must not leave a short slice or
        # measured runs that change the start floor of this one.
        begun, runs = goalloop._BEGUN[:], goalloop._RUNS[:]
        goalloop._BEGUN[0], goalloop._BEGUN[1] = None, 0.0
        del goalloop._RUNS[:]
        self.addCleanup(lambda: (goalloop._BEGUN.__setitem__(slice(None), begun), goalloop._RUNS.__setitem__(slice(None), runs)))
        self.started = []
        self.published = []
        self.trace = []
        self.open_prs = []
        self.merge_next = []
        self.naps = 0
        self.on_nap = None

    # ---- the fakes

    def fake_supervise(self, env, goal):
        task = gr.next_queued(self.root, goal)
        if task is None:
            return gr.Outcome(0, "in review", "checked", "waiting")
        self.started.append((goal, task))
        self.trace.append(f"run {task}")
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())
        if self.ending == "in review":
            gs.change_state(self.root, goal, task, "in review", "checked", when=self.when, now=self.clock(),
                            branch=f"umwayi/{goal.lower()}-{task.lower()}", tip="b" * 40, spent_uu=10)
            return gr.Outcome(0, "in review", "checked", "in_review")
        if self.ending == "failed":
            gs.change_state(self.root, goal, task, "failed", "builder", when=self.when, now=self.clock(), spent_uu=10)
            return gr.Outcome(2, "failed", "builder", "agent_exit_2")
        if self.ending == "kill":
            return gr.Outcome(3, "", "kill", "kill_switch")
        gs.change_state(self.root, goal, task, "needs owner", "ask", when=self.when, now=self.clock())
        return gr.Outcome(3, "needs owner", "ask", "rules_said_ask")

    def fake_publish(self, ctx, goal, only=None):
        """One pull request at a time, as the real publish: nothing is published while a pull request is open."""
        if not self.publishing or self.open_prs:
            return {}
        waiting = [(g, t) for g in gs.list_goals(self.root) for t in gs.list_tasks(self.root, g)
                   if gs.read_task(self.root, g, t)["state"] == "in review"]
        for g, t in waiting:
            if g == goal and (g, t) not in self.published and only in (None, t):
                self.published.append((g, t))
                self.open_prs = [len(self.published)]
                self.trace.append(f"publish {t}")
                return

    def fake_observe(self, env, goal):
        self.trace.append("observe")
        for task in list(self.merge_next):
            if gs.read_task(self.root, goal, task)["state"] == "in review":
                gs.change_state(self.root, goal, task, "merged", "observed", when=self.when, now=self.clock(), commit="b" * 40)
                self.merge_next.remove(task)

    def nap(self, seconds):
        self.naps += 1
        if self.on_nap:
            self.on_nap(self.naps)

    # ---- running the loop

    def patches(self, observe=True):
        ps = [mock.patch.object(gr, "supervise", self.fake_supervise),
              mock.patch.object(gl, "auto_publish", self.fake_publish),
              mock.patch.object(gl, "_published", lambda ctx, g, t: (g, t) in self.published),
              mock.patch.object(gl, "_published_set", lambda ctx: set(self.published)),  # the same answer, for all at once
              mock.patch.object(goalpush, "origin_repo", lambda root: "owner/project"),
              mock.patch.object(goalpr, "open_numbers", lambda repo: list(self.open_prs))]
        if observe:
            ps.append(mock.patch.object(gr, "observe_merges", self.fake_observe))
        return ps

    def loop(self, goal, passes=10, wait=1, observe=True):
        c = self.ctx()
        with contextlib.ExitStack() as stack:
            for p in self.patches(observe):
                stack.enter_context(p)
            return goalloop.run_loop(c, goal, wait, passes, self.nap)

    def dispatch(self, a, observe=True):
        c = self.ctx()
        with mock.patch.object(gr, "supervise", self.fake_supervise), \
                mock.patch.object(gr, "observe_merges", self.fake_observe if observe else gr.observe_merges):
            return gl.dispatch(c, a)

    def g_ready(self, tasks=1):
        goal = self.g_start(tasks)
        self.assertEqual(self.g_approve(goal, goal_budget_uu=200), 0, self.err)
        return goal

    def states(self, goal):
        return [gs.read_task(self.root, goal, t)["state"] for t in gs.list_tasks(self.root, goal)]

    def text(self):
        return "\n".join(self.out + self.err)


class PassTests(LoopCase):
    def test_each_pass_observes_merges_publishes_a_ready_task_when_the_slot_is_free_and_runs_the_next_task(self):
        goal = self.g_ready(4)
        merged_in_a_nap = lambda n: (setattr(self, "merge_next", ["T-01"]), setattr(self, "open_prs", []))  # the owner merges T-01
        self.on_nap = merged_in_a_nap
        self.assertEqual(self.loop(goal, passes=5), 0, self.err)
        self.assertEqual(self.trace, ["observe", "run T-01", "publish T-01",
                                      "observe", "run T-02",
                                      "observe", "run T-03",  # one finished task waits behind T-01's pull request
                                      "observe",  # two wait: nothing to publish, nothing to run
                                      "observe", "publish T-02", "run T-04"])
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02"), (goal, "T-03"), (goal, "T-04")])
        self.assertEqual(self.states(goal), ["merged", "in review", "in review", "in review"])
        self.assertEqual(self.naps, 1)  # the only wait was for the owner's merge
        self.assertIn("Publish waits: pull request #1 is open on owner/project.", self.text())

    def test_every_pass_observes_merges_even_when_nothing_else_happens(self):
        goal = self.g_ready(1)
        self.ending = "in review"
        self.publishing = False
        self.loop(goal, passes=3)
        self.assertEqual(self.trace.count("observe"), 3)

    def test_a_ready_task_is_not_published_while_a_pull_request_is_open(self):
        goal = self.g_ready(3)
        self.open_prs = [7]
        self.publishing = True
        self.loop(goal, passes=3)
        self.assertEqual(self.published, [])  # pull request 7 is open: nothing is pushed
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02")])  # and no task beyond two waiting ones starts
        self.assertIn("Publish waits: pull request #7 is open", self.text())

    def test_a_pull_request_list_that_cannot_be_read_publishes_nothing(self):
        goal = self.g_ready(2)
        self.publishing = False
        self.loop(goal, passes=1)  # T-01 in review, ready
        c = self.ctx()
        with mock.patch.object(goalpush, "origin_repo", lambda root: "owner/project"), \
                mock.patch.object(goalpr, "open_numbers", lambda repo: None), \
                mock.patch.object(gl, "auto_publish", side_effect=AssertionError("published")):
            goalloop._publish(c, goalloop._State())
        self.assertIn("could not be read", self.text())

    def test_a_root_with_no_github_origin_publishes_nothing_and_says_nothing(self):
        goal = self.g_ready(2)
        self.publishing = False
        self.loop(goal, passes=1)
        c = self.ctx()
        with mock.patch.object(goalpush, "origin_repo", lambda root: None), \
                mock.patch.object(gl, "auto_publish", side_effect=AssertionError("published")):
            goalloop._publish(c, goalloop._State())

    def test_the_loop_ends_when_every_task_is_merged(self):
        goal = self.g_ready(1)
        self.on_nap = lambda n: self.merge_next.append("T-01")
        self.assertEqual(self.loop(goal, passes=10), 0, self.err)
        self.assertEqual(self.states(goal), ["merged"])
        self.assertIn(f"Goal {goal} is done: every task is merged.", self.text())
        self.assertEqual(self.naps, 1)

    def test_a_failed_task_ends_the_loop_with_2_and_starts_nothing_more(self):
        self.ending = "failed"
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal), 2)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual(self.states(goal), ["failed", "queued"])

    def test_a_budget_that_would_be_passed_starts_nothing_and_is_named_once(self):
        goal = self.g_ready(2)
        with mock.patch.object(gr, "budget_block", lambda root, g, t: "goal" if t == "T-02" else None):
            self.loop(goal, passes=4)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual([l for l in self.out if "would pass its goal budget" in l and l.startswith("Refill")],
                         [f"Refill: goal {goal} task T-02 is not started, it would pass its goal budget."])
        # scan 2 (Q-0368): and the owner's list names it, so the wait is not silent
        self.assertTrue(any(f"goal {goal} task T-02 cannot start, it would pass its goal budget" in l for l in self.out), self.out)


class StopTests(LoopCase):
    def test_a_stopped_goal_ends_the_loop_at_once_with_0_and_starts_nothing(self):
        goal = self.g_ready(2)
        self.assertEqual(self.call("stop", goal), 0, self.err)
        self.assertEqual(self.loop(goal), 0)
        self.assertEqual((self.started, self.naps, self.trace), ([], 0, []))

    def test_goal_stop_during_a_wait_ends_the_loop_within_one_pass(self):
        self.publishing = False  # T-01 and T-02 stay ready, so the loop waits
        goal = self.g_ready(3)
        self.on_nap = lambda n: self.call("stop", goal)
        self.assertEqual(self.loop(goal, passes=10), 0, self.err)
        self.assertEqual(self.naps, 1)
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02")])
        self.assertEqual(self.trace.count("observe"), 3)  # two passes that ran a task and the one that waited: none after the stop
        self.assertIn(f"Goal {goal} is stopped. The goal loop ends.", self.text())

    def test_the_kill_switch_during_a_wait_ends_the_loop_within_one_pass_with_3(self):
        self.publishing = False
        goal = self.g_ready(3)
        self.on_nap = lambda n: kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(goal, passes=10), 3)
        self.assertEqual(self.naps, 1)
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02")])
        self.assertEqual(self.trace.count("observe"), 3)

    def test_the_kill_switch_before_the_start_starts_nothing(self):
        goal = self.g_ready(2)
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(goal), 3)
        self.assertEqual((self.started, self.naps, self.trace), ([], 0, []))

    def test_the_kill_switch_seen_by_a_started_task_ends_the_loop_with_3(self):
        self.ending = "kill"
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal), 3)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_a_goal_stopped_after_a_task_ran_is_not_started_again(self):
        goal = self.g_ready(3)
        self.on_nap = None
        real = self.fake_supervise

        def supervise(env, g):
            o = real(env, g)
            self.call("stop", goal)  # the owner stops the goal while the task runs
            return o
        with mock.patch.object(self, "fake_supervise", supervise):
            self.assertEqual(self.loop(goal, passes=5), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])


class OwnerGateTests(LoopCase):
    def wait_for_owner(self, goal, task="T-01"):
        gs.change_state(self.root, goal, task, "needs owner", "unclear", when=self.when, now=self.clock())

    def test_no_work_starts_while_a_task_needs_the_owner_and_the_loop_says_which(self):
        goal = self.g_ready(2)
        self.wait_for_owner(goal)
        self.assertEqual(self.loop(goal, passes=3), 0, self.err)
        self.assertEqual(self.started, [])
        text = self.text()
        self.assertIn(f"Waiting for you: goal {goal} task T-01 needs you (unclear).", text)
        self.assertIn(f"umwayi goal answer {goal} T-01 yes", text)
        self.assertEqual(self.naps, 2)  # it waits only for the owner
        self.assertEqual(len([l for l in self.out if l.startswith("Waiting for you")]), 1)  # said once, not every pass

    def test_a_task_of_another_goal_that_needs_the_owner_also_holds_the_loop(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.wait_for_owner(second)
        self.loop(first, passes=2)
        self.assertEqual(self.started, [])
        self.assertIn(f"goal {second} task T-01 needs you", self.text())

    def test_an_answer_lets_the_loop_go_on(self):
        goal = self.g_ready(1)
        self.wait_for_owner(goal)

        def answer(n):
            self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        self.on_nap = answer
        self.loop(goal, passes=2)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_a_task_that_ends_needing_the_owner_makes_the_loop_wait_and_not_end(self):
        self.ending = "needs owner"
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal, passes=3), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual(self.states(goal), ["needs owner", "queued"])
        self.assertEqual(self.naps, 1)  # pass 2 found the gate and waited; pass 3 was the last
        self.assertIn(f"Handled, no action for you: goal {goal} task T-01 needs goal creation (reason ", self.text())  # G-0547: its gap row is open


class NeverMergesTests(LoopCase):
    def test_the_loop_never_merges_never_pushes_and_never_marks_a_pull_request_ready(self):
        goal = self.g_ready(3)
        main = rs.git(self.root, "rev-parse", "main")
        real_popen, real_run = subprocess.Popen, subprocess.run
        calls = []

        def watch(argv):
            words = [str(a) for a in argv] if isinstance(argv, (list, tuple)) else str(argv).split()
            calls.append(words)
            self.assertFalse({"merge", "ready", "push", "rebase", "pull", "fetch", "reset"} & set(words), words)

        def popen(argv, *a, **kw):
            watch(argv)
            return real_popen(argv, *a, **kw)

        def run(argv, *a, **kw):
            watch(argv)
            return real_run(argv, *a, **kw)
        with mock.patch.object(subprocess, "Popen", popen), mock.patch.object(subprocess, "run", run):
            self.loop(goal, passes=4, observe=False)  # the real merge observation runs: a read only question
        self.assertTrue(calls, "the real observation asked git nothing")
        self.assertEqual(rs.git(self.root, "rev-parse", "main"), main)
        self.assertNotIn("merged", self.states(goal))

    def test_the_loop_has_no_command_that_merges_or_pushes_in_its_text(self):
        """Owner, 2026-12-12 (queue row Q-0180, goal G-0131): the loop may mark its own open draft ready, once, so that CI
        starts. It does so only through `goalpr.mark_ready`, under the `goal_publish` rule. It still names no command
        itself, and nothing that merges or pushes."""
        src = inspect.getsource(goalloop)
        for word in ('"merge"', '"push"', "pr merge", "pr ready", "gh pr", "--admin", "--auto"):
            self.assertNotIn(word, src)
        self.assertEqual(src.count("goalpr.mark_ready("), 2)  # two places (the loop pass and N29 `ready_at_end`), and neither is a merge
        from umwayi import goalpr as pr
        ready = inspect.getsource(pr.mark_ready)
        for word in ('"merge"', "pr merge", "--admin", "--auto", '"push"'):
            self.assertNotIn(word, ready)

    def test_only_the_owner_moves_a_task_to_merged_and_the_loop_only_observes_it(self):
        goal = self.g_ready(2)
        self.loop(goal, passes=3)
        self.assertNotIn("merged", self.states(goal))  # nothing merged it: the fake observation had no task named


class ExitCodeTests(LoopCase):
    def test_the_loop_exits_only_with_0_2_3_or_64(self):
        seen = {}

        def case(name, code):
            seen[name] = code

        goal = self.g_ready(2)
        case("bad goal id", self.dispatch(args("G-1")))
        case("wait of 0", self.dispatch(args(goal, 0)))
        case("wait too long", self.dispatch(args(goal, 3601)))
        case("no such goal", self.dispatch(args("G-0099")))
        with mock.patch.object(guidance, "guard", side_effect=guidance.AskFirst("guidance.yaml is missing")):
            case("guard says ask", self.dispatch(args(goal)))
        self.ending = "failed"
        case("a task failed", self.dispatch(args(goal)))
        self.ending = "needs owner"
        goal2 = self.g_ready(1)
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=self.clock(), queued_too=True)
        kill.turn_on(self.root, self.when)
        case("kill switch", self.dispatch(args(goal2)))
        kill.turn_off(self.root, self.when)
        case("stopped goal", self.dispatch(args(goal)))
        self.assertEqual(seen, {"bad goal id": 64, "wait of 0": 64, "wait too long": 64, "no such goal": 2,
                                "guard says ask": 3, "a task failed": 2, "kill switch": 3, "stopped goal": 0})
        self.assertEqual(sorted(set(seen.values())), [0, 2, 3, 64])
        self.assertNotIn(1, seen.values())

    def test_an_unexpected_error_is_2_and_prints_no_exception_text(self):
        goal = self.g_ready(1)
        err = io.StringIO()
        with mock.patch.object(gr, "supervise", side_effect=RuntimeError("SECRET-TEXT")), \
                mock.patch.object(gr, "observe_merges", self.fake_observe), mock.patch.object(sys, "stderr", err):
            out = io.StringIO()
            code = cli.main(["--root", str(self.root), "goal", "loop", goal], out=out)
        self.assertEqual(code, 2)
        self.assertNotIn("SECRET-TEXT", err.getvalue() + out.getvalue())

    def crash_in_run_task(self):
        goal = self.g_ready(1)
        err = io.StringIO()
        boom = AttributeError("'NoneType' object has no attribute 'secret_marker_x'")
        with mock.patch.object(gr, "run_task", side_effect=boom), \
                mock.patch.object(gr, "observe_merges", lambda env, g: []), mock.patch.object(sys, "stderr", err):
            code = cli.main(["--root", str(self.root), "goal", "loop", goal], out=io.StringIO())
        return code, err.getvalue()

    def test_q1784_a_crash_line_names_the_frame_and_the_command_but_not_the_message(self):
        code, err = self.crash_in_run_task()
        self.assertEqual(code, 2)
        self.assertIn("stopped by an unexpected error (AttributeError)", err)
        self.assertRegex(err, r"in goalrun\.py:\d+ \w+")
        self.assertIn("while running goal loop", err)
        self.assertNotIn("secret_marker_x", err)
        self.assertNotIn(str(self.root), err)
        self.assertNotIn(os.path.expanduser("~"), err)

    def test_q1784_the_crash_file_is_private_holds_frames_and_passes_the_secret_filter(self):
        from umwayi import scribe
        code, err = self.crash_in_run_task()
        m = re.search(r"Frames saved in (\.umwayi/crashes/\S+\.txt)\.", err)
        self.assertIsNotNone(m, err)
        path = self.root / m.group(1)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text()
        self.assertRegex(text, r"goalrun\.py:\d+ ")
        self.assertNotIn("secret_marker_x", text)
        self.assertNotIn(str(self.root), text)
        for line in text.splitlines():
            self.assertEqual(scribe.clean_line(line), line)

    def test_a_loop_held_by_the_goal_lock_waits_and_does_not_end_with_1(self):
        goal = self.g_ready(1)
        with gs.lock(self.root):
            code = self.loop(goal, passes=2)
        self.assertIn(code, (0, 2, 3, 64))
        self.assertEqual(self.started, [])


class CommandLineTests(LoopCase):
    def test_wrong_use_is_64_and_an_unknown_goal_is_2_through_the_real_command_line(self):
        for argv, want in ((["loop"], 64), (["loop", "G-1"], 64), (["loop", "G-0001", "--wait-seconds", "0"], 64),
                           (["loop", "G-0001", "--wait-seconds", "x"], 64), (["loop", "G-0099"], 2)):
            with self.subTest(argv=argv):
                r = self.umwayi(*argv)
                self.assertEqual(r.returncode, want, r.stdout + r.stderr)

    def test_the_parser_takes_loop_with_a_default_wait_of_60_seconds(self):
        a = cli.build_parser().parse_args(["goal", "loop", "G-0007"])
        self.assertEqual((a.goal_command, a.goal, a.wait_seconds), ("loop", "G-0007", 60))
        self.assertIn("loop", cli.GOAL_COMMANDS)
        self.assertIn("loop", gl.COMMANDS)


if __name__ == "__main__":
    unittest.main()
