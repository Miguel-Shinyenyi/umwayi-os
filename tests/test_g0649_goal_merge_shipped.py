"""G-0649: no rules file that ships in the repo says Yes to `goal_merge`, `panel_answer` or `queue_answer`. Those Yes rows belong to the owner's own rules file."""
from __future__ import annotations

import unittest
from pathlib import Path

from umwayi import miniyaml

ROOT = Path(__file__).resolve().parent.parent
OWNER_TYPES = {"goal_merge", "panel_answer", "queue_answer"}


def shipped():
    names = [ROOT / "rules.yaml", ROOT / "goal.rules.example.yaml", ROOT / "serve.rules.example.yaml"]
    names += sorted((ROOT / "adapters").glob("*/rules*.yaml"))
    return [p for p in names if p.is_file()]


def yes_rows(path):
    data = miniyaml.loads(path.read_text(encoding="utf-8"))
    rows = data.get("rules") if isinstance(data, dict) else None
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or str(row.get("verdict")).lower() != "yes":
            continue
        types = (row.get("matchers") or {}).get("type") or []
        types = [types] if isinstance(types, str) else types
        out += [(row.get("id"), t) for t in types if t in OWNER_TYPES]
    return out


class ShippedRulesTests(unittest.TestCase):
    def test_some_rules_files_are_found(self):
        self.assertGreaterEqual(len(shipped()), 3)

    def test_no_shipped_rules_file_says_yes_to_the_owner_types(self):
        for path in shipped():
            self.assertEqual(yes_rows(path), [], str(path))

    def test_the_text_scan_agrees(self):
        for path in shipped():
            text = path.read_text(encoding="utf-8")
            for word in OWNER_TYPES:
                self.assertNotIn(word, text, f"{path} names {word}")


if __name__ == "__main__":
    unittest.main()
