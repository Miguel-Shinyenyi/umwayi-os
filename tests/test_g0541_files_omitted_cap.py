"""G-0541: the pre-vote files check spends at most 2 goal creation rounds on `files_omitted` alone for one row.

Modal run e2e18 reached plan round 4 for G-M0059 with `files_omitted 1`: the rule of G-0500 counted earlier rounds with the SAME
set of missing files, so a set that changed between rounds (A; A and B; B) was a new set each time. The rule now counts the
refusals of the row, whatever the set. From the second refusal the replan text also carries `suggested_files`. A planted
project, a fake guide and fake judges; no Modal run and no network."""
import unittest
from pathlib import Path

from tests.test_g0500_plan_precheck import DEFS, PrecheckTests as Base, plan_with
from umwayi import goal as gl, goalstate as gs, needsyou, planfiles

A, B = "umwayi/other.py", "umwayi/other2.py"
SAY_A = "Change behind_main so it counts the lane."
SAY_B = "Change origin_main so it counts the lane."
SAY_AB = "Change behind_main and origin_main so they count the lane."


class CapTests(Base):
    def setUp(self):
        super().setUp()
        Path(self.root, B).write_text("def origin_main(x):\n    return x\n", encoding="utf-8")
        Path(self.root, A).write_text("def behind_main(x):\n    return x\n", encoding="utf-8")

    def make_text(self, files, text):
        from umwayi import taskqueue
        if not hasattr(self, "_row"):
            self._row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        row_text = gl._next_text(gl.make_ctx(self.root, out=lambda s: None))
        code = self.call("start", row_text, "claude-guide", 20, scripts=[{"steps": [plan_with(files, text)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        return gs.list_goals(self.root)[-1]

    def run_sequence(self, texts, keep=()):
        """Plans in order; a refused goal is stopped. Returns (refusals, the index (1-based) of the plan that was voted, rounds recorded)."""
        refused, voted = 0, None
        for i, text in enumerate(texts, 1):
            goal = self.make_text(["umwayi/piece1.py", "umwayi/notes.md", *keep], text)
            asked = len(self.asked)
            if self.vote(goal) == "replan" and len(self.asked) == asked:
                refused += 1
                self.stop(goal)
            else:
                voted = i
                break
        return refused, voted

    def test_same_plan_three_times(self):
        refused, voted = self.run_sequence([SAY_A] * 5)
        self.assertEqual((refused, voted), (2, 3))

    def test_the_set_changes_between_rounds(self):
        refused, voted = self.run_sequence([SAY_A, SAY_AB, SAY_B, SAY_A, SAY_AB])
        self.assertEqual((refused, voted), (2, 3))

    def test_the_set_grows_then_shrinks_again(self):
        refused, voted = self.run_sequence([SAY_B, SAY_AB, SAY_A, SAY_B])
        self.assertEqual((refused, voted), (2, 3))


    def test_the_second_refusal_suggests_the_files_and_the_first_does_not(self):
        g1 = self.make_text(["umwayi/piece1.py", "umwayi/notes.md"], SAY_A)
        self.assertEqual(self.vote(g1), "replan")
        self.assertNotIn("suggested_files", gs.read_goal(self.root, g1)[gs.REASONS_KEY])
        self.stop(g1)
        g2 = self.make_text(["umwayi/piece1.py", "umwayi/notes.md"], SAY_AB)
        self.assertEqual(self.vote(g2), "replan")
        want = ["umwayi/piece1.py", "umwayi/notes.md", A, B]
        self.assertEqual(gs.read_goal(self.root, g2)[gs.REASONS_KEY]["suggested_files"], want)
        block = needsyou.replan_block(gs.read_goal(self.root, g2))
        self.assertIn("Suggested Files line: " + ", ".join(want) + ".", block)
        self.stop(g2)
        self.assertIn("Suggested Files line: " + ", ".join(want), gl._next_text(gl.make_ctx(self.root, out=lambda s: None)))

    def test_the_third_try_with_the_paths_kept_goes_to_the_judges(self):
        for text in (SAY_A, SAY_AB):
            goal = self.make_text(["umwayi/piece1.py", "umwayi/notes.md"], text)
            self.assertEqual(self.vote(goal), "replan")
            self.stop(goal)
        goal = self.make_text(["umwayi/piece1.py", "umwayi/notes.md", A, B], SAY_AB)
        self.vote(goal)
        self.assertTrue(self.asked)
        self.assertFalse(self.said(f"Plan check: goal {goal}"))

    def test_another_reason_is_unchanged(self):
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}
        goal = self.make_text(["umwayi/piece1.py", "umwayi/notes.md", A], SAY_A)
        self.assertEqual(self.vote(goal), "replan", self.out)
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g[gs.REASONS_KEY]["words"], {"tests_missing": 2})
        self.assertNotIn("files", g[gs.REASONS_KEY])
        self.assertNotIn("suggested_files", g[gs.REASONS_KEY])
        self.assertTrue(self.said(f"Plan round 1 of 6 for goal {goal}: judges refused (reasons: tests_missing 2)"))

    def test_suggested_files_are_paths_only(self):
        self.assertEqual(planfiles.suggested_files(["a/b.py", "x y", "a/b.py"], ["c.py", "bad;rm"], ["d.py"]), ["a/b.py", "c.py", "d.py"])
        self.assertEqual(len(planfiles.suggested_files([f"f{i}.py" for i in range(20)], [])), planfiles.MAX_SUGGESTED)
        goal = self.make_text(["umwayi/piece1.py", "umwayi/notes.md"], SAY_A)
        good = dict(gs.read_goal(self.root, goal), **{gs.ROUNDS_KEY: 1, gs.REASONS_KEY: {
            "words": {"files_omitted": 1}, "titles": [], "files": ["a.py (n)"], "suggested_files": ["a.py", "b/c.py"]}})
        gs._check_goal(good, goal)
        for bad in (["has space.py"], ["x;y.py"], [1]):
            with self.assertRaises(Exception):
                gs._check_goal(dict(good, **{gs.REASONS_KEY: dict(good[gs.REASONS_KEY], suggested_files=bad)}), goal)


for _name in dir(Base):
    if _name.startswith("test_"):
        setattr(CapTests, _name, None)  # the tests of G-0500 run in their own module


if __name__ == "__main__":
    unittest.main()
