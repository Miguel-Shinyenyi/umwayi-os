"""G-0712a (owner order 2026-12-26): in the SHORT case helper diversity wins. For every seat of a vote: (1) an agent of a helper not yet seated in
this vote (least recently used agent of it), (2) else another agent of a seated helper, (3) never the author, never one agent twice in a vote;
the agent that held the seat last sits only when it is the best left. Fakes only: a scratch root, three helpers with 3 agents each."""
import unittest
from unittest import mock

from deploy import shadow
from tests.test_g0710s1_agent_rotation import Base as S1Base, PLAT as _PLAT
from types import SimpleNamespace
from umwayi import agents, panel, roleseats, rolerotation

SEED = "ab" * 8


def row(name, platform):
    return SimpleNamespace(name=name, platform=platform, provider=None, model=name, models=(), aliases=(), kinds=None, writes=False)


A = [row(f"a{i}", "claude-code") for i in (1, 2, 3)]
B = [row(f"b{i}", "opencode") for i in (1, 2, 3)]
C = [row(f"c{i}", "vibe") for i in (1, 2, 3)]
ROWS = A + B + C
PLAT = {r.name: r.platform for r in ROWS}
NAMES = [r.name for r in ROWS]


class Base(S1Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(agents, "load", return_value=ROWS),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names])):
            p.start()
            self.addCleanup(p.stop)

    def vote(self, builder="c3"):
        return shadow.judges_for(builder, NAMES, SEED, "k", root=self.root)

    def helpers(self, roles):
        return [PLAT[n] for n in (*roles.judges, roles.reserve) if n]


class PickTests(unittest.TestCase):
    MEMBERS = [("a1", "claude-code"), ("a2", "claude-code"), ("b2", "opencode")]

    def test_a_helper_not_yet_seated_goes_before_the_agent_that_held_the_seat_last(self):
        # the author b1 is of opencode; judge2 was held last by b2, the only free agent of the author's helper
        roles = panel.pick(SEED, "k", "b1", "opencode", self.MEMBERS, last_agents={"judge1": "a1", "judge2": "b2"})
        self.assertEqual(set(roles.judges) & {"b2"}, {"b2"}, roles)
        self.assertEqual(len(set(roles.judges) & {"a1", "a2"}), 1, roles)
        self.assertTrue(roles.by_agent)
        self.assertIn("judge2", roles.repeats)  # the last holder sits again: diversity won over the repeat

    def test_with_one_helper_left_two_of_its_agents_sit_never_the_same_twice(self):
        roles = panel.pick(SEED, "k", "b1", "opencode", self.MEMBERS[:2], last_agents={"judge1": "a1"})
        self.assertEqual(set(roles.judges), {"a1", "a2"})

    def test_the_author_helper_comes_after_another_helper(self):
        members = [("a1", "claude-code"), ("b2", "opencode"), ("b3", "opencode")]
        roles = panel.pick(SEED, "k", "b1", "opencode", members)
        self.assertIn("a1", roles.judges)
        self.assertTrue(roles.same_helper)


class SeatTests(Base):
    def test_two_free_helpers_seat_one_agent_each_and_the_agents_spread(self):
        self.bench([r for r in C])
        seen, spread = [], {}
        for _ in range(12):
            roles = self.vote("c3")
            self.assertEqual({PLAT[n] for n in roles.judges}, {"claude-code", "opencode"}, roles)
            for n in roles.judges:
                spread[n] = spread.get(n, 0) + 1
        self.assertEqual(set(spread), {r.name for r in A + B}, spread)
        self.assertLessEqual(max(spread.values()) - min(spread.values()), 1, spread)

    def test_two_helpers_free_for_three_seats_never_two_agents_of_one_helper_while_the_other_has_a_free_agent(self):
        self.bench(B)
        for _ in range(12):  # author c3: free A (3 agents) and the author's own two siblings c1, c2
            roles = self.vote("c3")
            self.assertEqual(len({PLAT[n] for n in roles.judges}), 2, roles)

    def test_only_one_other_helper_free_two_of_its_agents_sit_and_the_third_is_the_reserve(self):
        self.bench(B + [C[0], C[1]])
        seen = set()
        for _ in range(9):
            roles = self.vote("c3")
            self.assertEqual({PLAT[n] for n in roles.judges}, {"claude-code"}, roles)
            self.assertEqual(len(set(roles.judges)), 2)
            seen |= {*roles.judges, roles.reserve}
        self.assertEqual(seen, {"a1", "a2", "a3"})  # three free agents all seat, so the draw has nothing left to spread

    def test_a_third_helper_returns_and_the_next_draw_is_helper_diverse_again(self):
        self.bench(B + [C[0], C[1]], until=600)
        self.assertTrue(self.vote("c3").by_agent)
        with mock.patch.object(roleseats.time, "time", return_value=self.t + 900):
            roles = self.vote("c3")
        self.assertFalse(roles.by_agent)
        self.assertEqual(len({PLAT[n] for n in roles.judges}), 2, roles)
        self.assertNotEqual(PLAT[roles.judges[0]], PLAT[roles.judges[1]])

    def test_the_reseat_fallback_takes_a_helper_not_yet_seated_before_a_sibling_agent(self):
        roles = panel.Roles("c3", ("a1", "a2"), False, None)
        got = shadow.reseat_fallback(self.root, "c3", NAMES, roles, "a2")
        self.assertNotEqual(PLAT[got], "claude-code", got)  # a3 is a sibling of the seated a1; any other helper goes first

    def test_the_fallback_pair_is_of_two_helpers_when_two_are_free(self):
        for r in ROWS:
            if r.name not in ("a1", "a2", "b1"):
                roleseats.mark_out(self.root, r.name, until=self.t + 7200, now=self.t)
        got = shadow.judges_fallback(self.root, "c3", NAMES, "k")
        self.assertEqual({PLAT[n] for n in got.judges}, {"claude-code", "opencode"})

    def test_a_limit_swap_takes_another_helper_before_any_sibling_agent(self):
        rolerotation.mark_used(self.root, "builder", ["opencode"], ["b1"])  # the sibling a2 is the least recently used agent
        ordered = roleseats.swap_order(self.root, "builder", ["a1", "a2", "b1"], PLAT.get, "a1")
        self.assertEqual(ordered, ["b1", "a2"])


if __name__ == "__main__":
    unittest.main()
