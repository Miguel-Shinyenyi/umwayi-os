"""G-0707c (owner order 2026-12-26: an error is never told as a sign in; each helper error relays its exact issue). Every reader of "why did a
helper fail" goes through `umwayi/failcause.py`: clisession.fail_word, orient.warm_class, verdictwhy.exit_class, routeprobe.probe record plus
probecount.why_not, and signincheck.judge. The same text has the same cause everywhere. Texts are the real ones of tests/fixtures/failcause_texts.json
(agy quota, amp out of credits, kimi failed, droid not logged in) plus three made texts: a limit text that mentions a login, a 403, a timeout."""
import json
import tempfile
import unittest
from pathlib import Path

from umwayi import clisession, failcause, orient, probecount, routeprobe, routetable, signincheck, verdictwhy

ROWS = json.loads((Path(__file__).parent / "fixtures" / "failcause_texts.json").read_text(encoding="utf-8"))


def real(cli, cause):
    return next(r for r in ROWS if r["cli"] == cli and r["cause"] == cause)["text"]


AGY_QUOTA = real("agy", "out_of_usage")
AMP_CREDITS = real("amp", "out_of_usage")
KIMI_FAILED = real("kimi", "unknown")
DROID_LOGIN = real("droid", "not_signed_in")
QUOTA_WITH_LOGIN = "Individual quota reached. Sign in with another account or log in at the website to upgrade. Resets in 5h."
FORBIDDEN = "HTTP 403 Forbidden: the gateway refused this model"
TIMED_OUT = "droid: timed out after 60 s"


class TheFixtureTextsHoldTheirCause(unittest.TestCase):
    def test_causes(self):
        self.assertEqual(failcause.classify("agy", 3, AGY_QUOTA)[0], failcause.OUT_OF_USAGE)
        self.assertEqual(failcause.classify("amp", 1, AMP_CREDITS)[0], failcause.OUT_OF_USAGE)
        self.assertEqual(failcause.classify("kimi", 1, KIMI_FAILED)[0], failcause.UNKNOWN)
        self.assertEqual(failcause.classify("droid", 1, DROID_LOGIN)[0], failcause.NOT_SIGNED_IN)
        self.assertEqual(failcause.classify("agy", 3, QUOTA_WITH_LOGIN)[0], failcause.OUT_OF_USAGE)
        self.assertEqual(failcause.classify("droid", 1, FORBIDDEN)[0], failcause.UNKNOWN)


class ClisessionFailWord(unittest.TestCase):
    def test_agy_quota_is_out_of_usage(self):
        self.assertEqual(clisession.fail_word(AGY_QUOTA), "out_of_usage")

    def test_amp_out_of_credits_is_out_of_usage(self):
        self.assertEqual(clisession.fail_word(AMP_CREDITS), "out_of_usage")

    def test_a_limit_that_mentions_a_login_is_not_a_sign_in(self):
        self.assertEqual(clisession.fail_word(QUOTA_WITH_LOGIN), "out_of_usage")

    def test_a_403_is_not_a_sign_in(self):
        self.assertEqual(clisession.fail_word(FORBIDDEN), "no_answer")

    def test_kimi_failed_keeps_its_own_word(self):
        self.assertEqual(clisession.fail_word(KIMI_FAILED), "failed")

    def test_a_timeout_text_is_no_sign_in(self):
        self.assertEqual(clisession.fail_word(TIMED_OUT), "no_answer")

    def test_a_real_not_logged_in_is_still_not_signed_in(self):
        self.assertEqual(clisession.fail_word(DROID_LOGIN), "not_signed_in")

    def test_a_limit_word_ends_a_failed_resume(self):
        self.assertTrue(clisession.resume_gives_up("out_of_usage", AGY_QUOTA))
        self.assertFalse(clisession.resume_gives_up("not_signed_in", DROID_LOGIN))


