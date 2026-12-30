"""n47 (e2e58: one plan vote needed two live judges and got one): the judge supply.

1. A judge cut for slow_start twice in a slice is out for the slice at once, whatever the count of free judges (the first cut may be kept).
   A run that shows usage words is a limit and is not counted as a slow start.
2. The agents that authored a plan vote (the guide and `also`) are never seated, in the short case and the fallback too. A gate refusal that says
   `not signed in` writes the sign in readiness mark, so no draw seats the agent again.
3. Every agent of agents.yaml that a roster filter removed is named in the `Judge supply` line and in one `Judge roster` line, with the filter word.
4. A judge silent on this vote's subject is `silent_on KEY` in the line, not `out`.
Fakes only: a scratch root, no helper, no network."""
import json
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from deploy import judgelimit, judgelog, judgeslice, judgesupply, panelstep, shadow
from tests.test_g0713a_judge_roster import ROWS, PLAT, Base
from umwayi import agents, clienable, panel, roleseats

SEEDS = [f"{i:032x}" for i in range(1, 25)]


def extra(name, platform, provider=None, writes=False):
    return NS(name=name, platform=platform, provider=provider, model=name, models=(), aliases=(), kinds=None, writes=writes, timeout_minutes=120,
              transport="cli")


EXTRAS = [extra("x-bedrock-opencode-build", "opencode", "amazon-bedrock", writes=True),
          extra("x-bedrock-aider-build", "bedrock-aider", None, writes=True),
          extra("x-bedrock-opencode-read", "opencode", "amazon-bedrock")]


