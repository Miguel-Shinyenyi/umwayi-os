"""M2, first part: the pure Muse route (umwayi/muse.py), with fakes only. No `muse` is started and no network is used."""
import json
import tempfile
import unittest
from pathlib import Path

from umwayi import muse

GATE = "python3 -m umwayi check --muse-hook"


class CommandTests(unittest.TestCase):
    def test_the_step_cap_and_the_contributor_flag_are_always_there(self):
        argv = muse.command(30, "prompt.txt")
        self.assertEqual(argv[:2], ["muse", "exec"])
        self.assertEqual(argv[argv.index("--max-model-steps") + 1], "30")
        self.assertEqual(argv[argv.index("--contributor-mode") + 1], "off")
        self.assertIn("--json", argv)
        self.assertEqual(argv[argv.index("--prompt-file") + 1], "prompt.txt")

    def test_a_run_is_read_only_unless_the_caller_asks_for_one_that_writes(self):
        """The owner, 2026-12-12: Muse may build. A writing run trusts the folder so the hook file is loaded and the gate
        is asked; the web stays off, and yolo, the sandbox and the approvals are never touched."""
        plain = muse.command(5, "p.txt")
        for flag in muse.READ_ONLY_FLAGS:
            self.assertIn(flag, plain)
        self.assertNotIn("--trust-workspace", plain)
        writes = muse.command(5, "p.txt", write=True)
        self.assertIn("--trust-workspace", writes)
        self.assertIn("--disable-web-tools", writes)
        for flag in ("--disable-write", "--disable-shell", "--yolo", "--disable-sandbox", "--disable-approval"):
            self.assertNotIn(flag, writes)
        self.assertEqual(muse.exec_argv(5, "do it", "/bin/muse", write=True)[-1], "do it")
        self.assertIn("--trust-workspace", muse.exec_argv(5, "do it", "/bin/muse", write=True))
        self.assertNotIn("--trust-workspace", muse.exec_argv(5, "do it", "/bin/muse"))
        for bad in (1, "yes", None):
            with self.assertRaises(ValueError):
                muse.command(5, "p.txt", write=bad)
        with self.assertRaises(ValueError):  # the caller still cannot pass the flag itself
            muse.command(5, "p.txt", ["--trust-workspace"])

    def test_no_step_cap_or_a_bad_one_is_refused(self):
        for bad in (None, 0, -1, 1001, 2.5, True, "30"):
            with self.assertRaises(muse.MuseRefused) as c:
                muse.command(bad, "p.txt")
            self.assertEqual(c.exception.reason, "step_cap_missing")

    def test_yolo_and_disable_sandbox_are_refused_in_every_spelling(self):
        for flag in ("--yolo", "--disable-sandbox", "--YOLO", "--yolo=true", "--disable-sandbox=1"):
            with self.assertRaises(muse.MuseRefused) as c:
                muse.command(10, "p.txt", [flag])
            self.assertEqual(c.exception.reason, "yolo_refused", flag)

    def test_disable_approval_is_refused_until_the_sandbox_can_be_confirmed(self):
        with self.assertRaises(muse.MuseRefused) as c:
            muse.command(10, "p.txt", ["--disable-approval"])
        self.assertEqual(c.exception.reason, "sandbox_unconfirmed")

    def test_the_caller_cannot_set_the_step_cap_or_the_contributor_flag(self):
        for flag in ("--max-model-steps", "--contributor-mode=on", "--contributor-mode"):
            with self.assertRaises(ValueError):
                muse.command(10, "p.txt", [flag])

    def test_an_odd_argument_is_a_value_error_and_never_passed_on(self):
        for bad in ("; rm -rf /", "$(x)", "a\nb", "", "`x`"):
            with self.assertRaises(ValueError):
                muse.command(10, "p.txt", [bad])
        with self.assertRaises(ValueError):
            muse.command(10, "p;x.txt")

    def test_a_refusal_says_the_reason_and_the_next_step(self):
        try:
            muse.command(10, "p.txt", ["--yolo"])
        except muse.MuseRefused as e:
            self.assertTrue(str(e).startswith("yolo_refused: "))
            self.assertIn("Remove the flag", str(e))


