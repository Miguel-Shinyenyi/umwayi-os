"""E36-34 (e2e36 lines 1213 and 1226, e2e37 again): judges met `logbook_busy`. Every write held the logbook lock while it read, parsed and chained
the WHOLE logbook, so the hold grew with the logbook (about 0.14 s per 3 MB here, seconds on a big one) and a second writer past the 3 s wait
was refused. A write now remembers the size and hash of the part it checked and its newest Chain value; the next one parses only what came
after. Any doubt falls back to the full check. A hold above 5 s prints one fixed line that names the step."""
from __future__ import annotations

import hashlib
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from umwayi import logbook
from umwayi.errors import UmwayiError

DAY = "2026-12-26"


def entry(n: int = 0) -> logbook.Entry:
    return logbook.Entry(DAY, "umwayi check", f"Rule r gave No; action type: tool_bash; command word: rm; matched word: rm -rf; n {n} " + "x" * 200,
                         "none " * 9 + "none", "none")


def big_logbook(root: Path, n: int) -> None:
    """A sealed and chained logbook with n more entries, written in one go (a loop of appends is quadratic)."""
    logbook.append(root, logbook.Entry(DAY, "t", "a", "b", "c"))
    logbook.seal(root, DAY, "t", start_chain=True)
    path = root / logbook.LOGBOOK_NAME
    text = path.read_text(encoding="utf-8")
    prev = logbook._newest(logbook.chain_state(text, logbook.parse(text)[0]))
    parts = [text]
    for i in range(n):
        block = logbook.render(entry(i), prev)
        parts.append(block)
        prev = block.rstrip("\n").rsplit("\n", 1)[-1][len(logbook.CHAIN_PREFIX):]
    data = "".join(parts).encode("utf-8")
    path.write_bytes(data)
    logbook.record_path(root).write_text(hashlib.sha256(data).hexdigest() + "\n", encoding="ascii")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0705j-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def parsed_entries_during(self, fn) -> int:
        count = []
        real = logbook.parse

        def counting(text):
            result = real(text)
            count.append(len(result[0]))
            return result
        with mock.patch.object(logbook, "parse", counting):
            fn()
        return sum(count)


class HoldIsShort(Case):
    N = 3000

    def test_a_write_after_a_checked_write_parses_only_what_came_after(self):
        big_logbook(self.root, self.N)
        logbook.append(self.root, entry(1))  # the first write checks it all and remembers the part
        self.assertLessEqual(self.parsed_entries_during(lambda: logbook.append(self.root, entry(2))), 2)
        text = (self.root / logbook.LOGBOOK_NAME).read_text(encoding="utf-8")
        entries, problems = logbook.parse(text)
        self.assertEqual((len(entries), problems), (self.N + 4, []))  # a, the seal, N, and the two appends; the whole chain still checks
        self.assertIsNone(logbook.chain_state(text, entries).broken)

    def test_the_hold_of_the_lock_for_a_write_in_a_big_logbook_stays_under_a_second(self):
        big_logbook(self.root, 20000)
        logbook.append(self.root, entry(1))
        started = time.monotonic()
        logbook.append(self.root, entry(2))
        self.assertLess(time.monotonic() - started, 1.0)

    def test_a_write_of_another_writer_between_two_checks_is_parsed_as_the_tail_only(self):
        big_logbook(self.root, 500)
        logbook.append(self.root, entry(1))
        for n in range(3):  # three more writes: each one finds the note of the one before
            self.assertLessEqual(self.parsed_entries_during(lambda: logbook.append(self.root, entry(10 + n))), 2)

    def test_append_with_and_the_verify_command_still_read_the_whole_logbook(self):
        big_logbook(self.root, 200)
        logbook.append(self.root, entry(1))
        text = (self.root / logbook.LOGBOOK_NAME).read_text(encoding="utf-8")
        self.assertGreaterEqual(self.parsed_entries_during(lambda: logbook.verify(self.root)), 200)  # verify parses every entry
        self.assertEqual(logbook.verify(self.root).problems, [])
        self.assertGreaterEqual(self.parsed_entries_during(lambda: logbook.append_with(self.root, DAY, lambda entries: entry(len(entries)))), 200)
        self.assertTrue(logbook.append_with(self.root, DAY, lambda entries: entry(len(entries))))
        self.assertGreater(len((self.root / logbook.LOGBOOK_NAME).read_text(encoding="utf-8")), len(text))


