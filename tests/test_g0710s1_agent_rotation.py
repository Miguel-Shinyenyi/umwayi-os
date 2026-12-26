"""G-0710c (owner order 2026-12-26): when the free helpers recede below what the seats need (usage limits, other errors), umwayi-os keeps the
work going at the agent level. NORMAL case (enough free helpers): other helpers first, one agent per helper, no helper twice in a row in one
seat. SHORT case: the free agents rotate, several agents of one helper may sit, never the same agent twice in one vote, never the writer of the
work. Benches come from evidence only: a usage limit that names a model benches that model, an account wide limit benches the login, one
failing agent does not bench its helper, three agents that failed alike within ten minutes do. Fakes only: a scratch root, three helpers with
3, 3 and 5 agents."""
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import json

from deploy import amendvote, panelstep, shadow
from umwayi import agents, amend, clienable, panel, rolerotation, roleseats


def row(name, platform, model, provider=None):
    return SimpleNamespace(name=name, platform=platform, provider=provider, model=model, models=(), aliases=(), kinds=None, writes=False)


A = [row(f"a{i}", "claude-code", m) for i, m in ((1, "sonnet"), (2, "sonnet"), (3, "opus"))]
B = [row(f"b{i}", "opencode", m, "opencode") for i, m in ((1, "opencode/x1"), (2, "opencode/x2"), (3, "opencode/x3"))]
C = [row(f"c{i}", "vibe", m) for i, m in ((1, "m1"), (2, "m1"), (3, "m2"), (4, "m3"), (5, "m4"))]
ROWS = A + B + C
PLAT = {r.name: r.platform for r in ROWS}
PANEL = [r.name for r in A + B + C[:4]]  # ten names: a panel is at most ten; c5 is the author of the votes below
SEED = "ab" * 8
MODEL_LIMIT = "Quota exceeded for model m1: resets in 2 hours"
ACCOUNT_LIMIT = "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 123h23m44s."


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.said = []
        for p in (mock.patch.object(agents, "load", return_value=ROWS), mock.patch.object(roleseats, "fits", lambda a, kind: True),
                  mock.patch.object(clienable, "agent_is_on", lambda *a, **k: True),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                  mock.patch.object(shadow, "writers_of", lambda root, names: set()),
                  mock.patch.object(shadow, "switched_off", lambda root, names: set()),
                  mock.patch.object(shadow, "judge_pool", lambda environ=None: tuple(set(PLAT.values()))),
                  mock.patch.object(shadow, "_say_line", lambda line="": self.said.append(line))):
            p.start()
            self.addCleanup(p.stop)
        self.t = int(time.time())

    def bench(self, rows, until=7200):
        for r in rows:
            roleseats.mark_out_shared(self.root, r.name, until=self.t + until, now=self.t, text=ACCOUNT_LIMIT)


