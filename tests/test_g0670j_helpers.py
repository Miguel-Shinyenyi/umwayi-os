"""G-0670j: copilot sessions per folder (Q-1344), the PWD fact line (Q-1345), the session store pass cap (Q-1352)."""
import tempfile
import unittest
from pathlib import Path

from deploy import sessionstore
from umwayi import agents, helpersession


class CopilotFolder(unittest.TestCase):
    def test_copilot_is_a_folder_platform(self):
        self.assertIn("copilot", helpersession.FOLDER_PLATFORMS)


class PwdFact(unittest.TestCase):
    def test_line_names_both(self):
        env = {"PWD": "/w/wt/g-1"}
        line = agents.pwd_fact_line("u-copilot", "/w/agentwork", env, "/w/wt/g-1")
        self.assertIn("/w/agentwork", line)
        self.assertIn("/w/wt/g-1", line)

    def test_no_line_when_nothing_changed(self):
        self.assertIsNone(agents.pwd_fact_line("a", "/x", {"PWD": "/x"}, "/x"))
        self.assertIsNone(agents.pwd_fact_line("a", None, {}, "/x"))


class PassCap(unittest.TestCase):
    def test_second_big_unit_waits_then_goes_next_pass(self):
        with tempfile.TemporaryDirectory() as t:
            home, store = Path(t) / "home", Path(t) / "store"
            old = sessionstore.PASS_CAP
            sessionstore.PASS_CAP = 1000
            try:
                lines, seen = [], {}
                for p in sessionstore.snapshot.SESSION_PATHS[:2]:
                    f = home / p
                    f.mkdir(parents=True, exist_ok=True)
                    (f / "data").write_bytes(b"z" * 800)
                first = sessionstore.save_changed(store, home, seen, out=lines.append)
                self.assertEqual(first, 1)
                self.assertTrue(any("pass cap" in x for x in lines))
                lines.clear()
                second = sessionstore.save_changed(store, home, seen, out=lines.append)
                self.assertEqual(second, 1)  # exactly the unit that waited
                self.assertFalse(any("pass cap" in x for x in lines))
                lines.clear()
                self.assertEqual(sessionstore.save_changed(store, home, seen, out=lines.append), 0)  # both units are now kept
            finally:
                sessionstore.PASS_CAP = old


if __name__ == "__main__":
    unittest.main()
