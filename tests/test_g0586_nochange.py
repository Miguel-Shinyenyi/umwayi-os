"""G-0586: why a Bedrock call failed and what a builder that changed nothing said. Fake upstream on 127.0.0.1, no network, no AWS call."""
from __future__ import annotations

import json
import time
import unittest

from deploy import bedrockproxy as bp
from tests import test_g0560_bedrock_proxy as base


class UpstreamErrorLogTests(base.ProxyBase):
    def swap(self, status, reply):
        self.up.status, self.up.reply = status, reply

    def test_a_400_logs_its_type_and_message_and_nothing_of_the_request(self):
        secret_prompt = b'{"messages":[{"role":"user","content":[{"text":"PROMPTWORDSXYZ"}]}]}'
        self.swap(400, json.dumps({"__type": "com.amazon.bedrock#ValidationException",
                                   "message": "This model doesn't support the stopSequences field. Key " + base.REAL_ID}).encode())
        status, data = self.call(f"/model/{base.GPT_PATH}/converse", body=secret_prompt)
        self.assertEqual(status, 400)
        self.assertIn(b"ValidationException", data)  # the client still gets the whole answer
        for _ in range(100):  # the proxy logs after it has sent the answer
            if any("converse 400" in t for t in self.logs):
                break
            time.sleep(0.05)
        blob = "\n".join(self.logs)
        self.assertIn("converse 400", blob)
        self.assertRegex(blob, r"upstream error 400 ValidationException: This model doesn't support the stopSequences field\.")
        for word in ("PROMPTWORDSXYZ", base.REAL_ID, base.LOCAL):
            self.assertNotIn(word, blob)

    def test_the_line_is_one_line_and_capped(self):
        line = bp.error_line(400, json.dumps({"__type": "X", "message": "a\nb " + "w" * 500}).encode())
        self.assertNotIn("\n", line)
        self.assertLessEqual(len(line), bp.ERR_MAX + 20)

    def test_a_200_logs_no_error_line(self):
        self.call(f"/model/{base.GPT_PATH}/converse")
        self.assertNotIn("upstream error", "\n".join(self.logs))

    def test_a_non_json_answer_gives_the_status_only(self):
        self.assertEqual(bp.error_line(503, b"<html>no</html>"), "upstream error 503")
        self.assertEqual(bp.error_line(400, b"[1]", "ThrottlingException"), "upstream error 400 ThrottlingException")
        self.assertEqual(bp.error_line(400, b'{"message": 5}'), "upstream error 400")


if __name__ == "__main__":
    unittest.main()
