"""G-0560: the credential injecting proxy for the Bedrock harnesses. Real code, a local fake upstream standing in for bedrock-runtime, no network,
no AWS call. Keys are built from pieces so no key shaped text is stored whole."""
from __future__ import annotations

import hashlib
import hmac
import http.client
import http.server
import json
import time
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from deploy import bedrockproxy as bp
from deploy import container, proxylaunch
from umwayi import agents, aiderbedrock, harnesstest, proxyaccess, routeplatform

REPO = Path(__file__).resolve().parent.parent
REAL_ID = "AKIA" + "REALKEYID" + "0000000"  # AKIA + 16 characters
REAL_SECRET = "wJalrXUtnFEMI/K7MDENG" + "/bPxRfiCYREALSECRET"  # 40 characters
LOCAL = "L0calTokenForTests_0123456789"
GPT = "openai.gpt-oss-120b-1:0"
GPT_PATH = "openai.gpt-oss-120b-1%3A0"
STREAM_BYTES = b"\x00\x00\x00\x2a\xde\xad\xbe\xef:event-type\x07chunk" + bytes(range(256))


class SigV4Tests(unittest.TestCase):
    """The two vectors of the AWS Signature Version 4 test suite (get-vanilla, post-x-www-form-urlencoded): key AKIDEXAMPLE, region us-east-1, service
    `service`, date 20150830T123600Z. The expected values were not fetched here: they are the published ones, and the signing key chain is also
    recomputed below step by step with hmac and hashlib."""
    KEY = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"
    DATE = "20150830T123600Z"

    def test_get_vanilla(self):
        auth = bp.sign("GET", "/", "", {"host": "example.amazonaws.com", "x-amz-date": self.DATE}, b"", "AKIDEXAMPLE", self.KEY, "us-east-1", "service", self.DATE)
        self.assertEqual(auth, "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/service/aws4_request, SignedHeaders=host;x-amz-date, "
                               "Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31")

    def test_post_with_a_body(self):
        auth = bp.sign("POST", "/", "", {"host": "example.amazonaws.com", "x-amz-date": self.DATE, "content-type": "application/x-www-form-urlencoded"},
                       b"Param1=value1", "AKIDEXAMPLE", self.KEY, "us-east-1", "service", self.DATE)
        self.assertEqual(auth, "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/service/aws4_request, SignedHeaders=content-type;host;x-amz-date, "
                               "Signature=ff11897932ad3f4e8b18135d722051e5ac45fc38421b1da7b9d196a0fe09473a")

    def test_the_canonical_request_and_the_key_chain_by_hand(self):
        request, signed = bp.canonical_request("GET", "/", "", {"Host": "example.amazonaws.com", "X-Amz-Date": self.DATE}, b"")
        empty = hashlib.sha256(b"").hexdigest()
        self.assertEqual(request, f"GET\n/\n\nhost:example.amazonaws.com\nx-amz-date:{self.DATE}\n\nhost;x-amz-date\n{empty}")
        self.assertEqual(signed, "host;x-amz-date")
        self.assertEqual(empty, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
        k = hmac.new(("AWS4" + self.KEY).encode(), b"20150830", hashlib.sha256).digest()
        for part in (b"us-east-1", b"service", b"aws4_request"):
            k = hmac.new(k, part, hashlib.sha256).digest()
        self.assertEqual(k, bp.signing_key(self.KEY, "20150830", "us-east-1", "service"))

    def test_the_path_is_encoded_twice_and_a_session_token_is_signed(self):
        request, _ = bp.canonical_request("POST", "/model/" + GPT_PATH + "/converse", "", {"host": "h", "x-amz-date": self.DATE}, b"{}")
        self.assertEqual(request.split("\n")[1], "/model/openai.gpt-oss-120b-1%253A0/converse")
        a = bp.sign("POST", "/", "", {"host": "h", "x-amz-date": self.DATE}, b"", "A", "S", "us-east-1", "bedrock", self.DATE, token="T0KEN")
        self.assertIn("x-amz-security-token", a)


class Upstream:
    """A local http server standing in for bedrock-runtime. It records what it got."""

    def __init__(self, reply=b'{"ok":true}', status=200):
        self.seen = []
        self.reply, self.status = reply, status
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                return

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                outer.seen.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/vnd.amazon.eventstream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                data = outer.reply
                for i in range(0, len(data), 100):  # several chunks
                    c = data[i:i + 100]
                    self.wfile.write(b"%x\r\n" % len(c) + c + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ProxyBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.up = Upstream(STREAM_BYTES)
        self.addCleanup(self.up.close)
        self.logs = []
        self.usage = self.tmp / "usage.jsonl"
        self.stop = self.tmp / "stop.txt"
        self.make()

    def make(self, **kw):
        args = dict(fold_s=0, usage_file=self.usage, stop_file=self.stop, upstream=("127.0.0.1", self.up.port, False), log=self.logs.append)
        args.update(kw)
        self.proxy = bp.Proxy(REAL_ID, REAL_SECRET, LOCAL, **args)
        self.server = bp.serve(self.proxy)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.port = self.server.server_address[1]

    def call(self, path, method="POST", body=b'{"messages":[]}', headers=None, token=LOCAL):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json", "Authorization": "AWS4-HMAC-SHA256 Credential=proxy-key/x", "X-Amz-Date": "20200101T000000Z"}
        h.update(headers or {})
        url = path if token is None else f"/p/{token}{path}"
        conn.request(method, url, body=body if method == "POST" else None, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, data


class RoutingTests(ProxyBase):
    def test_a_good_call_is_signed_with_the_real_key_and_the_client_authorization_is_dropped(self):
        status, data = self.call(f"/model/{GPT_PATH}/converse")
        self.assertEqual(status, 200)
        self.assertEqual(data, STREAM_BYTES)
        got = self.up.seen[0]
        self.assertEqual(got["path"], f"/model/{GPT_PATH}/converse")
        self.assertEqual(json.loads(got["body"]), {"messages": [], "inferenceConfig": {"maxTokens": bp.out_cap(GPT)}})  # G-0582: the output cap is injected
        auth = got["headers"]["authorization"]
        self.assertIn("Credential=" + REAL_ID + "/", auth)
        self.assertIn("/us-east-1/bedrock/aws4_request", auth)
        self.assertNotIn("proxy-key", json.dumps(got["headers"]))
        self.assertNotIn(REAL_SECRET, json.dumps(got["headers"]))
        self.assertNotEqual(got["headers"]["x-amz-date"], "20200101T000000Z")
        # the signature checks out against the same inputs
        stamp = got["headers"]["x-amz-date"]
        again = bp.sign("POST", got["path"], "", {"host": got["headers"]["host"], "x-amz-date": stamp, "content-type": "application/json"},
                        got["body"], REAL_ID, REAL_SECRET, "us-east-1", "bedrock", stamp)
        self.assertEqual(auth, again)

    def test_all_four_operations_pass_for_every_one_of_the_eight_models(self):
        for model in agents.BEDROCK_OPENCODE_MODELS:
            for op in bp.OPERATIONS:
                status, _ = self.call(f"/model/{model.replace(':', '%3A')}/{op}")
                self.assertEqual(status, 200, (model, op))
        self.assertEqual(len(self.up.seen), 8 * 4)

    def test_event_stream_bytes_come_back_untouched(self):
        status, data = self.call(f"/model/{GPT_PATH}/converse-stream")
        self.assertEqual((status, data), (200, STREAM_BYTES))

    def test_everything_else_is_refused_and_never_reaches_the_upstream(self):
        cases = [
            ("GET", f"/model/{GPT_PATH}/converse", 405, bp.LINES["method"]),
            ("PUT", f"/model/{GPT_PATH}/converse", 405, bp.LINES["method"]),
            ("DELETE", "/foundation-models", 405, bp.LINES["method"]),
            ("POST", "/foundation-models", 404, bp.LINES["path"]),
            ("POST", "/", 404, bp.LINES["path"]),
            ("POST", f"/model/{GPT_PATH}/count-tokens", 404, bp.LINES["path"]),
            ("POST", f"/model/{GPT_PATH}/converse/extra", 404, bp.LINES["path"]),
            ("POST", f"/model/{GPT_PATH}/converse?x=1", 400, bp.LINES["query"]),
            ("POST", "/model/qwen.qwen3-coder-30b-a3b-v1%3A0/converse", 403, routeplatform.BEDROCK_LEGACY_LINE),
            ("POST", "/model/meta.llama3-1-8b/converse", 403, routeplatform.BEDROCK_NOT_LISTED_LINE),
            ("POST", "/model/global.amazon.nova-pro-v1%3A0/converse", 403, bp.LINES["model"]),
        ]
        for method, path, code, line in cases:
            status, data = self.call(path, method=method)
            self.assertEqual((status, json.loads(data)["message"]), (code, line), (method, path))
        self.assertEqual(self.up.seen, [])

    def test_an_anthropic_or_claude_id_gets_the_route_line(self):
        for model in ("anthropic.claude-3-5-sonnet-20241022-v2%3A0", "us.anthropic.claude-sonnet-4", "claude-3", "global.anthropic.claude-opus-4-1", "qwen.claude-x"):
            status, data = self.call(f"/model/{model}/converse")
            self.assertEqual((status, json.loads(data)["message"]), (403, routeplatform.BEDROCK_ANTHROPIC_LINE), model)
        self.assertEqual(self.up.seen, [])

    def test_a_wrong_or_missing_token_is_refused_the_same_way(self):
        for token in ("wrong-token-0123456789abcdef", LOCAL[:-1], LOCAL + "x", ""):
            status, data = self.call(f"/model/{GPT_PATH}/converse", token=token)
            self.assertEqual((status, json.loads(data)["message"]), (403, bp.LINES["token"]), token)
        status, _ = self.call(f"/model/{GPT_PATH}/converse", token=None)
        self.assertEqual(status, 403)
        self.assertEqual(self.up.seen, [])

    def test_the_body_must_be_json_and_not_too_big(self):
        status, _ = self.call(f"/model/{GPT_PATH}/converse", headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        try:
            status, _ = self.call(f"/model/{GPT_PATH}/converse", body=b"x" * (bp.MAX_BODY + 1))
            self.assertEqual(status, 413)
        except (BrokenPipeError, ConnectionResetError):  # the proxy answered before the body was sent: also a refusal
            pass
        self.assertEqual(self.up.seen, [])

    def test_the_region_is_fixed(self):
        self.assertEqual(bp.REGION, "us-east-1")
        self.assertEqual(bp.HOST, "bedrock-runtime.us-east-1.amazonaws.com")
        self.assertEqual(bp.Proxy(REAL_ID, REAL_SECRET, LOCAL).upstream, (bp.HOST, 443, True))


class CapsAndRecordTests(ProxyBase):
    def test_the_call_cap_refuses_the_next_call(self):
        self.proxy.max_calls = 2
        codes = [self.call(f"/model/{GPT_PATH}/converse")[0] for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(len(self.up.seen), 2)
        status, data = self.call(f"/model/{GPT_PATH}/converse")
        self.assertEqual(json.loads(data)["message"], bp.LINES["cap"])

    def test_the_stop_file_refuses_every_call_with_its_line(self):
        self.stop.write_text("Bedrock: stop, 5 percent of the credits is left (left 3 UU of 100)\n", encoding="utf-8")
        status, data = self.call(f"/model/{GPT_PATH}/converse")
        self.assertEqual((status, json.loads(data)["message"]), (403, "Bedrock: stop, 5 percent of the credits is left (left 3 UU of 100)"))
        self.assertEqual(self.up.seen, [])
        self.stop.unlink()
        self.assertEqual(self.call(f"/model/{GPT_PATH}/converse")[0], 200)

    def test_the_usage_record_is_private_append_only_and_holds_no_body_or_key(self):
        self.call(f"/model/{GPT_PATH}/converse", body=b'{"messages":[{"text":"SECRET-PROMPT-WORDS"}]}')
        self.call(f"/model/{GPT_PATH}/converse-stream")
        self.assertEqual(stat.S_IMODE(os.stat(self.usage).st_mode), 0o600)
        for _ in range(200):  # the proxy writes a row after it has sent the reply, so the second row can come a moment later
            if len(self.usage.read_text(encoding="utf-8").splitlines()) >= 2:
                break
            time.sleep(0.01)
        text = self.usage.read_text(encoding="utf-8")
        rows = [json.loads(line) for line in text.splitlines()]
        self.assertEqual([r["op"] for r in rows], ["converse", "converse-stream"])
        self.assertEqual(rows[0]["model"], GPT)
        self.assertEqual(rows[0]["bytes_out"], len(STREAM_BYTES))
        for word in ("SECRET-PROMPT-WORDS", REAL_ID, REAL_SECRET, LOCAL, "proxy-key"):
            self.assertNotIn(word, text)
        self.assertEqual(proxylaunch.usage_totals(self.usage)[0], 2)
        self.assertEqual(self.proxy.bytes_out, 2 * len(STREAM_BYTES))

    def test_usage_totals_of_a_missing_file_is_zero(self):
        self.assertEqual(proxylaunch.usage_totals(self.tmp / "none"), (0, 0, 0))


class ScrubTests(ProxyBase):
    def test_key_shapes_the_token_and_headers_never_reach_the_log(self):
        self.call(f"/model/{GPT_PATH}/converse")
        self.call(f"/model/{GPT_PATH}/converse", token="wrong-token-0123456789abcdef")
        self.proxy.log(f"Authorization: AWS4-HMAC-SHA256 Credential={REAL_ID}/x Signature=abc {REAL_SECRET} {LOCAL} x-amz-security-token: zzz")
        blob = "\n".join(self.logs)
        for word in (REAL_ID, REAL_SECRET, LOCAL, "AWS4-HMAC", "zzz"):
            self.assertNotIn(word, blob)
        self.assertEqual(harnesstest.scan_credentials(blob), [])

    def test_the_scrub_function(self):
        for text in (f"id {REAL_ID} here", f"secret {REAL_SECRET}", "Authorization: Bearer abc", "x-amz-security-token=abc"):
            out = bp.scrub(text)
            self.assertNotIn(REAL_ID, out)
            self.assertNotIn(REAL_SECRET, out)
            self.assertNotIn("abc", out)
        self.assertEqual(bp.scrub("tok", ("tok",)), "[token]")


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def test_the_credentials_file_is_read_by_profile_and_default(self):
        (self.tmp / "credentials").write_text(f"[default]\naws_access_key_id = {REAL_ID}\naws_secret_access_key = {REAL_SECRET}\n"
                                              f"[other]\naws_access_key_id = {REAL_ID}\naws_secret_access_key = {REAL_SECRET}\naws_session_token = TOK\n", encoding="utf-8")
        self.assertEqual(bp.load_credentials(self.tmp), (REAL_ID, REAL_SECRET, None))
        self.assertEqual(bp.load_credentials(self.tmp, "other")[2], "TOK")
        self.assertEqual(bp.load_credentials(self.tmp, "missing")[2], None)

    def test_a_fault_is_one_fixed_line_with_no_path_and_no_value(self):
        (self.tmp / "credentials").write_text("[default]\nfoo = bar\n", encoding="utf-8")
        for folder in (self.tmp, self.tmp / "nothing"):
            with self.assertRaises(bp.ProxyError) as cm:
                bp.load_credentials(folder)
            self.assertEqual(str(cm.exception), bp.LINES["credentials"])
        real = self.tmp / "real"
        real.mkdir()
        (real / "credentials").write_text(f"[default]\naws_access_key_id = {REAL_ID}\naws_secret_access_key = {REAL_SECRET}\n", encoding="utf-8")
        link = self.tmp / "link"
        link.symlink_to(real)
        with self.assertRaises(bp.ProxyError):
            bp.load_credentials(link)
        (real / "x").write_text("x")
        os.replace(real / "x", real / "credentials2")
        (real / "credentials").unlink()
        (real / "credentials").symlink_to(real / "credentials2")
        with self.assertRaises(bp.ProxyError):
            bp.load_credentials(real)

    def test_the_program_prints_one_fixed_line_and_reads_the_token_from_its_input(self):
        (self.tmp / "credentials").write_text(f"[default]\naws_access_key_id = {REAL_ID}\naws_secret_access_key = {REAL_SECRET}\n", encoding="utf-8")
        argv = [sys.executable, "-B", "-m", "deploy.bedrockproxy", "--credentials-dir", str(self.tmp), "--usage-file", str(self.tmp / "u.jsonl")]
        p = subprocess.Popen(argv, cwd=str(REPO), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            p.stdin.write(LOCAL + "\n")
            p.stdin.flush()
            line = p.stdout.readline()
            self.assertRegex(line, bp.LISTEN_RE)
            self.assertNotIn(REAL_ID, line + " ".join(argv))
        finally:
            p.terminate()
            out, err = p.communicate(timeout=20)
        self.assertNotIn(REAL_SECRET, out + err)
        self.assertNotIn(REAL_ID, out + err)
        bad = subprocess.run(argv, cwd=str(REPO), input="short\n", capture_output=True, text=True, timeout=30)
        self.assertEqual(bad.returncode, 2)


class FakeProc:
    def __init__(self, line, fail_stop=False):
        import io
        self.stdin, self.stdout = io.StringIO(), io.StringIO(line)
        self.events = []
        self.fail_stop = fail_stop

    def terminate(self):
        self.events.append("terminate")

    def wait(self, timeout=None):
        if self.fail_stop:
            raise subprocess.TimeoutExpired("x", 1)
        self.events.append("wait")

    def kill(self):
        self.events.append("kill")


class LauncherTests(unittest.TestCase):
    def popen_of(self, line, **kw):
        made = []

        def popen(argv, **kwargs):
            proc = FakeProc(line, **kw)
            made.append((argv, kwargs, proc))
            return proc
        return popen, made

    def test_start_stop_env_and_the_token_goes_by_input_not_argument(self):
        popen, made = self.popen_of("bedrockproxy listening 127.0.0.1:41999\n")
        with proxylaunch.running("/logins/x/.aws", popen=popen, make_token=lambda: LOCAL, timeout_s=2) as info:
            self.assertEqual(info["env"], {proxyaccess.URL_ENV: "http://127.0.0.1:41999", proxyaccess.TOKEN_ENV: LOCAL})
            self.assertEqual(proxyaccess.found(info["env"]), ("http://127.0.0.1:41999", LOCAL))
            folder = os.path.dirname(info["usage_file"])
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)
        argv, _, proc = made[0]
        self.assertNotIn(LOCAL, " ".join(argv))
        self.assertEqual(proc.stdin.getvalue(), LOCAL + "\n")
        self.assertEqual(proc.events, ["terminate", "wait"])
        self.assertFalse(os.path.exists(folder))
        self.assertIn("deploy.bedrockproxy", argv)

    def test_a_proxy_that_will_not_stop_is_killed(self):
        popen, made = self.popen_of("bedrockproxy listening 127.0.0.1:41999\n", fail_stop=True)
        with proxylaunch.running("/x", popen=popen, make_token=lambda: LOCAL, timeout_s=2):
            pass
        self.assertEqual(made[0][2].events, ["terminate", "kill"])

    def test_a_bad_first_line_a_missing_folder_or_a_failed_start_is_one_fixed_line(self):
        for line in ("", "hello\n", "bedrockproxy listening 0.0.0.0:41999\n"):
            popen, made = self.popen_of(line)
            with self.assertRaises(proxylaunch.ProxyUnavailable) as cm:
                with proxylaunch.running("/x", popen=popen, make_token=lambda: LOCAL, timeout_s=1):
                    self.fail("must not start")
            self.assertEqual(str(cm.exception), proxylaunch.PROBLEM)
            self.assertEqual(made[0][2].events, ["terminate", "wait"])
        with self.assertRaises(proxylaunch.ProxyUnavailable):
            with proxylaunch.running(None):
                pass

        def boom(*a, **k):
            raise OSError(2, "no such file")
        with self.assertRaises(proxylaunch.ProxyUnavailable):
            with proxylaunch.running("/x", popen=boom):
                pass

    def test_a_stop_line_goes_into_the_stop_file_and_root_can_be_required(self):
        popen, _ = self.popen_of("bedrockproxy listening 127.0.0.1:41999\n")
        with proxylaunch.running("/x", popen=popen, make_token=lambda: LOCAL, stop_line="Bedrock: stop, 5 percent", timeout_s=2) as info:
            stop = os.path.join(os.path.dirname(info["usage_file"]), "stop.txt")
            self.assertEqual(open(stop, encoding="utf-8").read(), "Bedrock: stop, 5 percent")
            self.assertEqual(stat.S_IMODE(os.stat(stop).st_mode), 0o600)
        with self.assertRaises(proxylaunch.ProxyUnavailable):
            with proxylaunch.running("/x", popen=popen, require_root=True, getuid=lambda: 1000):
                pass
        with proxylaunch.running("/x", popen=popen, make_token=lambda: LOCAL, require_root=True, getuid=lambda: 0, timeout_s=2):
            pass


class AccessTests(unittest.TestCase):
    def test_found_checks_the_shape(self):
        good = {proxyaccess.URL_ENV: "http://127.0.0.1:41234", proxyaccess.TOKEN_ENV: LOCAL}
        self.assertEqual(proxyaccess.found(good), ("http://127.0.0.1:41234", LOCAL))
        for bad in ({}, None, {proxyaccess.URL_ENV: "http://127.0.0.1:41234"}, {**good, proxyaccess.URL_ENV: "http://evil.example:80"},
                    {**good, proxyaccess.URL_ENV: "https://127.0.0.1:41234"}, {**good, proxyaccess.URL_ENV: "http://127.0.0.1:99999"},
                    {**good, proxyaccess.URL_ENV: "http://127.0.0.1:41234/x"}, {**good, proxyaccess.TOKEN_ENV: "short"}, {**good, proxyaccess.TOKEN_ENV: LOCAL + " ;x"}):
            self.assertIsNone(proxyaccess.found(bad), bad)
        self.assertEqual(proxyaccess.NO_PROXY_LINE, "Bedrock harness: no credential proxy, run refused")
        self.assertRegex(proxyaccess.endpoint(("http://127.0.0.1:41234", LOCAL)), proxyaccess.ENDPOINT)


class WiringTests(unittest.TestCase):
    INFO = ("http://127.0.0.1:41234", LOCAL)

    def test_the_aider_env_holds_only_dummy_values_and_the_scanner_finds_nothing(self):
        parent = {"AWS_REGION": "us-east-1", "AWS_PROFILE": "p", "AWS_ACCESS_KEY_ID": REAL_ID, "AWS_SECRET_ACCESS_KEY": REAL_SECRET, "AWS_SESSION_TOKEN": "t" * 30}
        env = aiderbedrock.environment("/p/priv", parent, self.INFO)
        blob = json.dumps(env)
        for word in (REAL_ID, REAL_SECRET, "t" * 30, "AWS_PROFILE", "AWS_SESSION_TOKEN"):
            self.assertNotIn(word, blob)
        self.assertEqual((env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"]), ("proxy-key", "proxy-secret"))
        self.assertEqual(env["UMWAYI_PROXY_TOKEN"], LOCAL)
        self.assertEqual(env["AWS_ENDPOINT_URL_BEDROCK_RUNTIME"], proxyaccess.endpoint(self.INFO))
        self.assertEqual(harnesstest.scan_credentials(blob.replace(LOCAL, "")), [])
        self.assertNotIn("AWS_ACCESS_KEY_ID", aiderbedrock.environment("/p/priv", parent))  # no proxy: no dummy words either

    def test_the_aider_private_home_has_no_aws_folder_and_no_link_and_no_proxy_means_no_files(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        private = tmp / "private"
        private.mkdir(mode=0o700)
        made = aiderbedrock.prepare(private, "task", "qwen.qwen3-coder-next", self.INFO)
        names = [str(p.relative_to(private)) for p in private.rglob("*")]
        self.assertFalse([n for n in names if ".aws" in n])
        self.assertEqual(harnesstest.scan_credentials("\n".join(p.read_text(encoding="utf-8") for p in private.rglob("*") if p.is_file())), [])
        other = tmp / "other"
        other.mkdir(mode=0o700)
        with self.assertRaises(ValueError) as cm:
            aiderbedrock.prepare(other, "task", "qwen.qwen3-coder-next", None)
        self.assertEqual(str(cm.exception), proxyaccess.NO_PROXY_LINE)
        self.assertEqual(os.listdir(other), [])
        self.assertIn("home", made)

    def test_the_opencode_config_has_the_endpoint_no_profile_and_the_denies_stay(self):
        a = agents.Agent(name="u-bedrock-opencode", platform="opencode", command="opencode", transport="cli", workdir="/tmp/w", provider="amazon-bedrock",
                         model="amazon-bedrock/qwen.qwen3-coder-next")
        endpoint = proxyaccess.endpoint(self.INFO)
        text = agents.opencode_inline_config(a, "/tmp/root", "abcdef0123456789abcdef0123456789", "/tmp/canary", "/usr/bin/python3", src="/tmp/src",
                                             bedrock=("us-east-1", "a-profile", endpoint))
        cfg = json.loads(text)
        self.assertEqual(cfg["providers"]["amazon-bedrock"]["settings"], {"baseURL": endpoint, "region": "us-east-1"})
        self.assertNotIn("a-profile", text)
        self.assertIn({"action": "read", "resource": "~/.aws/**", "effect": "deny"}, cfg["permissions"])  # the second layer is kept
        self.assertIn({"action": "shell", "resource": "*credentials*", "effect": "deny"}, cfg["permissions"])
        env = agents.opencode_env({"HOME": "/home/p", "AWS_SECRET_ACCESS_KEY": REAL_SECRET, "AWS_PROFILE": "x"}, text)
        env.update(proxyaccess.harness_env(self.INFO))
        self.assertNotIn(REAL_SECRET, json.dumps(env))
        self.assertNotIn("AWS_PROFILE", env)
        self.assertEqual(env["AWS_SECRET_ACCESS_KEY"], "proxy-secret")

    def test_the_harness_routes_no_longer_copy_the_login_files(self):
        self.assertEqual(container.logins_off({}), ("bedrock",))
        self.assertEqual(container.logins_off({"UMWAYI_CLI_BEDROCK_OPENCODE": "1", "UMWAYI_CLI_BEDROCK_AIDER": "1"}), ("bedrock",))
        self.assertEqual(container.logins_off({"UMWAYI_CLI_BEDROCK": "1"}), ())

    def test_harness_proxy_starts_only_when_a_harness_is_on_and_a_login_folder_exists(self):
        lines, seen = [], []

        def starter(folder, **kw):
            seen.append((folder, kw))
            popen = LauncherTests().popen_of("bedrockproxy listening 127.0.0.1:41999\n")[0]
            return proxylaunch.running(folder, popen=popen, make_token=lambda: LOCAL, timeout_s=2, getuid=lambda: 0, **kw)
        on = {"UMWAYI_CLI_BEDROCK_AIDER": "1"}
        with container.harness_proxy("/logins/u", on, lines.append, "p1", starter=starter) as env:
            self.assertEqual(env[proxyaccess.TOKEN_ENV], LOCAL)
        self.assertEqual(seen[0][0], "/logins/u/.aws")
        self.assertTrue(seen[0][1]["require_root"])
        with container.harness_proxy("/logins/u", {"UMWAYI_CLI_BEDROCK_OPENCODE": "0", "UMWAYI_CLI_BEDROCK_AIDER": "0"}, lines.append, "p1", starter=starter) as env:
            self.assertEqual(env, {})
        with container.harness_proxy(None, on, lines.append, "p1", starter=starter) as env:
            self.assertEqual(env, {})
        self.assertEqual(len(seen), 1)

    def test_a_proxy_that_cannot_start_gives_no_words_and_one_line(self):
        lines = []

        def starter(folder, **kw):
            return proxylaunch.running(folder, popen=LauncherTests().popen_of("garbage\n")[0], timeout_s=1, getuid=lambda: 0, **kw)
        with container.harness_proxy("/logins/u", {"UMWAYI_CLI_BEDROCK_OPENCODE": "1"}, lines.append, "p1", starter=starter) as env:
            self.assertEqual(env, {})
        self.assertEqual(len(lines), 1)
        self.assertIn("refused", lines[0])
        self.assertNotIn("/logins", lines[0])


if __name__ == "__main__":
    unittest.main()
