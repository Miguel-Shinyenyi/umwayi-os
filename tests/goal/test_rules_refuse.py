"""Q-0399 to Q-0401 (G-0180 T-01, 2026-12-13): a task with a file that the owner's rules refuse the builder to write.
The plan asked for a new file under tools/, the builder was refused, and four builder runs and three fix tries spent
431 units on a task that could not pass. Now the plan is turned away, no builder starts, and no fix try starts."""
import tempfile
import types
import unittest
from pathlib import Path

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goalloop, goalrefuse
from umwayi import goalrun as gr
from umwayi import goalstate as gs

NO = ("  - id: {id}\n    title: a guarded file\n    text: Refused.\n    cause: The owner changes it.\n    verdict: no\n"
      "    matchers:\n      platform: {platform}\n      {field}__contains: [\"piece1.py\"]\n")
SHAPES = (("no-cc", "claude-code", "path"), ("no-kiro", "kiro", "input_path"), ("no-oc", "opencode", "input_path"))


class Case(cs.CmdCase):
    def refuse(self, *ids):
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            for rule, platform, field in SHAPES:
                if rule in ids:
                    f.write(NO.format(id=rule, platform=platform, field=field))

    def start(self):
        return self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [cs.plan_line()], "spend": 5}])


class AnswerTests(Case):
    FILES = ("umwayi/piece1.py", "umwayi/notes.md")

    def test_the_file_the_rules_refuse_is_named_by_its_place_and_the_rule(self):
        self.refuse("no-cc")
        self.assertEqual(goalrefuse.refused(self.root, self.root, self.FILES, "claude-code"), [(1, "no-cc")])
        self.assertEqual(goalrefuse.refused(self.root, self.root, self.FILES, "kiro"), [])

    def test_no_rule_an_unknown_platform_and_rules_that_cannot_be_read_give_nothing(self):
        self.assertEqual(goalrefuse.refused(self.root, self.root, self.FILES, "claude-code"), [])
        self.refuse("no-cc")
        self.assertEqual(goalrefuse.refused(self.root, self.root, self.FILES, "another"), [])
        self.assertEqual(goalrefuse.refused(self.root / "nowhere", self.root, self.FILES, "claude-code"), [])

    def test_a_plan_is_refused_only_for_a_file_that_every_platform_is_refused(self):
        self.refuse("no-cc", "no-kiro")
        self.assertEqual(goalrefuse.refused_for_all(self.root, self.root, self.FILES), [])
        self.refuse("no-oc")
        self.assertEqual(goalrefuse.refused_for_all(self.root, self.root, self.FILES), [(1, "no-cc")])

    def test_the_fixed_words_are_those_of_a_blocked_write(self):
        self.assertEqual(goalrefuse.block_words("no-cc", "claude-code"),
                         {"rule": "no-cc", "answer": "No", "type": "tool_write"})


class PlanTests(Case):
    def test_a_plan_with_a_file_every_builder_is_refused_is_turned_away_before_any_build(self):
        self.refuse("no-cc", "no-kiro", "no-oc")
        self.assertEqual(self.start(), 2)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(gs.read_goal(self.root, goal)["refused"], gr.RULED)
        self.assertIn(gr.RULED, gr.REFUSAL_HINTS)  # the guide is told why at its next plan

    def test_a_plan_that_one_platform_could_build_is_kept(self):
        self.refuse("no-kiro")
        self.assertEqual(self.start(), 0, self.err)
        self.assertIsNone(gs.read_goal(self.root, gs.list_goals(self.root)[-1])["refused"])


class BuildTests(Case):
    def test_no_builder_starts_and_the_task_waits_for_the_owner_with_the_rules_words(self):
        goal = self.g_approved()
        self.refuse("no-cc")  # the goal's builder is a claude-code agent
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()},
                   {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 3, self.err)
        self.assertEqual(self.children.started(), 0)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "ask"))
        self.assertEqual(t["blocked"], {"rule": "no-cc", "answer": "No", "type": "tool_write"})
        self.assertTrue(any("no builder" in line and "no-cc" in line for line in self.out + self.err), self.out)

    def test_with_no_such_rule_the_task_runs_as_before(self):
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()},
                   {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")

    def test_the_loop_starts_no_fix_try_for_such_a_task(self):
        goal = self.g_approved()
        self.make_env([])
        ctx = self.ctx()
        self.assertIsNone(goalloop._rules_refuse(ctx, goal, "T-01"))
        self.refuse("no-cc")
        self.assertEqual(goalloop._rules_refuse(ctx, goal, "T-01"), "no-cc")
        self.assertIsNone(goalloop._rules_refuse(ctx, "G-9999", "T-01"))  # what cannot be read stops nothing


class BlockedAndMissingTests(unittest.TestCase):
    """Q-0400: the builder was refused a write and made other commits. The old rule sent the task on to the tester."""

    def run_of(self, blocked, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "there.py").write_text("x = 1\n", encoding="utf-8")
        return types.SimpleNamespace(blocked=blocked, worktree=tmp.name, packet=types.SimpleNamespace(files=files))

    def missing(self, blocked, files=("there.py", "not_there.py")):
        return gr._Run.blocked_and_missing(self.run_of(blocked, files))

    def test_a_refused_write_with_a_file_of_the_task_not_made(self):
        self.assertTrue(self.missing({"rule": "r", "answer": "No", "type": "tool_write"}))
        self.assertTrue(self.missing({"rule": "r", "answer": "No", "type": "tool_fs_write"}))

    def test_every_file_made_or_another_kind_of_block_goes_on_as_before(self):
        self.assertFalse(self.missing({"rule": "r", "answer": "No", "type": "tool_write"}, files=("there.py",)))
        self.assertFalse(self.missing({"rule": "r", "answer": "No", "type": "tool_bash", "command": "ls"}))
        self.assertFalse(self.missing({"rule": "r", "answer": "Ask me first", "type": "tool_write"}))
        self.assertFalse(self.missing(None))


if __name__ == "__main__":
    unittest.main()
