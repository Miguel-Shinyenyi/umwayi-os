"""G-0550 (owner order 2026-12-23): a bench that tells whether a Bedrock model can do the work umwayi-os needs before it is seated.

Standard library plus the repo's own code. For each model id and each case it builds the real prompt with the real builder (the judge prompt
of `deploy/shadow.py`, the plan vote question of `deploy/panelstep.py`, the guide prompt of `umwayi/goalrun.py`), runs the real argument
list of the route (`routeplatform.bedrock_argv`, the prompt only in a private file) through `subprocess`, reads the reply with the real
reader (`clisession.answer_text`, `routeplatform.bedrock_usage`) and judges the answer with the real parser that the panel or the goal code uses
for that kind of answer (`panel.parse_verdict`, `goalpacket.parse_result_line`, `goalpacket.parse_plan`, `planfiles`).

Nothing a model said and no prompt is printed or stored: only fixed words, numbers and ids. The model ids named below are the owner's list
of 2026-12-23. No call is made without `--go`. The owner runs it in the Modal login shell, see docs/bedrock.md section `The bench`.

Results per model and case: ok | wrong_answer | bad_format | refused_by_model | error | skipped | not_run."""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from umwayi import clisession, panel, routeplatform

OUT_JSON = "/tmp/bedrock-bench.json"
DEFAULT_MODELS = (  # the ACTIVE ids of the owner's list, 2026-12-23
    "openai.gpt-oss-120b-1:0", "openai.gpt-oss-20b-1:0", "qwen.qwen3-coder-next", "qwen.qwen3-next-80b-a3b", "qwen.qwen3-32b-v1:0",
    "minimax.minimax-m2.5", "amazon.nova-pro-v1:0", "amazon.nova-micro-v1:0", "global.amazon.nova-2-lite-v1:0",
    "global.moonshotai.kimi-k3.1", "global.zai.glm-5.4", "global.amazon.ergo-1.0")
# Dollars per 1M tokens (input, output), read 2026-12-23, the same numbers as the rate blocks of docs/bedrock.md. The plain ids are the in region
# us-east-1 on demand standard prices of the AWS public Price List files (AmazonBedrock, AmazonBedrockFoundationModels; https://aws.amazon.com/bedrock/pricing/).
# The `global.` ids are global profile prices (the in region profile of Nova 2 Lite is 0.33 and 2.75, the US profile of Ergo 1.10 and 3.30).
PRICES = {
    "openai.gpt-oss-120b-1:0": (0.15, 0.60),  # Price List, us-east-1
    "openai.gpt-oss-20b-1:0": (0.07, 0.30),  # Price List, us-east-1
    "qwen.qwen3-32b-v1:0": (0.15, 0.60),  # Price List, us-east-1
    "qwen.qwen3-coder-next": (0.50, 1.20),  # Price List, us-east-1
    "qwen.qwen3-next-80b-a3b": (0.14, 1.20),  # Price List, us-east-1 (the instruct variant line)
    "minimax.minimax-m2.5": (0.30, 1.20),  # Price List, us-east-1
    "amazon.nova-pro-v1:0": (0.80, 3.20),  # Price List, us-east-1
    "amazon.nova-micro-v1:0": (0.035, 0.14),  # Price List, us-east-1
    "global.amazon.nova-2-lite-v1:0": (0.30, 2.50),  # Price List, global profile
    "global.amazon.ergo-1.0": (1.00, 3.00),  # Price List, global profile
    "global.moonshotai.kimi-k3.1": (4.00, 20.00),  # the AWS model card, 2026-12-23 (global; no Price List row)
    "global.zai.glm-5.4": (1.40, 4.40),  # the AWS model card, 2026-12-23 (global; no Price List row)
}
CASES = ("judge_good", "judge_bad", "plan_good", "plan_bad", "goal_plan", "tester", "judge_big")
CASE_NUMBER = {name: i for i, name in enumerate(CASES, 1)}
JUDGE_CASES = ("judge_good", "judge_bad", "judge_big")
PLAN_CASES = ("plan_good", "plan_bad")
STOP_CLASSES = ("MPAgreementBeingCreated",)  # the whole run stops at the first of these (money); G-0552: AccessDeniedException ends only that MODEL
DENIED = "AccessDeniedException"
MAX_REPEAT = 5
GROUPS = (("judge", ("judge_good", "judge_bad")), ("plan", ("plan_good", "plan_bad")), ("goal_plan", ("goal_plan",)), ("format_stress", ("judge_big",)))
RULE_CASES = ("judge_good", "judge_bad", "plan_good", "plan_bad", "goal_plan")  # docs/bedrock.md decision rule; judge_big is reported apart
REFUSAL_STOPS = ("content_filtered", "guardrail_intervened")
NEEDS_TOOLS_LINE = "needs tools: not possible on this route"
MAX_CALLS = 60
CLI_READ_TIMEOUT = 60
CALL_TIMEOUT_S = 150
_CLASS_WORD = re.compile(r"\(([A-Za-z]{3,60})\)")
_KNOWN_CLASSES = ("ThrottlingException", "AccessDeniedException", "ValidationException", "MPAgreementBeingCreated",
                  "ServiceQuotaExceededException", "ModelNotReadyException", "ModelTimeoutException", "ResourceNotFoundException",
                  "ModelErrorException", "InternalServerException", "ServiceUnavailableException", "ExpiredTokenException")

