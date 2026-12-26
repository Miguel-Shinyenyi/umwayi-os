"""G-0687b (e2e34, items builder N left open). Fakes and one real git pair of folders: no network, no helper.

R2-28 a conflict of main in shadow mode goes on to review (publish then hands it to a builder), R2-26 a read-only fetch of origin/main,
R2-23 the plan step names goals that share a file, and the person texts that remain in shadow mode."""
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goal as gl, goalci, goalfiles, goalgit as gg, goalrun as gr, goalsync
from umwayi.errors import UmwayiError

CONFLICT = (b"refused umwayi/gapfeed.py: conflict\n"
            b"Ask me first: these paths conflict and a command cannot judge them. The merge was aborted and nothing was changed.\n")


class ConflictGoesOnTests(unittest.TestCase):
    def run_obj(self, shadow=True, stale=False, status=()):
        run = object.__new__(gr._Run)
        run.root, run.worktree, run.goal, run.task = "r", "w", "G-0001", "T-01"
        run.said, run.tip = [], None
        run.say = run.said.append
        patches = [mock.patch.object(gr, "_shadow_root", return_value=shadow), mock.patch.object(gg, "stale", return_value=stale),
                   mock.patch.object(gr.GIT, "status", return_value=list(status)), mock.patch.object(gr.GIT, "head", return_value="a" * 40)]
        return run, patches

    def go(self, code=3, output=CONFLICT, **kw):
        run, patches = self.run_obj(**kw)
        gr._TOOL_OUT[0] = output
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(gr.clear_tool_output)
        return run, run.conflict_goes_on(code)

    def test_r2_28_a_conflict_in_shadow_mode_goes_on_with_one_line_and_no_person(self):
        run, went = self.go()
        self.assertTrue(went)
        self.assertEqual(run.tip, "a" * 40)
        self.assertEqual(len(run.said), 1)
        self.assertIn("publish hands the conflict to a builder", run.said[0])
        self.assertNotIn("waits for you", run.said[0])

    def test_r2_28_with_an_owner_the_old_park_applies(self):
        run, went = self.go(shadow=False)
        self.assertFalse(went)
        self.assertEqual(run.said, [])

    def test_r2_28_another_cause_a_stale_root_or_a_dirty_tree_still_parks(self):
        self.assertFalse(self.go(output=b"Ask me first: the tree has changes, so a merge could not be undone.\n")[1])
        self.assertFalse(self.go(stale=True)[1])
        self.assertFalse(self.go(status=[("M", "x.py")])[1])
        self.assertFalse(self.go(code=2)[1])


def git(path, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=path, check=True, capture_output=True)


class RefreshOriginTests(unittest.TestCase):
    def test_r2_26_the_fetch_moves_origin_main_alone_and_main_stays(self):
        with tempfile.TemporaryDirectory() as d:
            remote, root = os.path.join(d, "remote"), os.path.join(d, "root")
            os.mkdir(remote)
            git(remote, "init", "-q", "-b", "main")
            Path(remote, "a.txt").write_text("1\n")
            git(remote, "add", "a.txt")
            git(remote, "commit", "-q", "-m", "one")
            subprocess.run(["git", "clone", "-q", remote, root], check=True, capture_output=True)
            Path(remote, "a.txt").write_text("2\n")
            git(remote, "commit", "-q", "-am", "two")
            head = lambda ref: subprocess.run(["git", "rev-parse", ref], cwd=root, capture_output=True, text=True).stdout.strip()
            main_before, origin_before = head("refs/heads/main"), head("refs/remotes/origin/main")
            with mock.patch.object(goalsync, "_switched_off", return_value=None):
                self.assertTrue(goalsync.refresh_origin(root))
            self.assertEqual(head("refs/heads/main"), main_before)
            self.assertNotEqual(head("refs/remotes/origin/main"), origin_before)
            self.assertTrue(gg.stale(root), "the start now sees that main is behind")

    def test_r2_26_the_kill_switch_and_a_failed_fetch_give_false_and_never_raise(self):
        with mock.patch.object(goalsync, "_switched_off", return_value="kill"):
            self.assertFalse(goalsync.refresh_origin("r"))
        with mock.patch.object(goalsync, "_switched_off", return_value=None), \
                mock.patch.object(gg, "run_git", return_value=types.SimpleNamespace(ok=True)), \
                mock.patch.object(goalsync, "_git", side_effect=gg.GitError("x")):
            self.assertFalse(goalsync.refresh_origin("r"))


