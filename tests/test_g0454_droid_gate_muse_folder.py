"""G-0454: Droid's used up free pool is a usage limit; a loaded OpenCode session that does not confirm the gate falls back to a new
session in the same run; a Muse session is resumed only in the folder it was made in."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import acp, helpersession, routeplatform

UUID = "11111111-2222-3333-4444-555555555555"
DROID_402 = ('402 {"detail":"You\'re out of free usage.\\nConnect ChatGPT or add your own API key to keep going.","status":402,'
             '"title":"Payment Required","code":"free_droid_core_unavailable"}')


class DroidTests(unittest.TestCase):
    def test_the_real_message_is_a_usage_limit(self):
        self.assertTrue(routeplatform.limit_hit("droid", DROID_402))
        self.assertTrue(routeplatform.limit_hit("droid", "You're out of free usage."))
        self.assertTrue(routeplatform.limit_hit("droid", '{"status":402,"code":"x"} Payment'))

    def test_a_bare_402_alone_is_not(self):
        self.assertFalse(routeplatform.limit_hit("droid", "wrote file part-402.txt"))
        self.assertFalse(routeplatform.limit_hit("droid", "line 402: ok"))

    def test_other_helpers_keep_their_words(self):
        self.assertFalse(routeplatform.limit_hit("codex", "Payment Required"))


AGENT = r'''
import json, sys
flag, gate_on_load = sys.argv[1], sys.argv[2] == "1"
for raw in sys.stdin:
    m = json.loads(raw)
    i, meth = m.get("id"), m.get("method")
    if meth == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}}}), flush=True)
    elif meth == "session/new":
        open(flag, "w").write("x")
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"sessionId": "ses_new1"}}), flush=True)
    elif meth == "session/load":
        if gate_on_load:
            open(flag, "w").write("x")
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {}}), flush=True)
    elif meth == "session/prompt":
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}}), flush=True)
        break
'''


class LoadGateTests(unittest.TestCase):
    def go(self, gate_on_load):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        flag = os.path.join(tmp.name, "gate")
        proc = subprocess.Popen([sys.executable, "-c", AGENT, flag, "1" if gate_on_load else "0"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        run = acp.Run(proc, out=io.StringIO(), workdir="/tmp", permission=lambda t: acp.REJECT, tick=lambda: None,
                      client_version="t", prompt="hi", load_id="ses_old", gate_ready=lambda: os.path.exists(flag))
        with mock.patch.object(acp, "LOAD_GATE_WAIT", 0.5):
            result = run.run()
        proc.stdin.close()
        proc.wait(timeout=10)
        return run, result

    def test_a_loaded_session_that_confirms_the_gate_is_kept(self):
        run, result = self.go(True)
        self.assertEqual(result[0], "done")
        self.assertTrue(run.loaded)
        self.assertEqual(run.sid, "ses_old")

    def test_a_loaded_session_that_stays_silent_gives_a_new_session_in_the_same_run(self):
        run, result = self.go(False)
        self.assertEqual(result[0], "done")
        self.assertFalse(run.loaded)
        self.assertEqual(run.sid, "ses_new1")
        self.assertEqual(run.load_note, "Session: opencode load failed (gate_not_confirmed), a new session was made")


class MuseFolderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def use(self):
        return helpersession.use(self.root, "m", "muse", wait_s=0, environ={})

    def test_the_same_folder_resumes(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, cwd="agent", folder="/w/agentwork")
        with self.use() as second:
            self.assertFalse(second.made_elsewhere("/w/agentwork", "/w/agentwork"))
            self.assertEqual(second.flags, ["--session-id", UUID])

    def test_another_folder_makes_a_session_of_its_own_and_leaves_the_record(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, cwd="agent", folder="/w/agentwork")
        with self.use() as second:
            self.assertTrue(second.made_elsewhere("/w/wt/g-1", "/w/agentwork"))
            second.create_here(foreign=True)
            self.assertEqual(second.flags, [])
            self.assertFalse(second.note_start(cli_id="aaaaaaaa-2222-3333-4444-555555555555", cwd="agent", folder="/w/wt/g-1"))
        with self.use() as third:  # the agent's own folder still resumes its own session
            self.assertFalse(third.made_elsewhere("/w/agentwork", "/w/agentwork"))
            self.assertEqual(third.flags, ["--session-id", UUID])

    def test_an_old_record_with_no_folder_is_the_agents_own_folder(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, cwd="agent")
        with self.use() as second:
            self.assertTrue(second.made_elsewhere("/w/wt/g-1", "/w/agentwork"))
            self.assertFalse(second.made_elsewhere("/w/agentwork", "/w/agentwork"))

    def test_the_record_holds_a_hash_and_no_path(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, cwd="agent", folder="/w/agentwork")
            text = (self.root / ".umwayi" / "sessions" / "m.json").read_text() if (self.root / ".umwayi" / "sessions" / "m.json").exists() else str(first.record)
        self.assertNotIn("/w/agentwork", text)


if __name__ == "__main__":
    unittest.main()
