"""G-0445 (e2e seven, 2026-12-22): Droid ended a judge run with exit 2 and no text, and the log said `limit words: no, exit class other`.
Droid's own JSON says `"error_code":"usage_limit"` (underscore), which no limit pattern matched. A usage limit that is not named as one
cannot move a helper to its next model (the owner: a swap is triggered only by a usage limit), so it must be named."""
import unittest

from umwayi import routeplatform


class DroidUsageLimitTests(unittest.TestCase):
    def test_the_droid_json_error_is_a_limit(self):
        text = '{"type":"result","subtype":"failure","is_error":true,"error_code":"usage_limit","duration_ms":1634}'
        self.assertTrue(routeplatform.limit_hit("droid", text))

    def test_the_spaced_words_are_a_limit_too(self):
        self.assertTrue(routeplatform.limit_hit("droid", "You have reached your usage limit for today."))

    def test_a_normal_answer_is_not_a_limit(self):
        self.assertFalse(routeplatform.limit_hit("droid", '{"type":"result","subtype":"success","result":"ready"}'))

    def test_every_route_cli_names_the_underscore_form(self):
        for cli in ("droid", "vibe", "codex", "copilot", "hermes"):
            if routeplatform.routetable.get(cli) is not None:
                self.assertTrue(routeplatform.limit_hit(cli, '"error_code":"usage_limit"'), cli)


if __name__ == "__main__":
    unittest.main()