class FinalTextTests(unittest.TestCase):
    """The answer of a real `muse exec --json` run is inside its last event (Muse Code 1.4.28, 2026-12-12): a judge's
    verdict line was never at the start of a line, so the judge counted as no verdict."""

    def event(self, kind, **payload):
        return json.dumps({"payload_type": kind, "record_type": "event", "payload": payload})

    def test_the_text_of_the_completed_end_is_the_answer_and_the_echoed_prompt_is_not(self):
        out = "\n".join([self.event("turn.input.user", prompt="End with: UMWAYI-VERDICT abc {...}"),
                          self.event("run.terminal.completed", terminal="completed", text='UMWAYI-VERDICT abc {"verdict": "accept"}'),
                          "Agent m finished (exit 0) after 3 s."])
        self.assertEqual(muse.final_text(out), 'UMWAYI-VERDICT abc {"verdict": "accept"}')

    def test_a_stream_with_no_completed_end_has_no_answer_and_plain_text_is_not_a_stream(self):
        self.assertEqual(muse.final_text(self.event("run.terminal.completed", terminal="failed", text="UMWAYI-VERDICT x")), "")
        self.assertEqual(muse.final_text(self.event("turn.input.user", prompt="p")), "")
        for plain in ("UMWAYI-VERDICT abc {}\nAgent o finished", '{"not": "a muse event"}', "{broken", "", None, 7):
            self.assertIsNone(muse.final_text(plain), plain)


class EnvTests(unittest.TestCase):
    def test_key_variables_are_removed_and_only_names_are_returned(self):
        env = {"PATH": "/usr/bin", "HOME": "/h", "META_API_KEY": "SECRET-VALUE-1", "MUSE_API_KEY": "SECRET-VALUE-2",
               "MUSE_TOKEN": "SECRET-VALUE-3", "META_SESSION_SECRET": "SECRET-VALUE-4", "MUSE_HOME": "/m", "METADATA": "x"}
        clean, removed = muse.child_env(env)
        self.assertEqual(removed, ["META_API_KEY", "META_SESSION_SECRET", "MUSE_API_KEY", "MUSE_TOKEN"])
        self.assertEqual(sorted(clean), ["HOME", "METADATA", "MUSE_HOME", "PATH"])
        self.assertNotIn("SECRET-VALUE", repr(removed))

    def test_the_input_is_not_changed(self):
        env = {"META_API_KEY": "x", "PATH": "/p"}
        muse.child_env(env)
        self.assertEqual(env, {"META_API_KEY": "x", "PATH": "/p"})

    def test_no_key_variables_removes_nothing(self):
        self.assertEqual(muse.child_env({"PATH": "/p"}), ({"PATH": "/p"}, []))


class HookTests(unittest.TestCase):
    def test_the_hook_text_has_one_pretooluse_command(self):
        doc = json.loads(muse.muse_hooks_text(GATE))
        (entry,) = doc["hooks"]["PreToolUse"]
        self.assertEqual(entry["hooks"], [{"type": "command", "command": GATE}])

    def test_a_gate_command_of_more_than_one_line_or_empty_is_refused(self):
        for bad in ("", "  ", "a\nb", None):
            with self.assertRaises(ValueError):
                muse.muse_hooks_text(bad)

    def test_the_check_passes_for_the_file_that_the_text_makes(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".muse").mkdir()
            (Path(d) / ".muse" / "hooks.json").write_text(muse.muse_hooks_text(GATE), encoding="utf-8")
            muse.check_hook_file(d, GATE)

    def test_a_missing_file_a_wrong_command_and_broken_files_are_hook_file_missing(self):
        with tempfile.TemporaryDirectory() as d:
            def refused():
                with self.assertRaises(muse.MuseRefused) as c:
                    muse.check_hook_file(d, GATE)
                self.assertEqual(c.exception.reason, "hook_file_missing")
            refused()  # no folder .muse at all
            (Path(d) / ".muse").mkdir()
            refused()  # no file
            hooks = Path(d) / ".muse" / "hooks.json"
            for text in (muse.muse_hooks_text("echo other"), "not json", "[]", '{"hooks": {"PreToolUse": 5}}', '{"hooks": {}}'):
                hooks.write_text(text, encoding="utf-8")
                refused()


