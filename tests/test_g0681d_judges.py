"""G-0681d (Modal run e2e33): unreliable judges. Fakes only, no network, no helper CLI, no subprocess.
(1) the run lock names its exclusive holder and a judge reads the lock of its folder shared, (2) a refused judge ask is started again with a
growing wait, (3) a judge with no usable answer is an abstention (never a reject) and is out for an hour after three votes in a row, (4) the
results table says slow_start for a slow start, (5) the hold, skip and primer lines carry a time and are said once, (6) the guide seat says why
it has few candidates."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgelimit, judgelog, judgeprime, judgeslice, shadow
from umwayi import agentresults, panel, roleseats, runlock

NONCE = "0123456789abcdef"
BUSY = "Another umwayi run (an AI helper, a job or a workflow) holds the run lock (.umwayi/run.lock). Nothing was done."


def vote_prompt():
    return f"You are a judge. Subject: the plan of goal G-M0001.\nEnd with: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"


def proc(code, out="", err=""):
    return subprocess.CompletedProcess(["x"], code, out, err)


@unittest.skipIf(runlock.fcntl is None, "fcntl is not available on this platform")
class LockHolderTests(unittest.TestCase):
    def test_an_exclusive_holder_leaves_a_note_that_a_refused_reader_reads(self):
        with tempfile.TemporaryDirectory() as d:
            with runlock.held(Path(d)):
                with self.assertRaises(runlock.RunLockBusy) as c:
                    with runlock.held(Path(d), shared=True):
                        pass
            self.assertRegex(c.exception.holder, r"^pid \d+")
            self.assertEqual((Path(d) / runlock.LOCK_REL).read_text(), "")  # the note goes with the lock

    def test_a_shared_holder_leaves_no_note_and_a_reader_goes_beside_it(self):
        with tempfile.TemporaryDirectory() as d:
            with runlock.held(Path(d), shared=True):
                with runlock.held(Path(d), shared=True):
                    pass
                with self.assertRaises(runlock.RunLockBusy) as c:
                    with runlock.held(Path(d)):
                        pass
            self.assertEqual(c.exception.holder, "")

    def test_two_judges_of_one_folder_refuse_each_other_unless_both_read_it_shared(self):
        # the fault of e2e33: a judge beside a build took the lock of its own folder exclusive, so a second judge of that folder was refused
        with tempfile.TemporaryDirectory() as d:
            name = runlock.work_lock_name(d)
            with runlock.held(Path(d), name):
                with self.assertRaises(runlock.RunLockBusy):
                    with runlock.held(Path(d), name):
                        pass
            with runlock.held(Path(d), name, shared=True):
                with runlock.held(Path(d), name, shared=True):
                    pass

    def test_the_judge_start_asks_for_the_shared_folder_lock_and_the_read_run(self):
        seen = []
        with mock.patch.object(shadow.subprocess, "run", lambda *a, **k: seen.append(k["env"]) or proc(0, "ok")):
            shadow._proc("/r", "u-codex", "hi")
        self.assertEqual((seen[0]["UMWAYI_WORK_READER"], seen[0]["UMWAYI_READ_RUN"]), ("1", "1"))


class RetryTests(unittest.TestCase):
    def test_a_refusal_is_started_again_with_a_growing_wait_and_names_the_holder(self):
        busy = proc(3, "Reason: " + BUSY + " Held by: pid 41 agent run u-x.\n")
        replies = [busy, busy, proc(0, "ok")]
        waits, said = [], []
        with mock.patch.object(shadow.subprocess, "run", lambda *a, **k: replies.pop(0)), \
                mock.patch.object(shadow.time, "sleep", waits.append), mock.patch("builtins.print", lambda *a, **k: said.append(a[0])):
            p = shadow._proc("/r", "u-codex", "hi")
        self.assertEqual((p.returncode, len(waits)), (0, 2))
        self.assertTrue(5 <= waits[0] <= 10 and 10 <= waits[1] <= 20, waits)
        self.assertEqual(sum("run lock was busy" in x for x in said), 2)
        self.assertTrue(any(x.endswith("Panel judge u-codex: the run lock is held by pid 41 agent run u-x.") for x in said), said)  # timed by SAY

    def test_three_refusals_end_in_a_busy_result_and_no_fourth_start(self):
        calls = []
        with mock.patch.object(shadow.subprocess, "run", lambda *a, **k: calls.append(1) or proc(3, BUSY)), \
                mock.patch.object(shadow.time, "sleep"), mock.patch("builtins.print"):
            p = shadow._proc("/r", "u-codex", "hi")
        self.assertEqual((len(calls), shadow.lock_busy(p)), (shadow.LOCK_TRIES, True))

    def test_the_holder_is_read_from_the_refusal_text(self):
        self.assertEqual(shadow.lock_holder(proc(3, "x Held by: pid 7 agent run u-y.\nmore")), "pid 7 agent run u-y")
        self.assertEqual(shadow.lock_holder(proc(3, BUSY)), "")


class SilentJudgeTests(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = self._d.name
        self.addCleanup(self._d.cleanup)
        self.said = []

    def log(self, reply):
        asks = []

        def inner(root, agent, prompt, *a, **k):
            asks.append(agent)
            return reply

        jl = judgelog.JudgeLog(self.said.append, inner=inner)
        return jl, asks

    def test_a_reply_with_no_verdict_is_an_abstention_and_never_a_reject(self):
        jl, asks = self.log("I looked at the plan and it has many parts.")
        text = jl.run(self.root, "u-codex", vote_prompt())
        self.assertEqual(text, "")  # nothing for the vote to read as a reject
        self.assertIsNone(jl.last["u-codex"])
        self.assertIn("u-codex", jl.silent)
        self.assertLessEqual(len(asks), 2)  # one more ask at most, never a third on the same helper
        self.assertTrue(any("abstention" in x for x in self.said), self.said)
        self.assertFalse(any("counted as reject" in x for x in self.said), self.said)

    def test_the_old_reject_text_is_gone_from_the_fixed_line(self):
        self.assertNotIn("reject", judgelog.LINE_UNCLEAR.replace("not a reject", ""))

    def test_an_empty_reply_is_an_abstention_after_one_more_ask(self):
        jl, asks = self.log("")
        jl.run(self.root, "u-codex", vote_prompt())
        self.assertIsNone(jl.last["u-codex"])
        self.assertIn("u-codex", jl.silent)
        self.assertLessEqual(len(asks), 2)

    def test_a_strict_verdict_is_still_a_verdict(self):
        reply = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'
        jl, _asks = self.log(reply)
        jl.run(self.root, "u-vibe", vote_prompt())
        self.assertEqual(jl.last["u-vibe"].verdict, "accept")
        self.assertNotIn("u-vibe", jl.silent)

    def test_three_votes_in_a_row_with_no_answer_bench_the_judge_for_an_hour(self):
        for _ in range(judgeslice.SILENT_LIMIT):
            jl, _asks = self.log("")
            jl.run(self.root, "u-codex", vote_prompt())
        self.assertIn("u-codex", judgelimit.out_today(self.root))  # the draw leaves it out
        self.assertTrue(any("out for one hour" in x for x in self.said), self.said)
        self.assertEqual(judgeslice._silent_read(self.root), {})  # the count starts again with the bench

    def test_a_real_verdict_between_resets_the_count(self):
        jl, _ = self.log("")
        jl.run(self.root, "u-codex", vote_prompt())
        jl, _ = self.log("")
        jl.run(self.root, "u-codex", vote_prompt())
        reply = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'
        jl, _ = self.log(reply)
        jl.run(self.root, "u-codex", vote_prompt())
        self.assertEqual(judgeslice._silent_read(self.root), {})
        self.assertNotIn("u-codex", judgelimit.out_today(self.root))

    def test_a_slow_start_is_recorded_as_slow_start_never_as_usage_limit(self):
        jl, _ = self.log("")
        got = []
        outcome = {"why": "no_finish", "exit": None, "klass": "slow_start", "limit": False}
        with mock.patch.object(shadow, "last_outcome", lambda: outcome), mock.patch.object(shadow, "slow_refusal", create=True), \
                mock.patch.object(judgelog, "slow_refusal", lambda r, a: None), mock.patch.object(judgelog.JudgeLog, "_mark_limit", lambda *a, **k: True), \
                mock.patch.object(agentresults, "record", lambda root, agent, role, word, secs: got.append(word)):
            jl.run(self.root, "u-agy", vote_prompt())
        self.assertEqual(got, ["slow_start"])


class SaidOnceTests(unittest.TestCase):
    def test_the_hold_line_goes_through_say_with_a_time(self):
        seen = []
        with mock.patch.object(shadow, "SAY", seen.append):
            shadow._say_line(judgeprime.LINE_HOLD % "u-droid")
        self.assertEqual(seen, [judgeprime.LINE_HOLD % "u-droid"])

    def test_the_default_say_puts_the_time_in_front_once(self):
        out = []
        with mock.patch("builtins.print", lambda *a, **k: out.append(a[0])):
            shadow._stamped_print("Panel seat: u-droid not drawn: usage_limit.")
            shadow._stamped_print("2026-12-25T19:38:05Z already stamped")
        self.assertRegex(out[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ Panel seat")
        self.assertEqual(out[1], "2026-12-25T19:38:05Z already stamped")

    def test_the_skip_line_is_said_once_per_slice_and_again_in_the_next(self):
        with tempfile.TemporaryDirectory() as d:
            slice_file = Path(d) / roleseats.SLICE_FILE
            slice_file.parent.mkdir(parents=True)
            slice_file.write_text(json.dumps({"slice": "S1"}))
            with mock.patch.object(roleseats, "not_ready", lambda *a, **k: {}), mock.patch.object(roleseats, "switched_off", lambda *a, **k: {"u-muse", "u-muse2"}):
                first = roleseats.skip_lines(d, ["u-muse", "u-muse2"])
                again = roleseats.skip_lines(d, ["u-muse", "u-muse2"])
                every = roleseats.skip_lines(d, ["u-muse", "u-muse2"], once=False)
                slice_file.write_text(json.dumps({"slice": "S2"}))
                later = roleseats.skip_lines(d, ["u-muse", "u-muse2"])
        self.assertEqual((len(first), again, len(every), len(later)), (1, [], 1, 1))

    def test_with_no_slice_running_every_call_says_its_lines(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(roleseats, "not_ready", lambda *a, **k: {}), \
                mock.patch.object(roleseats, "switched_off", lambda *a, **k: {"u-muse"}):
            self.assertEqual((len(roleseats.skip_lines(d, ["u-muse"])), len(roleseats.skip_lines(d, ["u-muse"]))), (1, 1))

    def test_a_primer_that_did_no_work_says_nothing(self):
        # G-0684d: the behaviour (no turn, no line for a session primed today) is run in tests/test_g0684d_closing.py test_rb_15_*;
        # here only the one meaning of the line that is said when a primer did run
        self.assertIn("first vote of the day", judgeprime.LINE_NEW_DAY)
        self.assertNotIn("not primed today", judgeprime.LINE_NEW_DAY)


class GuidePoolTests(unittest.TestCase):
    def test_the_guide_seat_counts_why_agents_are_left_out(self):
        rows = [SimpleNamespace(name="u-a", platform="claude-code", writes=False, provider=None),
                SimpleNamespace(name="u-b", platform="codex", writes=False, provider=None),
                SimpleNamespace(name="u-c", platform="vibe", writes=False, provider=None),
                SimpleNamespace(name="u-d", platform="claude-code", writes=True, provider=None)]
        with mock.patch("umwayi.agents.load", lambda root: rows), mock.patch.object(roleseats, "out_today", lambda r: {"u-c"}), \
                mock.patch.object(roleseats, "guides_blocked", lambda r: {"u-b"}), mock.patch.object(roleseats, "cooling", lambda r, n=None: set()), \
                mock.patch.object(roleseats.clienable, "agent_is_on", lambda *a, **k: True), mock.patch.object(roleseats.probecount, "not_working", lambda *a: False):
            drawn, total, why = roleseats.pool_counts("/r", "guide")
            line = roleseats.pool_line("/r", "guide")
        self.assertEqual((drawn, total), (1, 4))
        self.assertEqual(why, {"no_role": 1, "out_today": 1, "unproven_today": 1})
        self.assertEqual(line, "Draw: guide seat: 1 of 4 agents can be drawn (no_role 1, out_today 1, unproven_today 1).")

    def test_an_unreadable_agents_file_says_nothing(self):
        with mock.patch("umwayi.agents.load", mock.Mock(side_effect=OSError)):
            self.assertEqual(roleseats.pool_line("/r", "guide"), "")


class CacheBeforeAskTests(unittest.TestCase):
    """The cache is read inside `ask` before the run: a judge that accepted a plan is not run again in round 2, and the line comes first."""

    def vote(self, root, events):
        from deploy import panelstep
        answers = {"a": ["accept", "accept"], "b": ["reject", "accept"]}

        def run(r, agent, prompt):
            events.append(("ask", agent))
            n = re.search(r"Nonce: ([0-9a-f]+)", prompt).group(1)
            word = answers[agent].pop(0)
            codes = '["ok"]' if word == "accept" else '["scope"]'
            return f'{panel.TAG} {n} {{"verdict": "{word}", "codes": {codes}, "line": "x"}}'

        said = lambda line: events.append(("said", line))  # noqa: E731
        roles = panel.Roles("x", ("a", "b"))
        with mock.patch("umwayi.datarule.reads_user_text", lambda r, a: True):
            return panelstep._vote_text(root, "queue decision Q-9", "Accept?", roles, run, nonce=lambda: NONCE, data="same plan", out=said)

    def test_a_judge_that_accepted_is_not_run_again_and_the_line_comes_before_any_second_ask(self):
        events = []
        with tempfile.TemporaryDirectory() as d:
            self.vote(d, events)
        asks = [e[1] for e in events if e[0] == "ask"]
        self.assertEqual(asks.count("a"), 1, asks)  # round 2 is served from the cache
        self.assertEqual(asks.count("b"), 2, asks)  # a reject is asked again, with the other judge's codes
        said = [i for i, e in enumerate(events) if e[0] == "said" and "is not asked again" in e[1]]
        self.assertEqual(len(said), 1, events)
        second_b = [i for i, e in enumerate(events) if e == ("ask", "b")][1]
        self.assertLess(said[0], second_b, "the cached verdict is said before the next ask starts")

    def test_the_context_line_names_the_research_count(self):
        events = []
        # G-0686d (R3-11): a vote with no stored research now collects once and refuses a verdict given 0 items; the collection is faked here
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"UMWAYI_RESEARCH": "1"}), \
                mock.patch("deploy.researchstep.ensure", lambda *a, **k: False):
            self.vote(d, events)
        lines = [e[1] for e in events if e[0] == "said" and e[1].startswith("Panel: judge") and "has context" in e[1]]
        self.assertTrue(lines and all(x.endswith(", research 0 item(s).") for x in lines), lines)

    def test_a_slow_start_is_a_cause_the_table_renders(self):
        runs = [{"a": "u-agy", "r": "judge", "o": "slow_start", "t": 109}]
        text = "\n".join(agentresults.render(agentresults.table(runs, [("u-agy", "antigravity")])))
        self.assertIn("slow_start 1", text)
        self.assertNotIn("unclear", text)


class RowsOfCycleEightTests(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = self._d.name
        self.addCleanup(self._d.cleanup)
        self.said = []

    def log(self, inner):
        return judgelog.JudgeLog(self.said.append, inner=inner)

    def test_the_plan_vote_path_counts_text_with_no_verdict_as_an_abstention(self):  # RC-09
        from deploy import panelstep
        out = []

        def run(r, agent, prompt):
            return "I looked at the plan and have thoughts about tasks."

        first, second, _n = panelstep._vote_text(self.root, "queue decision Q-9", "Accept?", panel.Roles("x", ("a", "b")), run,
                                                 nonce=lambda: NONCE, data="d", out=out.append)
        self.assertEqual((first, second), (None, None))
        self.assertTrue(any("counted as an abstention (unclear)" in x for x in out), out)
        self.assertFalse(any("counted as reject" in x for x in out), out)

    def test_a_lock_refused_ask_is_queued_with_a_line_and_a_count(self):  # RC-07
        outcome = {"why": "ran", "exit": 3, "klass": "lock_busy"}
        jl = self.log(lambda *a, **k: "")
        with mock.patch.object(shadow, "last_outcome", lambda: outcome):
            jl.run(self.root, "u-codex", vote_prompt())
        self.assertTrue(any("queued for the next vote" in x for x in self.said), self.said)
        self.assertEqual(judgeslice.tallies(self.root).get("lock_retry"), 1)
        self.assertTrue(any("Subject: the plan of goal G-M0001" in x for x in self.said if "run lock was busy" in x), self.said)  # N7-C6

    def test_a_judge_that_needed_the_shape_reminder_gets_it_with_its_first_ask_next_time(self):  # N7-C3
        sent = []
        good = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "x"}}'
        replies = ["thoughts about the tasks of this plan", good]
        outcome = {"why": "ran", "exit": 0, "klass": None}

        def inner(root, agent, prompt, *a, **k):
            sent.append(prompt)
            return replies.pop(0)

        with mock.patch.object(shadow, "last_outcome", lambda: outcome):
            self.log(inner).run(self.root, "u-codex", vote_prompt())
        self.assertEqual(judgeslice.shape_of(self.root, "u-codex"), "reminder")
        sent.clear()
        replies[:] = [good]
        self.log(inner).run(self.root, "u-codex", vote_prompt())
        self.assertGreater(len(sent[0]), len(vote_prompt()))  # the reminder is in the first ask

    def test_a_judge_that_timed_out_is_out_for_thirty_minutes(self):  # N7-C4
        def inner(*a, **k):
            raise subprocess.TimeoutExpired("x", 1)

        self.log(inner).run(self.root, "u-codex", vote_prompt())
        self.assertNotIn("u-codex", judgelimit.out_today(self.root))  # the two timeouts rule of G-0481 stays: one is not enough
        self.log(inner).run(self.root, "u-codex", vote_prompt())
        self.assertIn("u-codex", judgeslice.out_slice(self.root))
        self.assertIn("u-codex", judgelimit.out_today(self.root))
        self.assertTrue(any("30 minutes" in x for x in self.said), self.said)

    def test_the_no_verdict_line_names_the_subject(self):  # N7-C6
        self.log(lambda *a, **k: "").run(self.root, "u-codex", vote_prompt())
        self.assertTrue(any("no verdict line" in x and "Subject: the plan of goal G-M0001" in x for x in self.said), self.said)

    def test_a_revet_that_asked_no_judge_says_so(self):  # RB-21
        from deploy import driver
        self.assertIn("no judge was asked again", driver.revet_line("G-M0129", "approved", 0))
        self.assertIn("voted again", driver.revet_line("G-M0129", "approved", 3))
        self.assertIn("voted again", driver.revet_line("G-M0129", "approved", None))

    def test_the_tester_independence_is_a_line_and_never_a_reorder(self):  # RB-25
        helper = {"b": "vibe", "t1": "vibe", "t2": "codex"}.get
        # only a line: the pinned rotation of the testers (tests.test_g0504_role_draw) keeps its order, so independence is told, never forced
        self.assertEqual(roleseats.independent_line("b", "t1", helper), "Draw: tester independent: no (builder helper vibe, tester helper vibe).")
        self.assertIn("independent: yes", roleseats.independent_line("b", "t2", helper))

    def test_the_aged_helper_stays_first_after_the_bedrock_order(self):  # RB-20
        from deploy import panelstep
        helper = {"u-claude": "claude-code", "u-builder": "opencode"}.get
        with mock.patch.object(roleseats, "aged", lambda root, kind, helpers, kept=None: ["claude-code"]):
            self.assertEqual(panelstep._aged_first(self.root, "builder", ["u-builder", "u-claude"], helper), "u-claude")
        with mock.patch.object(roleseats, "aged", lambda *a, **k: []):
            self.assertIsNone(panelstep._aged_first(self.root, "builder", ["u-builder"], helper))


if __name__ == "__main__":
    unittest.main()
