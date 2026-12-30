"""n55 N3: the judge supply line shows what the standby hold costs the builders: `builder seats: N free, M after the standby hold of NAME`.
Said once for each change, and nothing while no hold is active. Fakes only (the fixture of n37)."""
import unittest

from deploy import judgesupply
from tests.test_n37_standby_judge_seat import Base
from umwayi import roleseats


class HoldCost(Base):
    def setUp(self):
        super().setUp()
        judgesupply._COST_SAID.clear()

    def test_the_line_names_the_seats_before_and_after_the_hold(self):
        before = len(roleseats._eligible(self.root, "builder", None, self.t + 5))  # noqa: SLF001
        line = judgesupply.cost_line(self.root, None, self.t + 5)
        self.assertEqual(line, f"Judge supply: builder seats: {before} free, {before - 3} after the standby hold of open-b, open-j1, open-j2")

    def test_it_is_said_once_and_again_only_on_a_change(self):
        said = []
        for _ in range(3):
            judgesupply.say_cost(self.root, said.append, None, self.t + 5)
        self.assertEqual(len(said), 1)
        roleseats.mark_out_shared(self.root, "codex-b", until=self.t + 7200, now=self.t, text="Individual quota reached. Resets in 1h.")
        judgesupply.say_cost(self.root, said.append, None, self.t + 5)
        self.assertEqual(len(said), 2, said)
        self.assertIn("after the standby hold of open-b, open-j1, open-j2", said[1])

    def test_no_hold_says_nothing_and_a_later_hold_is_said_again(self):
        said = []
        judgesupply.say_cost(self.root, said.append, None, self.t + 5)
        self.need = (False, set())
        judgesupply.say_cost(self.root, said.append, None, self.t + 5)
        self.assertEqual(len(said), 1)
        self.assertEqual(judgesupply.cost_line(self.root, None, self.t + 5), "")
        self.need = (True, {"claude-j"})
        judgesupply.say_cost(self.root, said.append, None, self.t + 5)
        self.assertEqual(len(said), 2)

    def test_the_switch_word_zero_says_nothing(self):
        self.assertEqual(judgesupply.cost_line(self.root, {roleseats.STANDBY_ENV: "0"}, self.t + 5), "")


if __name__ == "__main__":
    unittest.main()