class BenchTests(Base):
    def free(self, kind="builder", now=None):
        return set(roleseats.eligible(self.root, kind, now=now or self.t + 5)) & {r.name for r in C}

    def test_a_limit_that_names_a_model_benches_that_model_only(self):
        roleseats.mark_out_shared(self.root, "c1", until=self.t + 7200, now=self.t, text=MODEL_LIMIT)
        self.assertEqual(self.free(), {"c3", "c4", "c5"})  # c1 and c2 run on model m1; the sibling models are drawn

    def test_an_account_wide_limit_benches_every_agent_of_the_login(self):
        roleseats.mark_out_shared(self.root, "c1", until=self.t + 7200, now=self.t, text=ACCOUNT_LIMIT)
        self.assertEqual(self.free(), set())
        for kind in ("builder", "tester", "guide", "judge"):
            self.assertTrue({r.name for r in C} <= roleseats.draw_gone(self.root, kind, self.t + 5), kind)

    def test_a_limit_with_no_text_is_account_wide(self):
        roleseats.mark_out_shared(self.root, "c1", until=self.t + 7200, now=self.t)
        self.assertEqual(self.free(), set())

    def test_a_second_model_that_hits_the_same_limit_benches_the_helper_and_no_more_tries_follow(self):
        roleseats.mark_out_shared(self.root, "c1", until=self.t + 7200, now=self.t, text=MODEL_LIMIT)
        self.assertIn("c3", self.free())  # one try of the sibling model
        roleseats.mark_out_shared(self.root, "c3", until=self.t + 7000, now=self.t + 10, text="Quota exceeded for model m2")
        self.assertEqual(self.free(), set())  # the whole helper is out until the reset: the third model is not tried
        self.assertEqual(self.free(now=self.t + 7300), {"c1", "c2", "c3", "c4", "c5"})  # and it is back after the reset

    def test_the_other_helpers_stay_drawn_when_one_helper_is_limited(self):
        self.bench(C)
        self.assertTrue({r.name for r in A + B} <= set(roleseats.eligible(self.root, "builder", now=self.t + 5)))

    def test_a_slow_start_of_one_agent_does_not_bench_its_helper(self):
        roleseats.mark_not_ready(self.root, "c1", "exit_2", now=self.t)
        self.assertEqual(self.free(), {"c2", "c3", "c4", "c5"})

    def test_two_failing_agents_do_not_bench_the_helper(self):
        for n, dt in (("c1", 0), ("c2", 60)):
            roleseats.mark_not_ready(self.root, n, "exit_2", now=self.t + dt)
        self.assertEqual(self.free(), {"c3", "c4", "c5"})

    def test_a_third_failing_agent_within_ten_minutes_benches_the_helper(self):
        for n, dt in (("c1", 0), ("c2", 120), ("c3", 300)):
            roleseats.mark_not_ready(self.root, n, "exit_2", now=self.t + dt)
        self.assertEqual(self.free(now=self.t + 310), set())
        self.assertTrue({"c4", "c5"} <= roleseats.draw_gone(self.root, "tester", self.t + 310))

    def test_a_third_failure_after_ten_minutes_does_not(self):
        for n, dt in (("c1", 0), ("c2", 120), ("c3", 700)):
            roleseats.mark_not_ready(self.root, n, "exit_2", now=self.t + dt)
        self.assertEqual(self.free(now=self.t + 710), {"c1", "c4", "c5"})  # c1 is back; c2 and c3 still cool


