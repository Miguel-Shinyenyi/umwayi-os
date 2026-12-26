"""G-0523 (e2e 15 and 16, G-M0044 T-01): a failed try that left changes in its tree must not keep the next fix try at
`worktree_not_clean` for ever. Real git, real worktrees: the refusal line names what is in the tree, and after a failed try
(scope or outcome) the changes are saved whole and the tree is made again."""

import os
import shutil
import subprocess
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1, fix_builder
from umwayi import goalgit as gg, goalrun as gr, goalstate as gs, goalworktree as gw


def put(path, *rel, text="x\n"):
    full = os.path.join(path, *rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)


class DirtyLineTests(unittest.TestCase):
    def test_count_five_paths_kinds_and_cut(self):
        entries = [("??", f"dir/file{i}.txt") for i in range(7)] + [(" M", "a" * 120), ("D ", "gone.py")]
        line = gg.dirty_line("G-M0044", "T-01", entries)
        self.assertTrue(line.startswith("Worktree of task T-01 of goal G-M0044 is not clean: 9 entries, first paths: "), line)
        self.assertIn("dir/file4.txt", line)
        self.assertNotIn("dir/file5.txt", line)
        self.assertTrue(line.endswith("(kind: untracked, modified, deleted)"), line)
        long = gg.dirty_line("G-0001", "T-01", [(" M", "a" * 120)])
        self.assertIn("a" * 80 + " ", long + " ")
        self.assertNotIn("a" * 81, long)

    def test_kind_words(self):
        self.assertEqual([gg.entry_kind(c) for c in ("??", " D", "D ", "M ", "A ", " M", "MM")],
                         ["untracked", "deleted", "deleted", "staged", "staged", "modified", "staged"])
        line = gg.dirty_line("G-0001", "T-01", [("??", "a"), (" M", "b"), ("A ", "c"), (" D", "d")])
        self.assertTrue(line.endswith("(kind: untracked, modified, staged, deleted)"), line)

    def test_a_control_character_is_not_printed(self):
        self.assertNotIn("\n", gg.dirty_line("G-0001", "T-01", [("??", "a\nb")]))


