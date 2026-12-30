"""N48 (Q-1962, e2e58 G-M0211 T-01: `scope: 1 file(s) outside the task: docs/status-log.md ... failed (scope) after 26 s`, the goal halted).
A generated file (the docs build writes docs/status-log.md, the CI tools write tools/ci_map.json) is not a scope break: the merge step takes
main's copy and builds it again. Real git, fake helpers, as tests/test_g0706e_scope_files.py."""
from __future__ import annotations

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalfix as gf, goallog, goalrun, goalstate as gs


class GeneratedScope(FixCase):
    def build(self, goal, files, tail=()):
        return self.run_task(goal, T1, [{"steps": rs.builder_steps(files=files), "spend": 2}, *tail])

    def after(self):
        return [{"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}]

    def test_a_generated_file_beside_the_task_files_is_no_scope_break(self):
        goal = self.approved(n=1)
        out = self.build(goal, {"umwayi/piece1.py": "x = 1\n", "docs/status-log.md": "# regenerated\n"}, self.after())
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        said = "\n".join(self.out)
        self.assertNotRegex(said, r"file\(s\) outside the task")
        self.assertIn("generated file(s) are not counted", said)

    def test_a_stray_file_beside_a_generated_one_still_fails_and_names_only_the_stray(self):
        goal = self.approved(n=1)
        out = self.build(goal, {"umwayi/piece1.py": "x = 1\n", "docs/status-log.md": "# g\n", "README.md": "changed\n"})
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"))
        said = "\n".join(self.out)
        self.assertRegex(said, r"scope: 1 file\(s\) outside the task: README\.md")
        self.assertNotIn("status-log", said.split("file(s) outside the task:")[1].split("\n")[0])

    def test_a_generated_file_the_packet_lists_is_still_a_hand_edit_and_fails(self):
        goal = self.approved(n=1)
        from umwayi import goalpacket as gp
        t = gs.read_task(self.root, goal, T1)
        t["packet"]["files"] = ["docs/status-log.md", "umwayi/piece1.py"]
        t["sha256"] = gp.packet_from_dict(t["packet"]).sha256()
        gs.write_task(self.root, goal, T1, t)
        out = self.build(goal, {"docs/status-log.md": "edited\n", "umwayi/piece1.py": "x\n"})
        self.assertEqual((out.state, out.reason), ("failed", "scope"))

    def test_only_generated_files_and_a_task_file_that_is_not_built_is_not_built(self):
        self.assertEqual(goalrun.generated_paths(None, ["docs/status-log.md", "tools/ci_map.json", "README.md", "docs/status-log.md.bak"]),
                         ["docs/status-log.md", "tools/ci_map.json"])


class RegenerateBuilt(unittest.TestCase):
    """Q-1917: umwayi builds the generated files again when the builder's diff holds a test or a doc (the brief line is the first ask, this is the net)."""
    def run_it(self, changed, dirty):
        import json
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wt = Path(os.path.realpath(tmp.name))
        (wt / "tools").mkdir()
        listing = {"version": 1, "files": [
            {"path": "gen.txt", "regenerate": [{"argv": ["python", "-c", "open('gen.txt','w').write('built')"]}], "verify": [{"argv": ["true"]}]},
            {"path": "ui/dist/build.json", "regenerate": [{"argv": ["npm", "ci", "--ignore-scripts"]}], "verify": [{"argv": ["true"]}]}]}
        (wt / "tools" / "generated_files.json").write_text(json.dumps(listing))
        run = goalrun._Run.__new__(goalrun._Run)
        run.__dict__.update(goal="G-0001", task="T-01", root=str(wt), worktree=str(wt), branch="b", base="x", resume_tip=None, tip="old")
        said = []
        run.say = said.append
        git = mock.Mock()
        git.status.side_effect = [[], ["?? gen.txt"] if dirty else []]
        git.commit_for_builder.return_value = True
        git.head.return_value = "newtip"
        with mock.patch.object(goalrun, "GIT", git), mock.patch.object(goalrun, "_scope_diff", return_value=[("M", p) for p in changed]), \
                mock.patch.object(goalrun, "_run_tool", wraps=goalrun._run_tool) as tool:
            run.regenerate_built()
        return run, git, said, tool, wt

    def test_a_test_in_the_diff_builds_the_generated_files_and_commits(self):
        run, git, said, tool, wt = self.run_it(["tests/test_x.py"], dirty=True)
        self.assertEqual((wt / "gen.txt").read_text(), "built")
        self.assertEqual(tool.call_count, 1, "the UI build (npm) is not run here")
        git.commit_for_builder.assert_called_once()
        self.assertEqual(run.tip, "newtip")
        self.assertTrue(any("built the generated docs and lists again" in s for s in said), said)

    def test_a_code_only_diff_builds_nothing(self):
        run, git, said, tool, wt = self.run_it(["umwayi/x.py"], dirty=False)
        self.assertEqual(tool.call_count, 0)
        self.assertFalse((wt / "gen.txt").exists())
        git.commit_for_builder.assert_not_called()


if __name__ == "__main__":
    unittest.main()
