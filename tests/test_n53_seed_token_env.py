"""n53: the seed replaced the Modal agents.yaml with the owner's Mac copy and lost `token_env` on the claude rows, so every Claude gate said
`login: not signed in`. The seed now keeps or adds `token_env: CLAUDE_CODE_OAUTH_TOKEN` for the admin's project only, and says which keys
of the old Modal copy the owner copy lacks. Names and counts only; no value is written."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import seed

MAC = "/Users/example/work/agentwork"  # a folder that does not exist here


def row(name, platform="claude-code", command="claude", token=False, work=MAC):
    text = f"  - name: {name}\n    platform: {platform}\n    command: {command}\n    workdir: {work}\n    timeout_minutes: 30\n"
    return text + ("    token_env: CLAUDE_CODE_OAUTH_TOKEN\n" if token else "") + "    max_turns: 40\n"


MODAL = "agents:\n" + row("u-guide", token=True) + row("u-builder", token=True)
MAC_COPY = "agents:\n" + row("u-guide") + row("u-builder")


class SeedTokenTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.store, self.home = base / "store", base / "home"
        self.root = self.home / "root"
        (self.root / ".git" / "info").mkdir(parents=True)
        self.lines = []

    def run_seed(self, old, new, token_ok):
        if old is not None:
            (self.root / "agents.yaml").write_text(old, encoding="utf-8")
        (self.store / "seed").mkdir(parents=True, exist_ok=True)
        (self.store / "seed" / "agents.yaml").write_text(new, encoding="utf-8")
        (self.store / "seed" / ".again").write_text("", encoding="utf-8")
        seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy")
        return seed.place(self.home, self.root, self.lines.append, "toy", token_ok=token_ok)

    def placed(self):
        return (self.root / "agents.yaml").read_text(encoding="utf-8")

    def load(self, cooperative):
        from umwayi import agents
        env = {"UMWAYI_COOPERATIVE_CONTAINER": "1"} if cooperative else {}
        with mock.patch.dict(os.environ, env, clear=False):
            if not cooperative:
                os.environ.pop("UMWAYI_COOPERATIVE_CONTAINER", None)
            with mock.patch.object(agents.confine, "platform_is_not_linux", return_value=False):
                return agents.load(self.root)

    def test_the_admin_project_keeps_token_env_on_the_claude_rows(self):
        self.run_seed(MODAL, MAC_COPY, True)
        text = self.placed()
        self.assertEqual(text.count("token_env: CLAUDE_CODE_OAUTH_TOKEN"), 2)
        self.assertTrue(any("token_env was kept or added for 2 claude rows: u-guide, u-builder." in ln for ln in self.lines))
        self.assertEqual(len(self.load(True)), 2)

    def test_the_line_sits_after_timeout_minutes_and_nothing_else_changes(self):
        self.run_seed(MODAL, MAC_COPY, True)
        old, new = MAC_COPY.splitlines(), self.placed().splitlines()
        self.assertEqual(len(new), len(old) + 2)
        self.assertEqual([ln for ln in new if "token_env" not in ln and "workdir" not in ln], [ln for ln in old if "workdir" not in ln])
        i = new.index("    token_env: CLAUDE_CODE_OAUTH_TOKEN")
        self.assertIn("timeout_minutes", new[i - 1])

    def test_a_project_with_no_old_copy_still_gets_the_line(self):
        self.run_seed(None, MAC_COPY, True)
        self.assertEqual(self.placed().count("token_env:"), 2)

    def test_a_non_admin_project_never_gets_the_line_and_the_load_still_works(self):
        self.run_seed(MODAL, MAC_COPY, False)
        self.assertNotIn("token_env", self.placed())
        self.assertFalse(any("token_env was kept" in ln for ln in self.lines))
        self.assertEqual(len(self.load(False)), 2)

    def test_the_admin_copy_fails_to_load_outside_a_cooperative_container(self):
        from umwayi.errors import ConfigError
        self.run_seed(MODAL, MAC_COPY, True)
        with self.assertRaises(ConfigError):
            self.load(False)

    def test_only_the_claude_command_rows_get_it(self):
        mixed = "agents:\n" + row("u-a") + row("u-b", command="other") + row("u-c", platform="other")
        self.run_seed(None, mixed, True)
        self.assertEqual(self.placed().count("token_env:"), 1)

    def test_the_lost_keys_of_the_old_copy_are_said_as_counts(self):
        self.run_seed(MODAL, MAC_COPY, True)
        self.assertIn("project toy: Seed: the Modal agents.yaml has key token_env on 2 rows that the owner copy lacks.", self.lines)

    def test_no_lost_line_when_the_copies_agree_on_keys(self):
        self.run_seed(MAC_COPY, MAC_COPY, False)
        self.assertFalse(any("Seed: the Modal agents.yaml" in ln for ln in self.lines))

    def test_a_second_seed_changes_nothing(self):
        self.run_seed(MODAL, MAC_COPY, True)
        first = self.placed()
        self.lines.clear()
        self.run_seed(None, MAC_COPY, True)
        self.assertEqual(self.placed(), first)

    def test_no_value_is_written(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat-secretvalue"}):
            self.run_seed(MODAL, MAC_COPY, True)
        self.assertNotIn("secretvalue", self.placed() + "\n".join(self.lines))


if __name__ == "__main__":
    unittest.main()
