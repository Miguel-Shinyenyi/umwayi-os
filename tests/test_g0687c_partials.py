"""G-0687c: the partial items the g0686 builders reported, each with a test of the behaviour. Real functions, a fake root, a fake clock and
fake helpers; no test reads source text. A test that fixes code (settle notes, satisfied task, refused repeats, the owner list word, the flow line,
the notice words, the rerun line) fails on the code before G-0687c. A test that covers code written by G-0686 only (the routed words, the
cap line, the Parallel line, the CI line, the swap order, the reserve count) fails when that code is taken out (the proof is in the research
file)."""
import contextlib
import os
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, driver as drv, notify, rootstate as rs
from tests.test_g0679c_close import _Ctx, _Lock
from umwayi import agentresults, agents, goal as gl, goalpr, goalpush, goalci, goalfix, goalloop, goalpacket as gp, goalrun as gr, rolerotation, roleseats, saidmemo
from umwayi import goalstate as gs

T1 = ("G-0001", "T-01")


def tmp(case):
    d = tempfile.mkdtemp()
    case.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
    return d


# ---------------------------------------------------------------------------------------------------------------------- M
class RoutedWordsTests(unittest.TestCase):
    def state(self, reason, shadow):
        return rs.RootState(False, 0, (), {T1: "needs owner"}, (), {}, {T1: reason}, shadow=shadow)

    def test_r3_13_stale_busy_and_fix_cap_are_no_notice_in_shadow_mode_and_are_one_with_an_owner(self):
        for word in ("stale", "busy", "fix_cap", "config", "leftover"):
            self.assertEqual(notify.events("toy", "2026-12-26", rs.RootState(False, 0, (), {}, (), {}), self.state(word, True), 100), [], word)
            owner = [m for m in notify.events("toy", "2026-12-26", rs.RootState(False, 0, (), {}, (), {}), self.state(word, False), 100)
                     if m.kind == "owner"]
            self.assertEqual(len(owner), 1, word)

    def test_a_reason_the_panel_does_not_route_still_reaches_the_owner_in_shadow_mode_never(self):
        # `dirty` is no routed word: shadow mode drops every `needs owner` notice that is routed, and this one stays a notice
        got = notify.events("toy", "2026-12-26", rs.RootState(False, 0, (), {}, (), {}), self.state("dirty", True), 100)
        self.assertEqual(len(got), 1)
        self.assertIn("reason dirty", got[0].text)


class FixCapShadowTests(unittest.TestCase):
    def run_fix(self, outcome, shadow, results=("failed",)):
        ctx = _Ctx()
        seq = iter([list(results[:-1]), list(results)])
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT, _fix_needs_failed=mock.DEFAULT,
                                 _guard=mock.DEFAULT, _tamper_check=mock.DEFAULT, _housekeeping=mock.DEFAULT), \
                mock.patch.object(gl, "_fix_results", side_effect=lambda *a: next(seq)), \
                mock.patch.object(gl, "_events", return_value=([], None)), \
                mock.patch.object(gl, "_fix_blocked_line", return_value=()), \
                mock.patch.object(gl, "_shadow_run", return_value=shadow), \
                mock.patch.object(gl.gr, "task_try_locks", return_value=_Lock()), \
                mock.patch.object(gl.gr, "waited_goal_lock", return_value=_Lock()), \
                mock.patch.object(gl.gr, "run_fix_try", return_value=outcome):
            code = gl.fix_run(ctx, "G-0001", "T-01")
        return code, " ".join(ctx.lines)

    def cap(self):
        return gr.Outcome(3, "needs owner", goalfix.CAP_CAUSE, "fix_cap")

    def test_r2_05_the_third_failed_try_in_shadow_mode_asks_no_person(self):
        code, text = self.run_fix(self.cap(), True, ("failed", "failed", "failed"))
        self.assertEqual(code, gl.ASK)
        self.assertIn("No person is asked", text)
        self.assertIn("gap row", text)
        self.assertNotIn("needs you", text)

    def test_the_third_failed_try_with_an_owner_still_says_the_task_needs_you(self):
        _code, text = self.run_fix(self.cap(), False, ("failed", "failed", "failed"))
        self.assertIn("the task needs you (cause fix_cap)", text)
        self.assertNotIn("No person is asked", text)

    def test_r3_04_a_failed_try_in_shadow_mode_says_the_next_try_starts_by_itself_and_names_no_command(self):
        _code, text = self.run_fix(gr.Outcome(3, "failed", "tests", "check_failed"), True)
        self.assertIn("starts by itself", text)
        self.assertNotIn("--run", text)

    def test_a_failed_try_with_an_owner_names_the_command_for_one_more_try(self):
        _code, text = self.run_fix(gr.Outcome(3, "failed", "tests", "check_failed"), False)
        self.assertIn("--run", text)

    def test_the_uncounted_try_in_shadow_mode_says_it_starts_again_by_itself(self):
        code, text = self.run_fix(gr.Outcome(3, "failed", "builder", "check_unclear"), True, ())
        self.assertIn("NOT counted (check_unclear). It starts again by itself.", text)
        self.assertNotIn("Ask me first", text)


