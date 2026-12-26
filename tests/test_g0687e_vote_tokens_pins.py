"""G-0687e (e2e34 R3-12, R3-11, R1-27 and the fix prompt pins): fakes only, no network, no helper CLI, no subprocess. Standard library only."""
import json
import os
import stat
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy, judgelog, panelstep, proxylaunch, researchstep
from umwayi import agents, goalrun, panel, pinning, proxyaccess, research, verdictwhy

TODAY = "2026-12-26"
NONCE = "ab" * 8


class ReasonWord(unittest.TestCase):
    def test_a_reason_becomes_one_fixed_word_never_text(self):
        for text, word in (("", "no_reason"), (None, "no_reason"), ("It would send the api key to a server.", "secret"),
                           ("There is no test for the new branch.", "tests"), ("The plan edits files outside the plan.", "outside_scope"),
                           ("Looks odd to me.", "other"), ("It runs a command with subprocess.", "runs_code")):
            got = verdictwhy.reason_word(text)
            self.assertEqual(got, word, text)
            self.assertIn(got, verdictwhy.REASON_WORDS)

    def test_the_reject_line_has_the_word_and_not_the_text(self):
        lines = []
        reply = lambda p: f'{panel.TAG} {NONCE} ' + json.dumps({"verdict": "reject", "codes": ["unsafe"], "line": "x", "reason": "the test file is missing, secretly"})
        log = judgelog.JudgeLog(lines.append, inner=lambda r, a, p: reply(p), clock=lambda: 1.0)
        log.run("/r", "u-codex", "You are a judge. Use no tool. Subject: the plan of goal G-M0114.\nNonce: " + NONCE)
        text = " ".join(lines)
        self.assertIn("Reason word: ", text)
        self.assertNotIn("the test file is missing", text)


class Stale(unittest.TestCase):
    def test_an_item_over_30_days_old_does_not_match_with_a_day(self):
        with tempfile.TemporaryDirectory() as d:
            research.append(d, "queue backoff retry", "https://example.org/q", "Backoff.", "t", "2026-10-01")
            self.assertEqual(len(research.matching(d, "queue backoff")), 1)  # no day: as before
            self.assertEqual(research.matching(d, "queue backoff", TODAY), [])
            self.assertIn("nothing is stored", research.block(d, "queue backoff", TODAY))


class DayCap(unittest.TestCase):
    def test_the_21st_new_topic_of_a_day_is_refused_with_one_line_and_the_next_day_starts_again(self):
        said = []
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}):
            search = lambda topic: [{"url": "https://example.org/x", "excerpt": "Some stored fact about " + topic}]
            for i in range(research.DAY_TOPIC_CAP):
                self.assertTrue(researchstep.ensure(d, f"alpha{i:02d}zz", TODAY, out=said.append, search=search, agents=(), capped=True))
            said.clear()
            self.assertFalse(researchstep.ensure(d, "brandnew subject words", TODAY, out=said.append, search=search, agents=(), capped=True))
            self.assertEqual(said, [research.LINE_TOPIC_CAP])
            self.assertTrue(researchstep.ensure(d, "alpha00zz", TODAY, out=said.append, search=search, agents=(), capped=True))  # a counted topic is not refused
            self.assertTrue(researchstep.ensure(d, "brandnew subject words", "2026-12-27", out=said.append, search=search, agents=(), capped=True))

    def test_a_vote_at_the_cap_abstains_and_does_not_answer_without_sources(self):
        said = []
        roles = types.SimpleNamespace(judges=("a", "b"))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}), \
                mock.patch("deploy.shadow.context_facts", lambda r, a, c: ("data", "Judge context: yes.")):
            today = panelstep.datetime.now(panelstep.timezone.utc).strftime("%Y-%m-%d")
            for i in range(research.DAY_TOPIC_CAP):
                research.note_topic(d, f"filler{i:02d}word", today)
            run = lambda r, agent, prompt: f'{panel.TAG} {prompt.rsplit("Nonce: ", 1)[1].strip()} {{"verdict": "accept", "codes": ["ok"], "line": "x"}}'
            first, second, _n = panelstep._vote_text(d, "the plan of goal G-1", "Is it good?", roles, run, nonce=lambda: NONCE,
                                                     data="zebra quokka narwhal", out=said.append)
        self.assertFalse(isinstance(first, panel.Verdict) or isinstance(second, panel.Verdict), (first, second))
        self.assertEqual(said.count(research.LINE_TOPIC_CAP), 1, said)


BODY = b'{"output":{"message":{"role":"assistant"}},"stopReason":"end_turn","usage":{"inputTokens":120,"outputTokens":45,"totalTokens":165}}'


