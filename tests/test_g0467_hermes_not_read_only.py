"""G-0467: Hermes has no read only word (proved by a real run on 2026-12-22, see docs/panel.md), so it stays a builder only."""
import os
import unittest

from umwayi import routeplatform, routetable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class HermesNotReadOnly(unittest.TestCase):
    def test_refused_as_reader(self):
        self.assertIn("hermes", routeplatform.NO_READ_ONLY)
        self.assertEqual(routeplatform.reader_refusal("hermes"), routeplatform.NO_READ_ONLY_WORD)

    def test_route_has_no_read_only_argv(self):
        self.assertEqual(routetable.ROUTES["hermes"].readonly_flags, ())

    def test_panel_records_the_reason(self):
        with open(os.path.join(ROOT, "docs", "panel.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("G-0467", text)
        self.assertIn("NOT proven", text)


if __name__ == "__main__":
    unittest.main()
