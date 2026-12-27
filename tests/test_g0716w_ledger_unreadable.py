"""G-0716w (e2e43: the project root's ledger could not be read, the slice built nothing, and no line said why). Fixtures that fail on the old code.

E43-01/03  the cause is printed: the exception type and the first 120 characters of a UmwayiError, in `stale goals could not be stopped` and in the ledger ask line.
E43-04     the ask line adds the first line of the read only `logbook verify`; the end word is `ledger_unreadable`; the panel line does not say the cap was reached.
E43-05/23  the amendment lane is skipped with one line when the ledger cannot be read; a run refused at its reserve names the cause.
E43-22/29  a silent judge is noted on the amendment and not seated again; two rounds with no verdict stop the lane (a circuit breaker).
E43-20     the Pool end line, Slice spent, Top 3 cost and the run table say `not known` and the cause, never a made up zero or nothing.
E43-21/24  the amendment votes count in `Judge runs` and `Votes`; a vote that seated one agent twice is counted as such."""
import unittest
from pathlib import Path
from unittest import mock

from deploy import amendlane, amendvote, driver, judgelog, judgeslice, rootstate, shadow
from tests import test_deploy_cap_refusal as capbase
from tests import test_g0706b_panel_fixes as fx
from umwayi import amend, budget, panel
from umwayi.errors import UmwayiError


def tamper(root) -> None:
    """The logbook is changed by hand: it no longer matches its recorded hash (the C1 cause of e2e43)."""
    path = Path(root) / "LOGBOOK.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nhand edit\n", encoding="utf-8")


class CauseWords(unittest.TestCase):
    def test_cause_of_names_the_type_and_cuts_a_umwayi_error_at_120_characters(self):
        got = budget.cause_of(UmwayiError("logbook: " + "x" * 400))
        self.assertTrue(got.startswith("UmwayiError: logbook: xxx"))
        self.assertEqual(len(got), len("UmwayiError: ") + 120)

    def test_cause_of_other_errors_gives_the_type_and_the_system_reason_only(self):
        self.assertEqual(budget.cause_of(KeyError("secret entry text")), "KeyError")
        self.assertEqual(budget.cause_of(PermissionError(13, "Permission denied", "/a/secret")), "PermissionError: Permission denied")


