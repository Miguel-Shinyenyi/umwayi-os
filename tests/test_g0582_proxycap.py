"""G-0582: the money bound of one call in the Bedrock proxy. A fake upstream, no network, no AWS call. Real code of deploy/bedrockproxy.py."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from deploy import bedrock_bench, bedrockproxy as bp
from tests import test_g0560_bedrock_proxy as base
from umwayi import agents, aiderbedrock

REPO = Path(__file__).resolve().parent.parent
DOC = (REPO / "docs" / "bedrock-harnesses.md").read_text(encoding="utf-8")
UNKNOWN_RATE = (2.50, 2.50)  # the rate of a model with no row: the unknown worst case of the settle (docs/bedrock-harnesses.md, Spend and rates)
CALLS_PER_WINDOW = 10  # the stated assumption: 4 runs, one call every 2 s each, over the 5 s stop check, rounded up
GPT = base.GPT
GPT_PATH = base.GPT_PATH


def j(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode()


class CapNumberTests(unittest.TestCase):
    def test_the_caps_follow_the_card_numbers(self):
        for m in agents.BEDROCK_OPENCODE_MODELS:
            ctx, out = aiderbedrock.limits(m)
            self.assertEqual(bp.body_cap(m), min(ctx * 4, 1024 * 1024), m)
            self.assertEqual(bp.out_cap(m), min(out, 16000), m)
            self.assertLessEqual(bp.out_cap(m), out)
            self.assertLessEqual(bp.body_cap(m), bp.MAX_BODY)

    def test_the_doc_table_is_the_computed_table(self):
        rows = {}
        for line in DOC.splitlines():
            m = re.match(r"^\| `([^`]+)` \| (\d+) \| (\d+) \| (\d+) \| ([\d.]+) \| ([\d.]+) \| (\d+) \| ([\d.]+) \| (\d+) \| (\d+) \|$", line)
            if m:
                rows[m.group(1)] = m.groups()[1:]
        self.assertEqual(sorted(rows), sorted(agents.BEDROCK_OPENCODE_MODELS))
        for model, (body, tin, out, rin, rout, micros, uu, win, slc) in rows.items():
            price = bedrock_bench.PRICES.get(model, UNKNOWN_RATE)
            want = bp.call_bound_micros(model, price)
            self.assertEqual((int(body), int(out), float(rin), float(rout)), (bp.body_cap(model), bp.out_cap(model), price[0], price[1]), model)
            self.assertEqual(int(tin), min(bp.body_cap(model), aiderbedrock.limits(model)[0]), model)
            self.assertEqual(int(micros), want, model)
            self.assertEqual(int(micros), round(int(tin) * price[0] + int(out) * price[1]), model)
            self.assertEqual(float(uu), round(want / 10000, 1), model)
            self.assertEqual(int(win), round(want * CALLS_PER_WINDOW / 10000), model)
            self.assertEqual(int(slc), round(want * bp.SLICE_CALLS / 10000), model)


class ShapeTests(unittest.TestCase):
    def test_converse_injects_and_clamps_the_max_tokens(self):
        cap = bp.out_cap(GPT)
        out = json.loads(bp.shape_body(GPT, "converse", j({"messages": []})))
        self.assertEqual(out["inferenceConfig"], {"maxTokens": cap})
        out = json.loads(bp.shape_body(GPT, "converse-stream", j({"inferenceConfig": {"temperature": 0.1}})))
        self.assertEqual(out["inferenceConfig"], {"temperature": 0.1, "maxTokens": cap})
        out = json.loads(bp.shape_body(GPT, "converse", j({"inferenceConfig": {"maxTokens": cap + 1}})))
        self.assertEqual(out["inferenceConfig"]["maxTokens"], cap)
        out = json.loads(bp.shape_body(GPT, "converse", j({"inferenceConfig": {"maxTokens": "99999999"}})))
        self.assertEqual(out["inferenceConfig"]["maxTokens"], cap)

    def test_a_small_value_passes_byte_for_byte(self):
        raw = j({"messages": [], "inferenceConfig": {"maxTokens": 100}})
        self.assertIs(bp.shape_body(GPT, "converse", raw), raw)
        raw = b'{ "max_tokens": 5,  "messages": [] }'
        self.assertIs(bp.shape_body(GPT, "invoke", raw), raw)

    def test_invoke_fields_are_clamped_down_and_never_injected_for_nova(self):
        cap = bp.out_cap(GPT)
        for name in bp.OUT_FIELDS:
            out = json.loads(bp.shape_body(GPT, "invoke", j({name: cap * 9, "prompt": "x"})))
            self.assertEqual(out[name], cap)
            self.assertEqual(out["prompt"], "x")
        out = json.loads(bp.shape_body(GPT, "invoke-with-response-stream", j({"inferenceConfig": {"max_new_tokens": cap * 2, "maxTokens": cap * 3}})))
        self.assertEqual(out["inferenceConfig"], {"max_new_tokens": cap, "maxTokens": cap})
        raw = j({"prompt": "x"})
        self.assertIs(bp.shape_body("amazon.nova-lite-v1:0", "invoke", raw), raw)  # G-0591: nova has no settled field name, so none is injected

    def test_a_body_that_is_not_one_json_object_is_refused(self):
        for raw in (b"x", b"[1]", b'"s"', b"\xff\xfe", j({"inferenceConfig": 5})):
            with self.assertRaises(bp.ProxyError) as ctx:
                bp.shape_body(GPT, "converse", raw)
            self.assertEqual(str(ctx.exception), bp.LINES["json"])


class WireTests(base.ProxyBase):
    def test_an_oversized_body_is_refused_with_413_and_not_forwarded(self):
        big = b'{"m":"' + b"a" * bp.body_cap(GPT) + b'"}'
        try:
            status, data = self.call(f"/model/{GPT_PATH}/converse", body=big)
            self.assertEqual(status, 413)
            # Q-1457: the exact line again: the fixed text, then the body size and the cap of this model (G-0702e), not a bare prefix
            message = json.loads(data)["message"]
            self.assertEqual(message, bp.sized(bp.LINES["too_big"], len(big), bp.body_cap(GPT)))
            self.assertRegex(message, r"^" + re.escape(bp.LINES["too_big"]) + r" \(\d+ bytes, limit \d+\)$")
        except (BrokenPipeError, ConnectionResetError):  # answered before the body was sent: also a refusal
            pass
        self.assertEqual(self.up.seen, [])
        self.assertEqual(self.proxy.calls, 0)
        self.assertNotIn("aaaa", "".join(self.logs))

    def test_a_body_at_the_cap_passes(self):
        pad = bp.body_cap(GPT) - len(b'{"m":""}')
        status, _ = self.call(f"/model/{GPT_PATH}/converse", body=b'{"m":"' + b"a" * pad + b'"}')
        self.assertEqual(status, 200)

    def test_the_forwarded_body_has_the_clamp_and_is_the_signed_body(self):
        cap = bp.out_cap(GPT)
        self.assertEqual(self.call(f"/model/{GPT_PATH}/converse", body=j({"messages": [], "inferenceConfig": {"maxTokens": 99999}}))[0], 200)
        seen = self.up.seen[-1]
        sent = json.loads(seen["body"])
        self.assertEqual(sent["inferenceConfig"]["maxTokens"], cap)
        self.assertEqual(seen["headers"]["content-length"], str(len(seen["body"])))
        stamp = seen["headers"]["x-amz-date"]
        auth = bp.sign("POST", f"/model/{GPT_PATH}/converse", "", {"host": seen["headers"]["host"], "x-amz-date": stamp, "content-type": "application/json"},
                       seen["body"], base.REAL_ID, base.REAL_SECRET, bp.REGION, bp.SERVICE, stamp)
        self.assertEqual(seen["headers"]["authorization"], auth)

    def test_an_injected_call_is_signed_on_the_injected_body(self):
        self.assertEqual(self.call(f"/model/{GPT_PATH}/converse-stream", body=j({"messages": []}))[0], 200)
        seen = self.up.seen[-1]
        self.assertEqual(json.loads(seen["body"])["inferenceConfig"], {"maxTokens": bp.out_cap(GPT)})
        stamp = seen["headers"]["x-amz-date"]
        auth = bp.sign("POST", f"/model/{GPT_PATH}/converse-stream", "", {"host": seen["headers"]["host"], "x-amz-date": stamp, "content-type": "application/json"},
                       seen["body"], base.REAL_ID, base.REAL_SECRET, bp.REGION, bp.SERVICE, stamp)
        self.assertEqual(seen["headers"]["authorization"], auth)

    def test_a_normal_call_passes_unchanged(self):
        raw = j({"messages": [{"role": "user", "content": [{"text": "hi"}]}], "inferenceConfig": {"maxTokens": 500}})
        self.assertEqual(self.call(f"/model/{GPT_PATH}/converse", body=raw)[0], 200)
        self.assertEqual(self.up.seen[-1]["body"], raw)

    def test_a_non_json_body_is_a_400_and_does_not_count(self):
        status, data = self.call(f"/model/{GPT_PATH}/converse", body=b"not json")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["message"], bp.LINES["json"])
        self.assertEqual((self.up.seen, self.proxy.calls), ([], 0))


if __name__ == "__main__":
    unittest.main()
