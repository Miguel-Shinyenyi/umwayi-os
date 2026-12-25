"""G-0677q (e2e32 items 1 to 5 of the goal side): the no commit line, the rotation after a no_commit try, the approval that waits for
the goal lock, the parked leftover branch and the cap of an agy build run. Fakes only: no helper, no network, no subprocess."""
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import goal as gl, goalfix as gf, goalrun as gr, goalstate as gs


def fix_event(n, cause, builder="u-a"):
    return {"kind": gf.FIX_TRY_KIND, "data": {"try_n": n, "result": "failed", "cause": cause, "builder": builder}}


class NoCommitLineTests(unittest.TestCase):
    def run_note(self, tail, changed, commits):
        said = []
        res = NS(code=0, reader=NS(tail=tail, out=list(tail), err_tail=[]))
        fake = NS(goal="G-0001", task="T-01", say=said.append, keep_why=lambda lines: None, builder_now=lambda: "u-bedrock-aider-gptoss20b",
                  supervisor_commits=lambda: commits)
        fake.__dict__["_last_run"] = {"builder": (100, res)}
        git = NS(status=lambda root, path: [("M", f"f{i}.py") for i in range(changed)])
        with mock.patch("umwayi.roleseats.mark_out"):
            gr._Run.note_fast_no_commit(fake, git, "wt", "root")
        return said

    def test_one_fixed_line_says_tree_and_commit_and_the_last_line_stays_last(self):
        said = self.run_note(["I changed things", "tokens 5", "Budget: run settled, unknown 100 UU"], 2, True)
        self.assertEqual(len(said), 2, said)
        self.assertIn("left 2 changed path(s)", said[0])
        self.assertIn("tree changed yes", said[0])
        self.assertIn("umwayi commits for this platform: yes", said[0])
        self.assertNotIn("f0.py", said[0])
        self.assertIn("and no commit (exit class", said[1])
        self.assertIn("last line: I changed things / tokens 5.", said[1])
        self.assertNotIn("Budget", said[1])

    def test_no_change_and_no_commit_for_the_platform(self):
        said = self.run_note(["nothing to do"], 0, False)
        self.assertIn("tree changed no", said[0])
        self.assertIn("umwayi commits for this platform: no", said[0])

    def test_only_budget_lines_leave_no_last_line(self):
        self.assertIsNone(gr._helper_last_words(NS(tail=["Budget: x"], out=[])))

    def test_last_words_are_cut_and_scrubbed(self):
        got = gr._helper_last_words(NS(tail=["one", "mail a@example.com", "two", "three", "four"], out=[]))
        self.assertEqual(got, "two / three / four")
        long = gr._helper_last_words(NS(tail=[" ".join(["word"] * 100)], out=[]))
        self.assertLessEqual(len(long), gr.NO_COMMIT_LAST_MAX)


class RotationAfterNoCommitTests(unittest.TestCase):
    def test_last_no_commit_try_is_seen(self):
        self.assertTrue(gf.last_try_no_commit([fix_event(1, "no_commit")]))
        self.assertTrue(gf.last_try_no_commit([fix_event(1, "check_failed"), fix_event(2, "no_commit")]))

    def test_other_causes_and_empty_are_not(self):
        self.assertFalse(gf.last_try_no_commit([]))
        self.assertFalse(gf.last_try_no_commit([fix_event(1, "no_commit"), fix_event(2, "check_failed")]))
        self.assertFalse(gf.last_try_no_commit([{"kind": "x", "data": {}}, "bad", None]))

    def test_a_single_no_commit_is_no_repeat_cause_but_still_rotates(self):
        events = [fix_event(1, "no_commit")]
        self.assertIsNone(gf.repeat_cause(events))
        self.assertTrue(gf.last_try_no_commit(events))
        a = [NS(name=n, platform=p, writes=True) for n, p in (("u-a", "x"), ("u-b", "y"))]
        with mock.patch.object(gr, "_may_build_fix", lambda ag: True):
            self.assertEqual(gr.next_fix_builder(a, "u-a", avoid={"u-a"}, known=["u-a", "u-b"]), "u-b")


