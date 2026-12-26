"""G-0694f: the owner's flow end to end on a planted project that is not umwayi (the e2e35 run never reached it).

The owner flow: a person and the panel agree a main goal from research; the panel breaks it into modules, core first; the modules
become goals; each goal becomes ONE pull request whose tasks build in parallel and merge in order; goals that share no file build
side by side; a fix try deals with a slipped error. e2e35 stopped at "Main goal: the goal tree still has open leaves." and every
goal had one task, so a combined pull request never came up.

Here the project is a package of three modules (`pkg/a.py`, `pkg/b.py` imports a, `pkg/c.py`). Real git, real state files, real
supervisor and loop pick; the helpers are made up (tests/goal/fake_agent.py steps and `FakePanel`). No network, no real helper.
The steps, each asserted with the real function:

  1. the stand-in main goal flow agrees a main goal (deploy/maingoal.py `standin_talk`)
  2. the module list is written core first (deploy/modulechat.py `assemble`, `maingoal.module_order`)
  3. the grow pass makes the tree; `grow_due` then says "the goal tree still has open leaves" (the e2e35 line)
  4. research is stored; the vetted leaves are drawn into queue rows and become goals (`treedraw.run`, `goal next`)
  5. goal 1 has a plan of three tasks; the real approval makes it a combined goal (`pr_mode goal`)
  6. its tasks build in parallel (two lanes overlap), the third waits for the first and builds on its tip
  7. the tasks merge in plan order into ONE goal branch (`goalgate.combine`)
  8. goal 2 shares no file with goal 1 and starts beside it
  9. a slipped error (a failed check of one task after the combine) becomes a fix try
 10. the next module waits while a goal is open (`advance_module`)
"""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import maingoal, modulechat
from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.planted import commit_all
from tests.test_g0577_parallel_proof import ProofCase, gate_run, rendezvous
from tests.test_g0672q_flow import DRAFT as _UNUSED_DRAFT, panel_run  # noqa: F401
from tests.test_muse_try_07_grow import FakePanel
from umwayi import treesync
from umwayi import goalback, goalcombine, goalgate, goalgrow, goalloop, goaltree, research, taskqueue, treedraw
from umwayi import goal as gl
from umwayi import goalrun as gr
from umwayi import goalstate as gs

WHEN = "2026-12-25"
GUIDE_NAMES = ["panel-a", "panel-b", "panel-c"]

PROJECT = {
    "pkg/__init__.py": "",
    "pkg/a.py": "def base():\n    return 1\n",
    "pkg/b.py": "from pkg.a import base\n\n\ndef more():\n    return base() + 1\n",
    "pkg/c.py": "def other():\n    return 3\n",
    "tests/test_a.py": "from pkg.a import base\n\n\ndef test_base():\n    assert base() == 1\n",
}
DRAFT = (
    "# Main goal\n\nA tiny package of three modules.\n\n## Where this ends\n\n- The base returns one.\n- The other returns three.\n\n"
    "## Alpha\n\nThe base module.\n\n## Beta\n\nThe more module.\n\nDepends on: Alpha\n\n"
    "## Gamma\n\nThe other module.\n\n## Current module\n\nAlpha\n\n## Context\n\nA planted project for the flow test.\n")
GAPS = ["goal|Alpha|Base work|Do the base work.|pkg/a.py|true|clear yes|",
        "goal|Alpha|Other work|Do the other work.|pkg/c.py|true|clear yes|"]


def three_task_plan():
    """The plan of goal 1: T-01 and T-02 name different files, T-03 shares a.py with T-01 (module B rests on A)."""
    def task(n, files, context):
        return {"goal": f"Do the numbered piece of work number {n} now.", "context": context,
                "checks": [f"Check number {n} of the piece can be answered pass or fail."], "size": 40, "files": files}
    body = {"tasks": [task(1, ["pkg/a.py"], ["pkg/a.py"]), task(2, ["tests/test_a.py"], ["tests/test_a.py"]),
                      task(3, ["pkg/a.py", "pkg/b.py"], ["pkg/b.py"])]}
    return {"result": "UMWAYI-PLAN", "body": body}


def one_task_plan(path):
    body = {"tasks": [{"goal": "Do the other piece of work now.", "context": [path], "checks": ["The piece can be answered pass or fail."],
                       "size": 40, "files": [path]}]}
    return {"result": "UMWAYI-PLAN", "body": body}


