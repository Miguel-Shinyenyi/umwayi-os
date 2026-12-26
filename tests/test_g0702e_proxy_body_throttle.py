"""G-0702e (E36-35, E36-40): the Bedrock proxy takes a chunked body, names the limit of a refused body with its sizes, and one shared throttle pause serves
the whole route. Real proxy, a local fake upstream, no network."""
from __future__ import annotations

import json
import socket
import threading
import unittest

from deploy import bedrockproxy as bp
from tests.test_g0560_bedrock_proxy import GPT, GPT_PATH, LOCAL, Upstream, ProxyBase

QWEN_PATH = "qwen.qwen3-coder-next"


class SeqUpstream(Upstream):
    """Answers the statuses of `seq` in turn, then 200."""

    def __init__(self, seq):
        self._seq, self._lock = list(seq), threading.Lock()
        super().__init__()

    @property
    def status(self):
        with self._lock:
            return self._seq.pop(0) if self._seq else 200

    @status.setter
    def status(self, value):
        pass


def raw_post(port, path, head_lines, payload):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall((f"POST /p/{LOCAL}{path} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n" + "".join(l + "\r\n" for l in head_lines) + "\r\n").encode() + payload)
    data = b""
    try:
        while True:
            c = s.recv(65536)
            if not c:
                break
            data += c
    except OSError:
        pass
    s.close()
    head, _, body = data.partition(b"\r\n\r\n")
    return int(head.split()[1]), head, body


def chunked(data, size=100):
    out = b"".join(b"%x\r\n" % len(data[i:i + size]) + data[i:i + size] + b"\r\n" for i in range(0, len(data), size))
    return out + b"0\r\n\r\n"


class BodyTests(ProxyBase):
    def test_a_chunked_body_with_no_content_length_is_taken(self):
        body = json.dumps({"messages": [{"role": "user", "content": "x" * 3000}]}).encode()
        status, _, _ = raw_post(self.port, f"/model/{GPT_PATH}/converse", ["Transfer-Encoding: chunked"], chunked(body))
        self.assertEqual(status, 200)
        got = self.up.seen[0]
        self.assertEqual(json.loads(got["body"])["messages"][0]["content"], "x" * 3000)
        self.assertEqual(got["headers"]["content-length"], str(len(got["body"])))

    def test_a_chunked_body_over_the_model_cap_is_refused_with_the_limit_named(self):
        cap = bp.body_cap(GPT)
        status, _, body = raw_post(self.port, f"/model/{GPT_PATH}/converse", ["Transfer-Encoding: chunked"], chunked(b'{"a":"' + b"x" * (cap + 10) + b'"}', 65536))
        self.assertEqual(status, 413)
        line = body.decode()
        self.assertEqual(json.loads(line), {"message": bp.sized(bp.LINES["too_big"], cap + 18, cap) + " (chunked)"})  # 18 bytes of JSON around the filler
        self.assertEqual(self.up.seen, [])

    def test_no_length_and_not_chunked_is_411_with_the_kept_line(self):
        status, _, body = raw_post(self.port, f"/model/{GPT_PATH}/converse", [], b"")
        self.assertEqual(status, 411)
        self.assertIn(bp.LINES["body"], body.decode())

    def test_a_body_over_4_mib_names_the_outer_limit_and_its_size(self):
        n = bp.MAX_BODY + 1
        status, _, body = raw_post(self.port, f"/model/{GPT_PATH}/converse", [f"Content-Length: {n}"], b"")
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(body), {"message": bp.sized(bp.LINES["over_max"], n, bp.MAX_BODY)})

    def test_a_body_between_the_model_cap_and_4_mib_names_the_model_cap(self):
        cap = bp.body_cap(GPT)
        status, _, body = raw_post(self.port, f"/model/{GPT_PATH}/converse", [f"Content-Length: {cap + 1}"], b"")
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(body), {"message": bp.sized(bp.LINES["too_big"], cap + 1, cap)})


class ThrottleTests(ProxyBase):
    def setUp(self):
        self.t, self.slept = [1766620800.0], []
        super().setUp()
        self.up.close()
        self.up = SeqUpstream([429, 429])
        self.addCleanup(self.up.close)
        self.make(upstream=("127.0.0.1", self.up.port, False), clock=lambda: self.t[0], sleep=self.nap)

    def nap(self, s):
        self.slept.append(s)
        self.t[0] += s

    def test_two_throttles_are_waited_out_and_the_harness_sees_200(self):
        status, _ = self.call(f"/model/{GPT_PATH}/converse")
        self.assertEqual(status, 200)
        self.assertEqual(self.slept, [10, 20])
        self.assertEqual(len(self.up.seen), 3)
        pauses = [l for l in self.logs if "Bedrock route paused" in l]
        self.assertEqual(len(pauses), 2, self.logs)

    def test_the_wait_is_shared_by_another_model(self):
        self.proxy.throttled(GPT)
        status, _ = self.call(f"/model/{QWEN_PATH}/converse")
        self.assertEqual(status, 200)
        self.assertEqual(self.slept[0], 10)  # the other model waited for the same deadline, it did not start at once

    def test_the_summary_counts_answers_that_are_not_200_by_status_and_source(self):
        self.make(upstream=("127.0.0.1", self.up.port, False), fold_s=300, throttle_retries=0, clock=lambda: self.t[0], sleep=self.nap)
        self.up._seq = [429]
        self.call(f"/model/{GPT_PATH}/converse")
        self.proxy.max_calls = 1  # G-0706a: the proxy has no cap by default; this test asks for one by number to check the `own cap` count
        self.call(f"/model/{GPT_PATH}/converse")
        self.proxy.flush_summary()
        text = "\n".join(self.logs)
        self.assertIn("1 answered 429 (upstream)", text)
        self.assertIn("1 answered 429 (own cap)", text)

    def test_an_answer_below_400_resets_the_level(self):
        self.proxy.throttled(GPT)
        self.assertEqual(self.proxy.throttle_level, 1)
        self.proxy.throttle_ok()
        self.assertEqual(self.proxy.throttle_level, 0)

    def test_the_wait_doubles_and_is_capped(self):
        waits = []
        for _ in range(9):
            waits.append(self.proxy.throttled(GPT))
            self.t[0] += waits[-1]
        self.assertEqual(waits[:4], [10, 20, 40, 80])
        self.assertEqual(waits[-1], bp.THROTTLE_MAX_S)


if __name__ == "__main__":
    unittest.main()
