"""Muse try 2 (2026-12-14): four fixes toward a flawless shadow mode, each seen live that day.

1. Q-0520: the guide's beside check prompt carries the results umwayi itself recorded for the
   unittest checks, so a guide that may not run shell commands judges without running anything.
2. Follow up of pull request 421: `umwayi goal show` prints what umwayi read in the tree under
   each task of a plan that waits for approval, the same lines the judges of the plan get.
3. Q-0505: the root is not fast forwarded while a helper run is going in it. A run outside the
   goal locks holds the run lock of `umwayi/runlock.py` alone, so the update sees it with a shared
   take and is skipped this time, with one line.
4. Q-0530: the panel answers an `unclear` wait once when the task's recorded tester verdicts all
   passed. A yes goes through the owner's existing Yes rule for `panel_answer`, as for an owner's yes.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import driver as deploy_driver
from deploy import panelstep, shadow
from tests.test_panel import SEED
from tests.test_panel_approves import Case as PanelCase
from umwayi import agents, goallog, goalpacket as gp, goalrun as gr, goalsync, goalstate as gs, panel, runlock, watched
from umwayi.agents import _Run as AgentRun


class RecordedPromptTests(unittest.TestCase):
    """Q-0520: the guide's beside check prompt carries the recorded results for the unittest checks."""

    def packet(self):
        return gp.Packet(id="T-01", goal="Do the numbered piece of work now.", context=(),
                         checks=("python3 -m unittest tests.foo passes", "Read the docs now please."), outcome={},
                         size=30, model="sonnet", effort="high", files=("a.py",), budget_uu=30)

    def test_the_beside_prompt_carries_each_recorded_result(self):
        text = gr.check_prompt(self.packet(), "b", "a" * 40, 2, None, "n1",
                               recorded=((1, "python3 -m unittest tests.foo", "pass"),))
        self.assertIn("1. python3 -m unittest tests.foo passes", text)
        self.assertIn("Recorded results, run by umwayi itself as data", text)
        self.assertIn("1. python3 -m unittest tests.foo -> pass", text)
        self.assertIn("you do not see its verdicts", text)

    def test_no_recorded_results_reads_as_before(self):
        text = gr.check_prompt(self.packet(), "b", "a" * 40, 2, None, "n1")
        self.assertNotIn("Recorded results", text)
        self.assertIn("you do not see its verdicts", text)

    def test_recorded_results_run_only_the_unittest_checks(self):
        from tests.goal import runsupport as rs

        run = SimpleNamespace(worktree=str(Path(".").resolve()), packet=self.packet(),
                              env=SimpleNamespace(child_environ=lambda: {}))
        with mock.patch.object(gr, "_run_tool", return_value=0) as tool:
            got = gr._Run.recorded_checks(run)
        self.assertEqual(got, ((1, "python3 -m unittest tests.foo", "pass"),))
        self.assertEqual(tool.call_count, 1)
        self.assertIn("unittest", tool.call_args[0][0])

    def test_a_failed_check_records_fail_and_an_unrunnable_one_gives_no_line(self):
        run = SimpleNamespace(worktree=str(Path(".").resolve()), packet=self.packet(),
                              env=SimpleNamespace(child_environ=lambda: {}))
        with mock.patch.object(gr, "_run_tool", return_value=1):
            self.assertEqual(gr._Run.recorded_checks(run), ((1, "python3 -m unittest tests.foo", "fail"),))
        with mock.patch.object(gr, "_run_tool", return_value=None):
            self.assertEqual(gr._Run.recorded_checks(run), ())

    def test_no_worktree_gives_no_lines_and_runs_nothing(self):
        run = SimpleNamespace(worktree=None, packet=self.packet(),
                              env=SimpleNamespace(child_environ=lambda: {}))
        with mock.patch.object(gr, "_run_tool") as tool:
            self.assertEqual(gr._Run.recorded_checks(run), ())
        tool.assert_not_called()