class ApproveWaitsTests(unittest.TestCase):
    def test_a_busy_lock_is_waited_for_and_then_taken(self):
        calls = []

        class Lock:
            def __enter__(self):
                return self

        def lock(root):
            calls.append(1)
            if len(calls) < 3:
                raise gs.GoalLockBusy("busy")
            return Lock()
        sleeps = []
        with mock.patch.object(gl.gs, "lock", lock):
            got = gl._approve_locked(NS(root="r"), sleep=sleeps.append, rand=lambda: 0.5)
        self.assertIsInstance(got, Lock)
        self.assertEqual(sleeps, [0.375, 0.75])  # rand fixed at 0.5: 0.25 base + 0.5 * 0.25, then 0.5 base * 1.5

    def test_a_lock_that_stays_busy_ends_in_the_old_fixed_line(self):
        sleeps = []

        def lock(root):
            raise gs.GoalLockBusy("busy")
        with mock.patch.object(gl.gs, "lock", lock):
            with self.assertRaises(gl.Refused) as cm:
                gl._approve_locked(NS(root="r"), sleep=sleeps.append, rand=lambda: 0.5)
        self.assertEqual(str(cm.exception), "Another umwayi goal command holds the goal lock. Nothing changed.")
        self.assertAlmostEqual(sum(sleeps), gl.APPROVE_LOCK_S)
        self.assertLessEqual(max(sleeps), gl.APPROVE_LOCK_CAP_S)

    def test_backoff_grows_is_capped_and_jitters(self):
        low = [gl.lock_backoff(n, lambda: 0.0) for n in range(6)]
        high = [gl.lock_backoff(n, lambda: 1.0) for n in range(6)]
        self.assertEqual(low, [0.25, 0.5, 1.0, 2.0, 2.5, 2.5])
        self.assertEqual(high, [0.5, 1.0, 2.0, 4.0, 5.0, 5.0])


class ParkLeftoverTests(unittest.TestCase):
    def fake(self, tip="a" * 40, ancestor=True, task="T-01"):
        said = []
        git = NS(branch_tip=lambda root, b: tip, is_ancestor=lambda root, t: ancestor)
        return NS(root="r", goal="G-0001", task=task, branch="umwayi/g-0001-t-01", say=said.append, task_or_none=lambda: task, leftover_age=lambda: None), said, git

    def park(self, fake, git, found, renamed=True):
        with mock.patch.object(gr, "GIT", git), mock.patch.object(gr.gg, "first_free_kept", lambda *a: "umwayi/kept/g-0001-t-01-1"), \
                mock.patch.object(gr.gg, "rename_kept", mock.Mock(return_value=renamed)) as rn:
            return gr._Run.park_leftover_branch(fake, found), rn

    def test_a_merged_branch_is_parked_with_one_line(self):
        fake, said, git = self.fake()
        ok, _ = self.park(fake, git, [("task-branch", "umwayi/g-0001-t-01")])
        self.assertTrue(ok)
        self.assertEqual(len(said), 1)
        self.assertIn("parked as umwayi/kept/g-0001-t-01-1", said[0])

    def test_a_branch_with_unmerged_commits_stays_and_is_said(self):
        fake, said, git = self.fake(ancestor=False)
        ok, rn = self.park(fake, git, [("task-branch", "umwayi/g-0001-t-01")])
        self.assertFalse(ok)
        rn.assert_not_called()
        self.assertIn("Nothing was deleted", said[0])

    def test_a_folder_or_other_found_is_not_touched(self):
        fake, said, git = self.fake()
        for found in ([("folder", "/x")], [("task-branch", "umwayi/g-0001-t-01"), ("cap", "8")], [("task-branch", "umwayi/other")]):
            ok, rn = self.park(fake, git, found)
            self.assertFalse(ok)
            rn.assert_not_called()

    def test_a_plan_run_and_a_failed_rename_do_nothing(self):
        fake, said, git = self.fake(task=None)
        self.assertFalse(self.park(fake, git, [("task-branch", "umwayi/g-0001-t-01")])[0])
        fake, said, git = self.fake()
        self.assertFalse(self.park(fake, git, [("task-branch", "umwayi/g-0001-t-01")], renamed=False)[0])
        self.assertEqual(said, [])


