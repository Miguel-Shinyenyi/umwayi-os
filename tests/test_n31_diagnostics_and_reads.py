"""N31 (Q-1914, Q-1923, Q-1924). Fixtures of three faults seen in the e2e56 log.

Q-1914: `publish_kept_satisfied` returned False for G-M0207 T-01 and no line said which condition failed. Now one line names the first failing
condition (cause word and value), once per task and cause.
Q-1923: the `Draw at start:` line named no cause; the task `roles` record and `goal show` still showed the seat of the approval after the start drew
another; and an OpenCode permission request that was refused (`acp_permission` entry) was not in the refusal count of Q-1911.
Q-1924: `_Run.watch` read and parsed the whole logbook every 15 s for each builder; `_slot_wait_holder` asked GitHub once per failed task.
Real functions run on fixtures: a planted git repo, a real logbook in a temporary folder, a real goal root; no helper, no network."""
from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.test_n12_already_done_allowance import PlainGit, git
from tests.test_n26_slot_wait_and_refusal import Clock, FREE, entry
from umwayi import goalloop as lp, goalrun as gr, goalstate as gs, logbook, roleseats


class KeptNo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wt = Path(os.path.realpath(tmp.name)) / "wt"
        self.wt.mkdir()
        git(self.wt, "init", "-q", "-b", "main")
        (self.wt / "a.py").write_text("one\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "base")
        self.base = git(self.wt, "rev-parse", "HEAD").strip()
        (self.wt / "b.py").write_text("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "an earlier try's work")
        self.said = []
        gr._SAID_KEPT.clear()
        self.run = NS(goal="G-M0207", task="T-01", fix_started=True, own=(), t={"base": self.base}, say=self.said.append,
                      claim_untrusted=lambda: False, satisfied_on_main=lambda: False)
        self.run.kept_no = lambda cause, value: gr._Run.kept_no(self.run, cause, value)

    def go(self):
        with mock.patch.object(gr, "GIT", PlainGit()):
            return gr._Run.publish_kept_satisfied(self.run, gr.GIT, self.wt, "/r")

    def one_line(self, cause, value_part):
        self.assertFalse(self.go())
        lines = [s for s in self.said if "not published as already satisfied" in s]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn(f"(cause: {cause}; value: ", lines[0])
        self.assertIn(value_part, lines[0])
        self.assertFalse(self.go())  # a second ask for the same task and cause says nothing more
        self.assertEqual(len([s for s in self.said if "not published as already satisfied" in s]), 1)

    def test_a_first_build_names_not_a_fix_try(self):
        self.run.fix_started = False
        self.one_line("not_a_fix_try", "first build")

    def test_an_untrusted_claim_names_claim_untrusted(self):
        self.run.claim_untrusted = lambda: True
        self.one_line("claim_untrusted", "failed this task last")

    def test_files_on_main_name_on_main(self):
        self.run.satisfied_on_main = lambda: True
        self.one_line("on_main", "closes the task")

    def test_no_base_names_no_base(self):
        self.run.t = {}
        self.one_line("no_base", "no base commit")

    def test_no_commit_past_the_base_names_count_ahead_and_the_value(self):
        self.run.t = {"base": git(self.wt, "rev-parse", "HEAD").strip()}
        self.one_line("count_ahead", "0 commits past the base")

    def test_a_dirty_tree_names_tree_not_clean(self):
        (self.wt / "c.py").write_text("loose\n")
        self.one_line("tree_not_clean", "1 changed paths")

    def test_a_missing_own_file_names_it(self):
        self.run.own = ("docs/own.md",)
        self.one_line("own_file_missing", "docs/own.md")

    def test_a_fault_names_error(self):
        self.run.t = None
        with mock.patch.object(gr, "GIT", PlainGit()), mock.patch.object(PlainGit, "count_ahead", side_effect=RuntimeError("x")):
            self.assertFalse(gr._Run.publish_kept_satisfied(self.run, gr.GIT, self.wt, "/r"))
        self.run.t = {"base": self.base}
        with mock.patch.object(gr, "GIT", PlainGit()), mock.patch.object(PlainGit, "count_ahead", side_effect=RuntimeError("x")):
            self.assertFalse(gr._Run.publish_kept_satisfied(self.run, gr.GIT, self.wt, "/r"))
        self.assertTrue(any("(cause: error; value: RuntimeError)" in s for s in self.said), self.said)

    def test_a_kept_branch_that_passes_says_no_such_line(self):
        self.assertTrue(self.go())
        self.assertFalse([s for s in self.said if "not published as already satisfied" in s])

    def test_each_cause_is_said_once_even_in_turn(self):
        self.run.fix_started = False
        self.assertFalse(self.go())
        self.run.fix_started = True
        self.run.claim_untrusted = lambda: True
        self.assertFalse(self.go())
        self.run.fix_started = False
        self.assertFalse(self.go())
        self.assertEqual(len(self.said), 2)


class Cause(unittest.TestCase):
    """The cause word of the start redraw line, one fixture per word."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n31-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.rows = [NS(name="u-drawn", platform="codex", provider=None, writes=True, read_only=False, aliases=(), models=(), model="m", kinds=None,
                        timeout_minutes=120),
                     NS(name="u-next", platform="opencode", provider=None, writes=True, read_only=False, aliases=(), models=(), model="m", kinds=None,
                        timeout_minutes=120)]

    def cause(self, patches=(), size=None, env=None, reads=True):
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch("umwayi.agents.load", return_value=self.rows))
            stack.enter_context(mock.patch("umwayi.datarule.reads_user_text", return_value=reads))
            stack.enter_context(mock.patch.dict("os.environ", env or {}))
            for target, name, value in patches:
                stack.enter_context(mock.patch.object(target, name, return_value=value))
            return gr.start_cause(self.root, "builder", "u-drawn", 1_800_000_000, size=size)

    def test_limit(self):
        self.assertEqual(self.cause([(roleseats, "out_today", {"u-drawn"})]), "limit")
        self.assertEqual(self.cause([(roleseats, "out_today", set()), (roleseats, "platform_limited", {"u-drawn"})]), "limit")

    def test_bench(self):
        self.assertEqual(self.cause([(roleseats, "draw_gone", {"u-drawn"})]), "bench")

    def test_off(self):
        self.assertEqual(self.cause(env={"UMWAYI_CLI_CODEX": "0"}), "off")

    def test_probe(self):
        from umwayi import probecount
        self.assertEqual(self.cause([(probecount, "not_working", True)]), "probe")

    def test_timeout(self):
        self.assertEqual(self.cause(size=400), "timeout")  # 400 min task, 120 min timeout

    def test_refused_rule(self):
        self.assertEqual(self.cause(reads=False), "refused_rule")

    def test_not_free_when_no_cause_is_found(self):
        self.assertEqual(self.cause(), "not_free")

    def test_the_redraw_line_names_the_cause(self):
        said = []
        run = NS(root=self.root, goal="G-M0207", task="T-01", say=said.append, env=NS(now=lambda: 1_800_000_000), canon=lambda n: n,
                 g={"builder": "u-drawn", "tester": "u-tester", "guide": "u-guide"}, packet=NS(size=2), agent_of=lambda role: "u-drawn", START_REDRAW=True)
        getattr(gr, "_SAID_START", set()).clear()
        with mock.patch("umwayi.agents.load", return_value=self.rows), mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.dict("os.environ", {"UMWAYI_CLI_CODEX": "0"}), mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda root, kind, names, helper_of: list(names)), \
                mock.patch.object(gr._Run, "record_redraw", return_value=True) as rec:
            got = gr._Run.redraw_at_start(run, "builder", "u-drawn")
        self.assertEqual(got, "u-next")
        self.assertIn("is not free now (cause: off).", said[0])
        rec.assert_called_once_with(run, "builder", "u-drawn", "u-next")


class Record(cs.CmdCase):
    """The task record and `goal show` after a redraw."""

    def stub(self, goal):
        run = NS(root=self.root, goal=goal, task="T-01", t=None)
        run.locked = contextlib.nullcontext
        return run

    def test_the_new_seat_is_written_and_both_seats_are_shown(self):
        goal = self.g_approved(1)
        run = self.stub(goal)
        self.assertTrue(gr._Run.record_redraw(run, "builder", "claude-build", "claude-new"))
        t = gs.read_task(self.root, goal, "T-01")
        g = gs.read_goal(self.root, goal)
        self.assertEqual(gs.task_roles(g, t)["builder"], "claude-new")  # old code: the roles record still says claude-build
        self.assertEqual(t["redrawn"], {"builder": ["claude-build", "claude-new"]})
        self.assertEqual(run.t["roles"]["builder"], "claude-new")
        self.out.clear()
        self.assertEqual(self.call("show", goal), 0, self.err)
        text = "\n".join(self.out)
        self.assertIn("Seats: builder now claude-new (drawn at approval claude-build)", text)

    def test_a_second_redraw_keeps_the_seat_of_the_approval(self):
        goal = self.g_approved(1)
        run = self.stub(goal)
        gr._Run.record_redraw(run, "builder", "claude-build", "claude-new")
        gr._Run.record_redraw(run, "builder", "claude-new", "claude-more")
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["redrawn"], {"builder": ["claude-build", "claude-more"]})

    def test_a_guide_pair_is_kept_without_a_roles_record(self):
        goal = self.g_approved(1)
        run = self.stub(goal)
        self.assertTrue(gr._Run.record_redraw(run, "guide", "claude-guide", "claude-guide2"))
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["redrawn"], {"guide": ["claude-guide", "claude-guide2"]})
        self.assertNotIn("roles", t)

    def test_a_tester_equal_to_the_builder_is_not_recorded(self):
        goal = self.g_approved(1)
        run = self.stub(goal)
        self.assertFalse(gr._Run.record_redraw(run, "tester", "kiro-test", "claude-build"))
        self.assertNotIn("redrawn", gs.read_task(self.root, goal, "T-01"))

    def test_a_task_that_kept_its_seats_shows_no_seat_line(self):
        goal = self.g_approved(1)
        self.out.clear()
        self.call("show", goal)
        self.assertNotIn("Seats:", "\n".join(self.out))


def perm(answer="No", rule="oc-perm-ask"):
    head = f"Rule {rule} gave"
    return NS(source="umwayi check", added=f"{head} {answer}; action type: acp_permission; kind: execute; tool: shell", checked="")


class PermissionRefusals(unittest.TestCase):
    def test_a_refused_permission_request_counts_with_the_refused_tool_calls(self):
        rows = [perm(), perm(), perm()]
        self.assertEqual(gr.refusal_calls(rows, 0), {("No", "acp_permission", "", "oc-perm-ask"): 3})  # old code: {}
        got = gr.repeated_refusal("r", 0, entries=rows)
        self.assertEqual(got[1], 3)
        self.assertIn("acp_permission by rule oc-perm-ask", got[0])

    def test_two_are_not_enough_and_a_yes_is_no_refusal(self):
        self.assertIsNone(gr.repeated_refusal("r", 0, entries=[perm(), perm(), perm("Yes")]))

    def test_a_tool_refusal_still_counts_as_before(self):
        self.assertEqual(gr.refusal_calls([entry()], 0), {("Ask me first", "tool_shell", "git", "none"): 1})


class Counting:
    """A logbook that counts how it is read: the `read_checked` calls (full reads)."""

    def __init__(self):
        self.full = 0
        self.real_read = logbook.read_checked

    def read_checked(self, root):
        self.full += 1
        return self.real_read(root)


def add(root, i, text="No rule gave Ask me first; action type: tool_shell; command word: git"):
    logbook.append(root, logbook.Entry("2026-12-29", "umwayi check", text, f"call {i}", "nothing"))


class Reads(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n31-log-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.count = Counting()

    def patched(self):
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(logbook, "read_checked", self.count.read_checked))
        return stack

    def test_the_full_read_happens_once_and_later_reads_take_only_new_rows(self):
        for i in range(50):
            add(self.root, i)
        tail = gr.LogTail(self.root)
        with self.patched():
            self.assertEqual(len(tail.read()), 50)
            self.assertEqual(len(tail.read()), 50)  # nothing written: the same rows, no read
            add(self.root, 50)
            add(self.root, 51)
            self.assertEqual(len(tail.read()), 52)
            add(self.root, 52)
            self.assertEqual(len(tail.read()), 53)
        self.assertEqual(self.count.full, 1, "old code: one full read per poll")
        self.assertEqual((tail.full, tail.same, tail.tail), (1, 1, 2))

    def test_the_rows_equal_a_full_read_after_every_append(self):
        add(self.root, 0)
        tail = gr.LogTail(self.root)
        for i in range(1, 6):
            self.assertEqual(tail.read(), logbook.read_checked(self.root))
            add(self.root, i)
        self.assertEqual(tail.read(), logbook.read_checked(self.root))
        self.assertEqual(tail.full, 1)

    def test_a_rewritten_file_is_read_in_full_again(self):
        for i in range(3):
            add(self.root, i)
        tail = gr.LogTail(self.root)
        tail.read()
        shutil.rmtree(self.root)
        self.root.mkdir()
        for i in range(5):
            add(self.root, 100 + i)
        self.assertEqual([e.checked for e in tail.read()], [f"call {100 + i}" for i in range(5)])
        self.assertEqual(tail.full, 2)

    def test_no_logbook_file_reads_through_the_checked_reader_each_time(self):
        tail = gr.LogTail(self.root)
        with self.patched():
            self.assertEqual(tail.read(), [])
            self.assertEqual(tail.read(), [])
        self.assertEqual(self.count.full, 2)

    def test_a_logbook_that_fails_its_check_raises_as_before(self):
        add(self.root, 0)
        tail = gr.LogTail(self.root)
        tail.read()
        p = self.root / logbook.LOGBOOK_NAME
        p.write_bytes(p.read_bytes().replace(b"call 0", b"call 9"))  # same size, other bytes
        os.utime(p, ns=(1, 1))
        with self.assertRaises(Exception):
            tail.read()

    def watch(self, appends):
        """The real `_Run.watch` on a fake clock and a real logbook that grows with the clock; (why, seconds, full reads, polls)."""
        clock = Clock()
        run = gr._Run.__new__(gr._Run)
        run.env, run.root, run.goal, run.task = clock, self.root, "G-0001", "T-01"
        proc = mock.Mock(pid=1)
        proc.poll = lambda: 0 if clock.t > 400 else (-15 if run.__dict__.get("stopped") else None)
        run.events = lambda: mock.MagicMock()
        run.goal_stopped = lambda: False
        run.sibling_ended = lambda: False
        run.agy_builder = lambda: False
        run.stop_child = lambda p: run.__dict__.update(stopped=True)
        reader = mock.Mock(done=mock.Mock(wait=lambda t: True))
        reader.queue.get_nowait.side_effect = __import__("queue").Empty
        reader.take_counts = lambda c: ((0, 0, 0), (0, 0, 0))
        done = []
        real_sleep = clock.sleep

        def sleep(s):
            real_sleep(s)
            if appends and clock.t // 10 > len(done) and len(done) < appends:
                done.append(1)
                add(self.root, len(done))

        clock.sleep = sleep
        with self.patched(), mock.patch.object(logbook, "WritableWatch", return_value=mock.Mock(check=lambda *a: False)), \
                mock.patch.object(gr.kill, "stopped", return_value=False), mock.patch.object(gr, "_time_up", return_value=False), \
                mock.patch.object(gr.gw, "judge", return_value=None):
            why = run.watch("builder", proc, reader, None, mark=0)
        return why, clock.t

    def test_the_watch_ends_the_run_on_repeated_refusals_with_one_full_read_and_the_end_check(self):
        add(self.root, 0, "Rule x gave No; action type: acp_permission")  # a first row so the file exists
        why, t = self.watch(appends=5)
        self.assertEqual(why, "refused_again")  # the same end as with a full read at every poll
        self.assertLess(t, 400)
        self.assertEqual(self.count.full, 2, "old code: one full read at each of the polls; n55: the first read and the check at the end of the run")

    def test_the_watch_without_refusals_runs_on_and_reads_once(self):
        add(self.root, 0, "Agent started")
        why, _t = self.watch(appends=0)
        self.assertIsNone(why)
        self.assertLessEqual(self.count.full, 3)  # n55 (N1): the first read, one every 20 polls (a 400 s watch is 26 polls), and the check at the end
        self.assertGreaterEqual(self.count.full, 2)


class SlotList(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="n31-")
        self.addCleanup(shutil.rmtree, self.root, True)

    def records(self):
        return [{"id": f"T-0{i}", "state": "failed", "branch": f"umwayi/G-0001-T-0{i}", "base": "a" * 40, "tip": "b" * 40} for i in (1, 2, 3)]

    def test_one_pass_asks_for_the_pull_request_list_once(self):
        said = []
        ctx = mock.Mock(root=self.root)
        st = mock.Mock(held=set(), busy={}, passes=1, idle=False, nostart=set())
        st.note = lambda c, line: said.append(line)
        st.note_once = lambda c, key, line: said.append((key, line))
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=self.records()), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                mock.patch.object(lp, "build_may_start", return_value=True), mock.patch.object(lp.gs, "task_free", return_value=True), \
                mock.patch.object(lp.gs, "list_goals", return_value=["G-0001"]), \
                mock.patch.object(lp.gl, "_events", return_value=([FREE], None)), mock.patch.object(lp.gl, "fix_run"), \
                mock.patch.object(lp.gr, "worktrees_full", return_value=False), mock.patch.object(lp.gl, "close_satisfied", return_value=False), \
                mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), mock.patch.object(lp.goalpr, "own_number", return_value=None), \
                mock.patch.object(lp.goalpr, "open_split", return_value=([606], [])) as split, \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)):
            lp._retry_failed(ctx, lp.ALL, st)
            self.assertEqual(split.call_count, 1, "old code: one list read for each of the three failed tasks")
            slot_lines = [s for s in said if isinstance(s, tuple) and s[0][0] == "slot_wait"]
            self.assertEqual(len(slot_lines), 3, "each task still waits and says its line")
            lp._retry_failed(ctx, lp.ALL, st)  # the next pass asks again: a new list
            self.assertEqual(split.call_count, 2)

    def test_the_memo_does_not_change_the_answer(self):
        ctx = mock.Mock(root=self.root)
        with mock.patch.object(lp.gl, "_events", return_value=([FREE], None)), mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)), mock.patch.object(lp.goalpr, "own_number", return_value=None), \
                mock.patch.object(lp.goalpr, "open_split", return_value=([606], [])) as split:
            rec = self.records()[0]
            alone = lp._slot_wait_holder(ctx, "G-0001", rec)
            memo = {}
            first = lp._slot_wait_holder(ctx, "G-0001", rec, memo)
            second = lp._slot_wait_holder(ctx, "G-0001", rec, memo)
        self.assertEqual(alone, first)
        self.assertEqual(first, second)
        self.assertEqual(split.call_count, 2)  # one without a memo, one for the two with it

    def test_an_unreadable_list_is_remembered_as_unreadable(self):
        ctx = mock.Mock(root=self.root)
        with mock.patch.object(lp.gl, "_events", return_value=([FREE], None)), mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)), mock.patch.object(lp.goalpr, "open_split", return_value=None) as split:
            memo = {}
            for rec in self.records():
                self.assertIsNone(lp._slot_wait_holder(ctx, "G-0001", rec, memo))
        self.assertEqual(split.call_count, 1)


if __name__ == "__main__":
    unittest.main()
