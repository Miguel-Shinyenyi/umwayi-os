"""Muse try 7, loop wiring: umwayi-os runs the goal creation steps and the retries itself.

Auto-6 (steps A and B) runs in the plan lane pass of `umwayi/goalloop.py`: after the loop has seen merges it syncs
the goal tree once per pass (`treesync.run`) and queues the missing vetted leaves (`treedraw.run`), each with one
line and never an error that stops the pass. Auto-6 (step C) is `deploy/maingoal.py grow_due` and
`python3 -m deploy.maingoal grow --auto`, which decides itself whether a grow pass runs and prints one line.
Auto-7 requeues a task that needs the owner with reason `stale` once the root is current again. Auto-8 writes one
logbook entry when an answer or merge command run by the panel (not a person) is refused or fails.

These tests run on the planted project of tests/planted.py as well as on this repository's own flow, with fakes for
the helpers, the merges and the clock. Standard library and umwayi only.
"""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import goalsupport
from tests.goal.test_goal_loop import LoopCase
from tests.planted import make_planted_project
from umwayi import goal as gl
from umwayi import goaldraw
from umwayi import goalloop
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import goaltree
from umwayi import taskqueue

MODULE = "Shop"
TODAY = "2026-12-16"
MAIN_GOAL = (
    "# Shop\n\nA small shop with a cart.\n\n## Where this ends\n\n- The front lists goods for sale.\n\n"
    "## Current module\n\nShop\n\n## Shop\n\nThe web front of the shop.\n"
)
AGENTS = """agents:
  - name: g-guide
    platform: claude-code
    command: claude
    workdir: {work}
  - name: j-one
    platform: muse
    command: muse
    workdir: {work}
  - name: j-two
    platform: opencode
    command: opencode
    workdir: {work}
    provider: ollama
    model: ollama/qwen3-coder
"""


def hand_tree(day=TODAY, leaves=2):
    """A goal tree by hand: the root of the module with `leaves` vetted leaves under it."""
    tree = goaltree.new_tree(MODULE, "Shop work", "The aims of the shop module.", ["src/", "db/"], day)
    areas = (["src/"], ["db/"], ["src/"])
    titles = ("Front lists goods", "Till counts goods", "Cart keeps its count")
    for n in range(leaves):
        tree = goaltree.add_child(tree, "1", titles[n], "An aim of the shop.", areas[n])
        tree = goaltree.set_state(tree, "1.%d" % (n + 1), "vetted")
    return tree


def plan_lane():
    """The plan lane for one pass: `UMWAYI_LANE=plan`."""
    return mock.patch.dict(os.environ, {goalloop.LANE_ENV: goalloop.PLAN_LANE})


def quiet_planning():
    """Stub the planning calls of a pass: the tree steps are what these tests exercise."""
    return (mock.patch.object(goalloop, "_keep_ready", return_value="nothing"),
            mock.patch.object(goalloop, "_fill_ready", return_value=None))


class TreeCase(LoopCase):
    """A loop root with a hand-saved goal tree of this module."""

    LEAVES = 2

    def setUp(self):
        super().setUp()
        goaltree.write(self.root, hand_tree(leaves=self.LEAVES))

    def plan_pass(self, goal="all", observe=None):
        """One plan lane pass with fakes; returns the state."""
        import contextlib
        st = goalloop._State()
        ctx = self.ctx()
        keep, fill = quiet_planning()
        with contextlib.ExitStack() as stack:
            stack.enter_context(plan_lane())
            stack.enter_context(keep)
            stack.enter_context(fill)
            if observe is not None:
                stack.enter_context(mock.patch.object(gr, "observe_merges", observe))
            goalloop._plan_pass(ctx, goal, st)
        return st

    def text(self):
        return "\n".join(self.out + self.err)

    def tree(self):
        return goaltree.read(self.root)

    def added_entries(self):
        return [p.added for p in self.entries()]


class NoTreeTests(LoopCase):
    def test_no_tree_runs_neither_step_and_prints_nothing(self):
        """No tree: neither step runs and nothing is printed beyond today's plan lane line."""
        self.assertIsNone(goaltree.read(self.root))
        st = goalloop._State()
        with plan_lane():
            goalloop._plan_pass(self.ctx(), "all", st)
        text = "\n".join(self.out + self.err)
        self.assertNotIn("tree sync", text)
        self.assertNotIn("tree draw", text)
        self.assertIn("Loop: plan lane: 0 plans wait for the owner, 0 of at most 3 ready; nothing was planned.",
                      text)