class BrokenRoot(capbase.Case):
    def broken(self):
        self.spend(5)
        tamper(self.home / "root")
        (self.home / "root" / ".git").mkdir(parents=True, exist_ok=True)

    def test_the_helpers_name_the_hash_mismatch_and_the_verify_line(self):
        self.broken()
        root = self.home / "root"
        self.assertIn("does not match its recorded hash", budget.ledger_cause(root))
        self.assertTrue(budget.ledger_cause(root).startswith("UmwayiError: "))
        self.assertIn("unexpected text after the entry", budget.ledger_problem(root))  # the first line of `umwayi logbook verify`
        self.assertLessEqual(len(budget.ledger_problem(root)), budget.CAUSE_CHARS)

    def test_a_readable_ledger_has_no_cause(self):
        self.spend(5)
        self.assertEqual(budget.ledger_cause(self.home / "root"), "")
        self.assertEqual(budget.ledger_problem(self.home / "root"), "")

    def test_the_ask_line_names_the_cause_and_the_slice_ends_on_ledger_unreadable(self):
        self.broken()
        with mock.patch.object(budget, "release_dead_reserves", return_value=None):
            r = self.driver().run()
        self.assertEqual((r.exit, r.reason, self.spawned), (3, driver.LEDGER_UNREADABLE, []))
        self.assertEqual(driver.LEDGER_UNREADABLE, "ledger_unreadable")
        lines = [x for x in self.out if x.startswith("Ask me first") and "the ledger cannot be read" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn("cause: UmwayiError: logbook: LOGBOOK.md does not match", lines[0])
        self.assertIn("logbook verify: line 9: unexpected text after the entry", lines[0])
        self.assertNotIn("reached", lines[0].lower())

    def test_the_vote_skip_phrase_says_the_ledger_not_the_cap(self):
        self.broken()
        d = self.driver()
        d.p = __import__("dataclasses").replace(d.p, panel=("a", "b", "c"))
        d.cap_why = driver.Driver.CAP_WHY["spend"]
        with mock.patch.object(driver.Driver, "over_cap", lambda self: True):
            why = d._vote_skipped()
        self.assertTrue(why.startswith("ledger cannot be read"), why)
        self.assertNotIn("cap reached", why)


class StaleGoalsLine(capbase.Case):
    def test_the_stale_goals_line_names_the_cause(self):
        d = self.driver()
        with mock.patch.object(driver.Driver, "stop_stale", side_effect=UmwayiError("logbook: the hash chain is broken at entry 4 (line 90).")), \
                mock.patch.object(driver.Driver, "clear_worktrees", return_value=(0, 0)):
            d.care_goals()
        lines = [x for x in self.out if "stale goals could not be stopped" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("(UmwayiError: logbook: the hash chain is broken at entry 4", lines[0])


class EndLines(capbase.Case):
    def down(self):
        d = self.driver()
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d.root = self.home / "root"
        return d

    def test_the_pool_end_line_is_not_known_not_zero(self):
        d = self.down()
        d._pool_ups, d._pool_downs = 2, 1
        with mock.patch.object(budget, "read_ledger", side_effect=UmwayiError("logbook: x")):
            line = d.pool_end_line()
        self.assertEqual(line, "Pool: spun up 2, discarded 1, UU spent not known (the ledger cannot be read)")

    def test_slice_spent_top_3_and_the_run_table_say_why_they_are_missing(self):
        d = self.down()
        d._end_said = False
        with mock.patch.object(budget, "read_ledger", side_effect=UmwayiError("logbook: LOGBOOK.md does not match its recorded hash")), \
                mock.patch.object(driver.Driver, "slice_end_lines", lambda self: []):
            d.say_end_lines()
        text = "\n".join(self.out)
        self.assertIn("Slice spent: not known (the ledger cannot be read: UmwayiError: logbook: LOGBOOK.md does not match", text)
        self.assertIn("Top 3 cost: not known (the ledger cannot be read", text)
        self.assertIn("Run table: not shown (the ledger cannot be read", text)
        self.assertNotIn("UU spent 0", text)


class AmendLaneSkip(capbase.Case):
    def test_the_lane_is_skipped_once_with_the_cause_and_runs_again_when_the_ledger_reads(self):
        d = self.driver()
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        d.root = self.home / "root"
        ran = []
        with mock.patch.object(budget, "ledger_cause", return_value="UmwayiError: logbook: LOGBOOK.md does not match"), \
                mock.patch.object(amendlane, "run", side_effect=lambda *a, **k: ran.append(1) or []):
            d.amend_lane()
            d.amend_lane()
        self.assertEqual(ran, [])
        lines = [x for x in self.out if "the amendment lane does not run" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn("UmwayiError: logbook: LOGBOOK.md does not match", lines[0])
        with mock.patch.object(budget, "ledger_cause", return_value=""), \
                mock.patch.object(amendlane, "run", side_effect=lambda *a, **k: ran.append(1) or []):
            d.amend_lane()
        self.assertEqual(ran, [1])


class ReserveRefusal(unittest.TestCase):
    def test_a_run_refused_at_its_reserve_names_the_cause(self):
        from umwayi import agents
        src = Path(agents.__file__).read_text(encoding="utf-8")
        self.assertIn("The reservation could not be logged{words}", src)
        self.assertIn("budget.CAUSE_CHARS", src)


class AmendVotes(fx.AmendFixtures):
    NAMES = [fx.GUIDE, fx.VIBE, fx.CODEX, fx.DROID, fx.COPILOT]

    def test_a_silent_judge_is_noted_on_the_amendment(self):
        self.silent = {fx.VIBE}
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, run=self.ask, today=fx.WHEN, out=self.said.append)
        self.assertEqual(judgeslice.silent_on(self.root, "amend A-0003"), {fx.VIBE})

    def test_the_reseat_is_given_the_subject(self):
        seen = []
        real = shadow._reseated
        self.silent = {fx.VIBE}
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))

        def spy(root, builder, names, roles, silent, subject=""):
            seen.append(subject)
            return real(root, builder, names, roles, silent, subject)

        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles), mock.patch.object(shadow, "_reseated", spy):
            amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, run=self.ask, today=fx.WHEN, out=self.said.append)
        self.assertEqual(seen, ["amend A-0003"])

    def test_two_rounds_with_no_verdict_stop_the_vote_and_the_lane(self):
        self.silent = set(self.NAMES)
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            with self.assertRaises(amendvote.LaneStop) as ctx:
                amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, run=self.ask, today=fx.WHEN, out=self.said.append)
        self.assertIn("kept and asked first in the next slice", str(ctx.exception))
        self.assertEqual(len(self.asked), 4, self.asked)  # old code: four rounds, eight asks, no verdict
        self.assertTrue(any("the amendment lane stops for this slice" in x for x in self.said), self.said)
        self.assertTrue(amendvote.breaker_open(self.root))
        self.assertEqual(shadow.deferred(self.root), {"A-0003": "no_seat"})

    def test_the_lane_stops_after_the_breaker_and_stays_stopped_in_the_slice(self):
        said = []
        starts = []

        def vote(root, aid, *a, **k):
            starts.append(aid)
            amendvote.judgeslice.said_once(root, amendvote.BREAKER_KEY)
            raise amendvote.LaneStop("refused: no judge gave a verdict in 2 rounds.")

        rows = [("A-0003", amend.NEW_RULE, "auto-yes-x", amend.OPEN), ("A-0004", amend.NEW_RULE, "auto-yes-y", amend.OPEN)]
        with mock.patch.object(amend, "unmatched_shapes", lambda root, today: []), mock.patch.object(amend, "list_all", lambda root: rows), \
                mock.patch.object(amend, "refuse_never", lambda root, aid, today: None), mock.patch.object(amendvote, "start_vote", vote):
            amendlane.run(self.root, [fx.GUIDE, fx.VIBE, fx.CODEX], today=fx.WHEN, out=said.append)
            amendlane.run(self.root, [fx.GUIDE, fx.VIBE, fx.CODEX], today=fx.WHEN, out=said.append)
        self.assertEqual(starts, ["A-0003"])  # the second amendment and the second pass never start
        self.assertIn(amendlane.LINE_BREAKER_OPEN, said)

    def test_one_agent_seated_twice_in_one_vote_is_counted(self):
        self.silent = {fx.VIBE, fx.DROID}
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        seats = [[fx.DROID, fx.CODEX], [fx.VIBE, fx.CODEX], [fx.VIBE, fx.CODEX]]
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles), mock.patch.object(amendvote, "_reseat", side_effect=seats):
            with self.assertRaises(amend.AmendError):
                amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, run=self.ask, today=fx.WHEN, out=self.said.append)
        self.assertEqual(judgeslice.tallies(self.root).get("twice"), 1)

    def test_the_amendment_asks_count_in_judge_runs_and_the_vote_line(self):
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        before = judgelog.COUNTS["runs"]
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles), mock.patch.object(shadow, "_agent_run", self.ask):
            amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, today=fx.WHEN, out=self.said.append)
        self.assertEqual(judgelog.COUNTS["runs"] - before, 2)
        self.assertEqual(judgeslice.tallies(self.root).get("runs"), 2)
        votes = [x for x in self.said if x.startswith("Panel vote of amendment A-0003")]
        self.assertEqual(len(votes), 1, self.said)
        self.assertTrue(driver.VOTE_LINE.search(votes[0]))


if __name__ == "__main__":
    unittest.main()
