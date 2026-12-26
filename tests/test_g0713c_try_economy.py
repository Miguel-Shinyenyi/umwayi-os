"""G-0713c builder Y3 (Modal run e2e39: E39-24, 25, 26, 27, 30, 31, 32, 35, and the Sources line of E36-36). Real code in planted roots (scratch dirs);
only the clock, the guide run and the child processes are stood in. Each test fails on the code of 7fbca7f2."""
from __future__ import annotations

import os
import tempfile
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import fix_builder
from tests.test_g0525_stuck_tasks import Stuck
from tests.test_g0710a_already_done import LOGGED, Idle, satisfied
from umwayi import budget, gapfeed, goal as gl, goalfix as gf, goallog, goalrun as gr, goalstate as gs, taskqueue

T1 = "T-01"
RUN_A, RUN_B = "a" * 16, "b" * 16


class ProxyBody(Idle):
    """E39-25, E39-26, E39-39: a refused request body is the route's limit. The first one is a free restart that swaps the agent and tells the next
    builder the real size and limit; only a second one with another builder counts."""

    def try_once(self, goal):
        with satisfied():
            return self.idle_try(goal, [{"print": LOGGED}, {"print": LOGGED}, {"exit": 0}])

    def test_the_first_refusal_is_a_free_restart_with_the_real_sizes_and_a_swap(self):
        goal = self.builder_failed_task()
        with mock.patch("umwayi.roleseats.mark_body_refused", return_value=True) as marked:
            o = self.try_once(goal)
        self.assertEqual(o.word, "proxy_body", o)
        events = self.events(goal)
        self.assertEqual(gf.failed_tries(events), 0, "the first refusal is not a counted try")
        kinds = self.kinds(goal)
        self.assertIn((goallog.FREE_RESTART_KIND, "proxy_body"), kinds)
        self.assertNotIn((gf.FIX_TRY_KIND, "proxy_body"), kinds)
        seen = [e["data"] for e in events if e["kind"] == goallog.PROXY_BODY_KIND]
        self.assertEqual([(d["bytes"], d["limit"]) for d in seen], [(1323752, 512000)])
        self.assertTrue(marked.called, "the agent is put out of the draw")
        said = "\n".join(self.out)
        self.assertIn("1323752 bytes and the limit is 512000 bytes", said)
        self.assertIn("this try is NOT counted", said)
        self.assertNotIn("sends a smaller request", said, "the old promise that nothing kept")

    def test_a_second_refusal_with_another_builder_counts(self):
        goal = self.builder_failed_task()
        with mock.patch.object(gr._Run, "proxy_body_agents", return_value=["u-another-agent"]), mock.patch("umwayi.roleseats.mark_body_refused", return_value=True):
            self.try_once(goal)
        self.assertEqual(gf.failed_tries(self.events(goal)), 1, "a second refusal by another builder is a failed try")
        self.assertIn("this try is counted", "\n".join(self.out))

    def test_the_next_prompt_names_the_size_and_the_limit_in_bytes(self):
        goal = self.builder_failed_task()
        with mock.patch("umwayi.roleseats.mark_body_refused", return_value=True):
            self.try_once(goal)
        lines = gr._FixRun(self.env, goal, T1).fix_blocks()
        text = "\n".join(lines)
        self.assertIn("1323752 bytes sent, limit 512000 bytes", text)
        self.assertEqual(lines[0], gf.DATA_HEAD)

    def test_the_sizes_are_read_from_the_proxy_log_line(self):
        reader = NS(out=[], tail=["x", LOGGED], err_tail=[])
        self.assertEqual(gr.proxy_body_sizes(reader), (1323752, 512000))
        self.assertIsNone(gr.proxy_body_sizes(NS(out=["nothing"], tail=[], err_tail=[])))


