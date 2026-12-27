"""G-0453: a judge that gives no answer twice in a row is out for the slice, a failing helper costs two asks and not three, and the vote
steps of the driver have a time budget with the rechecks last. All with fakes: no Modal run, no network, no helper CLI."""
import dataclasses
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelimit, judgelog, judgeslice, panelstep, shadow
from tests.test_deploy_driver import Case, PROJECT
from tests.test_g0415_judge_why import Fake, N, line, prompt, GOOD
from deploy import rootstate
from umwayi import goalstate as gs, needsyou, panel


class Other(Fake):
    """A run of exit 2 and the class `other`, as the e2e slice showed for u-opencode and u-droid."""
    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        shadow._note(self.why, self.code, self.limit, klass="other")
        return self.answers.pop(0)


class BreakerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.lines = []
        self.ticks = iter(range(100, 900))

    def log(self, fake, **kw):
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: float(next(self.ticks)), **kw)

    def bad(self):  # exit 2 of the class `other`, no text
        return Other(["", "", "", ""], code=2)

    def test_two_runs_in_a_row_with_no_verdict_and_a_bad_exit_put_the_judge_out_once(self):
        judgeslice.begin(self.root, "s1")
        for _ in range(2):
            self.log(self.bad()).run(self.root, "u-droid", prompt())
        self.assertEqual(judgeslice.out_slice(self.root), {"u-droid"})
        said = [x for x in self.lines if x == judgeslice.LINE % "u-droid"]
        self.assertEqual(said, ["Panel: judge u-droid gave no answer twice in a row, it is out for this slice."])
        again = self.bad()
        out = self.log(again).run(self.root, "u-droid", prompt())
        self.assertEqual((out, again.prompts), ("", []), "an out judge is not asked")
        self.assertEqual(len([x for x in self.lines if "gave no answer twice" in x]), 1)

    def test_one_bad_run_is_not_enough_and_an_answer_resets_the_count(self):
        judgeslice.begin(self.root, "s1")
        self.log(self.bad()).run(self.root, "u-opencode", prompt())
        self.log(Fake([line(GOOD)])).run(self.root, "u-opencode", prompt())
        self.log(self.bad()).run(self.root, "u-opencode", prompt())
        self.assertEqual(judgeslice.out_slice(self.root), set())
        self.log(self.bad()).run(self.root, "u-opencode", prompt())
        self.assertEqual(judgeslice.out_slice(self.root), {"u-opencode"})

    def test_a_new_slice_stamp_starts_again_and_the_same_stamp_does_not(self):
        judgeslice.begin(self.root, "s1")
        for _ in range(2):
            self.log(self.bad()).run(self.root, "u-droid", prompt())
        self.assertFalse(judgeslice.begin(self.root, "s1"))
        self.assertEqual(judgeslice.out_slice(self.root), {"u-droid"})
        self.assertTrue(judgeslice.begin(self.root, "s2"))
        self.assertEqual(judgeslice.out_slice(self.root), set())
        data = json.loads((Path(self.root) / judgeslice.FILE).read_text())
        self.assertEqual(data, {"count": {}, "out": [], "slice": "s2"})

    def test_the_draw_leaves_the_judge_out_and_the_reserve_never_is_it(self):
        judgeslice.begin(self.root, "s1")
        judgeslice.fail(self.root, "u-droid")
        self.assertNotIn("u-droid", shadow._limit_names(self.root))
        self.assertTrue(judgeslice.fail(self.root, "u-droid"))
        self.assertIn("u-droid", shadow._limit_names(self.root))
        self.assertEqual(judgelimit.out_today(self.root), set(), "the day list of usage limits is not touched")

    def test_a_bad_exit_two_costs_two_asks_and_an_empty_exit_zero_reply_still_costs_three(self):
        fake = self.bad()
        self.log(fake).run(self.root, "u-droid", prompt())
        self.assertEqual(len(fake.prompts), 2)
        self.assertNotIn("asking once more for one word", " ".join(self.lines))
        self.lines.clear()
        calm = Fake(["", "", ""], code=0)
        self.log(calm).run(self.root, "u-copilot", prompt())
        self.assertEqual(len(calm.prompts), 3)
        self.assertIn("asking once more for one word", " ".join(self.lines))

    def test_a_silent_vote_of_a_failing_judge_stays_silent_for_the_reserve(self):
        log = self.log(self.bad())
        text = log.run(self.root, "u-droid", prompt())
        self.assertEqual(text, "")
        self.assertIsNone(log.last["u-droid"])


