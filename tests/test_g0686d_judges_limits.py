"""G-0686d (Modal run e2e34): judges, limits and agent bookkeeping. Fakes only: no network, no helper CLI, no subprocess.
R1-22 a reset text of 135 h is read, not one hour; R1-23 a limit of one agent holds its siblings of one login and model out;
R2-14 an end record that met the logbook lock is retried and benches nobody; R3-11 and R1-24 a verdict given 0 research items is refused,
a rule answer says it is one; R3-12 a third ask on one input is skipped and a reject says whether a reason was given; R3-09 seats are counted
per agent; R1-08 and R1-09 who switched a helper off and `assumed`; R2-15 the guide pool is counted; R2-16 the data rule reason; R2-17 a recheck
of a full wait is skipped; R2-31 a swap goes to a non Bedrock agent first; R3-17 one count per helper window."""
from __future__ import annotations

import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import autocount, driver, judgelog, judgelimit, panelstep, shadow
from umwayi import agentresults, agents, goalrun, handover, headroom, limitwindows, panel, rolerotation, roleseats, verdictwhy

NONCE = "0123456789abcdef"
LIMIT_TEXT = ("Budget: run x settled, declared 10 UU.\nAgent u-agy: usage limit reached | error: Individual quota reached. "
              "Please upgrade your subscription to increase your limits. Resets in 135h42m22s.\n(exit 2)")
LOCK_TEXT = ("Agent u-opencode exited with code 0, but the end could not be logged (exit 2).\nThe logbook could not be written (logbook: another "
             "umwayi command (PID 1329) holds the logbook lock (.umwayi/logbook.lock) and is writing the logbook.\n"
             "Budget: run x reserved 600 UU, declared 100 UU.")


def vote_prompt():
    return f"You are a judge. Subject: the plan of goal G-M0001.\nEnd with: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"


def row(name, platform="agy", model=None, provider=None):
    return SimpleNamespace(name=name, platform=platform, provider=provider, model=model, models=(), aliases=())


