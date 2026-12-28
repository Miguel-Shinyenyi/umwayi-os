"""G-0538 (Modal run e2e17: two plans waited, the panel step ran and approved neither, and the log said nothing).
Proven mechanism: the plans phase of `Driver.vote_waiting` read the guide of the goal record and skipped the plan with a silent `continue`
when `seated(guide)` was False, that is when the guide's helper is not the helper of one of the panel NAMES (u-agy, u-cursor, a second guide).
(1) Every skip of a waiting plan, pull request or queue row now says one fixed line with the id and a word. (2) An author whose helper is
not on the panel names is no reason to skip: only the author's own helper sits out. (3) A plan made by a swapped guide names that agent
(`goalstate.planner_of`); it and the guide of the goal record both sit out of the vote."""
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, notify, panelstep, rootstate, shadow, votepool
from tests import test_deploy_driver as base
from umwayi import goalstate as gs, logbook

PLAT = {"u-guide": "claude-code", "u-muse": "muse", "u-opencode": "opencode", "u-agy": "cursor", "u-cursor": "cursor",
        "u-nobody": None, "u-codex": "codex"}
NAMES = ("u-guide", "u-muse", "u-opencode")


class Wired(base.Case):
    guide = "u-agy"
    planner = None

    def setUp(self):
        super().setUp()
        # Two plan votes run side by side by default (deploy/votepool.py), so `plan` was called in a racing order. One worker keeps the order.
        self.d = self.driver(dataclasses.replace(base.PROJECT, panel=NAMES), environ={notify.TOPIC_ENV: base.TOPIC, votepool.ENV: "1"})
        self.home.mkdir(parents=True, exist_ok=True)
        self.plans = ["G-0059", "G-0060"]
        state = lambda *a, **k: rootstate.RootState(False, 0, (), {}, tuple(self.plans), {})  # noqa: E731
        for p in (mock.patch.object(rootstate, "read", state),
                  mock.patch.object(gs, "read_goal", lambda root, goal: {"guide": self.guide}),
                  mock.patch.object(gs, "planner_of", lambda root, goal: self.planner),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                  mock.patch.object(shadow, "settle", lambda root, file: 0),
                  mock.patch.object(self.d, "panel_ok", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.asked = []

    def plan(self, root, goal, guide, names, **kw):
        self.asked.append((goal, guide, kw.get("also")))
        return "owner"

    def run_plans(self):
        self.d.reset_vote_clock()
        self.d.vote_waiting(plan=self.plan, phase="first")
        return [line for line in self.out if line.startswith("Panel skipped")]


class MechanismTests(Wired):
    def test_the_old_check_fails_for_a_guide_of_a_helper_with_no_panel_name(self):
        self.assertFalse(self.d.seated("u-agy"))  # the exact old skip: shadow.seat_of finds no panel name of that helper
        self.assertTrue(self.d.author_ok("u-agy"))  # judges_for leaves out only the author's own helper

    def test_a_plan_of_such_a_guide_is_voted_on(self):
        self.assertEqual(self.run_plans(), [])
        self.assertEqual([a[:2] for a in self.asked], [("G-0060", "u-agy"), ("G-0059", "u-agy")])
        self.assertIn("Panel plan G-0060: owner.", self.out)

    def test_a_guide_of_no_known_helper_is_skipped_with_a_fixed_word(self):
        self.guide = "u-nobody"
        self.assertEqual(self.run_plans(), ["Panel skipped plan G-0060: author_unknown.", "Panel skipped plan G-0059: author_unknown."])
        self.assertEqual(self.asked, [])

    def test_a_guide_of_a_helper_that_is_no_panel_platform_is_skipped_with_a_fixed_word(self):
        PLAT["u-weird"] = "no-such-helper"
        self.guide = "u-weird"
        self.assertEqual(self.run_plans(), ["Panel skipped plan G-0060: author_unknown.", "Panel skipped plan G-0059: author_unknown."])


class SkipLineTests(Wired):
    def test_the_cap_says_plan_cap_once_per_slice(self):
        self.plans = ["G-0050", "G-0051", "G-0052", "G-0053"]
        self.assertEqual(self.run_plans(), ["Panel skipped plan G-0050: plan_cap."])
        self.d.skip_say("plan", "G-0050", "plan_cap")  # the same item and slice: no second line
        self.assertEqual(len([l for l in self.out if "G-0050: plan_cap" in l]), 1)

    def test_a_plan_with_a_kept_vote_says_already_voted(self):
        shadow.append_row(self.d.home / driver.SHADOW_FILE, {"id": "plan:G-0059", "class": "plan"})
        self.assertEqual(self.run_plans(), ["Panel skipped plan G-0059: already_voted."])

    def test_the_vote_time_used_up_says_vote_time_for_each_plan_left(self):
        self.d.mono = lambda: 10 ** 6
        self.d._vote_t0 = 0
        self.assertEqual(self.run_plans(), [])  # the clock restarts at the first ask of the slice
        self.d.reset_vote_clock()
        self.d._vote_t0 = -10 ** 7
        with mock.patch.object(self.d, "vote_time_ok", return_value=False):
            self.out.clear()
            self.d.vote_waiting(plan=self.plan, phase="first")
        self.assertIn("Panel skipped plan G-0060: vote_time.", self.out)
        self.assertIn("Panel skipped plan G-0059: vote_time.", self.out)

    def test_the_queue_rows_say_why_when_the_panel_takes_none(self):
        rows = [mock.Mock(id="Q-0001"), mock.Mock(id="Q-0002")]
        d = self.d
        with mock.patch("umwayi.queuedecide.candidates", lambda root, n: rows), mock.patch("umwayi.queuedecide.enabled", lambda e: True):
            d.queue_skips("queue_later")
        self.assertEqual([l for l in self.out if l.startswith("Panel skipped queue")],
                         ["Panel skipped queue Q-0001: queue_later.", "Panel skipped queue Q-0002: queue_later."])


class SwappedGuideTests(Wired):
    def test_the_agent_that_made_the_plan_is_the_author_and_the_goal_guide_sits_out_too(self):
        self.guide, self.planner = "u-guide", "u-agy"
        self.run_plans()
        self.assertEqual(self.asked[0], ("G-0060", "u-agy", ("u-guide",)))

    def test_no_second_name_when_the_guide_was_not_swapped(self):
        self.guide, self.planner = "u-agy", "u-agy"
        self.run_plans()
        self.assertEqual(self.asked[0], ("G-0060", "u-agy", None))

    def test_the_judges_are_of_neither_helper(self):
        self.guide, self.planner = "u-guide", "u-agy"
        names = panelstep.sit_out("/x", ["u-guide", "u-muse", "u-opencode", "u-codex"], "u-agy", ("u-guide",))
        self.assertEqual(names, ["u-muse", "u-opencode", "u-codex"])
        # a panel that would be left with no panel keeps every name
        self.assertEqual(panelstep.sit_out("/x", ["u-guide", "u-muse"], "u-agy", ("u-guide",)), ["u-guide", "u-muse"])

    def test_the_real_judges_never_include_the_swapped_out_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            for n in range(12):
                names = panelstep.sit_out(tmp, ["u-guide", "u-muse", "u-opencode", "u-codex"], "u-agy", ("u-guide",))
                roles = shadow.judges_for("u-agy", names, f"{n:016x}", "plan G-0059", root=tmp)
                self.assertNotIn("u-guide", roles.judges)
                self.assertNotIn("u-agy", roles.judges)


class PlannerRecordTests(unittest.TestCase):
    def test_planner_of_reads_the_agent_of_the_planned_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(gs.planner_of(root, "G-0059"))
            logbook.append(root, gs.planned_entry("2026-12-23", "G-0059", "u-agy", 3, 30, 200, "ab12cd34"))
            self.assertEqual(gs.planner_of(root, "G-0059"), "u-agy")
            self.assertIsNone(gs.planner_of(root, "G-0060"))


if __name__ == "__main__":
    unittest.main()
