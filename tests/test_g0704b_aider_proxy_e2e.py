"""G-0704b (E36-35): REAL Aider through the REAL Bedrock proxy (deploy/bedrockproxy.py on a local port) against a fake Bedrock Converse endpoint. No
credentials: the proxy signs with made up keys and the fake upstream checks nothing. The three cases of the issue: (1) a small edit ends in a commit,
(2) a 5 MB file in the chat ends with no commit and the proxy line names `(N bytes, limit M)`, which goalrun reads as the cause `proxy_body`, (3) the
upstream answers 429 twice, the proxy waits (a fast injected sleep) and Aider commits.

The tests skip, with a printed reason, where there is no Aider with boto3 (CI), no CI network is needed otherwise, or the sandbox forbids a local port.
Set UMWAYI_AIDER_BIN to the aider program to use another one."""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import bedrockproxy as bp
from umwayi import aiderbedrock as ab, goalcommit, goalrun as gr

MODEL = "openai.gpt-oss-20b-1:0"
TOKEN = "L0calTokenForTests_0123456789"
FAKE_ID, FAKE_SECRET = "AKIA" + "FAKEFAKEFAKE" + "0000", "s" * 40
CANDIDATES = (os.environ.get("UMWAYI_AIDER_BIN", ""), str(Path.home() / "umwayi-aider-venv/bin/aider"), "/tmp/claude-501/e_aider/v/bin/aider", shutil.which("aider") or "")
BIG = 5 * 1024 * 1024


