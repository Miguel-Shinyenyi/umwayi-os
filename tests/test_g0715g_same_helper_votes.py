"""G-0715g (guide G-0404 ask 5, queue Q-1576): the slice end line says how many votes had two agents of ONE helper and how many of them ended
with both yes. A split, a reject or a silent judge is no yes: the vote waits. Fakes only: a planted root and a planted helper table."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgelog, judgeslice, panelstep, shadow
from tests.test_g0705k_quorum_fallback import BUILDER, GUIDE, SPARE, VIBE, Base
from umwayi import panel

YES = panel.Verdict("accept", ("ok",), "fine")
NO = panel.Verdict("reject", ("scope",), "no")
LINE = "Same helper votes: %d (two agents of one helper sat): both yes %d, split or silent %d (a split is a wait, never a yes)."


class Pairs(Base):
    def vote(self, first, second, names=(GUIDE, SPARE)):
        log = judgelog.JudgeLog(lambda line: None)
        log.root = self.root
        log.asks = 2
        log.last = dict(zip(names, (first, second)))
        log.summary("goal G-1")

    def tallies(self):
        return judgeslice.tallies(self.root)

    def test_two_agents_of_one_helper_with_both_yes_count_as_a_pair_and_a_yes(self):
        self.vote(YES, YES)
        self.assertEqual((self.tallies().get("helper_pair"), self.tallies().get("helper_yes")), (1, 1))

    def test_a_split_a_reject_and_a_silent_judge_count_as_a_pair_and_no_yes(self):
        for first, second in ((YES, NO), (NO, YES), (NO, NO), (YES, None)):
            self.vote(first, second)
        self.assertEqual((self.tallies().get("helper_pair"), self.tallies().get("helper_yes")), (4, None))

    def test_two_helpers_count_as_no_pair(self):
        self.vote(YES, YES, names=(GUIDE, VIBE))
        self.assertEqual(self.tallies(), {})

    def test_the_slice_end_line_says_both_counts(self):
        self.vote(YES, YES)
        self.vote(YES, NO)
        d = driver.Driver.__new__(driver.Driver)
        d.same_platform_votes = d.vote_asks = d.vote_count = 0
        d._loop_total, d.root = 0, self.root
        d.p = mock.Mock(lanes=False, loops=1)
        self.assertIn(LINE % (2, 1, 1), d.slice_end_lines())

    def test_with_no_such_vote_the_line_says_zero_not_nothing(self):
        d = driver.Driver.__new__(driver.Driver)
        d.same_platform_votes = d.vote_asks = d.vote_count = 0
        d._loop_total, d.root = 0, self.root
        d.p = mock.Mock(lanes=False, loops=1)
        self.assertIn(LINE % (0, 0, 0), d.slice_end_lines())

    def test_a_split_of_two_agents_of_one_helper_and_one_model_is_a_wait_never_a_yes(self):
        roles = panel.Roles(BUILDER, (GUIDE, SPARE), reserve="u-reserve", same_platform=True, by_agent=True)
        asked = []
        got = panelstep._tiebreak(roles, YES, NO, "Q-1", lambda r: asked.append(r) or YES, lambda line: None)
        self.assertEqual(got, (roles, YES, NO))
        self.assertEqual(asked, [])
        self.assertNotEqual(panel.decide(YES, NO, 1)[0], panel.MERGE)
        self.assertNotEqual(panel.decide(YES, NO, 2)[0], panel.MERGE)


if __name__ == "__main__":
    unittest.main()