class ResetTextTests(unittest.TestCase):
    def test_the_refusal_for_a_limit_names_the_return_time_and_the_cut(self):
        got = verdictwhy.refusal(LIMIT_TEXT)
        self.assertEqual(got["words"], "limit")
        self.assertGreater(got["until"] - time.time(), 20 * 3600)  # the old code gave None: one hour
        self.assertEqual(got["cut_h"], 135)

    def test_cut_hours_is_zero_for_a_short_wait(self):
        self.assertEqual(limitwindows.cut_hours("Resets in 4h42m", time.time()), 0)

    def test_a_refused_judge_is_out_until_the_named_time_and_a_line_says_the_cut(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            until = int(time.time()) + 86400
            outcome = {"why": "ran", "exit": 2, "klass": "refused", "limit": True, "words": "limit", "until": until, "cut_h": 135}
            jl = judgelog.JudgeLog(said.append, inner=lambda r, a, p, *x, **k: "")
            with mock.patch.object(shadow, "last_outcome", lambda: outcome):
                jl.run(d, "u-agy", vote_prompt())
            back = roleseats.back_at(d, "u-agy")
        self.assertTrue(back and back - time.time() > 20 * 3600, back)  # not one hour
        self.assertTrue(any("names a reset in 135 h" in x for x in said), said)


class SharedLimitTests(unittest.TestCase):
    def test_a_limit_of_one_agent_holds_its_siblings_of_one_login_and_model_out(self):
        rows = [row("u-agy", model="m1"), row("u-agy-build", model="m1"), row("u-other", model="m2"), row("u-x", platform="codex", model="m1")]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(agents, "load", return_value=rows):
            t = int(time.time())
            roleseats.mark_out_shared(d, "u-agy-build", until=t + 7200, now=t)
            gone = roleseats.out_today(d, now=t + 1)
        self.assertEqual(gone, {"u-agy-build", "u-agy"})  # the old mark_out kept only the one name

    def test_a_judge_limit_marks_the_builder_name_too_and_a_slow_start_does_not(self):
        rows = [row("u-agy", model="m1"), row("u-agy-build", model="m1")]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(agents, "load", return_value=rows):
            t = time.time()
            judgelimit.mark(d, "u-agy", until=int(t) + 7200, now=t, share=True)
            self.assertIn("u-agy-build", roleseats.out_today(d, now=t + 1))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(agents, "load", return_value=rows):
            judgelimit.mark(d, "u-agy", until=int(t) + 7200, now=t)
            self.assertNotIn("u-agy-build", roleseats.out_today(d, now=t + 1))


class LogbookBusyTests(unittest.TestCase):
    def test_the_lock_is_its_own_cause_not_a_limit(self):
        self.assertEqual(verdictwhy.refusal(LOCK_TEXT)["words"], "logbook_busy")  # the Budget lines made it `limit` before

    def test_the_end_record_is_written_again_after_a_short_wait(self):
        busy = "logbook: another umwayi command (PID 1) holds the logbook lock"
        results = [busy, busy, None]
        fake = SimpleNamespace(log=lambda *a: results.pop(0), END_LOG_TRIES=3, END_LOG_WAIT_S=(0.0, 0.0))
        with mock.patch("umwayi.agents.time.sleep"):
            self.assertIsNone(agents._Run.log_end(fake, "a", "b", "c"))
        self.assertEqual(results, [])

    def test_another_reason_is_not_retried(self):
        calls = []
        fake = SimpleNamespace(log=lambda *a: calls.append(1) or "disk full", END_LOG_TRIES=3, END_LOG_WAIT_S=(0.0, 0.0))
        self.assertEqual(agents._Run.log_end(fake, "a", "b", "c"), "disk full")
        self.assertEqual(len(calls), 1)

    def test_a_judge_that_met_the_lock_is_benched_by_nobody(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            outcome = {"why": "ran", "exit": 2, "klass": "refused", "limit": False, "words": "logbook_busy"}
            jl = judgelog.JudgeLog(said.append, inner=lambda r, a, p, *x, **k: "")
            with mock.patch.object(shadow, "last_outcome", lambda: outcome):
                jl.run(d, "u-opencode", vote_prompt())
            self.assertNotIn("u-opencode", jl.hard)
            self.assertFalse(jl.bad.get("u-opencode"))
            self.assertEqual(roleseats.not_ready(d), {})
        self.assertTrue(any("logbook_busy" in x for x in said), said)
        self.assertFalse(any("refused by agent run" in x for x in said), said)


class ResearchTests(unittest.TestCase):
    def vote(self, d, events, reply_word="accept"):
        def run(r, agent, prompt):
            n = re.search(r"Nonce: ([0-9a-f]+)", prompt).group(1)
            return f'{panel.TAG} {n} {{"verdict": "{reply_word}", "codes": ["ok"], "line": "x"}}'
        roles = panel.Roles("x", ("a", "b"))
        with mock.patch("umwayi.datarule.reads_user_text", lambda r, a: True), mock.patch.dict("os.environ", {"UMWAYI_RESEARCH": "1"}), \
                mock.patch("deploy.researchstep.ensure", lambda *a, **k: events.append("ensure") or False):
            return panelstep._vote_text(d, "queue decision Q-9", "Accept?", roles, run, nonce=lambda: NONCE, data="a new plan",
                                        out=lambda line: events.append(line))

    def test_a_verdict_given_zero_research_items_counts_as_none(self):
        events = []
        with tempfile.TemporaryDirectory() as d:
            first, second = self.vote(d, events)[:2]
        self.assertFalse(isinstance(first, panel.Verdict) or isinstance(second, panel.Verdict), (first, second))  # the old code accepted both
        self.assertIn("ensure", events)  # the research step was asked once for the topic
        self.assertTrue(any("counts as none" in str(e) for e in events), events)

    def test_a_reject_given_zero_research_items_is_refused_too(self):
        events = []
        with tempfile.TemporaryDirectory() as d:
            first, second = self.vote(d, events, "reject")[:2]
        self.assertFalse(isinstance(first, panel.Verdict) or isinstance(second, panel.Verdict), (first, second))
        self.assertTrue(any("0 research items" in str(e) for e in events), events)

    def test_a_rule_answer_says_it_is_not_a_panel_vote(self):
        self.assertIn("not a panel vote", autocount.LINE_COUNTED.format(kind="answer", ref="x"))
        for line in (panelstep.LINE_HANDED, panelstep.LINE_RETRY, panelstep.LINE_NO):
            self.assertIn("rule answer, not a panel vote", line)


class RejectTests(unittest.TestCase):
    def test_a_reject_says_whether_a_reason_was_given(self):
        said = []
        reply = f'{panel.TAG} {NONCE} {{"verdict": "reject", "codes": ["unsafe"], "line": "x"}}'
        jl = judgelog.JudgeLog(said.append, inner=lambda r, a, p, *x, **k: reply)
        jl.run("/r", "u-codex", vote_prompt())
        self.assertTrue(any("answered with a verdict (reject, unsafe)" in x and "It gave no reason." in x for x in said), said)

    def test_a_judge_is_not_asked_a_third_time_on_one_input(self):
        asks = []

        def run(r, agent, prompt):
            asks.append(agent)
            n = re.search(r"Nonce: ([0-9a-f]+)", prompt).group(1)
            return f'{panel.TAG} {n} {{"verdict": "reject", "codes": ["unsafe"], "line": "x"}}'
        roles = panel.Roles("x", ("a", "b"))
        from deploy import judgecache
        real = judgecache.get
        with tempfile.TemporaryDirectory() as d, mock.patch("umwayi.datarule.reads_user_text", lambda r, a: True), \
                mock.patch.object(judgecache, "get", lambda root, k: real(root, k) if k.startswith("p:") else None):  # the exact key hit is off: only the count of asks on one input holds
            for _ in range(3):
                panelstep._vote_text(d, "queue decision Q-9", "Accept?", roles, run, nonce=lambda: NONCE, data="same plan", out=lambda l: None)
        self.assertEqual(asks.count("a"), panelstep.MAX_SAME_INPUT_ASKS, asks)


class SeatTests(unittest.TestCase):
    def test_seats_are_counted_per_agent_and_the_idle_words_follow(self):
        with tempfile.TemporaryDirectory() as d:
            roleseats.mark(d, "builder", "opencode", "u-a")
            self.assertEqual(rolerotation.used_agents_today(d, "builder"), {"u-a": 1})
            self.assertEqual(rolerotation.used_agents_today(d, "tester"), {})
            self.assertEqual(rolerotation.used_today(d, "builder"), {"opencode": 1})  # per helper, as before

    def test_the_idle_line_groups_the_names_by_cause(self):
        tab = agentresults.table([], [("a", "x"), ("b", "y"), ("c", "y")])
        tab["why"] = {"a": "off", "b": "not drawn", "c": "not drawn"}
        text = "\n".join(agentresults.render(tab))
        self.assertIn("Did not run: 3 agents. By cause: off 1, not drawn 2.", text)
        self.assertIn("Did not run, not drawn: b, c.", text)

    def test_the_reserve_seat_has_its_own_count(self):
        with tempfile.TemporaryDirectory() as d:
            rolerotation.mark_used(d, "reserve", ["codex"], ["u-codex"])
            self.assertEqual(rolerotation.used_today(d, "reserve"), {"codex": 1})


class WordsTests(unittest.TestCase):
    def test_the_skip_line_says_who_switched_the_cli_off(self):
        rows = [row("u-muse", platform="muse")]
        with mock.patch.object(agents, "load", return_value=rows):
            lines = roleseats.skip_lines("/x", ["u-muse"], now=1, environ={"UMWAYI_CLI_MUSE": "0"}, once=False)
        self.assertIn("UMWAYI_CLI_MUSE=0", lines[0])

    def test_opencode_is_assumed_not_signed_in(self):
        src = (Path(__file__).resolve().parent.parent / "deploy" / "container.py").read_text(encoding="utf-8")
        self.assertIn("assumed signed in (login files present", src)

    def test_the_guide_repeat_also_says_the_pool_counts(self):
        src = (Path(__file__).resolve().parent.parent / "umwayi" / "goalloop.py").read_text(encoding="utf-8")
        self.assertIn('roleseats.pool_line(ctx.root, "guide")', src)
        self.assertEqual(roleseats.LINE_POOL % ("guide", 1, 31, "no_role 12"), "Draw: guide seat: 1 of 31 agents can be drawn (no_role 12).")

    def test_the_data_rule_reason_is_said_once(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            line = shadow.LINE_CONTEXT.format(agent="u-vibe", c="yes", m="yes", g="withheld")
            shadow.say_withheld_why(d, line, said.append)
            shadow.say_withheld_why(d, line, said.append)
            shadow.say_withheld_why(d, shadow.LINE_CONTEXT.format(agent="u-guide", c="yes", m="yes", g="yes"), said.append)
        self.assertEqual(said, [shadow.LINE_WITHHELD_WHY])

    def test_the_handover_line_for_zero_bytes_says_it_is_no_lost_work(self):
        self.assertIn("no lost work", handover.LINE_DIFF_NONE)


class FullWaitTests(unittest.TestCase):
    def fake(self):
        out = []
        return SimpleNamespace(root="/x", _answer_skips=[], out=out.append, __dict__={}), out

    def test_a_recheck_of_a_wait_with_every_slot_held_is_skipped_once_and_said(self):
        from umwayi import gapfeed
        fake = SimpleNamespace(root="/x", _answer_skips=[], out=[].append)
        said = []
        fake.out = said.append
        with mock.patch.object(gapfeed, "cannot_move", return_value="gap_slots_full"), mock.patch.object(gapfeed, "open_count", return_value=5), \
                mock.patch.object(gapfeed, "holders", return_value="Q-1"):
            self.assertTrue(driver.Driver.skip_full_wait(fake, "G-1", "T-01"))
            self.assertTrue(driver.Driver.skip_full_wait(fake, "G-1", "T-01"))
        self.assertEqual(len(said), 1)
        self.assertEqual(fake._answer_skips, ["G-1 T-01 gap_slots_full"] * 2)
        with mock.patch.object(gapfeed, "cannot_move", return_value=None):
            self.assertFalse(driver.Driver.skip_full_wait(fake, "G-1", "T-02"))


class WindowCountTests(unittest.TestCase):
    def test_the_kept_line_uses_the_count_of_the_window_now(self):
        with tempfile.TemporaryDirectory() as d:
            t = time.time()
            for _ in range(15):
                headroom.note_run(d, "claude-code", t)
            data = headroom._read(d)
            data["kept"]["claude-code"] = [11, int(t)]  # the count written at the draw, stale now
            headroom._write(d, data, t)
            self.assertEqual(headroom.kept_lines(d, 0), [headroom.LINE_KEPT % ("claude-code", 15)])


class SwapTests(unittest.TestCase):
    def test_a_swap_goes_to_an_agent_that_is_not_on_bedrock_first(self):
        src = (Path(__file__).resolve().parent.parent / "umwayi" / "goalrun.py").read_text(encoding="utf-8")
        self.assertIn("ordered = [n for n in ordered if n not in spend] + [n for n in ordered if n in spend]", src)


if __name__ == "__main__":
    unittest.main()
