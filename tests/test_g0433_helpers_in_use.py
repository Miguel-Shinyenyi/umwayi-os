"""G-0433: the helpers in use line counts a helper whose session probe worked, finds Cursor by its program `agent`, and names
the helpers that are switched off or not installed. Fakes only: no program is started and no network is used."""
import json
import os
import tempfile
import time
import types
import unittest
from pathlib import Path

from deploy import container
from umwayi import probecount, sessionprobe

NOW = time.time()
TODAY = time.strftime("%Y-%m-%d", time.gmtime(NOW))
OLD = time.strftime("%Y-%m-%d", time.gmtime(NOW - 20 * 86400))
PROGRAMS = {"agent", "claude", "muse", "opencode", "codex", "copilot", "droid", "vibe", "agy", "grok", "hermes", "kimi", "amp"}
WHICH = lambda name: "/usr/bin/" + name if name in PROGRAMS else None  # noqa: E731


def write_sessions(root, rows):
    path = Path(root) / sessionprobe.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "home", "root")
        os.makedirs(self.root)
        self.p = types.SimpleNamespace(id="self", home=os.path.join(self.tmp.name, "home"), admin=False)
        self.out = []

    def line(self, on_volume, environ=None):
        container.helpers_in_use(self.p, on_volume, WHICH, environ or {}, self.out.append, now=NOW)
        return next(ln for ln in self.out if "helpers in use" in ln)


class SessionCountTests(Base):
    def test_a_helper_whose_session_probe_worked_is_working_without_a_route_probe(self):
        write_sessions(self.root, {"vibe": {"day": TODAY, "tries": 1, "ok": True}})
        line = self.line({"vibe": True})
        self.assertIn("1 working (vibe)", line)
        self.assertIn("0 signed in and not probed (none)", line)

    def test_a_failed_or_old_session_probe_does_not_count(self):
        write_sessions(self.root, {"vibe": {"day": TODAY, "tries": 2, "ok": False}, "grok": {"day": OLD, "tries": 1, "ok": True}})
        line = self.line({"vibe": True, "grok": True})
        self.assertIn("2 signed in and not probed (vibe, grok)", line)

    def test_a_helper_with_neither_probe_stays_signed_in_and_not_probed(self):
        line = self.line({"hermes": True})
        self.assertIn("1 signed in and not probed (hermes)", line)

    def test_cursor_is_found_by_its_program_agent(self):
        write_sessions(self.root, {"cursor": {"day": TODAY, "tries": 1, "ok": True}})
        line = self.line({"cursor": True})
        self.assertIn("1 working (cursor)", line)


class OffAndMissingTests(Base):
    def test_a_switched_off_cli_and_an_absent_program_are_named(self):
        line = self.line({})
        self.assertIn("2 switched off (kimi, amp)", line)
        self.assertIn("1 not installed (gemini)", line)

    def test_the_line_of_the_real_run_five_data(self):
        write_sessions(self.root, {c: {"day": TODAY, "tries": 1, "ok": True}
                                   for c in ("claude", "muse", "opencode", "codex", "copilot", "droid", "vibe", "agy",
                                             "cursor", "grok", "hermes")})
        signed = {c: True for c in ("claude", "muse", "opencode", "codex", "copilot", "droid", "vibe", "agy", "grok", "hermes")}
        line = self.line(signed)
        self.assertIn("11 working (", line)
        self.assertIn("cursor", line.split("working (")[1].split(")")[0])
        self.assertIn("0 signed in and not probed (none)", line)
        self.assertTrue(line.endswith("2 switched off (kimi, amp), 1 not installed (gemini)."))

    def test_the_line_has_no_extra_group_when_nothing_is_off_or_missing(self):
        text = probecount.line("self", ("a",), (), ())
        self.assertEqual(text, "project self: helpers in use: 1 working (a), 0 signed in and not probed (none), 0 not signed in (none).")


if __name__ == "__main__":
    unittest.main()