class StepTests(Case):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True), slice_s=1000)
        self.home.mkdir(parents=True, exist_ok=True)
        self.state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "needs owner"}, ("G-0007",), {})
        for p in (mock.patch.object(rootstate, "read", return_value=self.state),
                  mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}),
                  mock.patch.object(gs, "builder_of", return_value="b"),
                  mock.patch.object(self.d, "seated", return_value=True),
                  mock.patch.object(self.d, "_vote_skipped", return_value=None),
                  mock.patch.object(self.d, "clear_task", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)

    def fakes(self, plan_words=("deferred", "owner"), cost=0):
        words = list(plan_words)

        def plan(root, goal, guide, names, **kw):
            self.calls.append(("plan", kw.get("recheck_ok") is not None and kw["recheck_ok"]()))
            self.clock += cost
            return words.pop(0)

        def answer(root, goal, task, builder, names, **kw):
            self.calls.append(("answer", None))
            self.clock += cost
            return "owner"

        def queue(root, author, names, **kw):
            self.calls.append(("queue", kw["time_ok"]()))
            return []
        return (mock.patch.object(panelstep, "plan", plan), mock.patch.object(panelstep, "answer", answer),
                mock.patch.object(panelstep, "queue_decisions", queue))

    def test_needs_you_and_queue_decisions_come_before_the_rechecks_of_a_split_plan(self):
        a, b, c = self.fakes()
        with a, b, c:
            self.d.vote_waiting()
        self.assertEqual([k for k, _ in self.calls], ["answer", "plan", "queue", "plan"])
        self.assertFalse(self.calls[0][1], "the first pass of a vote holds its rechecks back")
        self.assertTrue(self.calls[3][1], "the late pass may recheck while the vote time lasts")

    def test_the_vote_time_is_sixty_percent_of_the_slice_and_the_line_is_said_once(self):
        a, b, c = self.fakes(cost=700)  # 600 s are allowed: the first vote uses it all
        with a, b, c:
            self.d.vote_waiting()
        self.assertEqual([k for k, _ in self.calls], ["answer", "queue"], "G-0476: the answer used the time; G-0455: the queue step still takes its first three rows")
        used = [x for x in self.out if x.startswith("Panel: vote time used up for this slice")]
        self.assertEqual(used, ["Panel: vote time used up for this slice (700 s), the rest waits for the next slice."])

    def test_a_new_slice_gives_the_vote_time_again(self):
        a, b, c = self.fakes(cost=700)
        with a, b, c:
            self.d.vote_waiting()
            self.assertFalse(self.d.vote_time_ok())
            self.d.reset_vote_clock()
            self.assertTrue(self.d.vote_time_ok())

    def test_a_stopped_recheck_counts_nothing_and_resumes_from_the_kept_count(self):
        first, second = panel.Verdict("accept", ("ok",), "fine"), panel.Verdict("reject", ("scope",), "no")
        roles = panel.Roles("b", ("j1", "j2"))
        asked = []

        def ask(r, note=""):
            asked.append(r)
            return first, second, 1
        with mock.patch.object(needsyou, "enabled", return_value=True), \
                mock.patch.object(needsyou, "plan_recheck_bump", return_value=3) as bump:
            held = panelstep._split_rechecks("/r", "G-1", None, "b", ["a"], roles, first, second, 1, "owner", lambda t: None, ask, {}, True,
                                             lambda: False)
            self.assertEqual(held[4], panelstep.DEFERRED)
            bump.assert_not_called()
            self.assertEqual(asked, [])
            seen = []
            go = iter([True, False])
            with mock.patch.object(panel, "decide_plan", return_value="owner"), \
                    mock.patch.object(panelstep, "_revote", lambda *a, **k: (a[3], first, second, 1)):
                got = panelstep._split_rechecks("/r", "G-1", None, "b", ["a"], roles, first, second, 1, "owner", seen.append, ask, {}, True,
                                                lambda: next(go))
            self.assertEqual(got[4], panelstep.DEFERRED)
            bump.assert_called_once()
            self.assertIn("recheck 3 of 2", seen[0])

    def test_queue_decisions_stop_when_the_vote_time_is_used_up(self):
        rows = [mock.Mock(id=f"Q-{i}", title="t", recommendation="r") for i in range(20)]
        taken = []
        ok = iter([False] * 9)
        with mock.patch.object(panelstep.queuedecide, "enabled", return_value=True), \
                mock.patch.object(panelstep.queuedecide, "owner_lines", return_value=[]), \
                mock.patch.object(panelstep.queuedecide, "candidates", return_value=rows), \
                mock.patch.object(panelstep.shadow, "judges_for", side_effect=lambda *a, **k: taken.append(1) or (_ for _ in ()).throw(panel.PanelError("x"))), \
                mock.patch.object(panelstep.queuedecide, "LINE_OWNER", "%s %s"):
            panelstep.queue_decisions("/r", "b", ["a"], auto=True, allowed=lambda r: True, time_ok=lambda: next(ok), out=lambda t: None)
        self.assertEqual(len(taken), 3, "G-0455: at least three rows when the share is gone")

    def test_the_slice_stamp_is_set_at_the_start_of_a_run_step(self):
        self.d.now = lambda: 0
        self.d.start_judge_slice()
        data = json.loads((self.d.root / judgeslice.FILE).read_text())
        self.assertEqual(data["slice"], "1970-01-01T00:00:00Z")


