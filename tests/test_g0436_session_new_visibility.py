"""G-0436 (e2e five): the replica tests of the slice launch all passed, so a failing session/new must explain itself. A failed answer of the agent now
adds to the run's private lines (the owner's why file): two lines of more facts (folder form, process folder, opencode processes alive, ages, free
space, the opencode database) and two lines with the agent's own error message and data, scrubbed and cut. No email, token or deep path reaches them."""
import os
import tempfile
import types
import unittest

from umwayi import acp, goalrun, sessionfacts

ANSWER = "The agent answered session/new with an error (code -32603, class internal). The run ended (exit 2)."
ERROR = {"code": -32603, "message": "Internal error",
         "data": {"detail": "ENOENT: no such file /home/umwayi-self/root-worktrees/g-m0011-t-02/sub/file.txt owner a.person@example.test "
                            "token sk-abcdefghijklmnop1234567890 and ghp_abcdefghijklmnopqrstuvwxyz0123456789"}}


class WordsTests(unittest.TestCase):
    def test_a_failed_answer_gets_two_fact_lines_and_two_word_lines(self):
        out = sessionfacts.with_words([ANSWER], ERROR, "/tmp", {"HOME": "/tmp", "USER": "someone"})
        self.assertEqual(out[0], ANSWER)
        self.assertEqual(len(out), 5)
        self.assertTrue(out[1].startswith("More facts: folder: full path yes"))
        self.assertTrue(out[2].startswith("More facts: free space folder"))
        self.assertEqual(out[3], "Agent message: Internal error")
        self.assertTrue(out[4].startswith("Agent data: "))

    def test_no_email_token_or_deep_path_reaches_the_lines(self):
        text = "\n".join(sessionfacts.with_words([ANSWER], ERROR, "/tmp", {"HOME": "/home/umwayi-self", "USER": "umwayi-self"}))
        for leak in ("a.person", "example.test", "sk-abcdef", "ghp_", "/home/umwayi-self", "root-worktrees/g-m0011-t-02/sub"):
            self.assertNotIn(leak, text)
        self.assertIn(".../sub/file.txt", text)  # a path keeps its last two parts

    def test_every_line_fits_a_why_line(self):
        long = {"message": "x" * 5000, "data": ["y" * 5000, "\x1b[31m red \x00"]}
        for line in sessionfacts.with_words([ANSWER], long, "/tmp", {"HOME": "/tmp"}):
            self.assertTrue(line.isprintable())
            self.assertLessEqual(len(line), goalrun.TAIL_LINE_CHARS)

    def test_other_lines_and_bad_input_are_left_alone(self):
        for lines in (["The agent closed the connection. The run ended (exit 2)."], ["a plain line"], []):
            self.assertEqual(sessionfacts.with_words(lines, ERROR, "/tmp", {}), lines)
        for bad in (None, 7, "text", [], {"message": 5, "data": object()}):
            out = sessionfacts.with_words([ANSWER], bad, None, {"HOME": 5})
            self.assertEqual(out[0], ANSWER)
            self.assertEqual(len(out), 5)
        self.assertEqual(sessionfacts.with_words([7, None], ERROR), [7, None])

    def test_the_other_error_lines_of_acp_count_too(self):
        for line in ("The agent answered initialize with an error (code 1, class other). The chat ended (exit 2).",
                     "The agent answered the prompt with an error (code 1, class other). The run ended (exit 2)."):
            self.assertEqual(len(sessionfacts.with_words([line], ERROR, "/tmp", {})), 5)


