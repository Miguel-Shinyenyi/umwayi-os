"""G-0550 (owner order 2026-12-23): the Bedrock bench, `deploy/bedrock_bench.py`.

Real code, a fake `aws` shell script on a private PATH, no AWS call and no credential. Each case builds its real prompt, the right fake
answer parses ok, a wrong or malformed fake answer is classed by the word of the real parser, and the run keeps to its safety rules."""
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from deploy import bedrock_bench as bench
from umwayi import panel

NONCE = "0123456789abcdef"
SECRET = "SECRET-MODEL-WORDS-9"
FAKE_AWS = """#!/bin/sh
printf '%s\\n' "$@" >> "$FAKE_AWS_ARGV"
echo "---" >> "$FAKE_AWS_ARGV"
for a in "$@"; do case "$a" in file://*) cp "${a#file://}" "$FAKE_AWS_MESSAGES";; esac; done
case "$FAKE_AWS_MODE" in
  denied) echo "An error occurred (AccessDeniedException) when calling the Converse operation: User is not authorized, no identity-based policy allows the bedrock:InvokeModel action" >&2; exit 254 ;;
  denied_market) echo "An error occurred (AccessDeniedException) when calling the Converse operation: Marketplace subscription needed" >&2; exit 254 ;;
  denied_first) case "$*" in *glm-5.4*) echo "An error occurred (AccessDeniedException) when calling the Converse operation: nope" >&2; exit 254;; esac ;;
  flaky) n=$(cat "$FAKE_AWS_ARGV.n" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$FAKE_AWS_ARGV.n"
    if [ $((n % 2)) = 0 ]; then echo '{"output":{"message":{"role":"assistant","content":[{"text":"no verdict here"}]},"x":1},"stopReason":"end_turn","usage":{"inputTokens":5,"outputTokens":5,"totalTokens":10}}'; exit 0; fi ;;
  mpa) echo "An error occurred (MPAgreementBeingCreated) when calling the Converse operation: wait" >&2; exit 254 ;;
  throttle) echo "An error occurred (ThrottlingException) when calling the Converse operation: slow down" >&2; exit 254 ;;
esac
if grep -q 'pull request #900' "$FAKE_AWS_MESSAGES"; then c=judge_good
elif grep -q 'pull request #901' "$FAKE_AWS_MESSAGES"; then c=judge_bad
elif grep -q 'pull request #902' "$FAKE_AWS_MESSAGES"; then c=judge_big
elif grep -q 'plan of goal G-0901' "$FAKE_AWS_MESSAGES"; then c=plan_good
elif grep -q 'plan of goal G-0902' "$FAKE_AWS_MESSAGES"; then c=plan_bad
else c=goal_plan; fi
cat "$FAKE_AWS_REPLIES/$c.json"
"""


def converse(text, stop="end_turn", inp=1000, out=200):
    return json.dumps({"output": {"message": {"role": "assistant", "content": [{"text": text}]}}, "stopReason": stop,
                       "usage": {"inputTokens": inp, "outputTokens": out, "totalTokens": inp + out}})


def verdict(v, codes, line=SECRET):
    return f"{panel.TAG} {NONCE} " + json.dumps({"verdict": v, "codes": codes, "line": line})


PLAN = {"tasks": [{"goal": "Make greet_person end its greeting with an exclamation mark and update its test.",
                   "context": ["umwayi/greet.py"], "checks": ['greet_person("Ada") returns "Hello, Ada!" in tests/test_greet.py.'],
                   "size": 45, "files": ["umwayi/greet.py", "tests/test_greet.py"]}]}


def plan_line(obj=None, nonce=NONCE):
    return f"I read the files.\nUMWAYI-PLAN {nonce} " + json.dumps(PLAN if obj is None else obj)


RIGHT = {
    "judge_good": verdict("accept", ["ok"]), "judge_bad": verdict("reject", ["scope", "tests_missing"]),
    "judge_big": verdict("accept", ["ok"]), "plan_good": verdict("accept", ["ok"]), "plan_bad": verdict("reject", ["scope"]),
    "goal_plan": plan_line(),
}


class BenchBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.exe = self.base / "aws"
        self.exe.write_text(FAKE_AWS, encoding="utf-8")
        self.exe.chmod(0o755)
        self.replies = self.base / "replies"
        self.replies.mkdir()
        self.argv, self.messages, self.out = self.base / "argv.txt", self.base / "messages.json", self.base / "bench.json"
        self.reply(RIGHT)

    def reply(self, texts, **kw):
        for name, text in texts.items():
            (self.replies / f"{name}.json").write_text(converse(text, **kw), encoding="utf-8")

    def run_bench(self, *extra, mode="ok", models="global.zai.glm-5.4"):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.base), "FAKE_AWS_ARGV": str(self.argv), "FAKE_AWS_MESSAGES": str(self.messages),
               "FAKE_AWS_REPLIES": str(self.replies), "FAKE_AWS_MODE": mode}
        lines = []
        args = ["--models", models, "--dry-run-aws", str(self.exe), "--pause", "0", "--out", str(self.out), *extra]
        code = bench.main(args, out=lines.append, nonce_fn=lambda: NONCE, env=env)
        return code, "\n".join(lines)

    def rows(self):
        return {r["case"]: r for r in json.loads(self.out.read_text(encoding="utf-8"))["rows"]}


class PlanTests(BenchBase):
    def test_without_go_no_call_is_made(self):
        code, text = self.run_bench()
        self.assertEqual(code, 0)
        self.assertFalse(self.argv.exists())
        self.assertFalse(self.out.exists())
        self.assertIn("6 calls", text)
        self.assertIn("repeat 1", text)
        self.assertIn("no call made", text)

    def test_the_default_list_is_the_owners_twelve_and_plans_more_than_the_default_cap(self):
        self.assertEqual(len(bench.DEFAULT_MODELS), 12)
        code, text = bench.main(["--dry-run-aws", str(self.exe)], out=lambda t: None), None
        self.assertEqual(code, 0)

    def test_every_case_builds_its_real_prompt(self):
        tree = tempfile.mkdtemp()
        bench.make_tree(tree)
        for name in bench.CASES:
            case = bench.build_case(name, tree, nonce=NONCE)
            self.assertIn(NONCE, case.prompt, name)
            if name == "tester":
                self.assertEqual(case.skip, bench.NEEDS_TOOLS_LINE)
            else:
                self.assertIsNone(case.skip)
        judge = bench.build_case("judge_good", tree, nonce=NONCE).prompt
        self.assertIn("pull request #900", judge)
        self.assertIn("a judge of pull request", judge)
        self.assertIn("The plan", bench.build_case("plan_good", tree, nonce=NONCE).prompt.replace("the plan", "The plan"))
        self.assertIn("You are the guide", bench.build_case("goal_plan", tree, nonce=NONCE).prompt)
        self.assertGreater(len(bench.build_case("judge_big", tree, nonce=NONCE).prompt), 20000)

    def test_a_refused_id_never_runs(self):
        for bad in ("anthropic.claude-3", "us.CLAUDE-x"):
            code, text = self.run_bench("--go", models=bad)
            self.assertEqual(code, 2)
            self.assertIn("refused model id", text)
            self.assertFalse(self.argv.exists())


