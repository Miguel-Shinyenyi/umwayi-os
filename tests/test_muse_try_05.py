"""Muse try 5, step 1 (2026-12-14): every failed fix try records and prints its own cause.

A failed fix try writes one `fix_try` event that carries its own cause word, and
for `fix_scope` the out-of-scope path, for a block the fixed words of the block.
A try stopped by a rule keeps the same `Blocked:` line and fact as a first build.
The third try prints its own cause and then says the cap is reached; the record
still names `fix_cap`, so the count and the status line stay as they were.
"""

import json
import types
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_repair as repair
from tests.goal.test_blocked import DELETE, RULES, SHELL
from tests.goal.test_fix_try_runner import fix_builder
from tests.goal.test_goal_fix_run_cmd import RunCmdCase
from tests.test_goalpublish_tests import Publish
from umwayi import goalloop, goallog
from umwayi import goalfix as gf
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import scope

T1 = "T-01"
AT = "2026-12-14T00:00:00Z"


def ev(kind, **data):
    return {"n": 1, "at": AT, "kind": kind, "data": data, "crc": "00000000"}


def line(kind, data):
    return goallog.make_line(1, AT, kind, data)


class Step1CauseTests(RunCmdCase):
    """A failed fix try records its own cause and prints it; the cap names the cause first."""

    def datas(self, goal):
        return [e["data"] for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND]

    def blocked_fix(self, goal, steps):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        return self.fix(goal, [{"steps": steps, "spend": 1}])

    def test_a_failed_try_records_its_own_cause(self):
        goal = self.failed_task()
        out = self.failing_try(goal, 1)
        self.assertEqual((out.state, out.word), ("failed", "check_failed"))
        self.assertEqual(self.datas(goal), [{"try_n": 1, "result": "failed", "cause": "check_failed"}])

    def test_a_fix_scope_try_records_the_path(self):
        goal = self.failed_task()
        files = {"umwayi/piece1.py": "x = 9\n", "rules.yaml": "rules: []\n"}
        out = self.fix(goal, [{"steps": fix_builder(1, files=files), "spend": 1},
                              {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.word, "fix_scope")
        self.assertEqual(self.datas(goal),
                         [{"try_n": 1, "result": "failed", "cause": "fix_scope", "path": "rules.yaml"}])
        self.assertIn("Cause: fix_scope.", self.last_state_entry().checked)

    def test_a_blocked_try_of_a_failed_task_records_the_fixed_words(self):
        goal = self.failed_task()
        out = self.blocked_fix(goal, [{"hook": DELETE, "exit_if_blocked": 2}])
        self.assertEqual((out.state, out.word), ("failed", "tool_blocked_by_rule"))
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        self.assertEqual(self.datas(goal),
                         [{"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule", "blocked": blocked}])
        checked = self.last_state_entry().checked
        self.assertIn("Cause: tool_blocked_by_rule.", checked)
        self.assertIn("Blocked: rule kiro-no-delete gave No for action type tool_delete_file.", checked)

    def test_a_blocked_try_in_review_keeps_the_blocked_line_and_the_try_goes_on(self):
        goal = self.in_review_task()
        out = self.blocked_fix(goal, [{"hook": SHELL}, {"exit": 0}])
        self.assertEqual((out.state, out.word), ("in review", "tool_blocked_by_rule"))
        blocked = {"rule": "kiro-ask-shell", "answer": "Ask me first", "type": "tool_execute_bash",
                   "command": "curl"}
        self.assertEqual(self.datas(goal)[0]["blocked"], blocked)
        self.assertIn("Blocked: rule kiro-ask-shell gave Ask me first for action type tool_execute_bash, "
                      "command word curl.", self.last_state_entry().checked)
        self.assertEqual(self.passing_try(goal, 2).state, "in review")

    def test_the_third_try_prints_its_own_cause_then_the_cap(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.assertEqual(self.cmd(goal, self.failing(n)), 0, self.warned)
        self.assertEqual(self.cmd(goal, self.failing(3)), 3)
        self.assertIn("failed (check_failed)", self.warned[0])
        self.assertIn("cause fix_cap", self.warned[0])

    def test_the_cap_record_still_names_fix_cap(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.failing_try(goal, n)
        out = self.failing_try(goal, 3)
        self.assertEqual((out.exit, out.state, out.reason, out.word), (3, "needs owner", "fix_cap", "fix_cap"))
        self.assertEqual(self.datas(goal)[-1]["cause"], "check_failed")
        self.assertIn("Cause: fix_cap.", self.last_state_entry().checked)

    def test_a_blocked_third_try_keeps_the_blocked_line_at_the_cap(self):
        goal = self.failed_task()
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        for _ in range(gf.MAX_TRIES):
            out = self.fix(goal, [{"steps": [{"hook": DELETE, "exit_if_blocked": 2}], "spend": 1}])
        self.assertEqual((out.state, out.reason), ("needs owner", "fix_cap"))
        checked = self.last_state_entry().checked
        self.assertIn("Cause: fix_cap.", checked)
        self.assertIn("Blocked: rule kiro-no-delete gave No for action type tool_delete_file.", checked)
        self.assertEqual(self.record(goal)[gs.BLOCKED_KEY],
                         {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"})


class Step1EventTests(unittest.TestCase):
    """The `fix_try` event holds a cause, a path and the fixed block words, and nothing else new."""

    def test_make_line_round_trips_cause_path_and_blocked(self):
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        for data in ({"try_n": 2, "result": "failed", "cause": "check_failed"},
                     {"try_n": 2, "result": "failed", "cause": "fix_scope", "path": "rules.yaml"},
                     {"try_n": 2, "result": "failed", "cause": "tool_blocked_by_rule", "blocked": blocked}):
            events, skipped = goallog.read(line("fix_try", data))
            self.assertEqual((skipped, len(events)), ([], 1))
            self.assertEqual(events[0]["data"], data)
            self.assertTrue(goallog.is_real(events[0]))

    def test_make_line_still_rejects_unknown_keys_and_bad_values(self):
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        bad = ({"try_n": 1, "result": "failed", "extra": 1},
               {"try_n": 1, "result": "failed", "cause": "fix_cap"},
               {"try_n": 1, "result": "failed", "cause": "not a cause!"},
               {"try_n": 1, "result": "failed", "cause": "check_failed", "path": "/abs/path"},
               {"try_n": 1, "result": "failed", "cause": "check_failed", "path": "a\nb"},
               {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                "blocked": dict(blocked, answer="Yes")},
               {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                "blocked": dict(blocked, extra="x")})
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                goallog.make_line(1, AT, "fix_try", data)

    def test_try_results_counts_caused_events_and_ignores_unknown_keys(self):
        events = [ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="check_failed"),
                  ev(gf.FIX_TRY_KIND, try_n=2, result="failed", cause="fix_scope", path="rules.yaml"),
                  ev(gf.FIX_TRY_KIND, try_n=3, result="passed"),
                  ev(gf.FIX_TRY_KIND, try_n=4, result="failed", extra=1),
                  ev("check_result", n=1, verdict="fail")]
        self.assertEqual(gf.try_results(events), ["failed", "failed", "passed"])
        self.assertEqual(gf.failed_tries(events), 2)
        self.assertEqual(gf.try_count(events), 3)

    def test_last_cause_reads_the_last_failed_try(self):
        self.assertIsNone(gf.last_cause([]))
        self.assertIsNone(gf.last_cause([ev(gf.FIX_TRY_KIND, try_n=1, result="failed")]))
        self.assertIsNone(gf.last_cause([ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="fix_cap")]))
        events = [ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="check_failed"),
                  ev(gf.FIX_TRY_KIND, try_n=2, result="passed"),
                  ev(gf.FIX_TRY_KIND, try_n=3, result="failed", cause="fix_scope", path="rules.yaml")]
        self.assertEqual(gf.last_cause(events), "fix_scope")


class Step1PublishTests(Publish):
    """A failure after publish merged main records its own cause too."""

    def test_publish_failure_records_the_own_cause(self):
        goal = self.reviewed()
        code, _out, _err = self.publish(goal)
        self.assertEqual(code, 2)
        datas = [e["data"] for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND]
        self.assertEqual(datas, [{"try_n": 1, "result": "failed", "cause": "check_failed"}])


class Step8RepairBuilderTests(unittest.TestCase):
    """Step 8 (2026-12-14): a repair try that starts a builder may take 900 seconds.

    A repair with no builder keeps 120 seconds. The cut off line names the limit that applied. A try cut off by
    the old 120 second limit while its builder ran does not count as the one try of that head, once.
    """

    HEAD = "a" * 40
    OTHER = "b" * 40

    def test_the_builder_limit_is_900_and_the_plain_limit_stays_120(self):
        self.assertEqual(gr.REPAIR_BUILDER_S, 900)
        self.assertEqual(goalloop.REPAIR_BUILDER_S, 900)
        self.assertEqual(goalloop.REPAIR_S, 120)
        self.assertIsNone(gr.time_limit_seconds())

    def test_a_limit_names_its_seconds_and_is_restored_after(self):
        with mock.patch.object(gr, "_clock", return_value=100.0):
            self.assertIsNone(gr.time_limit_seconds())
            with gr.time_limit(120):
                self.assertEqual(gr.time_limit_seconds(), 120)
                self.assertEqual(gr.time_left(), 120.0)
                with gr.time_limit(900):
                    self.assertEqual(gr.time_limit_seconds(), 900)
                self.assertEqual(gr.time_limit_seconds(), 120)
            self.assertIsNone(gr.time_limit_seconds())

    def test_a_started_builder_lengthens_the_limit(self):
        with mock.patch.object(gr, "_clock", return_value=0.0):
            with gr.time_limit(120):
                gr.extend_time_limit(gr.REPAIR_BUILDER_S)
                self.assertEqual(gr.time_limit_seconds(), 900)
                self.assertEqual(gr.time_left(), 900.0)

    def test_extend_is_a_noop_without_a_limit_and_never_shortens(self):
        gr.extend_time_limit(gr.REPAIR_BUILDER_S)
        self.assertIsNone(gr.time_limit_seconds())
        with mock.patch.object(gr, "_clock", return_value=0.0):
            with gr.time_limit(900):
                gr.extend_time_limit(120)
                self.assertEqual(gr.time_limit_seconds(), 900)

    def log(self, *events):
        import tempfile

        tmp = tempfile.mkdtemp()
        path = gs.events_path(tmp, "G-0001", T1)
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = goallog.Writer(path, lambda: 1700000000).open()
        for kind, data in events:
            writer.append(kind, data)
        return tmp

    def tried(self, head):
        return ("main_merge", {"result": "try", "pr": 0, "head": head})

    def asked(self, head):
        return ("main_merge", {"result": "asked", "pr": 0, "head": head})

    def started(self, role="builder"):
        return ("started", {"role": role, "agent": "a", "cap_uu": 1, "pid": 100})

    def stopped(self, reason="repair_time"):
        return ("stopped", {"reason": reason})

    def ctx(self, root):
        import types

        return types.SimpleNamespace(root=root)

    def test_a_builder_cut_off_by_the_old_limit_does_not_count(self):
        root = self.log(self.tried(self.HEAD), self.started(), self.stopped("repair_time"), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), [])

    def test_a_cut_before_the_builder_started_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.stopped("repair_time"), self.started(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), ["try", "asked"])

    def test_a_builder_that_ended_another_way_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.started(), self.stopped("signal"), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), ["try", "asked"])

    def test_a_second_cut_try_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.started(), self.stopped("repair_time"), self.asked(self.HEAD),
                        self.tried(self.HEAD), self.started(), self.stopped("repair_time"), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD),
                         ["try", "asked", "try", "asked"])

    def test_a_cut_try_of_another_head_is_not_mixed_in(self):
        root = self.log(self.tried(self.OTHER), self.started(), self.stopped("repair_time"), self.asked(self.OTHER),
                        self.tried(self.HEAD), self.started(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), ["try", "asked"])
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.OTHER), [])


