"""G-0716q (e2e 42): the judge gaps of the Modal run e2e42. Fixtures only: no Modal run, no network, no helper CLI.

E42-11 / E42-31 / E42-54: a judge start the rules do not allow files no owner row and is named as a rule gap.
E42-12 / E42-56: the cause word of a refused judge run comes from its real text (session file, interrupt), not from `limit` or `sign_in`."""
import os
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import amendlane, amendvote, autocount, driver, judgecache, judgelog, judgeslice, panelstep, sessionstore, shadow
from tests.test_g0640_panel_waste import Base, verdict_line
from tests.test_g0415_judge_why import Fake, prompt
from tests.agents.test_agents_run import READ, RunCase
from umwayi import agentresults, agents, amend, needsyou, taskqueue, verdictwhy

ASK = ("Ask me first\nRule: (none)\nReason: No rule matches this action.\nAgent u-bedrock-read-gptoss20b was not started.\n"
       "Added queue item Q-M0427 (decision) for the owner. Answering it does not start the agent; add a Yes rule for agent_run to allow it.")
COPILOT = ("Session: u-copilot context and code map given (changed)\nAgent u-copilot exited with code 1 (exit 2).\n"
           "Budget: run 81d2cda78a27992c settled, declared 10 UU (100000 micros), fast failure share 0.1.\n"
           "Error: Session 'x' was found but could not be loaded.\nError: Session file is corrupted or incompatible")
INTERRUPT = ("The recommendation is to add a Yes rule type in rules.yaml to allow calls of this type.\n"
             "umwayi: agent: stopped by an unexpected error (KeyboardInterrupt). Exit 2. Nothing was started.")


class Noted(Fake):
    """A judge run that ends as `shadow._agent_run` notes a refusal from the text of the run."""
    def __init__(self, text, code, answers=("",) * 4):
        super().__init__(list(answers), code=code)
        self.text = text

    def __call__(self, root, agent, p, *a, **kw):
        self.prompts.append(p)
        refusal = verdictwhy.refusal(self.text) if self.code == 2 else verdictwhy.rule_refusal(self.text)
        shadow._note("ran", self.code, False, klass=refusal["klass"] if refusal else verdictwhy.run_class(self.text), refusal=refusal)
        shadow._LAST["tail"] = [x for x in self.text.splitlines() if x]
        return self.answers.pop(0)


class RuleGap(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.lines = []
        judgeslice.begin(self.root, "s1")

    def log(self, fake):
        ticks = iter(range(100, 900))
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=lambda: float(next(ticks)))

    def results(self):
        return (Path(self.root) / agentresults.FILE).read_text()

    def test_a_refused_judge_start_names_the_rule_gap_and_is_out_at_once(self):
        fake = Noted(ASK, 3)
        self.log(fake).run(self.root, "u-bedrock-read-gptoss20b", prompt())
        self.assertIn("rule_refused", self.results())
        self.assertNotIn("exit_nonzero", self.results())
        self.assertTrue(any("silent ask, cause rule_refused" in x for x in self.lines), self.lines)
        self.assertIn("u-bedrock-read-gptoss20b", judgeslice.out_slice(self.root), "asking again meets the same rule gap")
        self.assertFalse(any("twice in a row" in x for x in self.lines), "one run is not twice in a row")
        self.assertTrue(any("is out for this slice after one run (cause rule_refused)" in x for x in self.lines), self.lines)

    def test_the_session_file_error_is_a_session_cause_not_a_usage_limit(self):
        self.log(Noted(COPILOT, 2)).run(self.root, "u-copilot", prompt())
        self.assertIn("session_corrupt", self.results())
        self.assertNotIn("usage_limit", self.results())
        self.assertTrue(any("limit words: no" in x for x in self.lines), self.lines)
        self.assertFalse(any("twice in a row" in x for x in self.lines), self.lines)
        self.assertEqual(judgeslice.cause_of(self.root, "u-copilot"), "session_corrupt")

    def test_an_interrupted_run_is_no_sign_in_and_does_not_bench_the_judge(self):
        self.log(Noted(INTERRUPT, 2)).run(self.root, "u-bedrock-opencode-minimax", prompt())
        self.assertIn("interrupted", self.results())
        self.assertNotIn("sign_in", self.results())
        self.assertEqual(judgeslice.out_slice(self.root), set())
        self.assertTrue(any("was interrupted" in x for x in self.lines), self.lines)


