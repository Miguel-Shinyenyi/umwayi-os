"""G-0405 (owner order 2026-12-21, after the ninth Modal run): one helper that does not answer must not use the probe time of the
helpers after it. In that run Cursor timed out, the probe time ran out, and Grok and Hermes (listed after it) were never asked. Each
probe turn now has a wall time of its own, a helper that timed out gets no second turn, an only-this run gives the session probe two
thirds of the slice, and every helper the time did not reach gets one fixed line. Codex keeps its session folder across slices and
never its sign in file.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import subprocess
import unittest

from deploy import container, snapshot
from tests.test_g0370_session_probe import ALL, NOW, Base, Done
from tests.test_g0374_probe_fixes import Runner
from umwayi import routeprobe, sessionprobe


class Spy(Runner):
    """The fake runner of the probe tests that also records the wall time each turn was given, and times out for `slow`."""

    def __init__(self, home, slow=()):
        super().__init__(None, home)
        self.limits, self.slow = [], set(slow)

    def __call__(self, argv, **kw):
        cli = self.cli(list(argv))
        turn = any(routeprobe.PROMPT in str(word) for word in argv)  # the sign in check commands are not probe turns
        if turn:
            self.limits.append((cli, kw.get("timeout")))
        if turn and cli in self.slow:
            raise subprocess.TimeoutExpired(argv, kw.get("timeout") or 1)
        return super().__call__(argv, **kw)


class TurnCapTests(Base):
    def test_a_route_turn_has_the_short_cap_and_claude_and_muse_the_long_one(self):
        self.assertEqual(sessionprobe.turn_seconds("cursor"), sessionprobe.TURN_S)
        self.assertEqual(sessionprobe.turn_seconds("codex"), sessionprobe.TURN_S)
        self.assertEqual(sessionprobe.turn_seconds("claude"), 90)
        self.assertEqual(sessionprobe.turn_seconds("muse"), 90)
        self.assertLessEqual(sessionprobe.TURN_S, container.PLATFORM_S)

    def test_every_session_turn_is_given_no_more_than_its_cap(self):
        run = Spy(self.home)
        self.step(run)
        self.assertTrue(run.limits)
        for cli, limit in run.limits:
            self.assertIsNotNone(limit, cli)
            self.assertLessEqual(limit, sessionprobe.turn_seconds(cli), cli)

    def test_a_helper_that_times_out_is_asked_once_and_the_helpers_after_it_are_still_probed(self):
        run = Spy(self.home, slow=("cursor",))
        self.step(run)
        text = self.text()
        self.assertEqual(sum(1 for cli, _ in run.limits if cli == "cursor"), 1)
        self.assertIn("Session probe: cursor did not work (timed_out)", text)
        for later in ("grok", "gemini", "hermes"):
            if later in ALL:
                self.assertIn(f"Session probe: {later} ", text, later)
        self.assertNotIn("the probe time is used", text)


class ProbeTimeTests(Base):
    def clock(self, jump_at, jump=1500):
        ticks = {"n": 0}

        def now():
            ticks["n"] += 1
            return NOW + (0 if ticks["n"] < jump_at else jump)
        return now

    def run_step(self, now, only=False):
        from unittest import mock
        for item in (mock.patch("deploy.container.as_user", side_effect=lambda p, a: a),
                     mock.patch("umwayi.probecount.worked", return_value=True), mock.patch("umwayi.routeprobe.sweep", return_value=None)):
            item.start()
            self.addCleanup(item.stop)
        return container.session_probe_step(self.p, self.signed, lambda c: "/bin/" + c, {"PATH": "/bin"}, self.lines.append, 3000,
                                            now=now, runner=Spy(self.home), chown=lambda *a: None, only=only)

    def test_the_helpers_after_the_stop_are_named_and_the_stop_line_is_said_once(self):
        self.run_step(self.clock(6))
        text = self.text()
        self.assertEqual(text.count("session probe stopped, a third of the slice is used."), 1)
        skipped = [line for line in self.lines if line.endswith("skipped (the probe time is used)")]
        self.assertTrue(skipped)
        self.assertTrue(all(line.startswith("Session probe: ") for line in skipped))

    def test_an_only_this_run_gives_the_session_probe_two_thirds_of_the_slice(self):
        self.run_step(self.clock(6), only=False)
        self.assertIn("the probe time is used", self.text())
        self.lines.clear()
        self.run_step(self.clock(6), only=True)  # 1500 s of 3000 s is under two thirds
        self.assertNotIn("the probe time is used", self.text())

    def test_the_line_for_a_skipped_helper_is_fixed_text(self):
        self.assertEqual(sessionprobe.OVER_LINE % "grok", "Session probe: grok skipped (the probe time is used)")


class CodexSessionTests(unittest.TestCase):
    def test_the_codex_session_folder_is_kept_and_its_sign_in_file_never_is(self):
        self.assertTrue(snapshot.is_session_path(".codex/sessions/2026/12/21/rollout-x.jsonl"))
        self.assertFalse(snapshot.is_login_path("./.codex/sessions/2026/12/21/rollout-x.jsonl"))
        self.assertTrue(snapshot.is_login_path("./.codex/auth.json"))
        self.assertFalse(snapshot.is_session_path(".codex/auth.json"))

    def test_no_kept_session_path_can_hold_a_sign_in_file_by_name(self):
        for path in snapshot.SESSION_PATHS + snapshot.STATE_FILES:
            low = path.lower()
            for word in ("auth", "token", "credential", "oauth"):
                self.assertNotIn(word, low, path)


if __name__ == "__main__":
    unittest.main()
