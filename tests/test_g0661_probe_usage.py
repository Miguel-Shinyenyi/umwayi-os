"""G-0661: the sign in probe read a helper that is signed in but out of usage as "not signed in" (e2e30 sign in script, 2026-12-25):
cursor answered "Weekly usage limit reached" and "Model unavailable on Free", grok answered 402 "run out of credits". Fakes only."""
import unittest

from deploy import signin_assist as sa


def run(code, text):
    return lambda argv, env, runner, timeout=None: (code, text, False)


class ProbeUsage(unittest.TestCase):
    def state(self, code, text):
        old = sa.run_status
        sa.run_status = run(code, text)
        self.addCleanup(lambda: setattr(sa, "run_status", old))
        return sa.state_of("cursor", "/h", {}, which=lambda p: "/bin/" + p)

    def test_a_usage_limit_is_signed_in_and_out_of_usage(self):
        for text in ("ActionRequiredError: Weekly usage limit reached. It resets in 1 day.",
                     "ActionRequiredError: Model unavailable on Free Free includes Grok 4.7",
                     'API error (status 402 Payment Required): You have run out of credits personal-team-blocked:spending-limit'):
            self.assertEqual(self.state(1, text), sa.OUT_OF_USAGE, text)

    def test_a_real_sign_in_failure_stays_not_signed_in(self):
        self.assertEqual(self.state(1, "Error: not logged in. Run agent login"), sa.NOT_SIGNED)
        self.assertEqual(self.state(1, "401 Unauthorized"), sa.NOT_SIGNED)

    def test_a_good_answer_is_signed_in(self):
        self.assertEqual(self.state(0, "ok"), sa.SIGNED)


if __name__ == "__main__":
    unittest.main()
