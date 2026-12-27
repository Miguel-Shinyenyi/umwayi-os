"""G-0715j (e2e41, E41-01 to E41-20 of the panel judges, the roster and the plans). Fakes only: scratch roots, fake judge runs, no network.

1 (E41-12) the judge seat has a pool of its own, so the roster grows past projects.json; 2 (E41-13, E41-11, E41-38) a word is never read as an accept,
a reject with no reason is no decision; 3 (E41-02, E41-03) a judge silent on a subject is not seated on it again in the slice; 4 (E41-20) the idle
reserve breaks a split plan once; 5 (E41-15) a parked task with an open gap row still holds its files; 6 (E41-06) the order line; 7 (E41-16) one cause."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import driver, judgelog, judgeslice, panelstep, shadow
from tests.goal import cmdsupport as cs  # noqa: F401  (the planted project helpers of RoundCase)
from tests.test_g0437_panel_answers_needs_you import RoundCase
from umwayi import agents, goalfiles, panel, roleseats, taskqueue

ROWS = (  # the shape of the real agents.yaml: name, platform, provider, model, timeout, writes
    ("u-guide", "claude-code", None, "claude-sonnet-5-5", 10, False), ("u-guide2", "claude-code", None, "claude-sonnet-5-5", 10, False),
    ("u-muse", "muse", None, "muse-spark-1.3", 10, False), ("u-muse-build", "muse", None, "muse-spark-1.3", 140, True),
    ("u-opencode", "opencode", "opencode", "opencode/big-pickle", 10, False), ("u-copilot", "copilot", None, None, 10, False),
    ("u-copilot-build", "copilot", None, None, 140, True), ("u-codex", "codex", None, None, 10, False),
    ("u-vibe", "vibe", None, None, 10, False), ("u-hermes", "hermes", None, None, 10, False))


def agents_yaml(workdir: str = "/tmp") -> str:
    out = ["agents:"]
    for name, plat, prov, model, tmo, writes in ROWS:
        out += [f"  - name: {name}", f"    platform: {plat}", f"    command: {plat if plat != 'claude-code' else 'claude'}", f"    workdir: {workdir}",
                f"    timeout_minutes: {tmo}"]
        out += [f"    provider: {prov}"] if prov else []
        out += [f"    model: {model}"] if model else []
        out += ["    writes: true"] if writes else []
    return "\n".join(out) + "\n"


PANEL3 = ["u-guide", "u-muse", "u-opencode"]  # the projects.json panel of the real project: one agent of each of three helpers


class RootCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))
        work = tempfile.mkdtemp()  # a workdir may not sit inside the root (agents.py), and the root sits under /tmp
        self.addCleanup(lambda: shutil.rmtree(work, ignore_errors=True))
        (self.root / "agents.yaml").write_text(agents_yaml(work), encoding="utf-8")


class JudgePoolTests(RootCase):
    """1: `roleseats.eligible(root, "judge")` on the real agents.yaml shape (no mock of `fits`: the old tests mocked it and hid the fault)."""

    def test_judge_seat_has_a_pool(self):
        got = roleseats.eligible(self.root, "judge")
        self.assertIn("u-codex", got)
        self.assertIn("u-vibe", got)
        self.assertIn("u-copilot", got)
        self.assertNotIn("u-muse-build", got, "a writer builds, it never judges")
        self.assertNotIn("u-copilot-build", got)
        self.assertNotIn("u-hermes", got, "a CLI with no read only word cannot start as a reader")

    def test_a_judge_at_its_usage_limit_or_marked_out_is_not_in_the_pool(self):
        roleseats.mark_out_shared(self.root, "u-codex", until=2 ** 31, text="Usage limit reached. Resets in 3 hours.")
        roleseats.mark_not_ready(self.root, "u-vibe", "sign_in")
        got = roleseats.eligible(self.root, "judge")
        self.assertNotIn("u-codex", got)
        self.assertNotIn("u-vibe", got)
        self.assertIn("u-copilot", got)

    def test_the_roster_holds_agents_outside_the_projects_panel_and_helper_diversity_comes_first(self):
        roster = shadow.judge_roster(str(self.root), PANEL3)
        self.assertEqual(roster[:3], PANEL3)
        outside = [n for n in roster if n not in PANEL3]
        self.assertTrue({"u-codex", "u-vibe", "u-copilot"} <= set(outside), roster)
        plat = dict(zip(roster, shadow.platforms_of(str(self.root), roster)))
        # the author u-guide2 (claude-code) is planning: its helper may not judge; with the panel names out, two unseated helpers sit
        with mock.patch.object(roleseats, "draw_gone", lambda root, kind, now=None, loaded=None: set(PANEL3)):
            roles = shadow.judges_for("u-guide2", roster, "ab" * 8, "plan G-M0001", root=str(self.root))
        self.assertFalse(set(roles.judges) & set(PANEL3), roles)
        self.assertEqual(len({plat[n] for n in roles.judges}), 2, "two different helpers first")
        self.assertNotIn("claude-code", {plat[n] for n in roles.judges})


class NeverAcceptFromWordsTests(unittest.TestCase):
    """2: the real reply shapes of u-codex seen in the e2e41 log."""
    N = "ab12cd34"

    def log(self, answers, **kw):
        self.lines, self.prompts = [], []
        left = list(answers)

        def inner(root, agent, prompt, *a, **k):
            self.prompts.append(prompt)
            shadow._note("ran", 0, False)
            return left.pop(0)
        ticks = iter(range(100, 900))
        return judgelog.JudgeLog(self.lines.append, inner=inner, clock=lambda: float(next(ticks)), **kw)

    def prompt(self):
        return f"You are a judge. Subject: the plan of goal G-M0155.\nNonce: {self.N}"

    def line(self, verdict, codes, text="", reason=""):
        body = f"{panel.TAG} {self.N} " + json.dumps({"verdict": verdict, "codes": codes, "line": "x"})
        return text + body + (f"\nreason: {reason}" if reason else "")

    def test_a_reply_with_no_verdict_line_is_never_read_as_an_accept(self):
        log = self.log(["The plan names real files and tests.\nVerdict: accept.", "Accept.", "Yes, accept."])
        text = log.run("/r", "u-codex", self.prompt())
        self.assertEqual(text, "", "an abstention: no text for the vote to read")
        self.assertIsNone(log.last["u-codex"])
        self.assertEqual(len(self.prompts), 3, "asked again with the shape, then once for one word, never more")
        self.assertTrue(any("never read as an accept" in l for l in self.lines), self.lines)
        self.assertFalse(any("read as accept" in l for l in self.lines), self.lines)

    def test_the_second_ask_with_a_real_line_counts(self):
        good = self.line("accept", ["ok"])
        log = self.log(["Looks fine. Accept.", good])
        self.assertEqual(log.run("/r", "u-codex", self.prompt()), good)
        self.assertEqual(log.last["u-codex"].verdict, "accept")

    def test_a_reject_read_from_words_stays_a_reject(self):
        log = self.log(["Reject. The plan has no tests."])
        text = log.run("/r", "u-codex", self.prompt())
        self.assertEqual(panel.parse_lenient(text, self.N)[0].verdict, "reject")

    def test_the_vote_step_never_counts_a_read_accept(self):
        said = []

        def run(_r, agent, prompt):
            return "The plan is good. Verdict: accept."
        first, second, _n = panelstep._vote_text("/r", "the plan of goal G-1", "Is it good?", NS(judges=("a", "b")), run, out=said.append)
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertFalse([s for s in said if "read as accept" in s], said)

    def test_pull_request_votes_do_not_read_an_accept_either(self):
        got = []

        def run(root, agent, prompt):
            return "Looks good, accept."
        with mock.patch.object(shadow, "judge_prompt", lambda *a, **k: "p"), mock.patch.object(shadow, "context_block", lambda *a, **k: ""):
            first, second, _ = shadow.vote(None, 5, panel.Roles("a", ("b", "c")), run, nonce=lambda: self.N, diff="d", goals="", diff_paths=[], plan_files=[])
        self.assertIsNone(first)
        self.assertIsNone(second)

    def test_a_reject_with_no_reason_is_asked_once_more_and_otherwise_silent(self):
        bare = self.line("reject", ["unclear"])
        log = self.log([bare, bare, bare])
        self.assertEqual(log.run("/r", "u-codex", self.prompt()), "")
        self.assertIn("u-codex", log.silent)
        self.assertEqual(len(self.prompts), 2, "the reason was asked once")
        self.assertTrue(any("without a reason, asking once more" in l for l in self.lines), self.lines)
        self.assertTrue(any("reject without a reason, counted as unclear" in l for l in self.lines), self.lines)

    def test_a_reject_with_a_reason_on_the_second_ask_counts(self):
        bare, why = self.line("reject", ["unsafe"]), self.line("reject", ["unsafe"], reason="the plan writes rules.yaml, an owner file")
        log = self.log([bare, why])
        text = log.run("/r", "u-codex", self.prompt())
        self.assertEqual(text, why)
        self.assertEqual(log.last["u-codex"].reason, "the plan writes rules.yaml, an owner file")


class SilentSubjectTests(RootCase):
    """3: a judge silent on a subject loses the next seat on that subject in the slice."""

    def setUp(self):
        super().setUp()
        self.roster = shadow.judge_roster(str(self.root), PANEL3)
        judgeslice.begin(self.root, "slice-1")

    def test_subject_keys_join_a_prompt_subject_and_a_draw_key(self):
        pairs = (("the plan of goal G-M0155", "plan G-M0155"), ("goal G-M0155 task T-01, which waits for an answer", "answer G-M0155 T-01"),
                 ("queue decision Q-M0402", "queue Q-M0402"), ("pull request #563", "pr 563"))
        for subject, key in pairs:
            self.assertEqual(judgeslice.subject_key(subject), judgeslice.subject_key(key), subject)
            self.assertNotEqual(judgeslice.subject_key(subject), "")

    def test_a_silent_judge_is_not_drawn_again_on_the_same_subject_in_the_slice(self):
        silent = "u-opencode"
        seen = set()
        for i in range(40):
            seen |= set(shadow.judges_for("u-guide2", self.roster, f"{i:02d}" * 8, "plan G-M0155", root=str(self.root)).judges)
        self.assertIn(silent, seen, "without the note the judge sits on some draws")
        judgeslice.note_silent(self.root, silent, "the plan of goal G-M0155")
        seen = set()
        for i in range(40):
            seen |= set(shadow.judges_for("u-guide2", self.roster, f"{i:02d}" * 8, "plan G-M0155", root=str(self.root)).judges)
        self.assertNotIn(silent, seen)
        other = set()
        for i in range(40):
            other |= set(shadow.judges_for("u-guide2", self.roster, f"{i:02d}" * 8, "plan G-M0200", root=str(self.root)).judges)
        self.assertIn(silent, other, "another subject is not affected")

    def test_a_silent_seat_falls_to_the_next_free_helper_not_to_another_silent_judge(self):
        roles = panel.Roles("u-guide2", ("u-codex", "u-vibe"), False, None)
        judgeslice.note_silent(self.root, "u-copilot", "the plan of goal G-M0155")
        for seat in (shadow.reseat_next(str(self.root), "u-guide2", self.roster, roles, "u-vibe", "plan G-M0155"),
                     shadow.reseat_fallback(str(self.root), "u-guide2", self.roster, roles, "u-vibe", "plan G-M0155")):
            self.assertNotEqual(seat, "u-copilot")
        free = shadow.reseat_next(str(self.root), "u-guide2", self.roster, roles, "u-vibe", "")
        self.assertIsNotNone(free)

    def test_the_revote_holds_the_subject_for_the_seat_draws(self):
        judgeslice.note_silent(self.root, "u-copilot", "the plan of goal G-M0155")
        roles = panel.Roles("u-guide2", ("u-codex", "u-vibe"), False, None)
        token = shadow.SUBJECT.set("plan G-M0155")
        try:
            self.assertIn("u-copilot", shadow._closed_for_judges(str(self.root), self.roster))
        finally:
            shadow.SUBJECT.reset(token)
        self.assertNotIn("u-copilot", shadow._closed_for_judges(str(self.root), self.roster))

    def test_the_judge_log_notes_a_timeout_and_a_silent_answer_on_its_subject(self):
        def inner(root, agent, prompt, *a, **k):
            shadow._note("ran", 0, False)
            return ""
        log = judgelog.JudgeLog(lambda _l: None, inner=inner, clock=iter(map(float, range(100, 900))).__next__)
        log.run(str(self.root), "u-vibe", "You are a judge. Subject: the plan of goal G-M0155.\nNonce: ab12cd34")
        self.assertIn("u-vibe", judgeslice.silent_on(self.root, "plan G-M0155"))


class SplitPlanTieBreakTests(RoundCase):
    """4: a 1-1 split of a plan asks the idle reserve once before any recheck or replan."""

    def vote4(self, goal, reserve_word, roles):
        self.verdicts = {"muse-code": "accept", "opencode": "reject", "spare-judge": reserve_word}
        asked = []
        run = self.judge

        def counting(root, agent, prompt):
            asked.append(agent)
            return run(root, agent, prompt)
        with mock.patch.object(panelstep.shadow, "judges_for", lambda *a, **k: roles):
            got = panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode", "spare-judge"], run=counting, when=self.when,
                                 out=self.out.append, seed="ab" * 8, shadow_file=self.shadow, auto=True)
        return got, asked

    def test_the_reserve_breaks_the_split_so_the_plan_is_not_replanned(self):
        goal = self.row_goal()
        got, asked = self.vote4(goal, "reject", panel.Roles("claude-guide", ("muse-code", "opencode"), False, "spare-judge"))
        self.assertEqual(got, "replan", self.out)  # two rejects against one accept: the plan is refused with reasons, as a clear no
        self.assertTrue(self.said("reserve judge spare-judge broke the tie"), self.out)
        self.assertEqual(asked.count("spare-judge"), 1, "once")
        self.assertFalse(self.said("rechecked"), self.out)

    def test_two_yes_and_one_no_approves_the_plan(self):
        goal = self.row_goal()
        got, asked = self.vote4(goal, "accept", panel.Roles("claude-guide", ("muse-code", "opencode"), False, "spare-judge"))
        self.assertTrue(self.said("reserve judge spare-judge broke the tie"), self.out)
        self.assertNotEqual(got, "replan", self.out)

    def test_no_reserve_leaves_the_old_path_and_says_so(self):
        goal = self.row_goal()
        got, asked = self.vote4(goal, "accept", panel.Roles("claude-guide", ("muse-code", "opencode"), False, None))
        self.assertNotIn("spare-judge", asked)
        self.assertTrue(self.said("no reserve judge could break the tie"), self.out)

    def test_two_judges_of_one_helper_and_one_model_keep_a_split_a_wait(self):
        goal = self.row_goal()
        got, asked = self.vote4(goal, "accept", panel.Roles("claude-guide", ("muse-code", "opencode"), False, "spare-judge", same_platform=True))
        self.assertNotIn("spare-judge", asked)


class ParkedTaskHoldsItsFilesTests(unittest.TestCase):
    """5: a failed task whose gap row is open is still the holder of its files."""

    def views(self, state):
        task = lambda s: NS(state=s)
        return {"G-M0085": NS(stopped=False, approved=True, tasks={"T-01": task(state)})}

    def test_a_parked_task_with_an_open_gap_row_holds_its_files(self):
        with mock.patch.object(goalfiles, "held_files", lambda root, g, t: {"docs/enforce-audit-design.md"}):
            mine = {"docs/enforce-audit-design.md", "tests/test_x.py"}
            with mock.patch.object(goalfiles, "gap_held", lambda root: set()):
                self.assertEqual(goalfiles.plan_overlap_of("r", "G-M0154", mine, self.views("failed")), [], "the old rule: a failed task holds nothing")
            with mock.patch.object(goalfiles, "gap_held", lambda root: {("G-M0085", "T-01")}):
                self.assertEqual(goalfiles.plan_overlap_of("r", "G-M0154", mine, self.views("failed")), [("G-M0085", ["docs/enforce-audit-design.md"])])
                self.assertEqual(goalfiles.plan_overlap_of("r", "G-M0154", mine, self.views("merged")), [], "a merged task holds nothing")
                self.assertEqual(goalfiles.plan_overlap_of("r", "G-M0154", mine, self.views("stopped")), [])

    def test_gap_held_reads_the_titles_of_the_open_gap_rows(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        taskqueue.add(root, "task", "G-M0085 T-01 parked as fix_cap: plan the missing step so the task no longer waits", "x", "2026-12-27")
        taskqueue.add(root, "task", "Tidy the docs", "x", "2026-12-27")
        self.assertEqual(goalfiles.gap_held(root), {("G-M0085", "T-01")})


class OrderAndCauseTests(RootCase):
    def test_the_order_line_names_what_waits(self):
        said = []
        fake = NS(root=self.root, out=said.append, today=lambda: "2026-12-27", answer_order=lambda g, t: (0 if t == "T-01" else 1, 0, 0))
        state = NS(tasks={("G-1", "T-01"): "needs owner", ("G-1", "T-02"): "needs owner", ("G-2", "T-01"): "queued"}, plans=["G-3"])
        with mock.patch.object(driver.rootstate, "read", return_value=state):
            driver.Driver.say_order(fake)
        self.assertEqual(said, ["Panel order: answers first (2 waiting, 1 overdue), then pull requests and amendments, then plans (1 waiting) and queue decisions."])
        done = []
        fake2 = NS(out=done.append, _answer_turns=(1, 2), _answer_skips=["G-1 T-02 turn_cap"])
        driver.Driver.say_order_done(fake2)
        self.assertEqual(done, ["Panel order: answers done before the first plan vote: 1 of 2 voted, 1 not taken (turn_cap)."])

    def test_one_cause_for_the_refusal_line_and_the_seat_line(self):
        judgeslice.begin(self.root, "s")
        self.assertEqual(judgeslice.cause_of(self.root, "u-copilot"), "")
        judgeslice.note_cause(self.root, "u-copilot", "usage_limit")
        self.assertEqual(shadow.seat_words(str(self.root), ["u-copilot"], set(), set(), set(), {"u-copilot"}), {"u-copilot": "usage_limit"})
        judgeslice.note_cause(self.root, "u-codex", "exit_2")
        self.assertEqual(shadow.seat_words(str(self.root), ["u-codex"], set(), set(), set(), {"u-codex"}), {"u-codex": "exit_2"})
        self.assertEqual(roleseats.not_ready(self.root), {}, "a cause word marks no helper out of usage")
        self.assertEqual(shadow.seat_words(str(self.root), ["u-vibe"], set(), set(), set(), {"u-vibe"}), {"u-vibe": "exit_2"}, "no noted cause: the old word")

    def test_the_judge_log_notes_the_cause_of_a_slice_out_judge(self):
        """The e2e41 copilot run: refused by `agent run` for limit words, exit 2, no reply. The refusal line said usage_limit, the seat line exit_2."""
        judgeslice.begin(self.root, "s")

        def inner(root, agent, prompt, *a, **k):
            shadow._note("ran", 2, False, klass="refused", refusal={"words": "limit"})
            return ""
        lines = []
        log = judgelog.JudgeLog(lines.append, inner=inner, clock=iter(map(float, range(100, 900))).__next__)
        log.run(str(self.root), "u-copilot", "You are a judge. Subject: the plan of goal G-M0155.\nNonce: ab12cd34")
        self.assertEqual(judgeslice.cause_of(self.root, "u-copilot"), "usage_limit")
        self.assertTrue(any("silent ask, cause usage_limit" in l or "limit words: yes" in l for l in lines), lines)
        self.assertEqual(shadow.seat_words(str(self.root), ["u-copilot"], set(), set(), set(), {"u-copilot"}), {"u-copilot": "usage_limit"})


if __name__ == "__main__":
    unittest.main()
