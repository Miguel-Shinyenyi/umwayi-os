"""G-0402 ask 1 (guide, PR 575 review): the cached tail check (.umwayi/logbook.verified) sits outside the CodeGuard hash record, so a
hand that edits an EARLIER entry, makes the hash record match and rewrites the cache to match skipped the full chain check on the next
append. The fast path now holds the cache to the file on every append: the size, the digest of the checked part, AND the hash chain
walked link by link over that part (a hash only walk, no parse) ending in the cached last Chain value. Any mismatch is the full check.
The view (verify) never used the cache: it reads the whole file every time, and a test here pins that."""
from __future__ import annotations

import hashlib
import unittest

from umwayi import logbook
from umwayi.errors import UmwayiError

from tests.test_g0705j_logbook_hold import Case, big_logbook, entry


class Forged(Case):
    def setUp(self):
        super().setUp()
        big_logbook(self.root, 50)
        logbook.append(self.root, entry(1))  # the first write checks it all and writes the cache
        self.path = self.root / logbook.LOGBOOK_NAME

    def forge_all_three(self, data: bytes) -> None:
        """The whole hand: the logbook, its hash record and the cache (size, digest of the whole file, the newest date and Chain value)."""
        self.path.write_bytes(data)
        logbook.record_path(self.root).write_text(hashlib.sha256(data).hexdigest() + "\n", encoding="ascii")
        _size, _digest, date, chain = logbook._read_verified(self.root)
        logbook._write_verified(self.root, len(data), hashlib.sha256(data).hexdigest(), date, chain)

    def test_an_earlier_entry_edited_with_record_and_cache_made_to_match_is_caught_on_the_next_append(self):
        data = self.path.read_bytes()
        self.forge_all_three(data.replace(b"n 7 ", b"n 8 ", 1))
        with self.assertRaises(UmwayiError) as cm:
            logbook.append(self.root, entry(2))
        self.assertIn("hash chain is broken", str(cm.exception))

    def test_the_same_forgery_is_caught_by_check_writable_and_append_with(self):
        data = self.path.read_bytes()
        self.forge_all_three(data.replace(b"n 7 ", b"n 8 ", 1))
        with self.assertRaises(UmwayiError) as cm:
            logbook.check_writable(self.root, "2026-12-26")
        self.assertIn("hash chain is broken", str(cm.exception))
        with self.assertRaises(UmwayiError) as cm:
            logbook.append_with(self.root, "2026-12-26", lambda entries: entry(99))
        self.assertIn("hash chain is broken", str(cm.exception))

    def test_a_cache_with_a_last_chain_value_that_is_not_the_files_is_refused_by_the_walk(self):
        size, digest, date, _chain = logbook._read_verified(self.root)
        logbook._write_verified(self.root, size, digest, date, "0" * 64)
        self.assertIsNone(logbook._verified_tail(self.root, self.path.read_bytes(), "2026-12-26"))

    def test_an_honest_cache_still_takes_the_fast_path(self):
        self.assertIsNotNone(logbook._verified_tail(self.root, self.path.read_bytes(), "2026-12-26"))
        self.assertLessEqual(self.parsed_entries_during(lambda: logbook.append(self.root, entry(3))), 2)

    def test_the_view_reads_the_whole_file_whatever_the_cache_says(self):
        data = self.path.read_bytes()
        self.forge_all_three(data.replace(b"n 7 ", b"n 8 ", 1))
        report = logbook.verify(self.root)
        self.assertTrue(any("Chain value does not match" in p.message for p in report.problems), report.problems)


if __name__ == "__main__":
    unittest.main()