class AgyRunEndTests(unittest.TestCase):
    def after(self, why, tail):
        said, ended = [], []

        class Stop(Exception):
            pass

        def finish(word, **kw):
            ended.append(word)
            raise Stop()
        res = NS(why=why, reader=NS(tail=tail), guard=(), broker_lost=False, unchecked=0, over=False)
        fake = NS(goal="G-0001", task="T-01", say=said.append, keep_why=lambda l: None, finish=finish, builder_now=lambda: "u-agy-build", bench_denied_builder=lambda: None)  # G-0679c: the bench is tested in test_g0679c_close
        with mock.patch.object(gr, "_note_result"):
            try:
                gr._Run.after_stop(fake, "builder", res)
            except Stop:
                pass
        return said, ended

    def test_a_denial_ends_the_run_with_the_denied_word_in_the_line(self):
        said, ended = self.after("helper_denied", ["working", "write was denied here"])
        self.assertEqual(ended, ["helper_denied"])
        self.assertIn("'denied'", said[0])
        self.assertIn(gr.gp.HELPER_DENIED_TEXT, said[0])

    def test_the_time_cap_ends_as_no_commit_and_names_the_path(self):
        said, ended = self.after("agy_time_cap", [])
        self.assertEqual(ended, ["no_commit"])
        self.assertIn("next fix try draws another builder", said[0])

    def test_agy_builder_reads_the_platform(self):
        fake = NS(root="r", builder_now=lambda: "u-agy-build")
        with mock.patch.object(gr.agents, "load", lambda r: []), mock.patch.object(gr.agents, "find", lambda a, n: NS(platform="antigravity")):
            self.assertTrue(gr._Run.agy_builder(fake))
        with mock.patch.object(gr.agents, "load", lambda r: []), mock.patch.object(gr.agents, "find", lambda a, n: NS(platform="codex")):
            self.assertFalse(gr._Run.agy_builder(fake))


class PatchReuseTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wt = Path(self.tmp.name) / "wt"
        self.wt.mkdir()
        (self.wt / "a.py").write_text("one\ntwo\nthree\n")
        self.patch = Path(self.tmp.name) / "T-01.outside.patch"

    def write(self, text):
        self.patch.write_text(text)

    GOOD = ("diff --git a/a.py b/a.py\nindex 1..2 100644\n--- a/a.py\n+++ b/a.py\n@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n")

    def test_a_fitting_patch_and_an_untracked_file_are_put_in(self):
        from umwayi import goalpatch
        self.write(self.GOOD)
        (self.patch.parent / "T-01.outside").mkdir()
        (self.patch.parent / "T-01.outside" / "b.py").write_text("new\n")
        n, why = goalpatch.reuse(self.patch, self.wt, lambda rel: True)
        self.assertEqual((n, why), (2, None))
        self.assertEqual((self.wt / "a.py").read_text(), "one\nTWO\nthree\n")
        self.assertEqual((self.wt / "b.py").read_text(), "new\n")

    def test_a_refused_path_writes_nothing(self):
        from umwayi import goalpatch
        self.write(self.GOOD)
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: False), (0, "path_refused"))
        self.assertEqual((self.wt / "a.py").read_text(), "one\ntwo\nthree\n")

    def test_a_hunk_that_does_not_fit_or_a_binary_writes_nothing(self):
        from umwayi import goalpatch
        self.write(self.GOOD.replace("-two", "-zzz"))
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "no_match"))
        self.write("diff --git a/a.py b/a.py\nGIT binary patch\n")
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "unsupported"))
        self.assertEqual((self.wt / "a.py").read_text(), "one\ntwo\nthree\n")

    def test_an_untracked_file_already_there_refuses_all(self):
        from umwayi import goalpatch
        self.write(self.GOOD)
        (self.patch.parent / "T-01.outside").mkdir()
        (self.patch.parent / "T-01.outside" / "a.py").write_text("x\n")
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "no_match"))
        self.assertEqual((self.wt / "a.py").read_text(), "one\ntwo\nthree\n")


class RefillOpenModeTests(unittest.TestCase):
    def test_a_task_without_a_figure_does_not_block_in_open_mode(self):
        with mock.patch.object(gr.gs, "read_goal", return_value={"goal_budget_uu": 10, "plan_budget_uu": 1}), \
                mock.patch.object(gr.gs, "list_tasks", return_value=[]), mock.patch.object(gr.budget, "open_mode", return_value=True):
            self.assertIsNone(gr.budget_block("r", "G-0001", "T-01"))
        with mock.patch.object(gr.gs, "read_goal", return_value={"goal_budget_uu": 10, "plan_budget_uu": 1}), \
                mock.patch.object(gr.gs, "list_tasks", return_value=[]), mock.patch.object(gr.budget, "open_mode", return_value=False):
            self.assertEqual(gr.budget_block("r", "G-0001", "T-01"), "task")


if __name__ == "__main__":
    unittest.main()