class FactTests(unittest.TestCase):
    def test_only_an_exact_true_mark_is_public(self):
        muse.check_public(True)
        for bad in (None, False, "true", 1, "yes", [], {}):
            with self.assertRaises(muse.MuseRefused) as c:
                muse.check_public(bad)
            self.assertEqual(c.exception.reason, "private_repo_named")

    def test_muse_missing_when_the_path_has_none(self):
        muse.check_on_path(lambda name: "/usr/local/bin/muse")
        with self.assertRaises(muse.MuseRefused) as c:
            muse.check_on_path(lambda name: None)
        self.assertEqual(c.exception.reason, "muse_missing")


class BoundaryTests(unittest.TestCase):
    def test_this_module_starts_no_process_and_uses_no_network(self):
        src = (Path(__file__).resolve().parents[1] / "umwayi" / "muse.py").read_text(encoding="utf-8")
        for word in ("subprocess", "Popen", "os.system", "os.exec", "socket", "urllib", "requests"):
            self.assertNotIn(word, src, word)

    def test_only_agents_py_calls_it_and_only_for_the_checks_yet(self):
        import re
        root = Path(__file__).resolve().parents[1]
        pat = re.compile(r"from umwayi import[^\n]*\bmuse\b|umwayi\.muse\b|import muse\b")
        callers = sorted(p.name for p in (root / "umwayi").glob("*.py") if p.name != "muse.py" and pat.search(p.read_text(encoding="utf-8")))
        # agents.py checks and starts a Muse agent. goalrun.py only reads the answer of a Muse helper out of its event
        # stream (queue row Q-0217): `final_text`, a pure function, and nothing else of this module.
        # clisession.py (G-0378, Q-1074) reads the answer of a Muse probe turn out of its event stream with the same pure
        # `final_text`, and nothing else of this module.
        self.assertEqual(callers, ["agents.py", "clisession.py", "goalrun.py"])
        goalrun = (root / "umwayi" / "goalrun.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\bmuse\.([A-Za-z_]+)", goalrun), ["final_text"])
        clisession = (root / "umwayi" / "clisession.py").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"\bmuse\.([A-Za-z_]+)", clisession)), {"final_text"})

    def test_a_built_command_never_carries_a_forbidden_flag(self):
        argv = muse.command(10, "p.txt")
        for flag in ("--yolo", "--disable-sandbox", "--disable-approval"):
            self.assertNotIn(flag, argv)


