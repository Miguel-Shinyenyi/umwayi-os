"""G-0609 (Q-1296): the proxy writes the usage line of a call BEFORE the reply is complete. A crash after the reply then cannot lose a count, and a
client that reads the usage file right after its reply sees every line. Real local server, fake upstream. No network."""
from __future__ import annotations

import json
import threading

from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase


class UsageBeforeReplyTests(ProxyBase):
    def hold_records(self):
        """Wrap `record`: note whether the client was still waiting for its reply when the line was written."""
        self.done = threading.Event()
        self.waiting = []
        real = self.proxy.record

        def record(*a, **kw):
            self.waiting.append(not self.done.wait(0.5))  # False from wait = the client has not finished
            return real(*a, **kw)
        self.proxy.record = record

    def test_the_usage_line_is_written_while_the_client_still_waits_for_the_end_of_the_reply(self):
        self.hold_records()
        status, _ = self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runA")
        self.done.set()
        self.assertEqual(status, 200)
        self.assertEqual(self.waiting, [True])
        self.assertEqual([json.loads(t)["run"] for t in self.usage.read_text().splitlines()], ["runA"])

    def test_every_call_is_in_the_file_the_moment_the_reply_returns(self):
        for i in range(30):
            self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~run{i % 3}")
            self.assertEqual(len(self.usage.read_text().splitlines()), i + 1)

    def test_an_upstream_failure_is_written_once_before_the_error_reply(self):
        self.up.close()
        status, _ = self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runA")
        self.assertEqual(status, 502)
        rows = [json.loads(t) for t in self.usage.read_text().splitlines()]
        self.assertEqual([(r["status"], r["run"]) for r in rows], [(502, "runA")])
