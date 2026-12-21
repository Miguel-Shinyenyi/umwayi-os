"""G-0377: the faults the second real Modal run of the session probe showed (2026-12-20, only-this flag, 600 s slice).

Q-1062: one run used up both daily tries of every helper (a create turn and a fresh fallback turn each counted), so the next run
skipped all fifteen. A run is now ONE try per helper; the owner's `session-probe-now PROJECT --again` clears the day record for the
next only-this run. Q-1059: the codex reason was the info line `Reading additional input from stdin`, which hid the real error; the
reason line skips that notice and prefers an error line, and every helper turn is started with its stdin closed. Q-1060: a
`Sign-in check ... not known` line says why (the exception name, `empty output`, or the exit code and first line). Q-1061: a model
row turn has a shorter time limit than a session turn, so a failing row costs little.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, snapshot
from tests.test_g0370_session_probe import ALL, Base, Done
from umwayi import sessionprobe, signincheck

DAY = "2026-12-20"


def setUpModule():
    """G-0427: kimi is off by default (the free rule); this module still exercises its probe code."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Spy:
    """A fake runner that records every call with its keywords; `rule(words)` may return a Done, else the turn answers ready."""

    def __init__(self, rule=None):
        self.rule, self.calls = rule, []

    def __call__(self, argv, **kw):
        self.calls.append((list(argv), kw))
        done = self.rule(list(argv)) if self.rule else None
        return done if done is not None else Done()


class OneTryPerRunTests(Base):
    def tries(self, name):
        row = sessionprobe.load(self.root).get(name) or {}
        return row.get("tries")

    def test_a_run_counts_one_try_even_when_the_fresh_turn_was_needed(self):
        run = Spy(lambda w: Done(3, b"Error: no\n") if "kimi" in w[0] and "--resume" not in w else None)
        self.step(run)
        self.assertIn("Session probe: kimi", self.text())
        self.assertEqual(self.tries("kimi"), 1)

    def test_an_only_this_run_is_never_skipped_by_the_day_cap(self):
        # owner 2026-12-20: until the probe works the owner runs it as often as needed, with no --again to type
        for _ in range(4):
            self.lines.clear()
            self.step(Spy(), only=True)
            self.assertNotIn("skipped (tried twice today)", self.text())
            self.assertIn(sessionprobe.CLEARED_LINE, self.text())
            self.assertEqual(self.tries("codex"), 1)
            self.assertIn("Session probe: codex", self.text())

    def test_a_normal_run_keeps_the_cap_of_two_tries_a_day(self):
        # the cap is for after the probe works: a helper with two failed tries today is skipped by a normal run
        today = sessionprobe.today(__import__("time").time())
        for run in ("a", "b"):
            sessionprobe.note(self.root, "codex", today, False, run=run)
        self.assertEqual(sessionprobe.due(sessionprobe.load(self.root), "codex", today), "tried twice today")
        self.assertEqual(self.tries("codex"), 2)

    def test_the_model_rows_of_an_only_this_run_are_not_capped_either(self):
        for _ in range(3):
            self.lines.clear()
            self.step(Spy(), only=True, rows_on=True)
            self.assertNotIn("skipped (tried twice today)", self.text())

    def test_note_is_one_try_per_run_id_and_keeps_a_worked_turn(self):
        sessionprobe.note(self.root, "x", DAY, False, run="a")
        sessionprobe.note(self.root, "x", DAY, True, run="a")
        row = sessionprobe.load(self.root)["x"]
        self.assertEqual((row["tries"], row["ok"]), (1, True))
        sessionprobe.note(self.root, "x", DAY, False, run="a")
        self.assertTrue(sessionprobe.load(self.root)["x"]["ok"])
        sessionprobe.note(self.root, "x", DAY, False, run="b")
        self.assertEqual(sessionprobe.load(self.root)["x"]["tries"], 2)

    def test_without_a_run_id_note_counts_every_call_as_before(self):
        sessionprobe.note(self.root, "y", DAY, True)
        sessionprobe.note(self.root, "y", DAY, True)
        self.assertEqual(sessionprobe.load(self.root)["y"]["tries"], 2)


class AgainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store = self.base / "store"
        self.p = types.SimpleNamespace(id="toy", user="u", home=str(self.base / "home"), enabled=True, owner=None)
        self.lines = []

    def test_the_flag_without_again_is_not_an_again(self):
        got = container.session_probe_now(self.p, str(self.store), environ={}, out=self.lines.append)
        self.assertEqual(got["exit"], 0)
        self.assertTrue(snapshot.session_probe_only_asked(str(self.store)))
        self.assertFalse(snapshot.session_probe_again(str(self.store)))

    def test_again_sets_the_flag_with_the_word_and_off_removes_both(self):
        got = container.session_probe_now(self.p, str(self.store), environ={}, out=self.lines.append, again=True)
        self.assertEqual(got["exit"], 0)
        self.assertTrue(snapshot.session_probe_only_asked(str(self.store)))
        self.assertTrue(snapshot.session_probe_again(str(self.store)))
        self.assertIn("day record", "\n".join(self.lines))
        snapshot.set_session_probe_only(str(self.store), False)
        self.assertFalse(snapshot.session_probe_only_asked(str(self.store)))
        self.assertFalse(snapshot.session_probe_again(str(self.store)))

    def test_the_command_line_takes_again(self):
        with mock.patch("deploy.projects.load", return_value=[]), mock.patch("deploy.projects.find", return_value=self.p):
            code = container.main(["session-probe-now", "toy", "--again", "--store", str(self.store)], out=self.lines.append)
        self.assertEqual(code, 0)
        self.assertTrue(snapshot.session_probe_again(str(self.store)))

    def test_clear_removes_the_day_record_and_is_quiet_when_there_is_none(self):
        root = self.base / "root"
        sessionprobe.note(str(root), "codex", DAY, True)
        self.assertTrue(sessionprobe.clear(str(root)))
        self.assertEqual(sessionprobe.load(str(root)), {})
        self.assertTrue(sessionprobe.clear(str(root)))