class PlanShareTests(unittest.TestCase):
    def views(self):
        task = lambda state: types.SimpleNamespace(state=state)
        return {"G-0001": types.SimpleNamespace(stopped=False, approved=True, tasks={"T-01": task("queued")}),
                "G-0002": types.SimpleNamespace(stopped=False, approved=True, tasks={"T-01": task("queued")}),
                "G-0003": types.SimpleNamespace(stopped=False, approved=True, tasks={"T-01": task("queued")})}

    def plans(self):
        table = {("G-0001", "T-01"): {"umwayi/gapfeed.py", "tests/test_a.py"}, ("G-0002", "T-01"): {"umwayi/gapfeed.py", "tests/test_b.py"},
                 ("G-0003", "T-01"): {"umwayi/other.py"}}
        return mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t)))

    def test_r2_23_two_planned_goals_that_share_a_file_are_named_and_ordered(self):
        with self.plans(), mock.patch.object(goalfiles.gs, "list_tasks", return_value=["T-01"]):
            found = goalfiles.plan_overlap("r", "G-0002", self.views())
            self.assertEqual(found, [("G-0001", ["umwayi/gapfeed.py"])])
            self.assertEqual(goalfiles.plan_overlap("r", "G-0003", self.views()), [])
            line = goalfiles.plan_share_line("G-0002", *found[0])
            self.assertIn("umwayi/gapfeed.py", line)
            self.assertIn("merge them into one goal", line)
            # the order rule: the lower goal id holds the file, the higher one waits
            with mock.patch.object(goalfiles.gs, "view", return_value=self.views()), mock.patch.object(goalfiles.gr, "task_budget_spent", return_value=False):
                self.assertEqual(goalfiles.earlier_conflict("r", "G-0002", "T-01")[:2], ("G-0001", "T-01"))
                self.assertIsNone(goalfiles.earlier_conflict("r", "G-0001", "T-01"))

    def test_r2_23_a_view_that_cannot_be_read_names_nothing(self):
        with mock.patch.object(goalfiles.gs, "view", side_effect=UmwayiError("x")):
            self.assertEqual(goalfiles.plan_overlap("r", "G-0001"), [])

    def test_r2_23_the_planner_is_asked_to_merge_goals_that_share_files(self):
        text = gr.planning_prompt("Do a thing.", "nonce")
        self.assertIn("merge the goals that share files", text)


class PersonTextTests(unittest.TestCase):
    def test_every_refusal_has_words_for_a_run_with_no_person(self):
        for reason in gg.SENTENCES:
            text = gg.Refused(reason).panel_text()
            self.assertNotIn("then answer", text)
            self.assertNotIn("git worktree remove", text)
            self.assertIn("nothing is asked of you", text)
        self.assertIn("umwayi/g-0001-t-01", gg.Refused("leftover", [("task-branch", "umwayi/g-0001-t-01")]).panel_text())
        self.assertIn("then answer", str(gg.Refused("leftover")), "the text for an owner stays")

    def start(self, shadow):
        said = []

        def finish(cause):
            raise StopIteration(cause)

        ns = types.SimpleNamespace(root="r", goal="G-0001", task="T-01", say=said.append, finish=finish, task_or_none=lambda: "T-01",
                                   clear_own_leftover=mock.Mock(), park_leftover_branch=mock.Mock(),
                                   discard_unused_worktree=mock.Mock(), move=mock.Mock())
        ns.check_start = lambda **kw: gr._Run.check_start(ns, **kw)
        ns.park_for_cap = lambda: gr._Run.park_for_cap(ns)  # G-0703b: in shadow mode the cap parks the task (the real method says its one line)
        # shadow mode ends in `_Done` (parked, queued again), a run with a person in `finish` (worktree_cap)
        with mock.patch.object(gg, "start_check", side_effect=gg.Refused("leftover", [("cap", "8")])), \
                mock.patch.object(gr, "free_worktrees", return_value=[]), mock.patch.object(gr, "_shadow_root", return_value=shadow), \
                mock.patch.object(gr, "_note_unrecorded"), mock.patch.object(gr.gs, "read_task", return_value={"state": "queued"}):
            with self.assertRaises(gr._Done if shadow else StopIteration):
                ns.check_start()
        return said

    def test_the_worktree_cap_line_names_no_command_in_shadow_mode(self):
        self.assertNotIn("git worktree remove", " ".join(self.start(True)))
        self.assertIn("git worktree remove", " ".join(self.start(False)))

    def test_the_fix_cap_line_of_the_ci_loop_says_the_panel_handles_it_in_shadow_mode(self):
        ctx = types.SimpleNamespace(root="r")
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            text = goalci._cap_who(ctx)
        self.assertIn("the panel handles it", text)
        self.assertNotIn("needs you", text)
        with mock.patch.object(gl, "_shadow_run", return_value=False):
            self.assertEqual(goalci._cap_who(ctx), "the task needs you (cause fix_cap).")


if __name__ == "__main__":
    unittest.main()
