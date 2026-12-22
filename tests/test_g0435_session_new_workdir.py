"""G-0435 (e2e five): `opencode acp` answered session/new with `-32603 internal` in every slice run, though the same agent works from the
project shell. opencode 2.3.0 gives exactly that answer for a folder that is missing or cannot be read. The failed session/new now adds one
line of yes or no facts about the folder and about the state folders, and never a path."""
import os
import tempfile
import types
import unittest

from umwayi import acp, sessionfacts, verdictwhy


def err(code, message):
    return {"error": {"code": code, "message": message}}


class FactsTests(unittest.TestCase):
    def test_a_good_folder_and_a_good_home(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as work:
            os.makedirs(os.path.join(home, ".local", "share", "opencode"))
            line = sessionfacts.facts(work, {"HOME": home})
        self.assertIn("the folder exists yes, can be read yes, belongs to the user of this run yes", line)
        self.assertIn("the home can be written yes", line)
        self.assertIn("1 of 3 state folders exist, can be written yes", line)

    def test_a_missing_folder_says_no_and_names_no_path(self):
        with tempfile.TemporaryDirectory() as home:
            line = sessionfacts.facts("/no/such/folder/for/umwayi", {"HOME": home})
        self.assertIn("the folder exists no, can be read no, belongs to the user of this run no", line)
        self.assertNotIn("/no/such", line)
        self.assertNotIn(home, line)

    def test_total_for_bad_input(self):
        for bad in (None, 5, "relative/path", "a\x00b"):
            line = sessionfacts.facts(bad, {"HOME": 7})
            self.assertTrue(line.startswith("Facts of the run: the folder exists no"))
        self.assertIn("the home can be written no", sessionfacts.facts("/", {}))

    def test_xdg_names_move_the_state_folders(self):
        with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(data, "opencode"))
            line = sessionfacts.facts(home, {"HOME": home, "XDG_DATA_HOME": data})
        self.assertIn("1 of 3 state folders exist", line)

    def test_a_state_folder_that_cannot_be_written_says_no(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root can write everywhere")
        with tempfile.TemporaryDirectory() as home:
            folder = os.path.join(home, ".config", "opencode")
            os.makedirs(folder)
            os.chmod(folder, 0o500)
            try:
                line = sessionfacts.facts(home, {"HOME": home})
            finally:
                os.chmod(folder, 0o700)
        self.assertIn("1 of 3 state folders exist, can be written no", line)


class LineTests(unittest.TestCase):
    def lines(self, method="session/new"):
        fake = types.SimpleNamespace(sign_in=None, _is_auth_error=acp.Chat._is_auth_error)
        with self.assertRaises(acp._Failed) as caught:
            acp.Chat._check_error(fake, err(-32603, "Internal error"), method)
        return caught.exception.lines

    def test_the_acp_line_stays_as_pinned_and_the_run_adds_the_facts_line(self):
        lines = self.lines()
        self.assertEqual(lines, ["The agent answered session/new with an error (code -32603, class internal). The chat ended (exit 2)."])
        out = sessionfacts.with_facts(lines, "/no/such/folder/for/umwayi", {"HOME": "/no/home"})
        self.assertEqual(out[0], lines[0])
        self.assertTrue(out[1].startswith("Facts of the run:"))
        self.assertEqual(len(out), 2)
        self.assertEqual(verdictwhy.exit_class("\n".join(out)), "acp_session")

    def test_another_line_gets_no_facts(self):
        for lines in (self.lines("session/load"), ["The agent closed the connection. The chat ended (exit 2); no prompt is sent again."], []):
            self.assertEqual(sessionfacts.with_facts(lines, "/", {}), lines)

    def test_bad_input_is_total(self):
        self.assertEqual(sessionfacts.with_facts([7, None], "/", {}), [7, None])
        self.assertEqual(len(sessionfacts.with_facts([sessionfacts.MARK], None, {})), 2)

    def test_agents_adds_the_facts_to_both_failed_paths(self):
        src = open(os.path.join(os.path.dirname(acp.__file__), "agents.py"), encoding="utf-8").read()
        self.assertEqual(src.count("sessionfacts.with_facts(outcome[2], a.workdir)"), 2)


if __name__ == "__main__":
    unittest.main()
