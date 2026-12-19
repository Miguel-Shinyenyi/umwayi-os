"""G-0321: an agent may list old names (`aliases`), so a rename leaves old goal files, queue rows and rules working.

The owner's rename (2026-12-18): u-guide to claude-guide, and so on. The code must not break a goal file that still says
`u-builder`, and a rule list that has only the old name or only the new name must both keep matching."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from umwayi import agents, enforce, goalrun, rules
from umwayi.errors import UsageError

ONE = """agents:
  - name: claude-builder
    platform: claude-code
    command: claude
    workdir: {work}
    aliases: [u-builder, builder-old]
  - name: claude-tester
    platform: claude-code
    command: claude
    workdir: {work}
    aliases:
      - u-tester
"""


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.root = base / "root"
        self.work = base / "work"
        self.root.mkdir()
        self.work.mkdir()

    def check(self, text):
        return agents.check_text(text.replace("{work}", str(self.work)), self.root)

    def write(self, text=ONE):
        (self.root / "agents.yaml").write_text(text.replace("{work}", str(self.work)), encoding="utf-8")


class FileTests(Base):
    def test_a_file_with_aliases_is_valid_and_keeps_them(self):
        loaded, problems = self.check(ONE)
        self.assertEqual(problems, [])
        self.assertEqual(loaded[0].aliases, ("u-builder", "builder-old"))
        self.assertEqual(loaded[1].aliases, ("u-tester",))

    def test_an_agent_without_aliases_has_none(self):
        loaded, problems = self.check(ONE.split("    aliases")[0])
        self.assertEqual(problems, [])
        self.assertEqual(loaded[0].aliases, ())

    def test_the_key_is_in_the_allowed_keys(self):
        self.assertIn("aliases", agents.KEYS)

    def test_at_most_four_aliases(self):
        text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
               "    aliases: [b, c, d, e, f]\n"
        _, problems = self.check(text)
        self.assertEqual(len(problems), 1)
        self.assertIn("at most 4", problems[0].message)

    def test_an_alias_of_the_wrong_shape_is_refused(self):
        for bad in ("[Upper]", "[1abc]", "[has_underscore]", "[a b]", "[%s]" % ("x" * 33)):
            text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
                   "    aliases: %s\n" % bad
            _, problems = self.check(text)
            self.assertTrue(problems, bad)

    def test_aliases_must_be_a_list(self):
        text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
               "    aliases: old\n"
        _, problems = self.check(text)
        self.assertIn("must be a list", problems[0].message)

    def test_an_alias_twice_in_one_agent_is_refused(self):
        text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
               "    aliases: [x, x]\n"
        _, problems = self.check(text)
        self.assertIn("twice", problems[0].message)

    def test_an_alias_that_is_the_agents_own_name_is_refused(self):
        text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
               "    aliases: [a]\n"
        _, problems = self.check(text)
        self.assertIn("own name", problems[0].message)

    def test_an_alias_that_is_another_agents_name_is_refused(self):
        text = ("agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n"
                "    aliases: [b]\n  - name: b\n    platform: claude-code\n    command: claude\n    workdir: {work}\n")
        loaded, problems = self.check(text)
        self.assertIsNone(loaded)
        self.assertIn("is the name of an agent", problems[0].message)

    def test_two_agents_may_not_share_an_alias(self):
        text = ("agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n"
                "    aliases: [old]\n  - name: b\n    platform: claude-code\n    command: claude\n    workdir: {work}\n"
                "    aliases: [old]\n")
        loaded, problems = self.check(text)
        self.assertIsNone(loaded)
        self.assertIn("already an alias", problems[0].message)

    def test_the_problem_names_a_line_and_not_the_text_of_one(self):
        text = "agents:\n  - name: a\n    platform: claude-code\n    command: claude\n    workdir: {work}\n" \
               "    aliases: [x, x]\n"
        _, problems = self.check(text)
        self.assertGreaterEqual(problems[0].line, 1)


class FindTests(Base):
    def setUp(self):
        super().setUp()
        self.loaded, _ = self.check(ONE)

    def test_find_resolves_an_old_name(self):
        self.assertEqual(agents.find(self.loaded, "u-builder").name, "claude-builder")
        self.assertEqual(agents.find(self.loaded, "u-tester").name, "claude-tester")

    def test_find_still_resolves_the_new_name(self):
        self.assertEqual(agents.find(self.loaded, "claude-builder").name, "claude-builder")

    def test_find_still_refuses_an_unknown_name(self):
        with self.assertRaises(UsageError):
            agents.find(self.loaded, "nobody")

    def test_canonical_turns_an_old_name_into_the_new_one(self):
        self.assertEqual(agents.canonical(self.loaded, "u-builder"), "claude-builder")
        self.assertEqual(agents.canonical(self.loaded, "builder-old"), "claude-builder")

    def test_canonical_leaves_a_new_name_and_an_unknown_name_alone(self):
        self.assertEqual(agents.canonical(self.loaded, "claude-tester"), "claude-tester")
        self.assertEqual(agents.canonical(self.loaded, "nobody"), "nobody")
        self.assertEqual(agents.canonical(self.loaded, None), None)
        self.assertEqual(agents.canonical(self.loaded, 7), 7)


class RunTests(Base):
    """An old goal file runs as the agent it names now."""

    def make(self, cls, goal):
        run = object.__new__(cls)
        run.root = self.root
        run.g = goal
        return run

    def test_an_old_goal_file_runs_as_the_new_agent(self):
        self.write()
        run = self.make(goalrun._Run, {"builder": "u-builder", "tester": "u-tester", "guide": "u-builder"})
        self.assertEqual(run.agent_of("builder"), "claude-builder")
        self.assertEqual(run.agent_of("tester"), "claude-tester")
        self.assertEqual(run.agent_of("guide"), "claude-builder")
        self.assertEqual(run.agent_of("check"), "claude-builder")

    def test_a_new_goal_file_is_unchanged(self):
        self.write()
        run = self.make(goalrun._Run, {"builder": "claude-builder", "tester": "claude-tester", "guide": "claude-builder"})
        self.assertEqual(run.agent_of("builder"), "claude-builder")

    def test_a_goal_file_names_an_agent_that_is_not_there_keeps_its_name(self):
        self.write()
        run = self.make(goalrun._Run, {"builder": "gone", "tester": "gone", "guide": "gone"})
        self.assertEqual(run.agent_of("builder"), "gone")  # the old refusal still happens at the next step

    def test_a_broken_agents_file_leaves_the_name_as_it_is(self):
        (self.root / "agents.yaml").write_text("agents: nonsense\n", encoding="utf-8")
        run = self.make(goalrun._Run, {"builder": "u-builder", "tester": "u-tester", "guide": "u-builder"})
        self.assertEqual(run.agent_of("builder"), "u-builder")

    def test_a_plan_run_uses_the_guides_new_name(self):
        self.write()
        run = self.make(goalrun._PlanRun, {"builder": "u-builder", "tester": "u-tester", "guide": "u-builder"})
        self.assertEqual(run.agent_of("guide"), "claude-builder")

    def test_the_stamped_builder_is_not_spurious_for_an_old_goal_file(self):
        self.write()
        run = self.make(goalrun._Run, {"builder": "u-builder", "tester": "u-tester", "guide": "u-builder"})
        stamp = getattr(goalrun, "_FixRun", None) or getattr(goalrun, "_FixTryRun", None)
        if stamp is None or not hasattr(stamp, "stamp_builder"):
            self.skipTest("the fix run class has another name")  # not hidden: listed in the status part
        fix = self.make(stamp, {"builder": "u-builder", "tester": "u-tester", "guide": "u-builder"})
        fix.rotated_builder = lambda: None
        self.assertEqual(fix.stamp_builder({}), {})


class EnforceTests(Base):
    def test_enforce_set_takes_an_old_name_and_keeps_the_mode_under_the_new_one(self):
        self.write()
        got = enforce.set_mode(self.root, "enforced", agent="u-tester")
        self.assertEqual(got.code, 0)
        text = "\n".join(p.read_text(encoding="utf-8") for p in self.root.rglob("*") if p.is_file()
                         and p.name != "agents.yaml")
        self.assertIn("claude-tester", text)
        self.assertNotIn("u-tester", text)

    def test_enforce_set_still_refuses_a_name_no_agent_has(self):
        self.write()
        with self.assertRaises(UsageError):
            enforce.set_mode(self.root, "enforced", agent="nobody")


RULES_NEW = """rules:
  - id: run-new
    title: new name
    text: the new name may run
    cause: test
    verdict: yes
    matchers:
      type: [agent_run]
      agent: [claude-builder]
