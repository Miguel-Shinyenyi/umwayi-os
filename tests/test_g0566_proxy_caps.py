"""G-0566: the credential proxy caps per slice and per run, the stop line written during a slice, the proxy spend in the 5 percent stop, the constant
time token compare. No network, no AWS call: the fake upstream of the G-0560 tests stands in for Bedrock."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import bedrockproxy as bp
from deploy import container, proxylaunch
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase
from umwayi import bedrockgate, units


def rate(v):
    return units.Rate(v, "2026-12-23", "owner")


MODELS = {"qwen.qwen3-coder-next": {"input": rate(500_000), "output": rate(1_200_000)}}
TODAY = "2026-12-24"
READINGS = {"bedrock": SimpleNamespace(total_uu=12000, left_uu=12000, read="2026-12-23")}


def ledger(spent_uu):
    run = SimpleNamespace(date="2026-12-23", platform="bedrock", agent="a", micros=spent_uu * 10_000, provider="")
    return SimpleNamespace(reserves={"r1": run}, settles={})


class CapTests(ProxyBase):
    def test_a_run_word_has_its_own_cap_and_the_slice_cap_holds_over_all_runs(self):
        self.proxy.run_calls, self.proxy.max_calls = 2, 5
        a, b = f"{LOCAL}~runA", f"{LOCAL}~runB"
        codes = [self.call(f"/model/{GPT_PATH}/converse", token=a)[0] for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        status, data = self.call(f"/model/{GPT_PATH}/converse", token=a)
        self.assertEqual(json.loads(data)["message"], bp.LINES["run_cap"])
        self.assertEqual([self.call(f"/model/{GPT_PATH}/converse", token=b)[0] for _ in range(2)], [200, 200])  # a new run starts at 0
        self.assertEqual(self.call(f"/model/{GPT_PATH}/converse")[0], 200)  # the plain slice token counts under the no word bucket (G-0570)
        self.assertEqual(self.proxy.calls, 5)
        status, data = self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runC")
        self.assertEqual((status, json.loads(data)["message"]), (429, bp.LINES["cap"]))  # the slice cap, 5 calls
        self.assertEqual(len(self.up.seen), 5)  # a refused call never reached the upstream
        self.assertEqual(self.proxy.runs, {"runA": 2, "runB": 2, bp.NO_RUN: 1})  # G-0570: a call with no run word is counted under one word

    def test_the_path_to_the_upstream_has_no_token_and_no_run_word(self):
        self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~run1")
        self.assertNotIn("run1", json.dumps(self.up.seen, default=str))
        self.assertNotIn(LOCAL, json.dumps(self.up.seen, default=str))

    def test_a_bad_run_word_or_a_run_word_with_a_wrong_token_is_refused(self):
        for token in (f"{LOCAL}~", f"{LOCAL}~a%20b", f"{LOCAL}~" + "x" * 41, "wrongtoken~run1", f"{LOCAL}x~run1"):
            status, data = self.call(f"/model/{GPT_PATH}/converse", token=token)
            self.assertEqual((status, json.loads(data)["message"]), (403, bp.LINES["token"]), token)
        self.assertEqual(self.up.seen, [])

    def test_rotating_run_words_meets_the_word_limit(self):
        self.proxy.max_calls, self.proxy.run_calls = 10_000, bp.RUN_CALLS  # G-0706a: the proxy has no caps by default, so this test asks for the run cap by number
        for i in range(bp.MAX_RUNS):
            self.assertIsNone(self.proxy.reserve_call(f"w{i}"))
        self.assertEqual(self.proxy.reserve_call("one-more"), (429, bp.LINES["run_cap"]))
        self.assertIsNone(self.proxy.reserve_call("w0"))  # a known word goes on

    def test_the_defaults_and_the_arithmetic(self):
        self.assertEqual((bp.RUN_CALLS, bp.SLICE_CALLS, bp.MAX_CALLS), (150, 600, 600))
        # a run of 150 UU = US$1.50 = 1_500_000 micros; the dearest of the eight models: qwen coder next, 0.50 in and 1.20 out per 1M tokens;
        # one agent call of 20000 tokens in and 1000 out costs 20000*0.50 + 1000*1.20 = 11_200 micros: 1_500_000 // 11_200 = 133 calls
        self.assertEqual(1_500_000 // (20_000 * 500_000 // 1_000_000 + 1_000 * 1_200_000 // 1_000_000), 133)
        self.assertGreaterEqual(bp.RUN_CALLS, 133)
        self.assertEqual(bp.SLICE_CALLS, 4 * bp.RUN_CALLS)  # the 600 UU of the whole harness test: four runs at the full cap

    def test_the_compare_is_compare_digest_and_a_wrong_token_of_the_same_length_is_refused(self):
        wrong = "X" + LOCAL[1:]
        self.assertEqual(len(wrong), len(LOCAL))
        with mock.patch.object(bp.hmac, "compare_digest", wraps=bp.hmac.compare_digest) as spy:
            status, data = self.call(f"/model/{GPT_PATH}/converse", token=wrong)
            self.assertEqual((status, json.loads(data)["message"]), (403, bp.LINES["token"]))
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(spy.call_args[0], (wrong.encode(), LOCAL.encode()))
            self.assertEqual(self.call(f"/model/{GPT_PATH}/converse")[0], 200)
            self.assertEqual(spy.call_count, 2)


class LaunchTests(unittest.TestCase):
    def test_run_token_gives_token_word_and_cap(self):
        info = {"token": LOCAL, "run_cap": 150, "slice_cap": 600}
        got = proxylaunch.run_token(info, "run-0007/../x")
        self.assertEqual(got, {"token": LOCAL + "~run-0007x", "run": "run-0007x", "cap": 150})
        self.assertRegex(proxylaunch.run_token(info)["run"], r"^[0-9a-f]{16}$")
        self.assertEqual(len(proxylaunch.run_token(info, "a" * 99)["run"]), 40)

    def test_running_passes_both_caps_and_yields_the_stop_file(self):
        from tests.test_g0560_bedrock_proxy import LauncherTests
        popen, argvs = LauncherTests().popen_of("bedrockproxy listening 127.0.0.1:41999\n")
        with proxylaunch.running("/logins/u/.aws", popen=popen, make_token=lambda: LOCAL, timeout_s=2, getuid=lambda: 0, max_calls=600, run_calls=150) as info:
            self.assertEqual((info["slice_cap"], info["run_cap"], info["token"]), (600, 150, LOCAL))
            self.assertTrue(info["stop_file"].endswith("stop.txt"))
        argv = argvs[0][0]
        self.assertEqual((argv[argv.index("--max-calls") + 1], argv[argv.index("--run-calls") + 1]), ("600", "150"))
        self.assertNotIn(LOCAL, argv)

    def test_usage_by_model(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "u.jsonl")
        open(f, "w").write('{"model":"m1","bytes_in":10,"bytes_out":5}\nbad\n{"model":"m1","bytes_in":2,"bytes_out":1}\n{"model":"m2","bytes_in":1,"bytes_out":1}\n')
        self.assertEqual(proxylaunch.usage_by_model(f), {"m1": (2, 12, 6), "m2": (1, 1, 1)})
        self.assertEqual(proxylaunch.usage_by_model(os.path.join(d, "none")), {})


class StopWatcherTests(unittest.TestCase):
    class Done:
        """A fake clock: wait(seconds) records the wait and says finished after `turns` waits."""
        def __init__(self, turns):
            self.turns, self.waits = turns, []

        def wait(self, seconds):
            self.waits.append(seconds)
            return len(self.waits) > self.turns

    def test_the_watcher_asks_every_30_seconds_and_writes_the_line_when_the_verdict_says_stop(self):
        d = tempfile.mkdtemp()
        stop = os.path.join(d, "stop.txt")
        verdicts = iter([None, RuntimeError("ledger busy"), "Bedrock: stop, 5 percent of the credits is left (left 560 UU of 12000)"])

        def verdict():
            v = next(verdicts)
            if isinstance(v, Exception):
                raise v
            return v
        done, lines = self.Done(10), []
        got = container.watch_stop(stop, verdict, done, out=lines.append)
        self.assertEqual(done.waits, [5, 5, 5])
        self.assertEqual(Path(stop).read_text(encoding="utf-8"), got)
        self.assertEqual(oct(os.stat(stop).st_mode & 0o777), "0o600")
        self.assertFalse(os.path.exists(stop + ".none"))
        # the proxy refuses every call with that line
        p = bp.Proxy("k", "s", LOCAL, stop_file=stop, models=("m",))
        self.assertEqual(p.reserve_call("r"), (403, got))
        self.assertEqual(len(lines), 1)

    def test_no_stop_means_no_file_and_the_loop_ends_when_the_slice_ends(self):
        d = tempfile.mkdtemp()
        stop = os.path.join(d, "stop.txt")
        done = self.Done(2)
        self.assertIsNone(container.watch_stop(stop, lambda: None, done))
        self.assertEqual(done.waits, [5, 5, 5])
        self.assertFalse(os.path.exists(stop))

    def test_harness_proxy_runs_the_watcher_during_the_slice_and_ends_it(self):
        lines, d = [], tempfile.mkdtemp()
        stop = os.path.join(d, "stop.txt")
        popen, _ = __import__("tests.test_g0560_bedrock_proxy", fromlist=["x"]).LauncherTests().popen_of("bedrockproxy listening 127.0.0.1:41999\n")

        def starter(folder, **kw):
            real = proxylaunch.running(folder, popen=popen, make_token=lambda: LOCAL, timeout_s=2, getuid=lambda: 0, workdir=d, **kw)
            return real
        with container.harness_proxy("/logins/u", {"UMWAYI_CLI_BEDROCK_AIDER": "1"}, lines.append, "p1", starter=starter,
                                     verdict=lambda: "Bedrock: stop, test", every=0.01):
            for _ in range(200):
                if os.path.exists(stop):
                    break
                time.sleep(0.01)
            self.assertEqual(Path(stop).read_text(encoding="utf-8"), "Bedrock: stop, test")
        # G-0706a (E37-17): the owner's open budget mode limits nothing, so the proxy has no call cap by default and the line says so
        self.assertIn("no call cap of its own", lines[0])

    def test_the_ledger_spend_of_a_root_with_no_files_is_zero(self):
        self.assertEqual(container.ledger_spend(tempfile.mkdtemp()), 0)


class ProxySpendTests(unittest.TestCase):
    BY_MODEL = {"qwen.qwen3-coder-next": (40, 4_000_000, 400_000), "x.unknown": (3, 400_000, 40_000)}

    def test_worked_numbers(self):
        # known model: 4_000_000 bytes in = 1_000_000 tokens at 500_000 micros per 1M = 500_000 micros; 400_000 bytes out = 100_000 tokens at 1_200_000 = 120_000
        # unknown model: priced at the worst case, 2_500_000 micros per 1M (the owner price rule, above the dearest known 1_200_000):
        # 100_000 tokens in = 250_000 micros and 10_000 tokens out = 25_000 micros. Together 895_000 micros = US$0.895 = 89.5 UU, rounded up to 90 UU.
        self.assertEqual(bedrockgate.proxy_uu(self.BY_MODEL, MODELS), 90)
        self.assertEqual(bedrockgate.proxy_uu({"qwen.qwen3-coder-next": (1, 4_000_000, 400_000)}, MODELS), 62)
        self.assertEqual(bedrockgate.proxy_uu({}, MODELS), 0)
        # a worse known rate raises the unknown price: 9_000_000 micros per 1M output beats the 2_500_000 floor
        dear = {"d": {"input": rate(100), "output": rate(9_000_000)}}
        self.assertEqual(bedrockgate.proxy_uu({"u": (1, 0, 4_000_000)}, dear), 900)  # 1_000_000 tokens at 9_000_000 micros = US$9 = 900 UU

    def test_the_larger_of_ledger_and_proxy_counts_never_both(self):
        proxy = 90
        # the stop is at left <= 600 UU of 12000. Ledger before the slice: 11_250 UU.
        # (a) the agents reported nothing this slice (ledger still 11_250): extra 90, left = 12000 - 11250 - 90 = 660, no stop
        self.assertEqual(bedrockgate.extra_uu(11_250, 11_250, proxy), 90)
        self.assertEqual(bedrockgate.status(READINGS, ledger(11_250), TODAY, (), proxy, 11_250), (660, 12000))
        self.assertIsNone(bedrockgate.check(READINGS, ledger(11_250), TODAY, (), proxy, 11_250))
        # (b) the proxy sees 90 more: ledger before 11_300, nothing reported: left = 12000 - 11300 - 90 = 610; still no stop
        self.assertIsNone(bedrockgate.check(READINGS, ledger(11_300), TODAY, (), proxy, 11_300))
        # (c) 11_320 before: left 590, the proxy spend alone crosses the stop line
        self.assertIn("stop", bedrockgate.check(READINGS, ledger(11_320), TODAY, (), proxy, 11_320))
        self.assertEqual(bedrockgate.status(READINGS, ledger(11_320), TODAY, (), proxy, 11_320), (590, 12000))
        # (d) the agent reported 100 UU in the slice (ledger 11_420, baseline 11_320): 90 < 100, extra 0, nothing counted twice: left 580 (ledger alone)
        self.assertEqual(bedrockgate.extra_uu(11_420, 11_320, proxy), 0)
        self.assertEqual(bedrockgate.status(READINGS, ledger(11_420), TODAY, (), proxy, 11_320), (580, 12000))
        self.assertEqual(bedrockgate.status(READINGS, ledger(11_420), TODAY, ()), (580, 12000))  # as without the proxy
        # (e) the agent reported 40 UU (ledger 11_360, baseline 11_320): the larger is the proxy's 90, extra 50: left = 12000 - 11360 - 50 = 590
        self.assertEqual(bedrockgate.status(READINGS, ledger(11_360), TODAY, (), proxy, 11_320), (590, 12000))

    def test_no_proxy_changes_nothing(self):
        self.assertEqual(bedrockgate.status(READINGS, ledger(500), TODAY), bedrockgate.status(READINGS, ledger(500), TODAY, (), 0, 0))
        self.assertEqual(bedrockgate.line(READINGS, ledger(500), TODAY), bedrockgate.line(READINGS, ledger(500), TODAY, ()))


if __name__ == "__main__":
    unittest.main()