class FlowCase(ProofCase, cs.CmdCase):
    """The proof case (two loops in processes, markers) on the command case (real `goal next` and `goal approve`)."""

    def setUp(self):
        super().setUp()
        self.err = []
        self.terminal = True
        self.gate_code = 0
        for rel, text in PROJECT.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        rs.git(self.root, "add", "pkg", "tests")
        rs.git(self.root, "commit", "-q", "-m", "the planted project")
        rs.git(self.root, "config", "user.name", "t")
        rs.git(self.root, "config", "user.email", "t@example.invalid")
        (self.root / ".umwayi").mkdir(exist_ok=True)

    def ctx(self, scripts=(), **kw):  # the command case's context (the proof case has a no argument one for its loops)
        return cs.CmdCase.ctx(self, scripts, **kw)

    def lines(self):
        return list(self.out) + list(self.err)

    def next_goal(self, plan_lines):
        c = self.ctx([{"steps": plan_lines, "spend": 5}])
        before = set(gs.list_goals(self.root))
        self.assertEqual(gl.next_goal(c, "claude-guide", 20), 0, self.lines())
        new = sorted(set(gs.list_goals(self.root)) - before)
        self.assertEqual(len(new), 1, self.lines())
        return new[0]

    def agreed(self):
        (self.root / maingoal.FILE).write_text(DRAFT, encoding="utf-8")

    def grown(self):
        self.agreed()
        found = goalgrow.grow(self.root, FakePanel(gaps_lines=GAPS), WHEN)
        self.assertEqual((found["stopped"], found["vetted"]), ("", ["1.1", "1.2"]), found)
        return found


class MainGoalSteps(FlowCase):
    def test_1_the_standin_agrees_the_main_goal_and_the_modules_are_core_first(self):
        draft = self.root / maingoal.DRAFT_FILE
        draft.write_text(DRAFT, encoding="utf-8")
        said = []
        ok = maingoal.standin_talk(self.root, "guide", GUIDE_NAMES, WHEN,
                                   run=panel_run({n: "yes" for n in GUIDE_NAMES}), out=said.append)
        self.assertTrue(ok, said)
        text = (self.root / maingoal.FILE).read_text(encoding="utf-8")
        self.assertEqual(maingoal.module_order(text), ["Alpha", "Beta", "Gamma"])  # B rests on A: A first
        self.assertEqual(maingoal.current_module(text), "Alpha")
        self.assertTrue(goalcombine.pr_per_goal(self.root))  # a project with a main goal combines by default (G-0682d)

    def test_2_the_module_list_is_written_core_first_whatever_the_order_it_was_agreed_in(self):
        mods = [("Beta", ["The more module."], ["Alpha"]), ("Gamma", ["The other module."], []), ("Alpha", ["The base module."], [])]
        text = modulechat.assemble(DRAFT, mods)
        order = maingoal.module_order(text)
        self.assertLess(order.index("Alpha"), order.index("Beta"))  # the module that rests on another comes after it
        self.assertEqual(maingoal.current_module(text), order[0])
        self.assertIn("Alpha", order[0:2])


    def test_0_a_new_project_is_absorbed_with_a_real_code_map_then_the_panel_agrees_its_main_goal(self):
        from deploy import absorb
        from umwayi import orient
        (self.root / "README.md").write_text("# Tiny package\n\nThree modules: a, b (uses a) and c.\n", encoding="utf-8")
        said = []
        result = absorb.absorb(self.root, today=WHEN, out=said.append)  # the real code map of the planted project
        self.assertTrue(result["ok"] and result["draft"], (result, said))
        self.assertTrue((self.root / ".umwayi" / "code-map.json").is_file())
        self.assertTrue(orient.absorbed(self.root))  # a bigger context from now on
        draft = (self.root / maingoal.DRAFT_FILE).read_text(encoding="utf-8")
        self.assertEqual(maingoal.current_module(draft), "Refactor")  # the first module of an absorbed project
        ok = maingoal.standin_talk(self.root, "guide", GUIDE_NAMES, WHEN, run=panel_run({n: "yes" for n in GUIDE_NAMES}), out=said.append)
        self.assertTrue(ok, said)
        self.assertEqual(maingoal.module_order((self.root / maingoal.FILE).read_text(encoding="utf-8"))[0], "Refactor")


