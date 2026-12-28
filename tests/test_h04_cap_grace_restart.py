"""H04 (Q-1805/Q-1827 E49-01/E49-21, Q-1831 E49-25, Q-1832 E49-26): the body cap that shrinks again, the Aider no change cause, the changed files saved
inside the SIGTERM grace, and the ask clock line after a restart. No network, no key."""
import os
import signal
import tempfile
import time
import unittest
from pathlib import Path

from deploy import container, snapshot
from umwayi import aiderbedrock, askclock, goalrun

MODEL = "amazon.nova-lite-v1:0"


class BodyCapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_e49_01_the_learned_cap_goes_down_again_for_a_body_over_the_limit(self):
        self.assertEqual(aiderbedrock.cap_of(self.root, MODEL), 1048576)
        (Path(self.root) / ".umwayi").mkdir()
        (Path(self.root) / ".umwayi" / aiderbedrock.CAPS_FILE).write_text('{"%s": 1029712}' % MODEL)  # the cap of the log: learned before
        self.assertEqual(aiderbedrock.cap_of(self.root, MODEL), 1029712)
        self.assertTrue(aiderbedrock.learn_cap(self.root, MODEL, 1048576, 1058531), "the 413 of e49 must teach a smaller cap")
        self.assertEqual(aiderbedrock.cap_of(self.root, MODEL), 1029712 - (1058531 - 1048576) - aiderbedrock.LEARN_MARGIN)

    def test_the_fit_keeps_the_body_under_the_limit_after_two_refusals(self):
        """A worktree of files that Aider adds, a fixed part that Aider adds besides (repo map, history: 40000 bytes). The body is what fit keeps plus that part."""
        work = Path(self.root) / "w"
        work.mkdir()
        names = []
        for i in range(40):
            (work / f"file_{i}.py").write_bytes(b"x" * 30000)
            names.append(f"file_{i}.py")
        prompt = "Change " + " ".join(names)
        extra, limit = 68131, 1048576  # with 33 files kept the body is 1058531 bytes, as in e49

        def body():
            text, kept, left, base = aiderbedrock.fit_prompt(prompt, work, MODEL, aiderbedrock.cap_of(self.root, MODEL))
            return base + sum(30000 for _ in kept) + extra
        (Path(self.root) / ".umwayi").mkdir()
        (Path(self.root) / ".umwayi" / aiderbedrock.CAPS_FILE).write_text('{"%s": 1029712}' % MODEL)
        for _ in range(4):
            now = body()
            if now <= limit:
                break
            self.assertTrue(aiderbedrock.learn_cap(self.root, MODEL, limit, now), f"the cap must go down for a body of {now}")
        self.assertLessEqual(body(), limit)