class AgentAsk(RunCase):
    def test_a_judge_ask_files_no_owner_row_and_says_the_allowed_form(self):
        r = self.run_agent("asker", READ, extra={agents.READ_RUN_ENV: "1"})
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("Ask me first", r.stdout)
        self.assertNotIn("Added queue item", r.stdout)
        self.assertIn("No queue item was added", r.stdout)
        self.assertIn("one verdict line", r.stdout)
        self.assertFalse((self.root / taskqueue.QUEUE_NAME).exists(), "no queue file, so no row")
        self.assertEqual(self.calls(), [], "no platform program ran")

    def test_the_same_ask_of_a_builder_still_files_the_owner_row(self):
        r = self.run_agent("asker", READ)
        self.assertIn("Added queue item", r.stdout)

    def test_the_refusal_words_are_read_from_exit_3_too(self):
        self.assertEqual(verdictwhy.rule_refusal(ASK)["words"], "rules")
        self.assertIsNone(verdictwhy.rule_refusal("Ask me first\nReason: the rule says wait"))


class KeptVerdict(Base):
    """E42-13: a judge that is silent in a later round keeps its earlier verdict on the same plan."""
    def run_judge(self, root, agent, prompt):
        if agent in getattr(self, "silent", ()):
            return ""
        return super().run_judge(root, agent, prompt)

    def test_a_judge_cut_in_the_recheck_round_keeps_its_earlier_reject(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        self.vote()
        self.silent = {"a"}
        first, second = self.vote(note="recheck note")[:2]
        self.assertEqual((first.verdict, first.codes), ("reject", ("scope",)), "the earlier reject stands, no reserve takes the seat")
        self.assertTrue(any("its earlier verdict on the same input stands (reject, scope)" in x for x in self.said), self.said)

    def test_a_judge_with_no_earlier_verdict_stays_silent(self):
        self.silent = {"a"}
        first = self.vote()[0]
        self.assertIsNone(first)

    def test_the_reuse_line_does_not_promise_more_than_it_holds(self):
        self.assertIn("other judge's codes or a recheck note", panelstep.LINE_REUSED)


class RecheckStops(Base):
    def test_rechecks_on_replayed_answers_stop_at_the_first_replay_and_print_the_line(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        self.vote()
        bumps, out = iter(range(1, 10)), []
        roles = SimpleNamespace(judges=("a", "b"))
        first, second = self.vote()[:2]
        real = judgecache.get  # the exact key hit is off: the answers come back through the accepted plan key and the cap of asks on one input, which no counted reuse sees (e2e 42)
        with mock.patch.object(judgecache, "get", lambda root, k: real(root, k) if k.startswith("p:") else None), \
                mock.patch.object(needsyou, "enabled", lambda e: True), mock.patch.object(needsyou, "split_bump", lambda r, g, t: next(bumps)), \
                mock.patch("deploy.autocount.allowed", lambda *a, **k: True), mock.patch("deploy.autocount.count_one", lambda *a, **k: None):
            res = panelstep._split_rechecks(self.root, "G-M0114", "T-01", "builder", ["a", "b"], roles, first, second, 1, "owner", out.append,
                                            lambda r, note="": self.vote(note=note)[:3], None, True)
        self.assertTrue(any("gave the same verdicts for the same input" in x for x in out), out)
        rechecks = [x for x in out if " split (reason" in x]
        self.assertEqual(len(rechecks), 2, rechecks)  # a real ask, then a replay of both judges ends it; the old code ran all five
        self.assertEqual(res[4], "owner")


class QueueResearch(Base):
    def setUp(self):
        super().setUp()
        from umwayi import research, taskqueue
        self.research, self.taskqueue = research, taskqueue
        research.append(self.root, "dead letter queue handling in kubernetes", "https://example.org/dlq", "a dead letter queue holds messages that failed", "t", "2026-12-27")

    def test_a_queue_count_says_so_when_no_stored_research_fits_the_row(self):
        row, _ = self.taskqueue.add_once(self.root, "decision", "Start agent u-x (run)?", "Add a Yes rule", "2026-12-27")
        said = autocount.cite(self.root, f"row {row.id} (recheck)", "queue", "2026-12-27")
        self.assertIn("not research backed", said)
        self.assertNotIn("no research needed", said)

    def test_a_queue_count_cites_a_stored_id_that_fits_the_row(self):
        self.research.append(self.root, "start agent rule agent_run", "https://example.org/rules", "a Yes rule allows the agent to start", "t", "2026-12-27")
        row, _ = self.taskqueue.add_once(self.root, "decision", "Start agent u-x (run)?", "Add a Yes rule for agent_run", "2026-12-27")
        self.assertIn("Research: R-0002", autocount.cite(self.root, f"row {row.id} (recheck)", "queue", "2026-12-27"))

    def test_the_judges_of_a_queue_vote_are_not_given_research_that_matches_only_the_word_queue(self):
        prompts = []

        def run(root, agent, prompt):
            prompts.append(prompt)
            return verdict_line(prompt, "accept", ("ok",))
        with mock.patch("deploy.researchstep.ensure", lambda *a, **k: False):
            panelstep._vote_text(self.root, "queue decision Q-9", "Accept?", SimpleNamespace(judges=("a", "b")), run, nonce=lambda: "%016x" % next(self.counter),
                                 data="Queue decision Q-9: Start agent u-x (run)?\nRecommendation of the guide: Add a Yes rule", out=self.said.append)
        self.assertTrue(prompts)
        self.assertFalse(any("dead letter" in x for x in prompts), "the off topic item is not in the block")


class EndLines(unittest.TestCase):
    def fake(self, said):
        d = SimpleNamespace(root=Path("/nonexistent"), p=SimpleNamespace(id="p"), out=said.append, mono=lambda: 10, _slice_from_mono=0, _end_said=False, ask_clock_mark=lambda *a, **k: None)
        d.pool_end_line = lambda: "Pool: spun up 0, discarded 0, UU spent 0"
        d.spent_line = lambda minutes: "Slice spent: 3 runs, 12 UU."
        d.top_cost_line = lambda: "Top 3 cost: a 5 UU, b 4 UU, c 3 UU."
        d.run_table_lines = lambda: ["Run table: a 5 UU"]
        d.slice_end_lines = lambda: ["Votes: 2 judge runs for 2 asks in 1 votes."]
        d.say_end_lines = lambda: driver.Driver.say_end_lines(d)
        return d

    def test_an_interrupt_says_every_end_line_once_and_exits_130(self):
        said, codes = [], []
        handler = driver._end_lines_handler(self.fake(said), exit_fn=codes.append)
        handler(signal.SIGINT, None)
        handler(signal.SIGINT, None)
        text = "\n".join(said)
        for want in ("Slice spent: 3 runs", "Top 3 cost:", "Run table:", "Pool: spun up", "Votes: 2 judge runs"):
            self.assertEqual(text.count(want), 1, (want, said))
        self.assertTrue(any(x == "Project p: Top 3 cost: a 5 UU, b 4 UU, c 3 UU." for x in said), "Top 3 cost is its own line")
        self.assertEqual(codes, [130, 130])

    def test_a_term_signal_still_exits_2(self):
        codes = []
        driver._end_lines_handler(self.fake([]), exit_fn=codes.append)(signal.SIGTERM, None)
        self.assertEqual(codes, [2])

    def test_both_signals_are_registered(self):
        seen = {}
        with mock.patch.object(signal, "signal", lambda sig, h: seen.setdefault(sig, h)):
            driver._end_lines_on_sigterm(self.fake([]))
        self.assertEqual(set(seen), {signal.SIGTERM, signal.SIGINT})

    def test_the_handlers_that_stood_before_are_put_back(self):
        before = {signal.SIGINT: signal.getsignal(signal.SIGINT), signal.SIGTERM: signal.getsignal(signal.SIGTERM)}
        self.addCleanup(lambda: [signal.signal(k, v) for k, v in before.items()])
        got = driver._end_lines_on_sigterm(self.fake([]))
        self.assertNotEqual(signal.getsignal(signal.SIGINT), before[signal.SIGINT])
        driver._restore_signals(got)
        self.assertEqual(signal.getsignal(signal.SIGINT), before[signal.SIGINT])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before[signal.SIGTERM])


class SessionStore(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home, self.store = self.base / "home", self.base / "store"
        self.lines = []

    def unit(self, name, size):
        d = self.home / ".claude" / "projects" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "s.bin").write_bytes(b"x" * size)

    def test_the_oldest_waiter_goes_first_not_the_unit_that_just_changed(self):
        mb = 1024 * 1024
        for n, (rel, size) in enumerate((("old", 30 * mb), ("new", 30 * mb))):
            self.unit(rel, size)
        seen = {"q:wait": {"home/.claude/projects/old": 5}, "q:waiting": {"home/.claude/projects/old", "home/.claude/projects/new"}}
        order = []
        real = sessionstore._save_unit
        with mock.patch.object(sessionstore, "_units", lambda home: [(".claude/projects/new", "tree", self.home / ".claude/projects/new", Path("home/.claude/projects/new")),
                                                                    (".claude/projects/old", "tree", self.home / ".claude/projects/old", Path("home/.claude/projects/old"))]), \
                mock.patch.object(sessionstore, "FIRST_UNITS", ()), \
                mock.patch.object(sessionstore, "_save_unit", lambda store, unit, *a, **k: (order.append(unit[0]), real(store, unit, *a, **k))[1]):
            sessionstore.save_changed(self.store, self.home, seen, self.lines.append)
        self.assertEqual(order[0], ".claude/projects/old", order)

    def test_a_unit_another_lane_saved_a_moment_ago_is_not_saved_again_for_a_small_change(self):
        mb = 1024 * 1024
        self.unit("judge", 3 * mb)
        sessionstore.save_changed(self.store, self.home, {}, self.lines.append)  # the first lane
        (self.home / ".claude/projects/judge/s.bin").write_bytes(b"y" * (3 * mb + 4096))  # a few KB more
        again = []
        got = sessionstore.save_changed(self.store, self.home, {}, again.append)  # another lane, no memory of the first save
        self.assertEqual(got, 0, again)
        self.assertEqual(sessionstore.save_changed(self.store, self.home, {}, again.append, force=True), 1, "the slice end still saves it")


class AmendNotice(unittest.TestCase):
    def test_no_veto_notice_goes_out_in_shadow_mode(self):
        import re
        from tests import test_g0705d_never_shapes as t
        case = t.Planted("setUp")
        case.setUp()
        case.repeat(t.action("shell", command="ls"))
        case.repeat(t.action("shell", command="ls"))
        record = amend.propose_new_rule(case.root, "opencode", "tool_shell", "ls", "shadow", t.TODAY)
        roles = mock.Mock(judges=("judge-a", "judge-b"))
        for shadow_on, sent in ((True, 0), (False, 1)):
            with mock.patch("deploy.shadow.judges_for", return_value=roles), mock.patch("deploy.shadow.platforms_of", return_value=["opencode", "claude-code", "muse"]), \
                    mock.patch.object(amendvote, "_shadow", return_value=shadow_on), mock.patch.object(amendvote, "_send", return_value=True) as send:
                case.setUp()
                case.repeat(t.action("shell", command="ls"))
                case.repeat(t.action("shell", command="ls"))
                record = amend.propose_new_rule(case.root, "opencode", "tool_shell", "ls", "shadow", t.TODAY)
                voted = amendvote.start_vote(case.root, record["id"], "author", ["author", "judge-a", "judge-b"], run=t.judge_accepts, today=t.TODAY, now=1000.0)
            self.assertEqual(voted["status"], "accepted")
            self.assertEqual(send.call_count, sent, shadow_on)

    def test_the_lane_line_says_there_is_no_veto(self):
        self.assertIn("No veto notice goes out", amendlane.LINE_VOTED_ACCEPTED)


if __name__ == "__main__":
    unittest.main()
