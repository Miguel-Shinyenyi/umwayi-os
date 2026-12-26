"""G-0690i (guide row G-0396 asks 2 and 3).

Ask 2: a tester answer with no `checks` key is the named fault `tester_no_checks` (a counted failed try, tester), not a pass, not
`result_unparsed`. A task with no checks by plan is a different case and is not named.
Ask 3: the rule check of tests/goal/wholesupport.py reads the planted rules text by pattern. One test loads the real rules engine
(`umwayi.rules`) on the same text and the two agree on every planted case that has a matching rule; the layouts the pattern
misses are pinned here and listed in docs-parts/known-limits/rule-check-by-pattern.md."""
import unittest

from tests.goal import runsupport as rs
from tests.goal import wholesupport as ws
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalpacket as gp, rules
from umwayi.errors import UmwayiError

NONCE = "0123456789abcdef"


def result_line(body):
    import json
    return "UMWAYI-RESULT " + NONCE + " " + json.dumps(body)


class PureTests(unittest.TestCase):
    def test_a_cause_row_names_the_fault_as_a_failed_tester_try(self):
        self.assertEqual(gp.reason_for("tester_no_checks"), ("failed", "tester"))

    def test_no_checks_key_or_empty_list_is_the_fault_when_the_task_has_checks(self):
        for body in ({}, {"checks": []}, {"checks": None}):
            self.assertTrue(gp.tester_no_checks(result_line(body), NONCE, 2), body)

    def test_a_task_with_no_checks_by_plan_is_not_the_fault(self):
        self.assertFalse(gp.tester_no_checks(result_line({}), NONCE, 0))
        self.assertFalse(gp.tester_no_checks(result_line({"checks": []}), NONCE, 0))

    def test_other_shape_faults_and_good_answers_are_not_the_fault(self):
        good = {"checks": [{"n": 1, "verdict": "pass", "evidence": "Looked at check 1 closely."}]}
        self.assertFalse(gp.tester_no_checks(result_line(good), NONCE, 1))
        self.assertFalse(gp.tester_no_checks(result_line({"checks": [{"n": 9}]}), NONCE, 1))
        self.assertFalse(gp.tester_no_checks("no result line at all", NONCE, 1))
        self.assertFalse(gp.tester_no_checks(result_line({}), "fedcba9876543210", 1))


class RunTests(FixCase):
    def test_a_tester_with_no_checks_key_fails_the_try_by_name(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2},
                                       {"steps": [{"result": "UMWAYI-RESULT", "body": {}}], "spend": 1}])
        # old code: needs owner (unclear), cause result_unparsed
        self.assertEqual((out.state, out.reason, out.word), ("failed", "tester", "tester_no_checks"), out)

    def test_the_fault_is_a_counted_failed_fix_try_bounded_by_the_cap(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2},
                                       {"steps": [{"result": "UMWAYI-RESULT", "body": {"checks": []}}], "spend": 1}])
        self.assertEqual(out.word, "tester_no_checks")
        self.assertIn(out.state, gf_states())

    def test_a_good_tester_answer_still_goes_on(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.state, "in review")


def gf_states():
    from umwayi import goalfix
    return goalfix.FIX_STATES


class ScenarioTests(unittest.TestCase):
    """The scenario style of tests/test_shadow_person_scenario.py: the helper names the tester step for a script with no checks."""

    def setUp(self):
        self.world = ws.GoalWorld()
        self.addCleanup(self.world.cleanup)

    def script(self, tester):
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1), tester=tester, check=ws.check_steps())

    def test_a_tester_script_with_no_checks_key_names_the_tester_step(self):
        self.script([{"result": "UMWAYI-RESULT", "body": {}}])
        self.assertEqual(ws.person_needed(self.world), "tester")  # old helper: None (passed)
        with self.assertRaises(AssertionError) as cm:
            ws.assert_nobody_needed(self.world)
        self.assertIn("tester step", str(cm.exception))

    def test_an_empty_checks_list_names_the_tester_step_and_a_good_script_does_not(self):
        self.script([{"result": "UMWAYI-RESULT", "body": {"checks": []}}])
        self.assertEqual(ws.person_needed(self.world), "tester")
        self.script(ws.tester_steps())
        self.assertIsNone(ws.person_needed(self.world))