class NoChangeTests(unittest.TestCase):
    def test_the_causes_of_an_aider_run_that_exited_0_with_no_change(self):
        self.assertEqual(aiderbedrock.no_change_cause("Tokens: 743 sent, 333 received.\nAgent finished exit 0")[0], "no_edit_block")
        self.assertEqual(aiderbedrock.no_change_cause("Agent finished exit 0")[0], "no_model_reply")
        self.assertEqual(aiderbedrock.no_change_cause("litellm.BadRequestError: BedrockException - Input Tokens Exceeded: Number of input tokens exceeds maximum length")[0],
                         "input_too_long")
        self.assertEqual(aiderbedrock.no_change_cause("litellm.APIConnectionError: boom\nTokens: 1 sent, 2 received.")[0], "aider_error")
        self.assertIsNone(aiderbedrock.no_change_cause("Applied edit to a.py\nTokens: 1 sent, 2 received."))

    def test_aiders_own_size_error_is_read_as_the_routes_400(self):
        class R:
            out = ["litellm.BadRequestError: BedrockException - Input Tokens Exceeded: Number of input tokens exceeds maximum length"]
            tail = err_tail = []
        got = goalrun.proxy_400(R())
        self.assertEqual(got[0], goalrun.PROXY_400_TOO_LONG)

        class Q:
            out = ["I think the context window of this model is nice."]
            tail = err_tail = []
        self.assertIsNone(goalrun.proxy_400(Q()), "a plain sentence is no error")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class GraceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home, self.store, self.new = base / "home", base / "vol", base / "new"
        (self.home / "root").mkdir(parents=True)

    def work(self, name, text):
        path = self.home / "root" / name
        path.write_text(text)
        return path

    def test_the_interval_save_alone_restores_the_work_up_to_the_last_interval(self):
        """E49-02: two preemptions restored 202 (saved None). With the 10 minute save the restart takes the state of minute 10, and loses minutes 10 to 18."""
        clock = Clock()
        live = container.SliceSnapshots(self.home, self.store, 600.0, clock)
        self.work("a.txt", "minute 0")
        clock.t = 600
        self.work("a.txt", "minute 10")
        self.assertEqual(live.save(), 1)
        clock.t = 1080
        self.work("a.txt", "minute 18")  # the container is stopped here
        self.assertEqual(snapshot.restore(self.store, self.new), 1)
        self.assertEqual((self.new / "root" / "a.txt").read_text(), "minute 10")

    def test_the_delta_saved_at_sigterm_brings_back_minute_18(self):
        clock = Clock()
        live = container.SliceSnapshots(self.home, self.store, 600.0, clock)
        self.work("a.txt", "minute 10")
        self.work("old.txt", "kept")
        self.assertEqual(live.save(), 1)
        self.work("a.txt", "minute 18")
        self.work("b.txt", "new file")
        self.assertEqual(live.on_term(), 1)
        self.assertEqual(snapshot.restore(self.store, self.new), 1)
        self.assertEqual((self.new / "root" / "a.txt").read_text(), "minute 18")
        self.assertEqual((self.new / "root" / "b.txt").read_text(), "new file")
        self.assertEqual((self.new / "root" / "old.txt").read_text(), "kept")
        self.assertIn("unpacked on top", container.restored_line(self.store, 1))

    def test_the_delta_is_small_and_stops_at_its_budget(self):
        big = self.home / "root" / "big"
        big.mkdir()
        for i in range(30):
            (big / f"f{i}").write_text("x" * 100)
        self.assertEqual(snapshot.save(self.home, self.store), 1)
        old = time.time() - 3600
        for i in range(30):
            os.utime(big / f"f{i}", (old, old))
        self.work("changed.txt", "c")
        self.assertEqual(snapshot.save_delta(self.home, self.store), 1)
        import tarfile
        with tarfile.open(snapshot._delta_paths(self.store, 1)[0]) as t:
            names = [m.name for m in t.getmembers()]
        self.assertEqual(names, ["./root/changed.txt"], "only the changed file, not the 30 old ones")
        ticks = iter(range(0, 1000))
        self.assertEqual(snapshot.save_delta(self.home, self.store, budget_s=0.0, clock=lambda: next(ticks)), 1)
        with tarfile.open(snapshot._delta_paths(self.store, 1)[0]) as t:
            self.assertEqual(t.getmembers(), [], "a budget of 0 s adds no file and the delta is still whole")

    def test_a_bad_delta_is_not_unpacked_and_a_new_full_snapshot_removes_it(self):
        self.work("a.txt", "v1")
        self.assertEqual(snapshot.save(self.home, self.store), 1)
        self.work("a.txt", "v2")
        self.assertEqual(snapshot.save_delta(self.home, self.store), 1)
        snapshot._delta_paths(self.store, 1)[1].write_text("0" * 64 + "\n")
        self.assertEqual(snapshot.restore(self.store, self.new), 1)
        self.assertEqual((self.new / "root" / "a.txt").read_text(), "v1")
        self.assertEqual(snapshot.save(self.home, self.store), 2)
        self.assertFalse(snapshot._delta_paths(self.store, 1)[0].exists())

    def test_q1849_a_delta_that_cannot_be_unpacked_keeps_the_good_base(self):
        """Audit of e50: a delta with a good checksum whose tar fails to unpack must not send the restore to an older snapshot over a half restored home."""
        import tarfile
        from unittest import mock
        self.work("a.txt", "v1")
        self.assertEqual(snapshot.save(self.home, self.store), 1)
        self.work("a.txt", "v2")
        self.assertEqual(snapshot.save(self.home, self.store), 2)
        self.work("a.txt", "v3")
        self.assertEqual(snapshot.save_delta(self.home, self.store), 2)
        real = snapshot._unpack
        delta = str(snapshot._delta_paths(self.store, 2)[0])

        def broken(tar_path, home):
            if str(tar_path) == delta:
                raise tarfile.TarError("unreadable delta")
            return real(tar_path, home)

        with mock.patch.object(snapshot, "_unpack", broken):
            self.assertEqual(snapshot.restore(self.store, self.new), 2)
        self.assertEqual((self.new / "root" / "a.txt").read_text(), "v2")

    def test_no_snapshot_no_delta(self):
        self.assertIsNone(snapshot.save_delta(self.home, self.store))

    def test_the_sigterm_handler_sets_the_flag_and_exits(self):
        container.TERM_SEEN.clear()
        previous = container._on_term()
        try:
            handler = signal.getsignal(signal.SIGTERM)
            with self.assertRaises(SystemExit):
                handler(signal.SIGTERM, None)
            self.assertTrue(container.TERM_SEEN.is_set())
        finally:
            container._restore_term(previous)
            container.TERM_SEEN.clear()

    def test_the_grace_is_shorter_than_the_full_save_and_the_budget_fits_it(self):
        self.assertLess(snapshot.DELTA_BUDGET_S, 30)


