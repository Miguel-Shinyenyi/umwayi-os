"""G-0593: the day cap never ends the loops or the panel vote in open mode, not even when the spend reads None (e2e23 ended
its loop at 126 s that way). Capped mode closes only after two reads. Fakes only: no helper runs, no credit is spent."""
import dataclasses
import tempfile
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests import test_deploy_driver as base
from umwayi import budget, units

CAP = base.PROJECT.daily_cap_uu


class OverCapTests(base.Case):
    def go(self, spends, modes):
        """over_cap with the spend reads and the mode reads given, in order (the last one repeats)."""
        d = self.driver()
        self.slept = []
        d.sleep = self.slept.append
        s, m = list(spends), list(modes)
        nxt = lambda q: q.pop(0) if len(q) > 1 else q[0]  # noqa: E731
        # G-0675 (on purpose): the capped cap judges the meter (measured plus in flight), so the fake meter says all of the spend is measured
        with mock.patch.object(rootstate, "spent_today_uu", side_effect=lambda *a: nxt(s)), \
                mock.patch.object(budget, "open_mode_read", side_effect=lambda *a: nxt(m)), \
                mock.patch.object(driver.Driver, "cap_meter", return_value={"metered": CAP + 9000}):
            return d, d.over_cap()

    def test_open_mode_over_cap_is_not_closed(self):
        d, closed = self.go([CAP + 5000], [True])
        self.assertFalse(closed)

    def test_open_mode_with_an_unreadable_spend_still_closes_after_two_reads(self):
        """The open mode lifts the day CAP, not an unreadable ledger: no run can be reserved then (e2e23: the ledger broke mid slice)."""
        d = self.driver()
        with mock.patch.object(rootstate, "spent_today_uu", return_value=None), \
                mock.patch.object(budget, "open_mode_read", return_value=True):
            self.assertTrue(d.over_cap())
        self.assertEqual(d.cap_why, d.CAP_WHY["spend"])

    def test_an_unreadable_units_file_keeps_what_the_last_read_said(self):
        d = self.driver()
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 1), \
                mock.patch.object(d, "cap_meter", return_value={"metered": CAP + 1}), \
                mock.patch.object(budget, "open_mode_read", side_effect=[True, None]):  # G-0675: measured spend is over the cap too, so the mode decides
            self.assertFalse(d.over_cap())  # open read
            self.assertFalse(d.over_cap())  # unreadable: still open
        self.assertTrue([x for x in self.out if "units.yaml is not readable" in x])

    def test_capped_mode_over_cap_closes_and_names_the_branch(self):
        d, closed = self.go([CAP + 1], [False])
        self.assertTrue(closed)
        self.assertEqual(d.cap_why, "spend over cap")

    def test_capped_mode_under_cap_is_open(self):
        self.assertFalse(self.go([CAP - 1], [False])[1])

    def test_capped_mode_unreadable_spend_needs_two_reads_five_seconds_apart(self):
        d, closed = self.go([None, None], [False])
        self.assertTrue(closed)
        self.assertEqual(d.cap_why, "spend unreadable")
        self.assertEqual(self.slept, [driver.Driver.CAP_WAIT_S])

    def test_capped_mode_one_unreadable_read_then_a_good_one_does_not_close(self):
        d, closed = self.go([None, CAP - 1], [False])
        self.assertFalse(closed)

    def test_capped_mode_with_an_unreadable_units_file_closes_as_open_mode_unreadable(self):
        d, closed = self.go([CAP + 1], [None])
        self.assertTrue(closed)
        self.assertEqual(d.cap_why, "open mode unreadable")
        self.assertEqual(self.slept, [driver.Driver.CAP_WAIT_S])


class RealFilesTests(unittest.TestCase):
    def test_an_invalid_units_file_reads_as_none_and_not_open(self):
        """An invalid file (the live seed read for an earlier day than its rate rows gives 12 problems) is None, not open."""
        with tempfile.TemporaryDirectory() as tmp:
            from pathlib import Path
            (Path(tmp) / "units.yaml").write_text("version: 1\nlimits:\n  per_run: 600\n  mode: open\n", encoding="utf-8")
            self.assertIs(budget.open_mode_read(tmp, "2026-12-24"), True)
            (Path(tmp) / "units.yaml").write_text("version: 1\nlimits:\n  per_run: 600\n  mode: open\n  bogus: 1\n", encoding="utf-8")
            self.assertIsNone(budget.open_mode_read(tmp, "2026-12-24"))
            self.assertFalse(budget.open_mode(tmp, "2026-12-24"))


class LineTests(base.Case):
    def test_the_loop_end_line_carries_the_branch_word(self):
        text = __import__("pathlib").Path(driver.__file__).read_text(encoding="utf-8")
        self.assertIn('f"daily_cap ({self.cap_why})"', text)
        self.assertEqual(set(driver.Driver.CAP_WHY.values()),
                         {"spend over cap", "spend unreadable", "open mode unreadable"})

    def test_the_panel_vote_follows_open_mode(self):
        d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")))
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 9), \
                mock.patch.object(budget, "open_mode_read", return_value=True):
            self.assertNotEqual(d._vote_skipped(), "daily cap reached")
        d2 = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")))
        d2.sleep = lambda s: None
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 9), \
                mock.patch.object(driver.Driver, "cap_meter", return_value={"metered": CAP + 9}), \
                mock.patch.object(budget, "open_mode_read", return_value=False):  # G-0675: a measured spend over the cap
            self.assertEqual(d2._vote_skipped(), "daily cap reached")


TEST_ENV = {"UMWAYI_TEST_MODE": "1"}


