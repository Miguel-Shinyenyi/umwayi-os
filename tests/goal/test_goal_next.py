"""G-0053 T-02: `umwayi goal next` plans a goal from the oldest open task row of queue.md and leaves the plan waiting.

The command is called as a function with the fake agent of tests/goal/fake_agent.py as a real child process, as the other
goal command tests do. Standard library only, no network, no real AI helper.
"""

import io
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import cli
from umwayi import goal as gl
from umwayi import goalstate as gs
from umwayi import guidance, kill, roundloop, taskqueue


def row(qid, kind="task", title="Add a thing", status="open", rec=""):
    return f"| {qid} | {kind} | {title} | {status} | {rec} | | |\n" if status == "open" else (
        f"| {qid} | {kind} | {title} | {status} | | done | 2026-12-01 |\n")


def next_args(guide="claude-guide", n=20, model="", effort=""):
    return cs.ns(goal_command="next", guide=guide, plan_budget_uu=n, guide_model=model, guide_effort=effort)


class NextCase(cs.CmdCase):
    def queue(self, *rows):
        (self.root / "queue.md").write_text(taskqueue.TEMPLATE + "".join(rows), encoding="utf-8")

    def call_next(self, *args, scripts=(), **kw):
        return gl.dispatch(self.ctx(scripts), next_args(*args, **kw))

    def plan_scripts(self):
        return [{"steps": [cs.plan_line(1)], "spend": 5}]