class TermSaveTests(unittest.TestCase):
    """Q-1806, Q-1849: the SIGTERM save of run_slice (the finally block) with a fake SliceSnapshots."""

    class FakeLive:
        def __init__(self, got=2, error=None):
            self.got, self.error, self.calls = got, error, 0

        def on_term(self):
            self.calls += 1
            if self.error:
                raise self.error
            return self.got

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / "store"
        self.said, self.commits = [], []
        container.TERM_SEEN.set()
        self.addCleanup(container.TERM_SEEN.clear)
        self.project = type("P", (), {"id": "demo"})()

    def run_it(self, live):
        container._save_on_term(self.project, self.store, live, self.said.append, lambda: self.commits.append(1))

    def test_the_delta_is_saved_the_cut_is_marked_and_the_line_is_said(self):
        live = self.FakeLive(got=2)
        self.run_it(live)
        self.assertEqual(live.calls, 1)
        self.assertTrue((self.store / snapshot.CUT).exists())
        self.assertEqual(self.said, [container.TERM_SAVED_LINE % ("demo", 2, int(container.TERM_BUDGET_S))])
        self.assertEqual(self.commits, [1])

    def test_a_failing_save_says_one_line_with_the_type(self):
        self.run_it(self.FakeLive(error=OSError("volume gone")))
        self.assertEqual(self.said, [container.TERM_FAILED_LINE % ("demo", "OSError")])  # old code: [] (a bare pass)

    def test_without_a_term_nothing_runs(self):
        container.TERM_SEEN.clear()
        live = self.FakeLive()
        self.run_it(live)
        self.assertEqual((live.calls, self.said), (0, []))


class RestartTests(unittest.TestCase):
    def test_a_cut_container_is_known_by_its_mark_or_by_a_lease_that_ran_out(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(snapshot.was_cut(d, 1000))
            self.assertTrue(snapshot.take_lease(d, 1000, 100))
            self.assertFalse(snapshot.was_cut(d, 1050), "a lease that is still running belongs to a live container")
            self.assertTrue(snapshot.was_cut(d, 1200), "a lease that ran out: its container died")
            snapshot.release(d)
            self.assertFalse(snapshot.was_cut(d, 1200))
            self.assertTrue(snapshot.mark_cut(d))
            self.assertTrue(snapshot.was_cut(d, 1200))
            snapshot.clear_cut(d)
            self.assertFalse(snapshot.was_cut(d, 1200))

    def test_the_restore_line_and_the_ask_clock_line_say_a_restart_redid_the_slice(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotIn("restart", container.restored_line(d, 202))
            self.assertIn("this restart redid that slice", container.restored_line(d, 202, True))
        stop = (1_000_000, 1_000_000 + 9000)
        self.assertIn("no slice ran for 2 h 30 min", askclock.line(stop))
        line = askclock.line(stop, True)
        self.assertNotIn("no slice ran", line)
        self.assertIn("a restart redid the slice", line)
        self.assertIn("2 h 30 min", line)


if __name__ == "__main__":
    unittest.main()
