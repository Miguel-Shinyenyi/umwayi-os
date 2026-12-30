"""n55 N1 (guide review of PR 610): the seek reader of `LogTail` cannot see a change before its 4096 byte anchor, so a full checked read must come on a
bound. Real files in scratch folders, no helper. The bound is counted in reads (polls), not in wall time: one poll is REFUSAL_POLL_S (15 s)."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from umwayi import goalrun as gr, logbook


def add(root, i):
    logbook.append(root, logbook.Entry("2026-12-30", "umwayi check", "No rule gave Ask me first; action type: tool_shell; command word: git", f"call {i}", "nothing"))


def raw_row(i, prev=None):
    """A valid row written by hand after an edit, because `logbook.append` itself refuses a logbook that fails its check."""
    return logbook.render(logbook.Entry("2026-12-30", "umwayi check", "No rule gave Ask me first; action type: tool_shell; command word: git", f"call {i}", "nothing"), prev)


class TamperBeforeTheAnchor(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n55-log-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for i in range(100):  # well over ANCHOR_BYTES
            add(self.root, i)
        self.path = self.root / logbook.LOGBOOK_NAME
        self.assertGreater(self.path.stat().st_size, 2 * gr.ANCHOR_BYTES)

    def tamper_then_append(self):
        data = self.path.read_bytes()
        self.assertIn(b"call 1\n", data)
        self.path.write_bytes(data.replace(b"call 1\n", b"call 9\n", 1))  # an EARLIER row, far before the anchor, same size
        with open(self.path, "ab") as f:
            f.write(raw_row(100).encode())  # then a valid row on the end

    def test_the_full_checked_read_raises_on_the_tamper(self):
        self.tamper_then_append()
        with self.assertRaises(Exception):
            logbook.read_checked(self.root)

    def test_the_seek_reader_alone_misses_it_and_the_bound_catches_it_within_300_seconds(self):
        tail = gr.LogTail(self.root)
        tail.read()
        self.tamper_then_append()
        polls = 0
        while True:
            polls += 1
            try:
                tail.read()
            except Exception:
                break
            self.assertLessEqual(polls, gr.FULL_EVERY_POLLS, "old code: the tamper was never seen")
        self.assertGreater(polls, 1, "a grown file is first read by seek: this reader does not see the edit at once (that is the documented gap)")
        self.assertLessEqual(polls * gr.REFUSAL_POLL_S, 300.0)
        self.assertEqual(gr.FULL_EVERY_POLLS * gr.REFUSAL_POLL_S, 300.0)

    def test_a_forced_full_read_raises_at_once(self):
        tail = gr.LogTail(self.root)
        tail.read()
        self.tamper_then_append()
        with self.assertRaises(Exception):
            tail.read(full=True)

    def test_an_untouched_logbook_is_read_in_full_every_n_polls_and_agrees_with_the_checked_read(self):
        tail = gr.LogTail(self.root, full_every=5)
        for i in range(100, 120):
            tail.read()
            add(self.root, i)
        self.assertEqual(tail.read(), logbook.read_checked(self.root))
        self.assertGreaterEqual(tail.full, 4)


class ChainDoubts(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n55-chain-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for i in range(30):
            add(self.root, i)
        logbook.seal(self.root, "2026-12-30", "n55", start_chain=True)
        for i in range(30, 40):
            add(self.root, i)
        self.path = self.root / logbook.LOGBOOK_NAME

    def test_a_row_that_continues_the_chain_is_taken_by_seek(self):
        tail = gr.LogTail(self.root)
        tail.read()
        add(self.root, 40)
        self.assertEqual(len(tail.read()), 42)
        self.assertEqual((tail.full, tail.tail), (1, 1))

    def test_a_new_row_whose_previous_hash_is_not_the_last_known_row_is_a_doubt(self):
        tail = gr.LogTail(self.root)
        tail.read()
        with open(self.path, "ab") as f:
            f.write(raw_row(40, "0" * 64).encode())  # chained, but not on the last known value
        with self.assertRaises(Exception):  # the doubt is the full checked read, which raises on the broken chain
            tail.read()
        self.assertEqual(tail.tail, 0)

    def test_a_new_row_without_a_chain_line_while_the_chain_runs_is_a_doubt(self):
        tail = gr.LogTail(self.root)
        tail.read()
        with open(self.path, "ab") as f:
            f.write(raw_row(40).encode())
        with self.assertRaises(Exception):
            tail.read()
        self.assertEqual(tail.tail, 0)


class OtherDoubts(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n55-doubt-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for i in range(40):
            add(self.root, i)
        self.path = self.root / logbook.LOGBOOK_NAME

    def full_after(self, change):
        tail = gr.LogTail(self.root)
        tail.read()
        change()
        add_ok = True
        try:
            add(self.root, 99)
        except Exception:
            add_ok = False
        try:
            tail.read()
        except Exception:
            pass
        return tail, add_ok

    def test_a_symlink_is_a_doubt(self):
        def swap():
            real = self.root / "real.md"
            os.replace(self.path, real)
            os.symlink(real, self.path)
        tail, _ = self.full_after(swap)
        self.assertEqual(tail.tail, 0)

    def test_a_second_link_is_a_doubt(self):
        tail, _ = self.full_after(lambda: os.link(self.path, self.root / "second.md"))
        self.assertEqual(tail.tail, 0)

    def test_another_inode_is_a_doubt(self):
        def swap():
            data = self.path.read_bytes()
            tmp = self.root / "copy.md"
            tmp.write_bytes(data)
            os.replace(tmp, self.path)
        tail, _ = self.full_after(swap)
        self.assertEqual(tail.tail, 0)

    def test_a_shorter_file_is_a_doubt(self):
        tail = gr.LogTail(self.root)
        tail.read()
        data = self.path.read_bytes()
        self.path.write_bytes(data[:-50])
        try:
            tail.read()
        except Exception:
            pass
        self.assertEqual(tail.tail, 0)


if __name__ == "__main__":
    unittest.main()
