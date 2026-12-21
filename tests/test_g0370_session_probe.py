"""G-0370: the session probe of the Modal slice. Every installed, signed in helper resumes or creates its one session and
answers the probe; a newly created session that answered then gets the context and the code map; a resumed one gets none; a
helper that did not answer gets none; the only-this flag ends the slice before the seed pushes, Boot and the goal loop.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

from deploy import container, snapshot
from umwayi import helpersession, sessionprobe

ALL = ("claude", "muse", "opencode", "codex", "copilot", "droid", "vibe", "agy", "cursor", "grok")
NOW = 1_800_000_000.0


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class Done:
    def __init__(self, code=0, out=b"ready\n"):
        self.returncode, self.stdout = code, out


class Fake:
    """A runner that answers `ready`, plants the Claude session file when a session is created, and records every argv."""

    def __init__(self, home, fail=(), private=None):
        self.home, self.fail, self.calls = Path(home), set(fail), []

    def __call__(self, argv, **kw):
        words = list(argv)
        self.calls.append(words)
        cli = next((w for w in words if os.path.basename(w) in ALL), "")
        cli = os.path.basename(cli)
        if cli in self.fail:
            return Done(1, b"nothing")
        if cli == "claude" and "--resume" not in words:  # G-0398: the CLI makes its own id and writes the session file
            sid = str(uuid.uuid4())
            target = self.home / ".claude" / "projects" / "-root"
            target.mkdir(parents=True, exist_ok=True)
            (target / (sid + ".jsonl")).write_text("{}\n")
        if cli == "muse" and "--session-id" not in words:  # G-0398: Muse names the session it made in its event stream
            stream = {"kind": "session", "id": str(uuid.uuid4())}
            done = {"stream": stream, "payload_type": "run.terminal.completed", "payload": {"terminal": "completed", "text": "ready"}}
            return Done(0, (json.dumps(done) + "\n").encode())
        return Done()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.store = self.base / "home", self.base / "store"
        (self.home / "root" / ".umwayi").mkdir(parents=True)
        self.root = str(self.home / "root")
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None)
        self.lines = []
        self.signed = {c: True for c in ALL + ("kimi", "amp")}  # G-0427: both are off by default, but the tests that switch them on need them signed

    def step(self, runner, **kw):
        patches = [mock.patch("deploy.container.as_user", side_effect=lambda p, a: a),
                   mock.patch("umwayi.probecount.worked", return_value=True),
                   mock.patch("umwayi.routeprobe.sweep", return_value=None)]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        env = kw.pop("environ", {"PATH": "/bin"})
        return container.session_probe_step(self.p, self.signed, lambda c: "/bin/" + c, env, self.lines.append, 3000,
                                            now=lambda: NOW, runner=runner, chown=lambda *a: None, **kw)

    def text(self):
        return "\n".join(self.lines)


class ProbeAllTests(Base):
    def test_all_ten_helpers_are_probed(self):
        run = Fake(self.home)
        counts = self.step(run)
        text = self.text()
        for cli in ALL:
            self.assertIn(f"Session probe: {cli} ", text, cli)
        self.assertEqual(counts["created"], 2)  # G-0378: claude and muse keep their own ids; every other CLI makes its id and prints it
        self.assertEqual(counts["no_flag"], 8)  # this fake prints no id: opencode, codex, copilot, vibe, grok, droid, agy, cursor (G-0424: kimi and amp are paused)
        self.assertEqual(counts["given"], 2)

    def test_create_then_orientation_turn_is_recorded(self):
        run = Fake(self.home)
        self.step(run)
        self.assertIn("Session probe: claude created (works), context and code map given", self.text())
        rec = helpersession.read_record(self.root, "shared-claude-code")  # G-0382: the one session of the CLI
        self.assertIsInstance(rec.get("oriented"), dict)
        claude = [c for c in run.calls if os.path.basename(c[0]) == "claude"]
        self.assertEqual(len(claude), 2)
        self.assertNotIn("--session-id", claude[0])  # G-0398: the CLI makes the id, the first turn names none
        self.assertIn("--resume", claude[1])
        self.assertIn("<orientation", " ".join(claude[1]))

    def test_resume_gets_no_orientation(self):
        self.step(Fake(self.home))
        sessionprobe_file = Path(self.root) / sessionprobe.FILE
        sessionprobe_file.unlink()  # a new day: probe again
        self.lines.clear()
        run = Fake(self.home)
        counts = self.step(run)
        self.assertIn("Session probe: claude resumed (works)", self.text())
        self.assertEqual(counts["resumed"], 2)  # G-0378: only claude and muse keep ids of ours; the others made theirs and this fake printed none
        self.assertEqual(counts["given"], 0)
        claude = [c for c in run.calls if os.path.basename(c[0]) == "claude"]
        self.assertEqual(len(claude), 1)
        self.assertIn("--resume", claude[0])
        self.assertNotIn("<orientation", " ".join(claude[0]))

    def test_failed_helper_gets_nothing(self):
        run = Fake(self.home, fail=("muse",))
        counts = self.step(run)
        self.assertIn("Session probe: muse did not work (no_answer)", self.text())
        self.assertEqual(len([c for c in run.calls if os.path.basename(c[0]) == "muse" and "exec" in c]), 2)  # G-0374: the session turn, then the plain turn
        self.assertEqual(counts["failed"], 1)
        self.assertIsNone(helpersession.read_record(self.root, "muse"))

    def test_no_flag_cli_says_so(self):
        self.step(Fake(self.home))
        self.assertIn("Session probe: cursor created, session id not readable from its output, probed in a fresh turn (works)", self.text())
        self.assertIn("Session probe: droid created, session id not readable from its output, probed in a fresh turn (works)", self.text())

    def test_unsigned_helper_is_not_probed(self):
        self.signed["codex"] = False
        self.step(Fake(self.home))
        self.assertNotIn("Session probe: codex", self.text())

    def test_summary_numbers(self):
        self.step(Fake(self.home, fail=("muse",)))
        self.assertIn("Session probes: 1 created, 0 resumed, 1 failed, 8 without a session flag; context and code map "
                      "given to 1", self.text())

    def test_free_route_text_has_no_private_text(self):
        (Path(self.root) / "main-goal.md").write_text("PRIVATE-GOAL-TEXT\n")
        run = Fake(self.home)
        with mock.patch("umwayi.datarule.reads_user_text", return_value=False), \
                mock.patch("umwayi.orient.reads_user_text", return_value=False):
            self.step(run)
        sent = " ".join(" ".join(c) for c in run.calls)
        self.assertNotIn("PRIVATE-GOAL-TEXT", sent)

    def test_no_secret_in_lines(self):
        run = Fake(self.home)
        self.step(run, environ={"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "tok-" + "x" * 20})
        self.assertNotIn("tok-", self.text())
        self.assertNotIn("ready\n", self.text())


class DayCapTests(Base):
    def test_worked_today_is_not_probed_again_but_two_tries_cap_holds(self):
        run = Fake(self.home)
        self.step(run)
        self.lines.clear()
        run2 = Fake(self.home)
        self.step(run2)
        from tests.test_g0372_cli_session_flags import is_check
        self.assertEqual([c for c in run2.calls if not is_check(c)], [])  # G-0373: only the read only status commands run
        self.assertIn("Session probe: claude skipped (worked today)", self.text())
        self.lines.clear()
        run3 = Fake(self.home)
        self.step(run3, only=True)  # only-this ignores worked today
        self.assertTrue(run3.calls)
        for _ in range(3):  # owner 2026-12-20: an only-this run clears the day record itself, so it is never capped (tries stay 1)
            run4 = Fake(self.home)
            self.step(run4, only=True)
            self.assertTrue(run4.calls)
        self.assertEqual(sessionprobe.load(self.root)["claude"]["tries"], 1)

    def test_due_rules(self):
        rec = {"a": {"day": "2026-12-20", "tries": 1, "ok": False}, "b": {"day": "2026-12-20", "tries": 2, "ok": False}}
        self.assertEqual(sessionprobe.due(rec, "a", "2026-12-20"), "")
        self.assertEqual(sessionprobe.due(rec, "b", "2026-12-20", True), "tried twice today")
        self.assertEqual(sessionprobe.due(rec, "b", "2026-12-21"), "")

    def test_off_word(self):
        self.assertFalse(sessionprobe.on({"UMWAYI_SESSION_PROBE": "0"}))
        self.assertFalse(sessionprobe.on({"MODAL_IS_REMOTE": "1"}))  # G-0376: unset is off, even inside Modal
        self.assertTrue(sessionprobe.on({"UMWAYI_SESSION_PROBE": "1"}))
        self.assertFalse(sessionprobe.on({}))


class OnlyThisTests(Base):
    def setUp(self):
        super().setUp()
        self.store.mkdir()

    def test_flag_roundtrip_and_next_steps(self):
        out = []
        got = container.session_probe_now(self.p, str(self.store), out=out.append, environ={})
        self.assertEqual(got["exit"], 0)
        self.assertTrue(snapshot.session_probe_only_asked(self.store))
        self.assertIn("modal run deploy/modal_projects.py::once --project toy", " ".join(out))
        snapshot.set_session_probe_only(self.store, False)
        self.assertFalse(snapshot.session_probe_only_asked(self.store))

    def test_off_refuses(self):
        got = container.session_probe_now(self.p, str(self.store), out=lambda t: None, environ={"UMWAYI_SESSION_PROBE": "0"})
        self.assertEqual(got["exit"], 3)

    def test_slice_with_flag_ends_before_the_driver_and_saves(self):
        snapshot.set_session_probe_only(self.store, True)
        (self.home / "root" / "work.txt").write_text("w\n")
        calls, out = [], []

        def run(argv, **kw):
            calls.append(list(argv))
            return 0

        proj = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None, kind="x")
        with mock.patch("deploy.container.signin_report", return_value={"lines": [], "deferred": False, "unchecked": [],
                                                                       "installed": ["claude"], "signed": 3}), \
                mock.patch("deploy.container.as_user", side_effect=lambda p, a: a), \
                mock.patch("deploy.container.session_probe_step", return_value={}):
            res = container.run_slice(proj, 600, str(self.store), run=run, exists=lambda u: True, environ={"PATH": "/bin"},
                                      out=out.append, which=lambda c: None, now=lambda: NOW, chown=lambda *a: None,
                                      owner_of=lambda p: None)
        self.assertEqual(res["exit"], 0)
        self.assertEqual(res["saved"], 1)
        self.assertFalse(any("deploy.driver" in " ".join(c) for c in calls))
        self.assertIn(sessionprobe.ONLY_LINE, "\n".join(out))
        self.assertFalse(snapshot.session_probe_only_asked(self.store))


if __name__ == "__main__":
    unittest.main()