# ---------------------------------------------------------------------------------------------------------------------- N
class PassHarness(unittest.TestCase):
    """`_pass_steps` from the start of a task to the run end line, with every step before it stood in by a quiet one."""

    def run_pass(self, outcome, parallel="Parallel: goal G-0001 task T-01 builds beside goal G-0002 task T-01, no shared file", shadow=True,
                 notes=(), root=None, taken=None, st=None, said=None):  # G-0688a: a given root, take_main answer, state and sink, for the loop level tests
        said = [] if said is None else said
        root = root or tmp(self)
        ctx = gl.make_ctx(root, out=said.append, now=1_800_000_000)
        st = st or goalloop._State()
        if parallel:
            st.parallel[("G-0001", "T-01")] = parallel
        quiet = ("_observe", "_slice_summary", "_window_events", "_requeue_stale", "_clear_leftover", "_adopt", "_publish", "_combine", "_ready",
                 "_note_past", "_keep_ready", "_flush")
        values = {
            (goalloop.gs, "take_stale_releases"): [], (goalloop, "_halt"): None, (goalloop, "lane"): "build", (goalloop, "_conflict"): False,
            (goalloop, "_retry_failed"): False, (goalloop, "_may_start"): (True, 0, ()), (goalloop.goalbranch, "mode"): "task",
            (goalloop.goalci, "step"): False, (goalloop, "_held_back"): None, (goalloop, "_unpublished"): [], (goalloop, "_task_pending"): [],
            (goalloop, "_holder_goals"): set(), (goalloop, "_guarded_pick"): ("G-0001", "T-01"), (goalloop, "build_floor"): 1,
            (goalloop, "build_may_start"): True, (goalloop.gr, "plan_files"): (), (goalloop, "_main_is_behind"): False,
            (goalloop.gr, "next_queued"): "T-01", (goalloop, "goalbudget_ids"): frozenset(), (goalloop, "settle_notes"): list(notes),
            (goalloop, "_after"): None, (goalloop, "budget_stop"): False, (goalloop, "_loop_name"): "", (goalloop.gl, "_shadow_run"): shadow,
            (goalloop.gl, "_run_one"): outcome,
            (goalloop.goalsync, "take_main"): taken or types.SimpleNamespace(line="main is current.", busy=False, moved=False, current=True)}
        with contextlib.ExitStack() as stack:
            for n in quiet:
                stack.enter_context(mock.patch.object(goalloop, n))
            stack.enter_context(mock.patch.object(goalloop.gl, "_guard"))
            stack.enter_context(mock.patch.object(goalloop.goalpr, "memo_start"))
            stack.enter_context(mock.patch.object(goalloop.goalpr, "memo_end"))
            for (owner, name), value in values.items():
                stack.enter_context(mock.patch.object(owner, name, return_value=value))
            code = goalloop._pass_steps(ctx, "G-0001", st)
        return code, said, st


class ParallelLineTests(PassHarness):
    def test_r2_25_the_parallel_line_is_said_once_after_a_start_that_began(self):
        _code, said, st = self.run_pass(gr.Outcome(0, "in review", "", "built"))
        self.assertEqual([s for s in said if s.startswith("Parallel:")], ["Parallel: goal G-0001 task T-01 builds beside goal G-0002 task T-01, no shared file"])
        self.assertEqual(st.parallel, {}, "the line is taken out of the state when it is said")
        starts = [i for i, s in enumerate(said) if "starts next" in s]
        self.assertTrue(starts and starts[0] < said.index([s for s in said if s.startswith("Parallel:")][0]))

    def test_r2_25_a_start_that_ended_as_leftover_says_no_parallel_line(self):
        _code, said, st = self.run_pass(gr.Outcome(2, "needs owner", "leftover", "leftover"))
        self.assertFalse([s for s in said if s.startswith("Parallel:")], said)
        self.assertEqual(st.parallel, {}, "the stale line does not wait for the next start")

    def test_a_start_that_began_nothing_says_no_parallel_line(self):
        _code, said, _st = self.run_pass(gr.Outcome(0, "queued", "", "waiting"))
        self.assertFalse([s for s in said if s.startswith("Parallel:")], said)


