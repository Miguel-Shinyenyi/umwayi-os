"""A goal day that needed a person is named by step, and four planted faults each trip the helper (G-M0090-T-01)."""
import unittest

from tests.goal import wholesupport as ws


class PersonScenarioTests(unittest.TestCase):
    def setUp(self):
        self.world = ws.GoalWorld()
        self.addCleanup(self.world.cleanup)
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1), tester=ws.tester_steps(),
                          check=ws.check_steps())

    def assertNames(self, step):
        self.assertEqual(ws.person_needed(self.world), step)
        with self.assertRaises(AssertionError) as cm:
            ws.assert_nobody_needed(self.world)
        self.assertIn(f"{step} step", str(cm.exception))

    def test_clean_day_needs_nobody(self):
        self.assertIsNone(ws.person_needed(self.world))
        ws.assert_nobody_needed(self.world)

    def test_ask_first_for_publish_names_publish(self):
        rules = self.world.root / "rules.yaml"
        rules.write_text(rules.read_text(encoding="utf-8") + (
            "  - id: w-publish\n    title: publish asks\n    text: Ask.\n    verdict: ask\n"
            "    matchers:\n      type: goal_publish\n"), encoding="utf-8")
        self.assertNames("publish")

    def test_open_decision_row_names_queue(self):
        (self.world.root / "queue.md").write_text(
            "- Q-0001 DECISION open: may the goal go on? Needs your answer.\n", encoding="utf-8")
        self.assertNames("queue")

    def test_builder_exit_3_names_builder(self):
        steps = ws.builder_steps("G-0001", "T-01", 1)[:-1] + [{"exit": 3}]
        self.world.script(builder=steps, tester=ws.tester_steps(), check=ws.check_steps())
        self.assertNames("builder")

    def test_merge_waiting_for_owner_names_merge(self):
        rules = self.world.root / "rules.yaml"
        rules.write_text(rules.read_text(encoding="utf-8") + (
            "  - id: w-merge\n    title: merge waits\n    text: Owner.\n    verdict: ask\n"
            "    matchers:\n      type: goal_merge\n"), encoding="utf-8")
        self.assertNames("merge")

    def test_unanswered_queue_row_still_names_queue(self):
        (self.world.root / "queue.md").write_text(
            "| Q-0002 | DECISION | unanswered: may the goal go on? |\n", encoding="utf-8")
        self.assertNames("queue")

    def test_closed_and_answered_queue_rows_need_nobody(self):
        (self.world.root / "queue.md").write_text(
            "- Q-0001 DECISION closed: done\n- Q-0002 DECISION answered: yes\n", encoding="utf-8")
        self.assertIsNone(ws.person_needed(self.world))
        ws.assert_nobody_needed(self.world)

    def test_list_matcher_ask_for_publish_names_publish(self):
        rules = self.world.root / "rules.yaml"
        rules.write_text(rules.read_text(encoding="utf-8") + (
            "  - id: w-publish-list\n    title: publish asks\n    text: Ask.\n    verdict: Ask\n"
            "    matchers:\n      - type: goal_publish\n"), encoding="utf-8")
        self.assertNames("publish")

    def test_tester_and_check_verdicts_are_named(self):
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1), tester=ws.tester_steps(("fail",)),
                          check=ws.check_steps())
        self.assertNames("tester")
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1), tester=ws.tester_steps(),
                          check=ws.check_steps("reject"))
        self.assertNames("check")

    def test_no_tester_or_check_script_means_pass(self):
        self.world.script(builder=ws.builder_steps("G-0001", "T-01", 1))
        self.assertIsNone(ws.person_needed(self.world))


if __name__ == "__main__":
    unittest.main()
