"""G-0345 part 1: the new CLI routes, the lock group, the design probe and the capability report. Fakes only."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import helpercaps, helpersession, routeprobe, routetable, seats


def cp(text, code=0):
    return subprocess.CompletedProcess([], code, stdout=text.encode("utf-8"), stderr=b"")


CLAUDE = ("Checking MCP server health...\n\n"
          "lovable: https://mcp.lovable.dev (HTTP) - ✔ Connected\n"
          "canva: https://mcp.canva.com/mcp (HTTP) - ! Needs authentication\n"
          "v0: https://v0.app/api/mcp (HTTP) - ✔ Connected\n")
CODEX = ("Name     Url                      Auth\n"
         "lovable  https://mcp.lovable.dev  OAuth\n"
         "stitch   https://stitch.x/mcp     Not logged in\n"
         "v0       https://v0.app/api/mcp   Not logged in\n"
         "canva    https://c.example/mcp    STITCH_API_KEY\n")
OPENCODE = "✓ lovable  connected\n✗ canva  failed\n✓ v0  connected\n"
AGY = "lovable  enabled\ncanva  enabled\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def probes(self):
        return json.loads((self.root / ".umwayi/probes.json").read_text())["probes"]


class RouteTests(Base):
    def test_table_valid_with_new_routes_unverified(self):
        self.assertEqual(routetable.validate(), [])
        for n in ("cursor", "grok", "auggie", "qwen"):
            r = routetable.get(n)
            self.assertIsNotNone(r, n)
            self.assertFalse(r.verified, n)
        self.assertEqual(routetable.get("cursor").command, "agent")
        self.assertEqual(routetable.get("cursor").noninteractive, ("-p",))
        g = routetable.get("grok")
        for w in ("--output-format", "json", "-p"):
            self.assertIn(w, g.noninteractive)
        self.assertEqual(g.write_flags, ("--always-approve",))  # G-0373: only a builder auto approves; the rest read with plan mode
        self.assertEqual(g.readonly_flags, ("--permission-mode", "plan"))
        self.assertEqual(g.signin, "grok login --device-auth")
        self.assertIn("--print", routetable.get("auggie").noninteractive)
        self.assertFalse(routetable.get("auggie").free)
        self.assertFalse(routetable.get("qwen").headless_signin)
        self.assertTrue(routetable.get("cursor").headless_signin)

    def test_warp_and_freebuff_are_known_but_not_routes(self):
        for n in ("warp", "freebuff"):
            self.assertIn(n, routetable.NOT_ROUTES)
            self.assertNotIn(n, routetable.ROUTES)
        bad = dict(routetable.ROUTES)
        bad["warp"] = routetable.ROUTES["cursor"]
        self.assertTrue(routetable.validate(bad))

    def test_lock_group(self):
        self.assertEqual(routetable.lock_group_of("cursor"), "agent-host")
        self.assertEqual(routetable.lock_group_of("grok"), "agent-host")
        self.assertEqual(routetable.lock_group_of("codex"), "")
        self.assertEqual(routetable.lock_group_of("nonsense"), "")
        self.assertEqual(routetable.lock_group_of(None), "")

    def test_new_routes_are_disabled_until_probe_and_acceptance(self):
        for n in ("cursor", "grok", "auggie", "qwen"):
            self.assertFalse(routetable.enabled(self.root, n))
        self.assertNotIn("cursor", helpercaps.working(self.root))


class LockGroupTests(Base):
    def use(self, name, platform, wait=0):
        return helpersession.use(self.root, name, platform, wait_s=wait, sleep=lambda s: None)

    def test_cursor_busy_means_grok_is_busy(self):
        with self.use("cur", "cursor") as a:
            self.assertFalse(a.busy)
            self.assertEqual(a.flags, [])
            with self.use("gro", "grok") as b:
                self.assertTrue(b.busy)
                self.assertEqual(b.flags, [])
                self.assertFalse(b.note_start())
        with self.use("gro", "grok") as c:  # freed after the first run
            self.assertFalse(c.busy)

    def test_other_helpers_are_unaffected_while_cursor_runs(self):
        with self.use("cur", "cursor") as a:
            self.assertFalse(a.busy)
            with self.use("m1", "muse") as m:
                self.assertFalse(m.busy)
            with self.use("cc", "claude-code") as c:
                self.assertFalse(c.busy)
            self.assertIsNone(self.use("gm", "auggie").__enter__())  # no group, no session: unchanged (auggie is a route platform with no session shape)

    def test_same_group_member_twice_is_busy(self):
        with self.use("cur", "cursor") as a:
            with self.use("cur2", "cursor") as b:
                self.assertTrue(b.busy)

    def test_no_group_keeps_the_old_behaviour(self):
        with self.use("m1", "muse") as a:
            self.assertFalse(a.busy)
            with self.use("m1", "muse") as b:
                self.assertTrue(b.busy)
            with self.use("m2", "kiro") as c:  # G-0382: two Muse agents share the one Muse session, so the other helper CLI is Kiro
                self.assertFalse(c.busy)

    def test_the_off_switch_and_session_false(self):
        with mock.patch.dict("os.environ", {helpersession.ENV_OFF: "0"}):
            self.assertIsNone(self.use("cur", "cursor").__enter__())
        self.assertIsNone(helpersession.use(self.root, "cur", "cursor", session=False).__enter__())


class DesignProbeTests(Base):
    def run_probe(self, name, text, code=0, command=None):
        calls = []

        def fake(argv, **kw):
            calls.append((argv, kw))
            return cp(text, code)

        with mock.patch("shutil.which", return_value="/bin/" + (command or name)):
            out = routeprobe.design_probe(self.root, name, "2026-12-19", run=fake)
        return out, calls

    def test_claude_connected_lines(self):
        out, calls = self.run_probe("claude-code", CLAUDE, command="claude")
        self.assertEqual(out.code, 0)
        self.assertEqual(calls[0][0][1:], ["mcp", "list"])
        d = self.probes()["claude-code"]["design"]
        self.assertEqual(d, {"lovable": True, "canva": False, "v0": True, "stitch": False, "at": "2026-12-19",
                             "configured": {"lovable": False, "canva": False, "v0": False, "stitch": False}})

    def test_codex_table(self):
        self.run_probe("codex", CODEX)
        d = self.probes()["codex"]["design"]
        self.assertTrue(d["lovable"])
        self.assertFalse(d["stitch"])  # Not logged in
        self.assertFalse(d["v0"])
        self.assertFalse(d["canva"])  # a bearer env var is shown: configured, not signed in (G-0335 p2)
        self.assertTrue(d["configured"]["canva"])

    def test_opencode_marks(self):
        self.run_probe("opencode", OPENCODE)
        d = self.probes()["opencode"]["design"]
        self.assertEqual((d["lovable"], d["canva"], d["v0"]), (True, False, True))

    def test_agy_enabled_is_not_enough(self):
        self.run_probe("antigravity", AGY, command="agy")
        d = self.probes()["antigravity"]["design"]
        self.assertFalse(any(d[t] for t in routeprobe.DESIGN_TOOLS))

    def test_only_booleans_and_the_output_is_not_stored(self):
        self.run_probe("claude-code", CLAUDE + "token=SECRETWORD\n", command="claude")
        raw = (self.root / ".umwayi/probes.json").read_text()
        self.assertNotIn("SECRETWORD", raw)
        self.assertNotIn("mcp.lovable.dev", raw)
        d = self.probes()["claude-code"]["design"]
        for k, v in d.items():
            if k == "configured":
                self.assertTrue(all(isinstance(x, bool) for x in v.values()))
            else:
                self.assertTrue(isinstance(v, bool) or k == "at")

    def test_a_failed_list_records_nothing(self):
        out, _ = self.run_probe("codex", "boom", code=2)
        self.assertEqual(out.code, 3)
        self.assertFalse((self.root / ".umwayi/probes.json").exists())

    def test_missing_program_and_unknown_name(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(routeprobe.design_probe(self.root, "codex", "2026-12-19").code, 3)
        self.assertEqual(routeprobe.design_probe(self.root, "Bad Name", "2026-12-19").code, 64)
        self.assertEqual(routeprobe.design_probe(self.root, "nothere", "2026-12-19").code, 64)

    def test_a_design_record_never_enables_a_route(self):
        self.run_probe("codex", CODEX)
        self.assertFalse(routetable.probe_ok(self.root, "codex"))
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_a_route_probe_keeps_the_design_record(self):
        self.run_probe("codex", CODEX)
        self.design_before = dict(self.probes()["codex"]["design"])
        route = routetable.get("codex")
        rec = routeprobe._record_of(route, 0, "ready\n", False, 1.0, "2026-12-19")
        routeprobe._write(self.root, "codex", rec)
        got = self.probes()["codex"]
        self.assertEqual(got["design"], self.design_before)
        self.assertIn("exit_code", got)


class CapsTests(Base):
    def enable(self, name):
        route = routetable.get(name)
        rec = routeprobe._record_of(route, 0, "ready\n", False, 1.0, "2026-12-19")
        routeprobe._write(self.root, name, rec)
        (self.root / ".umwayi").mkdir(exist_ok=True)
        with open(self.root / routetable.ACCEPT_FILE, "a") as f:
            f.write("accept %s\n" % name)

    def test_working_starts_with_the_seat_helpers(self):
        self.assertEqual(helpercaps.working(self.root), ("claude-code", "opencode", "muse"))

    def test_an_enabled_route_is_working_and_in_the_pool(self):
        self.enable("cursor")
        self.assertIn("cursor", helpercaps.working(self.root))
        self.assertIn("cursor", seats.rsw.pool(self.root))  # the existing gate adds it: BASE_POOL is not changed

    def test_design_capable_needs_working_and_a_signed_in_tool(self):
        with mock.patch("shutil.which", return_value="/bin/x"):
            routeprobe.design_probe(self.root, "claude-code", "2026-12-19", run=lambda a, **k: cp(CLAUDE))
            routeprobe.design_probe(self.root, "codex", "2026-12-19", run=lambda a, **k: cp(CODEX))
        self.assertEqual(helpercaps.design_capable(self.root), ("claude-code",))  # codex is not accepted, so not working
        self.assertEqual(helpercaps.design_capable(self.root, "lovable"), ("claude-code",))
        self.assertEqual(helpercaps.design_capable(self.root, "stitch"), ())
        self.assertEqual(helpercaps.design_capable(self.root, "gamma"), ())
        self.enable("codex")
        self.assertEqual(helpercaps.design_capable(self.root, "lovable"), ("claude-code", "codex"))

    def test_no_record_means_not_design_capable(self):
        self.assertEqual(helpercaps.design_capable(self.root), ())

    def test_bad_probes_file_fails_closed(self):
        (self.root / ".umwayi").mkdir()
        (self.root / ".umwayi/probes.json").write_text("{not json")
        self.assertEqual(helpercaps.design_capable(self.root), ())
        self.assertEqual(helpercaps.working(self.root), ("claude-code", "opencode", "muse"))

    def test_report_lines(self):
        lines = helpercaps.report(self.root)
        text = "\n".join(lines)
        self.assertIn("Working helpers (3)", text)
        self.assertIn("grok (lock group agent-host)", text)
        self.assertIn("paid plan", text)
        self.assertIn("Known, not a route: warp", text)
        self.assertIn("Known, not a route: freebuff", text)

    def test_the_cli_command_is_read_only(self):
        import io
        from umwayi import cli
        buf = io.StringIO()
        code = cli.main(["--root", str(self.root), "agent", "caps"], out=buf)  # fails, never skips, when it cannot run
        self.assertEqual(code, 0)
        self.assertIn("Working helpers", buf.getvalue())
        self.assertFalse((self.root / ".umwayi").exists())


if __name__ == "__main__":
    unittest.main()
