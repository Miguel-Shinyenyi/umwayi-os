"""N35 (Q-1937, Q-1940): the snapshot before the end steps, the checksum taken while the tar is written, the one line per save,
and the helper `--version` calls side by side. Each time cost is reproduced with a fixture that counts calls or sleeps."""
import hashlib
import os
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, snapshot
from tests.test_deploy_container import Case


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_home(base: Path) -> Path:
    home = base / "home"
    (home / "root" / "src").mkdir(parents=True)
    (home / ".cache").mkdir()
    (home / "root" / "src" / "a.txt").write_text("a" * 3000)
    (home / "root" / "b.txt").write_text("b" * 1000)
    (home / ".cache" / "big.bin").write_bytes(os.urandom(500_000))
    return home


class HashWhileWritingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home, self.store = make_home(self.base), self.base / "vol"

    def test_save_does_not_read_the_tar_back_and_the_checksum_is_right(self):
        calls = []
        real = snapshot._sha256
        with mock.patch.object(snapshot, "_sha256", lambda p: calls.append(str(p)) or real(p)):
            n = snapshot.save(self.home, self.store)
        self.assertEqual(n, 1)
        self.assertEqual(calls, [], "old code: one read back of the whole tar (`_sha256(tmp)`)")
        tar, sums = snapshot._paths(self.store, 1)
        self.assertEqual(sums.read_text().strip(), hashlib.sha256(tar.read_bytes()).hexdigest())
        self.assertTrue(snapshot.valid(self.store, 1))
        with tarfile.open(tar) as t:
            self.assertIn("./root/b.txt", t.getnames())

    def test_a_read_back_costs_one_pass_over_the_file_and_the_new_save_costs_none(self):
        reads = []
        real_open = open

        def counting(path, mode="r", *a, **k):
            f = real_open(path, mode, *a, **k)
            if "r" in mode and "b" in mode and str(path).endswith(".tar.tmp"):
                reads.append(str(path))
            return f
        with mock.patch("builtins.open", counting):
            snapshot.save(self.home, self.store)
        self.assertEqual(reads, [])

    def test_the_delta_checksum_is_right_too(self):
        snapshot.save(self.home, self.store)
        (self.home / "root" / "new.txt").write_text("new " * 100)
        os.utime(self.home / "root" / "new.txt", (time.time() + 5, time.time() + 5))
        self.assertEqual(snapshot.save_delta(self.home, self.store), 1)
        self.assertTrue(snapshot.valid_delta(self.store, 1))

    def test_one_line_per_save_names_mb_files_seconds_and_the_biggest_folders(self):
        lines = []
        ticks = iter(range(0, 1000, 2))
        snapshot.save(self.home, self.store, log=lines.append, clock=lambda: float(next(ticks)))
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^Snapshot 1 saved: \d+ MB, \d+ files, tar \d+ s, hash \d+ s; biggest folders: ")
        self.assertIn(".cache 0 MB", lines[0])
        self.assertLess(lines[0].index(".cache"), lines[0].index("root"))  # the 0.5 MB folder before the 4 KB one

    def test_only_the_ten_biggest_folders_are_named(self):
        for i in range(14):
            d = self.home / f"d{i:02d}"
            d.mkdir()
            (d / "f").write_bytes(b"x" * (i + 1) * 100_000)
        lines = []
        snapshot.save(self.home, self.store, log=lines.append)
        self.assertEqual(lines[0].count(" MB, "), 10, lines[0])  # the total, then nine separators between ten folders
        self.assertIn("d13 ", lines[0])
        self.assertNotIn("d00 ", lines[0])

    def test_a_save_that_fails_says_nothing(self):
        lines = []
        self.assertIsNone(snapshot.save(self.base / "missing", self.store, log=lines.append))
        self.assertEqual(lines, [])


class BeforeEndTests(Case):
    def test_the_slice_says_the_skip_and_the_final_save_line(self):
        r = self.slice()
        self.assertEqual(r["exit"], 0)
        self.assertTrue(any(ln == container.LINE_BEFORE_END_SKIPPED % "toy" for ln in self.out), self.out)
        self.assertEqual(len([ln for ln in self.out if ln.startswith("Snapshot ") and " saved: " in ln]), 1, self.out)

    def test_an_error_exit_keeps_the_save_before_the_end_steps(self):
        clock = Clock()
        self.in_driver = lambda: setattr(clock, "t", 900.0)
        self.driver_exit = 1
        with mock.patch.object(container, "_mono", clock), mock.patch.object(container, "FLAG_EVERY_S", 3600):
            r = self.slice()
        self.assertEqual(r["saved"], 2)
        self.assertFalse(any(ln == container.LINE_BEFORE_END_SKIPPED % "toy" for ln in self.out))

    def test_a_kill_in_the_end_steps_of_a_clean_slice_is_covered_by_the_delta(self):
        """The reason of the old save (G-0724e): a preemption inside the end steps lost the slice. Now the delta of `_save_on_term` holds it."""
        clock = Clock()
        self.in_driver = lambda: setattr(clock, "t", 900.0)

        def killed(*a, **k):
            container.TERM_SEEN.set()
            raise SystemExit(143)
        self.addCleanup(container.TERM_SEEN.clear)
        with mock.patch.object(container, "_mono", clock), mock.patch.object(container, "FLAG_EVERY_S", 3600), \
                mock.patch.object(container.sessionstore, "save_changed", killed):
            with self.assertRaises(SystemExit):
                self.slice()
        self.assertTrue(any(ln.startswith("project toy: SIGTERM:") for ln in self.out), self.out)
        self.assertTrue(any("no snapshot before the end steps" in ln for ln in self.out), self.out)


class VersionThreadsTests(unittest.TestCase):
    NAMES = [name for name in container.HELPER_COMMANDS][:6]

    def which(self, name):
        return "/bin/" + name if name in self.NAMES else None

    def test_the_calls_run_side_by_side_and_keep_their_order(self):
        seen, live = [], [0, 0]
        lock = threading.Lock()

        def slow(path):
            with lock:
                live[0] += 1
                live[1] = max(live[1], live[0])
            time.sleep(0.2)
            with lock:
                live[0] -= 1
                seen.append(path)
            return "1.2." + str(len(path))
        began = time.monotonic()
        got = container.helper_versions(self.which, slow)
        took = time.monotonic() - began
        self.assertEqual(list(got), [n for n in container.HELPER_COMMANDS if n in self.NAMES])
        self.assertEqual(len(seen), len(self.NAMES))
        self.assertGreater(live[1], 1, "old code: one call at a time")
        self.assertLess(took, 0.2 * len(self.NAMES) * 0.7, took)

    def test_the_pool_is_bounded(self):
        live, top, lock = [0], [0], threading.Lock()

        def slow(path):
            with lock:
                live[0] += 1
                top[0] = max(top[0], live[0])
            time.sleep(0.05)
            with lock:
                live[0] -= 1
            return "1.0.0"
        container.helper_versions(lambda name: "/bin/" + name, slow)
        self.assertLessEqual(top[0], container.VERSION_WORKERS)

    def test_a_call_that_says_unknown_keeps_its_place(self):
        got = container.helper_versions(self.which, lambda p: "unknown" if p.endswith(self.NAMES[1]) else "3.3.3")
        self.assertEqual(got[self.NAMES[1]] if self.NAMES[1] in got else "x", "unknown")

    def test_no_helper_on_the_path_gives_an_empty_answer(self):
        self.assertEqual(container.helper_versions(lambda name: None, lambda p: "1.0.0"), {})


if __name__ == "__main__":
    unittest.main()
