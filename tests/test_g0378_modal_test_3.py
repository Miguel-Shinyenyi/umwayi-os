"""G-0378 (queue rows Q-1069 to Q-1074): the faults the third Modal session probe test showed, with the real reasons of its log.

Muse refused to resume a session made in another workspace and its JSON event stream was never read as an answer; the sign-in
check could not start droid, opencode, agy and amp (the narrow PATH of a status command has no folder of `runuser`); copilot
refused a session id of ours for a NEW session; the model rows stopped at the cap of 12 on codex so opencode and agy got
nothing and the log blamed the slice share; a codex failure showed its first warning line, not its error; amp, kimi and vibe gave
reasons that were read as `no_answer`.

Everything runs on temporary folders with fakes. No account, no `modal` and no real CLI exist here. A patch a test starts is
stopped by `addCleanup`: a test of this file shares a shard with `tests.test_muse_try_06`, which reads the real `as_user`."""
from __future__ import annotations

import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import clisession, modelrows, muse


def stream(answer, terminal="completed"):
    """A Muse `exec --json` output: a session event, the echoed prompt, then the end of the run."""
    events = [{"schema_version": 1, "payload_type": "session.started", "payload": {"id": "x"}},
              {"schema_version": 1, "payload_type": "run.input", "payload": {"text": "Reply with the single word: ready"}},
              {"schema_version": 1, "payload_type": "run.terminal.completed", "payload": {"terminal": terminal, "text": answer}}]
    return "\n".join(json.dumps(e) for e in events) + "\n"


class MuseAnswerTests(unittest.TestCase):
    def test_the_text_of_the_completed_run_is_the_answer(self):
        self.assertTrue(clisession.muse_ok(0, False, stream("ready")))
        self.assertTrue(clisession.muse_ok(0, False, stream("Ready.")))

    def test_the_echoed_prompt_is_never_the_answer(self):
        # the prompt holds the word `ready`: a run that did not end well has no answer, whatever the stream echoes
        self.assertFalse(clisession.muse_ok(0, False, stream("", terminal="failed")))
        self.assertFalse(clisession.muse_ok(0, False, stream("something else")))

    def test_a_failed_exit_or_a_time_out_is_no_answer(self):
        self.assertFalse(clisession.muse_ok(1, False, stream("ready")))
        self.assertFalse(clisession.muse_ok(0, True, stream("ready")))
        self.assertFalse(clisession.muse_ok(0, False, None))

    def test_plain_output_is_read_as_it_is(self):
        self.assertTrue(clisession.muse_ok(0, False, "ready\n"))
        self.assertFalse(clisession.muse_ok(0, False, "nothing\n"))

    def test_the_stream_of_the_real_log_is_not_an_answer(self):
        real = '{"schema_version":1,"id":"a","stream":{"kind":"session","id":"b"}}\n'
        self.assertFalse(clisession.muse_ok(0, False, real))


class FailWordTests(unittest.TestCase):
    def test_amp_login_redirect_is_not_signed_in(self):
        self.assertEqual(clisession.fail_word("The redirect will fail - this is expected in headless mode.\n"), "not_signed_in")

    def test_vibe_expired_sign_in_is_not_signed_in(self):
        self.assertEqual(clisession.fail_word("Error: Your Mistral sign-in has expired. Run vibe --setup to sign in again\n"), "not_signed_in")

    def test_kimi_failed_turn_is_failed_not_guessed(self):
        self.assertEqual(clisession.fail_word("error: failed to run prompt: Prompt turn ended with reason: failed\n"), "failed")

    def test_anything_else_is_no_answer(self):
        self.assertEqual(clisession.fail_word("nothing useful\n"), "no_answer")
        self.assertEqual(clisession.fail_word(None), "no_answer")


class ReasonLineTests(unittest.TestCase):
    def test_the_last_error_line_wins_over_a_warning_first_line(self):
        text = ("warning: Model metadata for gpt-6.2-astra not found. Defaulting to fallback metadata\n"
                "reasoning effort: high\n"
                "ERROR: The model gpt-6.2-astra is not supported on this plan\n")
        self.assertEqual(container._reason_line(text), "ERROR: The model gpt-6.2-astra is not supported on this plan")

    def test_with_only_a_warning_it_is_still_shown(self):
        self.assertTrue(container._reason_line("warning: Model metadata for x not found\n").startswith("warning:"))

    def test_the_stdin_notice_is_still_dropped(self):
        self.assertEqual(container._reason_line("Reading additional input from stdin. Close stdin\nError: boom\n"), "Error: boom")


class CopilotTests(unittest.TestCase):
    def test_copilot_is_created_without_our_id_and_resumed_by_the_id_it_made(self):
        self.assertEqual(clisession.KIND["copilot"], clisession.READ)
        create = clisession.turn_argv("copilot", "/bin/copilot", "ready?", None, False)
        self.assertNotIn("--session-id", create)
        self.assertNotIn("--resume", create)
        uuid = "01234567-89ab-cdef-0123-456789abcdef"
        resume = clisession.turn_argv("copilot", "/bin/copilot", "hello", uuid, True)
        self.assertEqual(resume[resume.index("--resume") + 1], uuid)
        self.assertNotIn("--session-id", resume)


