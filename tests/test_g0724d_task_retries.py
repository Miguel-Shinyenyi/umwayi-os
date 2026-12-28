"""G-0724d (e2e49: Q-1817 to Q-1819, Q-1828): the task run and its retries. One test for each item, on a planted tree or a real file lock."""
from __future__ import annotations

import contextlib
import fcntl
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goal as gl, goalcommit, goalfix, goalgit as gg, goalloop, goalpatch, goalpacket as gp, goalrun as gr, goalstate as gs


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout


def repo(path):
    Path(path).mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    (Path(path) / "a.py").write_text("one\ntwo\nthree\nfour\nfive\nsix\nseven\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "base")


class Q1817StalePatchFile(unittest.TestCase):
    """The saved changes put back only files that the task lists and whose content is still the patch base; the rest is named in one line."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(os.path.realpath(self._tmp.name))
        self.wt = self.base / "wt"
        repo(self.wt)
        (self.wt / "a.py").write_text("one\nTWO\nthree\nfour\nfive\nsix\nseven\n")  # the failed try's change
        (self.base / "T-01.outside.patch").write_text(git(self.wt, "diff", "--binary"))
        git(self.wt, "checkout", "-q", "--", "a.py")
        # main moved on: another pull request changed a line far from the hunk
        (self.wt / "a.py").write_text("one\ntwo\nthree\nfour\nfive\nsix\nSEVEN\n")
        git(self.wt, "commit", "-q", "-am", "main moved")

    def test_a_file_that_main_changed_since_the_patch_base_is_not_restored_and_is_named(self):
        run = types.SimpleNamespace(outside_patch="T-01.outside.patch", worktree=str(self.wt), packet=types.SimpleNamespace(files=["a.py"]), own=(),
                                    root=self.base, goal="G-1", task="T-01", said=[], keep_why=lambda lines: None, refused_file=gr._FixRun.refused_file)
        run.say = run.said.append
        with mock.patch.object(gs, "goal_dir", return_value=self.base):
            gr._FixRun.reuse_outside_patch(run)
        self.assertEqual((self.wt / "a.py").read_text(), "one\ntwo\nthree\nfour\nfive\nsix\nSEVEN\n", "main's newer content stays")
        self.assertIn(f"Goal G-1 task T-01: not restored from T-01.outside.patch: a.py ({goalpatch.CAUSE_STALE}).", run.said)

    def test_a_file_at_the_patch_base_is_still_restored(self):
        git(self.wt, "reset", "-q", "--hard", "HEAD~1")
        skipped = []
        n, why = goalpatch.reuse(self.base / "T-01.outside.patch", self.wt, lambda rel: True, skipped)
        self.assertEqual((n, why, skipped), (1, None, []))
        self.assertIn("TWO", (self.wt / "a.py").read_text())


class Q1818AlreadyDone(unittest.TestCase):
    def test_a_satisfied_task_on_main_is_closed_at_the_first_end_not_after_three_free_restarts(self):
        run = object.__new__(gr._FixRun)
        run.goal, run.task = "G-1", "T-01"
        said, events = [], []
        run.say, run.record_event = said.append, lambda *a, **k: events.append(a)
        run.free_restart_streak, run.satisfied_on_main = (lambda: 0), (lambda: True)
        o = types.SimpleNamespace(word="already_done")
        self.assertIs(gr._FixRun.bound_free_restart(run, o), o)
        self.assertEqual(events, [], "no free restart was recorded")
        self.assertTrue(any("already satisfied on main" in s for s in said), said)

    def test_the_loop_closes_a_satisfied_task_before_the_fix_cap_or_a_hold_can_fail_it(self):
        st = types.SimpleNamespace(held=set(), nostart=set(), busy={}, passes=0, notes=[])
        st.note_once = lambda ctx, key, line: st.notes.append(line)
        st.note = lambda ctx, line: st.notes.append(line)
        task = {"id": "T-01", "state": "failed", "reason": "empty"}
        ctx = types.SimpleNamespace(root=Path("."), say=lambda line: None)
        closed = []
        with mock.patch.object(goalloop.gs, "list_goals", return_value=["G-1"]), \
                mock.patch.object(goalloop, "_tasks_of_open_goal", return_value=[task]), \
                mock.patch.object(goalloop, "_holds_pull_request", return_value=False), \
                mock.patch.object(goalloop.gl, "_events", return_value=([], None)), \
                mock.patch.object(goalfix, "failed_tries", return_value=goalfix.MAX_TRIES), \
                mock.patch.object(goalloop.gs, "task_free", return_value=True), \
                mock.patch.object(goalloop.gl, "close_satisfied", side_effect=lambda c, g, t: closed.append((g, t)) or True):
            goalloop._retry_failed_claimed(ctx, "G-1", st, contextlib.ExitStack())
        self.assertEqual(closed, [("G-1", "T-01")])
        self.assertEqual(st.notes, [], "no cap line: the task was closed")


class PlainGit:
    """The three reads of `goalrun.GIT` on a planted repo (the real one only takes a worktree umwayi made under its own root)."""

    def head(self, root, path):
        return git(path, "rev-parse", "HEAD").strip()

    def count_ahead(self, root, path, base):
        return int(git(path, "rev-list", "--count", f"{base}..HEAD"))

    def status(self, root, path):
        return [line for line in git(path, "status", "--porcelain").splitlines() if line]

    def changed(self, root, path, base):
        return [tuple(line.split("\t", 1)) for line in git(path, "diff", "--name-status", base, "HEAD").splitlines()]


class Q1819ReadOnceMore(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(gr, "GIT", PlainGit())
        patcher.start()
        self.addCleanup(patcher.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.wt = Path(os.path.realpath(self._tmp.name)) / "wt"
        repo(self.wt)
        self.base = git(self.wt, "rev-parse", "HEAD").strip()

    def run_of(self, files=("a.py",)):
        run = object.__new__(gr._FixRun)
        run.goal, run.task, run.own, run.base = "G-1", "T-01", (), self.base
        run.root, run.worktree, run.packet = self.wt, str(self.wt), types.SimpleNamespace(files=list(files))
        run.said = []
        run.say = run.said.append
        return run

    def commit(self, name="a.py"):
        (self.wt / name).write_text("changed\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "work")

    def test_an_unreadable_answer_with_a_clean_commit_in_scope_is_read_once_more_and_says_so(self):
        self.commit()
        run = self.run_of()
        self.assertTrue(gr._FixRun.reread_wanted(run, "json"))
        self.assertEqual(len(run.said), 1)
        self.assertIn("read from the worktree once more", run.said[0])
        self.assertFalse(gr._FixRun.reread_wanted(run, "json"), "once")

    def test_no_commit_a_dirty_tree_or_a_file_outside_the_task_ends_as_before(self):
        run = self.run_of()
        self.assertFalse(gr._FixRun.reread_wanted(run, "json"))  # no commit
        self.commit()
        (self.wt / "dirty.txt").write_text("x\n")
        self.assertFalse(gr._FixRun.reread_wanted(self.run_of(), "json"))  # dirty
        (self.wt / "dirty.txt").unlink()
        self.assertFalse(gr._FixRun.reread_wanted(self.run_of(files=("b.py",)), "json"))  # a.py is outside the task
        self.assertEqual(run.said, [])


class Q1828OneStartGate(unittest.TestCase):
    def test_a_second_start_of_the_same_task_starts_nothing_and_says_the_line_once(self):
        with tempfile.TemporaryDirectory() as d:
            notes = []
            st = types.SimpleNamespace(idle=False, seen=set())
            st.note_once = lambda ctx, key, line: None if key in st.seen else (st.seen.add(key), notes.append(line))
            ctx = types.SimpleNamespace(root=d)
            with goalloop._start_gate(ctx, st, "G-M0175", "T-01") as first:
                self.assertTrue(first)
                with goalloop._start_gate(ctx, st, "G-M0175", "T-01") as second, goalloop._start_gate(ctx, st, "G-M0175", "T-01") as third:
                    self.assertFalse(second)
                    self.assertFalse(third)
            self.assertEqual(notes, ["Loop: goal G-M0175 task T-01 did not start: blocked by: lock (held by another run of goal G-M0175 task T-01)."])
            self.assertTrue(st.idle)
            with goalloop._start_gate(ctx, st, "G-M0175", "T-01") as again:
                self.assertTrue(again, "the gate opens when the first run ended")


class Q1817MainWorkMergedIntoTheBranch(unittest.TestCase):
    """e2e49 06:46:15Z: the files PR 590 merged into main read as the builder's, and the take-out sent them back to the base."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.wt = Path(os.path.realpath(self._tmp.name)) / "wt"
        repo(self.wt)
        (self.wt / "status.md").write_text("part of 590\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "base with status part")
        self.base = git(self.wt, "rev-parse", "HEAD").strip()
        git(self.wt, "checkout", "-q", "-b", "umwayi/g-m0171-t-01")
        git(self.wt, "checkout", "-q", "main")  # main moves on: a pull request merges
        (self.wt / "status.md").write_text("part of 590, newer\n")
        (self.wt / "enforce.md").write_text("design\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "Merge pull request #590")
        git(self.wt, "checkout", "-q", "umwayi/g-m0171-t-01")
        (self.wt / "mine.py").write_text("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "builder work")
        git(self.wt, "merge", "-q", "--no-edit", "main")  # tools.merge_main
        for patcher in (mock.patch.object(gg, "check_path", side_effect=lambda root, worktree, **kw: str(worktree)), mock.patch.object(gr, "GIT", PlainGit())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_scope_diff_leaves_out_what_main_changed_and_the_branch_holds_as_main_has_it(self):
        run = object.__new__(gr._FixRun)
        run.base, run.resume_tip = self.base, None
        names = sorted(p for _c, p in gr._FixRun.scope_diff(run, gr.GIT, self.wt, self.wt))
        self.assertEqual(names, ["mine.py"])

    def test_a_file_the_builder_changed_on_top_of_main_stays_in_the_scope_diff(self):
        (self.wt / "status.md").write_text("builder rewrote it\n")
        git(self.wt, "commit", "-q", "-am", "builder touches status")
        run = object.__new__(gr._FixRun)
        run.base, run.resume_tip = self.base, None
        names = sorted(p for _c, p in gr._FixRun.scope_diff(run, gr.GIT, self.wt, self.wt))
        self.assertEqual(names, ["mine.py", "status.md"])

    def test_a_take_out_restores_main_content_never_the_old_base(self):
        (self.wt / "status.md").write_text("builder rewrote it\n")
        git(self.wt, "commit", "-q", "-am", "builder touches status")
        self.assertTrue(goalcommit.revert_paths(self.wt, str(self.wt), "umwayi/g-m0171-t-01", self.base, [("M", "status.md")]))
        self.assertEqual((self.wt / "status.md").read_text(), "part of 590, newer\n")

    def test_the_gate_names_a_file_the_branch_deletes_that_main_changed_after_the_base(self):
        head = git(self.wt, "rev-parse", "HEAD").strip()
        self.assertEqual(goalcommit.reverted_main_work(self.wt, str(self.wt), self.base, head), [])
        git(self.wt, "rm", "-q", "status.md")
        git(self.wt, "commit", "-q", "-m", "delete the status part")
        found = goalcommit.reverted_main_work(self.wt, str(self.wt), self.base, git(self.wt, "rev-parse", "HEAD").strip())
        self.assertEqual([p for p, _why in found], ["status.md"])
        self.assertIn("Merge pull request #590", found[0][1])

    def test_the_gate_ends_the_task_with_one_fixed_line(self):
        git(self.wt, "rm", "-q", "status.md")
        git(self.wt, "commit", "-q", "-m", "delete the status part")
        run = object.__new__(gr._FixRun)
        run.goal, run.task, run.base, run.worktree, run.root, run.ci_head = "G-1", "T-01", self.base, str(self.wt), self.wt, None
        said = []
        run.say, run.keep_why = said.append, lambda lines: None
        run.finish = lambda word, **kw: (_ for _ in ()).throw(RuntimeError(word))
        with self.assertRaises(RuntimeError) as cm:
            gr._FixRun.main_revert_gate(run)
        self.assertEqual(str(cm.exception), "file_outside_packet")
        self.assertEqual(len(said), 1)
        self.assertIn("reverts work that was merged into main after its base: status.md (main: ", said[0])


class Q1833GuideCheckReadOnceMore(unittest.TestCase):
    """The guide's check answer that cannot be read, with a clean commit in scope, is asked once more and no more."""

    def setUp(self):
        patcher = mock.patch.object(gr, "GIT", PlainGit())
        patcher.start()
        self.addCleanup(patcher.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.wt = Path(os.path.realpath(self._tmp.name)) / "wt"
        repo(self.wt)
        self.base = git(self.wt, "rev-parse", "HEAD").strip()
        (self.wt / "a.py").write_text("changed\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "work")

    def run_of(self):
        run = object.__new__(gr._FixRun)
        run.goal, run.task, run.own, run.base = "G-1", "T-01", (), self.base
        run.root, run.worktree, run.packet = self.wt, str(self.wt), types.SimpleNamespace(files=["a.py"])
        run.said = []
        run.say = run.said.append
        run.after_stop, run.after_exit, run.tree_mark, run.tip_moved = (lambda *a: None), (lambda *a: None), (lambda: "m"), (lambda: False)
        run.keep_why, run.record_event = (lambda lines: None), (lambda *a, **k: None)
        run.finish = lambda word, **kw: (_ for _ in ()).throw(RuntimeError(word))
        return run

    @staticmethod
    def res(text):
        return types.SimpleNamespace(reader=types.SimpleNamespace(tagged_text=lambda: text))

    def test_an_unreadable_answer_is_asked_again_once_and_the_second_answer_is_read(self):
        run, asked = self.run_of(), []
        good = 'UMWAYI-CHECK N1 {"verdict": "accept", "reason": "the work is in scope and its checks read as passed"}'
        with mock.patch.object(gr.gp, "parse_check", side_effect=[gr.gp.Parsed(False, None, "json", ""), gr.gp.Parsed(True, ("accept", "ok", None, ()), "", good)]):
            value = gr._FixRun.check_read(run, self.res("noise"), "N1", "m", again=lambda: asked.append(1) or ("accept", "ok", None, ()))
        self.assertEqual((asked, value[0]), ([1], "accept"))
        self.assertIn("the guide's answer could not be read (json)", run.said[0])

    def test_a_second_unreadable_answer_ends_as_before_and_there_is_no_third_ask(self):
        run, asked = self.run_of(), []
        bad = gr.gp.Parsed(False, None, "json", "")
        with mock.patch.object(gr, "_note_result"), mock.patch.object(gr.gp, "parse_check", return_value=bad):
            self.assertEqual(gr._FixRun.reread_wanted(run, "json", "guide"), True)
            with self.assertRaises(RuntimeError) as cm:
                gr._FixRun.check_read(run, self.res("noise"), "N1", "m", again=lambda: asked.append(1))
        self.assertEqual((str(cm.exception), asked), ("result_unparsed", []))

    def test_the_guide_re_read_does_not_use_up_the_testers(self):
        run = self.run_of()
        self.assertTrue(gr._FixRun.reread_wanted(run, "json"))
        self.assertTrue(gr._FixRun.reread_wanted(run, "json", "guide"))
        self.assertFalse(gr._FixRun.reread_wanted(run, "json", "guide"))

    def test_without_a_clean_commit_in_scope_the_check_ends_as_before(self):
        run = self.run_of()
        (self.wt / "dirty.txt").write_text("x\n")
        with mock.patch.object(gr, "_note_result"), mock.patch.object(gr.gp, "parse_check", return_value=gr.gp.Parsed(False, None, "json", "")):
            with self.assertRaises(RuntimeError):
                gr._FixRun.check_read(run, self.res("noise"), "N1", "m", again=lambda: self.fail("asked"))


class Q1834PlanNamedDelete(unittest.TestCase):
    """The revert gate is waived only for a file the plan names with delete or remove; every other reverted file still stops the task."""

    def packet(self, files, lines):
        return types.SimpleNamespace(files=tuple(files), context=tuple(lines), checks=())

    def test_declared_removed_needs_the_exact_path_in_the_files_and_a_delete_word_on_the_line(self):
        p = self.packet(["status.md", "docs/x.md"], ["Delete status.md.", "Its content moves to docs/x.md."])
        self.assertTrue(gp.declared_removed(p, "status.md"))
        self.assertFalse(gp.declared_removed(p, "docs/x.md"), "named, but not as a delete")
        self.assertFalse(gp.declared_removed(self.packet(["status.md"], ["Delete old-status.md"]), "status.md"), "another path")
        self.assertFalse(gp.declared_removed(self.packet([], ["Delete status.md"]), "status.md"), "not a file of the task")
        self.assertFalse(gp.declared_removed(self.packet(["status.md"], ["Keep status.md"]), "status.md"))

    def gate(self, packet, files_deleted):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wt = Path(os.path.realpath(tmp.name)) / "wt"
        repo(wt)
        for name in files_deleted:
            (wt / name).write_text("base\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "base files")
        base = git(wt, "rev-parse", "HEAD").strip()
        git(wt, "checkout", "-q", "-b", "umwayi/x")
        git(wt, "checkout", "-q", "main")
        for name in files_deleted:
            (wt / name).write_text("newer on main\n")
        git(wt, "commit", "-q", "-am", "Merge pull request #590")
        git(wt, "checkout", "-q", "umwayi/x")
        git(wt, "merge", "-q", "--no-edit", "main")
        for name in files_deleted:
            git(wt, "rm", "-q", name)
        git(wt, "commit", "-q", "-m", "builder deletes")
        run = object.__new__(gr._FixRun)
        run.goal, run.task, run.base, run.worktree, run.root, run.ci_head, run.packet = "G-1", "T-01", base, str(wt), wt, None, packet
        run.say, run.keep_why = (lambda line: None), (lambda lines: None)
        run.finish = lambda word, **kw: (_ for _ in ()).throw(RuntimeError(word))
        with mock.patch.object(gg, "check_path", side_effect=lambda root, worktree, **kw: str(worktree)), mock.patch.object(gr, "GIT", PlainGit()):
            gr._FixRun.main_revert_gate(run)

    def test_a_delete_the_plan_names_passes_the_gate(self):
        self.gate(self.packet(["status.md"], ["Delete status.md, the part moves."]), ["status.md"])

    def test_a_delete_the_plan_does_not_name_still_ends_the_task(self):
        with self.assertRaises(RuntimeError) as cm:
            self.gate(self.packet(["status.md"], ["Delete status.md, the part moves."]), ["status.md", "other.md"])
        self.assertEqual(str(cm.exception), "file_outside_packet")


class Q1829ReserveNamesTheHelperThatRan(unittest.TestCase):
    """The ledger names the helper that started (a busy redirect), and the spend is still counted by the run id, whatever agent the reserve names."""

    def test_a_redirected_run_counts_by_its_id_and_a_flat_unknown_settle_is_not_measured(self):
        from umwayi import budget, goalbudget, units
        rid = "00000000000000aa"
        led = budget.Ledger(reserves={rid: budget.Reserve(rid, "u-guide2", "claude-code", 100 * units.MICROS_PER_UU, "2026-12-28")},
                            settles={rid: budget.Settle(rid, "u-guide2", "claude-code", units.UNKNOWN, 100 * units.MICROS_PER_UU, (), (0, 0, 0, 0), 1, 0)})
        self.assertEqual(goalbudget.spent_uu(frozenset(), led, "u-builder", rid), 100)
        self.assertEqual(goalbudget.spent_uu(frozenset(), led, "u-builder"), 0, "without the id the drawn name finds nothing")
        self.assertFalse(goalbudget.window_measured(frozenset(), led, "u-builder", rid))


if __name__ == "__main__":
    unittest.main()