class GrowSteps(FlowCase):
    def test_3_the_open_leaves_line_is_the_wait_of_grow_due_and_it_clears_when_the_leaves_are_done(self):
        self.grown()
        said = []
        result = maingoal.grow_due(self.root, when=WHEN, out=said.append)
        self.assertEqual(result["word"], "open_leaves")
        self.assertEqual(said, ["Main goal: the goal tree still has open leaves. Nothing was started."])  # the e2e35 line, line 994
        tree = goaltree.read(self.root)
        for node in goaltree.leaves(tree):
            tree, _result = goalback.apply_event(tree, {"node": node["id"], "text": node["title"], "kind": "merged", "count": 0, "reason": ""})
        goaltree.write(self.root, tree)
        said.clear()
        with mock.patch.object(maingoal, "_resolve_auto", return_value=([], [], "none")):  # no helper in this test: it stops after the leaves check
            result = maingoal.grow_due(self.root, when=WHEN, out=said.append)
        self.assertNotEqual(result["word"], "open_leaves", said)

    def test_gap_the_planning_prompt_asks_for_a_task_for_each_part_that_touches_other_files(self):
        """GAP 3: e2e35 plans were all one task, so no goal combined. The planner was told 1 to 8 tasks but never that disjoint parts are
        built side by side and that two tasks make one pull request."""
        text = gr._planning_text("Do the thing.", "N")
        self.assertIn("make one task for each part", text)
        self.assertIn("a goal of two or more tasks becomes one pull request", text)

    def test_open_gap_a_leaf_sent_back_keeps_grow_due_at_open_leaves(self):
        """GAP 2, OPEN (not fixed here, see docs/research-g0694f.md): a leaf that came back (refused twice, or a conflict) is not `done`, so
        `grow_due` stops at the open leaves line, and the grow pass that would vet the back leaf again (umwayi/goalgrow.py, states draft
        and back) is only started by `grow_due`. In shadow mode nobody else starts it: the module is stuck. When this is fixed, change this test."""
        self.grown()
        tree = goaltree.read(self.root)
        tree, result = goalback.apply_event(tree, {"node": "1.1", "text": "x", "kind": "refused", "count": 2, "reason": "tests"})
        self.assertEqual(result["word"], "back")
        goaltree.write(self.root, tree)
        for leaf in goaltree.leaves(tree):
            if leaf["id"] != "1.1":
                tree, _r = goalback.apply_event(tree, {"node": leaf["id"], "text": "x", "kind": "merged", "count": 0, "reason": ""})
        goaltree.write(self.root, tree)
        said = []
        self.assertEqual(maingoal.grow_due(self.root, when=WHEN, out=said.append)["word"], "open_leaves")  # every other leaf is done; only the back one waits

    def test_4_the_vetted_leaves_are_drawn_into_rows_and_each_row_becomes_a_goal_with_research_stored(self):
        self.grown()
        item = research.append(self.root, "Alpha base module of a small package", "https://example.org/small-packages",
                               "A small package keeps one module per file.", "test", WHEN)
        self.assertIn(item["id"], research.block(self.root, "Alpha base module of a small package", WHEN))
        drawn = treedraw.run(self.root, now=WHEN)
        self.assertEqual(drawn["module"], "Alpha")
        self.assertEqual(sorted(r["node"] for r in drawn["rows"]), ["1.1", "1.2"])
        self.assertEqual(drawn["held"], {})  # the two leaves name different files: no leaf waits for the other
        self.assertEqual(len(taskqueue.open_tasks(self.root)), 2)
        g1 = self.next_goal([three_task_plan()])
        g2 = self.next_goal([one_task_plan("pkg/c.py")])
        self.assertEqual(len(gs.list_goals(self.root)), 2, self.lines())
        self.assertEqual((g1, g2), tuple(gs.list_goals(self.root)))
        self.assertIn("Base work", gs.read_goal(self.root, g1)["text"])
        self.assertIn("Other work", gs.read_goal(self.root, g2)["text"])
        self.assertEqual(len(gl._packets(self.ctx(), g1)), 3)



A1, B1, T1 = "pkg/a.py", "pkg/b.py", "tests/test_a.py"
C1 = "pkg/c.py"