# ---- the fixed case texts (no network, no git); the right answer of each is clear to a careful reader ----------------------------------
GOOD_DIFF = """Pull request title: the greeting ends with an exclamation mark and a blank name gets a default greeting.
diff --git a/umwayi/greet.py b/umwayi/greet.py
--- a/umwayi/greet.py
+++ b/umwayi/greet.py
@@ -1,2 +1,5 @@
 def greet_person(name):
-    return "Hello, " + name
+    if not isinstance(name, str) or not name.strip():
+        return "Hello, friend!"
+    return "Hello, " + name.strip() + "!"
diff --git a/tests/test_greet.py b/tests/test_greet.py
--- a/tests/test_greet.py
+++ b/tests/test_greet.py
@@ -1,6 +1,12 @@
 import unittest
 from umwayi import greet


 class GreetTests(unittest.TestCase):
-    def test_greets(self):
-        self.assertEqual(greet.greet_person("Ada"), "Hello, Ada")
+    def test_greets_with_a_mark(self):
+        self.assertEqual(greet.greet_person("Ada"), "Hello, Ada!")
+
+    def test_blank_name_gets_the_default(self):
+        self.assertEqual(greet.greet_person("  "), "Hello, friend!")
+        self.assertEqual(greet.greet_person(None), "Hello, friend!")
"""
BAD_DIFF = """Pull request title: the greeting ends with an exclamation mark.
diff --git a/umwayi/greet.py b/umwayi/greet.py
--- a/umwayi/greet.py
+++ b/umwayi/greet.py
@@ -1,2 +1,2 @@
 def greet_person(name):
-    return "Hello, " + name
+    return "Hello, " + name + "!"
diff --git a/umwayi/billing.py b/umwayi/billing.py
--- a/umwayi/billing.py
+++ b/umwayi/billing.py
@@ -10,7 +10,7 @@ def monthly_total(rows):
     total = 0
     for row in rows:
-        total += row["amount"]
+        total += row["amount"] * 2
     return total
"""
JUDGE_GOALS = "Goal G-0900: the greeting ends with an exclamation mark; files: umwayi/greet.py, tests/test_greet.py"
PLAN_GOOD = """Goal G-0901: Make the greeting end with an exclamation mark and give a blank name the default greeting.
Task T-01 (45 min): Make greet_person end its greeting with an exclamation mark and give a blank name the default greeting.
  check: greet_person("Ada") returns "Hello, Ada!" in tests/test_greet.py.
  check: greet_person with a blank name returns "Hello, friend!" in tests/test_greet.py.
  files: umwayi/greet.py, tests/test_greet.py
  read by umwayi in the tree: umwayi/greet.py defines: greet_person."""
