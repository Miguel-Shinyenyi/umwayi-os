"""G-0509 (owner, 2026-12-23): the panel sets the UU limit of each task from the measured spend of past tasks.
Planted root, fake past tasks, the real `goal approve`; no network, no helper."""
import json
import unittest

from deploy import panelstep
from tests.test_panel_approves import Case
from umwayi import goalstate as gs, taskuu


class PureTests(unittest.TestCase):
    def test_size_classes(self):
        self.assertEqual([taskuu.size_class(n) for n in (0, 1, 3, 4, 8, 9, 30)], ["1-3", "1-3", "1-3", "4-8", "4-8", "9+", "9+"])

    def test_percentile_75_is_the_nearest_rank(self):
        self.assertEqual(taskuu.percentile([133, 143, 149]), 149)
        self.assertEqual(taskuu.percentile([10, 20, 30, 40]), 30)
        self.assertEqual(taskuu.percentile([5]), 5)

    def test_choose_floor_ceiling_and_minimum_sample(self):
        self.assertEqual(taskuu.MIN_SAMPLE, 5)
        self.assertEqual(taskuu.choose([200, 300, 300, 300], 120), 120, "four tasks are too few: the floor")
        self.assertEqual(taskuu.choose([133, 143, 149, 140, 130], 120), 143)
        self.assertEqual(taskuu.choose([10, 20, 30, 40, 50], 120), 120, "never under the floor")
        self.assertEqual(taskuu.choose([900] * 5, 120), 600, "never over the per-run cap")
        self.assertEqual(taskuu.choose([900] * 5, 700), 700, "the floor wins over a lower ceiling")

    def test_only_measured_finished_tasks_count(self):
        ok = {"state": "merged", "dropped": False, "measured_uu": {"builder": 90, "tester": 40}}
        self.assertEqual(taskuu.measured_spend(ok), 130)
        self.assertEqual(taskuu.measured_spend(ok, "builder"), 90)
        self.assertIsNone(taskuu.measured_spend(dict(ok, measured_uu={"builder": 90, "tester": None})))
        self.assertEqual(taskuu.measured_spend(dict(ok, measured_uu={"builder": 90, "tester": 40, "check": None})), 130,
                         "an unmeasured check counts as 0")
        self.assertIsNone(taskuu.measured_spend(dict(ok, measured_uu={"builder": None, "tester": 40, "check": 5})))
        self.assertIsNone(taskuu.measured_spend(dict(ok, measured_uu={"check": None})))
        self.assertIsNone(taskuu.measured_spend(dict(ok, measured_uu=None)))
        self.assertIsNone(taskuu.measured_spend({"state": "merged", "dropped": False, "spent_uu": 99}), "declared spend")
        self.assertIsNone(taskuu.measured_spend(dict(ok, state="queued")))
        self.assertIsNone(taskuu.measured_spend(dict(ok, dropped=True)))

    def test_the_e2e_thirteen_numbers(self):
        """Goal PR cost lines: 149, 143 and 133 UU for tasks of 8 files, against 120. Three samples: the template stays."""
        self.assertEqual(taskuu.choose([149, 143, 133], 120), 120)
        self.assertEqual(taskuu.choose([149, 143, 133, 140, 130], 120), 143)


class PanelTests(Case):
    def setUp(self):
        super().setUp()
        self.allow("panel_approve")
        self.said = []

    def edit_task(self, goal, task, **kw):
        path = gs.goal_dir(self.root, goal) / f"{task}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(kw)
        path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")

    def past(self, spends, measured=True):
        goal = self.g_start(len(spends))
        self.assertEqual(self.g_approve(goal, goal_budget_uu=100 + 30 * len(spends)), 0, self.err)
        for i, uu in enumerate(spends, 1):
            self.edit_task(goal, f"T-{i:02d}", state="merged", **({"measured_uu": {"builder": uu}} if measured else {"spent_uu": uu}))
        return goal

    def approve(self, tasks=1):
        goal = self.g_start(tasks)
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append)
        return goal, ok

    def budgets(self, goal):
        return [gs.read_task(self.root, goal, t)["packet"]["budget_uu"] for t in gs.list_tasks(self.root, goal)]

    def test_each_task_takes_the_percentile_of_past_measured_tasks_and_the_logbook_line_says_so(self):
        self.past([133, 143, 149, 140, 130])
        goal, ok = self.approve(2)
        self.assertTrue(ok, self.said)
        self.assertEqual(self.budgets(goal), [143, 143])
        self.assertIn(f"Panel: task budget {goal} T-01 143 UU (percentile 75 of 5 past tasks of size class 1-3: 133, 143, 149, 140, 130)", self.said)
        self.assertEqual(gs.read_goal(self.root, goal)["goal_budget_uu"], 143 * 2 + gs.read_goal(self.root, goal)["plan_budget_uu"])

    def test_a_short_sample_uses_the_highest_measured_cost(self):
        """G-0643: four measured tasks are too few for the percentile, so the highest cost seen (300) is the budget, not the template 30."""
        self.past([300, 300, 300, 300])
        goal, ok = self.approve()
        self.assertTrue(ok, self.said)
        self.assertEqual(self.budgets(goal), [300])
        self.assertIn(f"Panel: task budget {goal} T-01 300 UU (the highest of 4 past tasks of any size class; 4 of size class 1-3, 5 are needed)",
                      self.said)

    def test_no_measured_task_uses_the_size_class_table(self):
        self.past([300], measured=False)  # a declared spend is no sample; it only gives the root an approved goal
        goal, ok = self.approve()
        self.assertTrue(ok, self.said)
        self.assertEqual(self.budgets(goal), [150])  # G-0681f: was the floor, 30
        self.assertIn(f"Panel: task budget {goal} T-01 150 UU (the size class table: no past task has a measured cost yet, class 1-3)",
                      self.said)

    def test_the_log_line_lists_at_most_five_numbers(self):
        self.assertEqual(taskuu.log_line("G", "T-01", 9, 7, "4-8", 1, [1, 2, 3, 4, 5, 6, 7]),
                         "Panel: task budget G T-01 9 UU (percentile 75 of 7 past tasks of size class 4-8: 1, 2, 3, 4, 5, ...)")

    def test_declared_spend_is_not_a_sample(self):
        self.past([300] * 5, measured=False)
        goal, ok = self.approve()
        self.assertEqual(self.budgets(goal), [150])  # G-0681f: a declared spend is no sample, so the size class table (1-3 files: 150 UU) gives the budget, not the floor of 30

    def test_the_plan_vote_text_shows_the_proposed_budgets(self):
        self.past([133, 143, 149, 140, 130])
        goal = self.g_start(2)
        text = panelstep._plan_text(str(self.root), goal)
        self.assertEqual(text.count("  proposed budget: 143 UU (floor 30 UU; 5 measured past tasks of size class 1-3)"), 2, text)

    def test_the_owners_given_task_budget_wins_in_goal_approve(self):
        self.past([133, 143, 149, 140, 130])
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, task_budget_uu=50, goal_budget_uu=200), 0, self.err)
        self.assertEqual(self.budgets(goal), [50])


if __name__ == "__main__":
    unittest.main()