class AnyDoubtMeansTheFullCheck(Case):
    """The shortcut must never accept what the full check refuses."""

    def setUp(self):
        super().setUp()
        big_logbook(self.root, 50)
        logbook.append(self.root, entry(1))
        self.path = self.root / logbook.LOGBOOK_NAME

    def reseal_record(self):
        logbook.record_path(self.root).write_text(hashlib.sha256(self.path.read_bytes()).hexdigest() + "\n", encoding="ascii")

    def test_an_edit_in_the_checked_part_with_the_record_made_to_match_is_still_refused(self):
        data = self.path.read_bytes()
        self.path.write_bytes(data.replace(b"n 7 ", b"n 8 ", 1))  # same length: size and the shape do not change, the chain does
        self.reseal_record()
        with self.assertRaises(UmwayiError) as cm:
            logbook.append(self.root, entry(2))
        self.assertIn("hash chain is broken", str(cm.exception))

    def test_a_tail_block_with_a_wrong_chain_value_is_refused(self):
        forged = logbook.render(entry(99), "0" * 64)
        self.path.write_bytes(self.path.read_bytes() + forged.encode("utf-8"))
        self.reseal_record()
        with self.assertRaises(UmwayiError) as cm:
            logbook.append(self.root, entry(2))
        self.assertIn("hash chain is broken", str(cm.exception))

    def test_a_tail_block_without_a_chain_line_is_refused(self):
        self.path.write_bytes(self.path.read_bytes() + logbook.render(entry(99)).encode("utf-8"))
        self.reseal_record()
        with self.assertRaises(UmwayiError):
            logbook.append(self.root, entry(2))

    def test_a_date_before_the_newest_entry_is_refused(self):
        with self.assertRaises(UmwayiError) as cm:
            logbook.append(self.root, logbook.Entry("2026-12-25", "t", "a", "b", "c"))
        self.assertIn("Dates never go backwards", str(cm.exception))

    def test_a_missing_or_garbled_note_gives_the_full_check_and_a_new_note(self):
        note = logbook.verified_path(self.root)
        self.assertTrue(note.exists())
        note.write_text("not a note\n")
        logbook.append(self.root, entry(2))
        self.assertGreater(self.parsed_entries_during(lambda: note.unlink()) + self.parsed_entries_during(lambda: logbook.append(self.root, entry(3))), 50)
        self.assertTrue(note.exists())
        self.assertLessEqual(self.parsed_entries_during(lambda: logbook.append(self.root, entry(4))), 2)


class SlowHoldIsNamed(Case):
    def test_a_hold_over_the_limit_prints_one_fixed_line_with_the_step(self):
        logbook.append(self.root, logbook.Entry(DAY, "t", "a", "b", "c"))
        err = io.StringIO()
        with mock.patch.object(logbook, "LOCK_HOLD_NOTE_SECONDS", -1.0), mock.patch("sys.stderr", err):
            logbook.append(self.root, entry(1))
        lines = [l for l in err.getvalue().splitlines() if l.startswith("logbook: the lock was held")]
        self.assertEqual(len(lines), 1, err.getvalue())
        self.assertRegex(lines[0], r"^logbook: the lock was held \d+\.\d s by append \(PID \d+(, command [A-Za-z0-9_. -]+)?\)$")  # E38-36: PID and command added

    def test_a_quick_hold_prints_nothing(self):
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            logbook.append(self.root, logbook.Entry(DAY, "t", "a", "b", "c"))
        self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