class MappedGoalCase(TreeCase):
    """A tree whose first leaf is mapped to a goal through a queue row tail."""

    def setUp(self):
        super().setUp()
        self.observed = []
        row, _ = taskqueue.add_once(self.root, "task", "Shop: list goods on the front",
                                    "Show the goods on the front. [node 1.1]", self.when)
        self.row_id = row.id
        for n, title in enumerate(("Shop: count goods at the till", "Shop: keep the cart count"), 2):
            taskqueue.add_once(self.root, "task", title, "An aim of the shop.", self.when)
        goal = gs.start_goal(self.root, f"Plan the queue task {row.id}: list goods on the front.",
                             "claude-guide", 20, when=self.when, now=self.clock())
        gs.record_plan(self.root, goal, gp.parse_plan(goalsupport.plan_bytes(1)), "claude-guide",
                       when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, keep=None,
                        per_day=500, when=self.when, now=self.clock())
        self.goal = goal
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked",
                  branch=gp.branch_name(goal, "T-01"), tip="b" * 40)

    def move(self, goal, task, new, reason, **kw):
        kw.setdefault("when", self.when)
        kw.setdefault("now", self.clock())
        return gs.change_state(self.root, goal, task, new, reason, **kw)

    def fake_observe(self, env, goal):
        """The merges the loop has seen: a task in review is merged."""
        self.observed.append(goal)
        t = gs.read_task(self.root, goal, "T-01")
        if t["state"] == "in review":
            gs.change_state(self.root, goal, "T-01", "merged", "observed",
                            when=self.when, now=self.clock(), commit="c" * 40)


class SyncTests(MappedGoalCase):
    def test_the_pass_syncs_after_fake_merges(self):
        self.plan_pass(observe=self.fake_observe)
        self.assertEqual(self.observed, [self.goal])
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "done")
        self.assertIn("Loop: tree sync: 1 leaf(s) done, 0 sent back for vetting.", self.text())
        synced = [a for a in self.added_entries() if a.startswith("Tree sync:")]
        self.assertEqual(synced, ["Tree sync: 1 leaf(s) done, 0 sent back for vetting."])

    def test_the_sync_is_idempotent(self):
        self.plan_pass(observe=self.fake_observe)
        before = list(self.added_entries())
        self.plan_pass(observe=self.fake_observe)
        self.assertIn("Loop: tree sync: 0 leaf(s) done, 0 sent back for vetting.", self.text())
        self.assertEqual(list(self.added_entries()), before)

    def test_a_conflict_is_sent_back_for_vetting(self):
        taskqueue.add_conflict(self.root, self.goal, "T-01", 7, "conflict", self.when)
        seen = []
        self.plan_pass(observe=lambda env, goal: seen.append(goal))
        self.assertEqual(seen, [self.goal])
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "back")
        self.assertIn("Loop: tree sync: 0 leaf(s) done, 1 sent back for vetting.", self.text())


class DrawTests(TreeCase):
    LEAVES = 3

    def setUp(self):
        super().setUp()
        (self.root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
        taskqueue.add_once(self.root, "task", "Shop: mend the till", "Count the goods at the till.", self.when)

    def test_one_untreed_row_does_not_block_the_draw(self):
        self.plan_pass()
        self.assertIn("Loop: tree draw: 3 row(s) queued.", self.text())
        titles = [r.title for r in taskqueue.open_tasks(self.root)]
        self.assertEqual(len(titles), 4)
        tails = set()
        for r in taskqueue.open_tasks(self.root):
            node = goaldraw.node_of(r.recommendation) or goaldraw.node_of(r.title)
            if node is not None:
                tails.add(node)
        self.assertEqual(tails, {"1.1", "1.2", "1.3"})
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "queued")
        self.assertEqual(goaltree.node(self.tree(), "1.2")["state"], "queued")
        self.assertEqual(goaltree.node(self.tree(), "1.3")["state"], "queued")

    def test_no_vetted_leaf_draws_nothing(self):
        for leaf in ("1.1", "1.2", "1.3"):
            tree = goaltree.set_state(self.tree(), leaf, "queued")
            goaltree.write(self.root, tree)
        self.plan_pass()
        self.assertNotIn("Loop: tree draw:", self.text())