class DeadlineTests(StepTests):
    """G-0453b: the vote steps stop at the slice's own deadline and a judge turn in flight is capped by it."""

    def test_no_new_vote_ask_after_the_slice_deadline_and_the_line_is_said_once(self):
        a, b, c = self.fakes()
        self.d._slice_deadline = self.clock + 50
        self.clock += 60  # the loops used the whole slice
        with a, b, c:
            self.d.vote_waiting()
        self.assertEqual(self.calls, [])
        self.assertEqual(len([x for x in self.out if x.startswith("Panel: vote time used up")]), 1)

    def test_a_vote_that_starts_before_the_deadline_is_the_last_one(self):
        a, b, c = self.fakes(cost=40)
        self.d._slice_deadline = self.clock + 30
        with a, b, c:
            self.d.vote_waiting()
        self.assertEqual([k for k, _ in self.calls], ["answer"])  # G-0476: the answer comes first, it was the vote that started before the deadline

    def test_the_next_slice_resumes(self):
        a, b, c = self.fakes()
        self.d._slice_deadline = self.clock - 1
        self.assertFalse(self.d.vote_time_ok())
        self.d._slice_deadline = self.clock + 500  # `slice` sets a new deadline and resets the vote clock
        self.d.reset_vote_clock()
        with a, b, c:
            self.d.vote_waiting()
        self.assertEqual([k for k, _ in self.calls], ["answer", "plan", "queue", "plan"])


class AskCapTests(unittest.TestCase):
    def tearDown(self):
        shadow.DEADLINE = None

    def test_the_ask_is_capped_by_the_seconds_left_with_a_floor_of_twenty(self):
        self.assertEqual(shadow.ask_timeout(now=0), shadow.JUDGE_TIMEOUT_S)
        shadow.DEADLINE = 100.0
        self.assertEqual(shadow.ask_timeout(now=40.0), 60)
        self.assertEqual(shadow.ask_timeout(now=95.0), shadow.MIN_ASK_S)
        self.assertEqual(shadow.ask_timeout(now=500.0), shadow.MIN_ASK_S)
        shadow.DEADLINE = 1e9
        self.assertEqual(shadow.ask_timeout(now=0.0), shadow.JUDGE_TIMEOUT_S)

    def test_the_process_of_an_ask_gets_the_capped_timeout(self):
        shadow.DEADLINE = time.monotonic() + 45
        with mock.patch.object(shadow.subprocess, "run") as run:
            shadow._proc("/r", "a", "text")
        self.assertLessEqual(run.call_args.kwargs["timeout"], 45)
        self.assertGreaterEqual(run.call_args.kwargs["timeout"], 40)


