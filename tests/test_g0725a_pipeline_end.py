"""G-0725a (guide reviews G-0415 and G-0416, e2e 50). Fakes only at the gh and git seams: no network, no helper.

1. One test from a green, accepted pull request whose veto window has ended: the merge step runs once, `publish_next` runs once after it.
2. The driver's end hold and the loop's pick count fix tries with the SAME input (`goalloop.fix_holds`), a branch only task included.
3. Finish mode end to end: a merged pull request that is not recorded yet is active; after the record the pipeline is empty and the run ends.
   `set_flag` with kind finish writes `{VOLUMES}/{id}/FINISH` (its body is run on a fake volume, the modal package is not needed).
"""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, panelstep, projects as pj, rootstate
from tests import test_g0702f_driver_budget as budget_base
from tests import test_g0717x_merge_path as base
from tests import test_g0723a_finish_mode as finish_base
from umwayi import finish, gapfeed, goal as gl, goalfix, goalloop, goalstate as gs, panel

HEAD = base.HEAD
STATE = rootstate.RootState


class MergeThenPublish(unittest.TestCase):
    """The set up of the watcher tests of G-0717x (fake GitHub, fake clock, a planted vote)."""
    setUp, plant_vote, make = base.Watcher.setUp, base.Watcher.plant_vote, base.Watcher.make

    def test_an_ended_window_runs_the_merge_once_and_publish_next_once_after_it(self):
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"7": {"head": HEAD, "at": self.clock - 1}}), encoding="utf-8")  # the window ended
        d = self.make()
        d.stop_asked = lambda: False
        d.main_has = lambda sha: True
        order, recorded, publishes = [], [], []
        facts = {"paths": ["docs/a.md"], "merged": False, "mergeable": True, "ci_green": True}

        def do_merge(root, number, head):
            order.append(("merge", number, head))
            return True

        def finish_step(root, number, head, **kw):  # the real `panelstep.finish`; fakes only for gh and git
            return panelstep.finish(root, number, head, gh=lambda r, n: facts, head_of=lambda r, n: HEAD, do_merge=do_merge, **kw)

        reads = [[("G-M0170", "T-01"), ("G-M0171", "T-01")], [("G-M0171", "T-01")]]
        sticky = [("G-M0171", "T-01")]  # n02 (guide note 2): a second publish after the first still finds a ready task, so a double publish is seen
        with mock.patch.object(panelstep, "behind_main", return_value=False), mock.patch.object(panelstep, "limit_number_taken", return_value=False), \
                mock.patch.object(panelstep, "shadow_backup", return_value=True), mock.patch.object(panelstep, "_consume_owner_rows"), \
                mock.patch.object(panelstep, "merge_commit", return_value="c" * 40), \
                mock.patch.object(panelstep, "record_merged", side_effect=lambda root, g, t, sha, out: recorded.append((g, t, sha)) or order.append(("record",)) or True), \
                mock.patch.object(goalloop, "_unpublished", side_effect=lambda c: reads.pop(0) if reads else list(sticky)), \
                mock.patch.object(goalloop, "_task_pending", side_effect=lambda c, p: p), mock.patch.object(goalloop.goalpr, "memo_end"), \
                mock.patch.object(goalloop, "_publish", side_effect=lambda *a, **kw: order.append(("publish",))) as pub, \
                mock.patch.object(goalloop, "publish_next", wraps=goalloop.publish_next) as pub_next, \
                mock.patch.object(gl, "make_ctx", wraps=gl.make_ctx) as make_ctx:
            asked = []
            self.assertEqual(d.merge_judged(finish=finish_step, merge=lambda *a, **kw: asked.append(a) or ("not_merged", "must_not_run")), 1)
        self.assertEqual(asked, [])  # the window ended: no vote again, the finish step ran
        self.assertEqual([o for o in order if o[0] == "merge"], [("merge", 7, HEAD)])  # the merge step ran exactly once, at the judged head
        self.assertEqual(pub.call_count, 1)  # publish_next published exactly once
        self.assertEqual([c.args[1] for c in pub_next.call_args_list], [7])  # n02, note 2: one publish_next call for the one merge: a double publish fails here
        self.assertEqual([o for o in order if o[0] == "publish"], [("publish",)])  # n02, note 2: a skipped publish leaves this list empty and fails here
        self.assertEqual([o[0] for o in order], ["merge", "record", "publish"])  # merge, then the record that frees the files, then the publish
        self.assertEqual(recorded, [("G-0001", "T-01", "c" * 40)])
        self.assertTrue(make_ctx.called)
        self.assertTrue([x for x in self.said if "was merged at the head that was judged, after the veto window" in x])
        self.assertEqual([x for x in self.said if x.startswith("Publish next")],
                         ["Publish next: pull request #7 was merged. Goal G-M0170 task T-01, the oldest ready task, is published now."])


