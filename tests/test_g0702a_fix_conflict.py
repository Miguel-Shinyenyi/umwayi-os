"""G-0702a (e2e36 lines 1384-1386: E36-04): `tools.merge_main` ended with exit 3 (merge_conflict) inside a FIX try. `conflict_case` accepted only a
plain task run, so the conflict was never given to a builder: the try ended `main_behind_origin`, was not counted and started again. Real git,
a real bare remote, a fake builder (the fixture of tests/test_g0689a_conflict_plan_base.py)."""
import unittest

from tests.test_g0689a_conflict_plan_base import Conflict
from umwayi import goalrun as gr


class FixTryConflict(Conflict):
    def run_obj(self, builder):
        run = super().run_obj(builder)
        run.__class__ = gr._FixRun  # the fix try's own class, as `run_fix_try` makes it
        return run

    def test_a_fix_try_conflict_is_resolved_by_a_fresh_builder_on_the_task_branch(self):
        run = self.merge(lambda remaining, checks: self.resolve(remaining, checks))
        run.merge_main()
        self.assertEqual(self.asked, ["umwayi/gapfeed.py"])
        self.assertEqual(run.tip, self.git_head())
        self.assertNotEqual(run.tip, self.own_tip)
        self.assertFalse([s for s in run.said if "waits for you" in s])
        self.assertTrue([s for s in run.said if "resolved and committed" in s])

    def test_a_stale_root_names_the_clause_once_and_parks(self):
        from unittest import mock
        from umwayi import goalgit as gg
        run = self.merge(lambda remaining, checks: self.resolve(remaining, checks))
        run.note_merge_failed = lambda code: None
        run.finish = mock.Mock(side_effect=RuntimeError("parked"))
        run.own_diff = ("", self.own_tip)
        with mock.patch.object(gg, "stale", return_value=True), self.assertRaises(RuntimeError):
            run.merge_main()
        self.assertEqual([s for s in run.said if "not handed to a builder" in s],
                         ["Goal G-0001 task T-01: the conflict with main is not handed to a builder: the root is behind origin."])

    def git_head(self):
        from tests.test_g0689a_conflict_plan_base import git
        return git(self.tree, "rev-parse", "HEAD")


if __name__ == "__main__":
    unittest.main()
