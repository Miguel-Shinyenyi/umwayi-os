"""G-0599 (Q-1293): the panel draw skips a builder or tester whose timeout_minutes is under 1.5 times the largest task,
before approval is asked. When every candidate would be skipped, nothing is skipped and the approval refuses as before."""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep


def agent(name, minutes, aliases=()):
    return SimpleNamespace(name=name, timeout_minutes=minutes, aliases=tuple(aliases), platform="claude-code", writes=True)


class FitTimeout(unittest.TestCase):
    def setUp(self):
        panelstep._FIT_SAID.clear()

    def run_fit(self, names, agents, need=68):
        said = []
        with mock.patch("umwayi.agents.load", return_value=agents):
            got = panelstep._fit_timeout("/x", names, need, said.append)
        return got, said

    def test_a_short_agent_is_skipped_with_one_line(self):
        got, said = self.run_fit(("a", "b", "c"), [agent("a", 60), agent("b", 90), agent("c", 68)])
        self.assertEqual(got, ("b", "c"))
        self.assertEqual(said, ["Draw: skipped 1 builders: their timeout is under the 68 min this goal needs (a)"])  # G-0614: one summary line; G-0677u: wording changed on purpose

    def test_all_short_keeps_today_behaviour(self):
        got, said = self.run_fit(("a", "b"), [agent("a", 60), agent("b", 30)])
        self.assertEqual(got, ("a", "b"))
        self.assertEqual(said, [])

    def test_none_short_and_unknown_names_stay(self):
        got, said = self.run_fit(("a", "zz"), [agent("a", 90)])
        self.assertEqual(got, ("a", "zz"))
        self.assertEqual(said, [])

    def test_an_alias_is_read_as_the_agent(self):
        got, said = self.run_fit(("old", "b"), [agent("a", 60, ("old",)), agent("b", 90)])
        self.assertEqual(got, ("b",))
        self.assertEqual(len(said), 1)

    def test_a_failed_read_changes_nothing(self):
        said = []
        with mock.patch("umwayi.agents.load", side_effect=OSError("x")):
            got = panelstep._fit_timeout("/x", ["a", "b"], 68, said.append)
        self.assertEqual(tuple(got), ("a", "b"))
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
