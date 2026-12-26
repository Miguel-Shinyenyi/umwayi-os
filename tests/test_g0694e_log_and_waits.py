"""G-0694e (e2e35 findings S3-08, S2-10, S1-16, S1-10, S2-05, S1-12, S2-06, S1-18, S3-14, S3-04, S3-02): each fix is shown with a real function, a fake
root, a fake clock or a real local remote. Each test fails on the code before G-0694e."""
import os
import subprocess
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import notify, rootstate as rs
from deploy.driver import Driver
from umwayi import gapfeed, goal as gl, goalloop, goallog, goalrun as gr, goalstate as gs, goalsync, logbook, panelbackup

T1 = ("G-0001", "T-01")


def git(path, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=path, check=True, capture_output=True)


class RecordCauseTests(unittest.TestCase):
    def test_a_failed_step_says_the_class_and_the_step_and_no_path(self):
        err = OSError(28, "No space left on device", "/secret/folder/T-01.events.jsonl")

        def boom():
            raise err
        with self.assertRaises(gs.RecordFailed) as got:
            gs._run_step("event", boom)
        self.assertEqual(got.exception.step, 4)
        self.assertIn("event: OSError (T-01.events.jsonl)", got.exception.cause)
        self.assertNotIn("/secret", got.exception.cause)
        self.assertNotIn("space", got.exception.cause)

    def test_an_event_write_that_fails_names_the_errno(self):
        with tempfile.TemporaryDirectory() as d:
            w = goallog.Writer(Path(d, "missing-folder", "T-01.events.jsonl"), lambda: 1_800_000_000)
            with self.assertRaises(goallog.LogWriteFailed) as got:
                w.append("poll", {})
        self.assertEqual(got.exception.cause, "FileNotFoundError ENOENT")
        self.assertEqual(str(got.exception), gs.RECORD_FAILED)  # the fixed line is unchanged

    def test_the_run_says_the_cause_on_its_own_line(self):
        said = []
        fake = types.SimpleNamespace(say=said.append)
        gr._Run.say_record_failed(fake, "entry: LogbookBusy")
        self.assertEqual(said, [gs.RECORD_FAILED, "Cause of the record failure: entry: LogbookBusy."])

    def test_a_goal_lock_that_stays_busy_says_why(self):
        said = []

        class Busy:
            def __enter__(self):
                raise gs.GoalLockBusy("held")

        fake = types.SimpleNamespace(root="r", env=types.SimpleNamespace(sleep=lambda s: None), say=said.append)
        fake.say_record_failed = lambda cause="": gr._Run.say_record_failed(fake, cause)
        with mock.patch.object(gr.gs, "lock", lambda root: Busy()):
            with self.assertRaises(gr._Done):
                gr._Run.take_goal_lock(fake)
        self.assertEqual(said[0], gs.RECORD_FAILED)
        self.assertIn("GoalLockBusy", said[1])

    def test_a_logbook_lock_held_by_another_lane_is_waited_out_not_a_failed_record(self):
        """Two writers: lane A holds the logbook lock for 0.4 s, lane B starts its fix try and needs the lock (wait 0.1 s)."""
        with tempfile.TemporaryDirectory() as d:
            held, release = threading.Event(), threading.Event()

            def lane_a():
                with logbook._lock(Path(d)):
                    held.set()
                    release.wait(5)
            t = threading.Thread(target=lane_a)
            t.start()
            self.assertTrue(held.wait(5))
            threading.Timer(0.4, release.set).start()
            with mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.1), mock.patch.object(gs, "BUSY_PAUSE_S", 0.05):
                gs._run_step("check", gs._check_logbook, d, "2026-12-26")  # old code: RecordFailed at step 1
            t.join()

    def test_a_logbook_lock_that_never_clears_still_ends_with_a_cause(self):
        with mock.patch.object(logbook, "check_writable", side_effect=logbook.LogbookBusy("busy")), mock.patch.object(gs, "_pause", lambda s: None):
            with self.assertRaises(gs.RecordFailed) as got:
                gs._run_step("check", gs._check_logbook, "r", "2026-12-26")
        self.assertIn("LogbookBusy", got.exception.cause)