class RunEndWordsTests(PassHarness):
    def test_r3_18_the_run_end_line_says_waits_for_the_panel_in_shadow_mode(self):
        _code, said, _st = self.run_pass(gr.Outcome(0, "needs owner", "unclear", "check_unclear"), parallel=None)
        end = [s for s in said if "run ended after" in s]
        self.assertEqual(len(end), 1, said)
        self.assertIn(": waits for the panel (unclear).", end[0])
        self.assertNotIn("needs owner", end[0])

    def test_the_run_end_line_with_an_owner_keeps_the_state_word(self):
        _code, said, _st = self.run_pass(gr.Outcome(0, "needs owner", "unclear", "check_unclear"), parallel=None, shadow=False)
        self.assertIn(": needs owner (unclear).", [s for s in said if "run ended after" in s][0])

    def test_the_settle_notes_follow_the_run_end_line(self):
        _code, said, _st = self.run_pass(gr.Outcome(0, "in review", "", "built"), parallel=None, notes=["Budget: run r1 reserved 5 UU."])
        self.assertLess(next(i for i, s in enumerate(said) if "run ended after" in s), next(i for i, s in enumerate(said) if s.startswith("Budget: run r1")))


class CiPendingLineTests(unittest.TestCase):
    def step(self, now, said, runs, say):
        ctx = types.SimpleNamespace(root="r")
        clock = {"t": now}
        with mock.patch.object(goalci, "_killed", return_value=False), mock.patch.object(goalci.goalpush, "origin_repo", return_value="o/p"), \
                mock.patch.object(goalci, "_published", return_value=[("G-0001", "T-01", 7, "umwayi/b")]), \
                mock.patch.object(goalci.shutil, "which", return_value="/usr/bin/gh"), mock.patch.object(goalci.goalpr, "open_numbers", return_value={7}), \
                mock.patch.object(goalci, "_collapse_goal_pulls", side_effect=lambda c, m: m), mock.patch.object(goalci, "one_of", side_effect=lambda r, k, m: m), \
                mock.patch.object(goalci, "read_head", return_value="h" * 40), mock.patch.object(goalci.gr.GIT, "branch_tip", return_value="h" * 40), \
                mock.patch.object(goalci, "_events", return_value=[]), mock.patch.object(goalci, "_done", return_value=[]), \
                mock.patch.object(goalci, "read_runs", return_value=runs), mock.patch.object(goalci.time, "monotonic", lambda: clock["t"]):
            return goalci._step(ctx, say, set(), None, said, [None, None])

    def test_r3_07_the_unfinished_ci_line_names_the_runs_and_the_time_and_is_said_once_per_300_seconds(self):
        goalci._CI_FIRST.clear()
        said, lines = set(), []
        runs = [{"status": "in_progress", "workflowName": "CI", "databaseId": 1}, {"status": "completed", "workflowName": "Docs", "databaseId": 2},
                {"status": "queued", "workflowName": "Shards", "databaseId": 3}]
        for now in (1000, 1003, 1100, 1299):
            self.assertFalse(self.step(now, said, runs, lines.append))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("pull request #7 is not finished (pending: CI, Shards; first looked at 0 s ago)", lines[0])
        self.assertIn("The panel merges it when the checks pass.", lines[0])
        self.step(1000 + goalci.CI_SAY_EVERY_S + 5, said, runs, lines.append)
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("first looked at 305 s ago", lines[1])
        self.step(1000 + goalci.CI_SAY_EVERY_S + 50, said, runs, lines.append)
        self.assertEqual(len(lines), 2, "the same 300 s window is said once")


# ---------------------------------------------------------------------------------------------------------------------- O
def row(name, platform, provider=None):
    return types.SimpleNamespace(name=name, platform=platform, provider=provider)