class OrientWarmClass(unittest.TestCase):
    def test_agy_quota_is_usage_limit(self):
        self.assertEqual(orient.warm_class(3, [AGY_QUOTA])[0], "usage_limit")

    def test_amp_credits_is_usage_limit(self):
        self.assertEqual(orient.warm_class(1, [AMP_CREDITS])[0], "usage_limit")

    def test_a_limit_that_mentions_a_login_is_usage_limit(self):
        self.assertEqual(orient.warm_class(1, [QUOTA_WITH_LOGIN])[0], "usage_limit")

    def test_kimi_failed_is_an_exit_code(self):
        self.assertEqual(orient.warm_class(1, [KIMI_FAILED])[0], "exit_code")

    def test_a_timeout_is_a_timeout(self):
        self.assertEqual(orient.warm_class(None, [TIMED_OUT])[0], "timeout")

    def test_droid_not_logged_in_is_not_signed_in(self):
        self.assertEqual(orient.warm_class(1, [DROID_LOGIN])[0], "not_signed_in")

    def test_the_old_phrases_still_count_when_no_other_cause_is_known(self):
        self.assertEqual(orient.warm_class(1, ["Please sign in to continue"])[0], "not_signed_in")


class VerdictWhyExitClass(unittest.TestCase):
    def test_agy_quota_is_usage_limit(self):
        self.assertEqual(verdictwhy.exit_class(AGY_QUOTA), "usage_limit")

    def test_amp_credits_is_usage_limit(self):
        self.assertEqual(verdictwhy.exit_class(AMP_CREDITS), "usage_limit")

    def test_a_429_is_usage_limit(self):
        self.assertEqual(verdictwhy.exit_class("API error: status 429"), "usage_limit")

    def test_a_limit_that_mentions_a_login_is_usage_limit(self):
        self.assertEqual(verdictwhy.exit_class(QUOTA_WITH_LOGIN), "usage_limit")

    def test_a_403_is_refused_not_no_login(self):
        self.assertEqual(verdictwhy.exit_class(FORBIDDEN), "refused")
        self.assertEqual(verdictwhy.exit_class("403"), "refused")

    def test_a_longer_number_is_no_403(self):
        self.assertEqual(verdictwhy.exit_class("job 14031 ended"), "other")

    def test_kimi_failed_is_other(self):
        self.assertEqual(verdictwhy.exit_class(KIMI_FAILED), "other")

    def test_a_timeout_is_timed_out(self):
        self.assertEqual(verdictwhy.exit_class(TIMED_OUT), "timed_out")

    def test_a_login_word_alone_is_no_no_login(self):
        for text in ("Open the sign in page to see usage", "credential helper configured", "authentication mode: oauth"):
            self.assertEqual(verdictwhy.exit_class(text), "other", text)

    def test_a_real_not_logged_in_is_no_login(self):
        self.assertEqual(verdictwhy.exit_class(DROID_LOGIN), "no_login")
        self.assertEqual(verdictwhy.exit_class("401 Unauthorized"), "no_login")
        self.assertEqual(verdictwhy.exit_class("unable to locate credentials"), "no_login")


