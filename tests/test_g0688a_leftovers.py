"""G-0688a: leftovers of the final audit of the g0686 and g0687 work. Fakes and a local git remote only: no network, no helper CLI.
(1) no change tries are bounded per task; (2) the guide seat line is said by `_note_guide`; (3) the loop's refresh of origin/main;
(4) the answer lines of one task never contradict (R1-13)."""
from __future__ import annotations

import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0687c_partials import PassHarness
from umwayi import goal as gl, goalloop, goalrun as gr, goalsync, roleseats, rolerotation
from umwayi import goalpr  # noqa: F401  (the harness patches it)


def git(path, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=path, check=True, capture_output=True)


class NoChangeBoundTests(unittest.TestCase):
    """R2-02 follow up: builders that all exit 0 with no change must not make free tries for ever."""

    def run_try(self, events):
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=("failed", "builder"), blocked_failed=False, no_change_swap=True,
                            repair=False, capped=False, goal="G-0001", task="T-01", try_n=1)
        run.read_fix_events = lambda: list(events)
        run.record_event = lambda kind, data: events.append({"kind": kind, "data": data})
        run.say = mock.Mock()
        run.note_failed_try = mock.Mock()
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        with mock.patch.object(gr._Run, "move", return_value="moved"):
            gr._FixRun.move(run, "failed", "empty", facts=[("cause", {"word": "no_commit"})])
        return run

    def test_the_fourth_no_change_try_of_a_task_counts(self):
        events = []
        for _ in range(gr.NO_CHANGE_FREE):
            run = self.run_try(events)
            self.assertIn("NOT counted (no_commit", run.say.call_args.args[0])
        self.assertEqual([e["kind"] for e in events], ["no_change_free"] * gr.NO_CHANGE_FREE, "free tries write no fix_try event")
        run = self.run_try(events)  # the 4th
        self.assertIn("fix_try", [e["kind"] for e in events])
        self.assertEqual(events[-1]["data"]["result"], "failed")

    def test_the_bound_is_three(self):
        self.assertEqual(gr.NO_CHANGE_FREE, 3)


class GuideSeatLineTests(unittest.TestCase):
    def test_one_candidate_left_says_the_counted_pool_line(self):  # R2-15 (was a source text check)
        rows = [types.SimpleNamespace(name="u-a", platform="claude-code", writes=False, provider=None),
                types.SimpleNamespace(name="u-b", platform="codex", writes=False, provider=None),
                types.SimpleNamespace(name="u-c", platform="vibe", writes=False, provider=None)]
        said = []
        ctx = types.SimpleNamespace(root="/r", say=said.append)
        rolerotation._SAID.discard(("pool", "guide"))
        with mock.patch("umwayi.agents.load", lambda root: rows), mock.patch.object(roleseats, "out_today", lambda r: {"u-c"}), \
                mock.patch.object(roleseats, "guides_blocked", lambda r: {"u-b"}), mock.patch.object(roleseats, "cooling", lambda r, n=None: set()), \
                mock.patch.object(roleseats.clienable, "agent_is_on", lambda *a, **k: True), mock.patch.object(roleseats.probecount, "not_working", lambda *a: False), \
                mock.patch.object(rolerotation, "last_helpers", lambda r: {"guide": "claude-code"}), mock.patch.object(rolerotation, "save"), \
                mock.patch.object(roleseats, "mark"), mock.patch.object(roleseats, "mark_guide_tried"):
            goalloop._note_guide(ctx, "u-a")
            goalloop._note_guide(ctx, "u-a")  # said once per slice
        self.assertEqual([x for x in said if x.startswith("Draw: guide seat:")],
                         ["Draw: guide seat: 1 of 3 agents can be drawn (out_today 1, unproven_today 1)."])