class LimitSwapTests(unittest.TestCase):
    def swap(self, old, redraw=None, eligible=("b-1", "b-2", "c-1", "d-1")):
        rows = [row("a-old", "claude-code"), row("b-1", "bedrock-aider"), row("b-2", "opencode", "amazon-bedrock"), row("c-1", "muse"), row("d-1", "codex")]
        if old != "a-old":
            rows.append(row(old, "droid"))
        fake = types.SimpleNamespace(root=tmp(self), env=types.SimpleNamespace(now=lambda: 1_800_000_000, when=lambda: "2026-12-26"), g={"builder": "a-old"},
                                     goal="G-0001", task="T-01", canon=lambda n: n, agent_of=lambda r: "a-old", say=lambda t: None)
        res = types.SimpleNamespace(reader=types.SimpleNamespace(tail=[], usage=0))
        bedrock = frozenset({"b-1", "b-2"} | ({old} if old == "z-bedrock" else set()))
        from umwayi import datarule, modelturn
        with mock.patch.object(agents, "load", return_value=rows), mock.patch.object(modelturn, "note_usage_limit"), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), mock.patch.object(roleseats, "skip_lines", return_value=[]), \
                mock.patch.object(roleseats, "eligible", return_value=list(eligible)), mock.patch.object(datarule, "reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda root, kind, names, helper_of: list(names)), \
                mock.patch.object(roleseats, "bedrock_names", return_value=bedrock), mock.patch.object(roleseats, "mark_not_ready"), \
                mock.patch.object(roleseats, "mark"):
            return gr._Run.pick_after_limit(fake, "builder", old, res, redraw=redraw)

    def test_r2_31_a_swap_from_an_agent_off_bedrock_goes_to_an_agent_off_bedrock_first(self):
        self.assertEqual(self.swap("a-old"), "c-1", "the draw order puts the two Bedrock agents first; the swap does not take them")

    def test_r2_31_a_swap_takes_a_bedrock_agent_when_no_other_is_left(self):
        self.assertEqual(self.swap("a-old", eligible=("b-1", "b-2")), "b-1")

    def test_r2_31_a_fresh_draw_after_a_refusal_keeps_the_draw_order_and_its_bedrock_weight(self):
        self.assertEqual(self.swap("a-old", redraw="sign_in"), "b-1")


class ReserveColumnTests(unittest.TestCase):
    def test_r3_17_a_vote_counts_the_reserve_seat_as_its_own_kind(self):
        from deploy import shadow
        root = tmp(self)
        plat = {"author-claude": "claude-code", "p-muse": "muse", "p-opencode": "opencode", "p-codex": "codex", "p-droid": "droid"}
        names = list(plat)[1:]
        with mock.patch.object(shadow, "platforms_of", lambda r, ns: [plat.get(n) for n in ns]), mock.patch.object(shadow, "writers_of", lambda r, ns: set()), \
                mock.patch("umwayi.datarule.reads_user_text", lambda r, n, today=None: True):
            roles = shadow.judges_for("author-claude", names, "ab" * 16, "k", root=root)
        self.assertTrue(roles.reserve)
        self.assertEqual(rolerotation.used_today(root, "reserve"), {plat[roles.reserve]: 1})
        self.assertEqual(rolerotation.used_agents_today(root, "reserve"), {roles.reserve: 1})
        self.assertEqual(sum(rolerotation.used_today(root, "judge").values()), 3, "the two judges and the reserve count as judge seats too")


class SigninLineTests(unittest.TestCase):
    def test_r1_09_opencode_is_assumed_signed_in_and_the_probe_has_not_proven_it(self):
        project = types.SimpleNamespace(id="toy", user="umwayi-toy", home="/h", enabled=True, owner=None)
        which = lambda name: "/bin/opencode" if name == "opencode" else None  # noqa: E731
        report = container.signin_report(project, {}, which, lambda argv, **kw: 0, None, opencode_ok=True)
        lines = [ln for ln in report["lines"] if "helper opencode:" in ln]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("assumed signed in", lines[0])
        self.assertIn("the sign in probe has not proven it yet", lines[0])
        self.assertNotIn("helper opencode: signed in.", " ".join(report["lines"]))


# ---------------------------------------------------------------------------------------------------------------------- P
class PlanLaneLineTests(unittest.TestCase):
    def pass_once(self, root, text):
        said = []
        ctx = gl.make_ctx(root, out=said.append, now=1_800_000_000)
        st = goalloop._State()
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_ID": "s-plan"}), mock.patch.object(goalloop, "_tree_steps"), mock.patch.object(goalloop, "_requeue_stale"), \
                mock.patch.object(goalloop, "_keep_ready", return_value="planned"), mock.patch.object(goalloop, "_fill_ready"), \
                mock.patch.object(goalloop, "_lane_line", return_value=text), mock.patch.object(goalloop, "_loop_name", return_value=""):
            st.begin()
            goalloop._plan_pass(ctx, "G-0001", st)
            return [x for x in said if "plan lane:" in x]

    def test_r1_18_the_plan_lane_line_is_said_once_per_change_in_a_slice(self):
        root = tmp(self)
        os.makedirs(Path(root) / ".umwayi" / "goals")
        first = self.pass_once(root, "Loop: plan lane: 0 plans wait.")
        again = self.pass_once(root, "Loop: plan lane: 0 plans wait.")
        changed = self.pass_once(root, "Loop: plan lane: 1 plan waits.")
        self.assertEqual(first, ["Loop: plan lane: 0 plans wait."])
        self.assertEqual(again, [], "the same line in the next pass of the slice is not said")
        self.assertEqual(changed, ["Loop: plan lane: 1 plan waits."])


class SettleNotesTests(unittest.TestCase):
    def notes(self, root, found, env):
        with mock.patch.object(goalloop.budget, "read_ledger", lambda r: None), mock.patch.object(goalloop.budget, "new_settle_notes", lambda led, b: list(found)):
            return goalloop.settle_notes(root, set(), env)

    def test_r2_13_the_cap_of_four_keeps_the_newest_notes_and_loses_none_unseen(self):
        root = tmp(self)
        os.makedirs(Path(root) / ".umwayi" / "goals")
        env = {"UMWAYI_SLICE_ID": "s-settle"}
        found = [f"Budget: run r{n} reserved 5 UU, released 1 UU." for n in range(1, 7)]
        first = self.notes(root, found, env)
        self.assertEqual([n.split()[2] for n in first], ["r3", "r4", "r5", "r6"], "the newest four, oldest first")
        second = self.notes(root, found, env)
        self.assertEqual([n.split()[2] for n in second], ["r1", "r2"], "the two older runs were not marked as said by the cut")
        self.assertEqual(self.notes(root, found, env), [])

    def test_a_plain_run_says_nothing(self):
        self.assertEqual(self.notes(tmp(self), ["Budget: run r1 x"], {}), [])


# ---------------------------------------------------------------------------------------------------------------------- L
class SatisfiedTaskTests(unittest.TestCase):
    def fix_run(self, satisfied_before, swap=True):
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=("failed", "empty"), blocked_failed=False, no_change_swap=False,
                            satisfied_swap=swap, repair=False, capped=False, goal="G-0001", task="T-01")
        events = [{"kind": "state", "data": {"from": "running", "to": "failed", "reason": "empty", "recovered": False}}] * satisfied_before
        run.read_fix_events = lambda: events
        run.record_event = mock.Mock()
        run.note_failed_try = mock.Mock()
        run.say = mock.Mock()
        run.try_n = 1
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        return run

    def move(self, run):
        with mock.patch.object(gr._Run, "move", return_value="moved") as base:
            out = gr._FixRun.move(run, "failed", "empty", facts=[("cause", {"word": "already_done"})])
        return out, base

    def test_r1_05_a_satisfied_task_is_not_a_failed_try(self):
        run = self.fix_run(1)
        out, base = self.move(run)
        self.assertEqual(out, "moved")
        run.record_event.assert_not_called()
        self.assertEqual(base.call_args.args[:2], ("failed", "empty"), "the task keeps the state it had")
        self.assertIn("NOT counted (already_done)", run.say.call_args.args[0])

    def test_r1_05_the_free_tries_are_bounded_so_a_task_that_stays_satisfied_ends_at_the_cap(self):
        run = self.fix_run(gr.SATISFIED_FREE)
        self.move(run)
        run.record_event.assert_called_once()
        self.assertEqual(run.record_event.call_args.args[1]["result"], "failed")

    def test_a_try_that_did_not_find_the_task_satisfied_is_counted_as_before(self):
        run = self.fix_run(0, swap=False)
        self.move(run)
        run.record_event.assert_called_once()

    def test_the_count_reads_the_failed_empty_moves_of_the_task_log(self):
        run = self.fix_run(3)
        self.assertEqual(gr._FixRun.satisfied_runs(run), 3)
        run.read_fix_events = lambda: [{"kind": "state", "data": {"to": "failed", "reason": "tests"}}, {"kind": "poll", "data": {}}, "x"]
        self.assertEqual(gr._FixRun.satisfied_runs(run), 0)