class ReasonTests(unittest.TestCase):
    NOTICE = "Reading additional input from stdin. Close stdin to start the turn."

    def test_the_stdin_notice_is_not_the_reason(self):
        why = container.turn_reason(1, False, self.NOTICE + "\nERROR: the model gpt-x is not supported\n")
        self.assertIn("not supported", why)
        self.assertNotIn("Reading additional", why)

    def test_a_notice_alone_leaves_only_the_exit_code(self):
        self.assertEqual(container.turn_reason(1, False, self.NOTICE + "\n"), "exit 1")

    def test_a_plain_last_line_is_the_reason_when_no_line_looks_like_an_error(self):
        self.assertEqual(container.turn_reason(2, False, "usage: amp [options]\nmore\n"), "exit 2: more")  # G-0407: the LAST line, not the first

    def test_a_fault_or_an_empty_answer_is_named(self):
        self.assertEqual(container.turn_reason(None, False, "", fault="OSError"), "fault OSError")
        self.assertEqual(container.turn_reason(0, False, ""), "exit 0: empty output")
        self.assertEqual(container.turn_reason(None, True, ""), "timed out")
        self.assertEqual(container.turn_reason(None, False, ""), "")

    def test_the_reason_never_shows_a_secret_shaped_line(self):
        why = container.turn_reason(1, False, "token=" + "A1b2C3d4" * 6)
        self.assertNotIn("A1b2C3d4", why)


class SignInReasonTests(unittest.TestCase):
    def run_step(self, rule):
        with tempfile.TemporaryDirectory() as tmp:
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            spy, lines = Spy(rule), []
            container.signin_check_step(project, {"agy": True, "amp": True, "droid": True},
                                        lambda n: "/bin/" + n if n in ("agy", "amp", "droid") else None, {}, lines.append, run=spy)
            return lines, spy

    def test_a_fault_a_silent_exit_and_a_message_each_say_why(self):
        def rule(argv):
            name = next((a for a in argv if a.startswith("/bin/")), "")
            if name.endswith("agy"):
                raise OSError("boom")
            if name.endswith("amp"):
                return Done(0, b"")
            return Done(1, b"Error: auth service said no\n")
        lines, _ = self.run_step(rule)
        text = "\n".join(lines)
        self.assertIn("Sign-in check: agy not known (its status command gave no clear answer; fault OSError)", text)
        self.assertIn("Sign-in check: amp not known (its status command gave no clear answer; exit 0: empty output)", text)
        self.assertIn("Sign-in check: droid not known (its status command gave no clear answer; exit 1: Error: auth service said no)", text)

    def test_every_status_command_has_its_stdin_closed(self):
        _, spy = self.run_step(None)
        self.assertTrue(spy.calls)
        for argv, kw in spy.calls:
            self.assertIs(kw.get("stdin"), subprocess.DEVNULL, argv)

    def test_the_sign_in_text_stays_advisory(self):
        lines, _ = self.run_step(lambda a: Done(1, b"nothing useful\n"))
        self.assertTrue(all("Sign-in check:" in ln for ln in lines))


class StdinAndRowTimeTests(Base):
    def test_every_turn_of_the_probe_step_has_its_stdin_closed(self):
        spy = Spy()
        self.step(spy, rows_on=True)
        self.assertTrue(spy.calls)
        for argv, kw in spy.calls:
            self.assertIs(kw.get("stdin"), subprocess.DEVNULL, argv)

    def test_a_model_row_turn_has_the_short_time_limit_and_a_session_turn_the_long_one(self):
        spy = Spy()
        self.step(spy, rows_on=True)
        self.assertEqual(container.MODEL_ROW_S, 40)
        limits = {kw.get("timeout") for argv, kw in spy.calls}
        self.assertIn(container.MODEL_ROW_S, limits)
        self.assertIn(container.PLATFORM_S, limits)
        self.assertLess(container.MODEL_ROW_S, container.PLATFORM_S)

    def test_the_model_row_step_hands_the_short_limit_to_the_turn(self):
        seen = []

        def turn(cli, argv, loose=False, timeout=None, **kw):
            seen.append(timeout)
            return True, "ready"
        with tempfile.TemporaryDirectory() as tmp:
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            container.model_rows_step(project, {"grok": True}, lambda n: "/bin/" + n if n == "grok" else None, lambda t: None, tmp,
                                      DAY, 600, turn, now=lambda: 0.0, run=lambda *a, **k: Done(0, b""), cwd=tmp, only=True)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {container.MODEL_ROW_S})


if __name__ == "__main__":
    unittest.main()