class RefreshOriginLoopTests(PassHarness):
    def clone(self, d):
        remote, root = os.path.join(d, "remote"), os.path.join(d, "root")
        os.mkdir(remote)
        git(remote, "init", "-q", "-b", "main")
        Path(remote, "a.txt").write_text("1\n")
        git(remote, "add", "a.txt")
        git(remote, "commit", "-q", "-m", "one")
        subprocess.run(["git", "clone", "-q", remote, root], check=True, capture_output=True)
        Path(remote, "a.txt").write_text("2\n")
        git(remote, "commit", "-q", "-am", "two")
        return remote, root

    def test_r2_26_a_busy_take_main_still_brings_origin_main_up_and_the_line_is_said_once_per_task(self):
        with tempfile.TemporaryDirectory() as d:
            remote, root = self.clone(d)
            head = lambda path, ref: subprocess.run(["git", "rev-parse", ref], cwd=path, capture_output=True, text=True).stdout.strip()
            before = head(root, "refs/remotes/origin/main")
            busy = types.SimpleNamespace(line="main was not updated: a goal run is going.", busy=True, moved=False, current=False)
            said, st = [], goalloop._State()
            with mock.patch.object(goalsync, "_switched_off", return_value=None):
                for _ in range(2):  # two passes over the same task with one loop state
                    self.run_pass(gr.Outcome(0, "queued", "", "waiting"), root=root, taken=busy, st=st, said=said, parallel=None)
            self.assertEqual([s for s in said if goalsync.FETCH_LINE in s].__len__(), 1, said)
            self.assertNotEqual(head(root, "refs/remotes/origin/main"), before)
            self.assertEqual(head(root, "refs/remotes/origin/main"), head(remote, "refs/heads/main"), "origin/main is current")


class AnswerLinesTests(unittest.TestCase):
    """R1-13: for a task that cannot start now, in shadow mode, the answer never says the next start stops at once for budget."""

    def answer(self, shadow):
        said = []
        t = {"packet": {"budget_uu": 420}, "spent_uu": 420, "state": "queued"}
        ctx = types.SimpleNamespace(root=Path("/r"), now=1, when="w", panel="panel_answer", say=lambda *a: said.extend(a), env=lambda: types.SimpleNamespace(sleep=None))
        note = ["Allowance: goal G-0001 task T-01: not added yet, the task cannot start now (leftover). It is added by the next yes, once the task can start."]
        lock = mock.MagicMock()
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _owner=mock.DEFAULT, _exists=mock.DEFAULT, _free_for_yes=mock.DEFAULT,
                                 _tamper_check=mock.DEFAULT, _answer_locked=mock.Mock(return_value=lock), _shadow_run=mock.Mock(return_value=shadow),
                                 _grant_allowance=mock.Mock(return_value=note)), \
                mock.patch.object(gl.gs, "repair"), mock.patch.object(gl.gs, "answer_approval"), mock.patch.object(gl.gs, "read_task", return_value=t), \
                mock.patch.object(gl.gr, "task_budget_spent", return_value=True), mock.patch.object(gl.gr, "resume_point", return_value=None), \
                mock.patch.object(gl.gr, "answered_cap_point", return_value=None):
            gl._answer(ctx, "G-0001", "T-01", "yes")
        return "\n".join(said)

    def test_shadow_mode_names_the_wait_and_never_the_stop_for_budget(self):
        text = self.answer(True)
        self.assertIn("cannot start now (leftover)", text)
        self.assertIn("the loop starts it by itself", text)
        self.assertNotIn("stops at once", text)
        self.assertNotIn("stop at once", text)

    def test_the_rerun_lines_of_a_pending_allowance_never_say_the_stop(self):
        t = {"packet": {"budget_uu": 420}, "spent_uu": 420}
        self.assertNotIn("stops at once", "\n".join(gl.rerun_lines(t, True)))
        self.assertIn("stops at once", "\n".join(gl.rerun_lines(t, False)))


if __name__ == "__main__":
    unittest.main()
