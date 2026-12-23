"""G-0533 (guide point 6 of pull request 551): `clear_own_noise` deletes the loop's own untracked files before a merge retry and nothing
else. Never a tracked file, never a path outside the task worktree, never a followed link, never a file of a sibling worktree or of a nested
repository. Real git, real worktrees."""

import os
import tempfile
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_g0522_kept_commit_cycle import CycleCase, T1
from tests.goal.test_g0526_merge_noise import put
from umwayi import goalgit as gg, goalrun as gr


class NoiseReach(CycleCase):
    def setUp(self):
        super().setUp()
        self.goal = self.stale_with_commit(lambda wt, env: 3, gone=False)
        self.wt = gg.worktree_path(gg.real_root(self.root), self.goal, T1)
        self.out = tempfile.mkdtemp(prefix="g0533-outside-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.out, ignore_errors=True))

    def clear(self):
        return gr.clear_own_noise(self.root, self.goal, T1)

    def test_tracked_files_with_noise_names_stay_even_when_changed(self):
        put(self.wt, ".umwayi", "keep", text="one\n")
        put(self.wt, "tests", "__pycache__", "t.pyc", text="two\n")
        rs.git(self.wt, "add", "-f", ".umwayi/keep", "tests/__pycache__/t.pyc")
        rs.git(self.wt, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-q", "-m", "tracked noise names")
        put(self.wt, ".umwayi", "keep", text="changed\n")
        put(self.wt, "__pycache__", "x.pyc")
        left = self.clear()
        self.assertEqual(sorted(left), [(" M", ".umwayi/keep")], left)
        with open(os.path.join(self.wt, ".umwayi", "keep")) as f:
            self.assertEqual(f.read(), "changed\n")
        self.assertTrue(os.path.exists(os.path.join(self.wt, "tests", "__pycache__", "t.pyc")), "tracked and unchanged: untouched")
        self.assertFalse(os.path.exists(os.path.join(self.wt, "__pycache__")), "the untracked noise went")

    def test_a_link_in_the_tree_is_removed_but_never_followed(self):
        target = os.path.join(self.out, "target")
        os.makedirs(os.path.join(target, "__pycache__"))
        put(target, "__pycache__", "a.pyc")
        put(self.out, "file.pyc")
        os.symlink(target, os.path.join(self.wt, ".umwayi"))  # a link named like noise, to a folder outside
        os.symlink(os.path.join(self.out, "file.pyc"), os.path.join(self.wt, "link.pyc"))
        os.symlink(target, os.path.join(self.wt, "linkdir"))  # a link to a folder: not noise, so it stays
        left = self.clear()
        self.assertEqual(sorted(p for _c, p in left), ["linkdir"], left)
        self.assertFalse(os.path.lexists(os.path.join(self.wt, ".umwayi")))
        self.assertFalse(os.path.lexists(os.path.join(self.wt, "link.pyc")))
        self.assertTrue(os.path.lexists(os.path.join(self.wt, "linkdir")))
        self.assertTrue(os.path.exists(os.path.join(target, "__pycache__", "a.pyc")), "the target of a link stays")
        self.assertTrue(os.path.exists(os.path.join(self.out, "file.pyc")))

    def test_a_path_that_resolves_outside_the_worktree_is_never_removed(self):
        a = os.path.join(self.out, "a.pyc")
        put(self.out, "a.pyc")
        os.makedirs(os.path.join(self.out, "d"))
        put(self.out, "d", "b.pyc")
        os.symlink(os.path.join(self.out, "d"), os.path.join(self.wt, "viadir"))
        rel_up = os.path.relpath(a, self.wt)  # a `..` path
        ok = gg.clear_noise(self.wt, [rel_up, a, "viadir/b.pyc", "../" + os.path.basename(self.wt) + "/../x.pyc"])
        self.assertFalse(ok)
        self.assertTrue(os.path.exists(a))
        self.assertTrue(os.path.exists(os.path.join(self.out, "d", "b.pyc")))
        # a symlinked folder named like noise, with a file named inside it
        os.symlink(os.path.join(self.out, "d"), os.path.join(self.wt, "__pycache__"))
        self.assertFalse(gg.clear_noise(self.wt, ["__pycache__/b.pyc"]))
        self.assertTrue(os.path.exists(os.path.join(self.out, "d", "b.pyc")))

    def test_a_file_of_a_sibling_worktree_stays(self):
        sib = os.path.join(self.out, "sibling")
        rs.git(self.root, "worktree", "add", "-q", "-b", "g0533-sibling", sib)
        put(sib, "__pycache__", "s.pyc")
        put(sib, ".umwayi", "mark")
        put(self.wt, "__pycache__", "x.pyc")
        self.assertEqual(self.clear(), [])
        self.assertTrue(os.path.exists(os.path.join(sib, "__pycache__", "s.pyc")))
        self.assertTrue(os.path.exists(os.path.join(sib, ".umwayi", "mark")))
        self.assertFalse(gg.clear_noise(self.wt, [os.path.relpath(os.path.join(sib, "__pycache__", "s.pyc"), self.wt)]))
        self.assertTrue(os.path.exists(os.path.join(sib, "__pycache__", "s.pyc")))

    def test_a_nested_repository_is_not_entered(self):
        nested = os.path.join(self.wt, "nested")
        os.makedirs(nested)
        rs.git(nested, "init", "-q")
        put(nested, "__pycache__", "n.pyc")
        put(nested, ".umwayi", "m")
        put(self.wt, "__pycache__", "x.pyc")
        left = self.clear()
        self.assertEqual(sorted(p.rstrip("/") for _c, p in left), ["nested"], left)
        self.assertTrue(os.path.exists(os.path.join(nested, "__pycache__", "n.pyc")))
        self.assertTrue(os.path.exists(os.path.join(nested, ".umwayi", "m")))
        # even when a path inside it is named to the deleter by hand
        self.assertFalse(gg.clear_noise(self.wt, ["nested/__pycache__/n.pyc"]))
        self.assertTrue(os.path.exists(os.path.join(nested, "__pycache__", "n.pyc")))
        self.assertTrue(os.path.isdir(os.path.join(nested, ".git")))


if __name__ == "__main__":
    unittest.main()