class Wanted(budget_base.Case):
    """G-0415 note 2: both counts pass the same `holds` input to `goalfix.fix_try_ready`."""

    def tasks(self):
        return {("G-1", "T"): "failed", ("G-2", "T"): "queued", ("G-3", "T"): "queued", ("G-4", "T"): "stopped"}

    def driver_count(self, held):
        d = self.make()
        state = STATE(False, 0, (), self.tasks(), (), {})
        records = {(g, "T"): {"id": "T", "state": s, "branch": "x"} for (g, _t), s in self.tasks().items()}
        with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: 0), \
                mock.patch.object(goalfix, "read_measure", lambda root: ([], set())), \
                mock.patch.object(gs, "read_task", lambda root, g, t: records[(g, t)]), \
                mock.patch.object(goalloop, "_holds_pull_request", lambda ctx, g, t: False), \
                mock.patch.object(goalloop, "_holds_branch", lambda ctx, g, t: g in held):
            return d.fix_ready_keys()

    def loop_count(self, held):
        total = 0
        for g, s in (("G-1", "failed"), ("G-2", "queued"), ("G-3", "queued"), ("G-4", "stopped")):
            with mock.patch.object(goalloop, "_tasks_of_open_goal", return_value=[{"id": "T", "state": s}]), \
                    mock.patch.object(goalloop, "_holds_pull_request", lambda ctx, gg, t: False), \
                    mock.patch.object(goalloop, "_holds_branch", lambda ctx, gg, t: gg in held), \
                    mock.patch.object(gl, "_events", return_value=([], None)):
                total += goalloop._ready_fix_tries(mock.Mock(root="."), g, goalloop._State())
        return total

    def test_a_branch_only_task_is_ready_in_the_loop_and_in_the_driver(self):  # old driver: counted failed tasks only, the loop counted the branch holder too
        for held in ((), ("G-2",), ("G-2", "G-3")):
            self.assertEqual(len(self.driver_count(held)), self.loop_count(held), held)
        self.assertEqual(self.driver_count(("G-2",)), {("G-1", "T"), ("G-2", "T")})
        self.assertEqual(self.driver_count(()), {("G-1", "T")})  # a stopped task and a queued task with no work are never ready, in both

    def test_both_calls_pass_the_one_fix_holds_to_the_one_test(self):
        import inspect
        self.assertIn("goalloop.fix_holds", inspect.getsource(driver.Driver.fix_ready_keys))
        self.assertIn("fix_holds(", inspect.getsource(goalloop._ready_fix_tries))
        self.assertIn("holds, failed, aside", inspect.getsource(goalloop._ready_fix_tries))
        self.assertIn("goalfix.fix_try_ready(v, holds", inspect.getsource(driver.Driver.fix_ready_keys))

    def test_fix_holds_never_raises(self):
        with mock.patch.object(goalloop, "_holds_pull_request", side_effect=RuntimeError("x")):
            self.assertFalse(goalloop.fix_holds(mock.Mock(), "G-1", {}))


class FinishEnd(finish_base.Case):
    """G-0416 note 5: finish mode from the flag to the end of the run, with the real driver functions."""

    def test_a_merged_pull_request_not_recorded_is_active_and_after_the_record_the_run_ends(self):
        d = self.make()
        (self.home / driver.FINISH_FLAG).touch()
        tasks = {("G-1", "T-01"): "in review"}
        state = lambda: STATE(False, 0, (), dict(tasks), (), {k: 7 for k, v in tasks.items() if v == "in review"})  # noqa: E731
        recorded = []

        def record(root, goal, task, sha, out):
            tasks[(goal, task)] = "merged"
            recorded.append((goal, task, sha))
            return True

        d.main_has = lambda sha: True
        d.stop_asked = lambda: False
        with mock.patch.object(rootstate, "read", lambda r, day: state()), mock.patch.object(d, "fix_ready_keys", lambda: set()):
            self.assertTrue(d.finish_mode())
            self.assertFalse(d.finish_end())  # GitHub says merged, nothing recorded: the task is still in review, so it counts as active
            self.assertFalse(d.finish_tick())
            self.assertEqual(d.finish_pipeline()[0].active, ("goal G-1 task T-01",))
            self.assertFalse([x for x in self.out if finish.EMPTY_LINE in x])
            self.assertEqual(d.record_merged(view=lambda root, n: "c" * 40, record=record), 1)  # the real record path
            self.assertEqual(recorded, [("G-1", "T-01", "c" * 40)])
            self.assertTrue(d.finish_end())  # the pipeline is empty: the run ends in order
            self.assertTrue(d.finish_tick())
        self.assertIn(f"Project {d.p.id}: " + finish.EMPTY_LINE, self.out)
        self.assertIn(f"Project {d.p.id}: " + finish.LINE_DONE.format(id="goal G-1 task T-01", word="merged"), self.out)

    def test_set_flag_with_kind_finish_writes_the_finish_file_on_the_volume(self):
        src = (Path(driver.__file__).resolve().parent / "modal_projects.py").read_text(encoding="utf-8")
        fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "set_flag")
        fn.decorator_list = []  # the `@app.function(...)` line needs the modal package; the body does not
        with tempfile.TemporaryDirectory() as vol:
            project = pj.Project("self", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-self", "queue.md", 50, "0 */6 * * *", True, "MIT")
            commits = []

            class Vol:
                def commit(self):
                    commits.append(1)
            ns = {"pj": pj, "PROJECTS": [project], "VOLUMES": vol, "volumes": {"self": Vol()}}
            exec(compile(ast.fix_missing_locations(ast.Module([fn], [])), "set_flag", "exec"), ns)
            flag = Path(vol) / "self" / "FINISH"
            (Path(vol) / "self").mkdir()
            self.assertEqual(ns["set_flag"]("self", True, "finish"), "project self: finish flag set")
            self.assertTrue(flag.exists())
            self.assertFalse((Path(vol) / "self" / "STOP").exists())
            self.assertEqual(ns["set_flag"]("self", False, "finish"), "project self: finish flag gone")
            self.assertFalse(flag.exists())
            self.assertEqual(ns["set_flag"]("self", True), "project self: stop flag set")  # the default kind is still stop
            self.assertTrue((Path(vol) / "self" / "STOP").exists())
            self.assertTrue(ns["set_flag"]("self", True, "bogus").startswith("No: the kind of flag"))
            self.assertEqual(len(commits), 3)


if __name__ == "__main__":
    unittest.main()
