"""G-0706g: one classifier of why a helper call failed (umwayi/failcause.py). Only a real sign in word says not signed in; every other failure
prints its own exact issue. Real reply shapes of tests/fixtures/failcause_texts.json (read on the Mac, 2026-12-26, redacted). No network."""
import json
import os
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, signin_assist as sa
from umwayi import failcause as fc

ROWS = json.loads((Path(__file__).parent / "fixtures" / "failcause_texts.json").read_text(encoding="utf-8"))


def runner_of(code, text):
    def run(argv, **kw):
        return types.SimpleNamespace(returncode=code, stdout=text.encode(), stderr=b"")
    return run


class Fixtures(unittest.TestCase):
    def test_every_real_text_has_its_cause(self):
        for row in ROWS:
            cause, detail = fc.classify(row["cli"], row["code"], row["text"], False)
            self.assertEqual(cause, row["cause"], row)
            if "reset" in row:
                self.assertEqual(detail, row["reset"], row)

    def test_every_cli_of_the_probe_table_has_a_text(self):
        have = {r["cli"] for r in ROWS}
        for cli in ("droid", "vibe", "agy", "kimi", "amp", "muse", "cursor", "grok", "opencode", "claude", "codex", "copilot", "hermes"):
            self.assertIn(cli, have)

    def test_the_state_of_each_text_by_probe(self):
        for row in ROWS:
            if row["cli"] not in sa.PROBE or not row["text"]:
                continue
            state = sa.state_of(row["cli"], "/h", {}, runner_of(row["code"], row["text"]), which=lambda p: "/bin/" + p)
            want = {"not_signed_in": sa.NOT_SIGNED, "out_of_usage": sa.OUT_OF_USAGE, "model_unavailable": sa.OUT_OF_USAGE}.get(row["cause"], sa.UNKNOWN)
            self.assertEqual(state, want, row)


class Rules(unittest.TestCase):
    def test_a_bare_non_zero_exit_is_never_not_signed_in(self):
        for code in (1, 2, 3, 4, 255):
            cause, detail = fc.classify("vibe", code, "", False)
            self.assertEqual(cause, fc.UNKNOWN)
            self.assertEqual(detail, f"failed, exit {code}")

    def test_unknown_text_keeps_the_first_120_characters_redacted(self):
        text = "something broke " * 20 + " mail me@example.com"
        cause, detail = fc.classify("kimi", 1, text, False)
        self.assertEqual(cause, fc.UNKNOWN)
        self.assertTrue(detail.startswith("failed, exit 1: something broke"))
        self.assertLessEqual(len(detail), len("failed, exit 1: ") + 120)
        cause, detail = fc.classify("kimi", 1, "oops me@example.com code ABCD-EFGH token sk-abcdefghijklmnopqrstuvwx", False)
        for secret in ("me@example.com", "ABCD-EFGH", "sk-abcdefghijklmnop"):
            self.assertNotIn(secret, detail)

    def test_a_timeout_is_never_not_signed_in(self):
        self.assertEqual(fc.classify("droid", None, "", True)[0], fc.TIMEOUT)
        self.assertEqual(fc.classify("droid", 1, "not logged in", True)[0], fc.TIMEOUT)
        self.assertEqual(sa.judge(None, "", True), sa.UNKNOWN)

    def test_a_signal_is_a_crash_and_a_missing_program_is_not_installed(self):
        self.assertEqual(fc.classify("grok", -9, "", False), (fc.CRASHED, "signal 9"))
        self.assertEqual(fc.classify("grok", 137, "", False)[0], fc.CRASHED)
        self.assertEqual(fc.classify("grok", 127, "sh: grok: command not found", False)[0], fc.NOT_INSTALLED)
        self.assertEqual(fc.classify("grok", None, "", False)[0], fc.NOT_INSTALLED)

    def test_usage_and_rate_and_network_and_model(self):
        self.assertEqual(fc.classify("x", 1, "HTTP 429 Too Many Requests", False)[0], fc.RATE_LIMITED)
        self.assertEqual(fc.classify("x", 1, "429 RESOURCE_EXHAUSTED quota", False)[0], fc.OUT_OF_USAGE)
        self.assertEqual(fc.classify("x", 1, "connect ECONNREFUSED 127.0.0.1:1", False)[0], fc.NETWORK)
        self.assertEqual(fc.classify("x", 1, "model gpt-9 not found", False)[0], fc.MODEL_UNAVAILABLE)

    def test_a_real_sign_in_word_wins_over_a_usage_word(self):
        self.assertEqual(fc.classify("agy", 1, "quota reached but 401 unauthorized", False)[0], fc.NOT_SIGNED_IN)

    def test_exit_zero(self):
        self.assertEqual(fc.classify("vibe", 0, "ok", False), (fc.SIGNED_IN_OK, ""))
        self.assertEqual(fc.classify("vibe", 0, "Not signed in", False)[0], fc.UNKNOWN)

    def test_judge_gives_not_signed_only_for_a_sign_in_cause(self):
        self.assertEqual(sa.judge(1, "", False), sa.UNKNOWN)
        self.assertEqual(sa.judge(2, "boom", False), sa.UNKNOWN)
        self.assertEqual(sa.judge(1, "401 Unauthorized", False), sa.NOT_SIGNED)

    def test_muse_non_zero_without_a_sign_in_word_is_not_not_signed(self):
        causes = {}
        state = sa.state_of("muse", "/h", {}, runner_of(1, "muse usage: network error"), which=lambda p: "/bin/" + p, causes=causes)
        self.assertEqual(state, sa.UNKNOWN)
        self.assertEqual(causes["muse"][0], fc.NETWORK)
        self.assertEqual(sa.state_of("muse", "/h", {}, runner_of(1, "muse usage: not logged in: run `muse login` first"), which=lambda p: "/bin/" + p), sa.NOT_SIGNED)


