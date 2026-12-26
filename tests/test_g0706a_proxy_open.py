"""G-0706a (E37-17, e2e37 lines 428 and 791: the Bedrock proxy answered 429 'own cap' for 11 of 33 calls, so open budget mode was limited).
The proxy has no call cap of its own by default. Only the real upstream 429 and the 5 percent stop file (403) limit it. A cap is still
there when a caller asks for one by number (the tests of G-0566 do). No network: the fake upstream of the G-0560 tests stands in for Bedrock."""
from __future__ import annotations

import io
import json
import unittest
from unittest import mock

from deploy import bedrockproxy as bp
from deploy import proxylaunch
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, LauncherTests as LauncherBase, ProxyBase


class OpenProxyTests(ProxyBase):
    def test_a_default_proxy_never_answers_429_own_cap_for_a_run_or_a_slice(self):
        # old code: the 151st call of one run word was refused with the run cap line, the 601st call with the slice cap line
        results = [self.proxy.reserve_call("runA") for _ in range(bp.SLICE_CALLS + 50)]
        self.assertEqual(results, [None] * (bp.SLICE_CALLS + 50))
        self.assertEqual(self.proxy.calls, bp.SLICE_CALLS + 50)

    def test_rotating_run_words_past_the_word_limit_are_not_refused(self):
        words = [self.proxy.reserve_call(f"w{i}") for i in range(bp.MAX_RUNS + 10)]
        self.assertEqual(words, [None] * (bp.MAX_RUNS + 10))
        self.assertLessEqual(len(self.proxy.runs), bp.MAX_RUNS + 1)  # the memory stays bounded

    def test_a_real_call_past_the_old_run_cap_reaches_the_upstream_with_200(self):
        self.proxy.calls = bp.SLICE_CALLS + 5
        self.proxy.runs["runA"] = bp.RUN_CALLS + 5
        status, _ = self.call(f"/model/{GPT_PATH}/converse", token=f"{LOCAL}~runA")
        self.assertEqual(status, 200)
        self.assertEqual(len(self.up.seen), 1)

    def test_the_stop_file_still_refuses_with_403_without_a_cap(self):
        self.stop.write_text("Bedrock: stop, test", encoding="utf-8")
        status, data = self.call(f"/model/{GPT_PATH}/converse")
        self.assertEqual((status, json.loads(data)["message"]), (403, "Bedrock: stop, test"))
        self.assertEqual(self.up.seen, [])

    def test_a_cap_asked_for_by_number_still_refuses(self):
        self.proxy.max_calls, self.proxy.run_calls = 3, 2
        self.assertEqual([self.proxy.reserve_call("r") is None for _ in range(3)], [True, True, False])


class LauncherDefaultTests(unittest.TestCase):
    def test_the_launcher_and_the_command_line_default_to_no_cap(self):
        popen, argvs = LauncherBase().popen_of("bedrockproxy listening 127.0.0.1:41999\n")
        with proxylaunch.running("/logins/u/.aws", popen=popen, make_token=lambda: LOCAL, timeout_s=2, getuid=lambda: 0) as info:
            self.assertEqual((info["slice_cap"], info["run_cap"]), (0, 0))
        argv = argvs[0][0]
        self.assertEqual((argv[argv.index("--max-calls") + 1], argv[argv.index("--run-calls") + 1]), ("0", "0"))

    def test_the_proxy_main_keeps_zero_as_no_cap(self):
        seen = {}

        class Spy:
            def __init__(self, *a, **kw):
                seen.update(kw)
                raise SystemExit(0)
        with mock.patch.object(bp, "Proxy", Spy), mock.patch.object(bp, "load_credentials", return_value=("a", "b", None)):
            with self.assertRaises(SystemExit):
                bp.main(["--credentials-dir", "x", "--usage-file", "u"], stdin=io.StringIO(LOCAL + "\n"), stdout=io.StringIO())
        self.assertEqual((seen["max_calls"], seen["run_calls"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