class CheckLogFault(Idle):
    """E39-27: a check run that ends on the logbook is a free restart, and it does not make the builder's later claim untrusted."""

    def test_the_cause_word_holds_for_the_tester_and_the_check(self):
        for role in ("builder", "tester", "check"):
            self.assertEqual(gr.cause_of_exit(2, role=role, why="log_fault"), "log_fault")
        self.assertEqual(gr.cause_of_exit(2, role="check", why="unknown_exit_2"), "check_exit_2")

    def test_a_check_that_met_the_logbook_lock_is_not_a_failed_try_and_the_claim_stays_trusted(self):
        goal = self.builder_failed_task()
        with mock.patch.object(gr, "FREE_WAIT_S", 0):
            self.fix(goal, [{"steps": fix_builder(1), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                            {"steps": [{"print": "The logbook can no longer be written."}, {"exit": 2}], "spend": 0}])
        self.assertEqual(gf.failed_tries(self.events(goal)), 0, "no counted try")
        self.assertIn((goallog.FREE_RESTART_KIND, "log_fault"), self.kinds(goal))
        self.assertEqual(self.task_state(goal)[1], "builder", "the reason of the task is not `check`, so a later claim is not untrusted")
        with satisfied():
            o = self.idle_try(goal)
        self.assertNotEqual(o.word, "already_done_untrusted", o)
        self.assertNotIn("The claim is not trusted", "\n".join(self.out))


class GapText(Stuck):
    """E39-30: a plan that only rewords gap text is refused for every cause of a gap row, also with test files that nothing reads."""

    ROW = "Plan the queue task Q-M0369: G-M0139 T-01 parked as check_unclear. Stuck task G-M0139 T-01, branch umwayi/g-m0139-t-01, state failed (check). Last causes: check_unclear."

    def test_a_check_unclear_row_with_a_new_test_file_is_refused(self):
        plan = [NS(files=["umwayi/gapfeed.py", "tests/test_qm0369_unclear_stuck.py"]), NS(files=["docs/panel.md"])]
        self.assertTrue(gr.plan_only_gap_text(self.ROW, plan, self.root))

    def test_an_existing_test_file_of_another_name_is_real_work(self):
        existing = "tests/test_existing_file.py"
        os.makedirs(os.path.join(self.root, "tests"), exist_ok=True)
        with open(os.path.join(self.root, existing), "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        self.assertFalse(gr.plan_only_gap_text(self.ROW, [NS(files=["umwayi/gapfeed.py", existing])], self.root))

    def test_a_plan_with_a_code_file_stands_and_a_plan_with_no_gap_file_stands(self):
        self.assertFalse(gr.plan_only_gap_text(self.ROW, [NS(files=["umwayi/gapfeed.py", "umwayi/goalrun.py"])], self.root))
        self.assertFalse(gr.plan_only_gap_text(self.ROW, [NS(files=["tests/test_new_x.py"])], self.root))
        self.assertFalse(gr.plan_only_gap_text("a row of no gap", [NS(files=["umwayi/gapfeed.py"])], self.root))

    def test_the_row_body_of_every_cause_carries_the_stuck_mark(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, T1, "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        self.assertIn(gapfeed.STUCK_MARK, row.recommendation)


class HoldRow(Stuck):
    """E39-31: no plan can add a task to an open goal, so a gap row whose stuck task shares a file with another open goal waits for that goal."""

    def test_the_row_waits_for_the_open_goal_that_holds_the_file_and_says_so_once(self):
        stuck = self.g_approved()
        gs.change_state(self.root, stuck, T1, "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        self.assertEqual(gl._next_row(self.qctx()).id, row.id, "with no other open goal the row is planned")
        other = self.g_approved()
        got = gl._file_holder(self.qctx(), row, {}, [row])
        self.assertIsNotNone(got, "the second approved goal holds the same file")
        self.assertEqual(got[0], other)
        self.assertIsNone(gl._next_row(self.qctx()), "the row waits")
        self.assertIsNone(gl._next_row(self.qctx()))
        lines = [x for x in self.said if "waits: goal" in str(x)]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn(f"goal {other} still changes", lines[0])
        self.assertIn("No second goal is made on that file", lines[0])

    def test_the_goal_of_the_stuck_task_does_not_hold_its_own_row(self):
        stuck = self.g_approved()
        gs.change_state(self.root, stuck, T1, "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        self.assertIsNone(gl._file_holder(self.qctx(), row, {}, [row]))


class RecordRetry(Stuck):
    """E39-32: a plan that ends on `record` runs once more on the same goal; no goal id is burned for it."""

    def test_one_retry_on_the_same_goal(self):
        real = gr.run_plan
        calls = []

        def flaky(env, goal):
            calls.append(goal)
            if len(calls) == 1:
                return gr.Outcome(2, "", "", "record")
            return real(env, goal)
        from tests.goal import cmdsupport as cs
        before = len(gs.list_goals(self.root))
        with mock.patch.object(gr, "run_plan", flaky), mock.patch.object(gl, "RECORD_RETRY_S", 0):
            code = self.call("start", "Make it so.", "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1], "the same goal")
        self.assertEqual(len(gs.list_goals(self.root)), before + 1, "one goal id, not two")
        self.assertTrue(any("tried once more on this goal" in str(x) for x in self.out + self.said), (self.out, self.said))

    def test_a_second_record_failure_ends_the_pass_as_before(self):
        calls = []

        def broken(env, goal):
            calls.append(goal)
            return gr.Outcome(2, "", "", "record")
        with mock.patch.object(gr, "run_plan", broken), mock.patch.object(gl, "RECORD_RETRY_S", 0):
            code = self.call("start", "Make it so.", "claude-guide", 20, scripts=[])
        self.assertEqual(code, 2)
        self.assertEqual(len(calls), 2, "one retry and no more")


class OwnEntries(Stuck):
    """E39-24, G-0713e: a rule block that names no run is dropped (more than one run active) only when its Matcher fields name ANOTHER platform."""

    def entries(self):
        return [NS(source=gr.BLOCK_SOURCE, added="Rule r gave No", checked=f"rules matched: x; supervised run: {RUN_A}"),
                NS(source=gr.BLOCK_SOURCE, added="No rule gave No; Matcher fields: platform codex; type tool_Bash", checked="rules matched: none"),
                NS(source=gr.BLOCK_SOURCE, added="No rule gave No; Matcher fields: platform opencode; type tool_Bash", checked="rules matched: none"),
                NS(source=gr.BLOCK_SOURCE, added="Rule oc-build-no-chain gave No", checked="rules matched: oc-build-no-chain"),
                NS(source=gr.BLOCK_SOURCE, added="Rule r gave No", checked=f"rules matched: y; supervised run: {RUN_B}")]

    def own(self, reserves, platform="opencode"):
        mark = gr.run_mark(0, {RUN_A}, platform)
        with mock.patch.object(budget, "parse_ledger", return_value=NS(reserves=reserves, settles={})):
            return [e.checked + "|" + e.added for e in gr.own_entries(self.entries(), mark)]

    def test_two_runs_keep_the_own_platform_and_the_unnamed_entry_and_drop_the_other_platform_and_the_other_run(self):
        got = self.own({RUN_A: 1, RUN_B: 1})
        self.assertEqual(len(got), 3, got)
        self.assertFalse(any("platform codex" in g or RUN_B in g for g in got), got)
        self.assertTrue(any("platform opencode" in g for g in got), "a real block of this run's platform stays")
        self.assertTrue(any("oc-build-no-chain" in g for g in got), "an entry that names no platform stays (fail closed)")

    def test_two_runs_without_a_known_platform_drop_only_the_other_run(self):
        self.assertEqual(len(self.own({RUN_A: 1, RUN_B: 1}, platform=None)), 4)

    def test_one_active_run_keeps_every_entry_of_its_own(self):
        self.assertEqual(len(self.own({RUN_A: 1})), 5)

    def test_a_check_entry_of_another_source_with_no_run_stays(self):
        mark = gr.run_mark(0, {RUN_A}, "opencode")
        entries = [NS(source="umwayi agent run", added="Matcher fields: platform codex;", checked="no run named")]
        with mock.patch.object(budget, "parse_ledger", return_value=NS(reserves={RUN_A: 1, RUN_B: 1}, settles={})):
            self.assertEqual(len(gr.own_entries(entries, mark)), 1)


class RoleOnEveryRun(Idle):
    """E39-35: every child of the supervisor names its role on the reserve entry, so the Budget line never says `Role not recorded`."""

    def test_each_run_gets_its_role(self):
        seen = []
        orig = rs.ChildDouble.spawn

        def spy(self_, argv, cwd, environ):
            seen.append(environ.get(budget.ROLE_ENV))
            return orig(self_, argv, cwd, environ)
        goal = self.approved(n=1)
        with mock.patch.object(rs.ChildDouble, "spawn", spy):
            self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                     {"steps": rs.check_steps(), "spend": 1}])
        self.assertTrue(seen and all(seen), seen)
        self.assertEqual(seen[0], "builder")
        self.assertIn("tester", seen)


class SourcesLine(Idle):
    def test_the_line_names_the_builder_and_the_refusal(self):
        text = gr._Run.check_builder_report.__doc__
        self.assertIn("SOURCE_REFUSALS_MAX", text)
        said = []
        fake = NS(goal="G-M0001", task="T-01", root=self.root, say=said.append, keep_why=lambda x: None, task_pins=lambda: [],
                  research_topic=lambda: "t", env=NS(when=lambda: "2026-12-27"), builder_now=lambda: "u-test-builder",
                  story_refusals=lambda kind=None: 0, record_event=lambda *a, **k: None, finish=lambda *a, **k: None, __dict__={})
        stored = [{"who": "guide", "id": "R-0001"}]
        with mock.patch("umwayi.research.enabled", return_value=True), mock.patch("umwayi.research.matching", return_value=stored), \
                mock.patch("umwayi.pinning.pins_read", return_value="x"):
            gr._Run.check_builder_report(fake, NS(reader=NS(tail=["no ids here"])))
        self.assertTrue(any("builder u-test-builder, refusal 1 of" in x for x in said), said)
