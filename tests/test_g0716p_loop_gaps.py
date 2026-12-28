"""G-0716p: loop, goal and builder gaps of e2e42 (E42-10, 14 to 20, 33, 35 to 38, 55, 58).

Each test fails on the base commit a0d0a4fd and passes here. Fakes only: no helper, no network."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import judgelog, shadow
from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import budget, goalfiles, goalfix, goalloop, goallog, goalrun as gr
from umwayi import goalstate as gs


_HERE = {}


def setUpModule():
    # Tests here use the relative root "r"; run them in a temp directory so no `r/.umwayi` file lands in the tree.
    _HERE["cwd"], _HERE["tmp"] = os.getcwd(), tempfile.TemporaryDirectory()
    os.chdir(_HERE["tmp"].name)


def tearDownModule():
    os.chdir(_HERE["cwd"])
    _HERE["tmp"].cleanup()


class E4217QueuedAtTheFixCap(GoalLoopCase):
    """E42-17 (Q-1705): G-M0143 had used its fix tries, stayed `queued`, and G-M0159 and G-M0160 waited on its files for the whole run."""

    def test_a_queued_task_at_the_fix_cap_holds_no_file_line(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files
        self.assertTrue([b for b in goalfiles.earlier_files(self.root, second) if b[1] == first])  # it holds while it has tries left
        with mock.patch.object(goalfix, "failed_tries", return_value=goalfix.MAX_TRIES):
            self.assertEqual([b for b in goalfiles.earlier_files(self.root, second) if b[1] == first], [])  # old code: the line stays held
            self.assertTrue(goalfiles.lets_go(self.root, first, "T-01", "queued"))
            self.assertFalse(goalfiles.lets_go(self.root, first, "T-01", "running"))  # a running plain start from its kept work does hold

    def test_the_skip_line_says_that_the_task_goes_on_from_its_kept_work(self):
        first = self.g_ready(1)
        ctx = self.ctx()
        st = goalloop._State()
        with mock.patch.object(goalfix, "failed_tries", return_value=goalfix.MAX_TRIES), \
                mock.patch.object(goalloop, "_holds_branch", return_value=True):
            goalloop._retry_failed(ctx, first, st)
        lines = [o for o in self.out if "the fix tries are used" in o]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn("goes on from its kept work", lines[0])  # old code: only "the fix tries are used"


class E4218OneCounter(GoalLoopCase):
    def test_the_release_line_names_runs_and_counted_tries_apart(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        self.move(first, "T-01", "failed", "builder")
        self.move(first, "T-01", "running", "start", fix_try=True)
        self.move(first, "T-01", "failed", "builder")
        self.move(first, "T-01", "running", "start", fix_try=True)
        with mock.patch.object(goalfix, "failed_tries", return_value=2):
            goalloop._guarded_pick(self.ctx(), goalloop._State(), None, ())
        lines = [o for o in self.out if "no longer holds the file line" in o]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn("(2 failed runs in a row, 2 of them counted fix tries)", lines[0])  # old code: "(2 failed tries in a row)" beside "Fix tries: 2"
        self.assertEqual(goalfiles.failed_counts(self.root, first, "T-01"), (2, 0))  # the fixture writes no fix_try event


class E4219BootReserves(unittest.TestCase):
    def led(self, runs):
        return NS(open_runs=lambda: [NS(micros=6000000, run=r) for r in runs])

    def test_open_reservations_of_a_dead_run_are_settled_and_one_line_says_so(self):
        with mock.patch.object(budget, "read_ledger", return_value=self.led(range(10))), mock.patch.object(budget, "settle_lost", return_value=(0, ["x"])) as lost, \
                mock.patch.object(budget.units, "load", return_value=NS(limits={"unknown_worst_case": 100})):
            line = budget.release_dead_reserves(Path("r"), "2026-12-27")
        lost.assert_called_once_with(Path("r"), "2026-12-27", "boot")
        self.assertIn("10 open reservation(s) of a run that is dead (6000 UU held", line)
        self.assertIn("Proof: no run holds the run lock", line)

    def test_a_busy_run_lock_keeps_the_reservations_and_says_so(self):
        with mock.patch.object(budget, "read_ledger", return_value=self.led([1, 2])), mock.patch.object(budget, "settle_lost", return_value=(3, ["Ask me first"])):
            line = budget.release_dead_reserves(Path("r"), "2026-12-27")
        self.assertIn("2 open reservation(s)", line)
        self.assertIn("stay", line)

    def test_nothing_open_says_nothing_and_a_bad_ledger_says_nothing(self):
        with mock.patch.object(budget, "read_ledger", return_value=self.led([])):
            self.assertIsNone(budget.release_dead_reserves(Path("r"), "2026-12-27"))
        with mock.patch.object(budget, "read_ledger", side_effect=budget.LedgerError("bad")):
            self.assertIsNone(budget.release_dead_reserves(Path("r"), "2026-12-27"))


class E4219RealLedger(unittest.TestCase):
    def test_a_real_open_reservation_is_settled_at_boot_and_leaves_the_day(self):
        import tempfile
        from umwayi import logbook, units
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".git").mkdir()
            for i in range(3):
                logbook.append(root, budget.entry("2026-12-27", budget.reserve_text(f"{i:016x}", "a", "claude-code", 600 * units.MICROS_PER_UU), "x", "x"))
            before = budget.day_totals(budget.read_ledger(root), "2026-12-27")
            self.assertEqual(before.reserved, 3 * 600 * units.MICROS_PER_UU)
            line = budget.release_dead_reserves(root, "2026-12-27")
            after = budget.day_totals(budget.read_ledger(root), "2026-12-27")
            self.assertEqual(after.reserved, 0)  # old code: the 1800 UU stay in flight for the whole day
            self.assertLess(after.used, before.reserved)
            self.assertIn("3 open reservation(s) of a run that is dead (1800 UU held", line)
            self.assertIsNone(budget.release_dead_reserves(root, "2026-12-27"))  # said once: nothing is open now


class E4220NoSessionLineForARefusal(unittest.TestCase):
    def run_call(self, refuse):
        lines = []

        def inner(root, agent, prompt, *a, **k):
            shadow._note("ran", code=3, klass="refused" if refuse else "other")
            return ""
        log = judgelog.JudgeLog(lines.append, inner=inner)
        with mock.patch.object(judgelog.judgeprime, "session_state", return_value="new"):
            log._call(Path("r"), "u-bedrock-read-gptoss20b", "ask")
        return lines

    def test_an_agent_that_was_not_started_gets_no_session_line(self):
        self.assertFalse([x for x in self.run_call(True) if x.startswith("Session:")])  # old code: `Session: ... new (judge run)`

    def test_a_run_that_started_still_gets_it(self):
        self.assertTrue([x for x in self.run_call(False) if x.startswith("Session:")])


class E4233OneTrueLine(unittest.TestCase):
    def say(self, votable, counted):
        said = []
        stub = NS(root=Path("r"), goal="G-M0157", task="T-01", say=said.append, env=NS(now=lambda: 5000), builder_words=lambda: ("u-b", "opencode"),
                  ask_owner_for_rule=lambda *a: None)
        with mock.patch("umwayi.amend.votable", return_value=votable), mock.patch("umwayi.roleseats.mark_out"):
            gr._Run.bench_unmatched_builder(stub, {"type": "tool_other", "tool": "run", "answer": "Ask me first", "rule": "none"}, counted=counted)
        return said[0]

    def test_a_call_no_vote_can_resolve_names_who_starts_the_task_again(self):
        line = self.say(False, True)
        self.assertIn("the task swaps to the next builder now", line)
        self.assertNotIn("the panel's answer then starts the task again", line)  # old code said both halves: a swap now and a start by the panel's answer
        self.assertIn("waits for the panel's answer, which then starts it with that next builder", line)
        self.assertEqual(line.count("starts"), 1)

    def test_a_fix_try_keeps_its_swap_line(self):
        line = self.say(False, False)
        self.assertIn("swaps to the next builder now", line)
        self.assertNotIn("then starts the task again", line)


class E4236Remake(unittest.TestCase):
    def test_the_empty_branch_line_is_said_once_for_a_task(self):
        said = []
        stub = NS(goal="G-M0119", task="T-01", root=Path("r"), branch="b", say=said.append, kept_tree=None)
        with mock.patch.object(gr.goalworktree, "ensure", return_value=None), mock.patch.object(gr.GIT, "branch_tip", return_value="a" * 40), \
                mock.patch.object(gr.gg, "worktree_path", return_value="w"), mock.patch.object(gr.gg, "real_root", return_value="r"):
            gr._SAID_EMPTY_REMAKE.discard(("G-M0119", "T-01"))
            gr._Run.remake_orphan_worktree(stub, ("empty", "a" * 40, "a" * 40))
            gr._Run.remake_orphan_worktree(stub, ("empty", "a" * 40, "a" * 40))
        self.assertEqual(len([x for x in said if "holds no work" in x]), 1, said)  # old code: twice
        self.assertIn("no commit of an earlier try reached it", said[0])


class E4237RestartLabels(GoalLoopCase):
    def test_a_restart_with_no_new_free_restart_event_is_not_labelled_a_free_restart(self):
        free = {"kind": goallog.FREE_RESTART_KIND, "data": {"n": 1, "cause": "x"}}
        ctx = self.ctx()
        goalloop._FREE_SEEN.clear()
        goalloop._RECORD_RESTARTS.clear()
        with mock.patch.object(goalloop.gl, "_events", return_value=([free, free, free], [])):
            first = goalloop._free_note(ctx, "G-0001", "T-01")
            second = goalloop._free_note(ctx, "G-0001", "T-01")
        self.assertEqual(first, " (the 3 free restarts are used, so this try is counted if it ends the same way)")  # G-0717y (E44-14)
        self.assertIn("restart 1 after a record fault", second)  # old code: `free restart 3 of 3` again
        self.assertNotIn("free restart 3 of 3", second)


class E4238Tag(unittest.TestCase):
    def test_the_loop_line_names_a_declared_figure(self):
        from umwayi import loopspend
        run = "ab" * 8
        loopspend.note_run("builder", run, 100, 36, "u-x", "declared")
        text = loopspend.runs_text([("builder", run, 100)])
        self.assertIn(f"builder {run} 100 UU (declared) in 36 s", text)  # old code: no word
        rows = budget.run_rows("Loop: goal G-M0154 task T-01 run ended after 433 s: failed (tests)." + text)
        self.assertEqual([(r["run"], r["uu"], r["seconds"]) for r in rows], [(run, 100, 36)])  # the run table still reads it


class E4214DrawLines(unittest.TestCase):
    def test_the_timeout_line_names_the_task_size_behind_the_minutes(self):
        from deploy import panelstep
        said = []
        panelstep._FIT_SAID.clear()
        with mock.patch.object(panelstep.roleseats, "timeout_low", return_value=["a"]):
            panelstep._fit_timeout(Path("r"), ("a", "b"), 38, said.append, 25)
        self.assertEqual(said, ["Draw: skipped 1 builders: their timeout is under the 38 min this goal needs, 1.5 times its largest task of 25 min (a)"])


class E4215RedrawOnce(unittest.TestCase):
    def test_the_same_out_agent_is_named_once_for_a_task(self):
        self.assertTrue(gr.first_redraw_say("G-M0139", "T-01", "builder", "u-grok-build", "u-codex-build"))
        self.assertFalse(gr.first_redraw_say("G-M0139", "T-01", "builder", "u-grok-build", "u-codex-build"))
        self.assertTrue(gr.first_redraw_say("G-M0139", "T-01", "builder", "u-grok-build", "u-builder"))


class E4216Cause(unittest.TestCase):
    def test_a_refused_start_names_its_cause(self):
        res = NS(code=3, reader=NS(tail=["Ask me first", "Rule: (none)", "Reason: No rule matches this action.", "Agent x was not started."], err_tail=[]))
        text = gr._Run.refusal_cause_text(NS(), res)
        self.assertTrue(text.startswith(" (cause: "), text)
        self.assertIn("not started", text)

    def test_a_silent_refusal_says_that_it_printed_nothing(self):
        text = gr._Run.refusal_cause_text(NS(), NS(code=0, reader=NS(tail=[], err_tail=[])))
        self.assertIn("printed no line", text)


class E4235SessionLineIsNoCause(unittest.TestCase):
    def test_a_session_line_is_not_the_last_line_of_the_helper(self):
        reader = NS(tail=["Session: u-x has no session here, short orientation", "Agent u-x finished exit 0 after 7 s"], out=[])
        said = gr._helper_last_words(reader)
        self.assertNotIn("Session", said)  # old code: `Session: ... has no session here` was named as the last line
        self.assertIn("finished exit 0 after 7 s", said)


class E4255CommitExit0Work(unittest.TestCase):
    def stub(self, code):
        s = NS()
        s.__dict__["_last_run"] = {"builder": (171, NS(code=code, reader=NS(tail=[], err_tail=[], usage=None)))}
        s.branch = "b"
        s.packet = NS(files=("a", "b"))
        s.own = ()
        return s

    def test_exit0_with_changes_and_no_commit_is_committed_not_failed(self):
        git = NS(status=lambda root, path: [("??", "a"), (" M", "b")], commit_paths=mock.Mock(return_value=True))
        with mock.patch.object(gr, "_exit_class_of", return_value="other"):
            self.assertTrue(gr._Run.commit_exit0_work(self.stub(0), git, "w", "r"))
        git.commit_paths.assert_called_once_with("r", "w", "b", ["a", "b"])  # G-0716u: the named in scope paths, not the tree

    def test_a_non_zero_exit_a_usage_limit_or_a_clean_tree_commits_nothing(self):
        git = NS(status=lambda root, path: [("??", "a")], commit_paths=mock.Mock(return_value=True))
        with mock.patch.object(gr, "_exit_class_of", return_value="other"):
            self.assertFalse(gr._Run.commit_exit0_work(self.stub(2), git, "w", "r"))
        with mock.patch.object(gr, "_exit_class_of", return_value="usage_limit"):
            self.assertFalse(gr._Run.commit_exit0_work(self.stub(0), git, "w", "r"))
        clean = NS(status=lambda root, path: [], commit_paths=mock.Mock())
        with mock.patch.object(gr, "_exit_class_of", return_value="other"):
            self.assertFalse(gr._Run.commit_exit0_work(self.stub(0), clean, "w", "r"))
        clean.commit_paths.assert_not_called()


class E4258SliceEnd(GoalLoopCase):
    def test_no_pr_line_waits_while_another_lane_builds(self):
        first = self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        with mock.patch.object(goalfiles, "_clock", self.clock):
            st = goalloop._State()
            goalloop._slice_end(self.ctx(), st)
            self.assertEqual([o for o in self.out if o.startswith("Slice end: no PR")], [], self.out)  # old code: said while a lane ran
            self.assertTrue(goalloop._other_lane_running(self.ctx()))

    def test_it_is_said_when_no_lane_runs(self):
        self.g_ready(1)
        goalloop._slice_end(self.ctx(), goalloop._State())
        self.assertTrue([o for o in self.out if o.startswith("Slice end: no PR")], self.out)


class E4210BuildNeedsALongRunsTime(unittest.TestCase):
    def test_a_build_needs_the_upper_quartile_of_the_runs_of_the_slice(self):
        with mock.patch.object(goalloop, "_RUNS", [200, 220, 240, 599]):
            self.assertEqual(goalloop.start_floor(), 599)  # n04 (Q-1887): max(median, longest of fewer than 8 runs); was the median 230
            self.assertEqual(goalloop.build_start_floor(["umwayi/goalloop.py"]), 599)  # old code: 230, a build with 570 s left began and ran 599 s
            self.assertEqual(goalloop.build_start_floor(["docs/x.md"]), 240)  # n04: min(SHORT_BUILD_START_S, start_floor()); was 230  # a short docs task keeps its shorter floor
        with mock.patch.object(goalloop, "_RUNS", [200, 220]):
            self.assertEqual(goalloop.build_start_floor(["umwayi/goalloop.py"]), goalloop.MIN_BUILD_START_S)  # fewer than three runs: the flat floor


if __name__ == "__main__":
    unittest.main()