class ReserveTests(StepTests):
    """G-0453c: the goal loops stop at 70 percent of the slice and the panel steps have the reserved end, each step its own share."""

    def test_a_big_slice_gives_the_loops_70_percent_and_keeps_the_slice_deadline(self):
        d = self.driver(PROJECT, slice_s=1800)
        got = []
        with mock.patch.object(d, "once", lambda deadline, drain_at, restarts=0: got.append((deadline, drain_at)) or (0, None, 0)):
            d.slice()
        self.assertEqual(got[0][0], 1260)  # the loops end at 1260 s
        self.assertEqual((d._reserve_start, d._reserve_s, d._slice_deadline), (1260, 540, 1800))

    def test_a_small_slice_keeps_the_old_rule(self):
        d = self.driver(PROJECT, slice_s=400)
        got = []
        with mock.patch.object(d, "once", lambda deadline, drain_at, restarts=0: got.append(deadline) or (0, None, 0)):
            d.slice()
        self.assertEqual((got, d._reserve_s), ([400], 0))

    def test_an_endless_plan_vote_loop_cannot_starve_the_answers_and_the_queue_step(self):
        plans = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "needs owner"}, ("G-0009", "G-0008", "G-0007"), {})
        self.clock = 1260
        self.d._reserve_start, self.d._reserve_s, self.d._slice_deadline = 1260, 540, 1800
        self.d.environ["UMWAYI_VOTE_PARALLEL"] = "1"  # G-0713b: plan votes run two at a time; this clock is one shared counter, so the votes run in turn here
        calls = []

        def plan(root, goal, guide, names, **kw):
            calls.append("plan")
            self.clock += 200  # each plan vote is slow and splits: it never ends well
            return "deferred"

        def answer(root, goal, task, builder, names, **kw):
            calls.append("answer")
            return "owner"

        def queue(root, author, names, **kw):
            calls.append("queue")
            return []
        with mock.patch.object(rootstate, "read", return_value=plans), mock.patch.object(panelstep, "plan", plan), \
                mock.patch.object(panelstep, "answer", answer), mock.patch.object(panelstep, "queue_decisions", queue):
            self.d.vote_waiting(phase="first")
            self.assertEqual(calls, ["answer", "plan", "plan", "queue"], "G-0476: the answers first; each plan vote is slow, the plans use their share, the queue step ran")
            self.d.vote_waiting(phase="late")
        self.assertLessEqual(self.clock, 1800 + 200, "the slice ends at 1800 s plus at most one helper turn")
        self.assertEqual(calls[4:], ["plan"], "the rechecks came last and stopped at the slice end")

    def test_the_first_phase_keeps_the_rechecks_and_the_late_phase_takes_them(self):
        a, b, c = self.fakes()
        self.d._reserve_start, self.d._reserve_s, self.d._slice_deadline = self.clock, 540, self.clock + 540
        with a, b, c:
            self.d.vote_waiting(phase="first")
            self.assertEqual([k for k, _ in self.calls], ["answer", "plan", "queue"])
            self.d.vote_waiting(phase="late")
        self.assertEqual([k for k, _ in self.calls], ["answer", "plan", "queue", "plan"])


DROID_402 = ('402 {"detail":"You\'re out of free usage. Add a payment method to continue.","title":"Payment Required",'
             '"code":"free_droid_core_unavailable"}')


