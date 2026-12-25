"""G-0684d: rows the final auditor of PR 568 graded PARTIAL or thin. Fakes only: no network, no helper CLI, no subprocess of a model.
(a) RC-07 a judge ask the run lock refused is kept in the slice state and asked again at the judge's next vote, once;
(b) N7-C5, RA-7, RC-19 the lines of `umwayi/gapfeed.py` carry the time like every other line;
(c) the weak pins N7-B4, RB-15, RB-23, RB-26 now assert behaviour;
(d) RB-29 an answer queues the task and one loop pass starts it;
(e) F-6 the draft main goal of an absorbed project starts with a task that pins the behaviour of each big file with no test."""
from __future__ import annotations

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

from deploy import absorb, judgelog, judgeprime, judgeslice, shadow
from tests.goal import cmdsupport as cs
from tests.goal.test_loop_retries_failed import T1, fixing
from tests.test_g0681d_judges import NONCE, vote_prompt
from tests.test_g0682c_chat import RECORD
from umwayi import gapfeed, goal as gl, goalfix, goalloop, goalstate as gs, helpersession, panel

GOOD = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "x"}}'
STAMP = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ "


class LockRefusalReaskTests(unittest.TestCase):  # RC-07
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = self._d.name
        self.addCleanup(self._d.cleanup)
        self.said = []
        self.locked = [True]  # the fake lock refuses the first ask only
        self.asked = []

    def inner(self, root, agent, prompt, *a, **k):
        self.asked.append(agent)
        return "" if self.locked[0] else GOOD

    def outcome(self):
        return {"why": "ran", "exit": 3, "klass": "lock_busy"} if self.locked[0] else {"why": "ran", "exit": 0, "klass": None}

    def vote(self, agent="u-codex"):
        with mock.patch.object(shadow, "last_outcome", self.outcome):
            judgelog.JudgeLog(self.said.append, inner=self.inner).run(self.root, agent, vote_prompt())

    def test_a_refused_ask_is_kept_and_asked_again_once_at_the_next_vote(self):
        self.vote()
        self.assertEqual(judgeslice._read(self.root)["refused"], ["u-codex"])  # kept in the slice state, not only counted
        self.assertTrue(any("queued for the next vote" in x for x in self.said), self.said)
        self.assertFalse(any("asked again" in x for x in self.said), self.said)
        self.locked[0] = False
        self.said.clear()
        self.vote()  # the next vote of the same judge in the same slice
        self.assertEqual([x for x in self.said if "asked again" in x], [judgelog.LINE_LOCK_REASKED % "u-codex"])
        self.assertEqual(judgeslice._read(self.root)["refused"], [])
        self.said.clear()
        self.vote()  # a third vote: no second re-ask
        self.assertFalse(any("asked again" in x for x in self.said), self.said)
        self.assertEqual(judgelog.unasked_lines(self.root), [])

    def test_with_no_next_vote_the_slice_end_says_it_was_not_re_asked_once(self):
        self.vote()
        self.assertEqual(judgelog.unasked_lines(self.root), [judgelog.LINE_LOCK_NOT_REASKED % "u-codex"])
        self.assertEqual(judgelog.unasked_lines(self.root), [])  # said once

    def test_another_judge_is_not_asked_again_for_it_and_a_new_slice_forgets_it(self):
        self.vote()
        self.locked[0] = False
        self.vote("u-other")
        self.assertFalse(any("asked again" in x for x in self.said), self.said)
        judgeslice.begin(self.root, "2026-12-26T10:00:00Z")
        self.assertEqual(judgelog.unasked_lines(self.root), [])