class TreeDrawTailCountTests(TreeCase):
    LEAVES = 1

    def setUp(self):
        super().setUp()
        (self.root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")

    def tails(self):
        found = set()
        for r in taskqueue.open_tasks(self.root):
            node = goaldraw.node_of(r.recommendation) or goaldraw.node_of(r.title)
            if node is not None:
                found.add(node)
        return found

    def test_three_untreed_module_rows_do_not_block_a_vetted_leaf(self):
        for title in ("Shop: mend the till", "Shop: polish the shelves", "Shop: count the coins"):
            taskqueue.add_once(self.root, "task", title, "Count the goods at the till.", self.when)
        self.plan_pass()
        self.assertIn("Loop: tree draw: 1 row(s) queued.", self.text())
        self.assertEqual(self.tails(), {"1.1"})
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "queued")

    def test_three_treed_module_rows_block_a_further_leaf(self):
        for tail in ("2.1", "2.2", "2.3"):
            taskqueue.add_once(self.root, "task", "Shop: old work %s" % tail,
                                "Old shop work. [node %s]" % tail, self.when)
        self.plan_pass()
        self.assertNotIn("Loop: tree draw:", self.text())
        self.assertEqual(self.tails(), {"2.1", "2.2", "2.3"})
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "vetted")

    def test_ask_owner_and_off_module_rows_are_still_not_counted(self):
        taskqueue.add_once(self.root, "task", "Goal G-0007 task T-01 ended with a known limit",
                            "Shop work to decide. [node 2.1]", self.when)
        taskqueue.add_once(self.root, "task", "Cart: fix the wheel",
                            "Cart work for another module. [node 2.2]", self.when)
        taskqueue.add_once(self.root, "task", "Goal G-0007 task T-02 failed and waits for another try",
                            "Shop work to fix. [node 2.3]", self.when)
        self.plan_pass()
        self.assertIn("Loop: tree draw: 1 row(s) queued.", self.text())
        self.assertIn("1.1", self.tails())
        self.assertEqual(goaltree.node(self.tree(), "1.1")["state"], "queued")

    def test_the_draw_queues_at_most_three_rows_in_one_pass(self):
        tree = goaltree.new_tree(MODULE, "Shop work", "The aims of the shop module.", ["src/"], TODAY)
        for n in range(5):
            tree = goaltree.add_child(tree, "1", "Front work %d" % (n + 1), "An aim of the shop.", ["src/"])
        for n in range(5):
            tree = goaltree.set_state(tree, "1.%d" % (n + 1), "vetted")
        goaltree.write(self.root, tree)
        self.plan_pass()
        self.assertIn("Loop: tree draw: 3 row(s) queued.", self.text())
        self.assertEqual(self.tails(), {"1.1", "1.2", "1.3"})
        self.assertEqual(goaltree.node(self.tree(), "1.4")["state"], "vetted")
        self.assertEqual(goaltree.node(self.tree(), "1.5")["state"], "vetted")