class RecordedWiringTests(unittest.TestCase):
    """The beside check prompt is built with what `recorded_checks` recorded."""

    def test_the_beside_prompt_receives_the_recorded_results(self):
        from tests.goal import runsupport as rs

        case = rs.RunCase("runTest")
        case.setUp()
        self.addCleanup(case.doCleanups)
        goal = case.approved(1)
        seen = []
        real = gr.check_prompt

        def spy(*a, **k):
            seen.append(k)
            return real(*a, **k)

        recorded = ((1, "python3 -m unittest tests.x", "pass"),)
        with mock.patch.object(gr._Run, "recorded_checks", lambda self: recorded), \
                mock.patch.object(gr, "check_prompt", spy):
            out = case.run_task(goal, "T-01", case.good_scripts(), review_beside=True)
        self.assertEqual(out.exit, 0, case.out)
        beside = [k for k in seen if k.get("verdicts") is None and "recorded" in k]
        self.assertNotEqual(beside, [])
        self.assertEqual(beside[0]["recorded"], recorded)


class ShowTreeLinesTests(unittest.TestCase):
    """Follow up of pull request 421: `goal show` prints what umwayi read in the tree."""

    def show(self, case, goal):
        from umwayi import goal as gl

        out = []
        ctx = SimpleNamespace(root=case.root, when=case.when, say=lambda *a: out.extend(a))
        gl._print_show(ctx, goal)
        return "\n".join(out)

    def test_a_plan_that_waits_shows_what_umwayi_read(self):
        from tests.goal import goalsupport as gsup

        case = gsup.GoalCase("runTest")
        case.setUp()
        self.addCleanup(case.doCleanups)
        goal = case.planned(1)
        text = self.show(case, goal)
        self.assertIn("read by umwayi in the tree: umwayi/piece1.py is not in the tree: the task makes it.", text)

    def test_an_approved_goal_shows_no_tree_lines(self):
        from tests.goal import goalsupport as gsup

        case = gsup.GoalCase("runTest")
        case.setUp()
        self.addCleanup(case.doCleanups)
        goal = case.approved(1)
        self.assertNotIn("read by umwayi in the tree", self.show(case, goal))

    def test_a_tree_that_cannot_be_read_prints_nothing_extra(self):
        from umwayi import goal as gl

        with mock.patch("umwayi.planfiles.facts", side_effect=OSError("cannot be read")):
            self.assertEqual(gl._tree_lines(Path("/nonexistent-root"), []), {})


GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


