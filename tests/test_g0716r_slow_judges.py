"""G-0716r (E42-01, e2e42: outside judges were cut for slow_start after about 2 min 20 s and u-vibe twice): the draw ranks judges by their recorded slow starts."""
import json
from pathlib import Path
from unittest import mock

from deploy import shadow
from tests.test_g0713a_judge_roster import Base, PANEL3, PLAT, ROWS, SEED
from umwayi import agentresults


def record(root, agent, word="slow_start", role="judge"):
    agentresults.record(root, agent, role, word, 90, slice_stamp="s1")


class SlowJudges(Base):
    def claude_judge(self, key):
        roles = shadow.judges_for("c1", shadow.judge_roster(self.root, PANEL3), SEED, key, root=self.root)
        return [n for n in roles.judges if PLAT[n] == "claude-code"]

    def test_e42_01_slow_starters_sit_last_inside_their_helper(self):
        for n in ("a1", "a2", "a3"):
            record(self.root, n)
            record(self.root, n)
        seen = {tuple(self.claude_judge(f"k{i}")) for i in range(6)}
        self.assertNotIn(("a1",), seen)
        self.assertNotIn(("a2",), seen)
        self.assertNotIn(("a3",), seen)

    def test_e42_01_the_count_reads_judge_runs_only(self):
        record(self.root, "a1", role="builder")
        record(self.root, "a2", word="ok")
        record(self.root, "a3")
        self.assertEqual(agentresults.slow_starts(self.root), {"a3": 1})

    def test_e42_01_a_read_only_row_comes_before_another_with_the_same_count(self):
        members = [("a1", "claude-code"), ("a2", "claude-code")]
        record(self.root, "a1")
        record(self.root, "a2")
        with mock.patch.object(shadow, "read_only_names", return_value={"a2"}):
            order, used = shadow.rank_judges(self.root, members, {"a1": 3})
        self.assertEqual([n for n, _p in order], ["a2", "a1"])
        self.assertEqual(used["a1"], 4)

    def test_e42_01_no_slow_start_changes_nothing(self):
        members = [("a1", "claude-code"), ("a2", "claude-code")]
        self.assertEqual(shadow.rank_judges(self.root, members, {"a1": 3}), (members, {"a1": 3}))
