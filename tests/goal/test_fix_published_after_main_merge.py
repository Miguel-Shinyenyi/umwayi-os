"""Seen live on 2026-12-13 (pull request 394): a fix try passed on the task's branch after the head of its pull request
had its one main merge try. The CI step ended at "already had its one repair try for this head" and never reached the
publish of the passed fix, so the pull request stayed in conflict and held its goal. A passed fix try that waits to be
published is looked at first."""
import types
import unittest
from unittest import mock

from umwayi import goalci, goallog

HEAD, TIP = "a" * 40, "b" * 40
MINE = [("G-0001", "T-01", 7, "umwayi/g-0001-t-01")]


class OrderTests(unittest.TestCase):
    def step(self, held=(), events=(), tip=TIP, unpassed=False, waits=True):
        self.lines, self.published = [], []

        def publish(ctx, say, held_, said, repo, goal, task, number, branch, head, new):
            self.published.append((number, head, new))
            return True

        ctx = types.SimpleNamespace(root="/nowhere")
        with mock.patch.object(goalci, "_killed", lambda c: False), \
                mock.patch.object(goalci.goalpush, "origin_repo", lambda root: "o/r"), \
                mock.patch.object(goalci, "_published", lambda c: list(MINE)), \
                mock.patch.object(goalci.shutil, "which", lambda name: "/usr/bin/gh"), \
                mock.patch.object(goalci.goalpr, "open_numbers", lambda repo: [7]), \
                mock.patch.object(goalci, "one_of", lambda root, kind, mine: mine), \
                mock.patch.object(goalci, "read_head", lambda gh, repo, number, branch: HEAD), \
                mock.patch.object(goalci, "_events", lambda c, g, t: list(events)), \
                mock.patch.object(goalci.gr.GIT, "branch_tip", lambda root, branch: tip), \
                mock.patch.object(goalci.gr, "unpassed_repair", lambda root, g, t: unpassed), \
                mock.patch.object(goalci, "_unpublished_fix", lambda c, g, t, branch, head, new: waits), \
                mock.patch.object(goalci, "_publish_fix", publish):
            return goalci.step(ctx, self.lines.append, set(held), said=set())

    MERGED = [{"kind": goallog.MAIN_MERGE_KIND, "data": {"head": HEAD}}]

    def test_a_passed_fix_try_is_published_though_the_head_had_its_main_merge_try(self):
        self.assertTrue(self.step(events=self.MERGED))
        self.assertEqual(self.published, [(7, HEAD, TIP)])
        self.assertEqual(self.lines, [])

    def test_the_same_when_this_loop_itself_made_the_main_merge_try(self):
        self.assertTrue(self.step(held=[("main", "G-0001", "T-01", HEAD)]))
        self.assertEqual(self.published, [(7, HEAD, TIP)])

    def test_with_no_passed_fix_waiting_the_head_keeps_its_one_try(self):
        for kw in ({"waits": False}, {"tip": HEAD}, {"unpassed": True}):
            self.assertFalse(self.step(events=self.MERGED, **kw), kw)
            self.assertEqual(self.published, [], kw)
            self.assertTrue(any("already had its one repair try for this head" in line for line in self.lines), kw)


if __name__ == "__main__":
    unittest.main()