class Lines(unittest.TestCase):
    def test_the_exact_lines(self):
        self.assertEqual(fc.line("agy", fc.OUT_OF_USAGE, "in about 124 h"), "agy: out of usage, resets in about 124 h. Signed in: no sign in is needed; it comes back by itself.")
        self.assertEqual(fc.line("droid", fc.TIMEOUT, "timed out", 150), "droid: timed out after 150 s. Nothing is needed from the owner if it is transient.")
        self.assertIn("cursor: model unavailable on the free plan", fc.line("cursor", fc.MODEL_UNAVAILABLE))
        self.assertEqual(fc.line("vibe", fc.UNKNOWN, "failed, exit 1: boom"), "vibe: failed, exit 1: boom")
        self.assertIn("Fix: sign in", fc.line("grok", fc.NOT_SIGNED_IN))
        for cause in fc.CAUSES:
            if cause != fc.NOT_SIGNED_IN:
                self.assertNotIn("Fix: sign in", fc.line("x", cause, "d"), cause)

    def test_main_prints_each_cause_and_never_says_sign_in_for_others(self):
        for row in ROWS:
            if row["cli"] not in sa.PROBE or not row["text"] or row["cause"] in ("not_signed_in", "out_of_usage"):
                continue
            lines = []
            sa.main(["--home", tempfile.mkdtemp(), "--only", row["cli"], "--check"], environ={}, out=lines.append, tty=False,
                    runner=runner_of(row["code"], row["text"]), which=lambda p: "/bin/" + p)
            joined = "\n".join(lines)
            self.assertIn(f"{row['cli']}: ", joined)
            self.assertNotIn("is not signed in", joined)
            self.assertNotIn("Fix: sign in", joined)

    def test_signin_lines_name_the_cause(self):
        out = []
        P = types.SimpleNamespace(id="self")
        container.signin_lines(P, {}, {"droid": ["u-droid"], "vibe": ["u-vibe"], "agy": ["u-agy"]}, out.append,
                               causes={"droid": (fc.TIMEOUT, "timed out", 150), "vibe": (fc.UNKNOWN, "failed, exit 1: boom", 150),
                                       "agy": (fc.OUT_OF_USAGE, "in about 124 h", 150)})
        self.assertIn("project self: Sign-in check: droid: timed out after 150 s. Nothing is needed from the owner if it is transient.", out)
        self.assertIn("project self: Sign-in check: vibe: failed, exit 1: boom", out)
        container.signin_lines(P, {"agy": sa.OUT_OF_USAGE}, {}, out.append, causes={"agy": (fc.OUT_OF_USAGE, "in about 124 h", 150)})
        self.assertIn("project self: Sign-in check: agy out of free usage (not a sign in problem; resets in about 124 h); its agents are not drawn until the usage comes back", out)

    def test_the_probe_of_a_slice_keeps_the_cause(self):
        project = types.SimpleNamespace(id="toy", home=tempfile.mkdtemp(), user="umwayi-toy")
        run = runner_of(1, "")
        probe = container.signin_probe(project, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, runner=run, direct=True)
        self.assertIsNone(probe("vibe"))
        self.assertEqual(probe.causes["vibe"][:2], (fc.UNKNOWN, "failed, exit 1"))


class StaleLogin(unittest.TestCase):
    def _main(self, code, text):
        home = tempfile.mkdtemp()
        path = os.path.join(home, sa.login_paths("droid")[0])
        os.makedirs(os.path.dirname(path) or home, exist_ok=True)
        with open(path, "w") as f:
            f.write("x")
        asked = []
        sa.main(["--home", home, "--only", "droid"], environ={}, out=lambda s: None, ask=lambda q: asked.append(q) or "y", tty=True,
                runner=runner_of(code, text), which=lambda p: "/bin/" + p, call=lambda *a, **k: 0)
        return os.path.exists(path), asked

    def test_login_files_are_deleted_only_for_not_signed_in(self):
        for code, text in ((1, ""), (2, "boom"), (3, "Individual quota reached"), (1, "connect ECONNREFUSED")):
            exists, asked = self._main(code, text)
            self.assertTrue(exists, (code, text))
            self.assertEqual(asked, [], (code, text))
        exists, asked = self._main(1, "Error: Authentication failed. Please log in")
        self.assertFalse(exists)
        self.assertEqual(len(asked), 1)


if __name__ == "__main__":
    unittest.main()
