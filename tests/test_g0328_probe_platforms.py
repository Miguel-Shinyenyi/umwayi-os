"""G-0328: what the first probe on Modal showed (2026-12-18) and the platform probe. Codex printed a stdin line and exited 1,
Copilot refused `--reasoning-effort medium` with its default model, Kimi's cause hid behind its banner line, Vibe answered with
exit 0 behind a key reading line, and Claude Code, Muse and OpenCode were not probed at all. The Modal run is the only proof of
each fix; these tests pin what the code now does, with fakes (no program, no network)."""
from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

from deploy import container
from umwayi import routeprobe, routetable

REPO = pathlib.Path(__file__).resolve().parents[1]
TOKEN = "tok" + "X9" * 10  # a made up value: not a key shape, 23 characters
ADMIN = "UMWAYI_ADMIN_OWNER"


class Done:
    def __init__(self, code, out=b""):
        self.returncode, self.stdout = code, out


class RouteFlagTests(unittest.TestCase):
    """Read from `codex exec --help` and `copilot --help` on 2026-12-18."""

    def test_copilot_sends_no_effort_with_its_default_model_and_keeps_it_with_a_named_one(self):
        r = routetable.ROUTES["copilot"]
        quiet = ["--no-auto-update", "--no-color", "--silent"]  # G-0373: the audited words of `copilot --help`
        self.assertEqual(routetable.command_argv(r, "c", None, "P"), ["c"] + quiet + ["-p", "P"])
        self.assertEqual(routetable.command_argv(r, "c", "m1", "P"), ["c", "--model", "m1", "--reasoning-effort", "medium"] + quiet + ["-p", "P"])

    def test_other_routes_keep_their_effort_with_the_default_model(self):
        self.assertEqual(routetable.command_argv(routetable.ROUTES["hermes"], "h", None, "P"), ["h", "chat", "--reasoning", "medium", "-q", "P"])
        self.assertTrue(routetable.validate() == [])

    def test_codex_skips_the_git_repo_check_and_takes_the_prompt_as_its_argument(self):
        r = routetable.ROUTES["codex"]
        self.assertEqual(routetable.command_argv(r, "c", None, "P"), ["c", "exec", "-c", "model_reasoning_effort=medium", "--color", "never", "--skip-git-repo-check", "P"])
        self.assertEqual(routetable.command_argv(r, "c", "m1", "P"),
                         ["c", "exec", "-m", "m1", "-c", "model_reasoning_effort=medium", "--color", "never", "--skip-git-repo-check", "P"])

    def test_kimi_is_unchanged_its_help_lists_dash_p_as_the_one_prompt_flag(self):
        self.assertEqual(routetable.command_argv(routetable.ROUTES["kimi"], "k", None, "P"), ["k", "-p", "P"])

    def test_the_sweep_records_no_effort_for_a_copilot_try_that_sent_none(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(routeprobe.shutil, "which", return_value="/bin/copilot"), \
                mock.patch.dict(os.environ, {"TMPDIR": tmp}):
            seen = []

            def run(argv, **kw):
                seen.append(list(argv))
                return Done(0, b"ready\n")

            routeprobe.sweep(tmp, "copilot", run=run)
            import json
            rec = json.loads((pathlib.Path(tmp) / ".umwayi" / "probes.json").read_text())["probes"]["copilot"]["sweep"]
        self.assertNotIn("--reasoning-effort", seen[0])
        self.assertEqual(rec["attempts"][0]["effort"], "none")


class AnsweredTests(unittest.TestCase):
    def test_a_preamble_then_ready_is_answered(self):
        text = "Reading API keys from the system keyring (set them as environment variables to skip this)\nready\n"
        self.assertTrue(routeprobe.answered(0, False, text))

    def test_a_preamble_alone_is_not(self):
        self.assertFalse(routeprobe.answered(0, False, "Reading API keys from the system keyring (set them)\n"))

    def test_an_error_text_with_the_word_is_not_answered_when_the_exit_code_is_one(self):
        self.assertFalse(routeprobe.answered(1, False, "Error: the CLI is not ready\n"))

    def test_a_time_out_a_long_line_and_an_empty_text_are_not_and_a_later_line_may_follow(self):
        self.assertFalse(routeprobe.answered(0, True, "ready\n"))
        self.assertFalse(routeprobe.answered(0, False, "ready " + "x" * 80 + "\n"))
        self.assertTrue(routeprobe.answered(0, False, "ready\nbut then something else\n"))  # G-0331: any line may be the answer
        self.assertFalse(routeprobe.answered(0, False, ""))
        self.assertFalse(routeprobe.answered(0, False, None))

    def test_case_and_punctuation_do_not_matter(self):
        self.assertTrue(routeprobe.answered(0, False, "Ready.\n"))
        self.assertTrue(routeprobe.answered(0, False, "\n\nREADY!\n\n"))

    def test_the_sweep_calls_a_vibe_style_run_working_and_keeps_the_measured_shape(self):
        out = b"Reading API keys from the system keyring (set them as environment variables to skip this)\nready\n"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(routeprobe.shutil, "which", return_value="/bin/vibe"), \
                mock.patch.dict(os.environ, {"TMPDIR": tmp}):
            reply = routeprobe.sweep(tmp, "vibe", run=lambda argv, **kw: Done(0, out))
            import json
            rec = json.loads((pathlib.Path(tmp) / ".umwayi" / "probes.json").read_text())["probes"]["vibe"]["sweep"]
        self.assertEqual(reply.code, 0)
        self.assertEqual(rec["working_model"], "default")
        self.assertEqual(rec["attempts"][0]["output_shape"], "many lines")

    def test_the_sweep_does_not_call_an_exit_one_error_with_the_word_working(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(routeprobe.shutil, "which", return_value="/bin/vibe"), \
                mock.patch.dict(os.environ, {"TMPDIR": tmp}):
            routeprobe.sweep(tmp, "vibe", run=lambda argv, **kw: Done(1, b"ready\n"))
            import json
            rec = json.loads((pathlib.Path(tmp) / ".umwayi" / "probes.json").read_text())["probes"]["vibe"]["sweep"]
        self.assertIsNone(rec["working_model"])


class ScrubLinesTests(unittest.TestCase):
    def test_up_to_three_lines_each_through_the_allowlist(self):
        got = container.scrub_lines("kimi version 2.10.1\n\nerror: bad flag\nthird\nfourth\n")
        self.assertEqual(got, ["kimi version 2.10.1", "error: bad flag", "third"])

    def test_a_line_that_is_mostly_secret_is_skipped_and_the_next_one_is_used(self):
        secret = "sk" + "A1b2" * 12
        got = container.scrub_lines(secret + "\nsecond\nthird\nfourth\n")
        self.assertEqual(got, ["second", "third", "fourth"])

    def test_each_line_is_cut_to_the_status_head_length_and_an_email_goes(self):
        got = container.scrub_lines("word " * 100 + "\nthe user someone@example.test is signed in on this machine today\n")
        self.assertEqual(len(got[0]), container.STATUS_HEAD_MAX)
        self.assertNotIn("someone@example.test", got[1])

    def test_not_text_gives_nothing(self):
        self.assertEqual(container.scrub_lines(None), [])
        self.assertEqual(container.scrub_lines(b"x"), [])
        self.assertEqual(container.scrub_lines(""), [])


class PlatformProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "home")
        self.cwd = os.path.join(self.tmp.name, "cwd")
        os.makedirs(self.home)
        os.makedirs(self.cwd)
        self.calls = []
        self.lines = []

    def export(self):
        path = os.path.join(self.home, container.OPENCODE_EXPORT)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("{}")
        return path

    def probe(self, outputs=None, codes=None, environ=None, present=("muse", "opencode"), missing=(), raises=None):
        def run(argv, **kw):
            self.calls.append((list(argv), dict(kw.get("env") or {}), kw))
            if raises is not None and "run" in argv[-6:] and "import" not in argv:
                raise raises
            tool = os.path.basename(argv[argv.index("--") + 1]) if "--" in argv else argv[0]
            return Done((codes or {}).get(tool, 0), (outputs or {}).get(tool, b"ready\n"))

        env = {"PATH": "/usr/bin", "LANG": "C.UTF-8", ADMIN: "b763290f3fab2d3d"}
        env.update({"CLAUDE_CODE_OAUTH_TOKEN": TOKEN} if environ is None else environ)
        return container.probe_platforms(self.home, self.cwd, {"present": list(present)}, run, self.lines.append, env,
                                         which=lambda c: None if c in missing else "/usr/bin/" + c)

    def turns(self):
        return [c for c in self.calls if "import" not in c[0]]

    def test_each_platform_prints_ok_and_returns_a_dict(self):
        self.export()
        out = self.probe()
        self.assertEqual(out, {"claude": {"ok": True}, "muse": {"ok": True}, "opencode": {"ok": True}})
        for name in ("claude", "muse", "opencode"):
            self.assertIn(f"probe_platforms: {name}: ok, model " + ("opencode/big-pickle" if name == "opencode" else "default"),
                          self.lines)

    def test_the_commands_are_the_ones_read_from_the_help_and_the_run_flags(self):
        self.export()
        self.probe()
        by = {os.path.basename(c[0][c[0].index("--") + 1]): c[0][c[0].index("--") + 2:] for c in self.turns()}
        self.assertEqual(by["claude"], ["-p", routeprobe.PROMPT, "--no-session-persistence"])
        self.assertEqual(by["opencode"], ["run", "--standalone", "-m", "opencode/big-pickle", routeprobe.PROMPT])
        self.assertEqual(by["muse"][0], "exec")
        self.assertEqual(by["muse"][-1], routeprobe.PROMPT)
        self.assertIn("--disable-shell", by["muse"])

    def test_every_turn_runs_as_the_probe_user_with_a_built_from_nothing_environment(self):
        self.export()
        self.probe()
        for argv, env, kw in self.turns():
            self.assertEqual([os.path.basename(argv[0]), *argv[1:4]], ["runuser", "-u", container.PROBE_USER, "--"])
            self.assertLessEqual(set(env), {"PATH", "LANG", "TERM", "HOME", "TMPDIR", "CLAUDE_CODE_OAUTH_TOKEN"})
            self.assertEqual((env["HOME"], env["TMPDIR"], kw["cwd"]), (self.home, self.cwd, self.cwd))
            self.assertIs(kw["stdin"], subprocess.DEVNULL)

    def test_the_token_reaches_claude_alone_and_the_admin_variable_reaches_nothing(self):
        self.export()
        self.probe()
        seen = {}
        for argv, env, kw in self.calls:
            tool = os.path.basename(argv[argv.index("--") + 1])
            seen[tool] = seen.get(tool, set()) | set(env)
            self.assertNotIn(ADMIN, env)
            self.assertNotIn(TOKEN, " ".join(map(str, argv)))
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", seen["claude"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", seen["muse"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", seen["opencode"])

    def test_the_token_is_not_printed_even_when_a_cli_echoes_it(self):
        self.export()
        self.probe(outputs={"claude": f"auth failed for {TOKEN} please retry\nsecond\n".encode()}, codes={"claude": 1})
        text = "\n".join(self.lines)
        self.assertNotIn(TOKEN, text)
        self.assertIn("probe_platforms: claude: failed", text)

    def test_a_failure_prints_the_attempt_and_three_masked_lines(self):
        self.export()
        self.probe(outputs={"muse": b"first\nsecond\nthird\nfourth\n"}, codes={"muse": 2})
        muse = [ln for ln in self.lines if ln.startswith("probe_platforms: muse:")]
        self.assertEqual(muse[0], "probe_platforms: muse: failed")
        self.assertTrue(muse[1].startswith("probe_platforms: muse: attempt exit=2 timed_out=False seconds="))
        self.assertEqual(muse[2:], ['probe_platforms: muse: output line 1: "first"', 'probe_platforms: muse: output line 2: "second"',
                                    'probe_platforms: muse: output line 3: "third"'])

    def test_exit_zero_without_the_word_is_a_failure_and_a_time_out_is_one_too(self):
        self.export()
        out = self.probe(outputs={"claude": b"hello\n"})
        self.assertFalse(out["claude"]["ok"])
        self.lines.clear()
        self.export()  # the first run loaded and deleted the copy
        out = self.probe(raises=subprocess.TimeoutExpired("x", 1))
        self.assertFalse(out["opencode"]["ok"])
        self.assertTrue(any("timed_out=True" in ln for ln in self.lines))

    def test_claude_is_skipped_without_the_token_muse_without_its_login_and_opencode_without_its_export(self):
        out = self.probe(environ={}, present=())
        self.assertEqual(out, {})
        text = "\n".join(self.lines)
        self.assertIn("probe_platforms: claude: no CLAUDE_CODE_OAUTH_TOKEN in this container, skipped", text)
        self.assertIn("probe_platforms: muse: no login in the owner's folder, skipped", text)
        self.assertIn("probe_platforms: opencode: no export file in the owner's folder, skipped", text)
        self.assertEqual(self.turns(), [])

    def test_a_missing_command_is_skipped(self):
        self.export()
        out = self.probe(missing=("muse",))
        self.assertNotIn("muse", out)
        self.assertIn("probe_platforms: muse: the command is not in the image, skipped", self.lines)

    def test_opencode_imports_its_export_first_and_the_copy_is_deleted(self):
        path = self.export()
        self.probe()
        order = [("import" if "import" in c[0] else os.path.basename(c[0][c[0].index("--") + 1])) for c in self.calls]
        self.assertLess(order.index("import"), order.index("opencode"))
        self.assertFalse(os.path.exists(path))
        self.assertTrue(any(ln.startswith("probe_platforms: project probe: opencode credentials imported (exit 0)") for ln in self.lines))
        imp = next(c for c in self.calls if "import" in c[0])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", imp[1])


class WiringTests(unittest.TestCase):
    def test_probe_routes_runs_the_platforms_after_the_routes_in_the_same_call(self):
        src = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        body = src[src.index("def probe_routes"):src.index("def probe_platforms")]
        self.assertIn("probe_platforms(home, cwd, installed, run, out,", body)
        self.assertLess(body.index("for cli, route in PROBE_ROUTES"), body.index("probe_platforms("))

    def test_the_modal_function_has_only_the_signin_secret_taken_from_the_one_list(self):
        text = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        self.assertEqual(text.count("Secret.from_name("), 1)
        self.assertIn('signin_secret = [secrets[SECRET_NAMES.index("umwayi-cli-signin")]]', text)
        self.assertIn("secrets=signin_secret", text)

    def test_the_container_reads_the_token_from_the_environ_it_is_given_never_from_a_literal(self):
        src = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        body = src[src.index("def platform_env"):src.index("def probe_platforms")]
        self.assertIn("HELPER_VARS", body)
        self.assertNotIn(ADMIN, body)


if __name__ == "__main__":
    unittest.main()
