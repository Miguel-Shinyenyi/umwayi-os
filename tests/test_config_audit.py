"""Opt-12: tools/config_audit.py runs on this repository and its unread list
matches the ratchet fixture tests/data/config_audit_unread.json.

The fixture is a ratchet: the unread list may only shrink. A key the tool
finds unread that is not in the fixture fails the test with its name. When
a fixture entry is fixed for real (the key is removed or wired), shrink the
fixture to the new shorter list in the same change.
"""

import contextlib
import io
import json
import unittest
from pathlib import Path

from tools import config_audit

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "data" / "config_audit_unread.json"

EXPECTED_CONFIGS = (
    "units.yaml",
    "autonomy.example.yaml",
    "agents.example.yaml",
    "goal.rules.example.yaml",
    "serve.rules.example.yaml",
    "schedule.example.yaml",
    "anyproject",
)


class ConfigAuditTests(unittest.TestCase):
    def test_the_tool_runs_on_this_repository_with_no_crash(self):
        result = config_audit.audit(REPO)
        self.assertEqual(result["errors"], [], "a config file the tool should read is missing")
        self.assertTrue(result["rows"], "the audit found no keys at all")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(config_audit.main(["--root", str(REPO)]), 0)

    def test_every_example_config_has_at_least_one_used_key(self):
        result = config_audit.audit(REPO)
        used = {row["config"] for row in result["rows"] if row["status"] == "used"}
        for name in EXPECTED_CONFIGS:
            self.assertIn(name, used, "%s has no used key" % name)

    def test_the_unread_list_equals_the_fixture(self):
        result = config_audit.audit(REPO)
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertIsInstance(fixture, list)
        new = sorted(set(result["unread"]) - set(fixture))
        self.assertEqual(new, [], "new unread key(s): %s" % ", ".join(new))
        gone = sorted(set(fixture) - set(result["unread"]))
        self.assertEqual(gone, [], "fixture entries that are used now, shrink the fixture: %s" % ", ".join(gone))


if __name__ == "__main__":
    unittest.main()
