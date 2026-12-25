"""G-0570 (guide review G-0382, points 1 and 4): the exact rule of the Aider outside edit revert, and the run word caps of the credential proxy.
Real files, one real git repository, a fake upstream. No network."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from deploy import bedrockproxy as bp
from deploy import proxylaunch
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase
from umwayi import agents, aiderbedrock as ab, proxyaccess


def git_ok():
    try:
        return subprocess.run(["git", "--version"], capture_output=True).returncode == 0
    except OSError:
        return False


class RevertRuleTests(unittest.TestCase):
    def setUp(self):
        self.top = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.top, ignore_errors=True)
        self.work = self.top / "work"
        self.work.mkdir()

    def revert(self, names, git, change=lambda: None):
        snap = ab.snapshot(self.work)
        change()
        return ab.revert_outside(snap, self.work, names, git)

    def test_an_unrelated_untracked_file_in_the_parent_survives_and_a_run_created_one_goes(self):
        mine = self.top / "mine.txt"
        mine.write_text("owner notes\n")
        made = self.top / "made.txt"
        ok, bad = self.revert(["../made.txt"], lambda p, restore=True: False, lambda: made.write_text("x"))
        self.assertEqual((ok, bad), (["../made.txt"], []))
        self.assertFalse(made.exists())
        self.assertEqual(mine.read_text(), "owner notes\n")

    def test_an_untracked_file_that_was_there_before_is_never_touched_even_when_named(self):
        mine = self.top / "mine.txt"
        mine.write_text("owner notes\n")
        ok, bad = self.revert(["../mine.txt"], lambda p, restore=True: False, lambda: mine.write_text("CHANGED\n"))
        self.assertEqual((ok, bad), ([], ["../mine.txt"]))
        self.assertEqual(mine.read_text(), "CHANGED\n")

    def test_owner_files_and_the_umwayi_folder_are_never_touched(self):
        (self.top / ".umwayi").mkdir()
        names = ["queue.md", "rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml", "main-goal.md"]
        for n in names:
            (self.top / n).write_text("orig\n")
        (self.top / ".umwayi" / "state.json").write_text("orig\n")

        def change():
            for n in names:
                (self.top / n).write_text("CHANGED\n")
            (self.top / ".umwayi" / "state.json").write_text("CHANGED\n")
            (self.top / "new-queue" ).mkdir()
            (self.top / "jobs.yaml.new").write_text("x")
        asked = []
        git = lambda p, restore=True: asked.append(p) or True  # noqa: E731  git says tracked: the rule still refuses
        ok, bad = self.revert(["../" + n for n in names] + ["../.umwayi/state.json"], git, change)
        self.assertEqual(ok, [])
        self.assertEqual(len(bad), len(names) + 1)
        self.assertEqual(asked, [])
        for n in names:
            self.assertEqual((self.top / n).read_text(), "CHANGED\n")
        self.assertEqual((self.top / ".umwayi" / "state.json").read_text(), "CHANGED\n")

    def test_a_run_created_owner_named_file_is_kept_and_said_so(self):
        made = self.top / "queue.md"
        ok, bad = self.revert(["../queue.md"], None, lambda: made.write_text("x"))
        self.assertEqual((ok, bad), ([], ["../queue.md"]))
        self.assertTrue(made.exists())

    @unittest.skipUnless(git_ok(), "git is not installed")
    def test_a_real_git_repository_tracked_file_is_restored_and_an_untracked_neighbour_survives(self):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        run = lambda *a: subprocess.run(["git", "-C", str(self.top), *a], check=True, capture_output=True, env=env)  # noqa: E731
        run("init", "-q")
        big = self.top / "big.bin"
        big.write_bytes(b"a" * (ab.SNAP_COPY + 10))  # over the copy size: git does the restore
        (self.top / "tracked.txt").write_text("orig\n")
        run("add", "big.bin", "tracked.txt")
        run("commit", "-q", "-m", "x")
        mine = self.top / "mine.txt"
        mine.write_text("owner notes\n")
        seam = lambda p, restore=True: agents._Run._git_restore(None, p, restore)  # noqa: E731

        def change():
            big.write_bytes(b"b" * (ab.SNAP_COPY + 10))
            (self.top / "tracked.txt").write_text("CHANGED\n")
            mine.write_text("CHANGED\n")
        ok, bad = self.revert(["../big.bin", "../tracked.txt", "../mine.txt"], seam, change)
        self.assertEqual((ok, bad), (["../big.bin", "../tracked.txt"], ["../mine.txt"]))
        self.assertEqual(big.read_bytes(), b"a" * (ab.SNAP_COPY + 10))
        self.assertEqual((self.top / "tracked.txt").read_text(), "orig\n")
        self.assertEqual(mine.read_text(), "CHANGED\n")  # untracked: not touched

    def test_the_seam_without_git_says_no(self):
        self.assertFalse(agents._Run._git_restore(None, str(self.top / "nope.txt"), False))


class RunWordTests(ProxyBase):
    def test_a_harness_that_leaves_the_word_out_is_held_by_the_run_cap(self):
        self.proxy.run_calls, self.proxy.max_calls = 2, 50
        codes = [self.call(f"/model/{GPT_PATH}/converse")[0] for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_a_harness_that_rotates_words_is_held_by_the_slice_cap_and_by_max_runs(self):
        self.proxy.run_calls, self.proxy.max_calls = 2, 6
        codes = [self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~w{i}")[0] for i in range(8)]
        self.assertEqual(codes, [200] * 6 + [429] * 2)  # fresh words dodge the run cap but never the slice cap
        self.assertEqual(self.proxy.calls, 6)

    def test_the_usage_rows_carry_the_run_word(self):
        self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runA")
        self.call(f"/model/{GPT_PATH}/converse")
        rows = [json.loads(t) for t in self.usage.read_text().splitlines()]
        self.assertEqual([r["run"] for r in rows], ["runA", bp.NO_RUN])

    def test_a_proxy_started_again_on_the_same_usage_file_keeps_the_counts(self):
        self.proxy.run_calls, self.proxy.max_calls = 3, 4
        for _ in range(2):
            self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runA")
        self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runB")
        again = bp.Proxy("AKIAXXXXXXXXXXXXXXXX", "s" * 40, LOCAL, usage_file=self.usage, run_calls=3, max_calls=4, models=self.proxy.models)
        self.addCleanup(lambda: os.close(again.fd))
        self.assertEqual((again.calls, again.runs), (3, {"runA": 2, "runB": 1}))
        self.assertIsNone(again.reserve_call("runB"))  # the 4th call of the slice
        self.assertEqual(again.reserve_call("runC"), (429, bp.LINES["cap"]))  # the slice cap held over the restart
        self.assertEqual(again.calls, 4)

    def test_a_bad_usage_line_adds_nothing_to_the_seed(self):
        self.usage.write_text('not json\n{"model": 3}\n[]\n{"model": "m", "run": "r1"}\n{"model": "m"}\n')
        again = bp.Proxy("AKIAXXXXXXXXXXXXXXXX", "s" * 40, LOCAL, usage_file=self.usage, models=())
        self.addCleanup(lambda: os.close(again.fd))
        self.assertEqual((again.calls, again.runs), (2, {"r1": 1, bp.NO_RUN: 1}))


class RunTokenWiringTests(unittest.TestCase):
    def test_the_agent_run_puts_the_run_word_into_the_token_as_run_token_does(self):
        info = {"token": "T" * 24, "run_cap": 150, "slice_cap": 600}
        env = {proxyaccess.URL_ENV: "http://127.0.0.1:41234", proxyaccess.TOKEN_ENV: info["token"]}
        _url, token = proxyaccess.found(env, "r-1234")
        self.assertEqual(token, proxylaunch.run_token(info, "r-1234")["token"])
        src = (Path(__file__).resolve().parent.parent / "umwayi" / "agents.py").read_text(encoding="utf-8")
        self.assertEqual(src.count('proxyaccess.found(os.environ, (self.budget or {}).get("run"), self.agent.name)'), 2)  # both harness routes


class OvershootArithmeticTests(unittest.TestCase):
    def test_the_worst_overshoot_numbers_of_the_doc(self):
        # micros per call at the model's own window and largest output; prices in micros per 1M tokens (deploy/bedrock_bench.py PRICES)
        price = {"qwen.qwen3-coder-next": (500_000, 1_200_000), "global.amazon.nova-2-lite-v1:0": (300_000, 2_500_000), "amazon.nova-micro-v1:0": (35_000, 140_000)}
        def call(model, tin, tout):
            return (tin * price[model][0] + tout * price[model][1]) // 1_000_000
        self.assertEqual(call("qwen.qwen3-coder-next", 20_000, 1_000), 11_200)  # the call the doc uses
        self.assertEqual(call("qwen.qwen3-coder-next", *ab.LIMITS["qwen.qwen3-coder-next"][:2]), 147_200)
        self.assertEqual(call("global.amazon.nova-2-lite-v1:0", 1_000_000, 64_000), 460_000)
        self.assertEqual(60 * 11_200 // 10_000, 67)
        self.assertEqual(150 * 11_200 // 10_000, 168)
        self.assertEqual(600 * 11_200 // 10_000, 672)


if __name__ == "__main__":
    unittest.main()