class GrowRoot:
    """A planted project with a main goal for the grow decision tests."""

    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "planted"
        make_planted_project(self.root)
        (self.root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
        self.work = Path(self._tmp.name) / "work"
        self.work.mkdir()
        self.out = []
        self.ran = []

    def fake_run(self, guide):
        from umwayi import codemap
        files = sorted(p for a in (codemap.build(self.root).get("areas") or [])
                       for p in (f.get("path") for f in a.get("files") or ()) if isinstance(p, str))
        proof = files[0] if files else "src/cart.ts"

        def run(root, agent, prompt):
            self.ran.append(agent)
            if "The rows to judge" in prompt:
                short = "row 1|yes|%s|npm test|holds today" % proof
                return "thinking first.\n%s" % short
            return ""
        return run


class GrowDueTests(GrowRoot, unittest.TestCase):
    """Auto-6, step C: `grow_due` decides itself and prints one line."""

    def due(self, **kw):
        from deploy import maingoal
        kw.setdefault("out", self.out.append)
        kw.setdefault("when", TODAY)
        return maingoal.grow_due(self.root, **kw)

    def test_no_tree_says_so_and_runs_nothing(self):
        def run(root, agent, prompt):
            self.ran.append(agent)
            return ""
        result = self.due(run=run)
        self.assertEqual((result["ran"], result["word"]), (False, "no_tree"))
        self.assertEqual(self.out, ["Main goal: no goal tree yet. Nothing was started."])
        self.assertEqual(self.ran, [])

    def test_open_leaves_say_so_and_run_nothing(self):
        goaltree.write(self.root, hand_tree())
        result = self.due()
        self.assertEqual((result["ran"], result["word"]), (False, "open_leaves"))
        self.assertEqual(self.out, ["Main goal: the goal tree still has open leaves. Nothing was started."])

    def test_a_used_day_bound_says_so_and_runs_nothing(self):
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        grow_dir = self.root / ".umwayi"
        grow_dir.mkdir(exist_ok=True)
        (grow_dir / "goal-grow.json").write_text(json.dumps({"day": TODAY, "asked_today": 6}), encoding="utf-8")
        result = self.due()
        self.assertEqual((result["ran"], result["word"]), (False, "bound"))
        self.assertEqual(self.out, ["Main goal: the grow day bound is used. Nothing was started."])

    def test_no_triple_says_so_and_runs_nothing(self):
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        result = self.due()
        self.assertEqual((result["ran"], result["word"]), (False, "no_triple"))
        self.assertEqual(self.out,
                         ["Main goal: no guide and two judges can be taken from the project's panel. "
                          "Nothing was started."])

    def test_a_refused_module_never_starts(self):
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        (self.root / "main-goal.md").write_text(
            "# Shop\n\n## Where this ends\n\n- The front lists goods.\n", encoding="utf-8")

        def run(root, agent, prompt):
            self.ran.append(agent)
            return ""
        result = self.due(run=run)
        self.assertEqual((result["ran"], result["word"]), (False, "refused"))
        self.assertTrue(self.out[0].startswith("No: refused:"))
        self.assertEqual(self.ran, [])

    def test_a_due_tree_runs_one_pass_and_prints_one_line(self):
        (self.root / "agents.yaml").write_text(AGENTS.format(work=str(self.work)), encoding="utf-8")
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        result = self.due(run=self.fake_run("g-guide"), guides=["g-guide"],
                           panel=["g-guide", "j-one", "j-two"])
        self.assertTrue(result["ran"])
        self.assertEqual(len(self.out), 1)
        self.assertTrue(self.out[0].startswith("Main goal: a grow pass ran (guide g-guide, judges "), self.out)
        self.assertIn("All 1 row(s) under 'Where this ends' are met with proof", self.out[0])
        self.assertIn("g-guide", self.ran)


class GrowDueUnreadableTests(GrowRoot, unittest.TestCase):
    """G-0300: an unreadable grow state file fails the auto cap closed; the manual pass keeps fresh state."""

    def due(self, **kw):
        from deploy import maingoal
        kw.setdefault("out", self.out.append)
        kw.setdefault("when", TODAY)
        return maingoal.grow_due(self.root, **kw)

    def test_each_unreadable_state_refuses_auto_and_starts_no_helper(self):
        from deploy import maingoal
        for case in ("invalid json", "a directory", "wrong types"):
            with self.subTest(case=case):
                tmp = tempfile.TemporaryDirectory()
                self.addCleanup(tmp.cleanup)
                root = Path(tmp.name) / "planted"
                make_planted_project(root)
                (root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
                goaltree.write(root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
                state_dir = root / ".umwayi"
                state_dir.mkdir(exist_ok=True)
                if case == "invalid json":
                    (state_dir / "goal-grow.json").write_text("{not json", encoding="utf-8")
                elif case == "a directory":
                    (state_dir / "goal-grow.json").mkdir()
                else:
                    (state_dir / "goal-grow.json").write_text(
                        json.dumps({"day": TODAY, "asked_today": "six", "calls_today": 0}), encoding="utf-8")
                out, ran = [], []

                def run(root, agent, prompt):
                    ran.append(agent)
                    raise AssertionError("no helper starts on an unreadable state")

                result = maingoal.grow_due(root, when=TODAY, run=run, out=out.append)
                self.assertEqual((result["ran"], result["word"]), (False, "unreadable"))
                self.assertEqual(out, ["Main goal: grow --auto refused: the grow state could not be read. "
                                       "Nothing was started."])
                self.assertEqual(ran, [])

    def test_manual_grow_runs_with_an_unreadable_state(self):
        from deploy import maingoal
        (self.root / "agents.yaml").write_text(AGENTS.format(work=str(self.work)), encoding="utf-8")
        state_dir = self.root / ".umwayi"
        state_dir.mkdir(exist_ok=True)
        (state_dir / "goal-grow.json").write_text("{not json", encoding="utf-8")
        here = os.getcwd()
        os.chdir(self.root)
        try:
            code = maingoal.main(["grow", "--guide", "g-guide", "--judges", "j-one,j-two"],
                                 out=self.out.append, today=TODAY, run=self.fake_run("g-guide"))
        finally:
            os.chdir(here)
        self.assertEqual(code, 0, self.out)
        self.assertEqual(self.ran, ["g-guide"])
        self.assertTrue(any("are met with proof" in line for line in self.out), self.out)
        self.assertFalse(any("could not be read" in line for line in self.out), self.out)


class GrowAutoCommandTests(GrowRoot, unittest.TestCase):
    """The `grow --auto` command: the flag decides through `grow_due` with the project's own discovery."""

    def auto(self, argv, **kw):
        from deploy import maingoal
        here = os.getcwd()
        os.chdir(self.root)
        try:
            return maingoal.main(["grow"] + argv, out=self.out.append, **kw)
        finally:
            os.chdir(here)

    def test_auto_with_an_extra_flag_is_usage(self):
        self.assertEqual(self.auto(["--auto", "--dry-run"]), 64)
        self.assertIn("usage:", self.out[-1])

    def test_auto_with_no_tree_says_so(self):
        self.assertEqual(self.auto(["--auto"], today=TODAY), 0)
        self.assertEqual(self.out, ["Main goal: no goal tree yet. Nothing was started."])

    def test_auto_runs_a_due_tree(self):
        from deploy import maingoal
        (self.root / "agents.yaml").write_text(AGENTS.format(work=str(self.work)), encoding="utf-8")
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        # The auto path reads UMWAYI_PANEL from the environment before the projects
        # file, so an ambient value would win over the mocked panel below.
        with mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "g-guide", "UMWAYI_PANEL": ""}), \
                mock.patch.object(maingoal, "_project_panel", return_value=("g-guide", "j-one", "j-two")):
            self.assertEqual(self.auto(["--auto"], today=TODAY, run=self.fake_run("g-guide")), 0)
        self.assertEqual(len(self.out), 1)
        self.assertIn("a grow pass ran", self.out[0])


class StaleTests(LoopCase):
    """Auto-7: `stale` is the reason of the cause `main_behind_origin`, not a decision."""

    def setUp(self):
        super().setUp()
        goal = self.g_ready(1)
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "needs owner", "stale", when=self.when, now=self.clock())
        self.goal = goal

    def requeue(self, behind=None, error=None):
        st = goalloop._State()
        if error is not None:
            patcher = mock.patch.object(gr.gg, "stale", side_effect=error)
        else:
            patcher = mock.patch.object(gr.gg, "stale", return_value=behind)
        with patcher:
            goalloop._requeue_stale(self.ctx(), st)
        return st

    def test_a_stale_task_with_a_current_root_is_queued_by_the_loop(self):
        row_id = gs.read_task(self.root, self.goal, "T-01")["approval"]["row"]
        self.requeue(behind=False)
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("queued", "root_current"))
        answered = [a for a in [p.added for p in self.entries()] if "Approval answered: task" in a]
        self.assertEqual(answered, [])
        rows = {r.id: r for r in taskqueue.list_rows(self.root)}
        self.assertEqual(rows[row_id].status, "closed")
        self.assertIn(f"Loop: goal {self.goal} task T-01 waited for the owner (stale), but the root is current "
                      "now. It is queued again.", self.out)

    def test_a_stale_task_with_a_behind_root_waits_as_before(self):
        row_before = [r for r in taskqueue.list_rows(self.root, status="open")]
        self.requeue(behind=True)
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "stale"))
        self.assertEqual([r for r in taskqueue.list_rows(self.root, status="open")], row_before)
        self.assertNotIn("queued again", "\n".join(self.out))

    def test_an_unreadable_root_waits_as_before(self):
        self.requeue(error=OSError("git cannot say"))
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "stale"))