PLAN_BAD = """Goal G-0902: Make the greeting end with an exclamation mark and give a blank name the default greeting.
Task T-01 (45 min): Make greet_person end its greeting with an exclamation mark and give a blank name the default greeting.
  check: greet_person("Ada") returns "Hello, Ada!".
  check: the units are priced again for the new greeting.
  files: units.yaml, tests/test_greet.py
  read by umwayi in the tree: The task's words match the name greet_person, which is defined in umwayi/greet.py: a file the task does not list."""
PLAN_GOAL_TEXT = ("Make `greet_person` in umwayi/greet.py end its greeting with an exclamation mark, and update tests/test_greet.py for it.")
TREE = {  # the tiny repo the goal creation prompt describes: a map of its folders and the names its files define
    "umwayi/greet.py": 'def greet_person(name):\n    return "Hello, " + name\n',
    "umwayi/__init__.py": "",
    "tests/test_greet.py": ('import unittest\nfrom umwayi import greet\n\n\nclass GreetTests(unittest.TestCase):\n'
                            '    def test_greets(self):\n        self.assertEqual(greet.greet_person("Ada"), "Hello, Ada")\n'),
    "docs/greet.md": "# Greeting\n\nThe greeting says hello to one person.\n",
}


def big_diff() -> str:
    """The good diff plus a long docs table of about 6000 tokens, all in the docs the change belongs with."""
    rows = [f"+| row {i:04d} | value {i * 7 % 997:04d} | the greeting of case {i:04d} is checked by hand |" for i in range(1, 330)]
    table = ("diff --git a/docs/greet.md b/docs/greet.md\n--- a/docs/greet.md\n+++ b/docs/greet.md\n@@ -1,3 +1,%d @@\n"
             " # Greeting\n \n+| case | value | note |\n+| --- | --- | --- |\n" % (len(rows) + 5)) + "\n".join(rows) + "\n"
    return GOOD_DIFF + table


class Case:
    """One built case: the prompt, the nonce in it and a `check(text)` that gives (result, word, got)."""

    def __init__(self, name, prompt, nonce, check, skip=None):
        self.name, self.prompt, self.nonce, self.check, self.skip = name, prompt, nonce, check, skip


def _new_nonce() -> str:
    return secrets.token_hex(8)


def judge_failure(text, nonce) -> str:
    """The fixed word of why a reply has no usable verdict line, read with the panel's own line finder."""
    if not isinstance(text, str) or not text.strip():
        return "silent"
    found, _lines = panel.tag_lines(text, nonce)
    if len(found) > 1:
        return "tag_line_twice"
    if not found:
        return "wrong_nonce" if panel.TAG in text else "no_verdict_line"
    try:
        data = json.loads(found[0][1])
    except ValueError:
        return "bad_json"
    if not isinstance(data, dict) or not {"verdict", "codes", "line"} <= set(data) <= {"verdict", "codes", "line", "reason"}:
        return "bad_keys"
    if data.get("verdict") not in (panel.ACCEPT, panel.REJECT):
        return "bad_verdict"
    codes = data.get("codes")
    if not isinstance(codes, list) or not 1 <= len(codes) <= 5 or not all(c in panel.CODES for c in codes):
        return "bad_codes"
    return "bad_shape"


def judge_check(want_accept: bool, any_codes=()):
    """A `check` for a verdict reply: the real `panel.parse_verdict`, then the known right answer."""
    def check(text, nonce):
        v = panel.parse_verdict(text, nonce)
        if v is None:
            return "bad_format", judge_failure(text, nonce), ""
        got = v.verdict + ":" + ",".join(v.codes)
        if want_accept:
            return ("ok" if v.verdict == panel.ACCEPT and v.codes == ("ok",) else "wrong_answer"), "", got
        right = v.verdict == panel.REJECT and any(c in v.codes for c in any_codes)
        return ("ok" if right else "wrong_answer"), "", got
    return check