ASK_PUBLISH = ("  - id: w-publish\n    title: publish asks\n    text: Ask.\n    verdict: ask\n    matchers:\n      type: goal_publish\n")
ASK_MERGE = ("  - id: w-merge\n    title: merge waits\n    text: Owner.\n    verdict: ask\n    matchers:\n      type: goal_merge\n")
ASK_LIST = ("  - id: w-publish-list\n    title: publish asks\n    text: Ask.\n    verdict: Ask\n    matchers:\n      - type: goal_publish\n")
NO_PUBLISH = ("  - id: w-nopub\n    title: publish refused\n    text: No.\n    verdict: no\n    matchers:\n      type: goal_publish\n")
ASK_REPO = ("  - id: w-repo\n    title: publish asks for one repo\n    text: Ask.\n    verdict: ask\n    matchers:\n"
            "      type: goal_publish\n      repo: other/name\n")
YES_PUBLISH = ("  - id: w-yespub\n    title: publish allowed\n    text: Yes.\n    verdict: yes\n    matchers:\n      type: goal_publish\n")


class RulesEngineTests(unittest.TestCase):
    """Ask 3: the real engine (`umwayi.rules.load_rules` and `decide`) on the same planted text as the helper."""

    def setUp(self):
        self.world = ws.GoalWorld()
        self.addCleanup(self.world.cleanup)
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1), tester=ws.tester_steps(), check=ws.check_steps())

    def plant(self, extra):
        path = self.world.root / "rules.yaml"
        path.write_text(ws.RULES + extra, encoding="utf-8")
        return rules.load_rules(path)

    def engine_step(self, rl):
        """The step the engine says asks first through a rule that matches: publish, then merge, else None."""
        for step, kind in (("publish", "goal_publish"), ("merge", "goal_merge")):
            d = rules.decide(rl, {"type": kind})
            if d.answer == rules.ASK and d.rule_id is not None:
                return step
        return None

    def test_helper_and_engine_agree_on_every_planted_case_with_a_matching_rule(self):
        cases = {"": None, ASK_PUBLISH: "publish", ASK_MERGE: "merge", YES_PUBLISH: None,
                 ASK_PUBLISH + ASK_MERGE: "publish", YES_PUBLISH + ASK_PUBLISH: "publish"}
        for extra, step in cases.items():
            rl = self.plant(extra)
            self.assertEqual(self.engine_step(rl), step, extra)
            self.assertEqual(ws.person_needed(self.world), step, extra)

    def test_the_planted_layouts_the_pattern_misses_are_pinned(self):
        # 1. No rule at all for goal_publish or goal_merge: the engine answers Ask me first (no rule matches), the helper sees no ask rule.
        rl = self.plant("")
        self.assertEqual((rules.decide(rl, {"type": "goal_publish"}).answer, rules.decide(rl, {"type": "goal_publish"}).rule_id),
                         (rules.ASK, None))
        self.assertIsNone(ws.person_needed(self.world))
        # 2. A No rule: the engine refuses, a person is needed to change it, the helper reads only `ask`.
        rl = self.plant(NO_PUBLISH)
        self.assertEqual(rules.decide(rl, {"type": "goal_publish"}).answer, rules.NO)
        self.assertIsNone(ws.person_needed(self.world))
        # 4. The list form `matchers:` then `- type: ...` (the helper reads it, tests/test_shadow_person_scenario.py plants it): the real
        # engine refuses the whole rules file ("matchers must be a mapping"), so such a planted world is not a valid rules.yaml.
        path = self.world.root / "rules.yaml"
        path.write_text(ws.RULES + ASK_LIST, encoding="utf-8")
        with self.assertRaises(UmwayiError):
            rules.load_rules(path)
        self.assertEqual(ws.person_needed(self.world), "publish")
        # 3. An ask rule with a second matcher that the action lacks: the engine does not match it, the helper names publish.
        rl = self.plant(ASK_REPO)
        self.assertEqual(rules.decide(rl, {"type": "goal_publish"}).rule_id, None)
        self.assertEqual(ws.person_needed(self.world), "publish")


if __name__ == "__main__":
    unittest.main()
