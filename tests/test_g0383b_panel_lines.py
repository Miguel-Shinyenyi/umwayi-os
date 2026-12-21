"""G-0383 (Q-1113, Q-1114): the panel's vote step says why it took no vote, and Boot says which plan waits.

Before this the vote step returned in silence for a stop, a cap or a panel that was too small, and Boot said only that a goal was
in play. Fakes only: no helper runs, no credit is spent, nothing is approved."""
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, driver, first_goal, rootstate, shadow
from tests import test_deploy_driver as base
from umwayi import goalstate as gs, panel

PANEL = ("a", "b", "c")
WAITING = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
QUIET = rootstate.RootState(False, 0, (), {}, (), {})


def nothing(*a, **kw):
    return None


class SkipLineTests(base.Case):
    def go(self, project, state=WAITING, **patches):
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        stack = [mock.patch.object(rootstate, "read", return_value=state),
                 mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"})]
        stack += [mock.patch.object(d, name, value) for name, value in patches.items()]
        for p in stack:
            p.start()
            self.addCleanup(p.stop)
        return d, d.vote_waiting(plan=nothing, answer=nothing)

    def lines(self):
        return [line for line in self.out if "no panel vote this slice" in line]

    def test_a_panel_that_is_too_small_says_so_when_a_plan_waits(self):
        self.go(base.PROJECT)
        self.assertEqual(self.lines(), ["Project toy: no panel vote this slice (panel too small)."])

    def test_a_stop_asked_says_so(self):
        d = self.driver(dataclasses.replace(base.PROJECT, panel=PANEL))
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / driver.STOP_FLAG).write_text("", encoding="utf-8")
        with mock.patch.object(rootstate, "read", return_value=WAITING):
            self.assertEqual(d.vote_waiting(plan=nothing, answer=nothing), 0)
        self.assertEqual(self.lines(), ["Project toy: no panel vote this slice (stop asked)."])

    def test_a_day_cap_that_is_reached_says_so(self):
        self.go(dataclasses.replace(base.PROJECT, panel=PANEL), over_cap=lambda: True)
        self.assertEqual(self.lines(), ["Project toy: no panel vote this slice (daily cap reached)."])

    def test_a_panel_that_is_no_panel_keeps_its_own_line_and_adds_no_second_one(self):
        with mock.patch.object(shadow, "panel_problem", return_value="not_three_agents"):
            self.go(dataclasses.replace(base.PROJECT, panel=PANEL))
        self.assertEqual(self.lines(), [])
        self.assertTrue([line for line in self.out if "the panel does nothing (not_three_agents)" in line])

    def test_a_quiet_slice_says_nothing(self):
        self.go(base.PROJECT, state=QUIET)
        self.go(dataclasses.replace(base.PROJECT, panel=PANEL), state=QUIET, over_cap=lambda: True)
        self.assertEqual(self.lines(), [])

    def test_a_task_that_needs_an_answer_counts_as_waiting(self):
        state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "needs owner"}, (), {})
        self.go(base.PROJECT, state=state)
        self.assertEqual(len(self.lines()), 1)

    def test_an_unreadable_root_stays_quiet(self):
        d = self.driver(base.PROJECT)
        with mock.patch.object(rootstate, "read", side_effect=OSError("x")):
            self.assertEqual(d.vote_waiting(plan=nothing, answer=nothing), 0)
        self.assertEqual(self.lines(), [])

    def test_the_decision_does_not_change_no_vote_is_taken_when_a_reason_holds(self):
        called = []
        d = self.driver(dataclasses.replace(base.PROJECT, panel=PANEL))
        self.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=WAITING), mock.patch.object(d, "over_cap", lambda: True):
            self.assertEqual(d.vote_waiting(plan=lambda *a, **kw: called.append("plan"), answer=nothing), 0)
        self.assertEqual(called, [])


