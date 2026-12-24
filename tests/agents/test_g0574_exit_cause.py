"""G-0574 (Modal run e2e21): every helper run ended with exit 2 and the refusal named no cause. `agents.py` gives exit 2 for ANY helper exit
that is not 0, so the helper's own code was hidden, and the last line was always the settle line. Now a fixed word names why."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.agents.test_agents_run import RunCase
from umwayi import goalfix, refusalnote, usagepause, verdictwhy


class ExitWordTests(unittest.TestCase):
    def test_the_helper_own_code_is_named(self):
        tail = ["Agent u-grok-build exited with code 2 (exit 2).", "Budget: run abc settled, declared 100 UU (1000000 micros)."]
        self.assertEqual(refusalnote.exit_word(2, tail), "helper_exit_2")
        self.assertEqual(refusalnote.exit_word(2, ["Agent x exited with code 127 (exit 2)."]), "helper_exit_127")
        self.assertEqual(refusalnote.exit_word(2, ["Agent x exited by signal 9 (exit 2)."]), "helper_signal_9")

    def test_umwayi_own_stops_have_words(self):
        for line, word in (("Agent x was stopped after its timeout of 5 min (exit 2).", "timeout"),
                           ("The enforcement broker ended before the run did, so every later tool call was refused (broker_lost, exit 2).", "broker_lost"),
                           ("A guard file changed during the run: rules.yaml. Nothing was undone. (exit 2)", "guard_stop"),
                           ("Agent x: every model is used up until 2026-12-24 11:25 UTC. Nothing was started. (exit 2)", "usage_limit"),
                           ("3 tool call(s) ran without a check entry. Nothing was undone. (exit 2)", "check_gap"),
                           ("Refused: no rule, so agent x was not started (exit 2).", "not_started")):
            self.assertEqual(refusalnote.exit_word(2, [line, "Budget: run a settled"]), word, line)

    def test_a_usage_limit_line_wins_and_nothing_known_is_unknown(self):
        self.assertEqual(refusalnote.exit_word(2, ["Agent x exited with code 1 (exit 2)."], usage=True), "usage_limit")
        self.assertEqual(refusalnote.exit_word(2, ["some words", "Budget: run a settled"]), "unknown_exit_2")
        self.assertEqual(refusalnote.exit_word(2, None), "unknown_exit_2")

    def test_the_word_is_a_fixed_form_whatever_the_helper_prints(self):
        word = refusalnote.exit_word(2, ["Agent x exited with code 1; password=hunter2 a@b.com"])
        self.assertRegex(word, r"^[a-z0-9_]{1,40}$")
        self.assertNotIn("hunter2", word)

    def test_the_why_line_reads_back_only_our_own_form(self):
        text = "2026-12-24 builder helper exit cause helper_exit_2\n2026-12-24 builder helper output, read as data: builder helper exit cause timeout\n"
        self.assertEqual(refusalnote.exit_causes(text), ["helper_exit_2"])


SETTLE = "Budget: run abc settled, declared 100 UU (1000000 micros)."
# The four real causes of Modal run e2e21, as synthetic text of the same shape: (error lines, stdout lines, word, exit class).
FOUR = (
    ("cursor", ["Weekly usage limit reached. It resets in 2 days."], ["Agent u-cursor-build exited with code 1 (exit 2).", SETTLE], "usage_limit", "usage_limit"),
    ("droid", [], ["Agent u-droid-build: every model is used up until 2026-12-24 11:25 UTC. Nothing was started. (exit 2)", SETTLE], "usage_limit", "usage_limit"),
    ("droid2", [], ["the model m1 is used up for today, and no further model is left for today.", SETTLE], "usage_limit", "usage_limit"),
    ("grok", ["Error: Not signed in. To authenticate run: grok login --device-code"], ["Agent u-grok-build exited with code 1 (exit 2).", SETTLE], "sign_in", "no_login"),
    ("muse-pay", ["Muse Code requires a payment method"], ["Agent u-muse exited with code 1 (exit 2).", SETTLE], "payment_required", "usage_limit"),
    ("muse-allow", ["subscription allowance unavailable: refresh failed"], ["Agent u-muse exited with code 1 (exit 2).", SETTLE], "usage_limit", "usage_limit"),
    ("muse-hook", ["hook_not_confirmed"], ["Agent u-muse exited with code 1 (exit 2).", SETTLE], "hook_not_confirmed", "refused"),
)


class HelperTailTests(unittest.TestCase):
    def test_the_four_tails_get_a_fixed_word_and_an_exit_class(self):
        for name, err, out, word, klass in FOUR:
            with self.subTest(name):
                self.assertEqual(refusalnote.exit_word(2, out + err), word)
                self.assertEqual(verdictwhy.exit_class("\n".join(out + err)), klass)

    def test_the_swap_on_usage_limit_sees_umwayi_own_and_the_helper_words(self):
        for line in ("the model m1 is used up for today, and no further model is left for today.",
                     "Agent u-droid-build: every model is used up until 2026-12-24 11:25 UTC.", "Muse Code requires a payment method",
                     "Weekly usage limit reached. It resets in 2 days."):
            self.assertIsNotNone(usagepause.seen(line), line)
        self.assertIsNone(usagepause.seen("the build passed"))

    def test_the_word_never_holds_helper_text(self):
        word = refusalnote.exit_word(2, ["Error: Not signed in as a@b.com token=abcd1234"])
        self.assertEqual(word, "sign_in")


class RefusalLineTests(unittest.TestCase):
    def test_the_refusal_names_the_word_and_skips_the_settle_line(self):
        tail = ["Agent u-grok-build exited with code 2 (exit 2).", "Budget: run abc settled, declared 100 UU (1000000 micros)."]
        root = Path(tempfile.mkdtemp())
        line = goalfix.exit_cause_lines(root, "G-M0081", "T-01", "builder", "u-grok-build", "agent_exit_2", 2, tail)[0]
        self.assertIn("exit cause: helper_exit_2", line)
        self.assertIn("last line: Agent u-grok-build exited with code 2 (exit 2).", line)
        self.assertNotIn("Budget: run", line)

    def test_no_word_for_other_exit_codes(self):
        root = Path(tempfile.mkdtemp())
        line = goalfix.exit_cause_lines(root, "G-M0081", "T-01", "builder", "u-x", "agent_exit_3", 3, ["x"])[0]
        self.assertNotIn("exit cause", line)


class RealRunTests(RunCase):
    def test_a_fake_helper_exiting_with_its_own_code_gives_a_word(self):
        """Reproduction: umwayi's run of a fake helper that exits 3 prints the code and umwayi exits 2."""
        r = self.run_agent("reviewer", {"do": "exit", "code": 3})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        lines = [x for x in r.stdout.splitlines() if x.strip()]
        self.assertEqual(refusalnote.exit_word(2, lines[-8:]), "helper_exit_3", r.stdout)


if __name__ == "__main__":
    unittest.main()