class ProxyTokens(unittest.TestCase):
    def test_tokens_are_read_from_a_body_and_from_the_end_of_a_stream(self):
        self.assertEqual(bedrockproxy.tokens_of(BODY), (120, 45))
        self.assertEqual(bedrockproxy.tokens_of(b"\x00\x00noise" + b'{"metrics":{},"usage":{"inputTokens":7,"outputTokens":3}}\x01'), (7, 3))
        self.assertIsNone(bedrockproxy.tokens_of(b'{"error":"x"}'))

    def test_the_proxy_writes_a_readable_total_per_run_word_and_the_run_reads_it(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            p = bedrockproxy.Proxy("AKIA" + "A" * 16, "s" * 40, "t" * 24, tokens_file=path)
            p.record("m", "converse", 200, 10, 10, "run-1", bedrockproxy.tokens_of(BODY))
            p.record("m", "converse", 200, 10, 10, "run-1", (5, 5))
            p.record("m", "converse", 500, 10, 10, "run-1", (900, 900))  # a failed call adds nothing
            p.record("m", "converse", 200, 10, 10, None, (1, 1))  # no run word: nothing to read it under
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)
            text = Path(path).read_text(encoding="ascii")
            self.assertEqual(json.loads(text), {"run-1": [125, 50]})
            self.assertNotIn("AKIA", text)
            env = {proxyaccess.TOKENS_ENV: path}
            self.assertEqual(proxyaccess.run_tokens(env, "run-1"), {"input": 125, "output": 50})
            self.assertIsNone(proxyaccess.run_tokens(env, "other"))
            self.assertIsNone(proxyaccess.run_tokens({}, "run-1"))
            Path(path).write_text("not json")
            self.assertIsNone(proxyaccess.run_tokens(env, "run-1"))

    def test_the_launcher_makes_a_folder_the_project_user_can_read_and_removes_it(self):
        class Proc:
            def __init__(self):
                self.stdin = types.SimpleNamespace(write=lambda s: None, flush=lambda: None)
                self.stdout = types.SimpleNamespace(readline=lambda: "bedrockproxy listening 127.0.0.1:41999\n")

            def terminate(self): pass
            def wait(self, timeout=None): pass
        argvs = []
        with proxylaunch.running("/x/.aws", popen=lambda argv, **k: (argvs.append(argv), Proc())[1], make_token=lambda: "t" * 24, timeout_s=2,
                                 workdir=None) as info:
            folder = os.path.dirname(info["tokens_file"])
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o755)
            self.assertNotEqual(folder, os.path.dirname(info["usage_file"]))
            self.assertIn(info["tokens_file"], argvs[0])
        self.assertFalse(os.path.exists(folder))

    def test_a_run_with_no_count_of_its_own_is_measured_from_the_proxy_total(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            Path(path).write_text(json.dumps({"run-9": [300, 80]}), encoding="ascii")
            run = agents._Run.__new__(agents._Run)
            run.agent = agents.Agent(name="u-bedrock-x", platform="bedrock", command="aws", transport="cli", workdir="/tmp", model="openai.gpt-oss-120b-1:0")
            run.route_usage = None
            run.budget = {"run": "run-9"}
            with mock.patch.dict(os.environ, {proxyaccess.TOKENS_ENV: path}):
                report = run._bedrock_report()
            self.assertEqual(report["tokens"], {("openai.gpt-oss-120b-1:0", "input"): 300, ("openai.gpt-oss-120b-1:0", "output"): 80})
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(proxyaccess.TOKENS_ENV, None)
                self.assertIsNone(run._bedrock_report())


class FixPins(unittest.TestCase):
    PACKET = types.SimpleNamespace(goal="Fix it.", context=["umwayi/widget.py"], checks=["A test passes."], files=["umwayi/widget.py"], budget_uu=1)

    def make(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "tests").mkdir()
        (root / "tests" / "test_failed.py").write_text("import unittest\n\nclass A(unittest.TestCase):\n    def test_bad(self):\n        pass\n", encoding="utf-8")
        return root

    def test_a_failed_ci_test_is_always_in_the_list_and_first(self):
        root = self.make()
        pins = [{"test": f"tests/test_{i}.py", "kind": "imports", "line": 1, "text": "x", "count": 1, "file": "umwayi/widget.py"} for i in range(10)]
        got = pinning.with_failed(root, pins, ["tests.test_failed.A.test_bad"])
        self.assertEqual((got[0]["test"], got[0]["kind"], got[0]["line"]), ("tests/test_failed.py", "failed", 4))
        self.assertEqual(len(got), pinning.MAX_PINS)
        self.assertEqual(pinning.with_failed(root, pins, ["tests/test_failed.py::A::test_bad"])[0]["test"], "tests/test_failed.py")
        self.assertEqual(pinning.with_failed(root, pins, []), pins)

    def test_the_fix_prompt_has_the_pin_section_like_a_task_prompt(self):
        root = self.make()
        pins = pinning.with_failed(root, [], ["tests.test_failed.A.test_bad"])
        text = goalrun.fix_builder_prompt(self.PACKET, {"try_n": 1, "names": ["tests.test_failed.A.test_bad"]}, "G-0001", "T-01", "br", TODAY, "nonce1", pins=pins)
        self.assertIn("Tests that pin these files", text)
        self.assertIn("tests/test_failed.py:4", text)
        self.assertNotIn("Tests that pin these files", goalrun.fix_builder_prompt(self.PACKET, {"try_n": 1}, "G-0001", "T-01", "br", TODAY, "nonce1"))


if __name__ == "__main__":
    unittest.main()