class RowsNeededTests(unittest.TestCase):
    def row(self, cls, match):
        row = panel.vote_row(cls, "G-0007", None, "merge", None)
        row["match"] = match
        return row

    def test_the_count_is_what_is_missing_for_the_class(self):
        rows = [self.row("plan", True), self.row("plan", True), self.row("answer", True)]
        self.assertEqual(driver.rows_still_needed(rows, "plan", 3), 1)
        self.assertEqual(driver.rows_still_needed(rows, "answer", 3), 2)
        self.assertEqual(driver.rows_still_needed([], "plan", 3), 3)

    def test_an_unsettled_row_does_not_count_and_a_disagreeing_row_gives_none(self):
        self.assertEqual(driver.rows_still_needed([self.row("plan", None)], "plan", 3), 3)
        self.assertIsNone(driver.rows_still_needed([self.row("plan", False)], "plan", 3))

    def test_zero_needed_and_a_number_that_is_not_allowed(self):
        self.assertEqual(driver.rows_still_needed([], "plan", 0), 0)
        self.assertEqual(driver.rows_still_needed([], "plan", 99), panel.SHADOW_NEEDED)
        self.assertEqual(driver.rows_still_needed([], "plan", True), panel.SHADOW_NEEDED)


class RowsLineTests(base.Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(driver.Driver, "panel_ok", lambda self: True)  # the names a, b, c are no real panel
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_waiting_plan_says_how_many_rows_the_panel_still_needs(self):
        project = dataclasses.replace(base.PROJECT, panel=PANEL, panel_approves=True, panel_after=3)
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=WAITING), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
            d.vote_waiting(plan=nothing, answer=nothing)
        self.assertIn("Panel: the panel may approve alone after 3 more agreeing shadow rows (plan).", self.out)

    def test_a_project_whose_panel_does_not_act_says_no_such_line(self):
        d = self.driver(dataclasses.replace(base.PROJECT, panel=PANEL, panel_after=3))
        self.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=WAITING), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
            d.vote_waiting(plan=nothing, answer=nothing)
        self.assertFalse([line for line in self.out if "may approve alone" in line])

    def test_no_line_when_the_class_has_all_its_rows(self):
        project = dataclasses.replace(base.PROJECT, panel=PANEL, panel_approves=True, panel_after=1)
        d = self.driver(project)
        self.home.mkdir(parents=True, exist_ok=True)
        row = panel.vote_row("plan", "G-0006", None, "merge", None)
        row["match"] = True
        shadow.append_row(self.home / driver.SHADOW_FILE, row)
        with mock.patch.object(rootstate, "read", return_value=WAITING), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}):
            d.vote_waiting(plan=nothing, answer=nothing)
        self.assertFalse([line for line in self.out if "may approve alone" in line])


class BootWaitingPlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot-lines-")
        self.addCleanup(tmp.cleanup)
        self.root, self.out, self.calls = Path(tmp.name), [], []

    def kwargs(self, **over):
        kw = dict(root=self.root, project_id="toy", guides=("guide-a",), panel_approves=True, daily_cap_uu=300, spent_uu=0,
                  today="2026-12-20", environ={}, kill_stopped=False, stop_asked=False, out=self.out.append,
                  log=lambda *a: self.calls.append(("log", a)), run=lambda argv: self.calls.append(("start", argv)) or 0,
                  plannable=lambda root: 3, no_goal=lambda root: False, waiting_plan=lambda root: "G-M0004",
                  approve=lambda *a: self.calls.append(("approve", a)) or True)
        kw.update(over)
        return kw

    def test_a_waiting_plan_is_said_with_its_approve_line_and_the_rows_the_panel_needs(self):
        self.assertFalse(boot.step(**self.kwargs(rows_needed=2)))
        line = [x for x in self.out if x.startswith("Boot: goal G-M0004 waits for approval")]
        self.assertEqual(len(line), 1)
        self.assertIn(first_goal.approve_line("G-M0004"), line[0])
        self.assertIn("umwayi goal approve G-M0004 --builder NAME --tester NAME", line[0])
        self.assertTrue(line[0].endswith(", or the panel approves it after 2 agreeing shadow rows."))
        self.assertEqual(self.calls, [])  # nothing was started, approved or logged

    def test_no_rows_missing_says_the_next_vote_and_a_project_without_a_panel_says_no_panel_words(self):
        boot.step(**self.kwargs(rows_needed=0))
        self.assertTrue(self.out[-1].endswith(", or the panel approves it at its next vote."))
        self.out.clear()
        boot.step(**self.kwargs(panel_approves=False, rows_needed=2))
        self.assertNotIn("panel approves", self.out[-1])
        self.out.clear()
        boot.step(**self.kwargs(rows_needed=None))
        self.assertNotIn("panel approves", self.out[-1])

    def test_no_waiting_plan_adds_no_line(self):
        boot.step(**self.kwargs(waiting_plan=lambda root: None))
        self.assertFalse([x for x in self.out if "waits for approval" in x])

    def test_the_real_reader_finds_the_first_plan_that_waits_and_skips_the_rest(self):
        goals = {"G-1": {"stopped": True, "plan": {}}, "G-2": {"approved": True, "plan": {}}, "G-3": {"plan": None},
                 "G-4": {"plan": {"t": 1}}, "G-5": {"plan": {"t": 2}}}
        with mock.patch.object(gs, "list_goals", return_value=list(goals)), \
                mock.patch.object(gs, "read_goal", side_effect=lambda root, name: goals[name]):
            self.assertEqual(boot.waiting_plan_of(self.root), "G-4")
        with mock.patch.object(gs, "list_goals", side_effect=OSError("x")):
            self.assertIsNone(boot.waiting_plan_of(self.root))