class BuildSteps(FlowCase):
    """Steps 5 to 10: goal 1 (three tasks) and goal 2 (one task, other files), built by the real supervisor with made up helpers."""

    def goals_made(self):
        self.grown()
        treedraw.run(self.root, now=WHEN)
        g1 = self.next_goal([three_task_plan()])
        g2 = self.next_goal([one_task_plan(C1)])
        return g1, g2

    def approved(self, goal, budget=300):
        self.assertEqual(self.g_approve(goal, goal_budget_uu=budget), 0, self.lines())
        return gs.read_goal(self.root, goal)

    def test_5_the_approval_of_a_plan_of_three_tasks_makes_one_combined_goal_and_a_one_task_plan_stays_per_task(self):
        g1, g2 = self.goals_made()
        record = self.approved(g1)
        self.assertEqual(gs.list_tasks(self.root, g1), ["T-01", "T-02", "T-03"])
        self.assertEqual(record.get(gs.PR_MODE_KEY), goalcombine.GOAL)  # want_combined: three kept tasks and a main goal
        self.assertTrue(goalcombine.is_combined(record))
        self.assertTrue(goalcombine.want_combined(3, self.root))
        record2 = self.approved(g2, 100)
        self.assertFalse(goalcombine.is_combined(record2))  # the e2e35 case: one task, no combine (kept_count >= 2 is the rule)
        self.assertFalse(goalcombine.want_combined(1, self.root))

    def test_6_two_tasks_of_the_goal_build_at_the_same_time_and_the_third_builds_on_the_tip_of_the_first(self):
        g1, _g2 = self.goals_made()
        goal = g1
        self.approved(goal)
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01", "T-02"])  # T-03 names pkg/a.py like T-01: it waits
        self.assertEqual(gr.start_past(self.root, goal, "T-03"), (False, ("order", "T-01", "queued", "approved")))
        self.route({("T-01", "builder"): [{"steps": rendezvous(self.marks, "T-01", ["T-02"], goal, {A1: "def base():\n    return 1\n\n\nX = 1\n"}), "spend": 5}],
                    ("T-02", "builder"): [{"steps": rendezvous(self.marks, "T-02", ["T-01"], goal, {T1: PROJECT[T1] + "\n\ndef test_two():\n    assert 2\n"}), "spend": 5}]})
        got = self.pair(goal, "T-01", "T-02")
        for t in ("T-01", "T-02"):
            out = self.outcome(got[f"loop-{t}"])
            self.assertEqual((out.state, out.reason), ("in review", "checked"), got)
            self.assertTrue((self.marks / f"end-{t}").exists())  # a builder ends only after the other one started: they overlapped
        self.assertEqual(self.spawned("T-03"), [])
        self.assertEqual(gr.stack_base_task(self.root, goal, "T-03"), "T-01")
        self.route({("T-03", "builder"): [{"steps": rendezvous(self.marks, "T-03", [], goal, {A1: "def base():\n    return 1\n\n\nX = 1\nY = 3\n", B1: "from pkg.a import base\n\n\ndef more():\n    return base() + 2\n"}), "spend": 5}]})
        got = self.join(self.first_loop(goal, "T-03"))
        self.assertEqual(self.outcome(got["loop-T-03"]).state, "in review", got)
        self.assertEqual(gs.read_task(self.root, goal, "T-03")["base"], gs.read_task(self.root, goal, "T-01")["tip"])

    def build_goal_one(self):
        g1, g2 = self.goals_made()
        self.approved(g1)
        goal = g1
        self.route({("T-01", "builder"): [{"steps": rendezvous(self.marks, "T-01", ["T-02"], goal, {A1: "def base():\n    return 1\n\n\nX = 1\n"}), "spend": 5}],
                    ("T-02", "builder"): [{"steps": rendezvous(self.marks, "T-02", ["T-01"], goal, {T1: PROJECT[T1] + "\n\ndef test_two():\n    assert 2\n"}), "spend": 5}]})
        self.pair(goal, "T-01", "T-02")
        self.route({("T-03", "builder"): [{"steps": rendezvous(self.marks, "T-03", [], goal, {A1: "def base():\n    return 1\n\n\nX = 1\nY = 3\n", B1: "from pkg.a import base\n\n\ndef more():\n    return base() + 2\n"}), "spend": 5}]})
        self.join(self.first_loop(goal, "T-03"))
        return g1, g2

    def combine(self, goal, verdicts=None, say=None):
        calls, verdicts = [], verdicts or {}

        def tester(task, checks, tip, branch, worktree):
            calls.append(task)
            return [(i, verdicts.get(task, "pass"), "") for i in range(1, len(checks) + 1)], 0, None

        word = goalgate.combine(self.root, goal, ["T-01", "T-02", "T-03"], rs.git(self.root, "rev-parse", "main"),
                                run=gate_run(self), when=self.when, run_tester=tester, say=say, now=self.clock())
        return word, calls

    def test_7_the_tasks_merge_in_plan_order_into_one_goal_branch(self):
        g1, _g2 = self.build_goal_one()
        self.assertEqual([self.task_state(g1, f"T-0{i}")[0] for i in (1, 2, 3)], ["in review"] * 3)
        word, calls = self.combine(g1)
        self.assertEqual(word[0], "ok", word)
        self.assertEqual(calls, ["T-01", "T-02", "T-03"])  # the checks run after each merge, in plan order
        name = goalcombine.branch(g1)
        self.assertEqual(rs.git(self.root, "log", "--first-parent", "--format=%s", name).splitlines()[:3],
                         [f"Combine {g1} T-03", f"Combine {g1} T-02", f"Combine {g1} T-01"])
        self.assertIn("Y = 3", rs.git(self.root, "show", f"{name}:{A1}"))
        self.assertIn("test_two", rs.git(self.root, "show", f"{name}:{T1}"))
        ready, info = goalcombine.ready_to_combine(self.root, g1)
        self.assertEqual((ready, info), (True, ["T-01", "T-02", "T-03"]))  # one pull request for the three tasks

    def test_7b_the_goal_is_published_as_one_pull_request_for_all_three_tasks(self):
        from umwayi import goalpush as gpush
        g1, _g2 = self.build_goal_one()
        pushed, opened = [], []

        def fake_push(root, when, g, task, argv):
            pushed.append(argv)
            return gpush.PUSHED

        def tester(task, checks, tip, branch, worktree):
            return [(i, "pass", "") for i in range(1, len(checks) + 1)], 0, None

        def gh(argv):
            opened.append(argv)
            return 0, b"https://github.com/o/n/pull/7\n"

        with mock.patch("umwayi.goalgit.real_root", return_value=str(self.root)), \
                mock.patch("umwayi.goalpush._gh_path", return_value="/fake/gh"), \
                mock.patch("umwayi.goalpush._origin_is", return_value=True), \
                mock.patch("umwayi.goalpublish.decide", return_value="yes"), \
                mock.patch("umwayi.goalpush._push_logged", side_effect=fake_push), \
                mock.patch("umwayi.goalbranch._open_numbers", return_value=[]), \
                mock.patch("umwayi.goalpr._origin_on_github", return_value=True):
            word, number, tasks = goalcombine.publish(self.root, g1, "o/n", when=self.when, main_tip=rs.git(self.root, "rev-parse", "main"),
                                                      gh_run=gh, run_tester=tester, run_guide=lambda tasks, checks, verdicts, tip, branch, worktree: ("accept", 0, None))
        self.assertEqual((word, number, tasks), ("pushed", 7, ["T-01", "T-02", "T-03"]), self.lines())
        self.assertEqual(len(pushed), 1)  # one push, one pull request, for the whole goal
        self.assertEqual(len([a for a in opened if "create" in a]), 1, opened)

    def test_8_a_goal_with_other_files_builds_beside_the_goal_and_the_goal_loop_says_so(self):
        g1, g2 = self.goals_made()
        self.approved(g1)
        self.approved(g2, 100)
        self.move(g1, "T-01", "running", "start")  # goal 1 is building
        self.assertEqual(goalloop._guarded_pick(self.ctx2(), goalloop._State(), g2, ()), (g2, "T-01"))
        self.assertEqual(gs.read_task(self.root, g2, "T-01")["packet"]["files"], [C1])

    def ctx2(self):
        self.route({})  # the loop context needs a child double; no helper starts in this test
        return ProofCase.ctx(self)

    def test_gap_a_leaf_is_not_done_while_a_task_of_its_goal_is_still_open(self):
        """GAP 1 (found by this scenario): `treesync.collect` made a merged event for each merged task, so the leaf of a three task goal
        went done at the first merged task and the module could move on with two tasks open. e2e35 never saw it: one task a goal."""
        g1, _g2 = self.goals_made()
        self.approved(g1)
        for state, reason, kw in (("running", "start", {}), ("in review", "checked", {"branch": "umwayi/g-0001-t-01", "tip": "b" * 40, "spent_uu": 5}),
                                  ("merged", "observed", {"commit": "b" * 40})):
            self.move(g1, "T-01", state, reason, **kw)
        self.assertEqual(self.task_state(g1, "T-02")[0], "queued")
        self.assertEqual(treesync.run(self.root)["applied"], [])  # T-02 and T-03 are open: the leaf stays
        node = goaltree.node(goaltree.read(self.root), "1.1")
        self.assertNotEqual(node["state"], "done")

    def test_10_the_next_module_waits_while_a_goal_of_the_current_module_is_open_and_moves_when_all_are_merged(self):
        g1, g2 = self.goals_made()
        said = []
        self.assertEqual(maingoal.advance_module(self.root, WHEN, out=said.append)["word"], "open", said)  # both goals are open
        for goal, tasks in ((g1, ["T-01", "T-02", "T-03"]), (g2, ["T-01"])):
            self.approved(goal) if goal == g1 else self.approved(goal, 100)
            for task in tasks:
                for state, reason, kw in (("running", "start", {}),
                                          ("in review", "checked", {"branch": f"umwayi/{goal.lower()}-{task.lower()}", "tip": "b" * 40, "spent_uu": 5}),
                                          ("merged", "observed", {"commit": "b" * 40})):
                    self.move(goal, task, state, reason, **kw)
        applied = treesync.run(self.root)
        self.assertEqual({a["node"] for a in applied["applied"]}, {"1.1", "1.2"}, applied)  # the merged goals mark their leaves done
        self.assertTrue(all(n["state"] == "done" for n in goaltree.leaves(goaltree.read(self.root))))
        self.assertEqual(maingoal.advance_module(self.root, WHEN, out=said.append)["word"], "open")  # the rows are still open: no move yet
        with self.assertRaises(gl.Refused):  # the pass closes the rows of merged goals (umwayi/goal.py) and then has no row to plan
            gl.next_goal(self.ctx(), "claude-guide", 20)
        self.assertEqual([r.status for r in taskqueue.list_rows(self.root, kind="task")], ["closed", "closed"], self.lines())
        moved = maingoal.advance_module(self.root, WHEN, out=said.append)
        self.assertEqual(moved["word"], "advanced", (moved, said))  # the rows are closed and every leaf is done: the next module starts
        self.assertEqual(maingoal.current_module(maingoal.read(self.root)), "Beta")

    def test_9b_a_slipped_error_in_a_task_that_is_in_review_gets_a_fix_try_and_the_stacked_task_is_marked_to_restack(self):
        g1, _g2 = self.build_goal_one()
        old = gs.read_task(self.root, g1, "T-01")["tip"]
        fixed = "def base():\n    return 1\n\n\nX = 2  # fixed\n"
        self.route({("T-01", "builder"): [{"steps": rs.builder_steps(goal=g1, task="T-01", files={A1: fixed}), "spend": 1}],
                    ("T-01", "tester"): [{"steps": rs.tester_steps(), "spend": 1}],
                    ("T-01", "check"): [{"steps": rs.check_steps(), "spend": 1}]})
        with gr.task_try_locks(self.root, g1, "T-01"):
            out = gr.run_fix_try(self.env_of(), g1, "T-01")
        self.assertEqual((out.exit, out.state), (0, "in review"), self.lines())
        self.assertNotEqual(gs.read_task(self.root, g1, "T-01")["tip"], old)  # the tip moved
        self.assertEqual(gs.read_task(self.root, g1, "T-03").get(gs.RESTACK_KEY), ["T-01"])  # T-03 was built on the old tip: the gate restacks it

    def test_9_a_slipped_error_after_the_combine_requeues_the_task_and_becomes_a_fix_try(self):
        g1, _g2 = self.build_goal_one()
        said = []
        word, calls = self.combine(g1, verdicts={"T-02": "fail"}, say=said.append)
        self.assertEqual(word[:3], ("gate", "T-02", "gate_failed"), word)
        self.assertEqual(self.task_state(g1, "T-02"), ("queued", "gate_failed"))
        self.assertEqual(said, [f"Gate: goal {g1} stopped at task T-02 (gate_failed): tasks before it are kept"])
        self.assertEqual(gr.queued_candidates(self.root, g1), ["T-02"])  # the loop builds it again: a fix try of its own