class SetAsideTests(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def goal_dir(self, goal):
        return gs.goal_dir(self.root, goal)

    def stray_try(self, goal, extra, files=None):
        steps = fix_builder(1, files=files)
        steps = steps[:-1] + list(extra) + [{"exit": 0}]
        return self.fix(goal, [{"steps": steps, "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])

    def test_a_stray_file_after_a_try_that_failed_for_outcome_is_saved_and_the_next_try_runs(self):
        goal = self.failed_task()
        o = self.stray_try(goal, [{"write": "stray.txt", "text": "stray\n"}])
        self.assertEqual((o.exit, o.state, o.reason, o.word), (2, "failed", "outcome", "tree_not_clean"))
        self.out.clear()
        o = self.passing_try(goal, 2)
        self.assertEqual((o.exit, o.state, o.word), (0, "in review", "in_review"))
        said = "\n".join(self.out)
        self.assertIn("Worktree of task T-01 of goal " + goal + " is not clean: 1 entries, first paths: stray.txt (kind: untracked)",
                      said)
        self.assertIn("T-01.outside.patch", said)
        saved = self.goal_dir(goal) / "T-01.outside" / "stray.txt"
        self.assertEqual(saved.read_text(), "stray\n")
        self.assertFalse(os.path.exists(os.path.join(self.wt(goal), "stray.txt")), "the new tree is from the branch")

    def test_a_changed_tracked_file_after_a_scope_failure_is_saved_as_a_patch_that_applies(self):
        goal = self.failed_task()
        before = rs.git(self.wt(goal), "rev-parse", "HEAD")
        # G-0706e (E36-10b): an uncommitted change in the task's scope is now kept in one WIP commit; the changed tracked file that is saved
        # as a patch is one outside the scope (an owner file here)
        o = self.stray_try(goal, [{"write": "rules.yaml", "text": "x = 777\n"}],
                           files={"umwayi/piece1.py": "x = 5\n", "tests/goal/test_unplanned.py": "assert True\n"})
        self.assertEqual((o.state, o.reason, o.word), ("failed", "scope", "fix_scope"))
        tip = rs.git(self.wt(goal), "rev-parse", "HEAD")
        o = self.passing_try(goal, 2)
        self.assertEqual((o.exit, o.state), (0, "in review"))
        patch = self.goal_dir(goal) / "T-01.outside.patch"
        self.assertIn("x = 777", patch.read_text())
        check = self.root / ".." / "applycheck"
        shutil.rmtree(check, ignore_errors=True)
        rs.git(self.root, "worktree", "add", "--detach", str(check), tip)
        self.addCleanup(lambda: rs.git(self.root, "worktree", "remove", "--force", str(check)))
        res = subprocess.run(["git", "-C", str(check), "apply", "--check", str(patch)], capture_output=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotEqual(before, "")

    def test_a_reason_that_is_not_a_failed_try_still_refuses_and_names_the_path(self):
        goal = self.failed_task()  # failed (tests)
        put(self.wt(goal), "stray.txt")
        self.out.clear()
        o = self.passing_try(goal, 1)
        self.assertEqual((o.exit, o.state, o.word), (3, "failed", "worktree_not_clean"))
        self.assertTrue(os.path.exists(os.path.join(self.wt(goal), "stray.txt")))
        self.assertIn("1 entries, first paths: stray.txt (kind: untracked)", "\n".join(self.out))
        self.assertFalse((self.goal_dir(goal) / "T-01.outside.patch").exists())
        why = (self.goal_dir(goal) / "T-01.why.log").read_text()
        self.assertIn("first paths: stray.txt", why)

    def test_a_file_too_big_to_save_leaves_the_tree_as_it_is(self):
        goal = self.failed_task()
        o = self.stray_try(goal, [{"write": "stray.txt", "text": "s\n"}])
        self.assertEqual(o.word, "tree_not_clean")
        put(self.wt(goal), "big.bin", text="y" * (gw.OUTSIDE_MAX_FILE + 1))
        self.assertEqual(gw.set_aside(self.root, goal, T1), "")
        self.assertTrue(os.path.exists(os.path.join(self.wt(goal), "stray.txt")))
        self.assertFalse((self.goal_dir(goal) / "T-01.outside.patch").exists())

    def test_the_prompt_names_the_saved_patch(self):
        goal = self.failed_task()
        packet = gs.read_task(self.root, goal, T1)["packet"]
        from umwayi import goalpacket as gp
        pk = gp.packet_from_dict(packet)
        fix = {"try_n": 1}
        with_it = gr.fix_builder_prompt(pk, fix, goal, T1, "umwayi/x", "2026-12-23", "0" * 16, outside_patch="T-01.outside.patch")
        without = gr.fix_builder_prompt(pk, fix, goal, T1, "umwayi/x", "2026-12-23", "0" * 16)
        self.assertIn("T-01.outside.patch", with_it)
        self.assertNotIn("outside", without)

    def test_a_second_set_gets_its_own_name_and_the_first_is_kept(self):
        goal = self.failed_task()
        self.stray_try(goal, [{"write": "stray.txt", "text": "1\n"}])
        self.assertEqual(gw.set_aside(self.root, goal, T1), "T-01.outside.patch")
        gg.make_fix(self.root, gr.gp.branch_name(goal, T1))
        put(self.wt(goal), "later.txt")
        self.assertEqual(gw.set_aside(self.root, goal, T1), "T-01.outside-2.patch")
        self.assertTrue((self.goal_dir(goal) / "T-01.outside" / "stray.txt").exists())
        self.assertTrue((self.goal_dir(goal) / "T-01.outside-2" / "later.txt").exists())


if __name__ == "__main__":
    unittest.main()
