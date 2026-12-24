"""G-0304 PR 1: the free CLI route table and `agent probe`, with fake CLIs only. No real CLI is run."""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import agents, routeprobe, routetable  # noqa: E402

TODAY = time.strftime("%Y-%m-%d", time.gmtime())  # a fixed date goes stale: a probe older than 30 days no longer counts
KEY = "sk-" + "planted" + "-" + "z" * 24
NEW = ("gemini", "antigravity", "codex", "copilot", "vibe", "kimi", "hermes", "amp", "droid", "ollama", "ollama-modal",
       "cursor", "grok", "auggie", "qwen", "bedrock", "bedrock-aider")  # G-0548, G-0557


def fake(folder: Path, command: str, body: str) -> None:
    p = folder / command
    p.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        env = {"PATH": str(self.bin) + os.pathsep + "/usr/bin:/bin", "HOME": self.tmp.name,
               "TMPDIR": self.tmp.name, "SECRET_TOKEN": KEY, "OPENROUTER_API_KEY": KEY}
        self.patch = mock.patch.dict(os.environ, env, clear=True)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()


class TableTests(unittest.TestCase):
    def test_the_table_is_valid_and_has_every_route(self):
        self.assertEqual(routetable.validate(), [])
        self.assertEqual(set(routetable.names()), set(NEW))

    def test_no_route_is_verified_and_none_names_an_existing_platform(self):
        for r in routetable.ROUTES.values():
            self.assertFalse(r.verified, r.name)
        for gone in ("kiro", "opencode", "claude-code", "muse"):
            self.assertNotIn(gone, routetable.ROUTES)

    def test_a_broken_entry_fails_closed(self):
        bad = dict(routetable.ROUTES)
        bad["gemini"] = replace(bad["gemini"], command="rm -rf")
        self.assertTrue(routetable.validate(bad))
        bad["gemini"] = replace(routetable.ROUTES["gemini"], limit_patterns=("(",))
        self.assertTrue(routetable.validate(bad))
        bad["gemini"] = replace(routetable.ROUTES["gemini"], verified=True)
        self.assertTrue(routetable.validate(bad))
        with mock.patch.object(routetable, "ROUTES", {}):
            self.assertEqual(routetable.names(), ())
            self.assertIsNone(routetable.get("gemini"))

    def test_the_four_platforms_are_unchanged(self):
        self.assertEqual(tuple(agents.PLATFORMS)[:4], ("claude-code", "kiro", "opencode", "muse"))  # G-0387: the route CLIs follow them
        self.assertEqual(agents.platform_names()[:4], tuple(agents.PLATFORMS)[:4])
        self.assertIn("codex", agents.platform_names())


class AgentsYamlTests(Case):
    def test_a_route_name_is_not_an_agent_platform(self):
        (self.root / "agents.yaml").write_text(
            "agents:\n  - name: g\n    platform: ollama\n    command: ollama\n    workdir: .\n", encoding="utf-8")
        text = "\n".join(agents.validate_file(self.root, None).lines)
        self.assertIn("platform must be one of: claude-code, kiro, opencode, muse", text)


