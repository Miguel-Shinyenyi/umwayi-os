"""G-0715g (guide G-0404 ask 4, queue Q-1578): does `runuser` pass SIGTERM on, and for how long does the child live after it?

util-linux `runuser -u` forks a watching parent (login-utils/su-common.c, `create_watching_parent`); on SIGTERM that parent sends SIGTERM to the
child, sleeps 2 s and sends SIGKILL. So the driver started under `runuser` may get 2 s, not the 20 s of `TERM_GRACE_S`. `runuser_term_probe` measures
it on a real runuser call; `probe()` (the Modal `probe` command) prints the answer. Here a stand-in watcher that acts as that source says
(Linux only has the real one; the Mac does not) proves the probe tells the three outcomes apart."""
from __future__ import annotations

import sys
import unittest
from unittest import mock

from deploy import container

WATCHER = """
import signal, subprocess, sys, time
child = subprocess.Popen(sys.argv[2:])
if sys.argv[1] == "exec":
    sys.exit(child.wait())
def term(signum, frame):
    if sys.argv[1] == "silent":
        return
    child.send_signal(signal.SIGTERM)
    time.sleep(1.0)  # util-linux: sleep(2), then SIGKILL
    child.kill()
signal.signal(signal.SIGTERM, term)
sys.exit(child.wait())
"""


def via(mode):
    return lambda user, argv: [sys.executable, "-c", WATCHER, mode, *argv]


class Probe(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(container, "RUNUSER_TERM_HOLD_S", 3)
        p.start()
        self.addCleanup(p.stop)

    def test_a_watcher_that_passes_term_on_and_kills_the_child_soon_is_said_so(self):
        got = container.runuser_term_probe("u", argv_of=via("kill"))
        self.assertEqual(got["saw_term"], True)
        self.assertEqual(got["kept_hold"], False)
        self.assertRegex(got["text"], r"^runuser passed SIGTERM on and the child was killed 1\.\d s later$")

    def test_a_child_that_is_left_alone_keeps_its_whole_hold(self):
        got = container.runuser_term_probe("u", argv_of=lambda user, argv: [*argv])
        self.assertEqual((got["saw_term"], got["kept_hold"]), (True, True))
        self.assertEqual(got["text"], "runuser passed SIGTERM on and the child kept its whole 3 s")

    def test_a_watcher_that_does_not_pass_term_on_is_said_so(self):
        with mock.patch.object(container, "RUNUSER_TERM_WAIT_S", 4):
            got = container.runuser_term_probe("u", argv_of=via("silent"))
        self.assertEqual(got["saw_term"], False)
        self.assertEqual(got["text"], "runuser did not pass SIGTERM on")

    def test_a_program_that_cannot_start_says_why_in_fixed_words(self):
        got = container.runuser_term_probe("u", argv_of=lambda user, argv: ["/nonexistent/runuser"])
        self.assertEqual(got["text"], "runuser term probe could not run: FileNotFoundError errno 2")

    def test_the_container_probe_carries_the_answer(self):
        with mock.patch.object(container, "runuser_term_probe", return_value={"text": "T"}) as m, \
                mock.patch.object(container, "runuser_argv", lambda user, argv: ["true"]):
            out = container.probe("/tmp", run=lambda argv, **kw: 0)
        self.assertEqual(out["runuser_term"], "T")
        m.assert_called_once()


if __name__ == "__main__":
    unittest.main()