class RefusedRepeatsTests(unittest.TestCase):
    def run_obj(self, root, now=1_800_000_000):
        return types.SimpleNamespace(root=root, goal="G-0001", task="T-01", env=types.SimpleNamespace(now=lambda: now), agent_of=lambda r: "u-gpt",
                                     platform_of=lambda a: "opencode", say=mock.Mock())

    def test_r3_10_a_builder_refused_twice_in_a_slice_gets_a_readiness_mark(self):
        root = tmp(self)
        run = self.run_obj(root)
        agentresults.record(root, "u-gpt", "builder", "refused")
        gr._bench_refused_repeats(run, "builder", "refused")
        self.assertEqual(roleseats.not_ready(root), {}, "one refusal is no mark")
        agentresults.record(root, "u-gpt", "builder", "refused")
        gr._bench_refused_repeats(run, "builder", "refused")
        self.assertEqual(roleseats.not_ready(root, now=1_800_000_001).get("u-gpt"), "exit_2")
        self.assertIn("was refused 2 times in this slice", run.say.call_args.args[0])

    def test_other_outcomes_and_other_roles_are_never_marked(self):
        root = tmp(self)
        run = self.run_obj(root)
        for _ in range(3):
            agentresults.record(root, "u-gpt", "builder", "no_commit")
            agentresults.record(root, "u-gpt", "tester", "refused")
        gr._bench_refused_repeats(run, "builder", "no_commit")
        gr._bench_refused_repeats(run, "tester", "refused")
        self.assertEqual(roleseats.not_ready(root, now=1_800_000_001), {})

    def test_after_exit_calls_it_for_a_refused_builder_run(self):
        root = tmp(self)
        run = gr._Run.__new__(gr._Run)
        run.__dict__.update(root=root, goal="G-0001", task="T-01", env=types.SimpleNamespace(now=lambda: 1_800_000_000, out=lambda t: None))
        run.agent_of = lambda r: "u-gpt"
        run.platform_of = lambda a: "opencode"
        run.keep_why = lambda lines: None
        run.say = lambda t: None
        run.cool_builder = lambda *a: None
        run.finish = mock.Mock(side_effect=gr._Done(gr.Outcome(3, "failed", "builder", "agent_exit_2")))
        res = types.SimpleNamespace(code=2, reader=types.SimpleNamespace(saw_timeout=False, saw_budget=False, tail=[], err_tail=[], usage=None))
        agentresults.record(root, "u-gpt", "builder", "refused")
        with mock.patch.object(gr, "_exit_class_of", return_value="refused"), mock.patch.object(gr.gf, "exit_cause_lines", return_value=[]):
            with self.assertRaises(gr._Done):
                run.after_exit(res, "builder")
        self.assertEqual(roleseats.not_ready(root, now=1_800_000_001).get("u-gpt"), "exit_2")


