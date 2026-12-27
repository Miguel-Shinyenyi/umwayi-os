"""G-0686a (e2e34): builders and fix tries that waste runs. R1-02..R1-06, R2-01, R2-02, R2-08, R2-20, R3-04, R3-10.

Each test calls the real function with a stand-in object (fake root, fake helper, fake planner). The tests fail on the code before g0686a."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goal, goalcommit, goalpacket as gp, goalrun as gr, goalstate as gs, shadowresolve


class Stub:
    """An object that stands in for a run: attributes by keyword, every unknown method a recorder of lines said."""

    def __init__(self, **kw):
        self.said = []
        self.__dict__.update(kw)

    def say(self, line, *more):
        self.said.append(line)


BLOCK_NONE = {"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "sed"}


class PlanFieldTests(unittest.TestCase):
    """R2-20: the refusal names the wrong key, the prompt shows one whole task, and the guide is asked once more."""

    TASK = {"goal": "The lookup returns the stored row for a known id.", "context": [], "checks": ["python3 -m unittest tests.x passes."],
            "size": 30, "files": ["umwayi/x.py"]}

    def plan(self, task):
        return json.dumps({"tasks": [task]})

    def test_an_extra_key_is_named(self):
        bad = dict(self.TASK, rule="no rule")
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(self.plan(bad).encode())
        self.assertEqual((cm.exception.word, cm.exception.index, cm.exception.key), ("field", 1, "rule"))

    def test_a_missing_key_is_named(self):
        bad = {k: v for k, v in self.TASK.items() if k != "size"}
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(self.plan(bad).encode())
        self.assertEqual(cm.exception.key, "size")

    def test_a_key_that_is_not_a_plain_word_is_never_shown(self):
        self.assertEqual(gp.bad_key_name("a sentence of the plan, with words"), "other")
        self.assertEqual(gp.bad_key_name("rule"), "rule")

    def test_the_refusal_words_carry_the_key(self):
        c = {"task": 1, "rule": "field", "key": "rule"}
        gs._check_refused_shape(c)
        self.assertIn("wrong or missing key: rule", gs.refused_shape_words(c))
        self.assertNotIn("key:", gs.refused_shape_words({"task": 1, "rule": "field"}))
        with self.assertRaises(gs.GoalError):
            gs._check_refused_shape({"task": 1, "rule": "field", "key": "has space"})

    def test_the_prompt_holds_one_example_task_with_exactly_the_five_keys(self):
        text = gr.planning_prompt("Add a thing.", "N0NCE")
        self.assertIn("Example of one task", text)
        raw = gr.PLAN_EXAMPLE_LINE.split("keys and no other key: ", 1)[1].strip()
        self.assertEqual(sorted(json.loads(raw)), sorted(gp.GUIDE_KEYS))

    def run_stub(self, answers):
        """A planning run whose guide answers by the list `answers` of words (None = a plan that parses)."""
        asked = []
        words = list(answers)

        def run_child(role, argv, prompt, *a):
            asked.append(prompt)
            return mock.Mock(spent_uu=1)

        def plan_word(res, nonce):
            return words.pop(0)

        root = tempfile.mkdtemp()
        run = Stub(g={"text": "Add a thing."}, root=Path(root), goal="G-0001", refused_shape={"task": 1, "rule": "field", "key": "rule"},
                   current_guide=lambda a, p, v: (a, p, v), replan_cap=lambda *a, **k: (5, {}), replan_extras=lambda agent: {}, run_child=run_child, plan_word=plan_word)
        return run, asked

    def call(self, run):
        argv = ["x", "--cap-uu", "9", "--run-id", "r"]
        with mock.patch.object(gr, "_planning_own_display", return_value=None), mock.patch.object(gr, "_project_command", return_value=None), \
                mock.patch.object(gr.dataclasses, "replace", side_effect=lambda o, **k: o):
            return gr._PlanRun.replan_for_field(run, mock.Mock(spent_uu=1), "N", argv, "u-guide", "claude-code", (), (), (), ())

    def test_the_guide_is_asked_once_more_with_the_error_text(self):
        run, asked = self.run_stub([None])
        res, word = self.call(run)
        self.assertIsNone(word)
        self.assertEqual(len(asked), 1)
        self.assertIn("task 1 has the wrong or a missing key `rule`", asked[0])

    def test_a_second_refusal_stands_with_the_first_key(self):
        run, asked = self.run_stub(["field"])
        res, word = self.call(run)
        self.assertEqual(word, "field")
        self.assertEqual(run.refused_shape["key"], "rule")
        self.assertEqual(len(asked), 1, "asked once, not twice")


class UnmatchedAskTests(unittest.TestCase):
    """R1-03, R1-04, R2-01, R3-04: a block where no rule matched is the default ask; in shadow mode the try is not counted."""

    def test_only_a_no_rule_ask_counts(self):
        self.assertTrue(shadowresolve.unmatched_ask(BLOCK_NONE))
        for rule in ("owner-path", "publish-ask", "cc-no-money"):
            self.assertFalse(shadowresolve.unmatched_ask(dict(BLOCK_NONE, rule=rule)))
        self.assertFalse(shadowresolve.unmatched_ask(dict(BLOCK_NONE, answer="No")))
        self.assertFalse(shadowresolve.unmatched_ask(None))

    def fix(self, shadow, origin=("failed", "builder")):
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=origin, blocked_failed=False, repair=False, capped=False, goal="G-0001", task="T-01",
                            root=Path(tempfile.mkdtemp()), said=[], benched=[])
        run.say = lambda line, *m: run.said.append(line)
        run.builder_words = lambda: ("u-aider", "aider")
        run.env = mock.Mock(now=lambda: 1000)
        return run

    def move(self, run, shadow):
        facts = [gs.blocked_fact(BLOCK_NONE), ("cause", {"word": gr.BLOCKED_CAUSE})]
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=shadow), \
                mock.patch("umwayi.roleseats.mark_out", side_effect=lambda *a, **k: run.benched.append(a[1]) or True), \
                mock.patch.object(gr._Run, "move", return_value="moved") as base:
            out = gr._FixRun.move(run, "needs owner", "ask", blocked=BLOCK_NONE, facts=facts)
        return out, base

    def test_in_shadow_mode_the_try_is_not_counted_and_the_builder_is_out(self):
        run = self.fix(True)
        run.try_n = 1
        with mock.patch.object(run, "record_event", create=True) as ev:
            out, base = self.move(run, True)
        self.assertEqual(out, "moved")
        # G-0716o (E42-02): the old assertion was `ev.assert_not_called()`. The try now leaves ONE `block_free` event (the next packet names the call and the
        # allowed alternative); it is still no `fix_try` event, so no try is counted. This asserts that exactly.
        self.assertEqual([c.args[0] for c in ev.call_args_list], [gr.goallog.BLOCK_FREE_KIND])
        self.assertEqual(base.call_args.args[:2], ("failed", "builder"))
        self.assertEqual(run.benched, ["u-aider"])
        line = run.said[0]
        self.assertIn("u-aider", line)
        self.assertIn("platform aider", line)
        self.assertIn("tool_shell (sed)", line)
        self.assertIn("never ran", line)

    def test_outside_shadow_mode_the_old_path_counts(self):
        run = self.fix(False)
        run.record_event = mock.Mock()
        run.note_failed_try = mock.Mock()
        run.try_n = 1
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        out, base = self.move(run, False)
        run.record_event.assert_called_once()
        self.assertEqual(run.benched, [])

    def test_the_slice_line_names_the_platform_and_the_call(self):
        events = [{"kind": "fix_try", "data": {"try_n": 1, "result": "failed", "cause": gr.BLOCKED_CAUSE, "blocked": BLOCK_NONE}}]
        head = "Fix try 1 of task T-01 of goal G-0001"
        with mock.patch.object(goal.goalfix, "earlier_failures", return_value=[(1, gr.BLOCKED_CAUSE, BLOCK_NONE)]):
            line = goal._fix_blocked_line(head, events, 1, ("u-aider", "aider"), True)[0]
        self.assertIn("builder u-aider (platform aider)", line)
        self.assertIn("tool_shell (sed)", line)
        self.assertIn("no person is there to answer", line)


class NoChangeTests(unittest.TestCase):
    """R1-05, R1-06, R2-02, R3-10: exit 0 with no change."""

    def run_obj(self, files, checks, code=0):
        tmp = tempfile.mkdtemp()
        for f in files:
            Path(tmp, f).parent.mkdir(parents=True, exist_ok=True)
            Path(tmp, f).write_text("x = 1\n")
        git = mock.Mock()
        git.status.return_value = []
        run = Stub(packet=mock.Mock(files=tuple(files)), own=(), recorded_checks=lambda: checks)
        run.__dict__["_last_run"] = {"builder": (47.0, mock.Mock(code=code))}
        return run, git, tmp

    def test_files_there_and_checks_pass_is_already_satisfied(self):
        run, git, tmp = self.run_obj(["umwayi/a.py"], ((1, "python3 -m unittest tests.a", "pass"),))
        self.assertTrue(gr._Run.satisfied_without_change(run, git, tmp, tmp))

    def test_a_failing_or_missing_check_is_not_satisfied(self):
        run, git, tmp = self.run_obj(["umwayi/a.py"], ((1, "x", "fail"),))
        self.assertFalse(gr._Run.satisfied_without_change(run, git, tmp, tmp))
        run, git, tmp = self.run_obj(["umwayi/a.py"], ())
        self.assertFalse(gr._Run.satisfied_without_change(run, git, tmp, tmp), "no check ran: nothing shows it passes")
        run, git, tmp = self.run_obj(["umwayi/a.py"], ((1, "x", "pass"),))
        os.remove(os.path.join(tmp, "umwayi/a.py"))
        self.assertFalse(gr._Run.satisfied_without_change(run, git, tmp, tmp), "a listed file is missing")

    def test_a_dirty_tree_or_a_nonzero_exit_is_not_satisfied(self):
        run, git, tmp = self.run_obj(["umwayi/a.py"], ((1, "x", "pass"),))
        git.status.return_value = [("M", "umwayi/a.py")]
        self.assertFalse(gr._Run.satisfied_without_change(run, git, tmp, tmp))
        run, git, tmp = self.run_obj(["umwayi/a.py"], ((1, "x", "pass"),), code=1)
        self.assertFalse(gr._Run.satisfied_without_change(run, git, tmp, tmp))

    def note(self, seconds, code=0, changed=()):
        res = mock.Mock(code=code)
        res.reader.out, res.reader.err_tail, res.reader.tail, res.reader.usage = ["I did nothing"], [], [], None
        run = Stub(goal="G-0001", task="T-01", root=Path(tempfile.mkdtemp()), builder_now=lambda: "u-builder", keep_why=lambda x: None,
                   supervisor_commits=lambda: [])
        run.__dict__["_last_run"] = {"builder": (seconds, res)}
        git = mock.Mock()
        git.status.return_value = list(changed)
        marks = []
        with mock.patch("umwayi.roleseats.mark_out", side_effect=lambda *a, **k: marks.append(a[1]) or True), \
                mock.patch.object(gr, "_exit_class_of", return_value="other"):
            gr._Run.note_fast_no_commit(run, git, "wt", "root")
        return run, marks

    def test_a_slow_exit_zero_with_no_change_is_out_after_the_first_run(self):
        run, marks = self.note(171.0)  # was benched only under FAST_S (60 s)
        self.assertEqual(marks, ["u-builder"])
        self.assertTrue(run.no_change_swap)

    def test_a_run_that_changed_something_is_not_benched(self):
        run, marks = self.note(171.0, changed=[("M", "a.py")])
        self.assertEqual(marks, [])

    # R1-02: the three helpers of e2e34 that ended exit 0 with no commit, by what each one left in the log (lines 202, 207, 251).
    def test_r1_02_u_builder_and_u_codex_build_said_nothing_was_left_so_the_task_is_satisfied(self):
        for name in ("u-builder", "u-codex-build"):  # 47 s and 45 s, last lines: the existing test helper or test already covers it
            run, git, tmp = self.run_obj(["umwayi/a.py", "tests/test_a.py"], ((1, "python3 -m unittest tests.test_a", "pass"),))
            self.assertTrue(gr._Run.satisfied_without_change(run, git, tmp, tmp), name)

    def test_r1_02_the_aider_run_that_only_printed_its_banner_is_out_after_the_first_run(self):
        run, marks = self.note(171.0)  # u-bedrock-aider-gptoss20b: 171 s, last line is aider's repo size warning, nothing changed
        self.assertEqual(marks, ["u-builder"])
        self.assertTrue(run.no_change_swap)

    def fix_run(self, swap):
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=("failed", "builder"), blocked_failed=False, no_change_swap=swap,
                            repair=False, capped=False, goal="G-0001", task="T-01")
        run.record_event = mock.Mock()
        run.read_fix_events = lambda: []  # G-0688a: the free tries are read from the task's own log
        run.say = mock.Mock()
        run.note_failed_try = mock.Mock()
        run.try_n = 1
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        return run

    def test_a_fix_try_that_ends_with_no_change_is_not_counted(self):
        run = self.fix_run(True)
        with mock.patch.object(gr._Run, "move", return_value="moved") as base:
            out = gr._FixRun.move(run, "failed", "empty", facts=[("cause", {"word": "no_commit"})])
        self.assertEqual(out, "moved")
        self.assertEqual([c.args[0] for c in run.record_event.call_args_list], ["no_change_free"])  # G-0688a: only the free-try mark, no fix_try
        self.assertEqual(base.call_args.args[:2], ("failed", "builder"))

    def test_without_the_mark_the_try_is_counted_as_before(self):
        run = self.fix_run(False)
        with mock.patch.object(gr._Run, "move", return_value="moved"):
            gr._FixRun.move(run, "failed", "empty", facts=[("cause", {"word": "no_commit"})])
        run.record_event.assert_called_once()


class OwnPartTests(FixCase):
    """R2-08: a changed status part of the task in its tree is put back before the try, so the try is not refused."""

    def test_a_modified_own_part_is_restored_and_the_tree_is_clean(self):
        goal_id = self.approved(n=1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n"})
        out = self.run_task(goal_id, T1, [{"steps": steps, "spend": 2}])
        from umwayi import goalgit as gg
        wt = gg.worktree_path(gg.real_root(self.root), goal_id, T1)
        part = gp.own_files(goal_id, T1)[0]
        full = os.path.join(wt, *part.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("committed\n")
        rs.git(wt, "add", "-f", "--", part)
        rs.git(wt, "commit", "-q", "-m", "part")
        with open(full, "w") as f:
            f.write("changed after\n")
        self.assertFalse(goalcommit.tidy_noise(self.root, wt, generated=True), "the old call leaves it")
        self.assertTrue(goalcommit.tidy_noise(self.root, wt, generated=True, own=gp.own_files(goal_id, T1)))
        with open(full) as f:
            self.assertEqual(f.read(), "committed\n")
        self.assertEqual(rs.git(wt, "status", "--porcelain").strip(), "")


if __name__ == "__main__":
    unittest.main()
