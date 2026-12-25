"""G-0592 (guide request G-0384, point 3): the supervisor commit of a status part that umwayi wrote (G-0587) holds that one path and nothing
else, is refused when the tree has any other change, leaves the tree as it was when it fails, and is flagged in the log line, the goal report
and the pull request text. The real writer runs here: nothing patches `write_status_part`. Real git, real worktrees."""

import os
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goal as gl, goalcommit, goaldocs, goalgit as gg, goallog, goalpacket as gp, goalpr, goalstate as gs

FLAG = "status part written by umwayi, not the helper"
BAD = "what: no date line here\nHelper words that must not stay.\n"
NEW_PART = "date: 2026-12-24\npr: none\nwhat: G-0001 T-01: 1 file changed, written by umwayi, not the helper\ntests: none\n"


class Case(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def part(self, goal):
        return f"docs-parts/status-log/{goal}-{T1}.md"

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.out.append, tty=lambda: False,
                      gate=lambda root, name, workdir=None: None, env_kw={})

    def run_with(self, status):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=status), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        return goal, out

    def failed_branch(self):
        """A task that failed at the scope check: its worktree stays, clean, on its branch."""
        goal = self.approved(n=1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "umwayi/other.py": "y = 1\n"}, status=None)
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "scope"), out)
        wt = self.wt(goal)
        self.assertEqual(rs.git(wt, "status", "--porcelain"), "")
        return goal, wt

    def write(self, wt, rel, text):
        with open(os.path.join(wt, *rel.split("/")), "w") as f:
            f.write(text)


class RealWriterTests(Case):
    def test_an_invalid_part_is_replaced_in_a_clean_tree_with_one_path_and_the_flag(self):
        goal, out = self.run_with(BAD)
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        branch = gp.branch_name(goal, T1)
        self.assertEqual(rs.git(self.root, "show", "--name-only", "--format=%s", branch).split("\n\n", 1)[1].split(),
                         [self.part(goal)])
        self.assertEqual(rs.git(self.root, "show", "--no-patch", "--format=%s", branch).strip(),
                         f"umwayi-os supervisor: the status part of {branch}, written by umwayi, not the helper")
        text = rs.git(self.root, "show", f"{branch}:{self.part(goal)}")
        self.assertNotIn("Helper words", text)
        self.assertIn("written by umwayi, not the helper", goaldocs.read_status_part(f"{goal}-{T1}.md", (text.rstrip("\n") + "\n").encode("utf-8")).what)
        said = "\n".join(self.out)
        self.assertIn(f"umwayi wrote it from its own facts (flag: {FLAG})", said)
        self.assertEqual(said.count(FLAG), 1, said)

    def test_the_flag_is_in_the_event_log_the_report_and_the_pull_request_text(self):
        goal, out = self.run_with(None)
        self.assertEqual(out.state, "in review", out)
        self.assertEqual([e["data"] for e in self.events(goal) if e["kind"] == goallog.STATUS_BY_UMWAYI_KIND], [{"by": "umwayi"}])
        self.assertTrue(goalpr.status_by_umwayi(self.root, goal, T1))
        self.assertIn(f"- Flag: {FLAG}", gl.report_lines(self.ctx(), goal))
        t, g = gs.read_task(self.root, goal, T1), gs.read_goal(self.root, goal)
        _title, body = goalpr.pr_text(goal, T1, t, g, (), 1, status_umwayi=goalpr.status_by_umwayi(self.root, goal, T1))
        self.assertIn("- Flag: the status part was written by umwayi, not the helper.", body)
        self.assertNotIn("Flag:", goalpr.pr_text(goal, T1, t, g, (), 1)[1])

    def test_a_part_of_the_helper_has_no_flag(self):
        goal, out = self.run_with(rs.STATUS_PART)
        self.assertEqual(out.state, "in review", out)
        self.assertFalse(goalpr.status_by_umwayi(self.root, goal, T1))
        self.assertFalse([ln for ln in gl.report_lines(self.ctx(), goal) if "Flag:" in ln])
        self.assertNotIn(FLAG, "\n".join(self.out))

    def test_a_write_failure_returns_false_and_the_task_fails_as_before(self):
        with mock.patch("umwayi.goalcommit.os.makedirs", side_effect=OSError("read only")):
            goal, out = self.run_with(BAD)
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "outcome", "status_file_invalid"), out)
        self.assertFalse(goalpr.status_by_umwayi(self.root, goal, T1))
        self.assertEqual(rs.git(self.wt(goal), "status", "--porcelain"), "")
        self.assertNotIn(FLAG, "\n".join(self.out))

    def test_a_read_only_folder_fails_and_leaves_no_file_and_no_commit(self):
        goal, wt = self.failed_branch()
        folder = os.path.join(wt, "docs-parts", "status-log")
        os.makedirs(folder, exist_ok=True)
        before = rs.git(wt, "rev-parse", "HEAD")
        os.chmod(folder, 0o500)
        try:
            if os.access(folder, os.W_OK):
                self.skipTest("the folder is writable for this user")
            self.assertFalse(goalcommit.write_status_part(self.root, wt, gp.branch_name(goal, T1), self.part(goal), NEW_PART))
        finally:
            os.chmod(folder, 0o700)
        self.assertEqual(rs.git(wt, "rev-parse", "HEAD"), before)
        self.assertEqual(rs.git(wt, "status", "--porcelain"), "")