class ShadowReadTests(unittest.TestCase):
    def test_a_main_goal_that_is_being_rewritten_does_not_end_the_panels_grace(self):
        """e2e35: asks promised 6 h more were denied 23 min later, in one pass. One read of an empty main goal said `not shadow`."""
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "main-goal.md")
            path.write_text("")  # the sync has truncated it and not yet written it

            def pause(_s):
                path.write_text("# Main goal\n\n## Current module\nShadow mode\n")
            with mock.patch.object(panelbackup, "_pause", pause):
                self.assertTrue(panelbackup.shadow_on(d))
                self.assertEqual(gs.grace_s(d), gs.PANEL_GRACE_S)

    def test_a_root_with_no_main_goal_is_not_shadow_and_does_not_wait(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(panelbackup, "_pause", side_effect=AssertionError("must not wait")):
            self.assertFalse(panelbackup.shadow_on(d))

    def test_a_task_in_the_panels_grace_is_not_denied_while_the_file_is_half_written(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "main-goal.md")
            path.write_text("")
            path_text = "## Current module\nShadow mode\n"
            with mock.patch.object(panelbackup, "_pause", lambda s: path.write_text(path_text)):
                self.assertGreater(gs.grace_s(d), 0)


class RefreshTests(unittest.TestCase):
    def test_a_main_that_is_current_is_fetched_again_for_the_same_task(self):
        """e2e35 S1-12: the first fetch found main current; the remote moved; the next start of the same task within 300 s did not fetch, so it judged by the old ref."""
        goalsync._FETCHED.clear()
        self.addCleanup(goalsync._FETCHED.clear)
        with tempfile.TemporaryDirectory() as d:
            remote, root = os.path.join(d, "remote"), os.path.join(d, "root")
            os.mkdir(remote)
            git(remote, "init", "-q", "-b", "main")
            Path(remote, "a.txt").write_text("1\n")
            git(remote, "add", "a.txt")
            git(remote, "commit", "-q", "-m", "one")
            subprocess.run(["git", "clone", "-q", remote, root], check=True, capture_output=True)
            head = lambda: subprocess.run(["git", "rev-parse", "refs/remotes/origin/main"], cwd=root, capture_output=True, text=True).stdout.strip()
            now = [1000.0]
            with mock.patch.object(goalsync, "_switched_off", return_value=None):
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-01", clock=lambda: now[0]))  # main is current: nothing is kept
                Path(remote, "a.txt").write_text("2\n")
                git(remote, "commit", "-q", "-am", "two")
                now[0] += 10
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-01", clock=lambda: now[0]))
            tip = subprocess.run(["git", "rev-parse", "main"], cwd=remote, capture_output=True, text=True).stdout.strip()
            self.assertEqual(head(), tip, "the remote moved and the second start fetched it")


class SliceEndTests(unittest.TestCase):
    def test_a_pull_request_opened_by_another_loop_is_counted(self):
        st = goalloop._State()
        st.published0 = {("G-1", "T-01")}
        with mock.patch.object(goalloop, "_published_now", return_value={("G-1", "T-01"), ("G-M0117", "T-01")}):
            opened = goalloop.opened_this_slice(types.SimpleNamespace(root="r"), st)
        self.assertEqual(opened, (("G-M0117", "T-01"),))
        text = goalloop.slice_end_text(0, 700, 0, 0, halted=4, opened=opened)
        self.assertTrue(text.startswith("Slice end: opened the pull request of goal G-M0117 task T-01"))
        self.assertNotIn("no PR because", text)

    def test_with_no_new_pull_request_the_line_is_the_old_one(self):
        st = goalloop._State()
        st.published0 = {("G-1", "T-01")}
        with mock.patch.object(goalloop, "_published_now", return_value={("G-1", "T-01")}):
            self.assertEqual(goalloop.opened_this_slice(types.SimpleNamespace(root="r"), st), ())


class QueuedWordTests(unittest.TestCase):
    def test_a_queued_task_is_an_approved_task(self):
        """e2e35 line 1589: `No approved task is queued` above nine queued tasks."""
        ctx = types.SimpleNamespace(root=Path("/r"))
        rec = {"state": "queued", "dropped": False, "reason": "answered"}
        with mock.patch.object(goalloop, "_split_waiting", return_value=([], [])), mock.patch.object(goalloop.gs, "list_goals", return_value=["G-1"]), \
                mock.patch.object(goalloop.gs, "read_goal", return_value={"stopped": False, "approved": True}), \
                mock.patch.object(goalloop.gs, "list_tasks", return_value=["T-01", "T-02"]), mock.patch.object(goalloop.gs, "read_task", return_value=rec):
            line = goalloop.none_queued_line(ctx)
        self.assertNotIn("No approved task is queued", line)
        self.assertIn("2 approved tasks are queued and wait for their turn", line)


class OwnerListTests(unittest.TestCase):
    def listing(self, shadow):
        ctx = types.SimpleNamespace(root=Path("/r"), now=1)
        rec = {"state": "in review", "dropped": False, "reason": "checked"}
        with mock.patch.object(goalloop.kill, "stopped", return_value=False), mock.patch.object(goalloop, "_panel_day", return_value=set()), \
                mock.patch.object(goalloop, "_split_waiting", return_value=([], [])), mock.patch.object(goalloop, "_panel_on", return_value=False), \
                mock.patch.object(goalloop.gs, "list_goals", return_value=["G-1"]), \
                mock.patch.object(goalloop.gs, "read_goal", return_value={"stopped": False, "approved": True, "plan": None, "refused": False}), \
                mock.patch.object(goalloop.gs, "list_tasks", return_value=["T-01"]), mock.patch.object(goalloop.gs, "read_task", return_value=rec), \
                mock.patch.object(goalloop.goalpr, "own_number_read", return_value=(571, True)), mock.patch.object(goalloop, "_over_budget", return_value=None), \
                mock.patch.object(goalloop, "_open_mode", return_value=False), mock.patch.object(gl, "_shadow_run", return_value=shadow):
            return goalloop.waiting_for_owner(ctx)

    def test_a_task_in_review_is_not_an_owner_item_in_shadow_mode(self):
        self.assertEqual(self.listing(True), [])
        self.assertEqual(self.listing(False), ["goal G-1 task T-01 is in review: merge pull request #571"])


class NoticeKindTests(unittest.TestCase):
    def kinds(self, shadow, state):
        old = rs.RootState(False, 0, (), {}, (), {})
        new = rs.RootState(False, 0, (), {T1: state}, (), {}, shadow=shadow)
        return [m.kind for m in notify.events("self", "2026-12-26", old, new, 100) if state in m.key]

    def test_a_stopped_task_does_not_say_needs_you_when_there_is_no_user(self):
        self.assertEqual(self.kinds(True, "stopped"), ["note"])
        self.assertEqual(self.kinds(False, "stopped"), ["owner"])
        self.assertEqual(notify.KINDS["note"][1], "For your information")


class SaidOnceTests(unittest.TestCase):
    def test_the_vote_skipped_line_is_said_once_for_a_task_in_a_slice(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            fake = types.SimpleNamespace(root=d, environ={"UMWAYI_SLICE_ID": "slice-1"}, out=said.append)
            fake_gap = types.SimpleNamespace(LINE_CANNOT_MOVE="Vote skipped: goal %s task %s waits (%d of %d, held by %s).", open_count=lambda r: 0, MAX_OPEN=5,
                                             holders=lambda r: "none")
            for _ in range(4):  # four passes (four Driver objects each said it once before)
                Driver._say_cannot_move(fake, fake_gap, "G-M0119", "T-01")
        self.assertEqual(len(said), 1)


class BuilderContextTests(unittest.TestCase):
    def test_the_context_line_is_said_when_the_builder_starts_in_shadow_mode(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            Path(d, "main-goal.md").write_text("# Main goal\n\nText.\n\n## Current module\nShadow mode\n")
            fake = types.SimpleNamespace(root=d, env=types.SimpleNamespace(now=lambda: 1_800_000_000, environ={}), say=said.append)
            gr._CONTEXT_CACHE.clear()
            with mock.patch("umwayi.datarule.reads_user_text", return_value=True):
                gr._Run.say_builder_context(fake, "u-builder")
        self.assertEqual(len(said), 1, said)
        self.assertTrue(said[0].startswith("Panel: builder u-builder has context "))
        self.assertIn("before it starts", said[0])

    def test_no_line_outside_shadow_mode(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            fake = types.SimpleNamespace(root=d, env=types.SimpleNamespace(now=lambda: 1, environ={}), say=said.append)
            gr._Run.say_builder_context(fake, "u-builder")
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
