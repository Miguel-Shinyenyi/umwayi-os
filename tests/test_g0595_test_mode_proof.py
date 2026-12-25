"""G-0595 (guide review G-0386 points 1 and 2): UMWAYI_TEST_MODE and open mode lift the day cap and nothing else.
Real code, no network. The five percent Bedrock stop and the proxy call caps do not read either word."""
import json
import re
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy, container, testmode
from tests.test_g0551_bedrock_stop import GateBase
from umwayi import bedrockgate

ROOT = Path(__file__).resolve().parents[1]
WORD = "UMWAYI_TEST_MODE"
PROJECT = types.SimpleNamespace(id="toy", user="umwayi-toy", home="/nonexistent-home", enabled=True, owner=None)


class WhereTheWordComesFrom(unittest.TestCase):
    def test_the_child_environment_never_copies_the_word(self):
        env = container.child_environ(PROJECT, {WORD: "1", "PATH": "/x"})
        self.assertNotIn(WORD, env)

    def test_a_slice_without_the_flag_does_not_set_the_word_even_when_the_parent_holds_it(self):
        text = (ROOT / "deploy" / "container.py").read_text(encoding="utf-8")
        i = text.index("if test_mode is True:")
        self.assertIn("env[testmode.ENV] = \"1\"", text[i:i + 300])

    def test_only_container_writes_the_word(self):
        for path in sorted((ROOT / "deploy").glob("*.py")) + sorted((ROOT / "umwayi").rglob("*.py")):
            if path.name in ("container.py", "testmode.py"):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"(testmode\.ENV|%s)\s*\]\s*=" % WORD, text), path.name)

    def test_the_word_is_not_in_the_projects_file_the_image_or_the_pass_on_list(self):
        self.assertNotIn(WORD, (ROOT / "deploy" / "projects.json").read_text(encoding="utf-8"))
        self.assertNotIn(WORD, (ROOT / "deploy" / "modal_projects.py").read_text(encoding="utf-8"))
        self.assertNotIn(WORD, container.PASSED_ON)
        json.loads((ROOT / "deploy" / "projects.json").read_text(encoding="utf-8"))

    def test_the_default_of_every_entry_point_is_off(self):
        self.assertFalse(testmode.on({}))
        self.assertFalse(testmode.on({WORD: "true"}))


class WhatTheTwoModesDoNotLift(unittest.TestCase):
    def test_the_gate_and_the_proxy_read_neither_word(self):
        for name in ("umwayi/bedrockgate.py", "deploy/bedrockproxy.py", "deploy/proxylaunch.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for word in ("testmode", "open_mode", "TEST_MODE"):
                self.assertNotIn(word, text, f"{name} reads {word}")

    def test_the_call_caps_keep_their_values(self):
        self.assertEqual((bedrockproxy.RUN_CALLS, bedrockproxy.SLICE_CALLS), (150, 600))


class CreditStopHoldsInBothModes(GateBase):
    def test_the_five_percent_stop_refuses_with_test_mode_on(self):
        self.credits("    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n")
        with mock.patch.dict("os.environ", {WORD: "1"}):
            self.assertIn("5 percent", self.verdict())

    def test_the_five_percent_stop_refuses_with_open_budget_mode(self):
        self.credits("    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n")
        (self.root / "units.yaml").write_text((self.root / "units.yaml").read_text(encoding="utf-8")
                                              + "limits:\n  mode: open\n", encoding="utf-8")
        self.assertIn("5 percent", self.verdict())
        self.assertEqual(bedrockgate.STOP_PERCENT, 5)


if __name__ == "__main__":
    unittest.main()
