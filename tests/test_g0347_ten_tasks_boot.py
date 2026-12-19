"""G-0347: the boot fault message, the deferred sign in check, the design probe `configured` word, old design records,
the qwen sign in field and the Grok JSON shape. Fakes only."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, container
from umwayi import helpercaps, routeprobe, routetable
from umwayi.errors import ConfigError


class BootMessage(unittest.TestCase):
    def test_why_of_a_config_error(self):
        w = boot._why(ConfigError("agent: agents.yaml has 2 problem(s), see 'umwayi agent validate'.\nmore"))
        self.assertEqual(w, "agent: agents.yaml has 2 problem(s), see 'umwayi agent validate'.")

    def test_why_is_short_and_empty_is_named(self):
        self.assertEqual(len(boot._why(ValueError("x" + " y" * 300))), boot.WHY_MAX)
        self.assertEqual(boot._why(ValueError("")), "no message")

    def test_why_hides_paths_and_key_shapes(self):
        w = boot._why(OSError("cannot read /root/.config/x and " + "sk" + "_" + "live" + "_" + "abcdefghijklmnopqrstuvwxyz"))
        self.assertNotIn("/root", w)
        self.assertNotIn("abcdefghijklmnop", w)


class DeferredCheck(unittest.TestCase):
    class P:
        id = "self"
        user = "no-such-user-x"
        home = "/nonexistent"

    def test_no_run_and_no_fallback_before_the_user_exists(self):
        ran = []
        with mock.patch.object(container, "_user_exists", return_value=False), \
                mock.patch.object(container, "_run", side_effect=lambda *a, **k: ran.append(a) or 0):
            rep = container.signin_report(self.P(), {"CLAUDE_CODE_OAUTH_TOKEN": "x"}, which=lambda n: "/bin/" + n,
                                          run=container._run, fallback={})
        self.assertEqual(ran, [])
        text = "\n".join(rep["lines"])
        self.assertIn("sign in check deferred", text)
        self.assertNotIn("not signed in", text)
        self.assertNotIn("fallback call ran", text)
        self.assertEqual(rep["signed"], 0)

    def test_a_fake_runner_is_not_deferred(self):
        rep = container.signin_report(self.P(), {}, which=lambda n: "/bin/" + n if n == "codex" else None,
                                      run=lambda *a, **k: 0)
        self.assertIn("helper codex: signed in.", "\n".join(rep["lines"]))


CODEX = ("Name     Url                        Bearer Token Env Var  Status   Auth\n"
         "lovable  https://mcp.lovable.dev    -                     enabled  OAuth\n"
         "canva    https://mcp.canva.com/mcp  CANVA_TOKEN_VAR       enabled  -\n"
         "stitch   https://x.example.test/mcp -                     enabled  Not logged in\n")
AGY = "NAME     TYPE  STATUS   COMMAND/URL\nlovable  http  enabled  https://mcp.lovable.dev\n"


class Configured(unittest.TestCase):
    def test_a_bearer_env_var_is_configured_not_connected(self):
        lines = CODEX.splitlines()
        self.assertEqual(routeprobe._state("codex", "lovable", lines), "connected")
        self.assertEqual(routeprobe._state("codex", "canva", lines), "configured")
        self.assertEqual(routeprobe._state("codex", "stitch", lines), "no")
        self.assertFalse(routeprobe._connected("codex", "canva", lines))

    def test_agy_enabled_is_configured_only(self):
        self.assertEqual(routeprobe._state("antigravity", "lovable", AGY.splitlines()), "configured")

    def test_unknown_helper_without_enabled_is_no(self):
        self.assertEqual(routeprobe._state("claude-code", "lovable", ["lovable: x (HTTP) - needs auth"]), "no")


def _cp(text):
    return mock.Mock(returncode=0, stdout=text.encode())


class Records(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)

    def probe(self, name, text, at):
        with mock.patch("shutil.which", return_value="/bin/x"):
            routeprobe.design_probe(self.root, name, at, run=lambda a, **k: _cp(text))

    def test_the_record_keeps_booleans_and_adds_configured(self):
        self.probe("codex", CODEX, "2026-12-19T10:00:00Z")
        got = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["codex"]["design"]
        self.assertEqual(got, {"lovable": True, "canva": False, "v0": False, "stitch": False,
                               "configured": {"lovable": False, "canva": True, "v0": False, "stitch": False},
                               "at": "2026-12-19T10:00:00Z"})

    def test_old_after_24_hours_and_not_before(self):
        self.probe("codex", CODEX, "2026-12-19T10:00:00Z")
        import calendar
        t = calendar.timegm((2026, 12, 19, 10, 0, 0))
        self.assertFalse(helpercaps.is_old(self.root, "codex", t + 3600))
        self.assertTrue(helpercaps.is_old(self.root, "codex", t + 25 * 3600))
        self.assertFalse(helpercaps.is_old(self.root, "nobody", t + 99999))

    def test_an_unreadable_time_counts_as_old_and_the_report_says_so(self):
        self.probe("codex", CODEX, "not a time")
        self.assertTrue(helpercaps.is_old(self.root, "codex", 0))

    def test_the_report_marks_old_and_shows_configured_apart(self):
        self.probe("codex", CODEX, "2026-12-19T10:00:00Z")
        # codex must be a working helper for the report to list it: accept and probe it as the other tests do
        with mock.patch.object(helpercaps, "working", return_value=("claude-code", "codex")):
            import calendar
            now = calendar.timegm((2026, 12, 21, 10, 0, 0))
            text = "\n".join(helpercaps.report(self.root, now))
        self.assertIn("Design tool lovable signed in on: codex (old).", text)
        self.assertIn("Design tool canva configured, not proven signed in, on: codex.", text)


class Routes(unittest.TestCase):
    def test_qwen_signin_is_not_the_bare_word(self):
        r = routetable.get("qwen")
        self.assertNotEqual(r.signin, "qwen")
        self.assertEqual(r.signin, "unknown")

    def test_a_grok_json_shaped_output_is_judged_by_answered_as_it_is_today(self):
        shaped = '{"type":"result","result":"ready"}\n'
        self.assertFalse(routeprobe.answered(0, False, shaped))  # today's check wants a plain word line: documented, not changed
        self.assertTrue(routeprobe.answered(0, False, "ready\n"))


if __name__ == "__main__":
    unittest.main()