class SeatRotationTests(Base):
    """builder, tester and guide: the same call sequence as the draws (`lru`, `rolerotation.order`, `mark`)."""

    def draw(self, kind, rounds=12, now=None):
        picks, held = [], None
        for _ in range(rounds):
            names = roleseats.eligible(self.root, kind, now=now or self.t + 5)
            ordered = roleseats.lru(self.root, kind, names, PLAT.get)
            ordered, _again = rolerotation.order(ordered, held, PLAT.get)
            pick = ordered[0]
            held = PLAT[pick]
            roleseats.mark(self.root, kind, PLAT[pick], pick)
            picks.append(pick)
        return picks

    def kinds(self):
        return (("builder", None), ("tester", None), ("guide", mock.patch.object(roleseats, "guide_proven", lambda p: True)))

    def test_normal_case_no_helper_twice_in_a_row_and_agents_rotate_inside_each_helper(self):
        for kind, patch in self.kinds():
            self.setUp()
            if patch:
                patch.start()
                self.addCleanup(patch.stop)
            picks = self.draw(kind)
            self.assertTrue(all(PLAT[a] != PLAT[b] for a, b in zip(picks, picks[1:])), (kind, picks))
            for helper in ("claude-code", "opencode", "vibe"):
                mine = [p for p in picks if PLAT[p] == helper]
                self.assertEqual(len(mine), 4, (kind, picks))
                self.assertGreaterEqual(len(set(mine)), 3, (kind, helper, picks))  # not the first agent of the helper again and again

    def test_short_case_the_free_agents_of_one_helper_rotate(self):
        self.bench(A + B)
        for kind, patch in self.kinds():
            self.setUp()
            self.bench(A + B)
            if patch:
                patch.start()
                self.addCleanup(patch.stop)
            picks = self.draw(kind, 10)
            self.assertEqual(set(picks), {"c1", "c2", "c3", "c4", "c5"}, (kind, picks))  # every free agent sat
            self.assertTrue(all(a != b for a, b in zip(picks, picks[1:])), (kind, picks))  # never the same agent twice in a row
            self.assertEqual(max(picks.count(n) for n in set(picks)), 2, (kind, picks))

    def test_back_to_normal_when_a_helper_returns(self):
        self.bench(A + B, until=600)
        short = self.draw("builder", 4)
        self.assertEqual({PLAT[p] for p in short}, {"vibe"})
        after = self.draw("builder", 3, now=self.t + 700)
        self.assertNotEqual(PLAT[after[0]], "vibe", after)  # the helper that returned goes first
        self.assertTrue(all(PLAT[a] != PLAT[b] for a, b in zip(after, after[1:])), after)

    def test_the_short_line_says_which_case_applied(self):
        names = [r.name for r in ROWS]
        self.assertIsNone(roleseats.short_line(self.root, "builder", names, PLAT.get))
        self.bench(A + B)
        free = roleseats.eligible(self.root, "builder", now=self.t + 5)
        line = roleseats.short_line(self.root, "builder", free, PLAT.get)
        self.assertIn("helpers short", line)
        self.assertIn("1 helper", line)
        self.assertIn("drawing by agent", line)

    def test_the_seat_table_and_counters_name_agents(self):
        self.draw("builder", 4)
        self.assertTrue(set(rolerotation.used_agents(self.root, "builder")) <= set(PLAT))
        self.assertTrue(rolerotation.used_agents(self.root, "builder"))
        self.assertEqual(rolerotation.last_agents(self.root).get("builder"), None)  # only `save` writes the last holder
        rolerotation.save(self.root, "builder", "c1", "vibe")
        self.assertEqual(rolerotation.last_agents(self.root)["builder"], "c1")

    def test_a_limit_swap_takes_another_helper_first_and_a_sibling_agent_when_no_other_helper_is_free(self):
        names = ["a1", "a2", "b1", "c1"]
        ordered = roleseats.swap_order(self.root, "builder", names, PLAT.get, "a1")
        self.assertNotEqual(PLAT[ordered[0]], "claude-code", ordered)  # another helper first
        self.assertEqual(ordered[-1], "a2")  # a sibling of the stopped agent sits last in the draw
        only = roleseats.swap_order(self.root, "builder", ["a1", "a2", "a3"], PLAT.get, "a1")
        self.assertEqual(set(only), {"a2", "a3"})  # no other helper: its other agents take the work
        self.assertNotIn("a1", only)