class Wide(Base):
    """The twelve agents of the roster tests plus three Bedrock rows."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(agents, "load", return_value=list(ROWS) + EXTRAS)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(clienable, "agent_is_on", lambda platform, environ=None, provider=None: provider != "amazon-bedrock")  # the bedrock-opencode switch is off
        q.start()
        self.addCleanup(q.stop)


class RosterLeftOut(Wide):
    def test_each_removed_agent_has_its_filter_word(self):
        got = shadow.roster_left_out(self.root, [r.name for r in ROWS])
        self.assertEqual(got["x-bedrock-opencode-build"], "writes_files")
        self.assertEqual(got["x-bedrock-aider-build"], "no_read_only_start")
        self.assertEqual(got["x-bedrock-opencode-read"], "cli_off")
        self.assertFalse(set(got) & {r.name for r in ROWS})

    def test_the_supply_line_names_every_removed_agent(self):
        text = judgesupply.lines(self.root, [r.name for r in ROWS], "a1", set())[0]
        for n, w in (("x-bedrock-opencode-build", "writes_files"), ("x-bedrock-aider-build", "no_read_only_start"), ("x-bedrock-opencode-read", "cli_off")):
            self.assertIn(f"{n} not_in_roster ({w})", text)

    def test_the_roster_says_one_line_for_each_removed_agent_once_per_slice(self):
        said = []
        with mock.patch.object(shadow, "_say_line", said.append):
            shadow.judge_roster(self.root, ["a1", "b1", "c1"])
            shadow.judge_roster(self.root, ["a1", "b1", "c1"])
        self.assertEqual(said.count("Judge roster: x-bedrock-aider-build left out (no_read_only_start)."), 1, said)
        self.assertEqual(len([s for s in said if s.startswith("Judge roster: ")]), 3, said)


class SilentOnSubject(Base):
    def test_a_judge_silent_on_this_vote_is_named_with_the_subject(self):
        judgeslice.note_silent(self.root, "b1", "the plan of goal G-M0223")
        free, out = judgesupply.reasons(self.root, ["a1", "b1", "c1"], "a1", set(), "plan G-M0223")
        self.assertEqual(out["b1"], "silent_on plan G-M0223")
        free, out = judgesupply.reasons(self.root, ["a1", "b1", "c1"], "a1", set(), "plan G-M0218")
        self.assertIn("b1", [n for n, _p in free])


class AuthorNeverJudges(Base):
    def setUp(self):
        super().setUp()
        self.token = shadow.AUTHORS.set(frozenset({"a1"}))  # a1 authored the plan; the builder of the draw is another claude agent
        self.addCleanup(lambda: shadow.AUTHORS.reset(self.token))

    def test_the_short_case_never_seats_an_author(self):
        type(self).gone = frozenset(n for n, p in PLAT.items() if p != "claude-code")  # only the author's helper is left
        self.addCleanup(lambda: setattr(type(self), "gone", frozenset()))
        names = shadow.judge_roster(self.root, ["a1", "b1", "c1"])
        for i, seed in enumerate(SEEDS):
            try:
                roles = shadow.judges_for("a2", names, seed, f"plan G-{i}", root=self.root)
            except (panel.PanelError, panel.PanelWait):
                continue
            self.assertNotIn("a1", {*roles.judges, roles.reserve}, roles)

    def test_the_normal_case_never_seats_an_author(self):
        names = shadow.judge_roster(self.root, ["a1", "b1", "c1"])
        seen = set()
        for i, seed in enumerate(SEEDS):
            roles = shadow.judges_for("c1", names, seed, f"plan G-{i}", root=self.root)
            seen |= {*roles.judges, roles.reserve}
        self.assertNotIn("a1", seen)

    def test_the_fallback_never_seats_an_author(self):
        names = ["a1", "a2", "a3"]
        with self.assertRaises(panel.PanelError):  # a2 builds, a1 authored: one agent is left, no pair
            shadow.judges_fallback(self.root, "a2", names, "plan G-1")
        self.assertIsNone(shadow.reseat_fallback(self.root, "a2", names, panel.Roles("a2", ("a3", "a4")), "a4"))


class AuthorsAreHeldForThePlanVote(Base):
    def test_plan_sets_the_authors_for_the_whole_vote(self):
        got = []

        def vote(root, goal, builder, names, **kw):
            got.append(shadow.authors_now())
            return "owner"
        with mock.patch.object(panelstep, "plan_vote", vote):
            panelstep.plan(self.root, "G-1", "a2", ["a1", "a2"], also=("a1",))
        self.assertEqual(got, [frozenset({"a1", "a2"})])
        self.assertEqual(shadow.authors_now(), frozenset())  # restored after the vote


class JudgeRuns(Base):
    def run_one(self, agent, outcome, reply=""):
        said = []
        jl = judgelog.JudgeLog(said.append, inner=lambda root, a, prompt, *x, **k: reply)
        prompt = f"You are a judge. Subject: the plan of goal G-M0001.\nEnd with: {panel.TAG} 0123456789abcdef {{...}}\nNonce: 0123456789abcdef"
        with mock.patch.object(shadow, "last_outcome", lambda: outcome), mock.patch.object(judgelog, "slow_refusal", lambda r, a: judgelog.KEPT_FEW), \
                mock.patch.object(judgelog.JudgeLog, "_mark_limit", lambda *a, **k: True):
            jl.run(self.root, agent, prompt)
        return said

    SLOW = {"why": "no_finish", "exit": None, "klass": "slow_start", "limit": False}

    def test_the_first_slow_start_may_be_kept_the_second_puts_the_judge_out(self):
        first = self.run_one("b1", self.SLOW)
        self.assertTrue(any("not marked out" in s for s in first), first)
        self.assertNotIn("b1", judgeslice.out_slice(self.root))
        second = self.run_one("b1", self.SLOW)
        self.assertIn("b1", judgeslice.out_slice(self.root))
        self.assertTrue(any("slow_start 2 times in this slice" in s for s in second), second)
        self.assertEqual(judgeslice.cause_of(self.root, "b1"), "slow_start")
        free, out = judgesupply.reasons(self.root, ["a1", "b1", "c1"], "a1", set())
        self.assertEqual(out["b1"], "slow_start")

    def test_a_slow_start_that_shows_a_limit_is_not_counted(self):
        with mock.patch.object(judgelimit, "out_today", lambda root: {"b1"}):
            self.run_one("b1", self.SLOW)
            self.run_one("b1", self.SLOW)
        self.assertNotIn("b1", judgeslice.out_slice(self.root))

    def test_a_gate_refusal_that_says_not_signed_in_marks_the_agent(self):
        outcome = {"why": "ran", "exit": 2, "klass": "refused", "words": "gate", "limit": False,
                   "tail": ["ok: version: 2.1.346", "no: login: not signed in. Sign in to Claude Code first"]}
        said = self.run_one("a1", outcome)
        self.assertEqual(roleseats.not_ready(self.root).get("a1"), "sign_in", said)
        free, out = judgesupply.reasons(self.root, ["a1", "b1", "c1"], "b1", set())
        self.assertEqual(out["a1"], "not_signed_in")

    def test_a_gate_refusal_without_those_words_marks_nothing(self):
        outcome = {"why": "ran", "exit": 2, "klass": "refused", "words": "gate", "limit": False, "tail": ["ok: version: 2.1.346"]}
        self.run_one("a1", outcome)
        self.assertNotIn("a1", roleseats.not_ready(self.root))


class Source(unittest.TestCase):
    def test_the_judge_seat_is_counted_for_a_slow_start(self):
        text = open(judgelog.__file__, encoding="utf-8").read()
        self.assertIn('roleseats.eligible(root, "judge")', text)
        self.assertNotIn('roleseats.eligible(root, "tester")', text)


if __name__ == "__main__":
    unittest.main()
