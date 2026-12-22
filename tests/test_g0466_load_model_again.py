"""G-0466 (b): a session loaded with `session/load` may drop the chosen model (opencode issue 70825), so umwayi sends the model
choice again. A fake ACP server on pipes records the calls."""
import io
import subprocess
import sys
import unittest

from umwayi import acp

AGENT = r'''
import json, sys
mode = sys.argv[1]
model = "opencode/big-pickle"
def send(o): print(json.dumps(o), flush=True)
for raw in sys.stdin:
    m = json.loads(raw)
    i, meth, p = m.get("id"), m.get("method"), m.get("params") or {}
    if meth == "initialize":
        send({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}}})
    elif meth == "session/load":
        res = {"configOptions": [{"id": "model", "currentValue": "opencode/default"}]}
        if mode == "kept":
            res = {"configOptions": [{"id": "model", "currentValue": model}]}
        if mode == "models_only":
            res = {"models": {"currentModelId": "opencode/default"}}
        send({"jsonrpc": "2.0", "id": i, "result": res})
    elif meth in ("session/set_config_option", "session/set_model"):
        ok = mode != "refuse"
        with open(sys.argv[2], "a") as f:
            f.write(meth + " " + json.dumps(p, sort_keys=True) + "\n")
        if ok:
            send({"jsonrpc": "2.0", "id": i, "result": {"configOptions": [{"id": "model", "currentValue": model}]}})
        else:
            send({"jsonrpc": "2.0", "id": i, "error": {"code": -32602, "message": "no"}})
    elif meth == "session/prompt":
        send({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}})
        break
'''


def go(mode, tmp):
    log = tmp + "/calls.txt"
    open(log, "w").close()
    proc = subprocess.Popen([sys.executable, "-c", AGENT, mode, log], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0)
    run = acp.Run(proc, out=io.StringIO(), workdir="/tmp", permission=lambda t: acp.REJECT, tick=lambda: None,
                  client_version="t", prompt="hi", load_id="ses_old12345", expect_model="opencode/big-pickle")
    result = run.run()
    try:
        proc.stdin.close()
    except OSError:
        pass
    proc.wait(timeout=10)
    with open(log) as f:
        return run, result, f.read().splitlines()


class LoadModelAgain(unittest.TestCase):
    def setUp(self):
        import tempfile
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = t.name

    def test_a_dropped_model_is_chosen_again_with_the_config_option(self):
        run, result, calls = go("dropped", self.tmp)
        self.assertEqual(result[0], "done")
        self.assertTrue(run.loaded)
        self.assertEqual(calls, ['session/set_config_option {"configId": "model", "sessionId": "ses_old12345", "value": "opencode/big-pickle"}'])

    def test_a_model_that_survived_the_load_is_not_sent_again(self):
        run, result, calls = go("kept", self.tmp)
        self.assertEqual(result[0], "done")
        self.assertEqual(calls, [])

    def test_a_models_only_answer_uses_set_model(self):
        run, result, calls = go("models_only", self.tmp)
        self.assertEqual(result[0], "done")
        self.assertEqual(calls, ['session/set_model {"modelId": "opencode/big-pickle", "sessionId": "ses_old12345"}'])

    def test_a_refused_choice_ends_the_chat_as_a_wrong_model(self):
        run, result, calls = go("refuse", self.tmp)
        self.assertEqual(result[0], "failed")
        self.assertEqual(result[1], acp.MODEL_MISMATCH)


if __name__ == "__main__":
    unittest.main()