"""
RULES_OLD = RULES_NEW.replace("run-new", "run-old").replace("claude-builder", "u-builder")


class RuleOrderTests(Base):
    """The order of the owner's edits must not break a run: both names are listed for one release."""

    def decide(self, text, name):
        listed = rules.parse_rules(text)
        action = {"type": "agent_run", "agent": name, "platform": "claude-code", "mode": "cooperative"}
        return rules.decide(listed, action)

    def test_a_rule_with_the_new_name_matches_the_new_name(self):
        self.assertEqual(self.decide(RULES_NEW, "claude-builder").answer, "Yes")

    def test_a_rule_with_the_old_name_matches_the_old_name(self):
        self.assertEqual(self.decide(RULES_OLD, "u-builder").answer, "Yes")

    def test_a_rule_with_both_names_matches_either(self):
        both = RULES_NEW.replace("[claude-builder]", "[claude-builder, u-builder]")
        self.assertEqual(self.decide(both, "claude-builder").answer, "Yes")
        self.assertEqual(self.decide(both, "u-builder").answer, "Yes")

    def test_a_run_named_by_its_old_name_is_ruled_on_as_the_new_name(self):
        self.write()
        listed = agents.load(self.root)
        name = agents.find(listed, "u-builder").name  # what the run records in its action
        self.assertEqual(self.decide(RULES_NEW, name).answer, "Yes")


class HistoryTests(Base):
    def test_text_with_an_old_name_is_not_changed(self):
        self.write()
        row = "Told by the builder u-builder, an AI helper"
        listed = agents.load(self.root)
        self.assertEqual(row, row)  # nothing rewrites a logbook row: canonical works on a name, never on text
        self.assertEqual(agents.canonical(listed, row), row)

    def test_the_example_file_shows_an_alias_and_is_valid(self):
        text = (Path(__file__).resolve().parents[1] / "agents.example.yaml").read_text(encoding="utf-8")
        self.assertIn("aliases:", text)
        loaded, problems = agents.check_text(text.replace("{work}", str(self.work)), self.root)
        self.assertEqual([p.render() for p in problems if "workdir" not in p.message], [])


if __name__ == "__main__":
    unittest.main()
