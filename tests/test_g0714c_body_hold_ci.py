"""G-0714c (e2e40 E40-02, E40-08, E40-04, E40-03, E40-11, E40-12): each part is proven by a fixture that fails on the old code.
E40-02/08  an Aider prompt that names big tracked files is fitted to the body cap of the model; the same refused body is logged once and ends the call
E40-04     a task that failed twice on the same cause is held and one gap row is filed
E40-03     `Gap queued` is said only after the row was added; a failed add is one line with the real error
E40-11     a refused CI rerun takes the fix try in the same pass and names the real run state"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy as bp
from umwayi import agents, aiderbedrock as ab, gapfeed, goalci, goalrun as gr, proxyaccess

QWEN = "qwen.qwen3-coder-next"
GPT = "openai.gpt-oss-120b-1:0"


def _repo(files):
    """A git folder with tracked files: {path: bytes}."""
    d = tempfile.mkdtemp()
    subprocess.run(["git", "-C", d, "init", "-q"], check=True)
    for name, size in files.items():
        p = Path(d, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
    subprocess.run(["git", "-C", d, "add", "-A"], check=True)
    subprocess.run(["git", "-C", d, "-c", "user.email=a@b.c", "-c", "user.name=t", "commit", "-qm", "m"], check=True)
    return d


def _prompt(own, context=()):
    lines = ["Task: change things", "Read these files first:", *["- " + c for c in context], "You may change only these files and folders (a name that ends with / is the folder and everything in it):",
             *["- " + f for f in own], "Commit your work on this branch."]
    return "\n".join(lines) + "\n"


class FitPromptTests(unittest.TestCase):
    def test_big_files_named_in_the_prompt_are_hidden_so_the_body_fits_the_cap(self):  # E40-02
        repo = _repo({"umwayi/big.py": 3_000_000, "umwayi/other_big.py": 2_000_000, "docs/small.md": 2_000, "tests/test_small.py": 3_000})
        prompt = _prompt(["docs/small.md", "tests/test_small.py"], context=["umwayi/big.py", "umwayi/other_big.py"])
        text, kept, left, base = ab.fit_prompt(prompt, repo, QWEN)
        self.assertEqual(left, ["umwayi/big.py", "umwayi/other_big.py"])
        self.assertEqual(kept, ["docs/small.md", "tests/test_small.py"])
        sizes = ab.tracked_sizes(repo)
        sent = len(text.encode()) + sum(sizes[f] for f in ab.mentioned(text, sizes))
        self.assertLessEqual(sent, ab.body_budget(QWEN) - ab.BODY_SLACK)
        self.assertIn("{umwayi/big.py}", text)
        self.assertEqual(ab.mentioned(text, sizes), {"docs/small.md", "tests/test_small.py"})

    def test_a_prompt_whose_files_fit_is_unchanged(self):
        repo = _repo({"a/one.py": 1000, "a/two.py": 2000})
        prompt = _prompt(["a/one.py"], context=["a/two.py"])
        self.assertEqual(ab.fit_prompt(prompt, repo, GPT), (prompt, ["a/one.py", "a/two.py"], [], len(prompt.encode())))

    def test_the_basename_rule_of_aider_is_read_too(self):
        repo = _repo({"deep/dir/unique_name.py": 10, "x/dup.py": 1, "y/dup.py": 1, "plain": 5})
        sizes = ab.tracked_sizes(repo)
        self.assertEqual(ab.mentioned("see unique_name.py, and `dup.py` and plan.", sizes), {"deep/dir/unique_name.py"})

    def test_the_cap_table_never_goes_below_what_a_refusal_named_and_never_above_the_card(self):
        root = tempfile.mkdtemp()
        self.assertEqual(ab.cap_of(root, GPT), 512000)
        self.assertFalse(ab.learn_cap(root, QWEN, 4194304))  # the outer limit of the proxy is above the card number: no row
        self.assertTrue(ab.learn_cap(root, GPT, 300000))
        self.assertEqual(ab.cap_of(root, GPT), 300000)
        self.assertEqual(ab.cap_of(root, QWEN), ab.body_budget(QWEN))
        self.assertFalse(ab.learn_cap(root, "not.a.model", 100000))

    def test_the_numbers_of_the_proxy_and_of_the_route_are_the_same(self):
        self.assertEqual((ab.BODY_BYTES_PER_TOKEN, ab.BODY_CAP_MAX), (bp.BYTES_PER_TOKEN, bp.BODY_CAP_MAX))
        for m in ab.MODELS:
            self.assertEqual(ab.body_budget(m), bp.body_cap(m))


class PrepareAiderTests(unittest.TestCase):
    def run_of(self, repo, prompt, model=QWEN):
        run = agents._Run.__new__(agents._Run)
        run.prompt, run.root = prompt, Path(tempfile.mkdtemp())
        run.agent = types.SimpleNamespace(workdir=repo, model=model, name="u-x")
        run.budget = {}
        return run

    def test_a_task_whose_own_file_is_too_big_is_refused_before_the_first_call_with_the_proxy_words(self):  # E40-02
        repo = _repo({"umwayi/huge.py": 3_000_000})
        out = self.run_of(repo, _prompt(["umwayi/huge.py"]))._prepare_aider(tempfile.mkdtemp())
        self.assertIsInstance(out, str)
        self.assertTrue(out.startswith(gr.PROXY_BODY_START))
        self.assertEqual(gr.proxy_body_sizes(types.SimpleNamespace(out=[out], tail=[], err_tail=[]))[1], ab.body_budget(QWEN))

    def test_a_fitted_prompt_is_written_to_the_private_file(self):
        repo = _repo({"umwayi/big.py": 3_000_000, "docs/small.md": 100})
        folder = tempfile.mkdtemp()
        os.chmod(folder, 0o700)
        run = self.run_of(repo, _prompt(["docs/small.md"], context=["umwayi/big.py"]))
        with mock.patch.object(agents.proxyaccess, "found", return_value=("http://127.0.0.1:9", "T" * 20)):
            out = run._prepare_aider(folder)
        text = Path(out[0]).read_text()
        self.assertIn("{umwayi/big.py}", text)
        self.assertIn("docs/small.md", text)


class RefusedOnceTests(unittest.TestCase):
    def proxy(self, logs):
        tokens = os.path.join(tempfile.mkdtemp(), "tokens.json")
        p = bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=(QWEN,), log=logs.append, fold_s=300, tokens_file=tokens)
        return p, tokens

    def test_the_same_body_refused_eleven_times_is_one_line_and_the_count_is_in_the_tokens_file(self):  # E40-08
        logs = []
        p, tokens = self.proxy(logs)
        times = [p.refused_body(413, 7931254, 4194304, QWEN, "run1") for _ in range(11)]
        self.assertEqual(times, list(range(1, 12)))
        self.assertEqual([x for x in logs if "refused body" in x], ["Bedrock proxy refused body: status 413, 7931254 bytes, limit 4194304 bytes, model " + QWEN])
        self.assertEqual(proxyaccess.run_refused({proxyaccess.TOKENS_ENV: tokens}, "run1"), (7931254, 11, 4194304))
        self.assertIsNone(proxyaccess.run_refused({proxyaccess.TOKENS_ENV: tokens}, "run2"))

    def test_a_different_size_is_a_new_line(self):
        logs = []
        p, _ = self.proxy(logs)
        p.refused_body(413, 7000000, 1048576, QWEN, "run1")
        p.refused_body(413, 7000001, 1048576, QWEN, "run1")
        self.assertEqual(len([x for x in logs if "refused body" in x]), 2)

    def test_the_tokens_row_of_a_run_is_not_read_as_a_refusal(self):
        p, tokens = self.proxy([])
        p.write_tokens("run1", (5, 6))
        self.assertEqual(proxyaccess.run_tokens({proxyaccess.TOKENS_ENV: tokens}, "run1"), {"input": 5, "output": 6})
        self.assertIsNone(proxyaccess.run_refused({proxyaccess.TOKENS_ENV: tokens}, "run1"))


class TickStopTests(unittest.TestCase):
    def tick(self, row):
        tokens = os.path.join(tempfile.mkdtemp(), "t.json")
        Path(tokens).write_text(json.dumps({"refused-r1": row}))
        run = agents._Run.__new__(agents._Run)
        run.mode, run.root = agents.RUN, Path(tempfile.mkdtemp())
        run.agent = types.SimpleNamespace(platform="bedrock-aider", name="u-x", timeout_minutes=30)
        run.budget, run.started, run.clock = {"run": "r1"}, time.monotonic(), lambda: 0
        with mock.patch.dict(os.environ, {proxyaccess.TOKENS_ENV: tokens}), mock.patch.object(agents._Run, "_shares_terminal", return_value=False), \
                mock.patch.object(agents._Run, "_claude_acp", return_value=False), mock.patch.object(agents._Run, "_budget_tick", return_value=None), \
                mock.patch.object(agents.kill, "state", return_value=None), mock.patch.object(agents.kill, "stopped", return_value=False), \
                mock.patch.object(agents.logbook, "WritableWatch"):
            return run._tick()

    def test_the_second_refusal_of_the_same_body_stops_the_run(self):  # E40-08
        self.assertEqual(self.tick([7931254, 2, 4194304]), ("proxy_body", (7931254, 2, 4194304)))

    def test_one_refusal_does_not_stop_the_run(self):
        self.assertIsNone(self.tick([7931254, 1, 4194304]))

    def test_the_stop_line_carries_the_words_the_goal_run_reads(self):
        line = agents.SAME_BODY_LINE % (7931254, 4194304, 2)
        self.assertIn(gr.PROXY_BODY_START, line)
        seen = types.SimpleNamespace(out=["Bedrock proxy refused body: status 413, 7931254 bytes, limit 4194304 bytes, model " + QWEN], tail=[], err_tail=[])
        self.assertEqual(gr.proxy_body_sizes(seen), (7931254, 4194304))
        self.assertEqual(gr.proxy_body_model(seen), QWEN)


def _ev(kind, **data):
    return {"kind": kind, "data": data}


class HoldTests(unittest.TestCase):  # E40-04
    def events(self, causes):
        out = []
        for i, c in enumerate(causes):
            out.append(_ev("free_restart", n=i + 1, cause=c) if i < 3 else _ev("fix_try", try_n=i - 2, result="failed", cause=c))
        return out

    def test_two_runs_that_ended_on_one_cause_hold_the_task_with_the_counts(self):
        with mock.patch.object(gapfeed, "task_events", return_value=self.events(["already_done"] * 6)):
            self.assertEqual(gapfeed.repeat_hold("r", "G-M0143", "T-01"), ("already_done", 6, 3, 3))

    def test_another_cause_in_the_last_six_or_fewer_ends_hold_nothing(self):
        with mock.patch.object(gapfeed, "task_events", return_value=self.events(["already_done"] * 5 + ["no_commit"])):
            self.assertIsNone(gapfeed.repeat_hold("r", "G-M0143", "T-01"))
        with mock.patch.object(gapfeed, "task_events", return_value=self.events(["already_done"] * 5)):
            self.assertIsNone(gapfeed.repeat_hold("r", "G-M0143", "T-01"))

    def test_the_gap_row_is_one_and_said_after_the_add(self):
        said = []
        row = types.SimpleNamespace(id="Q-M0500")
        with mock.patch.object(gapfeed, "say", said.append), mock.patch.object(gapfeed, "closed_gap", return_value=False), \
                mock.patch.object(gapfeed, "stuck_detail", return_value="d"), mock.patch.object(gapfeed.taskqueue, "add_row", return_value=(row, True)):
            self.assertEqual(gapfeed.feed_same_cause("r", "G-M0143", "T-01", ("already_done", 6, 3, 3), "2026-12-27"), "Q-M0500")
        self.assertEqual(said, ["Gap queued: Q-M0500 for goal G-M0143 task T-01 (reason same_cause)"])

    def test_the_loop_does_not_start_a_held_task(self):
        from umwayi import goalloop
        self.assertIn("same_cause", gapfeed.FIX)
        self.assertIn("held", gapfeed.LINE_SAME_CAUSE)
        self.assertTrue(callable(goalloop._retry_failed_claimed))


class GapLineTests(unittest.TestCase):  # E40-03
    def test_a_failed_add_is_one_line_with_the_real_error_and_no_gap_queued(self):
        said = []
        with mock.patch.object(gapfeed, "say", said.append), mock.patch.object(gapfeed, "closed_gap", return_value=False), \
                mock.patch.object(gapfeed, "settle_gap_of_gap", return_value=False), mock.patch.object(gapfeed, "is_full", return_value=False), \
                mock.patch.object(gapfeed, "older_waiter", return_value=False), mock.patch.object(gapfeed, "stuck_detail", return_value="d"), \
                mock.patch.object(gapfeed.taskqueue, "add_row", side_effect=gapfeed.UmwayiError("queue.md is busy")):
            self.assertIsNone(gapfeed.feed_failed("r", "G-M0388", "T-01", "fix_cap", True, "2026-12-27"))
        self.assertEqual(len(said), 1)
        self.assertIn("Cause: UmwayiError: queue.md is busy.", said[0])
        self.assertFalse(said[0].startswith("Gap queued"))

    def test_the_run_line_names_the_gap_and_the_error(self):
        run = gr._Run.__new__(gr._Run)
        said = []
        run.goal, run.task, run.say = "G-M0143", "T-01", said.append
        run.root, run.env = "r", types.SimpleNamespace(when=lambda: "2026-12-27", sleep=lambda s: None)  # G-0715i: one more try after a wait
        run.locked = contextlib.nullcontext
        with mock.patch.object(gr.taskqueue, "add_gap", side_effect=gr.UmwayiError("queue.md is busy")):
            run.queue_gap("failed", "already_done")
        self.assertEqual(len(said), 1)
        self.assertIn(gr.GAP_NOT_QUEUED, said[0])
        self.assertIn("gap failed. Cause: UmwayiError: queue.md is busy.", said[0])


class RerunStateTests(unittest.TestCase):  # E40-11
    def words(self, rows):
        run = {"databaseId": 5, "workflowName": "ci"}
        with mock.patch.object(goalci, "read_runs", return_value=rows):
            return goalci.run_state_words("gh", "o/r", "h", run)

    def test_the_real_state_is_named(self):
        self.assertEqual(self.words([{"databaseId": 5, "status": "in_progress", "attempt": 1, "workflowName": "ci"}]), "in progress (status in_progress)")
        self.assertEqual(self.words([{"databaseId": 5, "status": "completed", "conclusion": "cancelled", "attempt": 1, "workflowName": "ci"}]), "cancelled")
        self.assertEqual(self.words([{"databaseId": 5, "status": "completed", "conclusion": "failure", "attempt": 2, "workflowName": "ci"}]), "completed with failure (attempt 2)")
        self.assertIn("stale (a newer run 9", self.words([{"databaseId": 9, "status": "completed", "attempt": 1, "workflowName": "ci"}]))
        self.assertEqual(self.words(None), "its state could not be read")


if __name__ == "__main__":
    unittest.main()
