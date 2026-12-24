"""G-0580 (guide review G-0383 points 2 and 3): a readiness mark is read from the helper's ERROR tail only, from a run that ended with a code
that is not 0, with anchored lines per platform. The words of a normal answer, or of code the helper wrote, never mark an agent."""
import calendar
from types import SimpleNamespace

from tests.test_g0524_guide_proven import plant
from tests.test_panel_approves import Case
from umwayi import goalrun as gr, roleseats

PHRASES = ["You can sign in at the page.", "You may need to log in again.", "The pool is used up for today.", "The window resets in 2 days.",
           "Add a payment method.", "def f(): print('Not signed in')", "# every model is used up until 2027-01-15 11:25 UTC"]
REAL = [("cursor", "Weekly usage limit reached. It resets in 2 days.", "usage_limit"),
        ("droid", "Agent u-vibe: every model is used up until 2027-01-15 11:25 UTC. Nothing was started. (exit 2)", "usage_limit"),
        ("droid", "Agent u-vibe: no further model is left for today.", "usage_limit"),
        ("grok", "Error: Not signed in. Run `grok login`.", "sign_in"),
        ("muse", "Error: This model requires a payment method", "payment_required"),
        ("muse", "Error: subscription allowance unavailable", "usage_limit"),
        ("claude-code", "You've hit your limit", "usage_limit"),
        ("opencode", "Error: Free usage exceeded", "usage_limit"),
        ("bedrock", "An error occurred (ThrottlingException) when calling the Converse operation", "usage_limit")]


class ErrorWhy(Case):
    def test_exit_zero_never_marks(self):
        for line in PHRASES + [r[1] for r in REAL]:
            self.assertIsNone(roleseats.error_why("cursor", [line], 0), line)
        self.assertIsNone(roleseats.error_why("cursor", [REAL[0][1]], None))

    def test_loose_phrases_with_a_bad_exit_do_not_mark(self):
        for cli in roleseats.READY_TABLE:
            for line in PHRASES:
                self.assertIsNone(roleseats.error_why(cli, [line], 1), (cli, line))

    def test_the_real_lines_mark(self):
        for cli, line, why in REAL:
            self.assertEqual(roleseats.error_why(cli, [line], 2)[0], why, line)

    def test_stdout_lines_count_only_when_umwayi_wrote_them(self):
        self.assertIsNone(roleseats.error_why("droid", [], 2, own=["Not signed in", "Weekly usage limit reached"]))
        self.assertEqual(roleseats.error_why("droid", [], 2, own=[REAL[1][1]])[0], "usage_limit")

    def test_every_platform_has_a_row(self):
        for cli in ("cursor", "droid", "grok", "muse", "codex", "copilot", "claude-code", "opencode", "vibe", "antigravity", "hermes", "amp", "kimi", "bedrock"):
            self.assertIn(cli, roleseats.READY_TABLE)


class CoolFromRuns(Case):
    T = 1_800_000_000

    def setUp(self):
        super().setUp()
        plant(self.root)

    def run_it(self, code, tail=(), err=()):
        res = SimpleNamespace(code=code, reader=SimpleNamespace(tail=list(tail), err_tail=list(err)))
        stub = SimpleNamespace(root=self.root, env=SimpleNamespace(now=lambda: self.T, when=lambda: "2027-01-15"), agent_of=lambda role: "u-vibe")
        gr._Run.cool_builder(stub, res, "no_login")
        return roleseats.not_ready(self.root, self.T + 1)

    def test_an_answer_with_the_words_and_exit_zero_does_not_mark(self):
        self.assertEqual(self.run_it(0, tail=PHRASES, err=PHRASES), {})

    def test_the_words_in_stdout_with_a_bad_exit_and_no_error_line_only_cool(self):
        self.assertEqual(self.run_it(1, tail=PHRASES), {"u-vibe": "exit_2"})  # the 10 minute cool off of any exit with a code, no 24 hour bench

    def test_an_error_line_marks_and_a_later_success_removes_it(self):
        self.assertEqual(self.run_it(1, err=["Error: Not signed in"]), {"u-vibe": "sign_in"})
        gr._Run.note_run_ok(SimpleNamespace(root=self.root, agent_of=lambda role: "u-vibe"), "builder")
        self.assertEqual(roleseats.not_ready(self.root, self.T + 1), {})

    def test_the_time_of_a_used_up_line_is_kept(self):
        back = calendar.timegm((2027, 1, 15, 11, 25, 0))
        self.run_it(2, tail=[REAL[1][1]])
        self.assertEqual(roleseats.not_ready(self.root, back - 1), {"u-vibe": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, back + 1), {})
