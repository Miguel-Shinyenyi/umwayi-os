"""G-0591: the output token field the Bedrock proxy injects or clamps, per operation and per model family, and the gpt-oss Converse refusals.
Table driven, no network, no AWS call. Real code of deploy/bedrockproxy.py. The sources are in docs/bedrock-harnesses.md (Fields by operation and family)."""
from __future__ import annotations

import json
import unittest

from deploy import bedrockproxy as bp

GPT, GPT120 = "openai.gpt-oss-20b-1:0", "openai.gpt-oss-120b-1:0"
QWEN, QWEN2 = "qwen.qwen3-coder-next", "qwen.qwen3-next-80b-a3b"
MINI = "minimax.minimax-m2.5"
NOVA, NOVA2 = "amazon.nova-lite-v1:0", "global.amazon.nova-2-lite-v1:0"
MODELS = (GPT, GPT120, QWEN, QWEN2, MINI, NOVA, NOVA2)
CONVERSE = ("converse", "converse-stream")
INVOKE = ("invoke", "invoke-with-response-stream")
BIG = 10 ** 7


def j(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode()


def shaped(model, op, obj):
    return json.loads(bp.shape_body(model, op, j(obj)))


class FieldTableTests(unittest.TestCase):
    def test_converse_operations_use_inference_config_max_tokens_for_every_model(self):
        for model in MODELS:
            cap = bp.out_cap(model)
            for op in CONVERSE:
                with self.subTest(model=model, op=op):
                    self.assertEqual(shaped(model, op, {"messages": []}), {"messages": [], "inferenceConfig": {"maxTokens": cap}})
                    self.assertEqual(shaped(model, op, {"inferenceConfig": {"maxTokens": BIG}}), {"inferenceConfig": {"maxTokens": cap}})

    def test_invoke_operations_inject_the_model_field_where_it_is_settled(self):
        want = {GPT: "max_completion_tokens", GPT120: "max_completion_tokens", QWEN: "max_tokens", QWEN2: "max_tokens", MINI: "max_tokens", NOVA: None, NOVA2: None}
        for model, field in want.items():
            for op in INVOKE:
                with self.subTest(model=model, op=op):
                    out = shaped(model, op, {"messages": [{"role": "user", "content": "x"}]})
                    expect = {"messages": [{"role": "user", "content": "x"}]}
                    if field:
                        expect[field] = bp.out_cap(model)
                    self.assertEqual(out, expect)
                    self.assertNotIn("inferenceConfig", out)
                    self.assertNotIn("maxTokens", out)  # never a Converse name at the top of an invoke body

    def test_invoke_clamps_the_names_the_body_already_has(self):
        for model in MODELS:
            cap = bp.out_cap(model)
            for op in INVOKE:
                for name in ("max_tokens", "max_completion_tokens"):
                    with self.subTest(model=model, op=op, name=name):
                        out = shaped(model, op, {name: BIG})
                        self.assertEqual(out, {name: cap})  # one name only: the other is not added
                with self.subTest(model=model, op=op, name="nova inferenceConfig"):
                    out = shaped(model, op, {"inferenceConfig": {"max_new_tokens": BIG}})
                    self.assertEqual(out["inferenceConfig"], {"max_new_tokens": cap})
                    out = shaped(model, op, {"inferenceConfig": {"maxTokens": BIG}})
                    self.assertEqual(out["inferenceConfig"], {"maxTokens": cap})

    def test_nova_invoke_never_gets_a_foreign_field(self):
        for model in (NOVA, NOVA2):
            for op in INVOKE:
                raw = j({"schemaVersion": "messages-v1", "messages": [], "inferenceConfig": {"temperature": 0.1}})
                self.assertIs(bp.shape_body(model, op, raw), raw)

    def test_a_small_value_is_byte_for_byte_in_every_cell(self):
        for model in MODELS:
            for op in CONVERSE:
                raw = b'{ "inferenceConfig": { "maxTokens": 100 } }'
                self.assertIs(bp.shape_body(model, op, raw), raw)
            for op in INVOKE:
                raw = b'{ "max_tokens": 100 }'
                self.assertIs(bp.shape_body(model, op, raw), raw)

    def test_families(self):
        self.assertEqual([bp.family(m) for m in MODELS], ["openai", "openai", "qwen", "qwen", "minimax", "nova", "nova"])
        self.assertEqual(bp.family("meta.llama"), "other")
        self.assertEqual(bp.family(None), "other")
        raw = j({"messages": []})
        self.assertEqual(json.loads(bp.shape_body("meta.llama", "invoke", raw)), {"messages": []})  # a family with no settled field is left alone


class GptOssConverseTests(unittest.TestCase):
    def test_stop_sequences_are_dropped_for_gpt_oss_only(self):
        for model in (GPT, GPT120):
            for op in CONVERSE:
                with self.subTest(model=model, op=op):
                    out = shaped(model, op, {"inferenceConfig": {"maxTokens": 100, "stopSequences": ["x"], "temperature": 0.1}})
                    self.assertEqual(out["inferenceConfig"], {"maxTokens": 100, "temperature": 0.1})
                    out = shaped(model, op, {"inferenceConfig": {"maxTokens": 100, "stopSequences": []}})
                    self.assertEqual(out["inferenceConfig"], {"maxTokens": 100})
        for model in (QWEN, MINI, NOVA):
            out = shaped(model, "converse", {"inferenceConfig": {"maxTokens": 100, "stopSequences": ["x"]}})
            self.assertEqual(out["inferenceConfig"], {"maxTokens": 100, "stopSequences": ["x"]})

    def test_nothing_else_is_dropped(self):
        body = {"messages": [], "system": [{"text": "s"}], "toolConfig": {"tools": []}, "additionalModelRequestFields": {"a": 1},
                "inferenceConfig": {"maxTokens": 100, "topP": 0.5}}
        self.assertEqual(shaped(GPT, "converse", body), body)

    def test_max_tokens_under_16_is_raised_for_openai_only(self):
        self.assertEqual(shaped(GPT, "converse", {"inferenceConfig": {"maxTokens": 5}})["inferenceConfig"]["maxTokens"], 16)
        self.assertEqual(shaped(GPT, "converse", {"inferenceConfig": {"maxTokens": 16}})["inferenceConfig"]["maxTokens"], 16)
        self.assertEqual(shaped(QWEN, "converse", {"inferenceConfig": {"maxTokens": 5}})["inferenceConfig"]["maxTokens"], 5)

    def test_gpt_oss_converse_without_the_refused_fields_is_byte_for_byte(self):
        raw = b'{ "messages": [], "inferenceConfig": { "maxTokens": 8192 } }'
        self.assertIs(bp.shape_body(GPT, "converse", raw), raw)


if __name__ == "__main__":
    unittest.main()
