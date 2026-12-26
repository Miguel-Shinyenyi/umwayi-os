"""G-0344b: the guide's follow up points on PR 511 (G-0332) and PR 512 (G-0333).

The plan check of the bootstrap runs for real here. The text gate for design tools runs with the real blocklist loader and the
real data rule. The only fakes are a process runner and a clock."""
import dataclasses
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, driver, first_goal
from tests import test_deploy_driver as base
from umwayi import designrun, designtools, goalpacket as gp, goalstate as gs

TODAY = "2026-12-19"


def packet(files_key="files", files=()):
    p = {"id": "T-01", "goal": "Make a plan for the queue.", "context": [], "checks": [], "outcome": {}, "size": 5, "model": "m",
         "effort": "e", "files": list(files), "budget_uu": None}
    if files_key != "files":
        p[files_key] = p.pop("files")
    return p


def planted_goal(root, tasks, goal="G-0001"):
    """A goal record with a plan, written the way the state module writes it, and a plan.json with `tasks`."""
    obj = {"version": 1, "goal": goal, "text": "x", "length": 1, "text_sha256": "0" * 64, "created": 1, "guide": "claude-guide",
           "guide_model": "", "guide_effort": "", "plan_budget_uu": 20, "plan_hours": 168, "wait_hours": 24,
           "plan": {"asked": 1, "deadline": 2, "row": None, "answer": None}, "approved": False, "builder": "", "tester": "",
           "goal_budget_uu": 0, "tester_model": "", "tester_effort": "", "stopped": None, "refused": None}
    gs.goal_dir(root, goal, create=True)
    gs.write_goal(root, goal, obj)
    (gs.goal_dir(root, goal) / "plan.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    return goal


class RealPlanCheckTests(unittest.TestCase):
    """Q-0946: the real `_plan_changes_no_file` and `_plan_files`, not a fake."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-plan-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_plan_with_no_file_is_shown_to_change_no_file(self):
        goal = planted_goal(self.root, [packet()])
        self.assertTrue(boot._plan_changes_no_file(self.root, goal))

    def test_a_plan_that_lists_a_file_is_not(self):
        goal = planted_goal(self.root, [packet(files=["a.py"])])
        self.assertFalse(boot._plan_changes_no_file(self.root, goal))

    def test_files_under_another_key_are_not_shown_to_change_no_file(self):
        for n, key in enumerate(("paths", "touches"), start=1):
            with self.subTest(key=key):
                goal = planted_goal(self.root, [packet(files_key=key, files=["a.py"])], goal="G-000%d" % n)
                self.assertFalse(boot._plan_changes_no_file(self.root, goal))

    def test_a_plan_with_no_task_is_not(self):
        goal = planted_goal(self.root, [])
        self.assertFalse(boot._plan_changes_no_file(self.root, goal))

    def test_the_driver_does_not_approve_a_plan_with_files_under_another_key(self):
        goal = planted_goal(self.root, [packet(files_key="touches", files=["a.py"])])
        out, calls = [], []
        ran = boot.step(root=self.root, project_id="toy", guides=("claude-guide",), panel_approves=False, daily_cap_uu=300,
                        spent_uu=0, today=TODAY, environ={}, kill_stopped=False, stop_asked=False, out=out.append,
                        log=lambda *a: calls.append(("log", a)), run=lambda argv: 0, plannable=lambda r: 3,
                        no_goal=lambda r: True, guide_of=lambda r, g: "claude-guide", goals_of=_goals_after(goal),
                        approve=lambda *a: calls.append(("approve", a)) or True)
        self.assertTrue(ran)
        self.assertEqual(calls, [])
        self.assertIn(boot.LINE_WAITS, out)


def _goals_after(goal):
    seen = {"n": 0}

    def goals_of(root):
        seen["n"] += 1
        return [] if seen["n"] == 1 else [goal]
    return goals_of


class DefaultStartPathTests(base.Case):
    """Q-0949: `Driver.boot_first_goal` with no `run` seam starts the goal through the driver's own process call."""

    def test_the_default_start_builds_the_right_argv(self):
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d = self.driver(dataclasses.replace(base.PROJECT, daily_cap_uu=300))
        seen = []

        def fake_run(argv, **kw):
            seen.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0)
        with mock.patch.object(driver.subprocess, "run", fake_run):
            started = d.boot_first_goal(plannable=lambda r: 3, no_goal=lambda r: True,
                                        guide_of=lambda r, g: "guide-a", goals_of=lambda r: [],
                                        plan_ok=lambda r, g: False)
        self.assertTrue(seen, "the default path never started a process: %r" % self.out)
        argv = seen[0][0]
        self.assertIn(boot.BOOT_TEXT, argv)
        self.assertNotIn(first_goal.TEXT, argv)
        self.assertEqual(argv[argv.index("--guide") + 1], "guide-a")
        self.assertEqual(argv[argv.index("--plan-budget-uu") + 1], str(first_goal.PLAN_UU))
        self.assertEqual(seen[0][1].get("stdin"), subprocess.DEVNULL)
        self.assertFalse(started)  # no goal was added by the fake, so nothing more happens

    def test_boot_step_has_run_as_a_required_argument(self):
        import inspect
        run = inspect.signature(boot.step).parameters["run"]
        self.assertIs(run.default, inspect.Parameter.empty)
        self.assertEqual(run.kind, inspect.Parameter.KEYWORD_ONLY)

    def test_the_driver_is_the_only_caller_and_it_passes_run(self):
        import inspect
        src = inspect.getsource(driver.Driver.boot_first_goal)
        self.assertIn('seams.setdefault("run", start)', src)
        self.assertEqual(src.count("boot.step("), 1)

    def test_boot_py_uses_plain_imports(self):
        self.assertNotIn("__import__", Path(boot.__file__).read_text(encoding="utf-8"))