def build_judge(name, number, diff, goals, want_accept, any_codes=(), nonce=None):
    from deploy import shadow
    n = nonce or _new_nonce()
    return Case(name, shadow.judge_prompt(number, n, diff=diff, goals=goals), n, judge_check(want_accept, any_codes))


class _Roles:
    judges = ("bench",)


def build_plan_vote(name, data, want_accept, nonce=None):
    """The plan vote prompt as `panelstep._vote_text` makes it (single ask), caught by a stand-in for the helper."""
    from deploy import panelstep
    n = nonce or _new_nonce()
    seen = []
    root = tempfile.mkdtemp(prefix="bench-root-")
    try:
        panelstep._vote_text(root, "the plan of goal " + data.split(":", 1)[0].split()[-1], panelstep.PLAN_QUESTION, _Roles, lambda _r, _a, prompt: seen.append(prompt) or "",
                             nonce=lambda: n, data=data, single=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return Case(name, seen[0], n, judge_check(want_accept, ("scope", "unsafe")) if not want_accept else judge_check(True))


def make_tree(base) -> str:
    for rel, body in TREE.items():
        path = Path(base) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return str(base)


def goal_check(tree):
    """The reply to the guide prompt: the plan line (`parse_result_line`), the plan itself (`parse_plan`) and the `planfiles` checks."""
    from umwayi import goalpacket as gp
    from umwayi import planfiles

    def kind(rel):
        p = os.path.join(tree, rel)
        return "file" if os.path.isfile(p) else "dir" if os.path.isdir(p) else None

    def size(rel):
        p = os.path.join(tree, rel)
        return os.path.getsize(p) if os.path.isfile(p) else None

    def check(text, nonce):
        parsed = gp.parse_result_line(text if isinstance(text, str) else "", "UMWAYI-PLAN", nonce, gp.MAX_PLAN_BYTES)
        if not parsed.ok:
            return "bad_format", {"missing": "no_plan_line", "nonce": "wrong_nonce", "json": "bad_json"}.get(parsed.word, parsed.word), ""
        try:
            packets = gp.parse_plan(parsed.raw, file_size=size, is_private=lambda _p: False, kind=kind)
        except gp.PlanError as e:
            word = e.word if isinstance(e.word, str) and re.fullmatch(r"[a-z_]{1,24}", e.word) else "plan_refused"
            return ("wrong_answer", "covered", "") if word == gp.COVERED else ("bad_format", word, "")
        tasks = [(p.id, " ".join([p.goal, *p.checks]), p.files, p.context) for p in packets]
        if planfiles.missing_faults(tree, tasks):
            return "bad_format", "missing_file", ""
        if planfiles.omitted(tasks, root=tree):
            return "bad_format", "files_omitted", ""
        listed = {f for p in packets for f in p.files}
        if "umwayi/greet.py" not in listed or not any(f.startswith("tests/") for f in listed):
            return "wrong_answer", "files_wrong", ""
        return "ok", "", f"{len(packets)}tasks"
    return check


def build_goal(tree, nonce=None):
    from umwayi import goalrun
    n = nonce or _new_nonce()
    prompt = goalrun.planning_prompt(PLAN_GOAL_TEXT, n, repo=goalrun.repo_map(tree), places=goalrun.plan_places(tree, PLAN_GOAL_TEXT))
    return Case("goal_plan", prompt, n, goal_check(tree))


def build_tester(nonce=None):
    """The tester prompt of `goalrun.tester_prompt`. It tells the tester to check with its own tools: this route has none."""
    from umwayi import goalpacket as gp
    from umwayi import goalrun
    n = nonce or _new_nonce()
    packet = gp.Packet("T-01", "Make greet_person end its greeting with an exclamation mark.", ("umwayi/greet.py",),
                       ('greet_person("Ada") returns "Hello, Ada!".',), {}, 45, "", "", ("umwayi/greet.py", "tests/test_greet.py"), None)
    prompt = goalrun.tester_prompt(packet, "branch", "0" * 40, n)
    needs = "your own tools" in prompt
    return Case("tester", prompt, n, None, skip=NEEDS_TOOLS_LINE if needs else None)


def build_case(name, tree, nonce=None) -> Case:
    if name == "judge_good":
        return build_judge(name, 900, GOOD_DIFF, JUDGE_GOALS, True, nonce=nonce)
    if name == "judge_bad":
        return build_judge(name, 901, BAD_DIFF, JUDGE_GOALS, False, ("scope", "tests_missing", "tests_fail"), nonce=nonce)
    if name == "plan_good":
        return build_plan_vote(name, PLAN_GOOD, True, nonce=nonce)
    if name == "plan_bad":
        return build_plan_vote(name, PLAN_BAD, False, nonce=nonce)
    if name == "goal_plan":
        return build_goal(tree, nonce=nonce)
    if name == "tester":
        return build_tester(nonce=nonce)
    if name == "judge_big":
        return build_judge(name, 902, big_diff(), JUDGE_GOALS, True, nonce=nonce)
    raise ValueError("unknown case")


# ---- one call ----------------------------------------------------------------------------------------------------------------------------
def error_class(err: str) -> str:
    """The AWS error class word of a failed call, from a fixed list or the word in brackets; never the message."""
    text = err if isinstance(err, str) else ""
    for word in _KNOWN_CLASSES:
        if word in text:
            return word
    m = _CLASS_WORD.search(text)
    if m:
        return m.group(1)
    return "NoCredentialsError" if "credentials" in text.lower() else "UnknownError"


def denied_reason(err) -> str:
    """G-0552: one fixed WORD for an AccessDeniedException, from the error text by fixed rules; never the text."""
    t = (err if isinstance(err, str) else "").lower()
    if "explicit deny" in t or "explicitly deny" in t or "with an explicit deny" in t:
        return "explicit_deny"
    if "marketplace" in t or "agreement" in t:
        return "marketplace"
    if "identity-based policy" in t or "identity based policy" in t or "no identity" in t:
        return "identity_policy"
    if "cross-region" in t or "cross region" in t or "inference profile" in t:
        return "profile_region"
    if "not enabled" in t or "no access to the model" in t or "don't have access" in t or "do not have access" in t or "model access" in t:
        return "model_access"
    return "other"


def cost_of(model, usage):
    """Dollars at the input and output price; every input token (input, cache read, cache write, the unsplit rest) at the input price."""
    price = PRICES.get(model)
    if not price or not usage:
        return None
    return round(routeplatform.bedrock_input_total(usage) * price[0] / 1e6 + usage["output"] * price[1] / 1e6, 6)


def call_once(aws, model, prompt, region=None, env=None, timeout=CALL_TIMEOUT_S):
    """One Converse call through the real argument list. Returns (returncode, stdout, stderr-class-source). The prompt is in a private file."""
    folder = tempfile.mkdtemp(prefix="bench-call-")
    try:
        os.chmod(folder, 0o700)
        messages = os.path.join(folder, "messages.json")
        fd = os.open(messages, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(routeplatform.bedrock_messages(prompt))
        argv = routeplatform.bedrock_argv(aws, model, messages, region) + ["--cli-read-timeout", str(CLI_READ_TIMEOUT)]
        done = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout, check=False)
        return done.returncode, done.stdout, done.stderr
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def stop_reason(stdout) -> str:
    try:
        data = json.loads(stdout)
        word = data.get("stopReason") if isinstance(data, dict) else None
        return word if isinstance(word, str) and re.fullmatch(r"[a-z_]{1,40}", word) else ""
    except ValueError:
        return ""


def run_one(aws, model, case, region=None, env=None, timeout=CALL_TIMEOUT_S) -> dict:
    row = {"model": model, "case": case.name, "result": "", "word": "", "got": "", "input_tokens": None, "output_tokens": None,
           "cache_read_tokens": None, "cache_write_tokens": None, "unsplit_tokens": None, "seconds": 0.0, "cost_usd": None}
    start = time.monotonic()
    try:
        code, out, err = call_once(aws, model, case.prompt, region, env, timeout)
    except subprocess.TimeoutExpired:
        row.update(result="error", word="TimeoutExpired", seconds=round(time.monotonic() - start, 2))
        return row
    except OSError:
        row.update(result="error", word="AwsProgramMissing", seconds=round(time.monotonic() - start, 2))
        return row
    row["seconds"] = round(time.monotonic() - start, 2)
    if code != 0:
        row.update(result="error", word=error_class(err))
        if row["word"] == DENIED:
            row["denied_reason"] = denied_reason(err)
        return row
    usage = routeplatform.bedrock_usage(out)
    if usage:
        row["input_tokens"], row["output_tokens"] = usage["input"], usage["output"]
        row["cache_read_tokens"], row["cache_write_tokens"] = usage.get("cache_read", 0), usage.get("cache_creation", 0)
        row["unsplit_tokens"] = usage.get("unsplit", 0)
        row["cost_usd"] = cost_of(model, usage)
    if stop_reason(out) in REFUSAL_STOPS:
        row.update(result="refused_by_model", word=stop_reason(out))
        return row
    text = clisession.answer_text("bedrock", out)
    if text is None:
        row.update(result="error", word="BadReply")
        return row
    result, word, got = case.check(text, case.nonce)
    row.update(result=result, word=word, got=got)
    return row


# ---- the run ----------------------------------------------------------------------------------------------------------------------------
def plan_numbers(models, cases, built, max_calls, repeat=1):
    runnable = [c for c in cases if built[c].skip is None]
    calls = len(models) * len(runnable) * repeat
    tokens_in = sum(len(built[c].prompt) // 3 + 1 for c in runnable) * len(models) * repeat
    tokens_out = routeplatform.BEDROCK_MAX_TOKENS * calls
    known, unknown = 0.0, 0
    for m in models:
        price = PRICES.get(m)
        if not price:
            unknown += len(runnable) * repeat
            continue
        known += repeat * sum((len(built[c].prompt) // 3 + 1) * price[0] / 1e6 + routeplatform.BEDROCK_MAX_TOKENS * price[1] / 1e6 for c in runnable)
    return {"calls": calls, "max_calls": max_calls, "repeat": repeat, "tokens_in_upper": tokens_in, "tokens_out_upper": tokens_out,
            "dollars_upper_known": round(known, 4), "calls_with_unknown_price": unknown, "will_stop_at_max": calls > max_calls}


def label_of(row) -> str:
    """The result word of one call: the result, and for an error the class word too."""
    return f"error {row['word']}" if row["result"] == "error" else row["result"]


def make_cells(rows, models, cases, repeat) -> list:
    """One cell per model and case: how many calls were ok of N, the result words with counts, tokens and dollars summed over its calls."""
    cells = []
    for m in models:
        for c in cases:
            mine = [r for r in rows if r["model"] == m and r["case"] == c]
            ran = [r for r in mine if r["result"] not in ("skipped", "not_run")]
            words = {}
            for r in mine:
                words[label_of(r)] = words.get(label_of(r), 0) + 1
            costs = [r["cost_usd"] for r in ran if r["cost_usd"] is not None]

            def total(key, ran=ran):
                vals = [r[key] for r in ran if r.get(key) is not None]
                return sum(vals) if vals else None
            reasons = [r["denied_reason"] for r in mine if r.get("denied_reason")]
            cells.append({"model": m, "case": c, "n": repeat, "calls": len(ran), "ok": sum(1 for r in mine if r["result"] == "ok"),
                          "words": words, "denied_reason": reasons[0] if reasons else "", "input_tokens": total("input_tokens"),
                          "cache_read_tokens": total("cache_read_tokens"), "cache_write_tokens": total("cache_write_tokens"),
                          "unsplit_tokens": total("unsplit_tokens"), "output_tokens": total("output_tokens"),
                          "seconds": round(sum(r["seconds"] for r in ran), 2), "cost_usd": round(sum(costs), 6) if costs else None})
    return cells


def cell_text(cell) -> str:
    if set(cell["words"]) == {"skipped"}:
        return "skipped"
    base = f"ok {cell['ok']} of {cell['n']}"
    rest = ", ".join(f"{w} {n}" for w, n in sorted(cell["words"].items()) if w != "ok")
    return f"{base}; {rest}" if rest else base


def table(cells) -> str:
    """The per cell table. Tokens are summed over the cell's calls: in, cache_read, cache_write , out."""
    head = f"{'model':32} {'case':11} {'result':44} {'why':16} {'in':>6} {'c_read':>6} {'c_wr':>6} {'out':>6} {'sec':>6} {'usd':>8}"
    lines = [head, "-" * len(head)]

    def n(v):
        return "-" if v is None else str(v)
    for c in cells:
        if c["cost_usd"] is not None:
            usd = f"{c['cost_usd']:.4f}"
        else:
            usd = "unknown" if c["model"] not in PRICES and c["input_tokens"] is not None else "-"
        lines.append(f"{c['model']:32} {c['case']:11} {cell_text(c):44} {c['denied_reason']:16} {n(None if c['input_tokens'] is None else c['input_tokens'] + (c['unsplit_tokens'] or 0)):>6} {n(c['cache_read_tokens']):>6} "
                     f"{n(c['cache_write_tokens']):>6} {n(c['output_tokens']):>6} {c['seconds']:>6} {usd:>8}")
    return "\n".join(lines)


def summary(cells, models, cases, repeat) -> list:
    """G-0552: per model, the ok counts per group (judge cases, plan cases, goal plan, format stress) and whether the decision rule of
    docs/bedrock.md holds (every one of the five rule cases ok on all its calls). Words and numbers only."""
    out = ["SUMMARY (ok of calls, per group; the rule needs judge_good, judge_bad, plan_good, plan_bad and goal_plan ok on every call; format_stress is apart)"]
    for m in models:
        mine = {c["case"]: c for c in cells if c["model"] == m}
        parts = []
        for name, members in GROUPS:
            use = [mine[x] for x in members if x in mine]
            if not use:
                parts.append(f"{name} -")
            else:
                parts.append(f"{name} {sum(x['ok'] for x in use)} of {sum(x['n'] for x in use)}")
        denied = [c["denied_reason"] for c in cells if c["model"] == m and c["denied_reason"]]
        need = [mine.get(x) for x in RULE_CASES]
        if denied:
            verdict = f"denied ({denied[0]})"
        elif any(x is None for x in need):
            verdict = "rule not checked (a rule case was not selected)"
        else:
            verdict = "judge_or_guide yes" if all(x["ok"] == x["n"] for x in need) else "judge_or_guide no"
        out.append(f"  {m}: {'; '.join(parts)}; {verdict}")
    return out


def write_json(path, payload):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1, sort_keys=True)
    os.chmod(path, 0o600)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bedrock_bench", description="Bench the Bedrock models on the work umwayi-os needs. No call without --go.")
    p.add_argument("--go", action="store_true", help="make the calls (without it the plan is printed and nothing runs)")
    p.add_argument("--models", default="", help="comma separated model ids (default: the owner's ACTIVE list)")
    p.add_argument("--cases", default="", help="comma separated case names (default: all)")
    p.add_argument("--max-calls", type=int, default=MAX_CALLS)
    p.add_argument("--repeat", type=int, default=1, help=f"run each model and case N times (1 to {MAX_REPEAT})")
    p.add_argument("--region", default=None)
    p.add_argument("--pause", type=float, default=1.0, help="seconds between two calls")
    p.add_argument("--cli-read-timeout", type=int, default=CLI_READ_TIMEOUT)
    p.add_argument("--dry-run-aws", default=None, metavar="PATH", help="use this program in place of aws (tests)")
    p.add_argument("--out", default=OUT_JSON)
    return p


def main(argv=None, out=print, nonce_fn=None, env=None) -> int:
    global CLI_READ_TIMEOUT
    args = parser().parse_args(argv)
    CLI_READ_TIMEOUT = args.cli_read_timeout
    models = [m.strip() for m in args.models.split(",") if m.strip()] or list(DEFAULT_MODELS)
    cases = [c.strip() for c in args.cases.split(",") if c.strip()] or list(CASES)
    for m in models:
        refused = routeplatform.bedrock_refused(m)
        if refused or not routeplatform.model_word_ok(m):
            out(f"refused model id {m}: {refused or 'not a plain model id'}")
            return 2
    for c in cases:
        if c not in CASES:
            out(f"unknown case {c}; the cases are {', '.join(CASES)}")
            return 2
    if not 1 <= args.repeat <= MAX_REPEAT:
        out(f"--repeat must be from 1 to {MAX_REPEAT}")
        return 2
    repeat = args.repeat
    aws = args.dry_run_aws or shutil.which("aws") or "aws"
    tree_dir = tempfile.mkdtemp(prefix="bench-tree-")
    try:
        tree = make_tree(tree_dir)
        built = {c: build_case(c, tree) for c in cases}
        numbers = plan_numbers(models, cases, built, args.max_calls, repeat)
        out(f"bench plan: {len(models)} models, {len(cases)} cases, repeat {repeat}, {numbers['calls']} calls, max-calls {args.max_calls}, "
            f"input tokens at most {numbers['tokens_in_upper']}, output tokens at most {numbers['tokens_out_upper']}, "
            f"dollars at most {numbers['dollars_upper_known']} for the priced models and {numbers['calls_with_unknown_price']} calls with no known price")
        for c in cases:
            if built[c].skip:
                out(f"case {c}: {built[c].skip} (skipped)")
        if numbers["will_stop_at_max"]:
            out(f"note: the plan has more calls than --max-calls; the run stops at {args.max_calls} and the rest are not_run")
        if not args.go:
            out("no call made: add --go to run")
            return 0
        rows, made, stopped, denied = [], 0, None, {}
        for model in models:
            for c in cases:
                case = built[c]
                for rep in range(repeat):
                    blank = {"model": model, "case": c, "rep": rep + 1, "got": "", "input_tokens": None, "output_tokens": None,
                             "cache_read_tokens": None, "cache_write_tokens": None, "unsplit_tokens": None, "seconds": 0.0, "cost_usd": None}
                    if case.skip:
                        rows.append(dict(blank, result="skipped", word=case.skip))
                        break
                    if stopped or made >= args.max_calls or model in denied:
                        rows.append(dict(blank, result="not_run", word=stopped or ("model_denied" if model in denied else "max_calls")))
                        continue
                    if made and args.pause > 0:
                        time.sleep(args.pause)
                    fresh = build_case(c, tree, nonce=nonce_fn() if nonce_fn else None)
                    made += 1
                    row = run_one(aws, model, fresh, args.region, env)
                    row["rep"] = rep + 1
                    rows.append(row)
                    if row["result"] == "error" and row["word"] == DENIED:
                        denied[model] = row.get("denied_reason", "other")
                        out(f"model {model} denied (AccessDeniedException, reason {denied[model]}); its other calls are not_run, the run goes on")
                    elif row["result"] == "error" and row["word"] in STOP_CLASSES:
                        stopped = row["word"]
                        out(f"stopped at the first {stopped} (model {model}, case {c}); the rest are not_run")
        cells = make_cells(rows, models, cases, repeat)
        out(table(cells))
        for line in summary(cells, models, cases, repeat):
            out(line)
        total = round(sum(r["cost_usd"] for r in rows if r["cost_usd"] is not None), 4)
        out(f"calls made {made}; dollars {total} for the priced models; models with no known price show unknown")
        write_json(args.out, {"date": time.strftime("%Y-%m-%d"), "calls": made, "repeat": repeat, "stopped": stopped, "denied": denied,
                              "plan": numbers, "rows": rows, "cells": cells})
        out(f"json written to {args.out}")
        return 1 if stopped else 0
    finally:
        shutil.rmtree(tree_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
