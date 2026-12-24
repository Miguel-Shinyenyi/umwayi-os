"""G-0553: the guide's review points of the Bedrock merge. The .aws files reach a slice only while the route is on; the route may use a profile name."""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import container, logins
from umwayi import routeplatform, units

REPO = Path(__file__).resolve().parent.parent
TODAY = "2026-12-24"
SECRET = "SECRETVALUE"


def _mount():
    base = tempfile.mkdtemp()
    for rel, text in ((".aws/credentials", f"[default]\naws_secret_access_key = {SECRET}\n"), (".aws/config", "[default]\nregion = us-east-1\n"),
                      (".codex/auth.json", "{}")):
        path = Path(base) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return base


class LoginCopyTests(unittest.TestCase):
    def setUp(self):
        self.mount, self.home = _mount(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.mount, True)
        self.addCleanup(shutil.rmtree, self.home, True)
        self.chown = lambda *a: None

    ALL_OFF = {"UMWAYI_CLI_BEDROCK_OPENCODE": "0", "UMWAYI_CLI_BEDROCK_AIDER": "0"}  # G-0559: the two harness routes are on by default, a word 0 turns each off

    def test_a_harness_on_by_default_copies_the_files_and_never_says_bedrock_off(self):
        off = container.logins_off({})
        self.assertEqual(off, ("bedrock",))  # G-0560: the harnesses reach Bedrock through the proxy, so only the text route copies the .aws files
        report = logins.install(self.mount, self.home, None, self.chown, off=off)
        self.assertNotIn("bedrock", report["present"])
        self.assertEqual(container.logins_off({"UMWAYI_CLI_BEDROCK": "1"}), ())  # the text route on: the files copy

    def test_route_off_copies_nothing_and_says_so(self):
        off = container.logins_off(self.ALL_OFF)
        self.assertEqual(off, ("bedrock",))
        report = logins.install(self.mount, self.home, None, self.chown, off=off)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".aws")))
        self.assertEqual(report["off"], ["bedrock"])
        self.assertNotIn("bedrock", report["present"] + report["absent"] + report["refused"])
        line = logins.line("p1", report)
        self.assertIn("bedrock off", line)
        self.assertNotIn(SECRET, line)
        self.assertTrue(os.path.exists(os.path.join(self.home, ".codex", "auth.json")))

    def test_route_on_copies_the_two_files_with_the_usual_modes(self):
        off = container.logins_off({"UMWAYI_CLI_BEDROCK": "1"})
        self.assertEqual(off, ())
        report = logins.install(self.mount, self.home, None, self.chown, off=off)
        self.assertIn("bedrock", report["present"])
        for rel in (".aws/credentials", ".aws/config"):
            path = os.path.join(self.home, rel)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.home, ".aws")).st_mode), 0o700)
        self.assertNotIn("bedrock off", logins.line("p1", report))

    def test_other_clis_are_unchanged_and_default_install_has_no_off(self):
        report = logins.install(self.mount, self.home, None, self.chown)
        self.assertEqual(report["off"], [])
        self.assertIn("bedrock", report["present"])
        self.assertIn("codex", report["present"])

    def test_no_owner_folder_with_the_route_off(self):
        report = logins.install(None, self.home, None, self.chown, off=("bedrock",))
        self.assertNotIn("bedrock", report["absent"])
        self.assertEqual(report["off"], ["bedrock"])

    def test_the_end_of_the_slice_deletes_the_copies(self):
        logins.install(self.mount, self.home, None, self.chown, off=())
        Path(self.home, ".aws", "config").write_text("[default]\nregion = eu-west-1\n", encoding="utf-8")
        self.assertIn(".aws/config", logins.collect(self.mount, self.home))
        logins.remove(self.home)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".aws")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".codex")))

    def test_the_owner_flag_file_switches_the_route_on(self):
        store = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, store, True)
        from umwayi import clienable
        for cli in ("bedrock-opencode", "bedrock-aider"):
            Path(store, clienable.flag_name(cli)).write_text("off", encoding="ascii")
        clienable.export(store, env := {})
        self.assertEqual(container.logins_off(env), ("bedrock",))  # G-0559: the owner flag file turns each harness off
        Path(store, clienable.flag_name("bedrock")).write_text("on", encoding="ascii")
        clienable.export(store, env := {})
        self.assertEqual(container.logins_off(env), ())


class ProfileTests(unittest.TestCase):
    BASE = ["/x/aws", "bedrock-runtime", "converse", "--model-id", "qwen.m-one", "--messages", "file://PRIVATE_TMP/messages.json",
            "--inference-config", "maxTokens=4096", "--region", "us-east-1", "--output", "json", "--no-cli-pager"]

    def test_key_absent_gives_no_profile_word(self):
        self.assertEqual(routeplatform.bedrock_argv("/x/aws", "qwen.m-one", "PRIVATE_TMP/messages.json"), self.BASE)

    def test_key_present_adds_the_profile(self):
        argv = routeplatform.bedrock_argv("/x/aws", "qwen.m-one", "PRIVATE_TMP/messages.json", None, "umwayi-os")
        self.assertEqual(argv, self.BASE + ["--profile", "umwayi-os"])
        argv = routeplatform.exec_argv("bedrock", "/x/aws", "P", model="qwen.m-one", messages_file="PRIVATE_TMP/messages.json", profile="a.b_c-1")
        self.assertEqual(argv[-2:], ["--profile", "a.b_c-1"])

    def test_a_bad_name_is_refused_with_a_fixed_line(self):
        for bad in ("", "a b", "x;y", "a" * 65, "p/../q", "naïve", 5):
            with self.assertRaises(ValueError) as ctx:
                routeplatform.bedrock_argv("/x/aws", "qwen.m-one", "m.json", None, bad)
            self.assertEqual(str(ctx.exception), routeplatform.BEDROCK_PROFILE_LINE)
        routeplatform.bedrock_argv("/x/aws", "qwen.m-one", "m.json", None, "a" * 64)

    def test_units_reads_and_checks_the_key(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        head = "version: 1\npublic: true\nproviders:\n  bedrock:\n    cost_kind: paid\n%s    limit:\n      cap_uu: 5\n"
        (root / "units.yaml").write_text(head % "", encoding="utf-8")
        self.assertIsNone(units.load(root, TODAY).providers["bedrock"].profile)
        (root / "units.yaml").write_text(head % "    profile: umwayi-os\n", encoding="utf-8")
        self.assertEqual(units.load(root, TODAY).providers["bedrock"].profile, "umwayi-os")
        (root / "units.yaml").write_text(head % "    profile: bad name\n", encoding="utf-8")
        with self.assertRaises(Exception):
            units.load(root, TODAY)


class DocsTests(unittest.TestCase):
    def test_the_docs_and_the_note_state_the_facts(self):
        doc = (REPO / "docs" / "bedrock.md").read_text(encoding="utf-8")
        for word in ("providers.bedrock.profile", "--profile NAME", "Owner decisions and what is unproven", "`bedrock off`", "80820711 bytes"):
            self.assertIn(word, doc)
        src = (REPO / "deploy" / "imagecmds.py").read_text(encoding="utf-8")
        self.assertNotIn("PLACEHOLDERS", src)
        self.assertIn("80820711 bytes", src)
        log = (REPO / "docs-parts" / "status-log" / "G-0369-self-panel-config.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("G-0548: Amazon Bedrock"), 1)


if __name__ == "__main__":
    unittest.main()