class RouteCliTests(unittest.TestCase):
    """G-0383 (owner order): copilot and droid join the shuffle through `accept NAME`, never through an agent row. A route is no
    agent platform: an agents file that names one is refused, so the role lists of deploy/projects.json name agents only."""

    def test_an_agents_file_that_names_a_route_as_platform_is_refused_with_the_reason(self):
        from umwayi import agents
        for route in ("ollama",):  # G-0387: copilot and the route CLIs with a session shape are agent platforms now; ollama stays a route
            with tempfile.TemporaryDirectory() as d:
                text = "agents:\n  - name: u-%s\n    platform: %s\n    command: %s\n    workdir: %s\n" % (route, route, route, d)
                loaded, problems = agents.check_text(text, Path(d))
            self.assertIsNone(loaded)
            self.assertTrue([p for p in problems if "%s is a free route, not an agent platform" % route in p.message])

    def test_the_accept_lines_enable_a_probed_route_and_nothing_else(self):
        from umwayi import routetable
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".umwayi").mkdir()
            (root / routetable.ACCEPT_FILE).write_text("accept copilot\naccept droid\n", encoding="utf-8")
            self.assertTrue(routetable.accepted(root, "copilot"))
            self.assertTrue(routetable.accepted(root, "droid"))
            for name in ("codex", "antigravity", "amp", "vibe", "kimi"):
                self.assertFalse(routetable.accepted(root, name))
            self.assertFalse(routetable.enabled(root, "copilot"))  # accepted, but no probe is recorded: still disabled

    def test_the_project_role_lists_are_valid_json_names_of_agents_and_hold_no_route(self):
        import json
        raw = json.loads((Path(__file__).resolve().parent.parent / "deploy" / "projects.json").read_text(encoding="utf-8"))
        for project in raw["projects"]:
            for key in ("panel", "guides", "builders", "testers"):
                names = project.get(key, [])
                self.assertEqual(len(names), len(set(names)), key)
                for name in names:
                    self.assertRegex(name, r"^u-[a-z0-9-]+$")
                    self.assertNotIn(name, ("copilot", "droid", "u-copilot", "u-droid"))

    def test_the_hint_is_printed_only_for_a_route_that_is_not_accepted_and_says_there_is_no_agent_row(self):
        from deploy import container
        src = Path(container.__file__).read_text(encoding="utf-8")
        self.assertIn("if not routetable.accepted(root, route):", src)
        self.assertNotIn("add its agent row to agents.yaml", src)
        doc = (Path(__file__).resolve().parent.parent / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("It has no agent row: a route is not an agent platform", doc)


if __name__ == "__main__":
    unittest.main()