class ProbeTests(Case):
    def test_a_missing_program_is_a_clean_line(self):
        out = routeprobe.probe(self.root, "gemini")
        self.assertEqual(out.code, 3)
        self.assertEqual(out.lines, [routeprobe.FIXED_MISSING % ("gemini", "gemini")])
        self.assertFalse((self.root / routetable.PROBES_FILE).exists())

    def test_an_unknown_name_is_64_and_modal_is_not_probed(self):
        self.assertEqual(routeprobe.probe(self.root, "nosuch").code, 64)
        self.assertEqual(routeprobe.probe(self.root, "../x").code, 64)
        out = routeprobe.probe(self.root, "ollama-modal")
        self.assertEqual((out.code, out.lines), (3, [routeprobe.FIXED_MODAL % "ollama-modal"]))

    def test_a_good_cli_is_recorded_and_still_disabled(self):
        fake(self.bin, "gemini", "echo ready")
        out = routeprobe.probe(self.root, "gemini", now=TODAY)
        self.assertEqual(out.code, 0)
        rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["gemini"]
        self.assertEqual((rec["exit_code"], rec["output_shape"], rec["signin_enough"], rec["needs_terminal"]),
                         (0, "one line", "yes", False))
        self.assertTrue(routetable.probe_ok(self.root, "gemini"))
        self.assertFalse(routetable.enabled(self.root, "gemini"))

    def test_enabled_needs_the_owners_line(self):
        fake(self.bin, "codex", "echo ready")
        routeprobe.probe(self.root, "codex")
        (self.root / routetable.ACCEPT_FILE).write_text("accept codex\n", encoding="utf-8")
        self.assertTrue(routetable.enabled(self.root, "codex"))
        self.assertFalse(routetable.enabled(self.root, "gemini"))
        (self.root / routetable.ACCEPT_FILE).write_text("accept  codex please\n", encoding="utf-8")
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_an_unreadable_probe_file_means_disabled(self):
        fake(self.bin, "codex", "echo ready")
        routeprobe.probe(self.root, "codex")
        (self.root / routetable.ACCEPT_FILE).write_text("accept codex\n", encoding="utf-8")
        (self.root / routetable.PROBES_FILE).write_text("{not json", encoding="utf-8")
        self.assertFalse(routetable.enabled(self.root, "codex"))

    def test_each_limit_message_is_seen(self):
        msgs = {"gemini": "Quota exceeded", "codex": "You hit your usage limit", "copilot": "429 Too Many Requests",
                "amp": "out of credits", "ollama": "error: out of memory"}
        for name, msg in msgs.items():
            fake(self.bin, routetable.ROUTES[name].command, "echo '%s' >&2; exit 1" % msg)
            routeprobe.probe(self.root, name)
            rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"][name]
            self.assertTrue(rec["limit_signal_seen"], name)
            self.assertEqual(rec["exit_code"], 1)

    def test_a_signin_message_means_signin_not_enough(self):
        fake(self.bin, "vibe", "echo 'Please sign in first'; exit 1")
        routeprobe.probe(self.root, "vibe")
        rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["vibe"]
        self.assertEqual(rec["signin_enough"], "no")

    def test_a_terminal_need_is_recorded(self):
        fake(self.bin, "kimi", "echo 'stdin is not a terminal'; exit 2")
        routeprobe.probe(self.root, "kimi")
        rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["kimi"]
        self.assertTrue(rec["needs_terminal"])

    def test_a_timeout_is_recorded_and_not_ok(self):
        fake(self.bin, "droid", "sleep 5")
        with mock.patch.object(routeprobe, "TIMEOUT_S", 0.5):
            out = routeprobe.probe(self.root, "droid")
        self.assertEqual(out.code, 0)
        rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["droid"]
        self.assertTrue(rec["timed_out"])
        self.assertTrue(rec["needs_terminal"])
        self.assertFalse(routetable.probe_ok(self.root, "droid"))

    def test_no_key_reaches_a_line_or_a_file_and_none_reaches_the_child(self):
        fake(self.bin, "gemini", 'echo "token $SECRET_TOKEN $OPENROUTER_API_KEY %s"' % KEY)
        out = routeprobe.probe(self.root, "gemini")
        self.assertEqual(out.code, 0)
        self.assertNotIn(KEY, "\n".join(out.lines))
        for p in self.root.rglob("*"):
            if p.is_file():
                self.assertNotIn(KEY, p.read_text(encoding="utf-8"), str(p))
        rec = json.loads((self.root / routetable.PROBES_FILE).read_text())["probes"]["gemini"]
        self.assertNotIn(KEY, json.dumps(rec))
        # the child saw an empty value for the key variables, so the echoed text holds no key beyond the planted literal
        self.assertEqual(rec["output_shape"], "one line")

    def test_the_child_env_has_no_key_variable(self):
        fake(self.bin, "gemini", 'env > "$TMPDIR/childenv.txt"; echo ready')
        routeprobe.probe(self.root, "gemini")
        seen = (Path(self.tmp.name) / "childenv.txt").read_text()
        self.assertNotIn("SECRET_TOKEN", seen)
        self.assertNotIn("OPENROUTER_API_KEY", seen)
        self.assertNotIn(KEY, seen)

    def test_the_probe_runs_in_a_scratch_folder_that_is_removed(self):
        fake(self.bin, "gemini", 'pwd > "$TMPDIR/cwd.txt"; echo ready')
        routeprobe.probe(self.root, "gemini")
        cwd = Path((Path(self.tmp.name) / "cwd.txt").read_text().strip())
        self.assertIn(".umwayi", cwd.parts)
        self.assertNotEqual(cwd.resolve(), self.root.resolve())
        self.assertFalse(cwd.exists())

    def test_the_probes_file_is_mode_600(self):
        fake(self.bin, "gemini", "echo ready")
        routeprobe.probe(self.root, "gemini")
        self.assertEqual(stat.S_IMODE((self.root / routetable.PROBES_FILE).stat().st_mode), 0o600)


class CliTests(Case):
    def test_the_cli_probe_command_runs(self):
        import io
        from umwayi import cli
        fake(self.bin, "gemini", "echo ready")
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            rc = cli.main(["--root", str(self.root), "agent", "probe", "gemini"])
        self.assertEqual(rc, 0)
        self.assertIn("agent probe: gemini: exit 0", out.getvalue())