class GoalNextTests(NextCase):
    def test_two_open_rows_plan_from_the_lowest_q_id(self):
        self.queue(row("Q-0007", title="Later work item"), row("Q-0003", title="Oldest work item"),
                   row("Q-0005", title="Middle work item"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        text = gs.read_goal(self.root, goal)["text"]
        self.assertIn("Q-0003", text)
        self.assertIn("Oldest work item", text)
        self.assertNotIn("Q-0005", text)
        self.assertNotIn("Q-0007", text)

    def test_answered_closed_and_decision_rows_are_not_picked(self):
        self.queue(row("Q-0001", status="answered"), row("Q-0002", status="closed"),
                   row("Q-0003", kind="decision", title="A decision"), row("Q-0004", title="The open task"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertIn("Q-0004", gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"])

    def test_the_goal_waits_for_approval_and_no_task_is_approved_or_started(self):
        self.queue(row("Q-0001"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        g = gs.read_goal(self.root, goal)
        self.assertIsNotNone(g["plan"])
        self.assertIsNone(g["plan"]["answer"])
        self.assertFalse(g["approved"])
        self.assertFalse(g["stopped"])
        self.assertEqual(gs.list_tasks(self.root, goal), [])  # no task file: none approved, none queued, none started
        self.assertEqual(self.children.started(), 1)  # only the guide's planning run
        self.assertIn(f"Goal {goal} has a plan that waits for the panel, which decides first.", "\n".join(self.out))  # G-0635: the panel is on in this test, so the plan waits for the panel, which decides first (the old text is the panel-off wording)

    def test_the_task_row_stays_open(self):
        """Only the decision row that every waiting plan adds is new; the task row is neither answered nor closed."""
        self.queue(row("Q-0001"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        rows = {r.id: r for r in taskqueue.list_rows(self.root)}
        self.assertEqual((rows["Q-0001"].kind, rows["Q-0001"].status), ("task", "open"))

    def test_no_open_task_row_makes_no_goal_and_exits_2(self):
        self.queue(row("Q-0001", status="answered"), row("Q-0002", kind="decision"))
        self.assertEqual(self.call_next(), 2)
        self.assertEqual(gs.list_goals(self.root), [])
        self.assertEqual(self.children.started(), 0)

    def test_a_missing_queue_file_makes_no_goal_and_exits_2(self):
        self.assertFalse((self.root / "queue.md").exists())
        self.assertEqual(self.call_next(), 2)
        self.assertEqual(gs.list_goals(self.root), [])
        self.assertEqual(self.children.started(), 0)


class GoalNextChecksTests(NextCase):
    """The same guard, rules and plan budget checks as `goal start`, before any plan run."""

    def setUp(self):
        super().setUp()
        self.queue(row("Q-0001"))

    def nothing_started(self):
        self.assertEqual(gs.list_goals(self.root), [])
        self.assertEqual(self.children.started(), 0)

    def test_the_guard_runs_first_and_stops_the_command(self):
        with mock.patch.object(guidance, "guard", side_effect=guidance.AskFirst("guidance.yaml is missing")) as g:
            with mock.patch.object(gs, "lock", side_effect=AssertionError("the lock came before the guard")):
                self.assertEqual(self.call_next(scripts=self.plan_scripts()), 3)
        self.assertEqual(g.call_count, 1)
        self.nothing_started()

    def test_the_guard_comes_before_the_queue_is_read(self):
        (self.root / "queue.md").unlink()
        with mock.patch.object(guidance, "guard", side_effect=guidance.AskFirst("missing")):
            self.assertEqual(self.call_next(), 3)  # not 2: the guard answered first

    def test_a_missing_or_bad_guidance_file(self):
        (self.root / "guidance.yaml").unlink()
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 3)
        (self.root / "guidance.yaml").write_text("not: [valid\n", encoding="utf-8")
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 64)
        self.nothing_started()

    def test_the_kill_switch_is_exit_3(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 3)
        self.nothing_started()

    def test_no_rule_for_goal_start_is_exit_3(self):
        (self.root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 3)
        self.assertEqual(self.children.started(), 0)

    def test_the_plan_budget_is_checked_as_start_checks_it(self):
        self.assertEqual(self.call_next(n=101), 2)
        self.assertEqual(self.call_next(n=0), 2)
        self.nothing_started()

    def test_a_guide_that_is_not_an_agent_is_64(self):
        self.assertEqual(self.call_next("nobody"), 64)
        self.nothing_started()

    def test_bad_model_or_effort_is_64(self):
        self.assertEqual(self.call_next(model="a b"), 64)
        self.assertEqual(self.call_next(effort="extreme"), 64)
        self.nothing_started()

    def test_a_held_goal_lock_is_exit_3(self):
        with gs.lock(self.root):
            self.assertEqual(self.call_next(scripts=self.plan_scripts()), 3)
        self.nothing_started()

    def test_a_refused_plan_is_exit_2_as_for_start(self):
        code = self.call_next(scripts=[{"steps": [{"print": "no plan"}]}])
        self.assertEqual(code, 2)
        self.assertEqual(gs.read_goal(self.root, gs.list_goals(self.root)[-1])["refused"], "unclear")


class NoDuplicateWorkTests(NextCase):
    """The owner, 2026-12-12: a task that is already done is recognised, and no row is planned over and over."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(roundloop, "ROUND_WAIT_S", 0)  # G-0652: these rounds follow each other in one second
        p.start()
        self.addCleanup(p.stop)

    def covered(self):
        return [{"steps": [{"result": "UMWAYI-PLAN", "body": {"covered": True}}], "spend": 5}]

    def rows(self):
        return {r.id: r for r in taskqueue.list_rows(self.root)}

    def test_a_guide_that_finds_the_work_already_done_plans_nothing_and_the_row_is_closed_at_the_next_call(self):
        self.queue(row("Q-0001", title="Work that is done"), row("Q-0002", title="Work that is not done"))
        self.assertEqual(self.call_next(scripts=self.covered()), 2)
        first = gs.list_goals(self.root)[-1]
        g = gs.read_goal(self.root, first)
        self.assertEqual((g["refused"], g["plan"]), ("covered", None))
        self.assertEqual(gs.list_tasks(self.root, first), [])  # nothing to build
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertEqual(self.rows()["Q-0001"].status, "closed")
        self.assertIn(f"Queue row Q-0001 is closed: goal {first} found it already done.", "\n".join(self.out))
        self.assertIn("Q-0002", gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"])

    def test_anything_but_exactly_covered_true_is_no_covered_answer(self):
        self.queue(row("Q-0001"))
        for body in ({"covered": False}, {"covered": "yes"}, {"covered": True, "tasks": []}):
            self.assertEqual(self.call_next(scripts=[{"steps": [{"result": "UMWAYI-PLAN", "body": body}], "spend": 5}]), 2)
            self.assertNotEqual(gs.read_goal(self.root, gs.list_goals(self.root)[-1])["refused"], "covered")
            self.assertEqual(self.rows()["Q-0001"].status, "open")

    def test_a_row_whose_plan_waits_is_in_work_and_the_next_row_is_planned(self):
        self.queue(row("Q-0001", title="First work item"), row("Q-0002", title="Second work item"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        texts = [gs.read_goal(self.root, g)["text"] for g in gs.list_goals(self.root)]
        self.assertEqual([("Q-0001" in t, "Q-0002" in t) for t in texts], [(True, False), (False, True)])
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 2)  # both rows are in work: nothing is made
        self.assertEqual(len(gs.list_goals(self.root)), 2)

    def test_a_row_with_no_plan_goes_round_five_times_then_is_discarded(self):
        """Seen 2026-12-12: G-0141 and G-0142 were both planned from Q-0067 and both refused. G-0503: the row goes round again, then is closed."""
        self.queue(row("Q-0001", title="A row no plan fits"), row("Q-0002", title="The next work item"))
        for n in range(roundloop.ROUNDS):
            self.assertEqual(self.call_next(scripts=[{"steps": [{"print": "no plan"}]}]), 2)
            self.assertIn(f"Goal creation: row Q-0001 round {n + 1} of {roundloop.ROUNDS}", "\n".join(self.out))
            self.assertEqual(self.rows()["Q-0001"].status, "open")
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertIn("Q-0002", gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"])
        self.assertEqual(self.rows()["Q-0001"].status, "closed")
        self.assertIn(f"Goal creation: row Q-0001 discarded after {roundloop.ROUNDS} rounds (reason plan_refused)", "\n".join(self.out))

    def test_a_row_whose_plan_was_stopped_before_approval_is_planned_again_with_the_reason(self):
        """Seen 2026-12-12 and in e2e13 (G-M0017 to G-M0048): a stopped plan left the row waiting for ever. G-0503: it is planned again."""
        self.queue(row("Q-0001", title="A row whose plan the judges refuse"), row("Q-0002", title="The next work item"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        first = gs.list_goals(self.root)[-1]
        gs.stop_goal(self.root, first, "owner", when=self.when, now=self.clock())
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        second = gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"]
        self.assertIn("Q-0001", second)
        self.assertIn("plan 1 of this row was stopped before it was approved. Round 2 of 6", second)
        self.assertIn("Goal creation: row Q-0001 round 2 of 6", "\n".join(self.out))
        self.assertEqual(self.rows()["Q-0001"].status, "open")

    def test_a_gap_row_that_asks_the_owner_to_decide_is_passed_over_and_stays_open(self):
        """Seen 2026-12-12 in a real slice: 31 of 72 open rows were of this kind and the oldest, the loop planned a fix
        from one twice, and both judges refused each plan as not the goal."""
        # G-0681a (on purpose): worktree_cap is now an automatic cause (the sweep and the panel handle it, `needsyou.TABLE`), so it is no
        # longer a never-panel cause. These rows name a cause that still stays with the owner: worktree_not_clean.
        self.queue(row("Q-0001", title=taskqueue.gap_title("G-0063", "T-01", "known_limit"), rec="Cause: worktree_not_clean."),
                   row("Q-0002", title=taskqueue.gap_title("G-0064", "T-02", "fix_cap"), rec="Cause: worktree_not_clean."),
                   row("Q-0003", title=taskqueue.gap_title("G-0065", "T-01", "failed"), rec="Cause: worktree_not_clean."),
                   row("Q-0004", title="Real work to build"))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertIn("Q-0004", gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"])
        self.assertEqual(len(gs.list_goals(self.root)), 1)
        self.assertEqual({r.id: r.status for r in taskqueue.list_rows(self.root) if r.kind == "task"},
                         {"Q-0001": "open", "Q-0002": "open", "Q-0003": "open", "Q-0004": "open"})
        self.assertIn("3 older queue row(s) ask you to decide about a gap and were passed over", "\n".join(self.out))

    def test_a_lost_task_row_is_still_planned_and_only_decision_rows_left_make_no_goal(self):
        self.queue(row("Q-0001", title=taskqueue.gap_title("G-0063", "T-01", "known_limit"), rec="Cause: worktree_not_clean."),  # G-0681a: worktree_cap is automatic now
                   row("Q-0002", title=taskqueue.gap_title("G-0070", "T-01", "lost")))
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        self.assertIn("Q-0002", gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"])
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 2)  # Q-0002 is in work, Q-0001 asks the owner
        self.assertEqual(len(gs.list_goals(self.root)), 1)
        self.assertIn("1 open queue row(s) ask you to decide about a gap", "\n".join(self.out))

    def test_only_the_exact_gap_titles_count(self):
        self.assertEqual(taskqueue.gap_of("Goal G-0063 task T-01 ended with a known limit"), "known_limit")
        self.assertTrue(taskqueue.asks_the_owner("Goal G-0063 task T-01 hit fix_cap, three fix tries failed"))
        self.assertFalse(taskqueue.asks_the_owner(taskqueue.gap_title("G-0063", "T-01", "lost")))
        for title in ("A task that ended with a known limit", "Goal G-0063 task T-01 ended with a known limit and more", "", None):
            self.assertFalse(taskqueue.asks_the_owner(title), title)

    def test_the_guide_is_given_what_the_row_says_and_not_only_its_title(self):
        (self.root / "queue.md").write_text(
            taskqueue.TEMPLATE + "| Q-0001 | task | Add a thing | open | Do it in umwayi/thing.py and test it. | | |\n", encoding="utf-8")
        self.assertEqual(self.call_next(scripts=self.plan_scripts()), 0, self.err)
        text = gs.read_goal(self.root, gs.list_goals(self.root)[-1])["text"]
        self.assertTrue(text.startswith("Plan the queue task Q-0001: Add a thing. What the row says: Do it in umwayi/thing.py"))

    def test_the_planning_prompt_asks_for_the_covered_answer_and_names_the_context_limit(self):
        from umwayi import goalrun as gr
        import inspect
        source = inspect.getsource(gr)
        self.assertIn('{"covered": true}', source)
        self.assertIn("never on a guess", source)
        self.assertIn("KB in all", source)


class GoalNextParserTests(NextCase):
    def test_the_parser_reads_goal_next(self):
        args = cli.build_parser().parse_args(["goal", "next", "--guide", "g", "--plan-budget-uu", "20",
                                              "--guide-model", "m", "--guide-effort", "high"])
        self.assertEqual((args.command, args.goal_command), ("goal", "next"))
        self.assertEqual((args.guide, args.plan_budget_uu, args.guide_model, args.guide_effort), ("g", 20, "m", "high"))
        self.assertIn("next", cli.GOAL_COMMANDS)

    def test_the_command_line_reaches_goal_dispatch(self):
        seen = []
        with mock.patch.object(gl, "dispatch", lambda ctx, args: seen.append(args) or 0):
            code = cli.main(["--root", str(self.root), "goal", "next", "--guide", "claude-guide",
                             "--plan-budget-uu", "20"], out=io.StringIO())
        self.assertEqual(code, 0)
        self.assertEqual(len(seen), 1)
        self.assertEqual((seen[0].goal_command, seen[0].guide, seen[0].plan_budget_uu), ("next", "claude-guide", 20))

    def test_next_needs_a_guide_and_a_plan_budget(self):
        for argv in (["goal", "next"], ["goal", "next", "--guide", "g"], ["goal", "next", "--plan-budget-uu", "20"],
                     ["goal", "next", "--guide", "g", "--plan-budget-uu", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(cli.main(["--root", str(self.root), *argv], out=io.StringIO()), 64)

    def test_the_real_command_with_no_open_row_is_exit_2(self):
        self.queue(row("Q-0001", status="closed"))
        r = self.umwayi("next", "--guide", "claude-guide", "--plan-budget-uu", "20")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(gs.list_goals(self.root), [])
