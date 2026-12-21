"""G-0423: `session/load` for OpenCode over ACP and the ACP probe. A fake agent speaks the protocol on pipes."""
import io
import json
import os
import sys
import threading
import unittest

from deploy import acpprobe
from umwayi import acp, switches

AGENT = r'''
import json, sys
mode = sys.argv[1]
for raw in sys.stdin:
    m = json.loads(raw)
    i, meth = m.get("id"), m.get("method")
    if meth == "initialize":
        caps = {"loadSession": True} if mode != "nocap" else {}
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": 1, "agentCapabilities": caps}}), flush=True)
    elif meth == "session/new":
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"sessionId": "ses_new1"}}), flush=True)
    elif meth == "session/load":
        print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "ses_old", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "OLD TURN"}}}}), flush=True)
        if mode == "loaderr":
            print(json.dumps({"jsonrpc": "2.0", "id": i, "error": {"code": -32002, "message": "no such session"}}), flush=True)
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {}}), flush=True)
    elif meth == "session/prompt":
        print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "ses_old", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "NEW ANSWER"}}}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}}), flush=True)
        break
'''


def run_with(mode, load_id):
    import subprocess
    proc = subprocess.Popen([sys.executable, "-c", AGENT, mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0)
    out = io.StringIO()
    run = acp.Run(proc, out=out, workdir="/tmp", permission=lambda t: acp.REJECT, tick=lambda: None,
                  client_version="t", prompt="hi", load_id=load_id)
    result = run.run()
    try:
        proc.stdin.close()
    except OSError:
        pass
    proc.wait(timeout=10)
    return run, result, out.getvalue()


class LoadTests(unittest.TestCase):
    def test_load_used_and_replay_hidden(self):
        run, result, text = run_with("ok", "ses_old")
        self.assertEqual(result[0], "done")
        self.assertTrue(run.loaded)
        self.assertEqual(run.sid, "ses_old")
        self.assertIsNone(run.load_note)
        self.assertNotIn("OLD TURN", text)
        self.assertIn("NEW ANSWER", text)

    def test_load_error_makes_a_new_session(self):
        run, result, text = run_with("loaderr", "ses_old")
        self.assertEqual(result[0], "done")
        self.assertFalse(run.loaded)
        self.assertEqual(run.sid, "ses_new1")
        self.assertEqual(run.load_note, "Session: opencode load failed (refused), a new session was made")

    def test_not_advertised_makes_a_new_session(self):
        run, result, _ = run_with("nocap", "ses_old")
        self.assertEqual(result[0], "done")
        self.assertEqual(run.sid, "ses_new1")
        self.assertIn("not_advertised", run.load_note)

    def test_no_saved_id_is_a_plain_new_session(self):
        run, result, _ = run_with("ok", None)
        self.assertEqual(run.sid, "ses_new1")
        self.assertIsNone(run.load_note)
        self.assertFalse(run.loaded)

    def test_unusable_saved_id_is_dropped(self):
        run, _, _ = run_with("ok", "bad id with spaces")
        self.assertIsNone(run.load_id)
        self.assertEqual(run.sid, "ses_new1")


def fake_run(mode):
    calls = []

    def run(argv, text):
        calls.append(text)
        lines = [json.loads(x) for x in text.splitlines()]
        second = lines[1]["method"]
        out = [{"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 1,
                                                       "agentCapabilities": {} if mode == "nocap" else {"loadSession": True}}}]
        if second == "session/new":
            out.append({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "ses_x1"}} if mode != "newfail"
                       else {"jsonrpc": "2.0", "id": 2, "error": {"code": 1, "message": "x"}})
        else:
            out.append({"jsonrpc": "2.0", "id": 2, "error": {"code": 1, "message": "x"}} if mode == "loadfail"
                       else {"jsonrpc": "2.0", "id": 2, "result": {}})
        return True, "\n".join(json.dumps(o) for o in out) + "\n"
    return run, calls


class ProbeTests(unittest.TestCase):
    def go(self, mode, found="/bin/opencode"):
        lines = []
        run, calls = fake_run(mode)
        counts = acpprobe.step(lines.append, found, run, "/tmp/p")
        return counts, lines, calls

    def test_works(self):
        counts, lines, calls = self.go("ok")
        self.assertEqual(lines, [acpprobe.LINE_CREATED, acpprobe.LINE_LOADED])
        self.assertEqual((counts["requests"], counts["result"]), (2, "works"))
        self.assertIn('"sessionId": "ses_x1"', calls[1])

    def test_load_failed(self):
        counts, lines, _ = self.go("loadfail")
        self.assertEqual(lines[-1], "ACP probe: opencode load failed (refused)")
        self.assertEqual(counts["result"], "failed")

    def test_not_advertised_asks_once(self):
        counts, lines, calls = self.go("nocap")
        self.assertEqual(lines[-1], acpprobe.LINE_NOT_ADVERTISED)
        self.assertEqual((counts["requests"], len(calls)), (1, 1))

    def test_create_failed(self):
        counts, lines, _ = self.go("newfail")
        self.assertEqual(lines, ["ACP probe: opencode create failed (refused)"])

    def test_not_installed(self):
        counts, lines, calls = self.go("ok", found=None)
        self.assertEqual(lines, ["ACP probe: opencode skipped (not_installed)"])
        self.assertEqual(calls, [])

    def test_timeout_word(self):
        lines = []
        counts = acpprobe.step(lines.append, "/x", lambda a, t: (False, "timed_out"), "/tmp")
        self.assertEqual(lines, ["ACP probe: opencode create failed (timed_out)"])

    def test_no_id_or_path_in_lines(self):
        _, lines, _ = self.go("ok")
        for line in lines:
            self.assertNotIn("ses_x1", line)
            self.assertNotIn("/tmp", line)

    def test_switch_only_in_an_only_run(self):
        self.assertTrue(switches.acp_is_on({}, True))
        self.assertFalse(switches.acp_is_on({}, False))
        self.assertFalse(switches.acp_is_on({switches.ACP_ENV: "0"}, True))


if __name__ == "__main__":
    unittest.main()