class MoreFactsTests(unittest.TestCase):
    def test_a_real_folder_and_a_link(self):
        with tempfile.TemporaryDirectory() as home:
            home = os.path.realpath(home)
            work = os.path.join(home, "a", "b")
            os.makedirs(work)
            link = os.path.join(home, "l")
            os.symlink(work, link)
            plain = sessionfacts.more_facts(work, {"HOME": home})
            linked = sessionfacts.more_facts(link, {"HOME": home})
        self.assertIn("full path yes, real path yes, link no, ", plain[0])
        self.assertIn(f"{len([x for x in work.split('/') if x])} parts, in the home yes", plain[0])
        self.assertIn("real path no, link yes", linked[0])

    def test_a_missing_or_relative_folder_is_total(self):
        for bad in (None, 5, "relative/x", "/no/such/folder/umwayi", "a\x00b"):
            lines = sessionfacts.more_facts(bad, {"HOME": "/no/home"})
            self.assertEqual(len(lines), 2)
            self.assertNotIn("/no/", "".join(lines))

    def test_the_database_file_of_opencode(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertIn("database file no, writable no", sessionfacts.more_facts("/tmp", {"HOME": home})[1])
            folder = os.path.join(home, ".local", "share", "opencode")
            os.makedirs(folder)
            open(os.path.join(folder, "opencode.db"), "w").close()
            self.assertIn("database file yes, writable yes", sessionfacts.more_facts("/tmp", {"HOME": home})[1])

    def test_processes_and_ages_are_read_from_a_fake_proc(self):
        tick = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        with tempfile.TemporaryDirectory() as proc:
            def make(pid, comm, cmdline, ppid, age):
                folder = os.path.join(proc, str(pid))
                os.makedirs(folder)
                open(os.path.join(folder, "comm"), "w").write(comm + "\n")
                open(os.path.join(folder, "cmdline"), "wb").write(cmdline.replace(" ", "\0").encode() + b"\0")
                fields = ["S", str(ppid)] + ["0"] * 17 + [str(int((1000 - age) * tick))]
                open(os.path.join(folder, "stat"), "w").write(f"{pid} ({comm}) " + " ".join(fields) + "\n")
            open(os.path.join(proc, "uptime"), "w").write("1000.00 0.00\n")
            make(os.getpid(), "python3", "python3 -m umwayi", 4001, 5)
            make(4001, "python3", "python3 -m umwayi goal", 4002, 400)
            make(4002, "python3", "python3 -m deploy.driver", 1, 900)
            make(4100, "opencode", "opencode acp", 4001, 3)
            make(4101, "node", "node /usr/lib/opencode/cli.js", 4001, 3)
            make(4102, "node", "node other.js", 4001, 3)
            old, sessionfacts._PROC = sessionfacts._PROC, proc
            try:
                first = sessionfacts.more_facts("/tmp", {"HOME": "/tmp"})[0]
            finally:
                sessionfacts._PROC = old
        self.assertIn("opencode processes 2", first)
        self.assertIn("age 5 s, oldest parent 900 s (2 up)", first)

    def test_no_proc_gives_unknown_words(self):
        old, sessionfacts._PROC = sessionfacts._PROC, "/no/such/proc"
        try:
            first = sessionfacts.more_facts("/tmp", {"HOME": "/tmp"})[0]
        finally:
            sessionfacts._PROC = old
        self.assertIn("opencode processes unknown", first)
        self.assertIn("ages unknown", first)


class WiringTests(unittest.TestCase):
    def test_check_error_keeps_the_error_object_and_prints_nothing_of_it(self):
        fake = types.SimpleNamespace(sign_in=None, last_error=None, _is_auth_error=acp.Chat._is_auth_error)
        with self.assertRaises(acp._Failed) as caught:
            acp.Chat._check_error(fake, {"error": {"code": -32603, "message": "Internal error"}}, "session/new")
        self.assertEqual(fake.last_error, {"code": -32603, "message": "Internal error"})
        self.assertEqual(caught.exception.lines, ["The agent answered session/new with an error (code -32603, class internal). The chat ended (exit 2)."])

    def test_a_chat_starts_with_no_error(self):
        chat = acp.Chat(None, None, 0, "/tmp", None, None, None, "x")
        self.assertIsNone(chat.last_error)

    def test_agents_wraps_both_failed_paths(self):
        src = open(os.path.join(os.path.dirname(acp.__file__), "agents.py"), encoding="utf-8").read()
        self.assertEqual(src.count("sessionfacts.with_words(sessionfacts.with_facts(outcome[2], a.workdir)"), 2)


if __name__ == "__main__":
    unittest.main()
