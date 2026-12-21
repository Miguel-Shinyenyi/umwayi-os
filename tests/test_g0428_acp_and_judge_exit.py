"""G-0428 (owner, 2026-12-21, probe round 9): `opencode acp` ends the moment its stdin ends, before it answers `session/new`, so the ACP
probe held stdin open (read on the Mac: with the lines and an end of input no id came; with the pipe open the id came in 1.2 s, and
`session/load` of that id answered a result). A failed ACP run now names which of its three lines it printed; the judge probe asks
a silent judge once more, as the vote does."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

from deploy import acpprobe, judgeprobe
from umwayi import verdictwhy

INIT = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"agentCapabilities": {"loadSession": True}}})
NEW = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "ses_abc123"}})

FAKE = '''#!/bin/sh
exec "%s" -c '
import sys, json, time
for line in sys.stdin:
    m = json.loads(line)
    if m["id"] == 1:
        print(json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"agentCapabilities": {"loadSession": True}}}), flush=True)
    else:
        time.sleep(0.4)
        print(json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "ses_abc123"}}), flush=True)
' 
''' % sys.executable


class HoldTests(unittest.TestCase):
    def test_the_command_holds_stdin_open_then_runs_the_program(self):
        argv = acpprobe.hold_argv("/x/opencode")
        self.assertEqual(argv[:2], ["sh", "-c"])
        self.assertIn("sleep %d" % acpprobe.HOLD_S, argv[2])
        self.assertIn('"$0" acp', argv[2])
        self.assertEqual(argv[3], "/x/opencode")

    def test_a_program_that_ends_with_its_stdin_still_answers_session_new(self):
        old = acpprobe.HOLD_S
        acpprobe.HOLD_S = 2
        self.addCleanup(setattr, acpprobe, "HOLD_S", old)
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "fake")
            with open(prog, "w") as fh:
                fh.write(FAKE)
            os.chmod(prog, os.stat(prog).st_mode | stat.S_IXUSR)
            done = subprocess.run(acpprobe.hold_argv(prog), input=acpprobe.requests_text("session/new", tmp),
                                  capture_output=True, text=True, timeout=30)
        sid, advertised, word = acpprobe.created(done.stdout)
        self.assertEqual((sid, advertised, word), ("ses_abc123", True, ""))


class WordTests(unittest.TestCase):
    def test_a_program_that_ended_after_initialize_is_closed_early(self):
        self.assertEqual(acpprobe.created(INIT + "\n")[2], "closed_early")
        self.assertEqual(acpprobe.loaded(INIT + "\n"), "closed_early")

    def test_the_other_words(self):
        self.assertEqual(acpprobe.created("")[2], "no_answer")
        err = json.dumps({"jsonrpc": "2.0", "id": 2, "error": {"code": -1}})
        self.assertEqual(acpprobe.created(INIT + "\n" + err + "\n")[2], "refused")
        noid = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {}})
        self.assertEqual(acpprobe.created(INIT + "\n" + noid + "\n")[2], "no_id")

    def test_step_runs_the_held_command_and_prints_the_word(self):
        seen, lines = [], []

        def run(argv, text):
            seen.append(argv)
            return True, INIT + "\n"
        got = acpprobe.step(lines.append, "/x/opencode", run, "/tmp")
        self.assertEqual(seen[0], acpprobe.hold_argv("/x/opencode"))
        self.assertEqual(lines, ["ACP probe: opencode create failed (closed_early)"])
        self.assertEqual(got["result"], "failed")


class ExitClassTests(unittest.TestCase):
    def test_the_three_acp_lines_have_their_words(self):
        self.assertEqual(verdictwhy.exit_class("The agent closed the connection. The chat ended (exit 2); no prompt is sent again."), "acp_closed")
        self.assertEqual(verdictwhy.exit_class("The connection to the agent was lost. The chat ended (exit 2)."), "acp_closed")
        self.assertEqual(verdictwhy.exit_class("The agent gave no usable session id. The chat ended (exit 2)."), "acp_session")
        self.assertEqual(verdictwhy.exit_class("The agent answered session/new with an error. The chat ended (exit 2)."), "acp_session")
        self.assertEqual(verdictwhy.exit_class("The agent answered the prompt with an error. The run ended (exit 2)."), "acp_prompt")

    def test_the_words_are_listed_and_may_be_asked_again(self):
        for word in ("acp_closed", "acp_session", "acp_prompt"):
            self.assertIn(word, verdictwhy.EXIT_CLASSES)
            self.assertNotIn(word, verdictwhy.NO_RETRY)


class JudgeProbeRetryTests(unittest.TestCase):
    def run_step(self, replies):
        lines, asked = [], []

        def ask(cli, argv):
            asked.append(argv)
            return True, "", replies[min(len(asked), len(replies)) - 1]
        counts = judgeprobe.step(lines.append, ("muse",), lambda c: "/x/" + c, lambda c, f, p: [f, p], ask, lambda: 0, 100, "PROMPT")
        return counts, lines, asked

    def test_a_silent_judge_is_asked_once_more_with_the_verdict_line_shape(self):
        from umwayi import panel
        nonce = judgeprobe.NONCE
        line = 'UMWAYI-VERDICT %s {"verdict": "accept", "codes": ["ok"], "line": "fine"}' % nonce
        self.assertIsNotNone(panel.parse_verdict(line, nonce))
        counts, lines, asked = self.run_step(["nothing useful", line])
        self.assertEqual(counts["turns"], 2)
        self.assertTrue(any("asking once more" in ln for ln in lines))
        self.assertIn(verdictwhy.reminder(nonce), asked[1][1])

    def test_a_judge_that_stays_silent_is_asked_only_once_more(self):
        counts, lines, asked = self.run_step(["nothing", "nothing again"])
        self.assertEqual(counts["turns"], 2)
        self.assertEqual(counts["silent"], 1)
        self.assertEqual(len(asked), 2)


if __name__ == "__main__":
    unittest.main()