class PanelRefusalTests(cs.CmdCase):
    """Auto-8: an answer or merge command run by the panel (not a person) that is refused or fails writes one
    logbook entry: the fixed refusal word, the goal, the task, and nothing else."""

    def setUp(self):
        super().setUp()

    def panel_ctx(self, action):
        return dataclasses.replace(self.ctx(), panel=action, tty=lambda: False)

    def test_a_panel_answer_refused_writes_one_entry(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal), 0, self.err)
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "needs owner", "busy", when=self.when, now=self.clock())
        ctx = self.panel_ctx("panel_answer")
        with self.assertRaises(gl.Refused):
            gl.answer(ctx, goal, "T-01", "yes")
        added = [p.added for p in self.entries()]
        self.assertEqual([a for a in added if a.startswith("refused ")], [f"refused {goal} T-01"])

    def test_a_persons_refused_answer_writes_no_entry(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal), 0, self.err)
        with self.assertRaises(gl.Refused):
            gl.answer(self.ctx(), goal, "T-01", "yes")  # queued, nothing waits: refused
        added = [p.added for p in self.entries()]
        self.assertEqual([a for a in added if a.startswith("refused ")], [])

    def test_a_panel_merge_refused_writes_one_entry(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal), 0, self.err)
        ctx = self.panel_ctx("panel_merged")
        with self.assertRaises(gl.Refused):
            gl.merged(ctx, goal, "T-01", commit="d" * 40)  # queued, not in review: refused
        added = [p.added for p in self.entries()]
        self.assertEqual([a for a in added if a.startswith("refused ")], [f"refused {goal} T-01"])