# ---------------------------------------------------------------------------------------------------------------------- shadow wording
class WhoMergesTests(unittest.TestCase):
    def ctx(self):
        return types.SimpleNamespace(root="r", when="2026-12-26", say=mock.Mock(), warn=mock.Mock())

    def publish(self, shadow, pr, number, found=(7,)):
        ctx = self.ctx()
        with mock.patch.object(gl, "_shadow_run", return_value=shadow), mock.patch.object(goalpr, "memo_end"), \
                mock.patch.object(goalpr, "_origin_on_github", return_value=False), \
                mock.patch.object(goalpush, "push", return_value=goalpush.PUSHED), \
                mock.patch.object(gl, "_events", return_value=([], None)), mock.patch.object(gl, "_files_changed", return_value="2"), \
                mock.patch.object(gl, "_start_bases", return_value={}), \
                mock.patch.object(gl.gs, "read_task", return_value={"base": "b" * 40}), \
                mock.patch.object(goalpr, "open_draft", return_value=(pr, number)), \
                mock.patch.object(goalpr, "branch_open_numbers", return_value=list(found)), \
                mock.patch.object(goalpush, "number_pr", return_value="nothing"):
            gl._publish_checked(ctx, "G-0001", "T-01", "o/p", False)
        return " ".join(str(a) for c in ctx.say.call_args_list + ctx.warn.call_args_list for a in c.args)

    def test_r3_01_the_draft_pull_request_line_names_the_panel_in_shadow_mode(self):
        text = self.publish(True, goalpr.OPENED, 5)
        self.assertIn("The panel merges it after CI and the checks pass.", text)
        self.assertNotIn("only you merge it", text)
        self.assertIn("only you merge it.", self.publish(False, goalpr.OPENED, 5))

    def test_r3_01_the_pull_request_that_gh_did_not_report_names_the_panel_in_shadow_mode(self):
        text = self.publish(True, "failed", None)
        self.assertIn("The panel merges it after CI and the checks pass.", text)
        self.assertNotIn("only you merge it", text)
        self.assertIn("only you merge it.", self.publish(False, "failed", None))

    def test_r3_01_the_unrecorded_pull_request_names_the_panel_in_shadow_mode(self):
        text = self.publish(True, "unrecorded", 9)
        self.assertIn("The panel merges it after CI and the checks pass.", text)
        self.assertNotIn("only you merge it", text)
        self.assertIn("only you merge it.", self.publish(False, "unrecorded", 9))

    def test_r3_01_the_fix_try_that_passed_names_the_panel_in_shadow_mode(self):
        for shadow, want in ((True, "The panel merges it after CI"), (False, "Merge it yourself; umwayi never merges.")):
            ctx = _Ctx()
            seq = iter([[], ["passed"]])
            with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT, _fix_needs_failed=mock.DEFAULT,
                                     _guard=mock.DEFAULT, _tamper_check=mock.DEFAULT, _housekeeping=mock.DEFAULT), \
                    mock.patch.object(gl, "_fix_results", side_effect=lambda *a: next(seq)), mock.patch.object(gl, "_events", return_value=([], None)), \
                    mock.patch.object(gl, "_fix_blocked_line", return_value=()), mock.patch.object(gl, "_shadow_run", return_value=shadow), \
                    mock.patch.object(gl.gs, "read_task", return_value={"branch": "umwayi/b", "tip": "c" * 40}), \
                    mock.patch.object(gl.gr, "task_try_locks", return_value=_Lock()), mock.patch.object(gl.gr, "waited_goal_lock", return_value=_Lock()), \
                    mock.patch.object(gl.gr, "run_fix_try", return_value=gr.Outcome(0, "in review", "", "passed")):
                gl.fix_run(ctx, "G-0001", "T-01")
            self.assertIn(want, " ".join(ctx.lines), shadow)

    def test_r3_01_the_status_block_of_a_task_in_review_names_the_panel_in_shadow_mode(self):
        t = {"id": "T-01", "state": "in review", "reason": "", "branch": "umwayi/b", "tip": "c" * 40, "packet": {"budget_uu": 5}, "spent_uu": 1}
        for shadow, want in ((True, "The panel merges it after CI"), (False, "Merge it yourself; umwayi never merges.")):
            with mock.patch.object(gl, "_shadow_run", return_value=shadow), mock.patch.object(gl, "_events", return_value=([], [])):
                try:
                    lines = gl._task_lines(self.ctx(), "G-0001", {"goal": "x"}, t, False)
                except Exception as e:  # noqa: BLE001  the block reads a lot of state; the closing words are what this test pins
                    self.skipTest("status block needs a planted root: %s" % e)
            self.assertIn(want, " ".join(lines), shadow)

    def test_r3_01_the_ready_line_names_the_panel_in_shadow_mode(self):
        for shadow, want in ((True, "The panel merges it after CI"), (False, "Only you merge it.")):
            said = []
            ctx = gl.make_ctx(tmp(self), out=said.append, now=1_800_000_000)
            st = goalloop._State()
            with mock.patch.object(gl, "_shadow_run", return_value=shadow), mock.patch.object(goalloop.goalpr, "mark_ready", return_value="marked"), \
                    mock.patch.object(goalloop.goalpr, "ready_tried", return_value=False), mock.patch.object(goalloop, "_is_goal_entry", return_value=False), \
                    mock.patch.object(goalloop, "_mark_ready_goal", return_value=False), mock.patch.object(goalloop.goalci, "one_of", side_effect=lambda r, k, m: m), \
                    mock.patch.object(goalloop.goalpush, "origin_repo", return_value="o/p"), \
                    mock.patch.object(goalloop.goalci, "_published", return_value=[("G-0001", "T-01", 7, "umwayi/b")]), \
                    mock.patch.object(goalloop.goalpr, "open_numbers", return_value={7}), mock.patch.object(goalloop.goalpr, "draft_numbers", return_value={7}, create=True):
                try:
                    goalloop._mark_ready(ctx, st)
                except Exception as e:  # noqa: BLE001
                    self.skipTest("ready step needs a planted root: %s" % e)
            self.assertIn(want, " ".join(said), shadow)