class GatesTests(unittest.TestCase):
    """`muse.gates`: the three gates before a run, in order, pure."""

    TODAY = "2026-11-25"
    BASE = "version: 1\n"
    PROVIDER = "providers:\n  muse:\n    cost_kind: free_credits\n    limit:\n      credits_uu: 10000\n"
    ACCEPT = "    acceptance:\n      accepted_free: true\n      date: 2026-11-23\n      amount_uu: 10000\n      source: owner\n"

    def units(self, public=True, provider=True, accepted=True):
        from umwayi import units
        text = self.BASE + ("public: true\n" if public else "") + (self.PROVIDER + (self.ACCEPT if accepted else "") if provider else "")
        u, problems = units.check_text(text, self.TODAY)
        self.assertEqual(problems, [])
        return u

    def reading(self, left=9000, date="2026-11-25"):
        from umwayi import credits
        return {"muse": credits.Reading(left, date)}

    def gate(self, u, readings):
        r = muse.gates(u, readings, self.TODAY)
        return None if r is None else r[:2]

    def test_everything_in_place_means_no_refusal(self):
        self.assertIsNone(self.gate(self.units(), self.reading()))

    def test_no_mark_is_private_repo_named_with_exit_2(self):
        self.assertEqual(self.gate(self.units(public=False), self.reading()), (2, "private_repo_named"))

    def test_no_provider_or_no_acceptance_asks_with_exit_3(self):
        self.assertEqual(self.gate(self.units(provider=False), self.reading()), (3, "provider_unknown"))
        self.assertEqual(self.gate(self.units(accepted=False), self.reading()), (3, "no_acceptance"))

    def test_no_reading_asks_a_future_one_is_not_trusted_and_an_old_one_stops_nothing(self):
        self.assertEqual(self.gate(self.units(), {}), (3, "use_unknown"))
        self.assertEqual(self.gate(self.units(), self.reading(date="2026-12-31")), (3, "use_unknown"))
        # the owner, 2026-12-12: the age of a reading only informs; before this a reading older than two days asked
        self.assertIsNone(self.gate(self.units(), self.reading(date="2026-11-01")))
        self.assertEqual(self.gate(self.units(), self.reading(date="2026-11-01", left=500)), (2, "credits_low"))  # the stop line still holds

    def test_credits_that_ended_today_refuse_the_run_until_a_new_reading_or_a_new_day(self):
        old = self.reading(date="2026-11-01")
        r = muse.gates(self.units(), old, self.TODAY, none_day=self.TODAY)
        self.assertEqual(r[:2], (2, "no_credits"))
        self.assertIn("no usage credits are left", r[2])
        self.assertIsNone(muse.gates(self.units(), old, self.TODAY, none_day="2026-01-01"))  # another day: tried again
        self.assertIsNone(muse.gates(self.units(), self.reading(date=self.TODAY), self.TODAY, none_day=self.TODAY))  # a new reading

    def test_only_a_run_that_did_not_end_well_and_names_the_credits_counts_as_no_credits(self):
        import json as j
        ev = lambda kind, payload: j.dumps({"payload_type": kind, "payload": payload})  # noqa: E731
        ended = ev("run.error", {"message": "You have no usage credits left."})
        self.assertTrue(muse.no_credits(ended))
        self.assertTrue(muse.no_credits(ev("run.terminal.completed", {"terminal": "failed", "error": "Insufficient credits"})))
        self.assertFalse(muse.no_credits(ev("run.error", {"message": "network down"})))
        self.assertFalse(muse.no_credits(ev("run.started", {"prompt": "what if there are no usage credits"})))  # the prompt is not read
        good = ev("run.terminal.completed", {"terminal": "completed", "text": "we have no credits left to give"})
        self.assertFalse(muse.no_credits(ended + "\n" + good))  # the run ended well
        self.assertFalse(muse.no_credits("plain text: no usage credits"))
        self.assertFalse(muse.no_credits(None))

    def test_the_day_the_credits_ended_is_kept_in_the_state_folder(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(muse.no_credits_day(d))
            self.assertFalse(muse.mark_no_credits(d, "2026-12-12"))  # no state folder: nothing is made up
            (Path(d) / ".umwayi").mkdir()
            self.assertTrue(muse.mark_no_credits(d, "2026-12-12"))
            self.assertEqual(muse.no_credits_day(d), "2026-12-12")
            (Path(d) / muse.NO_CREDITS_FILE).write_text("not a day", encoding="utf-8")
            self.assertIsNone(muse.no_credits_day(d))

    def test_the_stop_line_is_5_percent_of_the_amount_at_acceptance(self):
        self.assertEqual(self.gate(self.units(), self.reading(left=500)), (2, "credits_low"))
        self.assertIsNone(self.gate(self.units(), self.reading(left=501)))

    def test_the_order_is_mark_then_acceptance_then_stop_line(self):
        self.assertEqual(self.gate(self.units(public=False, provider=False), {}), (2, "private_repo_named"))
        self.assertEqual(self.gate(self.units(accepted=False), self.reading(left=1)), (3, "no_acceptance"))

    def test_every_refusal_has_a_text_with_its_word_and_a_next_step(self):
        for u, readings in ((self.units(public=False), {}), (self.units(provider=False), {}), (self.units(accepted=False), {}),
                            (self.units(), {}), (self.units(), self.reading(left=1))):
            code, reason, text = muse.gates(u, readings, self.TODAY)
            self.assertTrue(text.startswith(reason + ": "), text)
            self.assertIn(code, (2, 3))


class NoCreditsWordsTests(unittest.TestCase):
    """The words of a failed run that names the credits are kept once, without the prompt."""

    PROMPT = "You are a judge of pull request #7. Read the change and say accept or reject."

    def event(self, kind, **payload):
        return json.dumps({"payload_type": kind, "payload": payload})

    def failed(self, message="You have no usage credits left."):
        return "\n".join([self.event("run.started", prompt=self.PROMPT), self.event("run.error", message=message)])

    def test_the_words_of_the_matching_event_are_given_back_cut_to_a_fixed_length(self):
        out = "\n".join([self.event("run.error", message="network down"), self.failed()])
        self.assertEqual(muse.no_credits_words(out), '{"message": "You have no usage credits left."}')
        for message in ("Out of credits. " + "x" * 5000, "y" * 3000 + " Out of credits. " + "z" * 3000):
            words = muse.no_credits_words(self.failed(message))
            self.assertEqual(len(words), muse.NO_CREDITS_WORDS_MAX)
            self.assertIn("Out of credits.", words)
        ended = self.event("run.terminal.completed", terminal="failed", error="Insufficient credits")
        self.assertIn("Insufficient credits", muse.no_credits_words(ended))

    def test_the_kept_words_never_hold_the_text_of_a_run_started_event(self):
        prompt = 'Say what happens when there are no usage credits.\nQuote "this" line.'
        started = self.event("run.started", prompt=prompt)
        self.assertIsNone(muse.no_credits_words(started))
        self.assertIsNone(muse.no_credits_words(started + "\n" + self.event("run.error", message="network down")))
        # the failure echoes the prompt, and the phrase stands only in that echo
        self.assertIsNone(muse.no_credits_words(started + "\n" + self.event("run.error", request=prompt)))
        # the failure echoes the prompt next to Muse's own words; also with the start after the failure
        echo = self.event("run.error", request=prompt, message="Payment required.")
        for out in (started + "\n" + echo, echo + "\n" + started):
            words = muse.no_credits_words(out)
            self.assertIn("Payment required.", words)
            self.assertNotIn("Say what happens", words)
            self.assertNotIn("Quote", words)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".umwayi").mkdir()
            self.assertTrue(muse.keep_no_credits_words(d, started + "\n" + echo))
            self.assertNotIn("Say what happens", (Path(d) / muse.NO_CREDITS_WORDS_FILE).read_text(encoding="utf-8"))

    def test_the_words_are_written_to_one_file_and_a_later_capture_does_not_replace_the_first(self):
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / ".umwayi"
            state.mkdir()
            self.assertTrue(muse.keep_no_credits_words(d, self.failed()))
            path = Path(d) / muse.NO_CREDITS_WORDS_FILE
            self.assertEqual(list(state.iterdir()), [path])
            first = path.read_text(encoding="utf-8")
            self.assertEqual(first, '{"message": "You have no usage credits left."}\n')
            self.assertFalse(muse.keep_no_credits_words(d, self.failed("Quota exceeded.")))
            self.assertEqual(path.read_text(encoding="utf-8"), first)
            self.assertEqual(list(state.iterdir()), [path])

    def test_nothing_is_written_when_the_state_folder_is_missing_or_is_a_link(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "root"
            root.mkdir()
            self.assertFalse(muse.keep_no_credits_words(root, self.failed()))
            self.assertEqual(list(root.iterdir()), [])
            elsewhere = Path(d) / "elsewhere"
            elsewhere.mkdir()
            (root / ".umwayi").symlink_to(elsewhere, target_is_directory=True)
            self.assertFalse(muse.keep_no_credits_words(root, self.failed()))
            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_run_that_ended_well_or_a_failure_without_the_credits_keeps_no_words(self):
        good = self.event("run.terminal.completed", terminal="completed", text="we have no credits left to give")
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / ".umwayi"
            state.mkdir()
            for out in (good, self.failed() + "\n" + good, self.failed("network down"), "plain: no usage credits", "", None):
                self.assertIsNone(muse.no_credits_words(out), out)
                self.assertFalse(muse.keep_no_credits_words(d, out), out)
            self.assertEqual(list(state.iterdir()), [])

    def test_a_failed_panel_run_keeps_the_words(self):
        import subprocess
        from unittest import mock

        from deploy import shadow
        for code, out, kept in ((0, self.failed(), False), (1, self.failed("network down"), False), (1, self.failed(), True)):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / ".umwayi").mkdir()
                done = subprocess.CompletedProcess([], code, stdout=out, stderr="")
                with mock.patch.object(shadow.subprocess, "run", return_value=done):
                    shadow._agent_run(d, "a-judge", "p")
                self.assertEqual((Path(d) / muse.NO_CREDITS_WORDS_FILE).exists(), kept)


if __name__ == "__main__":
    unittest.main()