class JudgeSeatTests(Base):
    def vote(self, builder="c5", names=None):
        return shadow.judges_for(builder, names or PANEL, SEED, "k", root=self.root)

    def test_normal_case_twelve_votes_seat_one_agent_per_helper_and_rotate_inside_each_helper(self):
        seats = {}
        for _ in range(12):
            roles = self.vote()
            drawn = list(roles.judges)  # the author is of helper vibe, so two other helpers sit and there is no reserve
            self.assertEqual({PLAT[n] for n in drawn}, {"claude-code", "opencode"}, drawn)  # one agent per helper
            self.assertFalse(roles.by_agent)
            seats.update({n: seats.get(n, 0) + 1 for n in drawn})
        self.assertEqual(set(seats), {r.name for r in A + B}, seats)  # every agent sat: not the same agent of a helper in every vote
        self.assertLessEqual(max(seats.values()) - min(seats.values()), 1, seats)
        self.assertFalse([l for l in self.said if "helpers short" in l])

    def test_the_author_agent_never_judges_its_own_work(self):
        self.bench(B + C)
        for _ in range(8):
            roles = self.vote(builder="a1")
            self.assertNotIn("a1", (*roles.judges, roles.reserve))

    def test_short_case_a_vote_seats_two_agents_of_one_helper_and_says_so(self):
        self.bench(A + B)
        seen = set()
        for _ in range(8):
            roles = self.vote()
            self.assertTrue(roles.by_agent, roles)
            self.assertEqual({PLAT[j] for j in roles.judges}, {"vibe"}, roles)
            self.assertEqual(len(set(roles.judges)), 2)
            seen |= set(roles.judges)
        self.assertEqual(seen, {"c1", "c2", "c3", "c4"})  # the four free agents of the panel take turns
        self.assertTrue(any("helpers short: 1 helper free for 2 seats, drawing by agent" in l for l in self.said), self.said)

    def test_short_case_back_to_normal_when_a_helper_returns(self):
        self.bench(A + B, until=600)
        self.assertTrue(self.vote().by_agent)
        with mock.patch.object(roleseats.time, "time", return_value=self.t + 900):
            roles = self.vote()
        self.assertFalse(roles.by_agent)
        self.assertGreaterEqual(len({PLAT[n] for n in roles.judges}), 2)

    def test_short_case_with_the_author_helper_free_sits_its_other_agents_never_the_author(self):
        self.bench(B + C)
        for _ in range(6):
            roles = self.vote(builder="a1")
            self.assertEqual(set((*roles.judges, roles.reserve)) - {None}, {"a2", "a3"}, roles)

    def test_a_pair_of_one_helper_and_one_model_needs_both_yes_and_a_pair_of_two_models_does_not(self):
        self.bench(A + B)
        roleseats.mark_out(self.root, "c3", until=self.t + 7200, now=self.t)
        roleseats.mark_out(self.root, "c4", until=self.t + 7200, now=self.t)
        roles = self.vote()  # only c1 and c2 are free: one helper, one model
        self.assertEqual(set(roles.judges), {"c1", "c2"})
        self.assertTrue(roles.same_platform)
        self.setUp()
        self.bench(A + B)
        roleseats.mark_out(self.root, "c2", until=self.t + 7200, now=self.t)
        roleseats.mark_out(self.root, "c4", until=self.t + 7200, now=self.t)
        roles2 = self.vote()  # c1 (m1) and c3 (m2)
        self.assertEqual(set(roles2.judges), {"c1", "c3"})
        self.assertFalse(roles2.same_platform)

    def test_the_tie_break_is_skipped_only_for_a_pair_of_one_helper_and_one_model(self):
        ok = panel.Verdict(panel.ACCEPT, ("ok",), "fine")
        no = panel.Verdict(panel.REJECT, ("scope",), "bad")
        asked = []
        ask = lambda r: asked.append(r) or ok  # noqa: E731
        same = panel.Roles("c5", ("c1", "c2"), False, "a1", same_platform=True)
        self.assertEqual(panelstep._tiebreak(same, ok, no, "Q-1", ask, lambda *a: None)[1:], (ok, no))
        self.assertEqual(asked, [])
        other = panel.Roles("c5", ("c1", "c3"), False, "a1", same_platform=False)
        panelstep._tiebreak(other, ok, no, "Q-1", ask, lambda *a: None)
        self.assertEqual(len(asked), 1)

    def test_the_fallback_draws_agents_and_the_no_seat_line_says_agents_or_helpers(self):
        for n in ROWS:
            if n.name not in ("c1", "c3"):
                roleseats.mark_out(self.root, n.name, until=self.t + 7200, now=self.t)
        got = shadow.judges_fallback(self.root, "c5", PANEL, "k")
        self.assertEqual(set(got.judges), {"c1", "c3"})
        roleseats.mark_out(self.root, "c3", until=self.t + 7200, now=self.t)
        text = shadow.no_seat_text(self.root, "c5", PANEL)
        self.assertIn("1 agent", text)
        self.assertIn("1 helper", text)
        self.assertNotIn("platform", text)
        self.assertNotIn("platform", panelstep._CAUSE_TEXT["no_seat"])

    def test_a_silent_judge_is_replaced_by_a_free_agent_of_its_own_helper_when_no_other_helper_is_free(self):
        roles = panel.Roles("c5", ("c1", "c2"), False, None)
        for n in ROWS:
            if n.name not in ("c1", "c2", "c3"):
                roleseats.mark_out(self.root, n.name, until=self.t + 7200, now=self.t)
        self.assertEqual(shadow.reseat_fallback(self.root, "c5", PANEL, roles, "c1"), "c3")


