"""G-0438 (e2e six): `opencode acp` answered session/new with `No models are available` (errorName CatalogNotReady) in a cold slice process,
because its model catalog loads in the background. The client waits and asks again, six times at most, and the slice warms the catalog
with `opencode models` once. A fake agent speaks the protocol on pipes; the waits are recorded, not slept."""
import io
import subprocess
import sys
import types
import unittest

from deploy import container
from umwayi import acp, verdictwhy

AGENT = r'''
import json, sys
mode = sys.argv[1]
bad = int(sys.argv[2])
seen = 0
for raw in sys.stdin:
    m = json.loads(raw)
    i, meth = m.get("id"), m.get("method")
    if meth == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": 1, "agentCapabilities": {}}}), flush=True)
    elif meth == "session/new":
        seen += 1
        if seen <= bad:
            if mode == "catalog":
                err = {"code": -32603, "message": "Internal error: No models are available", "data": {"errorName": "CatalogNotReady"}}
            else:
                err = {"code": -32603, "message": "Internal error", "data": {"errorName": "Other"}}
            print(json.dumps({"jsonrpc": "2.0", "id": i, "error": err}), flush=True)
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"sessionId": "ses_new1"}}), flush=True)
    elif meth == "session/prompt":
        print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "ses_new1", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "OK"}}}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}}), flush=True)
        break
'''


def run_with(mode, bad):
    proc = subprocess.Popen([sys.executable, "-c", AGENT, mode, str(bad)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0)
    out = io.StringIO()
    waits = []
    run = acp.Run(proc, out=out, workdir="/tmp", permission=lambda t: acp.REJECT, tick=lambda: None, client_version="t", prompt="hi")
    run.pause = waits.append
    result = run.run()
    run.shown = out.getvalue() + "\n" + "\n".join(run.catalog_notes)
    try:
        proc.stdin.close()
    except OSError:
        pass
    proc.wait(timeout=10)
    proc.stdout.close()
    return result, run.shown + "\n" + "\n".join(result[2]) if result[0] != "done" else run.shown, waits


class AnswerTests(unittest.TestCase):
    def test_the_two_signs_of_a_catalog_that_is_not_ready(self):
        self.assertTrue(acp.catalog_not_ready({"error": {"code": -32603, "message": "x", "data": {"errorName": "CatalogNotReady"}}}))
        self.assertTrue(acp.catalog_not_ready({"error": {"code": -32603, "message": "Internal error: No models are available"}}))
        self.assertFalse(acp.catalog_not_ready({"error": {"code": -32603, "message": "Internal error"}}))
        self.assertFalse(acp.catalog_not_ready({"result": {}}))
        self.assertFalse(acp.catalog_not_ready(None))
        self.assertFalse(acp.catalog_not_ready({"error": "text"}))

    def test_the_class_word_and_the_exit_class(self):
        tag = acp.error_tag({"error": {"code": -32603, "message": "Internal error: No models are available"}})
        self.assertEqual(tag, " (code -32603, class catalog_not_ready)")
        line = f"The agent answered session/new with an error{tag}. The chat ended (exit 2).\n{acp.CATALOG_GIVE_UP}"
        self.assertEqual(verdictwhy.exit_class(line), "catalog_not_ready")
        self.assertIn("catalog_not_ready", verdictwhy.EXIT_CLASSES)
        self.assertNotIn("catalog_not_ready", verdictwhy.NO_RETRY)

    def test_no_model_still_means_a_model_that_is_missing(self):
        text = "The agent answered session/new with an error (code 1, class model_not_found). The run ended (exit 2)."
        self.assertEqual(verdictwhy.exit_class(text), "no_model")


class RetryTests(unittest.TestCase):
    def test_two_not_ready_answers_then_a_session(self):
        result, text, waits = run_with("catalog", 2)
        self.assertEqual(result[0], "done")
        self.assertEqual(waits, [2, 4])
        self.assertIn("The agent said its model catalog is not ready (try 1 of 6), waiting 2 s.", text)
        self.assertIn("The agent said its model catalog is not ready (try 2 of 6), waiting 4 s.", text)
        self.assertNotIn("try 3 of 6", text)
        self.assertIn("OK", text)

    def test_a_first_answer_that_is_good_waits_for_nothing(self):
        result, text, waits = run_with("catalog", 0)
        self.assertEqual(result[0], "done")
        self.assertEqual(waits, [])
        self.assertNotIn("catalog is not ready", text)

    def test_six_waits_then_the_old_error_and_the_new_line(self):
        result, text, waits = run_with("catalog", 7)
        self.assertNotEqual(result[0], "done")
        self.assertEqual(waits, [2, 4, 6, 8, 10, 12])
        self.assertEqual(text.count("is not ready"), 6)
        self.assertIn("The agent answered session/new with an error (code -32603, class catalog_not_ready).", text)
        self.assertIn("The model catalog never became ready (6 tries).", text)
        self.assertEqual(verdictwhy.exit_class(text), "catalog_not_ready")

    def test_six_not_ready_answers_and_a_seventh_that_is_good_succeeds(self):
        result, text, waits = run_with("catalog", 6)
        self.assertEqual(result[0], "done")
        self.assertEqual(len(waits), 6)

    def test_another_error_is_not_asked_again(self):
        result, text, waits = run_with("other", 1)
        self.assertNotEqual(result[0], "done")
        self.assertEqual(waits, [])
        self.assertNotIn("catalog", text)
        self.assertIn("The agent answered session/new with an error (code -32603, class internal).", text)


class WarmUpTests(unittest.TestCase):
    PROJECT = types.SimpleNamespace(id="self", user="umwayi-self", home="/home/umwayi-self")

    def run_warm(self, runner, clock=None):
        lines = []
        calls = []

        def fake(argv, env, cwd, timeout):
            calls.append((argv, env, cwd, timeout))
            return runner()

        ticks = iter([0, 3]) if clock is None else clock
        code = container.warm_opencode_catalog(self.PROJECT, lines.append, which=lambda name: "/usr/bin/opencode", runner=fake,
                                               clock=lambda: next(ticks))
        return code, lines, calls

    def test_a_good_run_prints_the_count_and_no_name(self):
        code, lines, calls = self.run_warm(lambda: (0, 29))
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["project self: OpenCode catalog: 29 models listed (exit 0, 3 s)"])
        argv, env, cwd, timeout = calls[0]
        self.assertEqual(argv[-2:], ["/usr/bin/opencode", "models"])
        self.assertEqual(timeout, container.CATALOG_WARM_S)
        self.assertEqual(env["HOME"], "/home/umwayi-self")
        self.assertEqual(set(env), {"PATH", "HOME", "USER", "LOGNAME", "LANG"})

    def test_a_bad_exit_is_one_line_and_not_fatal(self):
        code, lines, _ = self.run_warm(lambda: (1, 0))
        self.assertEqual(code, 1)
        self.assertEqual(lines, ["project self: OpenCode catalog warm up failed (exit 1)"])

    def test_a_timeout_is_one_line_and_not_fatal(self):
        def slow():
            raise subprocess.TimeoutExpired("opencode", 30)
        code, lines, _ = self.run_warm(slow)
        self.assertIsNone(code)
        self.assertEqual(lines, ["project self: OpenCode catalog warm up failed (exit timeout)"])

    def test_a_program_that_cannot_start_is_one_line_and_not_fatal(self):
        def missing():
            raise FileNotFoundError("opencode")
        code, lines, _ = self.run_warm(missing)
        self.assertIsNone(code)
        self.assertEqual(lines, ["project self: OpenCode catalog warm up failed (exit none)"])


if __name__ == "__main__":
    unittest.main()