class GapLinesAreStampedTests(unittest.TestCase):  # N7-C5, RA-7, RC-19
    def said(self, fn):
        buf = io.StringIO()
        with redirect_stdout(buf):
            fn()
        return buf.getvalue().splitlines()

    def test_a_gap_line_has_the_time_in_front(self):
        got = self.said(lambda: gapfeed.say("Gap queued: Q-1 for goal G-1 task T-01 (reason leftover)"))
        self.assertEqual(len(got), 1)
        self.assertRegex(got[0], STAMP + r"Gap queued: Q-1 ")

    def test_a_row_line_through_say_row_is_stamped(self):
        got = self.said(lambda: gapfeed.say_row("/nowhere", "Q-2", "G-1", "T-01", "leftover"))
        self.assertRegex(got[0], STAMP + r"Gap queued: Q-2 ")

    def test_a_line_that_has_a_time_keeps_it_and_the_format_is_the_shadow_one(self):
        self.assertEqual(gapfeed.stamped("2026-12-26T01:02:03Z x"), "2026-12-26T01:02:03Z x")
        self.assertEqual(gapfeed.stamped("x", now=0), "1970-01-01T00:00:00Z x")
        buf = io.StringIO()
        with redirect_stdout(buf):
            shadow._stamped_print("y")
        self.assertRegex(buf.getvalue(), STAMP + "y")  # the same shape as the shadow lines