class InterleaveTests(unittest.TestCase):
    def pairs(self):
        return [(cli, model) for cli in modelrows.ORDER for model in modelrows.rows(cli)]

    def test_every_row_stays_and_the_clis_take_turns(self):
        pairs = self.pairs()
        order = modelrows.interleave(pairs, "2026-12-20")
        self.assertEqual(sorted(order), sorted(pairs))
        self.assertEqual(len(set(cli for cli, _ in order[:4])), 4, "the first four rows are four different CLIs")

    def test_the_first_twelve_rows_reach_every_cli(self):
        clis = {cli for cli, _ in modelrows.interleave(self.pairs(), "2026-12-20")[:modelrows.MAX_ROWS_PER_SLICE]}
        self.assertEqual(clis, set(modelrows.ORDER))


class RowsStepTests(unittest.TestCase):
    def run_step(self, only, left_s=600, day="2026-12-20"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = os.path.join(tmp.name, "root")
        os.makedirs(os.path.join(root, ".umwayi"))
        project = types.SimpleNamespace(id="toy", user="u", home=tmp.name, enabled=True, owner=None)
        lines = []
        which = lambda n: "/bin/" + n if n in ("opencode", "agy", "grok", "codex") else None
        done = types.SimpleNamespace(returncode=0, stdout=b"")
        worked = container.model_rows_step(project, {"agy": True, "grok": True, "codex": True}, which, lines.append, root, day, left_s,
                                           lambda *a, **k: (True, "ready"), now=lambda: 1_800_000_000.0,
                                           run=lambda argv, **kw: done, cwd=tmp.name, only=only)
        return worked, lines

    def test_an_only_this_run_probes_every_row(self):
        worked, lines = self.run_step(only=True)
        self.assertEqual(len(worked), 31 - len(modelrows.UNSUPPORTED))  # 10 opencode, 1 grok, 8 agy, 12 codex, less the nine a ChatGPT account refuses (G-0380)
        self.assertFalse(any("skipped" in line and modelrows.UNSUPPORTED_WHY not in line for line in lines), lines)

    def test_a_normal_run_stops_at_the_cap_and_says_the_cap(self):
        worked, lines = self.run_step(only=False)
        self.assertEqual(len(worked), modelrows.MAX_ROWS_PER_SLICE)
        self.assertTrue(any("skipped (the row cap is used)" in line for line in lines), lines)
        self.assertFalse(any("the slice share is used" in line for line in lines), lines)

    def test_no_time_left_says_the_slice_share(self):
        _worked, lines = self.run_step(only=True, left_s=0)
        self.assertTrue(all("skipped (the slice share is used)" in line or "Model rows:" in line or modelrows.UNSUPPORTED_WHY in line
                            for line in lines), lines)


class SigninCheckPathTests(unittest.TestCase):
    def test_the_status_command_starts_through_the_found_path_of_runuser(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=tmp.name, enabled=True, owner=None)
        seen, lines = [], []

        def run(argv, **kw):
            seen.append(list(argv))
            return types.SimpleNamespace(returncode=0, stdout=b"ready")

        patch = mock.patch("deploy.container.runuser_path", return_value="/usr/sbin/runuser")
        patch.start()
        self.addCleanup(patch.stop)
        container.signin_check_step(project, {"droid": True, "amp": True, "agy": True}, lambda n: "/bin/" + n, {}, lines.append, run=run)
        self.assertTrue(seen, "the check ran something")
        for argv in seen:
            self.assertEqual(argv[:4], ["/usr/sbin/runuser", "-u", "umwayi-toy", "--"], argv)

    def test_a_fault_still_gives_not_known_with_its_name(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=tmp.name, enabled=True, owner=None)
        lines = []

        def run(argv, **kw):
            raise FileNotFoundError("x")

        patch = mock.patch("deploy.container.runuser_path", return_value="/usr/sbin/runuser")
        patch.start()
        self.addCleanup(patch.stop)
        container.signin_check_step(project, {"droid": True}, lambda n: "/bin/" + n, {}, lines.append, run=run)
        self.assertTrue(any("not known" in line and "FileNotFoundError" in line for line in lines), lines)


class MuseWorkdirTests(unittest.TestCase):
    def test_the_agents_workdir_is_used_when_it_is_a_folder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        rows = [types.SimpleNamespace(platform="muse", name="u-muse", workdir=tmp.name),
                types.SimpleNamespace(platform="muse", name="u-gone", workdir=os.path.join(tmp.name, "nope"))]
        patch = mock.patch("umwayi.agents.load", return_value=rows)
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(container._agent_workdir("/root", "muse", "u-muse"), tmp.name)
        self.assertIsNone(container._agent_workdir("/root", "muse", "u-gone"))
        self.assertIsNone(container._agent_workdir("/root", "muse", "nobody"))

    def test_a_muse_turn_that_resumes_is_run_in_that_folder(self):
        source = Path(__file__).resolve().parent.parent.joinpath("deploy", "container.py").read_text(encoding="utf-8")
        self.assertIn("_agent_workdir(root, platform, name) if cli == \"muse\" else None", source)  # G-0380: tried through muse_places
        self.assertIn("cwd=workdir or cwd", source)


class NothingSecretTests(unittest.TestCase):
    def test_the_new_lines_hold_no_output_text(self):
        self.assertNotRegex(modelrows.SKIP_LINE % ("a:b", modelrows.CAP_WHY), r"[A-Za-z0-9_\-]{40,}")
        self.assertEqual(modelrows.CAP_WHY, "the row cap is used")
        self.assertEqual(modelrows.SHARE_WHY, "the slice share is used")
        self.assertTrue(callable(muse.final_text))


if __name__ == "__main__":
    unittest.main()
