"""G-0373: the fixes of the CLI audit of 2026-12-20 (queue rows Q-1030 to Q-1035). Every flag below was read from the CLI's own
`--help`; nothing here runs a real CLI. Fakes only."""
from __future__ import annotations

import json
import os
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container
from umwayi import clisession, modelrows, routetable, sessionprobe, signincheck

NOW = 1_800_000_000.0


class Done:
    def __init__(self, code=0, out=b""):
        self.returncode, self.stdout = code, out


class SignInCheckTests(unittest.TestCase):
    def test_a_positive_word_is_needed_to_say_signed_in(self):
        self.assertEqual(signincheck.judge("amp", 0, "Signed in as someone. Credits remaining: 5"), signincheck.SIGNED)
        self.assertEqual(signincheck.judge("amp", 0, "usage"), signincheck.UNKNOWN)
        self.assertEqual(signincheck.judge("amp", 1, "something broke"), signincheck.UNKNOWN)

    def test_a_negative_word_says_not_signed_in_even_with_exit_zero(self):
        self.assertEqual(signincheck.judge("grok", 0, "You are not authenticated.\n\nAvailable models:\n  * grok-4.6"),
                         signincheck.NOT_SIGNED)
        self.assertEqual(signincheck.judge("cursor", 1, "Authentication required"), signincheck.NOT_SIGNED)
        self.assertEqual(signincheck.judge("grok", 0, "Default model: grok-4.6\n\nAvailable models:\n  * grok-4.6"),
                         signincheck.SIGNED)

    def test_opencode_reads_the_json_not_the_exit_code(self):
        self.assertEqual(signincheck.judge("opencode", 0, "[]"), signincheck.NOT_SIGNED)
        self.assertEqual(signincheck.judge("opencode", 0, '[{"provider": "x"}]'), signincheck.SIGNED)
        self.assertEqual(signincheck.judge("opencode", 0, "garbled"), signincheck.UNKNOWN)

    def test_droid_reads_the_auth_check_of_its_json(self):
        self.assertEqual(signincheck.judge("droid", 0, json.dumps({"checks": [{"name": "auth", "status": "pass"}]})), signincheck.SIGNED)
        self.assertEqual(signincheck.judge("droid", 1, json.dumps({"checks": [{"name": "auth", "status": "fail"}]})), signincheck.NOT_SIGNED)
        self.assertEqual(signincheck.judge("droid", 0, "{}"), signincheck.UNKNOWN)

    def test_an_unknown_answer_or_a_time_out_is_never_signed_in(self):
        self.assertEqual(signincheck.judge("agy", 0, "", timed_out=True), signincheck.UNKNOWN)
        self.assertEqual(signincheck.judge("nobody", 0, "signed in as x"), signincheck.UNKNOWN)
        self.assertEqual(signincheck.judge("agy", 0, None), signincheck.UNKNOWN)

    def test_the_commands_are_read_only_words_and_droid_never_runs_all(self):
        self.assertNotIn("all", signincheck.COMMANDS["droid"])
        for cli, words in signincheck.COMMANDS.items():
            self.assertFalse({"login", "logout", "exec", "run", "-p", "--print"} & set(words), cli)
        self.assertEqual(sorted(signincheck.NO_COMMAND), ["copilot", "kimi", "vibe"])

    def test_the_container_step_prints_one_line_per_installed_cli_and_a_fault_is_not_known(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            calls, lines = [], []

            def run(argv, **kw):
                calls.append(list(argv))
                if "usage" in argv and "--json" in argv:
                    raise OSError("boom")
                return Done(0, b"You are not authenticated.")

            states = container.signin_check_step(project, {"grok": True, "agy": True}, lambda n: "/bin/" + n if n in ("grok", "agy") else None,
                                                 {}, lines.append, run=run)
            self.assertEqual(states, {"grok": signincheck.NOT_SIGNED, "agy": signincheck.UNKNOWN})
            self.assertEqual(len(lines), 2)
            self.assertTrue(all(l.startswith("project toy: Sign-in check: ") for l in lines), lines)
            self.assertTrue(all(os.path.basename(c[0]) == "runuser" and c[1:4] == ["-u", "u", "--"] for c in calls), calls)  # the found path of runuser on Linux, the bare name here

    def test_the_pinned_status_table_is_not_changed(self):
        self.assertEqual(container.STATUS_COMMANDS, {"claude": ("auth", "status"), "codex": ("login", "status"), "muse": ("usage",)})
        self.assertEqual(container.HELPER_COMMANDS,
                         ("claude", "muse", "opencode", "codex", "copilot", "kimi", "amp", "droid", "vibe", "agy"))


class RouteFlagTests(unittest.TestCase):
    def test_the_table_is_valid(self):
        self.assertEqual(routetable.validate(), [])

    def test_cursor_and_grok_are_read_only_unless_the_role_is_builder(self):
        c, g = routetable.get("cursor"), routetable.get("grok")
        read = routetable.command_argv(c, "agent", None, "P")
        self.assertIn("--mode", read)
        self.assertEqual(read[read.index("--mode") + 1], "ask")
        self.assertIn("--trust", read)
        self.assertNotIn("--force", read)
        self.assertIn("--force", routetable.command_argv(c, "agent", None, "P", "builder"))
        self.assertNotIn("--mode", routetable.command_argv(c, "agent", None, "P", "builder"))
        gr = routetable.command_argv(g, "grok", None, "P", "reviewer")
        self.assertEqual(gr[gr.index("--permission-mode") + 1], "plan")
        self.assertNotIn("--always-approve", gr)
        self.assertIn("--always-approve", routetable.command_argv(g, "grok", None, "P", "builder"))

    def test_grok_has_a_model_and_an_effort_word_and_its_two_listed_models(self):
        g = routetable.get("grok")
        self.assertEqual(g.model_flag, "-m")
        self.assertEqual(g.candidates, ("grok-4.6", "grok-4.5", None))
        argv = routetable.command_argv(g, "grok", "grok-4.5", "P")
        self.assertEqual(argv[argv.index("-m") + 1], "grok-4.5")
        self.assertIn("--reasoning-effort", argv)

    def test_no_read_only_word_list_holds_a_write_or_approve_word(self):
        for r in routetable.ROUTES.values():
            self.assertFalse({"--always-approve", "--force", "--yolo", "--auto"} & set(r.readonly_flags + r.base_flags), r.name)

    def test_the_trust_and_no_update_words_of_each_help(self):
        r = routetable.ROUTES
        self.assertIn("--skip-trust", r["gemini"].base_flags)
        self.assertIn("--trust", r["vibe"].base_flags)
        self.assertEqual(r["vibe"].effort_flag, ("--thinking", "{effort}"))
        self.assertTrue({"--no-auto-update", "--no-color", "--silent"} <= set(r["copilot"].base_flags))
        self.assertEqual(r["codex"].base_flags, ("--color", "never"))
        self.assertEqual(r["codex"].effort_flag, ("-c", "model_reasoning_effort={effort}"))  # the help names no other word

    def test_the_real_sign_in_words(self):
        r = routetable.ROUTES
        self.assertEqual(r["copilot"].signin, "copilot login --device-code")
        self.assertEqual(r["kimi"].signin, "kimi login")
        self.assertEqual(r["amp"].signin, "amp login")
        self.assertEqual(r["antigravity"].signin, "agy login")
        for name, words in (("copilot", "copilot login --device-code"), ("kimi", "kimi login"), ("amp", "amp login"), ("agy", "agy login")):
            self.assertIn("`%s`" % words, container.SIGNIN_REPAIR[name])
        for name in ("droid", "vibe"):
            self.assertIn("shows no login command", container.SIGNIN_REPAIR[name])


class SessionShapeTests(unittest.TestCase):
    def test_grok_and_cursor_session_turns_are_read_only(self):
        g = clisession.turn_argv("grok", "grok", "P", "S", False)
        self.assertNotIn("--always-approve", g)
        self.assertEqual(g[g.index("--permission-mode") + 1], "plan")
        c = clisession.turn_argv("cursor", "agent", "P", "S", True)
        self.assertEqual(c[c.index("--mode") + 1], "ask")
        self.assertIn("--trust", c)

    def test_gemini_and_hermes_have_session_words(self):
        self.assertEqual(clisession.KIND["gemini"], clisession.READ)  # G-0378: the CLI makes its own id
        self.assertEqual(clisession.KIND["hermes"], clisession.READ)
        self.assertEqual(clisession.turn_argv("gemini", "gemini", "P", None, False), ["gemini", "--skip-trust", "-p", "P"])
        self.assertEqual(clisession.turn_argv("gemini", "gemini", "P", "S", True)[-2:], ["-r", "latest"])
        self.assertEqual(clisession.turn_argv("hermes", "hermes", "P", "ID", True), ["hermes", "chat", "--oneshot", "--resume", "ID", "-q", "P"])
        self.assertEqual(clisession.turn_argv("hermes", "hermes", "P", None, False), ["hermes", "chat", "--oneshot", "-q", "P"])

    def test_both_are_in_the_probe_lists_and_not_in_the_pinned_helper_list(self):
        for name in ("gemini", "hermes"):
            self.assertIn(name, container.SESSION_CLIS)
            self.assertIn(name, container.COUNT_CLIS)
            self.assertNotIn(name, container.HELPER_COMMANDS)
            self.assertIn(name, container.SLICE_PROBE_ROUTES)

    def test_copilot_and_vibe_session_turns_carry_the_audited_words(self):
        self.assertTrue({"--no-auto-update", "--no-color"} <= set(clisession.turn_argv("copilot", "c", "P", "S")))  # G-0381: `--silent` is gone, the turn asks for `--output-format json`
        self.assertIn("--trust", clisession.turn_argv("vibe", "v", "P", "S", False))


class ModelRowTests(unittest.TestCase):
    def test_nothing_is_free_until_the_owner_marks_it(self):
        for cli in modelrows.ORDER:
            for model in modelrows.rows(cli):
                self.assertEqual(modelrows.mark(cli, model), "unconfirmed")
                self.assertFalse(modelrows.on_free_route(cli, model))
        self.assertEqual(modelrows.FREE_MARKS, {})

    def test_the_owner_marks_one_model_free_by_its_row_name(self):
        old = dict(modelrows.FREE_MARKS)
        self.addCleanup(lambda: (modelrows.FREE_MARKS.clear(), modelrows.FREE_MARKS.update(old)))
        modelrows.FREE_MARKS["opencode:opencode/big-pickle"] = "free"
        self.assertTrue(modelrows.on_free_route("opencode", "opencode/big-pickle"))
        self.assertFalse(modelrows.on_free_route("opencode", "opencode/iceman-free"))  # the -free ending is a name, not a fact

    def test_the_lists_hold_what_each_cli_printed(self):
        self.assertEqual(len(modelrows.MODELS["opencode"]), 10)
        self.assertEqual(modelrows.MODELS["grok"], ("grok-4.6", "grok-4.5"))
        self.assertEqual(len(modelrows.MODELS["agy"]), 8)
        self.assertEqual(routetable.get("grok").candidates[:2], modelrows.MODELS["grok"])

    def test_the_opencode_listing_is_parsed_strictly(self):
        text = "opencode/a-free\nanthropic/x\nopencode/b ok\n; rm -rf /\nopencode/a-free\n"
        self.assertEqual(modelrows.parse_opencode_models(text), ("opencode/a-free", "opencode/b"))
        self.assertEqual(modelrows.parse_opencode_models("nothing here"), modelrows.MODELS["opencode"])

    def test_each_turn_is_read_only_and_names_the_model_flag(self):
        for cli in modelrows.ORDER:
            argv = modelrows.turn_argv(cli, "/x/" + cli, modelrows.rows(cli)[0], "P")
            self.assertFalse({"--always-approve", "--force", "--yolo", "-s", "--session-id"} & set(argv), cli)
            self.assertIn(modelrows.rows(cli)[0], argv)
        with self.assertRaises(ValueError):
            modelrows.turn_argv("grok", "g", "bad model;rm", "P")
        with self.assertRaises(ValueError):
            modelrows.turn_argv("claude", "c", "x", "P")

    def test_the_step_probes_every_row_and_a_failed_model_drops_its_row_not_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "root")
            os.makedirs(os.path.join(root, ".umwayi"))
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            lines, seen = [], []

            def turn(cli, argv, loose=False, timeout=None):
                seen.append((cli, argv))
                return ("grok-4.5" not in argv), ("no_answer" if "grok-4.5" in argv else "ready")

            run = lambda argv, **kw: Done(0, b"opencode/one-free\nopencode/two-free\n")
            which = lambda n: "/bin/" + n if n in ("opencode", "grok") else None
            worked = container.model_rows_step(project, {"grok": True}, which, lines.append, root, "2026-12-20", 600, turn, now=lambda: NOW,
                                               run=run, cwd=tmp)
            self.assertEqual(sorted(worked), ["grok:grok-4.6", "opencode:opencode/one-free", "opencode:opencode/two-free"])  # G-0374: the order starts at a row of the day
            text = "\n".join(lines)
            self.assertIn("Model probe: grok:grok-4.5 did not work (no_answer)", text)
            self.assertIn("Model probe: grok:grok-4.6 works (free: unconfirmed)", text)
            self.assertTrue(lines[-1].startswith("project toy: Model rows: "), lines[-1])
            self.assertIn("opencode:opencode/one-free (free: unconfirmed)", lines[-1])
            self.assertEqual(sum(1 for c, _ in seen if c == "grok"), 2)

    def test_a_row_is_tried_twice_a_day_and_a_working_row_is_not_probed_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "root")
            os.makedirs(os.path.join(root, ".umwayi"))
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            count = [0]

            def turn(cli, argv, loose=False, timeout=None):
                count[0] += 1
                return False, "no_answer"

            which = lambda n: "/bin/grok" if n == "grok" else None
            for _ in range(3):
                container.model_rows_step(project, {"grok": True}, which, lambda t: None, root, "2026-12-20", 600, turn, now=lambda: NOW, cwd=tmp)
            self.assertEqual(count[0], 4)  # two rows, two tries each, the third pass is skipped
            sessionprobe.note(root, "grok:grok-4.6", "2026-12-21", True)
            lines = []
            container.model_rows_step(project, {"grok": True}, which, lines.append, root, "2026-12-21", 600, lambda *a, **k: (True, "ready"),
                                      now=lambda: NOW, cwd=tmp)
            self.assertTrue(any("grok:grok-4.6 skipped (worked today)" in l for l in lines), lines)

    def test_the_slice_share_and_the_row_cap_stop_the_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "root")
            os.makedirs(os.path.join(root, ".umwayi"))
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            lines = []
            which = lambda n: "/bin/" + n if n in ("opencode", "agy", "grok", "codex") else None
            worked = container.model_rows_step(project, {"agy": True, "grok": True, "codex": True}, which, lines.append, root, "2026-12-20", 600,
                                               lambda *a, **k: (True, "ready"), now=lambda: NOW, run=lambda a, **k: Done(0, b""), cwd=tmp)
            self.assertEqual(len(worked), modelrows.MAX_ROWS_PER_SLICE)
            self.assertTrue(any("skipped (the row cap is used)" in l for l in lines))
            none = []
            container.model_rows_step(project, {"grok": True}, which, none.append, root, "2026-12-22", 0, lambda *a, **k: (True, "ready"),
                                      now=lambda: NOW, cwd=tmp)
            self.assertTrue(all("skipped" in l or "Model rows: none" in l for l in none), none)

    def test_no_line_holds_an_output_text_or_a_secret_shape(self):
        for line in (modelrows.PROBE_LINE % ("grok:grok-4.6", "unconfirmed"), modelrows.FAILED_LINE % ("a:b", "no_answer"), modelrows.summary(["grok:grok-4.6"])):
            self.assertNotRegex(line, r"[A-Za-z0-9_\-]{40,}")


if __name__ == "__main__":
    unittest.main()
