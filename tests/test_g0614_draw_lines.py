"""G-0614: the draw prints few lines. One skip line per draw for builders only, a repeat line once per slice, and wording that matches
what happened."""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep
from umwayi import rolerotation


def agent(name, minutes, platform="claude-code", writes=True, read_only=False):
    return SimpleNamespace(name=name, timeout_minutes=minutes, aliases=(), platform=platform, writes=writes, read_only=read_only)


class SkipLine(unittest.TestCase):
    def setUp(self):
        panelstep._FIT_SAID.clear()

    def fit(self, names, agents, need=68):
        said = []
        with mock.patch("umwayi.agents.load", return_value=agents):
            got = panelstep._fit_timeout("/x", names, need, said.append)
        return got, said

    def test_one_line_for_builders_only_and_no_duplicates(self):
        agents = [agent("b1", 10), agent("b2", 10), agent("good", 90), agent("guide", 10, writes=False, read_only=True)]
        got, said = self.fit(("b1", "b2", "guide", "b1", "good"), agents)
        self.assertEqual(said, ["Draw: skipped 2 builders: their timeout is under the 68 min this goal needs (b1, b2)"])  # G-0677u: wording changed on purpose, the old one read as if the builders had timed out
        self.assertEqual(got, ("guide", "good"))

    def test_the_same_result_is_said_once_per_slice(self):
        agents = [agent("b1", 10), agent("good", 90)]
        _g, first = self.fit(("b1", "good"), agents)
        _g, second = self.fit(("b1", "good"), agents)
        _g, other = self.fit(("b1", "good"), agents, need=90)
        self.assertEqual((len(first), len(second), len(other)), (1, 0, 1))

    def test_a_long_list_is_cut(self):
        agents = [agent(f"b{i}", 10) for i in range(9)] + [agent("good", 90)]
        _g, said = self.fit(tuple(a.name for a in agents), agents)
        self.assertEqual(said, ["Draw: skipped 9 builders: their timeout is under the 68 min this goal needs (b0, b1, b2, b3, b4, b5 and 3 more)"])  # G-0677u: same


class RepeatLine(unittest.TestCase):
    def setUp(self):
        rolerotation._SAID.clear()

    def test_said_once_for_each_role_and_name(self):
        said = []
        for _ in range(3):
            rolerotation.say_repeat(said.append, "u-copilot", "reserve")
        rolerotation.say_repeat(said.append, "u-copilot", "guide")
        self.assertEqual(said, [rolerotation.repeat_line("u-copilot", "reserve"), rolerotation.repeat_line("u-copilot", "guide")])

    def test_a_pool_of_one_reads_as_no_fault(self):
        said = []
        rolerotation.say_repeat(said.append, "u-guide", "guide", 1)
        self.assertEqual(said, ["Role rotation: one candidate for guide: u-guide."])


if __name__ == "__main__":
    unittest.main()