class G0455Tests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.lines = []

    def test_the_real_droid_402_is_a_usage_limit_class(self):
        from umwayi import verdictwhy
        self.assertEqual(verdictwhy.exit_class(DROID_402), "usage_limit")

    def test_one_droid_402_run_with_the_exit_class_other_marks_the_judge_out_for_the_day(self):
        class Droid(Fake):
            def __call__(self, root, agent, p, *a, **kw):
                self.prompts.append(p)
                shadow._note("ran", 2, True, klass="other")  # the class an older run gave the same text
                return ""
        fake = Droid([""])
        log = judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: 1.0)
        log.run(self.root, "u-droid", prompt())
        self.assertIn("u-droid", judgelimit.out_today(self.root))
        self.assertEqual(len(fake.prompts), 1)
        later = judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: 1.0)
        self.assertEqual(later.run(self.root, "u-droid", prompt()), "")
        self.assertEqual(len(fake.prompts), 1, "the next vote does not ask it again today")

    def test_the_queue_batch_is_time_based_between_three_and_twelve_rows(self):
        rows = [mock.Mock(id=f"Q-{i}", title="t", recommendation="r") for i in range(20)]

        def taken(time_ok):
            got = []
            with mock.patch.object(panelstep.queuedecide, "enabled", return_value=True), \
                    mock.patch.object(panelstep.queuedecide, "owner_lines", return_value=[]), \
                    mock.patch.object(panelstep.queuedecide, "candidates", lambda root, limit: rows[:limit]), \
                    mock.patch.object(panelstep.shadow, "judges_for",
                                      side_effect=lambda *a, **k: got.append(1) or (_ for _ in ()).throw(panel.PanelError("x"))), \
                    mock.patch.object(panelstep.queuedecide, "LINE_OWNER", "%s %s"):
                panelstep.queue_decisions("/r", "b", ["a"], auto=True, allowed=lambda r: True, time_ok=time_ok, out=lambda t: None)
            return len(got)
        clock = [0]

        def share():
            return clock[0] < 5
        self.assertEqual(taken(lambda: False), 3, "the share is gone at once: three rows")
        self.assertEqual(taken(lambda: True), 12, "time is left: at most twelve")
        got = []
        with mock.patch.object(panelstep.queuedecide, "enabled", return_value=True), \
                mock.patch.object(panelstep.queuedecide, "owner_lines", return_value=[]), \
                mock.patch.object(panelstep.queuedecide, "candidates", lambda root, limit: rows[:limit]), \
                mock.patch.object(panelstep.shadow, "judges_for",
                                  side_effect=lambda *a, **k: (got.append(1), clock.__setitem__(0, clock[0] + 1), (_ for _ in ()).throw(panel.PanelError("x")))[2]), \
                mock.patch.object(panelstep.queuedecide, "LINE_OWNER", "%s %s"):
            clock[0] = 0
            panelstep.queue_decisions("/r", "b", ["a"], auto=True, allowed=lambda r: True, time_ok=share, out=lambda t: None)
        self.assertEqual(len(got), 5, "rows go on while the share lasts")

    def test_with_no_clock_the_queue_batch_is_the_old_three(self):
        rows = [mock.Mock(id=f"Q-{i}", title="t", recommendation="r") for i in range(20)]
        limits = []
        with mock.patch.object(panelstep.queuedecide, "enabled", return_value=True), \
                mock.patch.object(panelstep.queuedecide, "owner_lines", return_value=[]), \
                mock.patch.object(panelstep.queuedecide, "candidates", lambda root, limit: limits.append(limit) or rows[:limit]), \
                mock.patch.object(panelstep.shadow, "judges_for", side_effect=panel.PanelError("x")), \
                mock.patch.object(panelstep.queuedecide, "LINE_OWNER", "%s %s"):
            panelstep.queue_decisions("/r", "b", ["a"], auto=True, allowed=lambda r: True, out=lambda t: None)
        self.assertEqual(limits, [3])

    def vote(self, platform, context):
        seen = []
        with mock.patch.object(panelstep, "_platform_of", lambda r, a: platform), \
                mock.patch.object(shadow, "context_facts", lambda root, agent, cache: (context, "fixed line")):
            panelstep._vote_text(self.root, "queue decision Q-1", "Accept or reject.", panel.Roles("b", ("j1", "j2")),
                                 lambda r, a, p, *x, **k: seen.append(p) or "", data="row", changed=None, planned=[], out=lambda t: None)
        return seen[0]

    def test_both_ends_carry_the_verdict_line_instruction_and_argv_helpers_get_a_smaller_prompt(self):
        big = "x" * (20 * 1024)
        full, short = self.vote("claude-code", big), self.vote("copilot", big)
        for text in (full, short):
            self.assertTrue(text.startswith("You are a judge"))
            self.assertIn("must end with one verdict line", text.splitlines()[1])
            self.assertIn("Always end with one verdict line, even when unsure.", text.splitlines()[-2])
            self.assertTrue(text.splitlines()[-1].startswith("Nonce: "))
        self.assertGreater(len(full.encode()), 20 * 1024)
        self.assertLess(len(short.encode()), 9 * 1024)
        self.assertIn("(cut: this helper takes a short prompt)", short)
        self.assertNotIn("(cut:", full)


if __name__ == "__main__":
    unittest.main()
