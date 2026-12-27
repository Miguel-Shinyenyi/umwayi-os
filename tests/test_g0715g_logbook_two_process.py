"""G-0715g (guide G-0404 ask 3, queue Q-1575): a two process tamper test of the logbook cache fast path.

The shared check and the cached tail (`.umwayi/logbook.verified`) skip the full parse when the cache is clean. Process A appends in a loop.
Process B edits an EARLIER entry while A is writing and makes the hash record and the cache match the edit (the whole hand of a forger).
Then the next append, the next writable check and the next read, by this process (a third one), by A and by B, must each raise a named
integrity error ("hash chain is broken"). None may be a clean pass. The same run with the chain walk of the fast path planted out of the
code passes cleanly: the test has teeth."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from umwayi import logbook
from umwayi.errors import UmwayiError

from tests.test_g0705j_logbook_hold import Case, big_logbook, entry

REPO = str(Path(__file__).resolve().parent.parent)
# A named integrity error. With a race the state B and A leave is any of: the chain walk's words, the hash record's (A's own record write landed
# after B's edit) or an interrupted write's (B overwrote the file while A was between its steps). All are named UmwayiError texts that start with
# `logbook:`; what is never allowed is a clean pass. Without the race the exact words are pinned (`test_without_the_race...`).
NAMED = ("logbook:",)
CHAIN = "hash chain is broken"
# the one place the subprocesses are defined: each prints one fixed word and never a traceback
APPENDER = """
import sys, time
sys.path.insert(0, {repo!r})
from pathlib import Path
from umwayi import logbook
from umwayi.errors import UmwayiError
from tests.test_g0705j_logbook_hold import entry
root = Path(sys.argv[1])
print("started", flush=True)
for n in range(int(sys.argv[2])):
    try:
        logbook.append(root, entry(100 + n))
    except UmwayiError as e:
        print("named: " + str(e), flush=True)
        sys.exit(0)
    time.sleep(0.01)
print("clean", flush=True)
"""
FORGER = """
import hashlib, sys, time
sys.path.insert(0, {repo!r})
from pathlib import Path
from umwayi import logbook
root = Path(sys.argv[1])
path = root / logbook.LOGBOOK_NAME
want = int(sys.argv[2])
while path.stat().st_size < want:  # A has appended a few entries: the edit lands while A is still writing
    time.sleep(0.005)
data = path.read_bytes()
edited = data.replace(b"n 7 ", b"n 8 ", 1)
path.write_bytes(edited)
logbook.record_path(root).write_text(hashlib.sha256(edited).hexdigest() + "\\n", encoding="ascii")
_size, _digest, date, chain = logbook._read_verified(root)
logbook._write_verified(root, len(edited), hashlib.sha256(edited).hexdigest(), date, chain)
print("forged", flush=True)
"""
PROBE = """
import sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from umwayi import logbook
from umwayi.errors import UmwayiError
from tests.test_g0705j_logbook_hold import entry
root = Path(sys.argv[1])
for name, call in (("append", lambda: logbook.append(root, entry(900))),
                   ("check_writable", lambda: logbook.check_writable(root, "2026-12-26")),
                   ("read_checked", lambda: logbook.read_checked(root))):
    try:
        call()
        print(name + ": clean")
    except UmwayiError as e:
        print(name + ": named " + str(e))
"""


def run(code: str, *args, wait: bool = True):
    argv = [sys.executable, "-I", "-c", code.format(repo=REPO), *map(str, args)]
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=REPO)
    return proc.communicate(timeout=120) + (proc.returncode,) if wait else proc


class TwoProcess(Case):
    def setUp(self):
        super().setUp()
        big_logbook(self.root, 50)
        logbook.append(self.root, entry(1))  # the first write checks it all and writes the cache
        self.path = self.root / logbook.LOGBOOK_NAME

    def scenario(self, together=True):
        """A appends 40 entries; B forges when A has added about 6 of them. `together` False: A ends 6 entries first and B forges after it (no race,
        so the only fault left is the forged logbook, record and cache). Returns A's words."""
        grow = self.path.stat().st_size + 6 * (len(logbook.render(entry(100))) + 100)
        a = run(APPENDER, self.root, 40 if together else 6, wait=False)
        self.assertEqual(a.stdout.readline().strip(), "started")
        if not together:
            a_rest, a_err = a.communicate(timeout=120)
            self.assertEqual((a_rest.strip(), a_err), ("clean", ""))
            a = None
        b_out, b_err, b_code = run(FORGER, self.root, 0 if not together else grow)
        self.assertEqual((b_out.strip(), b_err, b_code), ("forged", "", 0))
        if a is None:
            return []
        a_out, a_err = a.communicate(timeout=120)
        self.assertEqual(a_err, "", a_err)  # no traceback in A: it ended on its own words
        return a_out.strip().splitlines()

    def test_after_the_forged_edit_every_next_append_check_and_read_of_every_process_is_a_named_error(self):
        said = self.scenario()
        self.assertTrue(said[-1] == "clean" or said[-1].startswith("named: logbook:"), said)  # A ended on its own word, never on a traceback
        for who in ("this process", "process A", "process B"):
            if who == "this process":
                with self.assertRaises(UmwayiError) as cm:
                    logbook.append(self.root, entry(901))
                self.assertTrue(str(cm.exception).startswith(NAMED), str(cm.exception))
                with self.assertRaises(UmwayiError) as cm:
                    logbook.check_writable(self.root, "2026-12-26")
                self.assertTrue(str(cm.exception).startswith(NAMED), str(cm.exception))
                with self.assertRaises(UmwayiError) as cm:
                    logbook.read_checked(self.root)
                self.assertTrue(str(cm.exception).startswith(NAMED), str(cm.exception))
            else:
                out, err, code = run(PROBE, self.root)
                self.assertEqual((err, code), ("", 0), who)
                lines = out.strip().splitlines()
                self.assertEqual([x.split(":")[0] for x in lines], ["append", "check_writable", "read_checked"], who)
                for line in lines:
                    self.assertIn(": named logbook:", line, (who, line))
        # the edit is really in the file: the test did not pass on a logbook the forger never reached
        self.assertNotIn(b"n 7 ", self.path.read_bytes())

    def test_without_the_race_the_exact_words_are_the_hash_chain(self):
        self.scenario(together=False)
        with self.assertRaises(UmwayiError) as cm:
            logbook.append(self.root, entry(903))
        self.assertIn(CHAIN, str(cm.exception))
        with self.assertRaises(UmwayiError) as cm:
            logbook.check_writable(self.root, "2026-12-26")
        self.assertIn(CHAIN, str(cm.exception))
        with self.assertRaises(UmwayiError) as cm:
            logbook.read_checked(self.root)
        self.assertIn(CHAIN, str(cm.exception))

    def test_with_the_chain_walk_of_the_fast_path_planted_out_the_same_run_passes_cleanly(self):
        """The planted fault: the fast path trusts the cached chain value. The forged edit then gets through the append,
        so the test above is the thing that catches it. (The full read still sees it; only the cheap paths are the subject.)"""
        self.scenario(together=False)
        _size, _digest, _date, chain = logbook._read_verified(self.root)
        with self.assertRaises(UmwayiError):
            logbook.append(self.root, entry(902))  # the real code refuses the forged logbook
        with mock.patch.object(logbook, "_walk_chain", lambda prefix: chain):
            logbook.append(self.root, entry(902))  # no named error: the fault would have let the append through


if __name__ == "__main__":
    unittest.main()
