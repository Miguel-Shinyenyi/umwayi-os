"""NEW-A-09 (g0706e, e2e37 10:47:59 to 10:48:12: `G-M0116 T-01 run ended after 19 s: failed (scope)`, then `goal G-M0116 is halted`): a scope
failure named no file. Now the line names the first five files outside the task. When the fix tries are used, so that no fix try can take
the files out, the run itself takes exactly those paths out with one commit of the supervisor and goes on to the checks, instead of
halting the goal. Real git, fake helpers."""
from __future__ import annotations

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalfix as gf, goallog, goalstate as gs


STRAY = {"umwayi/piece1.py": "x = 1\n", "umwayi/other.py": "y = 1\n", "README.md": "changed\n"}


class ScopeFiles(FixCase):
    def use_up_the_fix_tries(self, goal):
        writer = goallog.Writer(gs.events_path(self.root, goal, T1), self.clock).open()
        for n in (1, 2, 3):
            writer.append(gf.FIX_TRY_KIND, {"try_n": n, "result": "failed"})

    def build(self, goal, tail=()):
        steps = rs.builder_steps(files=STRAY)
        return self.run_task(goal, T1, [{"steps": steps, "spend": 2}, *tail])

    def tip_files(self, goal):
        from umwayi import goalpacket as gp
        out = rs.git(self.root, "diff", "--name-only", "--no-renames", "main", gp.branch_name(goal, T1))
        return set(out.split())

    def test_the_scope_failure_names_the_files_outside_the_task(self):
        goal = self.approved(n=1)
        out = self.build(goal)
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"))
        said = "\n".join(self.out)
        self.assertRegex(said, rf"Goal {goal} task {T1}: scope: 2 file\(s\) outside the task: .*umwayi/other\.py")
        self.assertIn("README.md", said)
        self.assertIn("A fix try takes them out again.", said)

    def test_with_the_fix_tries_used_the_run_drops_the_files_and_goes_on(self):
        goal = self.approved(n=1)
        self.use_up_the_fix_tries(goal)
        out = self.build(goal, [{"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        said = "\n".join(self.out)
        self.assertRegex(said, rf"Goal {goal} task {T1}: scope: 2 file\(s\) outside the task: .*umwayi/other\.py")
        self.assertIn("The fix tries are used, so umwayi took them out of the branch with one commit", said)
        files = self.tip_files(goal)
        self.assertNotIn("umwayi/other.py", files)
        self.assertNotIn("README.md", files)
        self.assertIn("umwayi/piece1.py", files)

    def test_a_protected_file_still_halts_even_with_the_fix_tries_used(self):
        goal = self.approved(n=1)
        self.use_up_the_fix_tries(goal)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "rules.yaml": "rules: []\n"})
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "protected_file_changed"))
        self.assertNotIn("took them out", "\n".join(self.out))


if __name__ == "__main__":
    unittest.main()
