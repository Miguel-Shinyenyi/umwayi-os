"""G-0424 (the owner, 2026-12-21): kimi and amp are off for now (the free rule refuses both). G-0427 turned the constant into the
owner's switch: they are off by DEFAULT, and no probe, count or session turn starts them unless the owner switches them on."""
import unittest

from deploy import container


class DefaultOffTest(unittest.TestCase):
    def test_default_off_names(self):
        from umwayi import clienable
        self.assertEqual(clienable.DEFAULT_OFF, ("kimi", "amp", "bedrock", "bedrock-judges"))  # G-0548: the text route is paid, off until the owner enables it. G-0559 (owner order 2026-12-24): the two harness routes are on by default

    def test_tables_leave_them_out(self):
        env = {}
        self.assertNotIn("kimi", container.slice_routes(env))
        self.assertNotIn("amp", container.slice_routes(env))
        for table in (container.count_clis(env), container.session_clis(env)):
            self.assertNotIn("kimi", table)
            self.assertNotIn("amp", table)

    def test_the_others_stay(self):
        env = {}
        for cli in ("codex", "copilot", "droid", "vibe", "agy", "cursor", "grok", "hermes"):
            self.assertIn(cli, container.session_clis(env))
            self.assertIn(cli, container.count_clis(env))


if __name__ == "__main__":
    unittest.main()