def find_aider():
    """`(path, None)` of an aider whose Python imports boto3, else `(None, reason)`."""
    reasons = []
    for path in CANDIDATES:
        if not path or not os.path.isfile(path):
            continue
        try:
            python = open(path, "rb").readline().decode().strip()[2:].strip()
            ok = subprocess.run([python, "-c", "import boto3, aider"], capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        if ok:
            return path, None
        reasons.append(f"{path} has no boto3 (pip install boto3 into its venv)")
    return None, "; ".join(reasons) or "no aider program found (set UMWAYI_AIDER_BIN)"


AIDER, WHY_NOT = find_aider()


class Converse(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        return

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        with self.server.lock:
            self.server.seen.append(len(body))
            status = self.server.seq.pop(0) if self.server.seq else 200
        if status != 200:
            out = json.dumps({"message": "Too many requests, please wait before trying again."}).encode()
        else:
            text = "hello.txt\n```\nhello world\n```\n"
            out = json.dumps({"output": {"message": {"role": "assistant", "content": [{"text": text}]}}, "stopReason": "end_turn",
                              "usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15}, "metrics": {"latencyMs": 1}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class AiderE2E(unittest.TestCase):
    seq = ()

    def setUp(self):
        # Skip per test, not in setUpClass: CI (tools/ci_shards.py) counts a test as run only when it starts.
        if AIDER is None:
            why = f"G-0704b e2e skipped: {WHY_NOT}"
            print(why, file=sys.stderr)
            self.skipTest(why)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        try:
            self.up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Converse)
        except PermissionError:
            why = "G-0704b e2e skipped: this sandbox forbids a local port"
            print(why, file=sys.stderr)
            self.skipTest(why)
        self.up.seen, self.up.seq, self.up.lock = [], list(self.seq), threading.Lock()
        threading.Thread(target=self.up.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.up.shutdown(), self.up.server_close()))
        self.logs, self.slept, self.now = [], [], [1766620800.0]
        self.proxy = bp.Proxy(FAKE_ID, FAKE_SECRET, TOKEN, upstream=("127.0.0.1", self.up.server_address[1], False), log=self.logs.append, fold_s=300,
                              clock=lambda: self.now[0], sleep=self.nap)
        self.server = bp.serve(self.proxy)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.info = (f"http://127.0.0.1:{self.server.server_address[1]}", TOKEN)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "a@b.c")
        self.git("config", "user.name", "n")

    def nap(self, seconds):  # a fast sleep: the clock moves, the test does not wait
        self.slept.append(seconds)
        self.now[0] += seconds

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.work, capture_output=True, text=True, check=True).stdout.strip()

    def commits(self):
        return len(self.git("log", "--oneline").splitlines())

    def start(self, content):
        (self.work / "hello.txt").write_text(content, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def aider(self, task="Put hello world in hello.txt", route=False):
        """Run the real Aider with the route's own argument list and environment (`aiderbedrock`), plus `--auto-commits` and the file: the route commits
        through goalrun (`--no-auto-commits`), here Aider commits so that the test can see an end in a commit. Returns `(exit, output)`."""
        private = self.tmp / "private"
        private.mkdir(mode=0o700)
        ab.prepare(private, task, MODEL, self.info)
        cmd = ab.argv(AIDER, private, MODEL) + (["hello.txt"] if route else ["--auto-commits", "hello.txt"])
        env = ab.environment(private, {}, self.info)
        env["PATH"] += ":" + os.path.dirname(shutil.which("git") or "/usr/bin/git")
        done = subprocess.run(cmd, env=env, cwd=self.work, capture_output=True, text=True, timeout=600)
        self.proxy.flush_summary()
        return done.returncode, done.stdout + done.stderr

    def proxy_text(self):
        return "\n".join(self.logs)


WRAPPED = ['litellm.APIConnectionError: BedrockException - {"message": "Bedrock proxy: the', 'body is over the outer limit of 4 MiB (5297746 bytes, limit 4194304)"}']


class Fixes(unittest.TestCase):
    """No Aider needed. Each fails on the code before G-0704b."""

    def test_the_aider_environment_keeps_its_lines_whole(self):
        env = ab.environment(self.priv(), {}, ("http://127.0.0.1:9999", TOKEN))
        self.assertEqual(env["COLUMNS"], "4000")

    def priv(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def test_an_80_column_wrap_of_the_refusal_line_is_still_the_cause(self):
        line = gr.proxy_body_line(SimpleNamespace(out=["Aider v0.86.2", *WRAPPED], tail=WRAPPED, err_tail=[]))
        self.assertIn("5297746 bytes", line or "")

    def test_a_wrap_after_a_later_good_proxy_line_is_no_cause(self):
        reader = SimpleNamespace(out=[*WRAPPED, "Bedrock proxy: call 3 answered 200"], tail=[], err_tail=[])
        self.assertIsNone(gr.proxy_body_line(reader))


class RefusedBodyLine(unittest.TestCase):
    """Q-1449: the real proxy handler writes ONE log line per refused body, with no Aider. Fails on the code before Q-1449 (no line)."""

    def setUp(self):
        self.logs = []
        self.proxy = bp.Proxy(FAKE_ID, FAKE_SECRET, TOKEN, upstream=("127.0.0.1", 9, False), log=self.logs.append)
        try:
            self.server = bp.serve(self.proxy)
        except PermissionError:
            self.skipTest("this sandbox forbids a local port")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.port = self.server.server_address[1]

    def refuse(self, headers, body=b""):
        """POST to the proxy and return the status. The body of a refused request is never read by the proxy."""
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", f"/p/{TOKEN}/model/{MODEL}/converse")
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders(body)
        try:
            return conn.getresponse().status
        finally:
            conn.close()

    def lines(self):
        return [x for x in self.logs if "refused body" in x]

    def test_an_over_limit_length_writes_one_line_with_status_bytes_limit_and_model(self):
        status = self.refuse({"Content-Type": "application/json", "Content-Length": str(BIG)})
        self.assertEqual(status, 413)
        self.assertEqual(self.lines(), [f"Bedrock proxy refused body: status 413, {BIG} bytes, limit {bp.MAX_BODY} bytes, model {MODEL}"])

    def test_a_length_over_the_model_cap_but_under_the_outer_limit_names_the_model_cap(self):
        cap = bp.body_cap(MODEL)
        self.assertEqual(self.refuse({"Content-Type": "application/json", "Content-Length": str(cap + 1)}), 413)
        self.assertEqual(self.lines(), [f"Bedrock proxy refused body: status 413, {cap + 1} bytes, limit {cap} bytes, model {MODEL}"])

    def test_a_missing_length_writes_one_line_with_the_size_unknown(self):
        self.assertEqual(self.refuse({"Content-Type": "application/json"}), 411)
        self.assertEqual(self.lines(), [f"Bedrock proxy refused body: status 411, size unknown, limit {bp.body_cap(MODEL)} bytes, model {MODEL}"])

    def test_a_chunked_body_over_the_cap_writes_one_line_with_the_bytes_read(self):
        cap = bp.body_cap(MODEL)
        chunk = cap + 1
        status = self.refuse({"Content-Type": "application/json", "Transfer-Encoding": "chunked"}, f"{chunk:x}\r\n".encode())
        self.assertEqual(status, 413)
        self.assertEqual(self.lines(), [f"Bedrock proxy refused body: status 413, {chunk} bytes, limit {cap} bytes, model {MODEL}"])

    def test_the_line_holds_no_key_and_no_body(self):
        self.refuse({"Content-Type": "application/json", "Content-Length": str(BIG)}, b"")
        text = "\n".join(self.lines())
        self.assertNotIn(TOKEN, text)
        self.assertNotIn(FAKE_SECRET, text)


class SmallEdit(AiderE2E):
    def test_1_a_small_edit_ends_in_a_commit_and_the_summary_counts_the_calls(self):
        self.start("hi\n")
        before = self.commits()
        code, out = self.aider()
        print("\n--- case 1: exit", code, "\n" + out[-600:] + "\n--- proxy log\n" + self.proxy_text(), file=sys.stderr)
        self.assertEqual(code, 0)
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual((self.work / "hello.txt").read_text().strip(), "hello world")
        self.assertRegex(self.proxy_text(), r"\d+ call\(s\) answered 200 in the last \d+ s: openai\.gpt-oss-20b-1:0 \d+")
        self.assertNotIn("answered 4", self.proxy_text())


class RouteFlags(AiderE2E):
    def test_4_the_route_flags_leave_the_edit_uncommitted_and_goalrun_commits_it(self):
        """The route runs Aider with `--no-auto-commits` (ab.argv, unchanged here): the file is edited, Aider commits nothing, then the supervisor
        commit of goalrun (goalcommit.argvs, the argument lists `commit_for_builder` runs) makes the one commit."""
        self.start("hi\n")
        before = self.commits()
        cmd = ab.argv("aider", self.tmp, MODEL)
        self.assertIn("--no-auto-commits", cmd)
        self.assertNotIn("--auto-commits", cmd)
        code, out = self.aider(route=True)
        print("\n--- case 4: exit", code, "\n" + out[-400:], file=sys.stderr)
        self.assertEqual(code, 0)
        self.assertEqual((self.work / "hello.txt").read_text().strip(), "hello world")
        self.assertEqual(self.commits(), before, "Aider itself committed nothing")
        self.assertIn("hello.txt", self.git("status", "--porcelain"))
        stage, commit = goalcommit.argvs(str(self.work), "umwayi/g-0704-t-01")
        self.assertEqual(goalcommit._git(stage)[0], 0)
        self.assertEqual(goalcommit._git(commit)[0], 0)
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("umwayi-os supervisor", self.git("log", "-1", "--format=%an"))


class BigFile(AiderE2E):
    def test_2_a_5_mb_file_ends_with_no_commit_and_the_line_names_the_sizes(self):
        self.start(("y" * 99 + "\n") * (BIG // 100))
        before = self.commits()
        code, out = self.aider()
        print("\n--- case 2: exit", code, "\n" + out[-900:] + "\n--- proxy log\n" + self.proxy_text(), file=sys.stderr)
        self.assertEqual(self.commits(), before)
        self.assertEqual(self.up.seen, [], "the proxy refused the body before it reached the upstream")
        self.assertRegex(self.proxy_text(), r"Bedrock proxy refused body: status 413, \d+ bytes, limit 4194304 bytes, model openai\.gpt-oss-20b-1:0")
        sized = re.search(r"Bedrock proxy: the body is over the outer limit of 4 MiB \((\d+) bytes, limit 4194304\)", out)
        self.assertTrue(sized, "Aider's own output must carry the proxy line with its sizes: " + out[-600:])
        self.assertGreater(int(sized.group(1)), 4194304)
        # the goalrun side: the lines the helper printed (Aider output) are read as the cause `proxy_body`
        shown = ab.shown(out, self.work)  # the log text of the run (`agents.py` writes this); the reader keeps the last lines of it
        lines = [x[:gr.TAIL_LINE_CHARS] for x in shown.splitlines() if x.strip()]
        self.assertTrue(any("bytes, limit 4194304" in x for x in lines[-20:]), "the log keeps the sizes in the last 20 lines")
        reader = SimpleNamespace(out=lines[-gr.HELPER_TAIL_KEPT:], tail=lines[-gr.TAIL_KEPT:], err_tail=[])
        line = gr.proxy_body_line(reader)
        self.assertIn(f"{sized.group(1)} bytes, limit 4194304", line or "")
        ended = []
        fake = SimpleNamespace(agent_of=lambda role: "u-bedrock-aider-gptoss20b", say=lambda *a, **k: None, keep_why=lambda *a, **k: None,
                               finish=lambda cause: ended.append(cause), goal="G-1", task="T-01", __dict__={})
        with mock.patch.object(gr, "_note_result"):
            gr._Run.end_on_proxy_body(fake, "builder", SimpleNamespace(reader=reader, code=code))
        print("goalrun cause:", ended, "line:", line, file=sys.stderr)
        self.assertEqual(ended, ["proxy_body"])


class Throttled(AiderE2E):
    seq = (429, 429)

    def test_3_two_429_answers_are_waited_out_and_aider_commits(self):
        self.start("hi\n")
        before = self.commits()
        code, out = self.aider()
        print("\n--- case 3: exit", code, "slept", self.slept, "\n" + out[-400:] + "\n--- proxy log\n" + self.proxy_text(), file=sys.stderr)
        self.assertEqual(code, 0)
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.slept, [10, 20])
        self.assertIn("answered 429 (upstream)", self.proxy_text())
        self.assertIn("2 answered 429 (upstream)", self.proxy_text())
        self.assertNotIn("429", out, "Aider never saw the throttle")


if __name__ == "__main__":
    unittest.main()