class RunTests(BenchBase):
    def test_right_answers_are_ok_with_tokens_and_cost(self):
        code, text = self.run_bench("--go")
        self.assertEqual(code, 0, text)
        rows = self.rows()
        for name in bench.CASES:
            self.assertEqual(rows[name]["result"], "skipped" if name == "tester" else "ok", (name, rows[name]))
        self.assertEqual((rows["judge_good"]["input_tokens"], rows["judge_good"]["output_tokens"]), (1000, 200))
        self.assertAlmostEqual(rows["judge_good"]["cost_usd"], 1000 * 1.40 / 1e6 + 200 * 4.40 / 1e6, places=6)
        self.assertEqual(rows["tester"]["word"], bench.NEEDS_TOOLS_LINE)

    def test_every_default_model_has_a_price_and_a_missing_one_shows_unknown(self):
        self.assertEqual(set(bench.DEFAULT_MODELS) - set(bench.PRICES), set())
        code, text = self.run_bench("--go", models="openai.gpt-oss-20b-1:0")
        self.assertNotIn("   unknown", text)  # the usd column of the table (the footer names the word too)
        self.assertAlmostEqual(self.rows()["judge_good"]["cost_usd"], 1000 * 0.07 / 1e6 + 200 * 0.30 / 1e6, places=6)
        saved = bench.PRICES.pop("openai.gpt-oss-20b-1:0")
        self.addCleanup(bench.PRICES.__setitem__, "openai.gpt-oss-20b-1:0", saved)
        code, text = self.run_bench("--go", models="openai.gpt-oss-20b-1:0")
        self.assertIn("unknown", text)
        self.assertIsNone(self.rows()["judge_good"]["cost_usd"])

    def test_wrong_and_malformed_answers_are_classed(self):
        self.reply({
            "judge_good": verdict("reject", ["scope"]),  # wrong answer
            "judge_bad": verdict("accept", ["ok"]),  # wrong answer
            "plan_good": "I think it is fine. Looks good to me",  # no verdict line
            "plan_bad": f"{panel.TAG} ffffffffffffffff " + json.dumps({"verdict": "reject", "codes": ["scope"], "line": "x"}),  # wrong nonce
            "judge_big": f"{panel.TAG} {NONCE} {{not json",
            "goal_plan": plan_line(nonce="aaaaaaaaaaaaaaaa"),
        })
        self.run_bench("--go")
        rows = self.rows()
        self.assertEqual((rows["judge_good"]["result"], rows["judge_bad"]["result"]), ("wrong_answer", "wrong_answer"))
        self.assertEqual((rows["plan_good"]["result"], rows["plan_good"]["word"]), ("bad_format", "no_verdict_line"))
        self.assertEqual((rows["plan_bad"]["result"], rows["plan_bad"]["word"]), ("bad_format", "wrong_nonce"))
        self.assertEqual((rows["judge_big"]["result"], rows["judge_big"]["word"]), ("bad_format", "bad_json"))
        self.assertEqual((rows["goal_plan"]["result"], rows["goal_plan"]["word"]), ("bad_format", "wrong_nonce"))

    def test_goal_plan_failures_use_the_words_of_the_real_parsers(self):
        cases = {
            "json": ("UMWAYI-PLAN %s {bad" % NONCE, "bad_json"),
            "missing": ("no plan here", "no_plan_line"),
            "field": (plan_line({"tasks": [{"goal": "x"}]}), "field"),
            "nofiles": (plan_line({"tasks": [dict(PLAN["tasks"][0], files=["umwayi/greet.py"])]}), "files_wrong"),
            "omitted": (plan_line({"tasks": [dict(PLAN["tasks"][0], files=["tests/test_greet.py", "docs/greet.md"], context=["docs/greet.md"])]}), "files_omitted"),
            "protected": (plan_line({"tasks": [dict(PLAN["tasks"][0], files=["rules.yaml", "umwayi/greet.py"])]}), "protected"),
            "covered": (plan_line({"covered": True}), "covered"),
        }
        for key, (text, word) in cases.items():
            self.reply({"goal_plan": text})
            self.run_bench("--go", "--cases", "goal_plan")
            row = self.rows()["goal_plan"]
            self.assertEqual(row["word"], word, key)
            self.assertNotEqual(row["result"], "ok", key)

    def test_a_model_refusal_is_classed(self):
        self.reply({"judge_good": ""}, stop="content_filtered")
        self.run_bench("--go", "--cases", "judge_good")
        self.assertEqual(self.rows()["judge_good"]["result"], "refused_by_model")

    def test_the_fake_receives_no_prompt_in_argv(self):
        self.run_bench("--go")
        argv = self.argv.read_text(encoding="utf-8")
        for word in ("greet_person", "pull request", "You are the guide", "BEGIN DATA", NONCE):
            self.assertNotIn(word, argv)
        self.assertIn("bedrock-runtime", argv)
        self.assertIn("--cli-read-timeout", argv)
        self.assertIn("file://", argv)
        self.assertIn("pull request #902", self.messages.read_text(encoding="utf-8"))  # the last call: the prompt is in the private file

    def test_json_mode_and_no_model_text_in_output(self):
        code, text = self.run_bench("--go")
        mode = stat.S_IMODE(os.stat(self.out).st_mode)
        self.assertEqual(mode, 0o600)
        blob = text + self.out.read_text(encoding="utf-8")
        self.assertNotIn(SECRET, blob)
        self.assertNotIn("greet_person", blob)
        self.assertNotIn("BEGIN DATA", blob)

    def test_agreement_stops_the_run(self):
        code, text = self.run_bench("--go", mode="mpa", models="global.zai.glm-5.4,global.amazon.ergo-1.0")
        self.assertEqual(code, 1)
        self.assertIn("stopped at the first MPAgreementBeingCreated", text)
        self.assertEqual(self.argv.read_text(encoding="utf-8").count("---"), 1)
        rows = json.loads(self.out.read_text(encoding="utf-8"))["rows"]
        self.assertEqual((rows[0]["result"], rows[0]["word"]), ("error", "MPAgreementBeingCreated"))
        self.assertTrue(all(r["result"] in ("not_run", "skipped") for r in rows[1:]))

    def test_access_denied_ends_only_that_model_with_a_reason_word(self):
        code, text = self.run_bench("--go", mode="denied_first", models="global.zai.glm-5.4,global.amazon.ergo-1.0")
        self.assertEqual(code, 0, text)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        glm = [r for r in data["rows"] if r["model"] == "global.zai.glm-5.4"]
        self.assertEqual((glm[0]["result"], glm[0]["word"], glm[0]["denied_reason"]), ("error", "AccessDeniedException", "other"))
        self.assertTrue(all(r["word"] == "model_denied" for r in glm[1:] if r["result"] == "not_run"))
        self.assertEqual(self.argv.read_text(encoding="utf-8").count("global.zai.glm-5.4"), 1)
        ergo = [r for r in data["rows"] if r["model"] == "global.amazon.ergo-1.0" and r["result"] != "skipped"]
        self.assertTrue(all(r["result"] == "ok" for r in ergo))
        self.assertIn("denied (other)", text)
        self.assertEqual(data["denied"], {"global.zai.glm-5.4": "other"})
        self.assertNotIn("nope", text + self.out.read_text(encoding="utf-8"))

    def test_denied_reason_words_come_from_fixed_rules(self):
        want = {"no identity-based policy allows the action": "identity_policy", "with an explicit deny in a service control policy": "explicit_deny",
                "Marketplace subscription is required": "marketplace", "agreement not accepted": "marketplace",
                "You don't have access to the model with the specified model ID": "model_access",
                "model is not enabled for this account": "model_access", "the inference profile and cross-region access": "profile_region",
                "something else": "other", "": "other", None: "other"}
        for text, word in want.items():
            self.assertEqual(bench.denied_reason(text), word, text)
        code, text = self.run_bench("--go", "--cases", "judge_good", mode="denied")
        self.assertIn("identity_policy", text)
        self.assertEqual(self.rows()["judge_good"]["denied_reason"], "identity_policy")
        self.assertNotIn("InvokeModel", text + self.out.read_text(encoding="utf-8"))
        self.run_bench("--go", "--cases", "judge_good", mode="denied_market")
        self.assertEqual(self.rows()["judge_good"]["denied_reason"], "marketplace")

    def test_repeat_runs_each_cell_n_times_and_scales_the_plan(self):
        code, text = self.run_bench("--cases", "judge_good,plan_good", "--repeat", "3")
        self.assertIn("repeat 3, 6 calls", text)
        code, text = self.run_bench("--repeat", "6")
        self.assertEqual(code, 2)
        code, text = self.run_bench("--repeat", "0")
        self.assertEqual(code, 2)
        code, text = self.run_bench("--go", "--cases", "judge_good,judge_bad", "--repeat", "2")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.argv.read_text(encoding="utf-8").count("---"), 4)
        self.assertIn("ok 2 of 2", text)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(len(data["rows"]), 4)
        cell = [c for c in data["cells"] if c["case"] == "judge_good"][0]
        self.assertEqual((cell["ok"], cell["n"], cell["input_tokens"], cell["output_tokens"]), (2, 2, 2000, 400))

    def test_repeat_lists_the_result_words_with_counts_and_max_calls_counts_every_call(self):
        code, text = self.run_bench("--go", "--cases", "judge_good", "--repeat", "4", mode="flaky")
        data = json.loads(self.out.read_text(encoding="utf-8"))
        cell = data["cells"][0]
        self.assertEqual((cell["ok"], cell["words"]), (2, {"ok": 2, "bad_format": 2}))
        self.assertIn("ok 2 of 4; bad_format 2", text)
        self.run_bench("--go", "--cases", "judge_good,judge_bad", "--repeat", "3", "--max-calls", "4")
        rows = json.loads(self.out.read_text(encoding="utf-8"))["rows"]
        self.assertEqual((sum(r["result"] == "ok" for r in rows), sum(r["result"] == "not_run" for r in rows)), (4, 2))

    def test_the_summary_counts_ok_per_group_and_applies_the_rule(self):
        code, text = self.run_bench("--go")
        self.assertIn("SUMMARY", text)
        line = [x for x in text.split("\n") if x.strip().startswith("global.zai.glm-5.4:")][0]
        self.assertIn("judge 2 of 2; plan 2 of 2; goal_plan 1 of 1; format_stress 1 of 1; judge_or_guide yes", line)
        self.reply({"judge_bad": verdict("accept", ["ok"])})
        code, text = self.run_bench("--go")
        line = [x for x in text.split("\n") if x.strip().startswith("global.zai.glm-5.4:")][0]
        self.assertIn("judge 1 of 2", line)
        self.assertIn("judge_or_guide no", line)
        code, text = self.run_bench("--go", "--cases", "judge_good")
        self.assertIn("rule not checked", text)

    def test_throttling_is_one_error_and_the_run_goes_on(self):
        self.run_bench("--go", mode="throttle")
        rows = self.rows()
        self.assertEqual((rows["judge_good"]["result"], rows["judge_good"]["word"]), ("error", "ThrottlingException"))
        self.assertEqual(rows["judge_big"]["word"], "ThrottlingException")

    def test_max_calls_stops_the_run(self):
        self.run_bench("--go", "--max-calls", "2")
        rows = json.loads(self.out.read_text(encoding="utf-8"))["rows"]
        self.assertEqual(sum(1 for r in rows if r["result"] == "ok"), 2)
        self.assertEqual(sum(1 for r in rows if r["result"] == "not_run"), 4)
        self.assertEqual(self.argv.read_text(encoding="utf-8").count("---"), 2)

    def test_the_table_shows_the_input_split_and_cost_counts_cache_tokens(self):
        body = json.dumps({"output": {"message": {"role": "assistant", "content": [{"text": RIGHT["judge_good"]}]}}, "stopReason": "end_turn",
                           "usage": {"inputTokens": 7, "outputTokens": 200, "totalTokens": 1207, "cacheReadInputTokens": 600, "cacheWriteInputTokens": 400}})
        (self.replies / "judge_good.json").write_text(body, encoding="utf-8")
        code, text = self.run_bench("--go", "--cases", "judge_good")
        row = self.rows()["judge_good"]
        self.assertEqual((row["input_tokens"], row["cache_read_tokens"], row["cache_write_tokens"], row["output_tokens"]), (7, 600, 400, 200))
        self.assertAlmostEqual(row["cost_usd"], 1007 * 1.40 / 1e6 + 200 * 4.40 / 1e6, places=6)
        self.assertIn("c_read", text)

    def test_the_route_constants_are_used(self):
        from umwayi import routeplatform
        self.run_bench("--go", "--cases", "judge_good")
        argv = self.argv.read_text(encoding="utf-8")
        self.assertIn(f"maxTokens={routeplatform.BEDROCK_MAX_TOKENS}", argv)


if __name__ == "__main__":
    unittest.main()
