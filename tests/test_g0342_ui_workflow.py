"""G-0342 (owner, 2026-12-19, queue Q-0938): the UI workflow code. Design tools are design tools only: a registry rendered for
every CLI helper, a publish refusal, an acceptance list, a run record and a data rule. Fakes only: no network, no real tool,
no process, no file outside a temp folder."""
import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import agents, designrun, designtools, uigoal  # noqa: E402

MODULES = ("designtools", "uigoal", "designrun")
GOOD = ("screens: home, settings\nwidths: 360, 768, 1280\nschemes: light, dark\ncontrast: 4.5\n"
        "labels: required\ntab_order: checked\n")


class Registry(unittest.TestCase):
    def test_shape_and_no_secret(self):
        self.assertEqual(sorted(designtools.REGISTRY), ["canva", "gamma", "lovable", "stitch", "v0"])
        for name, t in designtools.REGISTRY.items():
            self.assertTrue(t["url"].startswith("https://"), name)
            self.assertIn(t["sign_in"], ("oauth", "api_key"))
            self.assertIsInstance(t["publishes"], bool)
        text = json.dumps(designtools.REGISTRY).lower()
        for word in ("token", "secret", "bearer", "password"):
            self.assertNotIn(word, text)

    def test_gamma_is_off(self):
        self.assertEqual(designtools.enabled(), ["stitch", "v0", "lovable", "canva"])
        with self.assertRaises(ValueError):
            designtools.render_codex(["gamma"])

    def test_formats_cover_every_platform(self):
        for platform in tuple(agents.PLATFORMS)[:4] + ("copilot",):  # G-0387: the route platforms declared but not built need no format yet
            self.assertIn(platform, designtools.FORMATS)
        for platform, kind in designtools.FORMATS.items():
            self.assertIn(kind, ("add", None))
            if kind == "add":
                self.assertIn("mcp add", designtools.FLAGS[platform])


class Renderers(unittest.TestCase):
    def test_claude(self):
        self.assertEqual(designtools.render_claude("v0"),
                         ["claude", "mcp", "add", "--transport", "http", "v0", "https://v0.app/api/mcp"])

    def test_every_add_argv(self):
        for platform, kind in designtools.FORMATS.items():
            if kind != "add":
                with self.assertRaises(ValueError):
                    designtools.add_argv(platform, "canva")
                continue
            argv = designtools.add_argv(platform, "canva")
            self.assertIn("https://mcp.canva.com/mcp", argv)
            self.assertIn("canva", argv)
            self.assertIn("mcp", argv)

    def test_codex_toml(self):
        self.assertEqual(designtools.render_codex(["canva", "v0"]),
                         '[mcp_servers.canva]\nurl = "https://mcp.canva.com/mcp"\n\n'
                         '[mcp_servers.v0]\nurl = "https://v0.app/api/mcp"\n')

    def test_json_and_bridge(self):
        self.assertEqual(json.loads(designtools.render_json(["stitch"])),
                         {"mcpServers": {"stitch": {"url": "https://stitch.googleapis.com/mcp"}}})
        self.assertEqual(json.loads(designtools.render_bridge("canva")),
                         {"mcpServers": {"canva-bridge": {"command": "npx",
                                                          "args": ["-y", "mcp-remote@latest", "https://mcp.canva.com/mcp"]}}})

    def test_unknown_tool(self):
        with self.assertRaises(ValueError):
            designtools.render_json(["nope"])

    def test_config_target_only_where_named(self):
        self.assertEqual(designtools.config_target("copilot", "/h"), Path("/h/.copilot/mcp-config.json"))
        self.assertIsNone(designtools.config_target("kiro", "/h"))
        self.assertIsNone(designtools.config_target("claude-code", "/h"))

    def test_renderers_write_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            designtools.render_codex(["v0"])
            designtools.render_json(["v0"])
            designtools.add_argv("amp", "v0")
            self.assertEqual(list(Path(home).iterdir()), [])


class Publish(unittest.TestCase):
    def test_words_refused(self):
        for action in ("publish_app", "Deploy", "get_host_url", "share_link", "set_Domain"):
            self.assertEqual(designtools.check_publish(action), "Design: a publish action is refused (%s)." % action)

    def test_plain_action_passes(self):
        self.assertIsNone(designtools.check_publish("generate_screen"))

    def test_flagged_tool_refuses_more(self):
        self.assertIsNone(designtools.check_publish("get_preview_link", "stitch"))
        self.assertIsNotNone(designtools.check_publish("get_preview_link", "v0"))
        self.assertIsNotNone(designtools.check_publish("preview", "unknown_tool"))  # unknown counts as one that publishes

    def test_not_text(self):
        self.assertIsNotNone(designtools.check_publish(None))
        self.assertIsNotNone(designtools.check_publish("  "))