class ProbeRecordAndWhyNot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def why(self, route, code, text, timed_out=False):
        rec = routeprobe._record_of(routetable.get(route), code, text, timed_out, 1.0, "2026-12-26")
        rec = routetable.stamp(dict(rec), routetable.get(route))
        path = Path(self.tmp.name) / routetable.PROBES_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"probes": {route: rec}}), encoding="utf-8")
        return rec, probecount.why_not(self.tmp.name, route)

    def test_agy_quota_is_a_limit(self):
        rec, word = self.why("antigravity", 3, AGY_QUOTA)
        self.assertEqual((rec["signin_enough"], rec["fail_cause"], word), ("unknown", "out_of_usage", "limit"))

    def test_amp_credits_is_a_limit(self):
        rec, word = self.why("amp", 1, AMP_CREDITS)
        self.assertEqual((rec["fail_cause"], word), ("out_of_usage", "limit"))

    def test_a_limit_that_mentions_a_login_is_not_a_sign_in(self):
        rec, word = self.why("antigravity", 3, QUOTA_WITH_LOGIN)
        self.assertEqual((rec["signin_enough"], word), ("unknown", "limit"))

    def test_a_403_is_not_a_sign_in(self):
        rec, word = self.why("droid", 1, FORBIDDEN)
        self.assertEqual((rec["signin_enough"], word), ("unknown", "no_answer"))

    def test_kimi_failed_is_no_answer(self):
        rec, word = self.why("kimi", 1, KIMI_FAILED)
        self.assertEqual((rec["signin_enough"], word), ("unknown", "no_answer"))

    def test_a_timeout_is_timed_out(self):
        rec, word = self.why("droid", None, "", timed_out=True)
        self.assertEqual((rec["fail_cause"], word), ("timeout", "timed_out"))

    def test_droid_not_logged_in_is_not_signed_in(self):
        rec, word = self.why("droid", 1, DROID_LOGIN)
        self.assertEqual((rec["signin_enough"], rec["fail_cause"], word), ("no", "not_signed_in", "not_signed_in"))

    def test_a_network_fault_names_itself(self):
        self.assertEqual(self.why("hermes", 1, "Error: getaddrinfo ENOTFOUND api.example.invalid")[1], "network")

    def test_an_older_record_without_a_cause_reads_as_before(self):
        rec = routetable.stamp({"ran": True, "exit_code": 1, "timed_out": False, "signin_enough": "no", "limit_signal_seen": False, "when": "2026-12-26"},
                               routetable.get("droid"))
        path = Path(self.tmp.name) / routetable.PROBES_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"probes": {"droid": rec}}), encoding="utf-8")
        self.assertEqual(probecount.why_not(self.tmp.name, "droid"), "not_signed_in")


class SignInCheckJudge(unittest.TestCase):
    def test_agy_quota_is_not_known(self):
        self.assertEqual(signincheck.judge("agy", 3, AGY_QUOTA), signincheck.UNKNOWN)
        self.assertEqual(signincheck.fault_of("agy", 3, AGY_QUOTA), "out_of_usage")

    def test_amp_credits_is_not_known(self):
        self.assertEqual(signincheck.judge("amp", 1, AMP_CREDITS), signincheck.UNKNOWN)

    def test_a_limit_with_a_login_hint_is_not_a_sign_in(self):
        text = "Quota reached. No account has credits left; run `amp login` to add another."
        self.assertEqual(signincheck.judge("amp", 1, text), signincheck.UNKNOWN)
        self.assertEqual(signincheck.fault_of("amp", 1, text), "out_of_usage")

    def test_kimi_failed_is_not_known(self):
        self.assertEqual(signincheck.judge("amp", 1, KIMI_FAILED), signincheck.UNKNOWN)
        self.assertIsNone(signincheck.fault_of("amp", 1, KIMI_FAILED))

    def test_a_timeout_is_not_known(self):
        self.assertEqual(signincheck.judge("droid", None, "", timed_out=True), signincheck.UNKNOWN)
        self.assertEqual(signincheck.fault_of("droid", None, "", True), "timeout")

    def test_droid_plain_text_not_logged_in_is_not_signed(self):
        self.assertEqual(signincheck.judge("droid", 1, DROID_LOGIN), signincheck.NOT_SIGNED)

    def test_a_real_not_logged_in_is_still_not_signed(self):
        self.assertEqual(signincheck.judge("amp", 1, real("muse", "not_signed_in")), signincheck.NOT_SIGNED)
        self.assertEqual(signincheck.judge("grok", 0, "You are not authenticated."), signincheck.NOT_SIGNED)


if __name__ == "__main__":
    unittest.main()
