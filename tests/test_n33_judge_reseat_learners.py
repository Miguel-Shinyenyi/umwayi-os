"""n33 (Q-1931, Q-1932; e2e56: pull request #608 had green checks and never merged, one live judge answered).

Q-1931: a silent judge seat that is closed now (out for the slice after a refused run, held, at a limit) is reseated from the first retry,
to another helper or else to another agent of the roster, and one line names the closed reason. Q-1932: a spun up pool agent is a learner
(it can neither vote nor count as quorum) until its warm up passed and the rules hold a Yes for `agent_run` of it. Fakes only: a scratch
root, no helper, no network."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgeprime, judgeslice, shadow
from umwayi import panel, pool, roleseats
from tests.test_g0715l_pool import Case as PoolCase, NONE

BUILDER, LIVE, DEAD = "u-builder-claude", "u-opencode", "u-codex-tester5"
SPARE, SAME = "u-spare-claude", "u-opencode2"
HEAD = "a" * 40
PLAT = {"claude": "claude-code", "opencode": "opencode", "codex": "codex"}


def plats(root, names):
    return [next((p for key, p in PLAT.items() if key in str(n)), None) for n in names]


def verdict_line(prompt):
    return f"{panel.TAG} {prompt.rsplit('Nonce: ', 1)[1].strip()} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})


class Retry(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.votes = Path(self.root, "votes.json")
        self.slice_out, self.at_limit, self.asked, self.said = {DEAD}, set(), [], []
        for p in (mock.patch.object(shadow, "platforms_of", plats), mock.patch.object(shadow, "writers_of", lambda r, n: set()),
                  mock.patch.object(shadow, "switched_off", lambda r, n: set()),
                  mock.patch.object(shadow, "judge_pool", lambda environ=None: ("claude-code", "opencode", "codex")),
                  mock.patch.object(shadow, "panel_problem", lambda r, n: None),
                  mock.patch.object(judgeprime, "hold_due", lambda r, n, out=print, now=None: set()),
                  mock.patch.object(judgeslice, "out_slice", lambda r: set(self.slice_out)),
                  mock.patch.object(roleseats, "out_today", lambda r, day=None, now=None: set(self.at_limit)),
                  mock.patch.object(roleseats, "draw_gone", lambda r, kind, now=None, loaded=None: set()),
                  mock.patch.object(roleseats, "not_ready", lambda r, now=None, home=None: {}),
                  mock.patch.object(shadow, "_same_voice", lambda r, roles: roles)):
            p.start()
            self.addCleanup(p.stop)

    def run_judge(self, root, agent, prompt):
        self.asked.append(agent)
        return "" if agent == DEAD else verdict_line(prompt)

    def vote(self, names):
        roles = panel.Roles(BUILDER, (DEAD, LIVE))
        return shadow.vote_at(self.root, 608, BUILDER, names, "+ line\n", HEAD, self.votes, self.run_judge, "ab" * 8,
                              draw=lambda b, n, seed, key, root=None: roles, day_left=True, out=self.said.append)

    def first_then_retry(self, names):
        self.vote(names)  # the first ask: the dead seat is silent and the vote is kept
        self.asked.clear()
        return self.vote(names)

    def test_a_closed_silent_seat_is_reseated_from_the_first_retry(self):
        self.at_limit = set()
        roles, first, second, _r, _s, _k = self.first_then_retry([BUILDER, LIVE, DEAD, SPARE])
        self.assertNotIn(DEAD, roles.judges)
        self.assertEqual(roles.judges, (SPARE, LIVE))
        self.assertNotIn(DEAD, self.asked)
        self.assertTrue(isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict))
        lines = [l for l in self.said if "is closed now" in l]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn(DEAD, lines[0])
        self.assertIn("out for this slice", lines[0])
        self.assertIn(SPARE, lines[0])

    def test_with_no_judge_of_another_helper_free_another_agent_of_a_seated_helper_sits(self):
        self.at_limit = {SPARE}
        roles, *_rest = self.first_then_retry([BUILDER, LIVE, DEAD, SPARE, SAME])
        self.assertEqual(roles.judges, (SAME, LIVE))
        self.assertTrue(any("is closed now" in l and SAME in l for l in self.said), self.said)

    def test_with_nobody_free_the_seat_stays_and_no_line_is_said(self):
        self.at_limit = {SPARE}
        roles, *_rest = self.first_then_retry([BUILDER, LIVE, DEAD, SPARE])
        self.assertEqual(roles.judges, (DEAD, LIVE))
        self.assertFalse(any("is closed now" in l for l in self.said), self.said)

    def test_an_open_silent_seat_is_asked_again_with_the_same_judges_on_the_first_retry(self):
        self.slice_out = set()
        roles, *_rest = self.first_then_retry([BUILDER, LIVE, DEAD, SPARE])
        self.assertEqual(roles.judges, (DEAD, LIVE))
        self.assertIn(DEAD, self.asked)
        self.assertFalse(any("is closed now" in l for l in self.said), self.said)

    def test_closed_reasons_names_the_cause(self):
        self.at_limit = {SPARE}
        got = shadow.closed_reasons(self.root, [BUILDER, LIVE, DEAD, SPARE])
        self.assertEqual(got, {DEAD: "out for this slice", SPARE: "at a usage limit"})


class Learners(PoolCase):
    def test_a_spun_up_agent_that_failed_warm_up_is_a_learner_and_the_line_says_so(self):
        self.run_pass("s1", primer=lambda root, names, out: set(), )
        rows = pool.read(self.root)["agents"]
        self.assertTrue(rows)
        self.assertEqual(pool.learner_names(self.root), set(rows))
        said = [l for l in self.lines if l.startswith("Pool: judge ")]
        self.assertTrue(any(" of " in l and " drawable, " in l and "learner" in l for l in said), said)

    def test_the_judge_line_counts_only_the_voters(self):
        self.run_pass("s1", primer=lambda root, names, out: set())
        line = next(l for l in self.lines if l.startswith("Pool: judge ") and "learner" in l)
        n_rows = len(pool.read(self.root)["agents"])
        self.assertIn("%d learners" % n_rows, line)

    def test_primed_without_a_yes_rule_is_still_a_learner(self):
        self.run_pass("s1")
        rows = pool.read(self.root)["agents"]
        self.assertTrue(all(r["primed"] for r in rows.values()))
        self.assertEqual(pool.learner_names(self.root, ruled=lambda root, n: False), set(rows))
        self.assertEqual(pool.learner_names(self.root, ruled=lambda root, n: True), set())

    def test_primed_with_a_yes_rule_is_a_voter_and_the_old_line_stays(self):
        self.lines.clear()
        pool.scale(self.root, "s1", {**NONE, "judge": True}, eligible=self.eligible, named=lambda r, n: set(), free=lambda r, n: True,
                   primer=lambda r, names, out: set(names), loaded=__import__("tests.test_g0715l_pool", fromlist=["FILE"]).FILE,
                   environ=self.env, out=self.lines.append, ruled=lambda r, n: True)
        self.assertTrue(any(" drawable (" in l and l.startswith("Pool: judge ") for l in self.lines), self.lines)
        self.assertFalse(any("learner" in l for l in self.lines), self.lines)

    def test_rule_yes_reads_the_rules_for_agent_run_of_the_name(self):
        seen = []
        yes = mock.Mock(answer="Yes")
        from umwayi import agents, rules
        a = agents.Agent(name="u-c1", platform="claude-code", command="x", transport="cli", workdir="/tmp")
        with mock.patch.object(agents, "load", lambda root: [a]), \
                mock.patch.object(rules, "check", lambda text, path, today=None: seen.append(json.loads(text)) or yes):
            self.assertTrue(pool.rule_yes(self.root, "u-c1"))
        self.assertEqual((seen[0]["type"], seen[0]["agent"]), ("agent_run", "u-c1"))
        self.assertFalse(pool.rule_yes(self.root, "u-unknown"))

    def test_the_judge_roster_leaves_a_learner_out(self):
        self.run_pass("s1", primer=lambda root, names, out: set())
        rows = sorted(pool.read(self.root)["agents"])
        with mock.patch.object(shadow, "platforms_of", lambda root, names: ["claude-code" for _n in names]), \
                mock.patch.object(shadow, "judge_pool", lambda environ=None: ("claude-code",)), \
                mock.patch.object(roleseats, "eligible", lambda root, kind, environ=None, now=None: ["u-c1", *rows]):
            self.assertEqual(shadow.judge_roster(self.root, ["u-c2"]), ["u-c2", "u-c1"])
        with mock.patch.object(shadow, "platforms_of", lambda root, names: ["claude-code" for _n in names]), \
                mock.patch.object(shadow, "judge_pool", lambda environ=None: ("claude-code",)), \
                mock.patch.object(roleseats, "eligible", lambda root, kind, environ=None, now=None: ["u-c1", *rows]), \
                mock.patch.object(pool, "learner_names", lambda root, rows=None, ruled=None: set()):
            self.assertEqual(shadow.judge_roster(self.root, ["u-c2"]), ["u-c2", "u-c1", *rows])


if __name__ == "__main__":
    unittest.main()
