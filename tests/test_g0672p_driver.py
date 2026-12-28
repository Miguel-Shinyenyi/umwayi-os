"""G-0672p: the rest of the e2e28 log faults. B36 (each relayed line gets its own time), B11 (small store passes say nothing, the next line has
their total), B6 (sign in probes run at most four at once, answers in order, a failing probe says None), Q-1326 (the panel is looked at in
the first second of a slice with lanes). Fakes only, no network, no subprocess."""
from __future__ import annotations

import datetime
import io
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import container, driver, sessionstore


class RelayTests(unittest.TestCase):
    def test_the_loop_child_is_started_unbuffered_so_its_lines_come_one_by_one(self):
        seen = {}
        d = driver.Driver.__new__(driver.Driver)
        d.root, d.mono = Path("/x"), time.monotonic
        d.spawn = lambda argv, env: seen.update(env=env) or SimpleNamespace(stdout=iter(()), poll=lambda: 0)
        d.out = lambda line: None
        d.tail = []
        d.p = SimpleNamespace(id="toy")
        d._start({"A": "1"})
        self.assertEqual(seen["env"]["PYTHONUNBUFFERED"], "1")
        self.assertEqual(seen["env"]["A"], "1")

    def test_each_relayed_line_is_stamped_when_it_is_printed(self):
        times = iter(datetime.datetime(2026, 12, 25, 10, 0, s, tzinfo=datetime.timezone.utc) for s in range(5))
        buf = io.StringIO()
        with mock.patch.object(driver, "_now", lambda: next(times)), redirect_stdout(buf):
            driver._print("[toy] one")
            driver._print("[toy] two")
        stamps = [line.split(" ")[0] for line in buf.getvalue().splitlines()]
        self.assertEqual(stamps, ["2026-12-25T10:00:00Z", "2026-12-25T10:00:01Z"])


class StoreQuietTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.sess = self.home / "root" / ".umwayi" / "sessions"
        self.sess.mkdir(parents=True)
        self.lines, self.seen = [], {}

    def run_pass(self, force=False):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force)

    def test_later_small_passes_are_quiet_and_the_slice_end_line_carries_their_total(self):
        (self.sess / "a.json").write_text("{}")
        self.assertEqual(self.run_pass(), 1)
        self.assertEqual(len(self.lines), 1)
        for n in range(3):
            (self.sess / "a.json").write_text('{"n": %d}' % n)
            self.assertEqual(self.run_pass(), 1)
        self.assertEqual(len(self.lines), 1, "three small passes said nothing")
        (self.sess / "a.json").write_text('{"n": 9}')
        self.assertEqual(self.run_pass(force=True), 1)
        self.assertEqual(len(self.lines), 3, self.lines)
        self.assertRegex(self.lines[1], r"^Session store: 3 small pass\(es\) before this one saved 3 changed, \d+ KB in total\.$")
        self.assertRegex(self.lines[2], r"^Session store: 1 unit\(s\) changed, 0 unchanged and skipped, \d+ KB\.$")


class ProbeTests(unittest.TestCase):
    def test_at_most_four_probes_run_at_once_and_the_answers_keep_the_order(self):
        live, peak, lock = [0], [0], threading.Lock()

        def probe(cli):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            with lock:
                live[0] -= 1
            if cli == "bad":
                raise RuntimeError("no")
            return cli != "out"

        clis = ["a", "b", "out", "c", "bad", "d", "e", "f"]
        got = container.probe_all(probe, clis)
        self.assertEqual(got, [True, True, False, True, None, True, True, True])
        self.assertLessEqual(peak[0], container.SIGNIN_PROBE_THREADS)
        self.assertGreater(peak[0], 1)
        self.assertEqual(container.SIGNIN_PROBE_THREADS, 4)

    def test_one_cli_and_none_run_in_the_calling_thread(self):
        names = []
        self.assertEqual(container.probe_all(lambda c: names.append(threading.current_thread().name) or True, ["a"]), [True])
        self.assertEqual(names, [threading.current_thread().name])
        self.assertEqual(container.probe_all(lambda c: True, []), [])

    def test_the_slow_line_names_the_parallel_limit(self):
        line = container.signin_probe_line("toy", 500)
        self.assertRegex(line, r"at most 4 at once")


class FirstLookTests(unittest.TestCase):
    def test_the_first_panel_look_is_in_the_first_second(self):
        self.assertEqual(driver.PANEL_FIRST_LOOK_S, 1)
        self.assertLess(driver.PANEL_FIRST_LOOK_S, driver.PANEL_LOOK_S)
        src = Path(driver.__file__).read_text(encoding="utf-8")
        self.assertRegex(src, r"elif lanes and \(tick % PANEL_LOOK_S == 0 or tick == PANEL_FIRST_LOOK_S\):")


if __name__ == "__main__":
    unittest.main()