class PublishWordsTests(unittest.TestCase):
    """Q-0952: the publish check matches words, not pieces of words."""

    def test_safe_actions_pass(self):
        for name in ("list_projects", "read_screen", "get_link_preview", "public_assets_list", "republic", "ghost_layer",
                     "get_screen", "list_variants", "export_png"):
            with self.subTest(name=name):
                self.assertIsNone(designtools.check_publish(name))

    def test_publish_actions_in_other_forms_refuse(self):
        for name in ("publish_site", "deploy", "share_link", "Publish", "deploy_app", "host_site", "custom_domain", "publishSite",
                     "Share-Link", "set domain", "published", "hosting_status"):
            with self.subTest(name=name):
                self.assertEqual(designtools.check_publish(name), designtools.LINE_PUBLISH % name[:60])

    def test_a_tool_that_publishes_also_refuses_link_and_public(self):
        self.assertIsNotNone(designtools.check_publish("get_link", "lovable"))
        self.assertIsNotNone(designtools.check_publish("public_assets_list", "lovable"))
        self.assertIsNone(designtools.check_publish("read_screen", "stitch"))

    def test_an_unknown_tool_counts_as_one_that_publishes(self):
        self.assertIsNotNone(designtools.check_publish("get_link", "nonesuch"))

    def test_not_text_is_refused(self):
        for bad in (None, "", "   ", 7, ["publish"]):
            with self.subTest(bad=bad):
                self.assertIn("unnamed", designtools.check_publish(bad))


class RealGateTests(unittest.TestCase):
    """Q-0953: `prompt_for_tool` with the real blocklist loader and the real data rule."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-gate-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.root.mkdir()
        work = [Path(tmp.name) / "work1", Path(tmp.name) / "work2"]  # an agent's workdir is never inside the root
        for w in work:
            w.mkdir()
        (self.root / "agents.yaml").write_text(
            "agents:\n  - name: u-claude\n    platform: claude-code\n    command: claude\n    workdir: %s\n"
            "  - name: u-muse\n    platform: muse\n    command: muse\n    workdir: %s\n" % tuple(map(str, work)), encoding="utf-8")
        (self.root / "units.yaml").write_text(
            "version: 1\npublic: true\nproviders:\n  muse:\n    cost_kind: free_credits\n    limit:\n      credits_uu: 10000\n"
            "    acceptance:\n      accepted_free: true\n      date: 2026-11-24\n      amount_uu: 10000\n      source: owner\n",
            encoding="utf-8")
        self.env = {"UMWAYI_BLOCKLIST": "examplecorp\nsecretproject"}

    def test_public_text_passes_for_a_helper_that_may_read_it(self):
        text = "A login screen with two fields and one big button."
        self.assertEqual(designrun.prompt_for_tool(self.root, "u-claude", text, None, self.env), (text, None))

    def test_a_blocklisted_word_refuses_the_whole_text_and_is_never_named(self):
        out, line = designrun.prompt_for_tool(self.root, "u-claude", "A login screen for ExampleCorp staff.", None, self.env)
        self.assertIsNone(out)
        self.assertIn("blocklist", line)
        self.assertNotIn("examplecorp", line.lower())

    def test_a_personal_file_is_never_sent(self):
        for source in ("main-goal.md", "queue.md", "memory/note.md", "/home/x/memory/note.md", "LOGBOOK.md"):
            with self.subTest(source=source):
                out, line = designrun.prompt_for_tool(self.root, "u-claude", "A login screen.", source, self.env)
                self.assertIsNone(out)
                self.assertIn("personal file", line)

    def test_a_helper_that_may_not_read_user_text_gets_nothing(self):
        # G-0689d (owner 2026-12-26): a public root sends the text to every known agent; the hard rule is for a root that is NOT public
        units = self.root / "units.yaml"
        units.write_text(units.read_text(encoding="utf-8").replace("public: true\n", ""), encoding="utf-8")
        out, line = designrun.prompt_for_tool(self.root, "u-muse", "A login screen.", None, self.env)
        self.assertIsNone(out)
        self.assertIn("data rule", line)

    def test_an_unknown_helper_fails_closed(self):
        out, line = designrun.prompt_for_tool(self.root, "u-nobody", "A login screen.", None, self.env)
        self.assertIsNone(out)
        self.assertIn("data rule", line)


class PageWordsTests(unittest.TestCase):
    def setUp(self):
        self.page = (Path(__file__).resolve().parent.parent / "docs" / "ui-workflow.md").read_text(encoding="utf-8")

    def test_the_stitch_key_sentence_is_there_and_names_no_secret(self):
        self.assertIn("Stitch is the first lane and the one tool that signs in with an API key", self.page)
        self.assertIn("no Secret holds it", self.page)
        self.assertNotIn("A key could only ever be a Modal Secret", self.page)

    def test_the_next_two_parts_are_named_in_order(self):
        self.assertIn("Nothing calls this code yet.", self.page)
        self.assertLess(self.page.index("local check runner"), self.page.index("wires\ngoal creation to the acceptance list"))


if __name__ == "__main__":
    unittest.main()