class AmendmentVoteTests(Base):
    """E38-44: seven amendment votes failed with `the panel cannot judge` when only agents of one helper were free."""

    def setUp(self):
        super().setUp()
        self.voted = None
        self.asked = []

        def record_vote(root, aid, judges, texts, nonce, today=None, now=None, send=None, same_platform_ok=False):
            checked = amend.check_judges(judges, same_platform_ok)  # the real floor
            verdicts = [panel.parse_verdict(t, nonce) for t in texts]
            self.voted = (checked, amend.decide_vote(verdicts)[0])
            return {"id": aid, "status": amend.ACCEPTED if self.voted[1] else amend.REFUSED}

        for p in (mock.patch.object(amend, "stopped", lambda root: False),
                  mock.patch.object(amend, "show", lambda root, aid: {"id": aid, "status": amend.OPEN}),
                  mock.patch.object(amend, "_judge_prompt", lambda record, nonce: "Judge.\nNonce: " + nonce),
                  mock.patch.object(amend, "record_vote", record_vote),
                  mock.patch.object(amendvote, "_shadow", lambda root: True)):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, root, name, prompt):
        self.asked.append(name)
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return f"{panel.TAG} {nonce} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})

    def test_three_free_agents_of_one_helper_decide_an_amendment_when_no_other_helper_is_free(self):
        self.bench(A + B)
        roleseats.mark_out(self.root, "c4", until=self.t + 7200, now=self.t)  # free: c1, c2, c3 (the author is c5)
        got = amendvote.start_vote(self.root, "A-0003", "c5", PANEL, run=self.ask, today="2026-12-26", out=lambda *a: None)
        self.assertEqual(got["status"], amend.ACCEPTED)
        judges = [n for n, _p in self.voted[0]]
        self.assertEqual(len(set(judges)), 2)
        self.assertTrue(set(judges) <= {"c1", "c2", "c3"}, judges)
        self.assertNotIn("c5", judges)  # never the writer of the work

    def test_one_reject_of_two_agents_of_one_helper_refuses_it(self):
        self.bench(A + B)
        seen = []

        def one_no(root, name, prompt):
            seen.append(name)
            bad = len(seen) == 1  # the first judge rejects, the second accepts
            return f"{panel.TAG} {prompt.rsplit('Nonce: ', 1)[1].strip()} " + json.dumps(
                {"verdict": "reject" if bad else "accept", "codes": ["scope"] if bad else ["ok"], "line": "x"})
        got = amendvote.start_vote(self.root, "A-0003", "c5", PANEL, run=one_no, today="2026-12-26", out=lambda *a: None)
        self.assertEqual(got["status"], amend.REFUSED)

    def test_the_hand_run_floor_of_two_platforms_stays(self):
        with self.assertRaises(amend.AmendError):
            amend.check_judges([["c1", "vibe"], ["c2", "vibe"]])
        self.assertEqual(len(amend.check_judges([["c1", "vibe"], ["c2", "vibe"]], True)), 2)


if __name__ == "__main__":
    unittest.main()
