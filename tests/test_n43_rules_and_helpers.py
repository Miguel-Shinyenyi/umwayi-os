"""N-43 (audit 5): R1 the rules fail open when rules.yaml is unreadable, empty or covers no agent_run rule; a parsed agent_run rule set still closes a
name it has no rule for. R2 a slow or refused agent is dropped only when two OTHER HELPERS remain. N1 the rules are parsed once for a list of names.
Fakes only: a scratch root, no helper, no network."""
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import shadow
from tests.test_g0713a_judge_roster import ROWS, Base
from umwayi import agentresults, agents, roleseats, rules

COVER = "rules:\n  - id: y\n    title: t\n    text: t\n    verdict: yes\n    matchers:\n      type: agent_run\n      agent: [a1, b3]\n"
OTHER = "rules:\n  - id: y\n    title: t\n    text: t\n    verdict: yes\n    matchers:\n      type: tool_read\n"


class Fail(Base):
    def setUp(self):
        super().setUp()
        rows = [NS(**vars(r), transport="cli") for r in ROWS]
        p = mock.patch.object(agents, "load", return_value=rows)
        p.start()
        self.addCleanup(p.stop)
        roleseats._RULES_SEEN.clear()

    def put(self, text):
        Path(self.root, "rules.yaml").write_text(text)

    def test_the_three_bad_files_fail_open_as_a_missing_file_does(self):
        for label, text in (("unreadable", "rules: [oops: not, valid\n"), ("empty", ""), ("no agent_run rule", OTHER)):
            self.put(text)
            self.assertTrue(roleseats.rule_open(self.root, "c1"), label)
            self.assertIsNone(roleseats.rule_state(self.root, "c1"), label)
            self.assertEqual(roleseats.rules_closed(self.root, ["a1", "c1"]), set(), label)

    def test_a_parsed_agent_run_rule_set_still_closes_a_name_with_no_rule(self):
        self.put(COVER)
        self.assertTrue(roleseats.rule_open(self.root, "a1"))
        self.assertFalse(roleseats.rule_open(self.root, "c1"))  # covered rule set, no rule for c1: closed
        self.assertEqual(roleseats.rules_closed(self.root, ["a1", "b3", "c1"]), {"c1"})

    def test_a_real_ask_or_no_rule_stays_closed(self):
        self.put(COVER + "  - id: n\n    title: t\n    text: t\n    verdict: no\n    matchers:\n      type: agent_run\n      agent: a1\n")
        self.assertFalse(roleseats.rule_open(self.root, "a1"))

    def test_the_rules_are_parsed_once_for_many_names_and_calls(self):
        self.put(COVER)
        names = [r.name for r in ROWS]
        with mock.patch.object(rules, "load_rules", wraps=rules.load_rules) as load:
            first = roleseats.rules_closed(self.root, names)
            roleseats.rules_closed(self.root, names)
            self.assertEqual(shadow.rule_closed(self.root, names), first)
            self.assertEqual(first, {n for n in names if not roleseats.rule_open(self.root, n)})
            self.assertEqual(load.call_count, 1)
            time.sleep(0.01)
            self.put(COVER.replace("[a1, b3]", "[a1, b3, c1]"))  # a changed file is read again
            self.assertNotIn("c1", roleseats.rules_closed(self.root, names))
            self.assertEqual(load.call_count, 2)


class Helpers(Base):
    def slow(self, name):
        agentresults.record(self.root, name, "judge", "slow_start", 90, slice_stamp="s1")

    def test_two_agents_of_one_helper_do_not_count_as_two_helpers(self):
        self.slow("c1")
        members = [("a1", "claude-code"), ("b1", "opencode"), ("b2", "opencode"), ("c1", "vibe")]
        order, _ = shadow.rank_judges(self.root, members, {}, skip_plat="claude-code")
        self.assertIn("c1", [n for n, _p in order])  # old code: two opencode agents count as two others, so vibe was dropped (a same-helper pair)
        self.assertEqual(order[-1][0], "c1")

    def test_the_e2e57_case(self):
        for n in ("c1",):
            self.slow(n)
        agentresults.record(self.root, "d1", "judge", "rule_refused", 2, slice_stamp="old")
        agentresults.record(self.root, "d2", "judge", "rule_refused", 2, slice_stamp="old")
        members = [("a1", "claude-code"), ("b3", "opencode"), ("c1", "vibe"), ("d1", "codex"), ("d2", "codex")]
        with mock.patch.object(agentresults, "slice_id", return_value="now"):
            order, _ = shadow.rank_judges(self.root, members, {}, skip_plat="claude-code")
        got = [n for n, _p in order]
        self.assertEqual(sorted(got), sorted(n for n, _p in members))  # nothing dropped: opencode and vibe are the only other helpers apart from the refused
        self.assertEqual(got.index("b3") < got.index("c1") < got.index("d1"), True)

    def test_two_other_helpers_still_drop_the_slow_agent(self):
        self.slow("c1")
        members = [("a1", "claude-code"), ("b1", "opencode"), ("c1", "vibe"), ("c2", "vibe"), ("d1", "codex")]
        order, _ = shadow.rank_judges(self.root, members, {}, skip_plat="claude-code")
        self.assertNotIn("c1", [n for n, _p in order])


if __name__ == "__main__":
    import unittest
    unittest.main()