def rec_of(root, name):
    return json.loads((Path(root) / routetable.PROBES_FILE).read_text())["probes"][name]


class SweepTests(Case):
    def argv_logger(self, command, body):
        """A fake CLI that appends its argv, one run per line, to $TMPDIR/argv.txt, then runs `body`."""
        fake(self.bin, command, 'echo "$*" >> "$TMPDIR/argv.txt"\n' + body)

    def argv_lines(self):
        return (Path(self.tmp.name) / "argv.txt").read_text().splitlines()

    def test_the_table_candidates_and_flags(self):
        r = routetable.ROUTES
        self.assertEqual(r["gemini"].candidates, ("gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-2.5-pro", None))
        self.assertEqual(r["antigravity"].candidates, ("gemini-4-hydrogen-medium", "gemini-4-hydrogen-low", None))
        self.assertEqual(r["amp"].candidates, ("openai/gpt-6-luna", "anthropic/claude-haiku-5-5",
                                               "anthropic/claude-sonnet-5-5", None))
        for n in ("codex", "copilot", "vibe", "kimi", "hermes", "droid"):
            self.assertEqual(r[n].candidates, (None,), n)
        flags = {n: (r[n].model_flag, r[n].effort_flag) for n in r}
        self.assertEqual(flags["gemini"], ("-m", ()))
        self.assertEqual(flags["antigravity"], ("--model", ("--effort", "{effort}")))
        self.assertEqual(flags["amp"], ("--model", ("--effort", "{effort}")))
        self.assertEqual(flags["droid"], ("-m", ("-r", "{effort}")))
        self.assertEqual(flags["codex"], ("-m", ("-c", "model_reasoning_effort={effort}")))
        self.assertEqual(flags["copilot"], ("--model", ("--reasoning-effort", "{effort}")))
        self.assertEqual(flags["vibe"], ("--model", ("--thinking", "{effort}")))
        self.assertEqual(flags["kimi"], ("-m", ()))
        self.assertEqual(flags["hermes"], ("-m", ("--reasoning", "{effort}")))
        for x in r.values():
            self.assertEqual(x.effort, "medium")
            self.assertIsNone(x.candidates[-1])

    def test_exact_flag_order(self):
        r = routetable.ROUTES
        self.assertEqual(routetable.command_argv(r["gemini"], "g", "m1", "P"), ["g", "-m", "m1", "--skip-trust", "-p", "P"])
        self.assertEqual(routetable.command_argv(r["amp"], "a", "m1", "P"),
                         ["a", "--model", "m1", "--effort", "medium", "-x", "P"])
        self.assertEqual(routetable.command_argv(r["codex"], "c", "m1", "P"),
                         ["c", "exec", "-m", "m1", "-c", "model_reasoning_effort=medium", "--color", "never", "--skip-git-repo-check", "P"])
        self.assertEqual(routetable.command_argv(r["droid"], "d", "m1", "P"), ["d", "exec", "-m", "m1", "-r", "medium", "P"])
        self.assertEqual(routetable.command_argv(r["hermes"], "h", None, "P"), ["h", "chat", "--reasoning", "medium", "-q", "P"])
        self.assertEqual(routetable.command_argv(r["kimi"], "k", None, "P"), ["k", "-p", "P"])

    def test_agy_name_carries_the_effort_so_no_effort_flag(self):
        r = routetable.ROUTES["antigravity"]
        self.assertEqual(routetable.command_argv(r, "agy", "gemini-4-hydrogen-medium", "P"),
                         ["agy", "--model", "gemini-4-hydrogen-medium", "--mode", "plan", "-p", "P"])
        self.assertEqual(routetable.command_argv(r, "agy", None, "P"), ["agy", "--effort", "medium", "--mode", "plan", "-p", "P"])

    def test_first_model_not_found_second_works(self):
        self.argv_logger("gemini", 'case "$*" in *flash-lite*) echo "model not found" >&2; exit 1;; *) echo ready;; esac')
        out = routeprobe.sweep(self.root, "gemini", now=TODAY)
        self.assertEqual(out.code, 0)
        lines = self.argv_lines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("-m gemini-3.1-flash-lite --skip-trust -p "))
        self.assertTrue(lines[1].startswith("-m gemini-3.5-flash --skip-trust -p "))
        sw = rec_of(self.root, "gemini")["sweep"]
        self.assertEqual(sw["working_model"], "gemini-3.5-flash")
        self.assertEqual(sw["free"], "unknown")
        self.assertEqual([a["exit_code"] for a in sw["attempts"]], [1, 0])
        self.assertEqual(sw["attempts"][0]["model"], "gemini-3.1-flash-lite")
        self.assertEqual(sw["attempts"][0]["effort"], "none")
        self.assertIn("working model gemini-3.5-flash", out.lines[0])
        self.assertFalse(routetable.enabled(self.root, "gemini"))

    def test_all_four_fail(self):
        self.argv_logger("gemini", "echo 'plan error' >&2; exit 1")
        out = routeprobe.sweep(self.root, "gemini")
        self.assertEqual(out.code, 0)
        self.assertEqual(len(self.argv_lines()), 4)
        self.assertTrue(self.argv_lines()[3].startswith("--skip-trust -p "))  # the last try is the CLI default: no model flag
        sw = rec_of(self.root, "gemini")["sweep"]
        self.assertIsNone(sw["working_model"])
        self.assertEqual(len(sw["attempts"]), 4)
        self.assertEqual(sw["attempts"][3]["model"], "default")
        self.assertIn("none answered", out.lines[0])

    def test_no_effort_flag_route_sends_none_and_one_default_try(self):
        self.argv_logger("kimi", "echo ready")
        routeprobe.sweep(self.root, "kimi")
        self.assertEqual(self.argv_lines(), ["-p Reply with the single word: ready"])
        sw = rec_of(self.root, "kimi")["sweep"]
        self.assertEqual((sw["working_model"], sw["attempts"][0]["effort"]), ("default", "none"))

    def test_agy_sweep_sends_no_effort_with_a_named_model(self):
        self.argv_logger("agy", 'case "$*" in *medium*) exit 1;; *) echo ready;; esac')
        routeprobe.sweep(self.root, "antigravity")
        lines = self.argv_lines()
        self.assertEqual(len(lines), 2)
        for ln in lines:
            self.assertNotIn("--effort", ln)
        sw = rec_of(self.root, "antigravity")["sweep"]
        self.assertEqual(sw["working_model"], "gemini-4-hydrogen-low")
        self.assertEqual(sw["attempts"][0]["effort"], "in the model name")

    def test_effort_is_medium_where_a_flag_exists(self):
        self.argv_logger("amp", "echo ready")
        routeprobe.sweep(self.root, "amp")
        self.assertEqual(self.argv_lines(), ["--model openai/gpt-6-luna --effort medium -x Reply with the single word: ready"])
        self.assertEqual(rec_of(self.root, "amp")["sweep"]["attempts"][0]["effort"], "medium")

    def test_a_planted_key_never_reaches_a_line_or_a_file(self):
        fake(self.bin, "gemini", 'echo "token $SECRET_TOKEN $OPENROUTER_API_KEY %s" >&2; exit 1' % KEY)
        out = routeprobe.sweep(self.root, "gemini")
        self.assertNotIn(KEY, "\n".join(out.lines))
        for p in self.root.rglob("*"):
            if p.is_file():
                self.assertNotIn(KEY, p.read_text(encoding="utf-8"), str(p))
        self.assertNotIn("token", (self.root / routetable.PROBES_FILE).read_text())

    def test_a_timeout_attempt_is_recorded_and_the_next_is_tried(self):
        self.argv_logger("gemini", 'case "$*" in *flash-lite*) sleep 5;; *) echo ready;; esac')
        with mock.patch.object(routeprobe, "TIMEOUT_S", 0.5):
            routeprobe.sweep(self.root, "gemini")
        sw = rec_of(self.root, "gemini")["sweep"]
        self.assertTrue(sw["attempts"][0]["timed_out"])
        self.assertEqual(sw["working_model"], "gemini-3.5-flash")

    def test_missing_unknown_and_modal_are_the_probe_lines(self):
        self.assertEqual(routeprobe.sweep(self.root, "gemini").lines, [routeprobe.FIXED_MISSING % ("gemini", "gemini")])
        self.assertEqual(routeprobe.sweep(self.root, "nosuch").code, 64)
        self.assertEqual(routeprobe.sweep(self.root, "ollama-modal").code, 3)

    def test_the_cli_sweep_flag(self):
        import io
        from umwayi import cli
        fake(self.bin, "gemini", "echo ready")
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            rc = cli.main(["--root", str(self.root), "agent", "probe", "gemini", "--sweep"])
        self.assertEqual(rc, 0)
        self.assertIn("sweep tried 1 model(s), working model gemini-3.1-flash-lite", out.getvalue())

    def test_a_bad_candidate_table_fails_closed(self):
        bad = dict(routetable.ROUTES)
        bad["gemini"] = replace(bad["gemini"], candidates=("a b", None))
        self.assertTrue(routetable.validate(bad))
        bad["gemini"] = replace(routetable.ROUTES["gemini"], candidates=("m1",))
        self.assertTrue(routetable.validate(bad))
        bad["gemini"] = replace(routetable.ROUTES["gemini"], model_flag="")
        self.assertTrue(routetable.validate(bad))


if __name__ == "__main__":
    unittest.main()