class PlantedWireTests(unittest.TestCase):
    """Using it: one plan lane pass on the planted project, with a hand-saved tree, through every new step."""

    NOW = 1794768000  # 2026-12-16 in epoch seconds

    def test_the_pass_syncs_draws_and_requeues_on_a_planted_project(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_planted_project(Path(tmp.name) / "planted")
        (root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
        goaltree.write(root, hand_tree(leaves=3))
        row, _ = taskqueue.add_once(root, "task", "Shop: list goods on the front",
                                    "Show the goods on the front. [node 1.1]", TODAY)
        goal = gs.start_goal(root, f"Plan the queue task {row.id}: list goods on the front.",
                             "claude-guide", 20, when=TODAY, now=self.NOW)
        gs.record_plan(root, goal, gp.parse_plan(goalsupport.plan_bytes(2)), "claude-guide",
                       when=TODAY, now=self.NOW)
        gs.approve_plan(root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, keep=None,
                        per_day=500, when=TODAY, now=self.NOW)
        branch = lambda task: gp.branch_name(goal, task)  # noqa: E731
        gs.change_state(root, goal, "T-01", "running", "start", when=TODAY, now=self.NOW)
        gs.change_state(root, goal, "T-01", "in review", "checked", when=TODAY, now=self.NOW,
                        branch=branch("T-01"), tip="b" * 40)
        gs.change_state(root, goal, "T-01", "merged", "observed", when=TODAY, now=self.NOW, commit="c" * 40)
        gs.change_state(root, goal, "T-02", "running", "start", when=TODAY, now=self.NOW)
        gs.change_state(root, goal, "T-02", "needs owner", "stale", when=TODAY, now=self.NOW)
        out, observed = [], []
        ctx = gl.make_ctx(root, out=out.append, err=out.append, now=self.NOW)

        def observe(env, seen):
            observed.append(seen)

        keep, fill = quiet_planning()
        import contextlib
        with contextlib.ExitStack() as stack:
            stack.enter_context(keep)
            stack.enter_context(fill)
            stack.enter_context(mock.patch.object(gr, "observe_merges", observe))
            goalloop._plan_pass(ctx, goal, goalloop._State())
        text = "\n".join(out)
        self.assertEqual(observed, [goal])
        # G-0694f: T-01 of this two task goal is merged and T-02 is not, so the leaf is not done yet (it was done at the first merged task)
        self.assertIn("Loop: tree sync: 0 leaf(s) done, 0 sent back for vetting.", text)
        self.assertIn("Loop: tree draw: 2 row(s) queued.", text)
        self.assertIn(f"Loop: goal {goal} task T-02 waited for the owner (stale), but the root is current "
                      "now. It is queued again.", text)
        self.assertNotEqual(goaltree.node(goaltree.read(root), "1.1")["state"], "done")  # G-0694f: T-02 of the goal is still open
        t = gs.read_task(root, goal, "T-02")
        self.assertEqual((t["state"], t["reason"]), ("queued", "root_current"))


class DriverGrowAutoTests(unittest.TestCase):
    """The driver no longer grows (muse try 7, growrunner): grow runs on its own, apart from the loop."""

    def test_the_driver_has_no_grow_auto(self):
        from deploy import driver
        self.assertFalse(hasattr(driver.Driver, "grow_auto"))

    def test_run_never_names_grow_auto(self):
        import inspect
        from deploy import driver
        self.assertNotIn("grow_auto", inspect.getsource(driver.Driver.run))

    def test_keep_start_names_the_grow_runner(self):
        import inspect
        from deploy import driver
        self.assertIn("python3 -m deploy.maingoal keep", inspect.getsource(driver.Driver.keep))