class TestModeTests(base.Case):
    """G-0593 (owner): test mode (UMWAYI_TEST_MODE=1, deploy/testmode.py) lifts the day cap, spend over the cap."""

    def over(self, **kw):
        env = {**TEST_ENV, **kw.get("env", {})}
        d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")), environ=env)
        return d

    def test_over_cap_is_false_with_the_spend_over_the_cap_and_capped_mode(self):
        d = self.over()
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 9000), \
                mock.patch.object(budget, "open_mode_read", return_value=False):
            self.assertFalse(d.over_cap())  # the loops go on: the tick check reads over_cap
        with mock.patch.object(rootstate, "spent_today_uu", return_value=None), \
                mock.patch.object(budget, "open_mode_read", return_value=False):
            self.assertTrue(d.over_cap())  # test mode lifts the CAP; a spend that cannot be read still closes

    def test_the_vote_runs(self):
        d = self.over()
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 9000), \
                mock.patch.object(budget, "open_mode_read", return_value=False):
            self.assertNotEqual(d._vote_skipped(), "daily cap reached")

    def test_without_the_word_the_same_spend_closes(self):
        d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")), environ={})
        with mock.patch.object(rootstate, "spent_today_uu", return_value=CAP + 9000), \
                mock.patch.object(driver.Driver, "cap_meter", return_value={"metered": CAP + 9000}), \
                mock.patch.object(budget, "open_mode_read", return_value=False):
            self.assertTrue(d.over_cap())

    def test_the_slice_start_does_not_refuse(self):
        text = __import__("pathlib").Path(driver.__file__).read_text(encoding="utf-8")
        self.assertIn("testmode.on(self.environ))):  # step 19", text)
        self.assertIn("not (budget.open_mode(self.root, self.today()) or testmode.on(self.environ))", text)

    def test_boot_does_not_skip_for_the_cap(self):
        from tests.test_g0343_first_goal_bootstrap import Fakes
        with tempfile.TemporaryDirectory(prefix="umwayi-g593-") as tmp:
            f = Fakes(tmp)
            kw = f.kwargs(panel_approves=True, open_mode=lambda root: False, daily_cap_uu=100, spent_uu=5000)
            kw["environ"] = {**kw["environ"], **TEST_ENV}
            from deploy import boot
            boot.step(**kw)
            self.assertFalse([x for x in f.out if "daily cap leaves no room" in x])
            kw["environ"] = {k: v for k, v in kw["environ"].items() if k != "UMWAYI_TEST_MODE"}
            boot.step(**kw)
            self.assertTrue([x for x in f.out if "daily cap leaves no room" in x])

    def test_the_seed_queue_gets_a_lifted_cap(self):
        from deploy import testmode
        text = __import__("pathlib").Path(driver.__file__).read_text(encoding="utf-8")
        self.assertIn("cap_uu=(testmode.LIFTED if testmode.on(self.environ)", text)
        self.assertGreater(testmode.LIFTED, CAP)


GH, REPO, SHA = "/usr/bin/gh", "o/r", "a" * 40


class CiReadTests(unittest.TestCase):
    def test_last_line_is_redacted_and_cut(self):
        from umwayi import ghwhy
        raw = (b"first\nHTTP 403: token ghp_abcdefghijklmnop for user@example.com Bearer abcdefgh12345678 "
               + b"x" * 300 + b"\n\n")
        line = ghwhy.last_line(raw)
        for bad in ("ghp_", "user@", "abcdefgh12345678"):
            self.assertNotIn(bad, line)
        self.assertLessEqual(len(line), ghwhy.LINE_MAX)
        self.assertEqual(ghwhy.last_line(b""), "")
        self.assertEqual(ghwhy.last_line(b"unknown flag: --commit\n"), "unknown flag: --commit")

    def test_an_unknown_flag_has_its_own_word(self):
        from umwayi import goalpr
        self.assertEqual(goalpr.why_word(b"unknown flag: --commit"), "flag")

    def run_read(self, replies):
        from umwayi import goalci, goalpr
        calls = []

        def fake(argv):
            calls.append(argv)
            code, out, why, line = replies[len(calls) - 1]
            goalpr.LAST_WHY, goalpr.LAST_LINE = why, line
            return code, out
        with mock.patch.object(goalpr, "_gh", fake):
            return goalci.read_runs_why(GH, REPO, SHA), calls

    def test_an_old_gh_falls_back_to_the_rest_endpoint(self):
        import json
        body = json.dumps({"workflow_runs": [{"id": 5, "head_sha": SHA, "status": "completed", "conclusion": "success",
                                              "run_attempt": 1, "name": "ci"}]}).encode()
        ((runs, word), calls) = self.run_read([(1, b"", "flag", "unknown flag: --commit"), (0, body, "", "")])
        self.assertEqual((word, [r["workflowName"] for r in runs]), ("", ["ci"]))
        self.assertEqual(calls[1][1], "api")
        self.assertIn(f"head_sha={SHA}", calls[1][2])

    def test_the_log_line_carries_gh_last_line(self):
        from umwayi import goalci
        ((runs, word), calls) = self.run_read([(1, b"", "gh_error", "HTTP 422: Validation Failed")])
        self.assertEqual((runs, word, len(calls)), (None, "gh_error", 1))
        self.assertEqual(goalci.runs_said(), "; gh said: HTTP 422: Validation Failed")

    def test_both_calls_failing_keeps_the_last_line(self):
        from umwayi import goalci
        ((runs, word), calls) = self.run_read([(1, b"", "flag", "unknown flag: --commit"),
                                               (1, b"", "permission", "HTTP 403: Resource not accessible")])
        self.assertEqual((runs, word, len(calls)), (None, "permission", 2))
        self.assertIn("unknown flag", goalci.runs_said())


if __name__ == "__main__":
    unittest.main()