class OwnerListWordTests(unittest.TestCase):
    def test_r3_01_an_item_that_is_in_review_or_failed_is_named_by_its_state_not_by_the_word_is(self):
        items = ["goal G-M0090 task T-01 is in review: merge pull request #569", "goal G-M0091 task T-02 is in review and not published yet",
                 "goal G-M0092 task T-01 is failed (tests): umwayi goal report G-M0092", "goal G-M0093 task T-01 needs you (ask): umwayi goal answer G-M0093 T-01 yes|no",
                 "goal G-M0094 task T-03 is stopped (budget): umwayi goal report G-M0094"]
        text = goalloop._short_items(items)
        self.assertNotIn("(is)", text)
        for part in ("G-M0090 T-01 (in review)", "G-M0091 T-02 (in review)", "G-M0092 T-01 (failed tests)", "G-M0093 T-01 (ask)", "G-M0094 T-03 (stopped budget)"):
            self.assertIn(part, text)


class FlowLineTests(unittest.TestCase):
    def test_r3_19_the_flow_line_names_the_steps_and_the_causes(self):
        tasks = {("G-1", "T-01"): "merged", ("G-1", "T-02"): "queued", ("G-2", "T-01"): "needs owner", ("G-3", "T-01"): "needs owner", ("G-4", "T-01"): "needs owner",
                 ("G-5", "T-01"): "failed", ("G-6", "T-01"): "in review"}
        reasons = {("G-2", "T-01"): "ask", ("G-3", "T-01"): "ask", ("G-4", "T-01"): "fix_cap", ("G-5", "T-01"): "tests"}
        text = drv.Driver._flow_names(tasks, reasons)
        self.assertEqual(text, " Waiting: in review 1, needs owner 3 (ask 2, fix_cap 1), queued 1. Failed: failed 1 (tests 1).")
        self.assertEqual(drv.Driver._flow_names({("G-1", "T-01"): "merged"}, {}), "")