class BehaviourPinTests(unittest.TestCase):
    def test_n7_b4_a_plan_that_did_not_start_says_the_next_pass_tries_again_in_shadow_mode(self):
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            line = gl.plan_not_started_line(SimpleNamespace(), "G-1", "worktree_cap")
        self.assertIn("did not start (worktree_cap)", line)
        self.assertIn("the next plan pass tries again", line)
        self.assertNotIn("Ask me first", line)
        with mock.patch.object(gl, "_shadow_run", return_value=False):
            line = gl.plan_not_started_line(SimpleNamespace(), "G-1", "worktree_cap")
        self.assertTrue(line.startswith(gl.rules.ASK), line)
        self.assertNotIn("tries again", line)

    def test_rb_15_a_primer_that_did_no_work_says_nothing_and_one_that_ran_says_so(self):
        with tempfile.TemporaryDirectory() as root:
            turns, out = [], []

            def turn(text):
                turns.append(text)
                helpersession._write_record(root, "copilot-a", {"agent": "copilot-a", "platform": "copilot", "project": "p", "generation": 0,
                                                                "started": "2026-12-22", "count": 1})
                return 0

            def go():
                return judgeprime.before_vote(root, "copilot-a", "copilot-a", vote_prompt(), turn, ("copilot",), out=out.append)

            with mock.patch.object(judgeprime, "_session", lambda r, h: ("copilot", "copilot-a")):
                go()
                self.assertEqual((len(turns), len(out)), (1, 1))  # a new session: the primer ran and said so
                go()
                self.assertEqual((len(turns), len(out)), (1, 1))  # primed today: no turn and no line
                rec = helpersession.read_record(root, "copilot-a")
                helpersession._write_record(root, "copilot-a", dict(rec, **{helpersession.PRIMED_KEY: "2026-12-01"}))
                go()
                self.assertEqual(len(turns), 2)
                self.assertEqual(out[-1], judgeprime.LINE_NEW_DAY % "copilot-a")  # a resumed session on a new day: one line, the primer ran

    def test_rb_26_one_wait_has_one_state_and_a_new_word_replaces_it(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(gapfeed.take(root, "G-M0001", "T-01", "failed_x", gapfeed.FULL), 1)
            first = gapfeed.waits(root)["G-M0001 T-01 failed_x"]["since"]
            self.assertEqual(gapfeed.take(root, "G-M0001", "T-01", "failed_x", gapfeed.FULL), 2)  # another pass: the same record, one more pass
            got = gapfeed.waits(root)
            self.assertEqual(list(got), ["G-M0001 T-01 failed_x"])
            self.assertEqual((got["G-M0001 T-01 failed_x"]["passes"], got["G-M0001 T-01 failed_x"]["since"]), (2, first))
            gapfeed.take(root, "G-M0001", "T-01", "failed_x", gapfeed.CLOSED)  # another state of the same goal: it replaces, it does not add
            got = gapfeed.waits(root)
            self.assertEqual((list(got), got["G-M0001 T-01 failed_x"]["word"], got["G-M0001 T-01 failed_x"]["passes"]),
                             (["G-M0001 T-01 failed_x"], gapfeed.CLOSED, 1))


class FlowLineTests(unittest.TestCase):  # RB-23
    def test_the_failed_goals_say_how_many_have_a_fix_try_ready_and_how_many_used_them(self):
        from deploy import rootstate
        from tests import test_deploy_driver as base

        class T(base.Case):
            def runTest(self):
                pass
        case = T()
        case.setUp()
        self.addCleanup(case.tearDown)
        d = case.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        tasks = {("G-1", "T-01"): "merged", ("G-2", "T-01"): "failed", ("G-3", "T-01"): "failed", ("G-4", "T-01"): "stopped", ("G-5", "T-01"): "queued"}
        state = rootstate.RootState(False, 0, (), tasks, (), {})
        tries = {"G-2": 0, "G-3": goalfix.MAX_TRIES, "G-4": goalfix.MAX_TRIES - 1}
        with mock.patch.object(rootstate, "read", lambda root, day: state), \
                mock.patch.object(gapfeed, "failed_tries", lambda root, goal, task: tries[goal]):
            line = d.flow_counts()
        self.assertIn("1 done, 1 waiting, 3 failed", line)
        self.assertIn("Failed goals: 2 with a fix try ready, 1 with all %d fix tries used." % goalfix.MAX_TRIES, line)


class AnswerThenLoopPassTests(cs.CmdCase):  # RB-29
    def test_a_yes_in_shadow_mode_queues_the_task_and_one_loop_pass_starts_it(self):
        from tests.goal import runsupport as rs
        goal = self.g_approved()
        self.call("run", goal, scripts=[{"steps": rs.builder_steps(goal, T1), "spend": 2}, {"steps": rs.tester_steps(("unclear",)), "spend": 1}])
        self.assertEqual(self.task_state(goal), ("needs owner", "unclear"), self.out + self.err)
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            self.assertEqual(self.call("answer", goal, T1, "yes"), 0, self.err)
        self.assertEqual(self.task_state(goal), ("queued", "answered"), self.out + self.err)
        del self.out[:], self.err[:]
        goalloop.run_loop(self.ctx(fixing(1)), goal, 1, 1, lambda s: None)  # one pass, no command of a person between
        self.assertNotEqual(self.task_state(goal)[0], "queued", self.out + self.err)
        self.assertTrue(any("was answered and its work is on its branch" in x for x in self.out), self.out)  # the pass started it


class AbsorbCharacteriseFirstTests(unittest.TestCase):  # F-6
    def test_the_refactor_module_starts_with_a_pin_task_for_each_big_file_with_no_test(self):
        text = absorb.draft_text("/nowhere", RECORD, "2026-12-26")
        task = absorb.PIN_TASK % "src/big.py"
        self.assertEqual(task, "Pin the current behaviour of src/big.py with tests before any change")
        lines = text.splitlines()
        module = lines[lines.index("## Refactor"):lines.index("## Current module")]
        bullets = [x for x in module if x.startswith("- ")]
        self.assertEqual(bullets[0], "- task: " + task)  # the first task of the module
        self.assertNotIn("src/mid.py", " ".join(x for x in bullets if x.startswith("- task:")))  # it has tests
        self.assertNotIn("src/small.py", " ".join(x for x in bullets if x.startswith("- task:")))  # not big

    def test_at_most_five_pin_tasks_and_none_when_no_big_file_lacks_a_test(self):
        files = [{"path": f"src/f{i}.py", "lang": "py", "lines": 900 - i, "tests_total": 0} for i in range(7)]
        text = absorb.draft_text("/nowhere", {"areas": [{"area": "core", "files": files}]}, "2026-12-26")
        pins = [x for x in text.splitlines() if x.startswith("- task: Pin the current behaviour of ")]
        self.assertEqual(len(pins), absorb.PIN_MAX)
        self.assertTrue(pins[0].startswith("- task: Pin the current behaviour of src/f0.py"))  # the biggest first
        tested = [{"path": "src/a.py", "lang": "py", "lines": 900, "tests_total": 2}]
        text = absorb.draft_text("/nowhere", {"areas": [{"area": "core", "files": tested}]}, "2026-12-26")
        self.assertNotIn("- task:", text)
        self.assertTrue(re.search(r"^## Refactor$", text, re.M))


if __name__ == "__main__":
    unittest.main()