class HelperRunGoingTests(unittest.TestCase):
    """Q-0505: the root is not fast forwarded while a helper run is going in it.

    A plain agent run, a chat, a job or a workflow holds the run lock of `umwayi/runlock.py` alone, never a goal
    lock, so `take_main` used to fast forward the root under it and the helper's guard check then fired on the
    changed files under `tools/`. Now the update is skipped this time, with one line, and the next chance does it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.origin = base / "origin"
        self.root = base / "root"
        seed = base / "seed"
        self.git(base, "init", "--quiet", "--bare", "-b", "main", "origin")
        self.git(base, "init", "--quiet", "-b", "main", "seed")
        (seed / ".gitignore").write_text(".umwayi/\n", encoding="utf-8")
        (seed / "a.txt").write_text("a\n", encoding="utf-8")
        self.git(seed, "add", ".gitignore", "a.txt")
        self.git(seed, "commit", "--quiet", "-m", "seed")
        self.git(seed, "remote", "add", "origin", str(self.origin))
        self.git(seed, "push", "--quiet", "origin", "main")
        subprocess.run(["git", "clone", "--quiet", str(self.origin), str(self.root)], check=True, env=GIT_ENV)
        (seed / "b.txt").write_text("b\n", encoding="utf-8")
        self.git(seed, "add", "b.txt")
        self.git(seed, "commit", "--quiet", "-m", "theirs")
        self.git(seed, "push", "--quiet", "origin", "main")
        self.new = self.git(seed, "rev-parse", "HEAD")

    def git(self, where, *args):
        p = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=GIT_ENV, check=True)
        return p.stdout.strip()

    def head(self):
        return self.git(self.root, "rev-parse", "HEAD")

    def test_no_lock_file_means_no_run_is_going_and_nothing_is_made(self):
        self.assertFalse(goalsync.helper_run_going(self.root))
        self.assertFalse((self.root / ".umwayi" / "run.lock").exists())

    def test_an_exclusive_holder_skips_the_update_with_one_line(self):
        self.assertNotEqual(self.head(), self.new)
        with runlock.held(self.root, shared=False):
            self.assertTrue(goalsync.helper_run_going(self.root))
            taken = goalsync.take_main(self.root)
        self.assertFalse(taken.moved)
        self.assertTrue(taken.busy)
        self.assertEqual(taken.line, "main was not updated: another umwayi run holds the run lock.")
        self.assertNotEqual(self.head(), self.new)
        self.assertFalse((self.root / "b.txt").exists())

    def test_a_shared_holder_does_not_skip_the_update(self):
        with runlock.held(self.root, shared=True):
            self.assertFalse(goalsync.helper_run_going(self.root))
            taken = goalsync.take_main(self.root)
        self.assertTrue(taken.moved, taken.line)
        self.assertEqual(taken.line, "main was fast-forwarded to origin/main.")
        self.assertEqual(self.head(), self.new)

    def test_a_shared_holder_still_leaves_a_clean_update_alone_when_it_is_current(self):
        goalsync.take_main(self.root)
        with runlock.held(self.root, shared=True):
            taken = goalsync.take_main(self.root)
        self.assertFalse(taken.moved)
        self.assertFalse(taken.busy)

    def test_care_root_skips_while_a_run_holds_the_lock_and_goes_on_after(self):
        out = []
        project = SimpleNamespace(id="toy")
        d = deploy_driver.Driver(project, self.tmp.name, 400, out=out.append,
                                 git=lambda root, *a: subprocess.run(
                                     ["git", "-C", root, *a], capture_output=True, text=True, env=GIT_ENV,
                                     timeout=60, check=False))
        with runlock.held(self.root, shared=False):
            self.assertFalse(d.care_root())
        self.assertNotEqual(self.head(), self.new)
        self.assertEqual(out, ["Project toy: the root was not fast forwarded: another umwayi run holds the run lock."])
        self.assertTrue(d.care_root())
        self.assertEqual(self.head(), self.new)


class UnclearAnswerTests(unittest.TestCase):
    """Q-0530: the panel answers an `unclear` wait once when the tester passed every check."""

    def test_may_answer_unclear_once_when_the_tester_passed(self):
        self.assertTrue(panel.may_answer("unclear", None, 0, False, True))
        self.assertFalse(panel.may_answer("unclear", None, 1, False, True), "a second such wait goes to the owner")
        self.assertFalse(panel.may_answer("unclear", None, 0, False, False), "no passed tester, no answer")
        self.assertFalse(panel.may_answer("unclear"), "nothing known goes to the owner")

    def test_the_other_reasons_are_as_before(self):
        self.assertTrue(panel.may_answer("busy"))
        self.assertTrue(panel.may_answer("leftover", None, 0, True))
        self.assertFalse(panel.may_answer("unclear", None, 0, True), "plain opens nothing but leftover")
        self.assertFalse(panel.may_answer("config", None, 0, False, True), "passed checks open nothing but unclear")


class UnclearAnswerStepTests(PanelCase):
    """Q-0530 end to end: the recorded tester verdicts decide, and one answer is given for a task."""

    def vote(self, goal, auto=True, **kw):
        return panelstep.answer(self.root, goal, "T-01", "claude-build", ["claude-build", "muse-code", "opencode"],
                                run=self.judge, when=self.when, out=self.out.append, seed=SEED, shadow_file=self.shadow,
                                auto=auto, **kw)

    def write_tester_events(self, goal, verdicts):
        w = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("started", {"role": "tester", "agent": "kiro-test", "cap_uu": 5, "pid": 42})
        for i, v in enumerate(verdicts, 1):
            w.append("check_result", {"n": i, "verdict": v})

    def test_tester_all_passed_reads_only_the_recorded_verdicts(self):
        goal = self.needs_owner("unclear")
        self.assertFalse(panelstep.tester_all_passed(self.root, goal, "T-01"), "no verdict recorded yet")
        self.write_tester_events(goal, ("pass", "pass"))
        self.assertTrue(panelstep.tester_all_passed(self.root, goal, "T-01"))
        self.assertFalse(panelstep.tester_all_passed(self.root, "G-9999", "T-01"), "what cannot be read is not passed")

    def test_a_fail_or_an_unclear_verdict_is_not_all_passed(self):
        for verdicts in (("pass", "fail"), ("pass", "unclear"), ()):
            goal = self.needs_owner("unclear")
            self.write_tester_events(goal, verdicts)
            self.assertFalse(panelstep.tester_all_passed(self.root, goal, "T-01"), verdicts)

    def test_an_unclear_wait_with_all_checks_passed_is_answered_again_by_the_panel(self):
        self.rows("answer")
        self.allow("panel_answer")
        cause = [("cause", {"word": "check_unclear"})]  # G-0463: a real wait names its cause; an unclear wait with none is closed
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=int(self.clock()), facts=cause)
        self.write_tester_events(goal, ("pass", "pass"))
        self.terminal = False
        self.assertEqual(self.vote(goal), "answered_yes", self.out + self.err)
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=int(self.clock()), facts=cause)
        # G-0441 (owner 2026-12-22): a wait is not the owner's; the panel answers it again, up to 5 times per task and reason
        self.assertIn("answered", self.vote(goal), "a second such wait is answered again, not handed to the owner")
        self.assertEqual(self.task_state(goal)[0], "queued")

    def test_an_unclear_wait_with_a_failed_check_goes_to_the_owner(self):
        self.rows("answer")
        self.allow("panel_answer")
        goal = self.needs_owner("unclear")
        self.write_tester_events(goal, ("pass", "fail"))
        self.terminal = False
        self.assertNotIn("answered", self.vote(goal))
        self.assertEqual(self.task_state(goal)[0], "needs owner")


HEAD = "a" * 40


class JudgeLinesTests(unittest.TestCase):
    """Q-0529: each rejecting judge's own line reaches the fix try, not only the codes."""

    def lines(self, *entries):
        return [{"codes": list(codes), "line": line} for codes, line in entries]

    def test_a_lines_value_holds_one_entry_per_rejecting_judge(self):
        from umwayi import goallog
        good = self.lines((["scope"], "The diff touches files the task never named."),
                           (["tests_missing"], "No test fails without this change."))
        self.assertTrue(goallog.panel_lines(good))
        event = {"pr": 7, "head": HEAD, "codes": ["scope", "tests_missing"], "rejects": 2, "lines": good}
        self.assertTrue(goallog._data_ok(goallog.PANEL_KIND, event))
        for bad in ([], [{"codes": ["scope"], "line": "x"}] * 3,
                    [{"codes": ["ok"], "line": "x"}], [{"codes": ["scope"], "line": ""}],
                    [{"codes": ["scope"], "line": "x" * 201}],
                    [{"codes": ["scope"]}], [{"line": "x"}],
                    [{"codes": ["scope", "scope"], "line": "x"}], "x", None):
            self.assertFalse(goallog.panel_lines(bad), bad)
            if isinstance(bad, list):
                self.assertFalse(goallog._data_ok(goallog.PANEL_KIND,
                                                  {"pr": 7, "head": HEAD, "codes": ["scope"],
                                                   "rejects": 1, "lines": bad}), bad)
        old = {"pr": 7, "head": HEAD, "codes": ["scope"], "rejects": 1}
        self.assertTrue(goallog._data_ok(goallog.PANEL_KIND, old))

    def test_only_rejecting_judges_give_a_line_in_judge_order(self):
        from deploy import panelstep
        from umwayi import panel
        first = panel.Verdict("reject", ("scope",), "The diff touches files the task never named.")
        second = panel.Verdict("reject", ("tests_missing",), "No test fails without this change.")
        self.assertEqual(panelstep.reject_lines(first, second),
                         self.lines((["scope"], "The diff touches files the task never named."),
                                    (["tests_missing"], "No test fails without this change.")))
        ok = panel.Verdict("accept", ("ok",), "Fine.")
        self.assertEqual(panelstep.reject_lines(ok, second), self.lines((["tests_missing"], "No test fails without this change.")))
        self.assertEqual(panelstep.reject_lines(ok, ok), [])
        self.assertEqual(panelstep.reject_lines(None, None), [])

    def test_the_words_and_the_lines_come_from_the_last_reject_and_a_passed_try_takes_them_away(self):
        from umwayi import goalfix, goallog
        said = self.lines((["scope"], "The diff touches files the task never named."))
        reject = {"kind": goallog.PANEL_KIND, "data": {"pr": 7, "head": HEAD, "codes": ["scope"],
                                                       "rejects": 1, "lines": said}}
        passed = {"kind": goalfix.FIX_TRY_KIND, "data": {"try_n": 1, "result": "passed"}}
        other = {"kind": goalfix.FIX_TRY_KIND, "data": {"try_n": 1, "result": "failed"}}
        self.assertEqual(goalfix.panel_lines([]), [])
        self.assertEqual(goalfix.panel_lines([reject]), said)
        self.assertEqual(goalfix.panel_lines([{"kind": goallog.PANEL_KIND,
                                               "data": {"pr": 7, "head": HEAD, "codes": ["scope"], "rejects": 1}}]), [])
        self.assertEqual(goalfix.panel_lines([reject, other]), said)
        self.assertEqual(goalfix.panel_lines([reject, passed]), [])

    def packet_dict(self):
        return {"id": "T-01", "goal": "Fix the failing checks of task T-01 of goal G-0001.", "context": [],
                "checks": ["check one"], "outcome": {}, "size": 30, "model": "m", "effort": "e",
                "files": ["umwayi/piece1.py"], "budget_uu": None}

    def record(self, lines):
        packet = dict(self.packet_dict())
        return {"id": "T-01", "state": "in review", "reason": "checked", "branch": "umwayi/g-0001-t-01",
                "tip": HEAD, "packet": packet}

    def test_the_fix_packet_carries_the_lines_and_the_prompt_carries_each_line(self):
        from umwayi import goalfix, goalrun, goallog
        said = self.lines((["scope"], "The diff touches files the task never named."))
        events = [{"kind": goallog.PANEL_KIND, "data": {"pr": 7, "head": HEAD, "codes": ["scope"],
                                                        "rejects": 1, "lines": said}}]
        fix = goalfix.fix_packet("G-0001", self.record(said), events)["fix"]
        self.assertEqual(fix.get("panel"), ["scope"])
        self.assertEqual(fix.get("panel_lines"), said)
        packet = goalfix.gp.packet_from_dict(self.packet_dict())
        prompt = goalrun.fix_builder_prompt(packet, fix, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-14",
                                            "n" * 16)
        self.assertIn(goalfix.PANEL_SENTENCES["scope"], prompt)
        self.assertIn("Judge (scope): The diff touches files the task never named.", prompt)
        other = goalfix.fix_packet("G-0001", self.record(said),
                                   [{"kind": goallog.PANEL_KIND,
                                     "data": {"pr": 7, "head": HEAD, "codes": ["scope"], "rejects": 1}}])["fix"]
        self.assertNotIn("panel_lines", other)


if __name__ == "__main__":
    unittest.main()