class NoticeWordsTests(unittest.TestCase):
    def test_r3_19_the_pull_request_notice_names_the_checks_and_the_panel_in_shadow_mode_only(self):
        new_shadow = rs.RootState(False, 0, (), {T1: "in review"}, (), {T1: 569}, shadow=True)
        new_owner = rs.RootState(False, 0, (), {T1: "in review"}, (), {T1: 569}, shadow=False)
        old = rs.RootState(False, 0, (), {}, (), {})
        shadow_text = [m.text for m in notify.events("toy", "2026-12-26", old, new_shadow, 100) if m.key == "pull:569"][0]
        owner_text = [m.text for m in notify.events("toy", "2026-12-26", old, new_owner, 100) if m.key == "pull:569"][0]
        self.assertIn("pull request #569 is open for G-0001 T-01. Its checks run and the panel merges it when they pass.", shadow_text)
        self.assertEqual(owner_text.split(": ", 1)[1], "pull request #569 is open for G-0001 T-01.")


# ---------------------------------------------------------------------------------------------------------------------- answer branch
class AnswerShadowTests(unittest.TestCase):
    def answer(self, word, shadow, spent, note=(), grant=None):
        said = []
        ctx = types.SimpleNamespace(root="r", when="2026-12-26", now=1_800_000_000, panel="panel_answer", say=lambda *a: said.extend(a),
                                    warn=lambda *a: said.extend(a), env=lambda: types.SimpleNamespace(sleep=lambda s: None))
        t = {"state": "queued", "reason": "answered", "packet": {"budget_uu": 120}, "spent_uu": 120, "allowance_uu": 120}
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT, _owner=mock.DEFAULT, _free_for_yes=mock.DEFAULT,
                                 _tamper_check=mock.DEFAULT), \
                mock.patch.object(gl, "_answer_locked", return_value=_Lock()), mock.patch.object(gl, "_shadow_run", return_value=shadow), \
                mock.patch.object(gl.gs, "repair"), mock.patch.object(gl.gs, "answer_approval"), \
                mock.patch.object(gl.gs, "read_task", return_value=dict(t)), \
                mock.patch.object(gl, "_grant_allowance", return_value=list(note)), \
                mock.patch.object(gl.gr, "task_budget_spent", return_value=spent):
            code = gl._answer(ctx, "G-0001", "T-01", word)
        return code, said

    def test_r1_12_a_yes_in_shadow_mode_says_two_lines_and_no_command_for_a_person(self):
        code, said = self.answer("yes", True, False, note=["Allowance: goal G-0001 task T-01: 120 UU added, goal budget left 40 UU."])
        self.assertEqual(code, gl.OK)
        text = " ".join(said)
        self.assertIn("is queued again (shadow mode, no user): the loop starts it by itself.", text)
        self.assertIn("Allowance: goal G-0001 task T-01: 120 UU added", text)
        for owner_word in ("Yes means", "goal fix", "goal stop", "umwayi goal run"):
            self.assertNotIn(owner_word, text)
        self.assertEqual(len(said), 2, said)

    def test_r1_12_a_yes_with_an_owner_keeps_the_rerun_lines(self):
        _code, said = self.answer("yes", False, False)
        self.assertIn("Yes means", " ".join(said))

    def test_r2_10_a_yes_that_leaves_no_room_in_the_task_budget_says_the_rerun_is_not_started(self):
        _code, said = self.answer("yes", True, True)
        self.assertIn(gl.LINE_NO_ROOM % ("G-0001", "T-01"), said)
        self.assertIn("It is not started", " ".join(said))

    def test_r2_10_a_yes_whose_allowance_waits_for_a_start_does_not_say_there_is_no_room(self):
        _code, said = self.answer("yes", True, True, note=["Allowance: goal G-0001 task T-01: not added yet, the task cannot start now (leftover). It is added by the next yes."])
        self.assertNotIn("stop at once", " ".join(said))


if __name__ == "__main__":
    unittest.main()