class Step8BuilderCutoffTests(repair.TwoTaskCi):
    """A CI fix try that starts a builder is cut off after 900 seconds and says so."""

    def test_a_slow_builder_is_cut_off_after_900_seconds_and_counts_no_try(self):
        marker = self.marker()
        self.slow_clock(marker, jump=890.0)  # past the old 120 seconds, inside the builder limit
        spawned = []

        def spawn(*a, **k):
            proc = gr_spawn(*a, **k)
            spawned.append(proc)
            marker.write_text(str(proc.pid))
            return proc

        ctx = self.ctx([{"steps": [{"sleep": 60}], "spend": 1}])
        env = ctx.env()
        gr_spawn = env.spawn
        env.spawn = spawn
        with mock.patch.object(type(ctx), "env", lambda _self: env):
            self.assertEqual(goalloop.run_loop(ctx, self.goal, 1, 2, lambda s: None), 0, self.err)
        self.assertIsNotNone(spawned[0].poll())
        self.assertEqual(self.tries(), [])
        self.assert_still_in_review()
        self.assertEqual(len(self.lines("cut off after 900 seconds")), 1, self.out + self.err)


class Step6PlanTestTests(RunCmdCase):
    """Step 6 (2026-12-15): a fix try may edit a test file that the task's approved plan lists.

    Only the `test` class opens, only for paths in the task's own packet files. A workflow, rules, budget or guard
    path stays closed even when a plan lists it. The merge fix try has no plan scope: a conflicted test file stays
    refused there.
    """

    OWNER_TEXT = ("The class of a path a fix try may not edit or delete (test, workflow, rules, budget, guard), "
                  "or None. The task's two own files are allowed. A test file that the task's approved plan lists "
                  "among its files is allowed. Every other test file, and every workflow, rules, budget and guard "
                  "file, stays closed. A path that is not a plain relative name is `guard`: closed.")

    def test_the_docstring_is_the_owner_approved_guard_text(self):
        self.assertEqual(" ".join(gr.fix_scope_word.__doc__.split()), self.OWNER_TEXT)

    def test_a_planned_test_file_is_open_and_the_rest_stays_closed(self):
        own = gp.own_files("G-0001", T1)
        planned = ["tests/goal/test_piece1.py", "umwayi/piece1.py"]
        cases = (("tests/goal/test_piece1.py", None), ("./tests/goal/test_piece1.py", None),
                 ("tests/goal/test_other.py", "test"), ("umwayi/test_x.py", "test"),
                 ("umwayi/piece1.py", None), ("docs/notes.md", None),
                 ("workflows/fix.yaml", "workflow"), (".github/workflows/ci.yml", "workflow"),
                 ("rules.yaml", "rules"), ("autonomy.yaml", "rules"), ("units.yaml", "budget"),
                 ("agents.yaml", "guard"), ("tools/merge_main.py", "guard"), (own[0], None),
                 ("", "guard"), ("/etc/passwd", "guard"), (None, "guard"))
        for path, word in cases:
            with self.subTest(path=path):
                self.assertEqual(gr.fix_scope_word(path, own, planned), word)

    def test_a_planned_workflow_rules_budget_or_guard_path_stays_closed(self):
        planned = ["workflows/fix.yaml", "rules.yaml", "units.yaml", "agents.yaml"]
        for path, word in (("workflows/fix.yaml", "workflow"), ("rules.yaml", "rules"),
                           ("units.yaml", "budget"), ("agents.yaml", "guard")):
            with self.subTest(path=path):
                self.assertEqual(gr.fix_scope_word(path, (), planned), word)

    def test_a_planned_folder_opens_only_the_tests_under_it(self):
        self.assertIsNone(gr.fix_scope_word("tests/goal/test_new.py", (), ["tests/"]))
        self.assertEqual(gr.fix_scope_word("umwayi/test_x.py", (), ["tests/"]), "test")
        self.assertEqual(gr.fix_scope_word("workflows/fix.yaml", (), ["workflows/"]), "workflow")

    def test_an_unreadable_planned_list_and_a_bad_path_stay_closed(self):
        for planned in (None, 5, [None, 7]):
            with self.subTest(planned=planned):
                self.assertEqual(gr.fix_scope_word("tests/goal/test_x.py", (), planned), "test")
        self.assertEqual(gr.fix_scope_word("/tests/goal/test_x.py", (), ["tests/goal/test_x.py"]), "guard")
        self.assertEqual(gr.fix_scope_word("../tests/goal/test_x.py", (), ["tests/goal/test_x.py"]), "test")

    def scope_try(self, goal, files):
        return self.fix(goal, [{"steps": fix_builder(1, files=files), "spend": 1},
                             {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])

    def test_a_fix_try_may_edit_the_planned_test_file(self):
        goal = self.failed_task()
        out = self.scope_try(goal, {"tests/goal/test_piece1.py": "assert True\n"})
        self.assertEqual((out.state, out.reason, out.word), ("in review", "checked", "in_review"))
        self.assertEqual(self.tries(goal), [(1, "passed")])
        self.assertEqual(self.children.started(), 3)

    def test_a_fix_try_may_not_edit_a_test_file_missing_from_the_plan(self):
        goal = self.failed_task()
        out = self.scope_try(goal, {"tests/goal/test_missing.py": "assert True\n"})
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "fix_scope"))
        self.assertEqual(self.tries(goal), [(1, "failed")])

    def test_the_builder_scope_file_lets_a_planned_test_file_through(self):
        goal = self.failed_task()
        self.make_env([])
        packet = gp.packet_from_dict(self.record(goal)["packet"])
        own = gp.own_files(goal, T1)
        run = gr._FixRun(self.env, goal, T1)
        run.worktree = str(self.root)
        doc = scope.load(run.write_scope("builder", "claude-code", packet.files, own))
        self.assertIn("tests/goal/test_piece1.py", doc["files"])
        self.assertFalse(scope.violates(doc, {"type": "tool_write", "path": "tests/goal/test_piece1.py"}))
        self.assertTrue(scope.violates(doc, {"type": "tool_write", "path": "tests/goal/test_missing.py"}))

    def make_test_only_plan(self):
        tasks = [{"goal": "Write only the missing test for the piece now.", "context": [],
                  "checks": ["The new test passes."], "size": 40, "files": ["tests/goal/test_only.py"]}]
        goal = self.started()
        gs.record_plan(self.root, goal, gp.parse_plan(json.dumps({"tasks": tasks}).encode()),
                       "claude-guide", when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                        model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100, keep=None, per_day=500,
                        when=self.when, now=self.clock())
        return goal

    def test_a_test_only_plan_lets_the_fix_edit_its_test_files(self):
        goal = self.make_test_only_plan()
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(files={"tests/goal/test_only.py": "x = 1\n"}),
                                       "spend": 2}, {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual((out.state, out.reason), ("failed", "tests"))
        out = self.fix(goal, [{"steps": fix_builder(1, files={"tests/goal/test_only.py": "x = 2\n"}), "spend": 1},
                              {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual((out.state, out.reason, out.word), ("in review", "checked", "in_review"))
        self.assertEqual(self.tries(goal), [(1, "passed")])
        self.make_env([])
        run = gr._FixRun(self.env, goal, T1)
        run.worktree = str(self.root)
        packet = gp.packet_from_dict(self.record(goal)["packet"])
        doc = scope.load(run.write_scope("builder", "claude-code", packet.files, gp.own_files(goal, T1)))
        self.assertFalse(scope.violates(doc, {"type": "tool_write", "path": "tests/goal/test_only.py"}))


class Step7ChainLineTests(unittest.TestCase):
    """Step 7 (2026-12-15): the builder is told that a chained shell command is refused.

    The owner's exact line sits once in the builder prompt and once in the fix builder prompt, with the other fixed
    builder rules. The `builder-no-chain` rule itself is unchanged. The merge fix prompt is unchanged.
    """

    OWNER_LINE = ("A shell command with a pipe, a chain, a redirect or a substitution is refused. Run one command at a "
                  "time. To search, use the search tool, not `rg` or `grep` with a pipe.")
    PACKET = types.SimpleNamespace(goal="Do the thing.", checks=("It works.",),
                                   files=("umwayi/a.py",), context=())

    def flat(self, text):
        return " ".join(text.split())

    def builder_text(self):
        return self.flat(gr.builder_prompt(self.PACKET, "G-0001", T1, "umwayi/g-0001-t-01", "2026-12-08", "N"))

    def fix_text(self, fix=None):
        return self.flat(gr.fix_builder_prompt(self.PACKET, {"try_n": 1} if fix is None else fix, "G-0001", T1,
                                               "umwayi/g-0001-t-01", "2026-12-08", "N"))

    def test_the_owner_line_is_the_constant_word_for_word(self):
        self.assertEqual(gr.BUILDER_NO_CHAIN, self.OWNER_LINE)

    def test_the_builder_prompt_holds_the_owner_line_once(self):
        self.assertEqual(self.builder_text().count(self.OWNER_LINE), 1)

    def test_the_fix_builder_prompt_holds_the_owner_line_once(self):
        self.assertEqual(self.fix_text().count(self.OWNER_LINE), 1)

    def test_the_open_case_prompt_holds_the_line_once_too(self):
        self.assertEqual(self.fix_text({"try_n": 2, "panel": ["tests_missing"]}).count(self.OWNER_LINE), 1)

    def test_the_line_sits_with_the_other_fixed_builder_rules(self):
        for text in (self.builder_text(), self.fix_text()):
            with self.subTest(text=text[:40]):
                self.assertLess(text.index("Run one shell command at a time"), text.index(self.OWNER_LINE))
                self.assertLess(text.index(self.OWNER_LINE), text.index("Write no em dash."))
                self.assertLess(text.index("Write no em dash."), text.index("Nonce: N"))
                self.assertNotIn("\u2014", text)


class Step6FollowUpPromptTests(unittest.TestCase):
    """Follow-up (2026-12-15): the fix builder prompt says a listed test file may be changed.

    Step 6 opened a test file the task's packet files name, but the prompt still said no test file may be touched. Now
    the closed sentence names the list of files above as changeable and still closes every other test file and every
    workflow, rules, budget and guard file. The merge fix prompt never held the sentence and is unchanged.
    """

    PACKET = types.SimpleNamespace(goal="Do the thing.", checks=("It works.",),
                                   files=("umwayi/a.py", "tests/goal/test_a.py"), context=())

    def flat(self, text):
        return " ".join(text.split())

    def fix_text(self, fix=None):
        return self.flat(gr.fix_builder_prompt(self.PACKET, {"try_n": 1} if fix is None else fix, "G-0001", T1,
                                               "umwayi/g-0001-t-01", "2026-12-08", "N"))

    def test_the_fix_prompt_says_a_listed_test_file_may_be_changed(self):
        text = self.fix_text()
        self.assertIn("A test file named in the list of files above may be changed.", text)
        self.assertNotIn("Do not edit or delete a test, a workflow", text)

    def test_the_sentence_still_closes_every_other_test_and_each_guarded_class(self):
        text = self.fix_text()
        self.assertIn("Do not edit or delete any other test file, a workflow, a rules file, a budget file or a guard "
                      "file", text)

    def test_the_sentence_matches_the_gate_for_the_listed_files(self):
        own = gp.own_files("G-0001", T1)
        for path in self.PACKET.files:
            with self.subTest(path=path):
                self.assertIsNone(gr.fix_scope_word(path, own, self.PACKET.files))

    def test_the_open_case_sentence_is_unchanged(self):
        text = self.fix_text({"try_n": 2, "panel": ["tests_missing"]})
        self.assertIn("You may add a new test file, or add lines to a test file.", text)

    def test_the_merge_prompt_holds_neither_sentence(self):
        merge = self.flat(gr.merge_builder_prompt(self.PACKET, ["umwayi/a.py"], [], "G-0001", T1,
                                                  "umwayi/g-0001-t-01", "N"))
        self.assertNotIn("may be changed", merge)
        self.assertNotIn("Do not edit or delete", merge)


if __name__ == "__main__":
    unittest.main()