class Acceptance(unittest.TestCase):
    def test_round_trip(self):
        data = uigoal.parse_acceptance(GOOD)
        self.assertEqual(data["screens"], ["home", "settings"])
        self.assertEqual(data["widths"], [360, 768, 1280])
        self.assertEqual(uigoal.parse_acceptance(uigoal.render_acceptance(data)), data)

    def test_bad(self):
        cases = ["", "screens: a\n", GOOD + "colour: red\n", GOOD + "labels: required\n",
                 GOOD.replace("360, 768, 1280", "360, 1280"), GOOD.replace("light, dark", "light"),
                 GOOD.replace("4.5", "1.2"), GOOD.replace("4.5", "high"), GOOD.replace("checked", "maybe"),
                 GOOD.replace("home, settings", ""), "no colon here\n"]
        for text in cases:
            with self.assertRaises(ValueError, msg=text) as cm:
                uigoal.parse_acceptance(text)
            self.assertTrue(str(cm.exception).startswith("UI acceptance: "))

    def test_mark(self):
        self.assertTrue(uigoal.is_ui("UI: a login screen"))
        self.assertTrue(uigoal.is_ui("  ui: x"))
        self.assertFalse(uigoal.is_ui("Shadow: x"))
        self.assertFalse(uigoal.is_ui(None))


class Run(unittest.TestCase):
    def test_record_shape_and_append(self):
        rec = designrun.record("T-1", "stitch", 2, ["width 360"], [{"by": "u-claude", "ok": True}])
        self.assertEqual(sorted(rec), ["checks", "credits_spent", "published", "task", "tool", "votes"])
        self.assertIs(rec["published"], False)
        with tempfile.TemporaryDirectory() as root:
            path = designrun.append(root, rec)
            self.assertEqual(path, Path(root, ".umwayi", "design", "runs.jsonl"))
            self.assertEqual(json.loads(path.read_text().splitlines()[0]), rec)

    def test_published_true_refused(self):
        with self.assertRaises(ValueError):
            designrun.record("T-1", "v0", 1, [], [], published=True)
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                designrun.append(root, {"task": "T", "tool": "v0", "credits_spent": 1, "published": True})
            self.assertFalse(Path(root, ".umwayi").exists())

    def test_vote_by_a_tool_refused(self):
        for by in ("v0", "Canva", " stitch "):
            with self.assertRaises(ValueError):
                designrun.record("T-1", "stitch", 0, [], [{"by": by}])
        with self.assertRaises(ValueError):
            designrun.record("T-1", "stitch", 0, [], [{"ok": True}])

    def test_unknown_tool_and_credits(self):
        with self.assertRaises(ValueError):
            designrun.record("T", "nope", 0, [], [])
        for bad in (-1, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                designrun.record("T", "v0", bad, [], [])


class DataRule(unittest.TestCase):
    def send(self, text, helper_ok=True, source=None, blocklist=""):
        with mock.patch("umwayi.datarule.reads_user_text", return_value=helper_ok):
            return designrun.prompt_for_tool("/root", "u-helper", text, source, {"UMWAYI_BLOCKLIST": blocklist})

    def test_public_text_passes(self):
        self.assertEqual(self.send("A login screen with two fields.\nA big button."),
                         ("A login screen with two fields.\nA big button.", None))

    def test_helper_that_may_not_read_user_text(self):
        out, line = self.send("A login screen.", helper_ok=False)
        self.assertIsNone(out)
        self.assertIn("data rule", line)

    def test_personal_files_never_sent(self):
        for source in ("queue.md", "/r/main-goal.md", "memory/note.md", "x/LOGBOOK.md"):
            out, line = self.send("fine text", source=source)
            self.assertIsNone(out, source)
            self.assertIn("personal file", line)

    def test_blocklisted_word_refused_and_not_named(self):
        out, line = self.send("Made for Acmecorp users", blocklist="acmecorp")
        self.assertIsNone(out)
        self.assertNotIn("acmecorp", line.lower())
        self.assertIn("blocklist", line)

    def test_scrub_drops_secret_lines(self):
        key = "k" + "a1b2" * 6
        out, line = self.send("A screen.\nkey is %s\nmail me@example.test" % key)
        self.assertEqual((out, line), ("A screen.", None))

    def test_empty(self):
        self.assertIsNotNone(self.send("   ")[1])
        self.assertIsNotNone(self.send("mail me@example.test")[1])


class Imports(unittest.TestCase):
    def test_no_network_no_process(self):
        banned = {"socket", "urllib", "http", "requests", "subprocess", "ssl", "deploy"}
        for name in MODULES:
            tree = ast.parse(Path(REPO, "umwayi", name + ".py").read_text())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                for n in names:
                    self.assertNotIn(n.split(".")[0], banned, name)


if __name__ == "__main__":
    unittest.main()