class RefusalTests(Case):
    def refused(self, change):
        goal, wt = self.failed_branch()
        change(wt)
        before = rs.git(wt, "rev-parse", "HEAD")
        state = rs.git(wt, "status", "--porcelain")
        self.assertTrue(state.strip())
        self.assertFalse(goalcommit.write_status_part(self.root, wt, gp.branch_name(goal, T1), self.part(goal), NEW_PART))
        self.assertEqual(rs.git(wt, "rev-parse", "HEAD"), before, "no commit")
        self.assertEqual(rs.git(wt, "status", "--porcelain"), state, "the tree is as it was")
        self.assertFalse(os.path.lexists(os.path.join(wt, self.part(goal))), "the part was not written")
        return wt

    def test_a_modified_tracked_file_refuses_and_stays_untouched(self):
        def change(wt):
            self.write(wt, "umwayi/piece1.py", "x = 2\n")
        wt = self.refused(change)
        with open(os.path.join(wt, "umwayi", "piece1.py")) as f:
            self.assertEqual(f.read(), "x = 2\n")

    def test_an_untracked_file_refuses_and_stays_untouched(self):
        def change(wt):
            self.write(wt, "umwayi/stray.py", "z = 1\n")
        wt = self.refused(change)
        with open(os.path.join(wt, "umwayi", "stray.py")) as f:
            self.assertEqual(f.read(), "z = 1\n")

    def test_a_staged_file_refuses_and_nothing_else_goes_in(self):
        def change(wt):
            self.write(wt, "umwayi/staged.py", "s = 1\n")
            rs.git(wt, "add", "--", "umwayi/staged.py")
        self.refused(change)

    def test_a_clean_tree_commits_exactly_the_one_path(self):
        goal, wt = self.failed_branch()
        before = rs.git(wt, "rev-parse", "HEAD").strip()
        self.assertTrue(goalcommit.write_status_part(self.root, wt, gp.branch_name(goal, T1), self.part(goal), NEW_PART))
        self.assertEqual(rs.git(wt, "diff", "--name-only", before, "HEAD").split(), [self.part(goal)])
        self.assertEqual(rs.git(wt, "status", "--porcelain"), "")

    def test_the_commit_has_no_no_verify_and_names_its_path(self):
        seen = []

        def spy(argv):
            seen.append(argv)
            return (0, b"")
        goal, wt = self.failed_branch()
        with mock.patch.object(goalcommit, "_git", spy):
            self.assertTrue(goalcommit.write_status_part(self.root, wt, gp.branch_name(goal, T1), self.part(goal), NEW_PART))
        commit = [a for a in seen if "commit" in a][0]
        self.assertNotIn("--no-verify", commit)
        self.assertEqual(commit[-2:], ["--", self.part(goal)])
        self.assertIn("core.hooksPath=/dev/null", commit)


if __name__ == "__main__":
    unittest.main()
