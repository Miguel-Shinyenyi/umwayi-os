"""G-0508 (Q-1226): the loop says why it could not read the CI runs, and every counted automatic answer has a log line."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, snapshot
from umwayi import goalci, goalpr

GH, REPO, SHA = "/usr/bin/gh", "o/r", "a" * 40


def rows(**over):
    r = {"databaseId": 7, "headSha": SHA, "status": "completed", "conclusion": "success", "attempt": 1, "workflowName": "tests"}
    r.update(over)
    return [r]


class ReadRunsWhy(unittest.TestCase):
    def read(self, code, out, why=""):
        def fake(argv):
            goalpr.LAST_WHY = why
            return code, out
        with mock.patch.object(goalpr, "_gh", fake):
            return goalci.read_runs_why(GH, REPO, SHA)

    def test_read(self):
        runs, word = self.read(0, json.dumps(rows()).encode())
        self.assertEqual((len(runs), word), (1, ""))

    def test_words(self):
        self.assertEqual(self.read(1, b"", "permission")[1], "permission")
        self.assertEqual(self.read(1, b"")[1], "gh_error")
        self.assertEqual(self.read(0, b"nope")[1], "not_json")
        self.assertEqual(self.read(0, b"{}")[1], "not_list")
        self.assertEqual(self.read(0, json.dumps(rows(attempt=0)).encode())[1], "bad_row")
        self.assertEqual(goalci.read_runs_why("gh", REPO, SHA)[1], "bad_call")

    def test_why_word_reads_the_stderr(self):
        for text, word in ((b"HTTP 403: Resource not accessible by personal access token", "permission"),
                           (b"HTTP 401: Bad credentials", "auth"), (b"API rate limit exceeded", "rate_limit"),
                           (b"Unknown JSON field: \"attempt\"", "field"), (b"boom", "gh_error")):
            self.assertEqual(goalpr.why_word(text), word)

    def test_the_two_callers_share_one_reason_table(self):
        """G-0529: goalpr and goalci take their words from umwayi/ghwhy.py, not from copies."""
        from umwayi import ghwhy
        self.assertIs(goalpr.ghwhy, ghwhy)
        self.assertIs(goalci.ghwhy, ghwhy)
        self.assertEqual(goalpr.why_word, ghwhy.why_word)
        for word in ("permission", "auth", "rate_limit", "not_found", "field", "network", "timeout", "no_gh", "gh_error",
                     "bad_call", "not_json", "not_list", "bad_row", "unknown"):
            self.assertIn(word, ghwhy.ALL_WORDS)
        words = {self.read(1, b"", w)[1] for w in ghwhy.CALL_WORDS}
        words |= {self.read(0, b"nope")[1], self.read(0, b"{}")[1], self.read(0, json.dumps(rows(attempt=0)).encode())[1],
                  goalci.read_runs_why("gh", REPO, SHA)[1]}
        self.assertLessEqual(words, set(ghwhy.ALL_WORDS))

    def test_read_runs_keeps_the_word(self):
        with mock.patch.object(goalpr, "_gh", lambda argv: (1, b"")):
            self.assertIsNone(goalci.read_runs(GH, REPO, SHA))
        self.assertEqual(goalci.runs_word(), "gh_error")


class CountLine(unittest.TestCase):
    def test_every_count_prints_one_line(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(autocount.count_one(d, "2026-12-23", "answer", ref="goal G-1 task T-01", out=said.append))
            self.assertTrue(autocount.count_one(d, "2026-12-23", "queue", ref="row Q-9", out=said.append))
            self.assertEqual(autocount.read_count(d, "2026-12-23"), 2)
        # G-0686d (R1-24): the line says it is a rule answer and not a panel vote
        tail = " (a rule answer, not a panel vote)"
        # G-0689b (R1-24): a rule answer cites stored research or says no research is needed, with the rule id (no goal file here: the second form)
        self.assertEqual(said, ["Automatic answer counted: answer goal G-1 task T-01" + tail + " Rule: no research needed (rule panel_answer).",
                                "Automatic answer counted: queue row Q-9" + tail + " Rule: no research needed (rule panel_queue)."])

    def test_no_line_without_out_and_none_when_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(autocount.count_one(d, "2026-12-23", "recheck"))
            Path(d, ".umwayi", "auto-count-2026-12-24").parent.mkdir(exist_ok=True)
            Path(d, ".umwayi", "auto-count-2026-12-24").write_text("x\n")
            said = []
            self.assertFalse(autocount.count_one(d, "2026-12-24", "recheck", out=said.append))
            self.assertEqual(said, [])


class SnapshotKeepsTheCount(unittest.TestCase):
    def test_the_count_file_is_not_a_login_or_session_path(self):
        for name in ("./root/.umwayi/auto-count-2026-12-23", "root/.umwayi/boot-count-2026-12-23"):
            self.assertFalse(snapshot.is_login_path(name), name)
            self.assertFalse(snapshot.is_session_path(name), name)


if __name__ == "__main__":
    unittest.main()
