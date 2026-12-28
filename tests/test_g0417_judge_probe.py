"""G-0417 (owner, 2026-12-21: automation first, less reliance on the user): the JUDGE PROBE. The probe only slice asks each helper that
can judge for one verdict on a fake small plan, with the real plan vote prompt, and says in one fixed line whether it gave a well formed
verdict line, was silent (and why, in a fixed word), or failed. No reply text is printed. A helper's kept session is never touched.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from deploy import container, judgeprobe
from tests.test_g0370_session_probe import ALL, Base, Done
from tests.test_g0374_probe_fixes import Runner
from umwayi import panel, switches

GOOD = f"{panel.TAG} {judgeprobe.NONCE} " + '{"verdict": "accept", "codes": ["ok"], "line": "fine"}'
SECRET = "SECRETREPLYTEXT"


def is_judge_turn(words):
    return any("You are a judge" in str(w) for w in words)


def cli_of(words):
    return next((os.path.basename(w) for w in words if os.path.basename(w) in ALL), "")


class PureStepTests(unittest.TestCase):
    def run_step(self, answers, clis=None, unfit=(), now=None, left=1000):
        lines = []
        asked = []

        def ask(cli, argv):
            asked.append(cli)
            return answers.get(cli, (True, "ready", "nothing useful"))
        got = judgeprobe.step(lines.append, clis if clis is not None else judgeprobe.JUDGES, lambda c: "/bin/" + c,
                              lambda c, f, p: [f, p], ask, now or (lambda: 0), left, "PROMPT", unfit=unfit)
        return got, lines, asked

    def test_a_good_verdict_line_is_ok_and_names_the_verdict(self):
        got, lines, _ = self.run_step({"copilot": (True, "ready", "x\n" + GOOD + "\n")})
        self.assertIn("Judge probe: copilot verdict ok (accept)", lines)
        self.assertEqual(got["ok"], 1)

    def test_a_reply_with_no_verdict_line_is_silent_with_a_why_word(self):
        got, lines, _ = self.run_step({"droid": (True, "ready", "I accept the plan.")})
        self.assertIn("Judge probe: droid silent (why no_tag_line)", lines)

    def test_a_bad_json_line_says_bad_json(self):
        _, lines, _ = self.run_step({"vibe": (True, "ready", f"{panel.TAG} {judgeprobe.NONCE} not json")})
        self.assertIn("Judge probe: vibe silent (why bad_json)", lines)

    def test_a_failed_turn_says_failed_and_its_word(self):
        got, lines, _ = self.run_step({"agy": (False, "timed_out", "")})
        self.assertIn("Judge probe: agy failed (timed_out)", lines)
        self.assertEqual(got["failed"], 1)

    def test_a_verdict_wins_even_when_the_exit_code_was_not_zero(self):
        _, lines, _ = self.run_step({"codex": (False, "no_answer", GOOD)})
        self.assertIn("Judge probe: codex verdict ok (accept)", lines)

    def test_a_word_that_is_not_a_fixed_word_never_reaches_the_line(self):
        _, lines, _ = self.run_step({"grok": (False, "Error: " + SECRET, "")})
        self.assertIn("Judge probe: grok failed (failed)", lines)
        self.assertNotIn(SECRET, "\n".join(lines))

    def test_claude_kimi_and_amp_are_never_asked(self):
        _, _, asked = self.run_step({}, clis=("claude", "kimi", "amp") + judgeprobe.JUDGES)
        for never in ("claude", "kimi", "amp"):
            self.assertNotIn(never, asked)
        self.assertEqual(tuple(dict.fromkeys(asked)), judgeprobe.JUDGES)  # G-0428: a silent judge is asked once more, so its name comes twice

    def test_the_summary_counts_ok_silent_and_failed(self):
        got, lines, _ = self.run_step({"copilot": (True, "ready", GOOD), "droid": (False, "no_answer", "")})
        self.assertEqual(lines[-1], f"Judge probes: 1 ok, {len(judgeprobe.JUDGES) - 2} silent, 1 failed")

    def test_the_helpers_after_the_probe_time_get_one_skipped_line(self):
        ticks = {"n": 0}

        def now():
            ticks["n"] += 1
            return 0 if ticks["n"] <= 2 else 1000
        got, lines, asked = self.run_step({}, now=now, left=500)
        self.assertEqual(len(asked), 1)
        self.assertEqual(sum(1 for ln in lines if "skipped (the probe time is used)" in ln), len(judgeprobe.JUDGES) - 1)

    def test_a_helper_whose_session_probe_did_not_work_is_named_and_not_asked(self):
        _, lines, asked = self.run_step({}, unfit=("copilot",))
        self.assertIn("Judge probe: copilot skipped (its session probe did not work)", lines)
        self.assertNotIn("copilot", asked)

    def test_a_fault_in_one_helper_never_stops_the_others(self):
        lines = []

        def ask(cli, argv):
            if cli == "droid":
                raise OSError("boom " + SECRET)
            return True, "ready", GOOD
        got = judgeprobe.step(lines.append, judgeprobe.JUDGES, lambda c: "/bin/" + c, lambda c, f, p: [f], ask, lambda: 0, 1000, "P")
        self.assertIn("Judge probe: droid failed (fault)", lines)
        self.assertEqual(got["ok"], len(judgeprobe.JUDGES) - 1)
        self.assertNotIn(SECRET, "\n".join(lines))

    def test_the_prompt_is_the_real_vote_prompt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            text = judgeprobe.build_prompt(tmp)
        self.assertIn("You are a judge", text)
        self.assertIn(judgeprobe.NONCE, text)
        self.assertIn("hello", text)


class SwitchTests(unittest.TestCase):
    def test_the_judge_probe_runs_by_itself_in_an_only_this_run(self):
        self.assertTrue(switches.judge_is_on({}, set(), only=True))
        self.assertFalse(switches.judge_is_on({}, set(), only=False))

    def test_the_flag_turns_it_on_in_a_normal_slice_and_zero_turns_it_off_everywhere(self):
        self.assertTrue(switches.judge_is_on({}, {switches.JUDGE_NAME}, only=False))
        self.assertFalse(switches.judge_is_on({switches.JUDGE_ENV: "0"}, {switches.JUDGE_NAME}, only=True))
        self.assertTrue(switches.judge_is_on({switches.JUDGE_ENV: "1"}, set(), only=False))

    def test_the_owner_can_name_it_but_the_first_line_still_shows_four_switches(self):
        self.assertIn(switches.JUDGE_NAME, switches.ALL_NAMES)
        self.assertNotIn(switches.JUDGE_NAME, switches.NAMES)
        self.assertEqual(switches.first_line({n: False for n in switches.NAMES}),
                         "Switches: session_probe off, model_rows off, seed_goal off, seed_queue off")


class InSliceTests(Base):
    def run_probe(self, rule=None, **kw):
        run = Runner(rule)
        counts = self.step(run, only=True, judge_on=True, **kw)
        return run, counts

    def test_the_probe_asks_each_judge_helper_once_with_the_real_prompt(self):
        run, counts = self.run_probe()
        asked = [cli_of(w) for w in run.calls if is_judge_turn(w)]
        self.assertTrue(asked)
        self.assertLessEqual(max(asked.count(c) for c in set(asked)), 2)  # G-0428: a silent judge is asked once more
        for cli in asked:
            self.assertIn(cli, judgeprobe.JUDGES)
        for never in ("claude", "kimi", "amp"):
            self.assertNotIn(never, asked)
        self.assertEqual(counts["judge_turns"], len(asked))
        self.assertIn("Judge probes: ", self.text())

    def test_each_line_is_one_fixed_line_and_no_reply_text_is_printed(self):
        def rule(words):
            if is_judge_turn(words):
                cli = cli_of(words)
                return Done(0, (SECRET + "\n" + GOOD + "\n").encode()) if cli == "droid" else Done(0, (SECRET + " plain words\n").encode())
            return None
        self.run_probe(rule)
        text = self.text()
        self.assertIn("Judge probe: droid verdict ok (accept)", text)
        self.assertIn("Judge probe: copilot silent (why no_tag_line)", text)
        self.assertNotIn(SECRET, text)

    def test_a_judge_turn_that_fails_is_a_failed_line(self):
        self.run_probe(lambda w: Done(1, b"nothing\n") if is_judge_turn(w) and cli_of(w) == "codex" else None)
        self.assertRegex(self.text(), r"Judge probe: codex failed \([a-z_]+\)")

    def test_the_helpers_kept_sessions_are_not_touched_by_the_judge_probe(self):
        before, after = {}, {}

        def snap(into):
            root = os.path.join(self.root, ".umwayi")
            for base, _dirs, files in os.walk(root):
                for name in files:
                    path = os.path.join(base, name)
                    if name == "judge-probe.json":  # G-0724c: the probe's own record of its outcomes; only the kept sessions must stay as they were
                        continue
                    with open(path, "rb") as fh:
                        into[path] = fh.read()
        real = container.judge_probe_phase

        def wrapped(*a, **k):
            snap(before)
            try:
                return real(*a, **k)
            finally:
                snap(after)
        with mock.patch("deploy.container.judge_probe_phase", side_effect=wrapped):
            self.run_probe()
        self.assertTrue(before)
        self.assertEqual(before, after)

    def test_a_helper_whose_session_probe_failed_is_named_and_not_asked(self):
        asked = []

        def turn(cli, argv, plain=False, timeout=None):
            asked.append(cli)
            return True, "ready"
        counts = {"turns": 0, "worked": [c for c in judgeprobe.JUDGES if c != "copilot"]}
        with mock.patch("deploy.container._session_program", side_effect=lambda cli, which: "/bin/" + cli):
            container.judge_probe_phase(self.p, self.signed, None, self.lines.append, 600, lambda: 0, 0, counts, turn, [""], self.root,
                                        [False], True)
        self.assertIn("Judge probe: copilot skipped (its session probe did not work)", self.text())
        self.assertNotIn("copilot", asked)
        self.assertIn("droid", asked)

    def test_the_probe_is_off_when_the_caller_does_not_ask_for_it(self):
        run = Runner()
        counts = self.step(run, only=True)
        self.assertFalse([w for w in run.calls if is_judge_turn(w)])
        self.assertNotIn("Judge probe", self.text())
        self.assertEqual(counts["judge_turns"], 0)

    def test_the_session_and_row_turn_counts_do_not_include_the_judge_turns(self):
        _, with_judge = self.run_probe()
        self.setUp()  # a fresh home: the second run starts from the same state
        without = self.step(Runner(), only=True)
        self.assertEqual(with_judge["turns"], without["turns"])
        self.assertEqual(with_judge["row_turns"], without["row_turns"])
        self.assertGreater(with_judge["judge_turns"], 0)


if __name__ == "__main__":
    unittest.main()
