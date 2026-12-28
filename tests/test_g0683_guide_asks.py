"""G-0683 (guide G-0394, the review of the merged PR 567): the tests the guide asked for, one class per ask. Real code, real files in
temporary folders, real flock and a real shell for the hash check; no network. Research and answers: docs/research-g0683.md."""
from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import imagecmds
from tests.goal.goalsupport import GoalCase
from umwayi import agents, bedrockgate, budget, goalpatch, needsyou, runlock, shadowresolve
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import panelbackup

DAY = "2026-12-26"
UNITS = "version: 1\nlimits:\n  per_run: 100\n  per_day: 10000\n  mode: %s\n"


class Ask1NoFigureTask(GoalCase):
    """A task whose packet has no budget figure: `budget_block` is silent in open mode (G-0677q), and nothing else lets it run past a cap."""

    def make(self, mode):
        goal = self.approved(n=1)
        (self.root / "units.yaml").write_text(UNITS % mode, encoding="utf-8")
        return goal

    def blank(self, goal):
        t = gs.read_task(self.root, goal, "T-01")
        t["packet"]["budget_uu"] = None
        gs.write_task(self.root, goal, "T-01", t)

    def run_of(self, goal):
        return gr._Run(gr.Env(self.root, clock=self.clock, out=lambda line: None), goal, "T-01")

    def test_budget_block_is_silent_in_open_mode_and_closed_in_capped_mode(self):
        goal = self.make("open")
        self.blank(goal)
        self.assertIsNone(gr.budget_block(self.root, goal, "T-01"))
        (self.root / "units.yaml").write_text(UNITS % "capped", encoding="utf-8")
        self.assertEqual(gr.budget_block(self.root, goal, "T-01"), "task")

    def test_such_a_task_starts_no_helper_because_the_budget_step_fails_closed(self):
        goal = self.make("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=9)
        self.blank(goal)
        run = self.run_of(goal)
        with self.assertRaises((ValueError, KeyError)):  # `Account` has no figure for the task: no cap is computed, so no cap is handed out
            run.step_budget("builder", "claude-build", "claude-code")

    def test_a_task_with_a_figure_gets_at_most_the_per_run_cap_in_open_mode(self):
        goal = self.make("open")
        run = self.run_of(goal)
        cap, _ids = run.step_budget("tester", "kiro-test", "claude-code")
        self.assertEqual(cap, 100)  # the task has 30 UU or more left; open mode lifts the task budget but never the per run cap

    def test_the_worst_case_of_panel_renewals_is_5_times_the_per_run_ceiling_and_is_independent_of_a_task_figure(self):
        self.assertEqual(needsyou.MAX_RECHECKS, 5)
        self.assertEqual(budget.renewal_worst_case_uu(600, needsyou.MAX_RECHECKS), 3000)
        for figure in (None, 1, 10 ** 6):  # the count of renewals reads the recheck record, never a budget figure
            record = {gs.RECHECK_KEY: {"fix_cap": 4}, "packet": {"budget_uu": figure}, "spent_uu": 7}
            with mock.patch.object(needsyou.gs, "read_task", return_value=record):
                self.assertEqual(needsyou.recheck_count("r", "G-1", "T-01", "fix_cap"), 4)
                self.assertTrue(needsyou.recheck_left("r", "G-1", "T-01", "fix_cap"))
        with mock.patch.object(needsyou.gs, "read_task", return_value={gs.RECHECK_KEY: {"fix_cap": 5}, "packet": {"budget_uu": 10 ** 6}}):
            self.assertFalse(needsyou.recheck_left("r", "G-1", "T-01", "fix_cap"))  # the fifth renewal was the last, whatever the figure

    def test_the_bedrock_stop_at_5_percent_does_not_read_a_task_figure(self):
        readings = {"bedrock": SimpleNamespace(total_uu=1000, left_uu=60, read=DAY)}
        self.assertIsNone(bedrockgate.check(readings, budget.Ledger(), DAY))
        readings = {"bedrock": SimpleNamespace(total_uu=1000, left_uu=50, read=DAY)}
        self.assertIsNotNone(bedrockgate.check(readings, budget.Ledger(), DAY))  # 5 percent left: every Bedrock run is refused
        # the real `_reserve` of a Bedrock agent in a root with no goal and no task figure: the stop is decided by the credits alone
        from tests.test_g0551_bedrock_stop import UNITS as BEDROCK_UNITS, agent_of
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "units.yaml").write_text(BEDROCK_UNITS, encoding="utf-8")
            run = agents._Run.__new__(agents._Run)
            run.agent, run.root, run.options = agent_of(), root, agents.RunOptions()
            run.clock = lambda: "2026-12-23"
            run.log = lambda *a, **k: None
            run.result = lambda c, lines, why=None: agents.Result(c, lines)
            (root / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n", encoding="utf-8")
            refused = run._reserve()
            self.assertEqual(refused.code, 2)  # 5 percent left: refused before any reservation
            self.assertIn("5 percent of the credits is left", " ".join(refused.lines))


class Ask2SharedLock(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_readers_share_and_a_writer_is_refused_beside_a_reader(self):
        with runlock.held(self.root, shared=True):
            with runlock.held(self.root, shared=True):  # a second reader goes in
                with self.assertRaises(runlock.RunLockBusy):
                    with runlock.held(self.root):  # a writer never starts beside a reader
                        self.fail("a writer started beside two readers")
            with self.assertRaises(runlock.RunLockBusy):
                with runlock.held(self.root):
                    self.fail("a writer started beside a reader")
        with runlock.held(self.root):  # when the readers are gone the writer starts
            pass

    def test_a_builder_holding_the_lock_exclusively_refuses_a_reader_and_names_itself(self):
        with runlock.held(self.root):
            with self.assertRaises(runlock.RunLockBusy) as e:
                with runlock.held(self.root, shared=True):
                    self.fail("a reader started beside a builder")
            self.assertIn("pid", e.exception.holder)

    def test_a_judge_read_that_asks_for_a_write_seat_is_not_a_read_run(self):
        reader = SimpleNamespace(agent=SimpleNamespace(writes=False))
        writer = SimpleNamespace(agent=SimpleNamespace(writes=True))
        with mock.patch.dict(os.environ, {agents.READ_RUN_ENV: "1"}):
            self.assertTrue(agents._Run.read_only_run(reader))
            self.assertFalse(agents._Run.read_only_run(writer))  # the mark never makes a writer shared: it takes the lock exclusive
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(agents.READ_RUN_ENV, None)
            self.assertFalse(agents._Run.read_only_run(reader))

    def test_the_read_run_word_is_set_by_the_judge_path_only_and_never_passed_to_a_helper_by_env_keep(self):
        root = Path(__file__).resolve().parent.parent
        setters = []
        for base in ("umwayi", "deploy"):
            for p in sorted((root / base).glob("*.py")):
                text = p.read_text(encoding="utf-8")
                if '"UMWAYI_READ_RUN": "1"' in text or 'READ_RUN_ENV] = ' in text or "READ_RUN_ENV: " in text:
                    setters.append(f"{base}/{p.name}")
        self.assertEqual(setters, ["deploy/shadow.py"])
        for name in ("UMWAYI_READ_RUN", "UMWAYI_WORK_READER"):
            self.assertIsNotNone(agents.keep_problem(name))  # an owner's env_keep list cannot carry either name to a helper
        agent = SimpleNamespace(platform="claude-code", env_keep=("UMWAYI_READ_RUN",))
        env = agents.enforced_env({"UMWAYI_READ_RUN": "1", "PATH": "/bin"}, agent)
        self.assertNotIn("UMWAYI_READ_RUN", env)

    def child_environ(self, side_by_side, parent=None):
        class Finished(Exception):
            pass
        seen = {}
        env = SimpleNamespace(child_environ=lambda: dict(parent or {"PATH": "/usr/bin"}),
                              spawn=lambda argv, cwd, environ: seen.update(environ) or (_ for _ in ()).throw(Finished()))
        with tempfile.TemporaryDirectory() as d:
            run = SimpleNamespace(root=Path(d), env=env, put_row=lambda e: None, my_runs=frozenset(), _side_by_side=side_by_side)
            with self.assertRaises(Finished):
                gr._Run.spawn_child(run, "tester", ["x", "--run-id", "r1"], "prompt", 1, "h")
        return seen

    def test_the_work_reader_word_is_set_while_the_tester_and_the_check_share_a_tree_and_only_then(self):
        self.assertEqual(self.child_environ(True)["UMWAYI_WORK_READER"], "1")
        self.assertNotIn("UMWAYI_WORK_READER", self.child_environ(False))


class Ask3PatchReuse(unittest.TestCase):
    GOOD = "diff --git a/a.py b/a.py\nindex 1..2 100644\n--- a/a.py\n+++ b/a.py\n@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(os.path.realpath(self._tmp.name))
        self.wt = self.base / "wt"
        self.wt.mkdir()
        (self.wt / "a.py").write_text("one\ntwo\nthree\n")
        self.outside = self.base / "outside"
        self.outside.mkdir()
        (self.outside / "a.py").write_text("one\ntwo\nthree\n")
        self.patch = self.base / "T-01.outside.patch"

    def reuse(self, text, ok=lambda rel: True):
        self.patch.write_text(text)
        return goalpatch.reuse(self.patch, self.wt, ok)

    def test_a_protected_path_is_refused_and_nothing_is_written(self):
        self.assertEqual(self.reuse(self.GOOD, lambda rel: rel != "a.py"), (0, "path_refused"))
        self.assertEqual((self.wt / "a.py").read_text(), "one\ntwo\nthree\n")

    def test_the_check_the_fix_run_hands_to_the_reuse_refuses_protected_and_out_of_scope_paths(self):
        seen = {}
        run = SimpleNamespace(outside_patch="T-01.outside.patch", worktree="/wt", packet=SimpleNamespace(files=["umwayi/a.py"]), own=(), root=self.base,
                              goal="G-1", task="T-01", say=lambda line: None, keep_why=lambda lines: None,
                              refused_file=gr._FixRun.refused_file)  # G-0702a: the refusal line names its file
        run.root = self.base
        with mock.patch.object(gs, "goal_dir", return_value=self.base), \
                mock.patch.object(goalpatch, "reuse", side_effect=lambda patch, wt, ok, skipped=None: seen.update(ok=ok) or (0, "path_refused")):
            gr._FixRun.reuse_outside_patch(run)
        ok = seen["ok"]
        self.assertTrue(ok("umwayi/a.py"))  # in the packet's scope
        self.assertFalse(ok("umwayi/b.py"))  # outside it
        self.assertFalse(ok("rules.yaml"))  # a protected path, even when the packet lists it
        run.packet = SimpleNamespace(files=["rules.yaml"])
        with mock.patch.object(gs, "goal_dir", return_value=self.base), \
                mock.patch.object(goalpatch, "reuse", side_effect=lambda patch, wt, ok, skipped=None: seen.update(ok=ok) or (0, "path_refused")):
            gr._FixRun.reuse_outside_patch(run)
        self.assertFalse(seen["ok"]("rules.yaml"))

    def test_a_binary_patch_and_a_binary_untracked_file_are_refused(self):
        self.assertEqual(self.reuse("diff --git a/a.py b/a.py\nGIT binary patch\nliteral 3\n"), (0, "unsupported"))
        self.patch.write_text("")
        folder = self.base / "T-01.outside"
        folder.mkdir()
        (folder / "b.bin").write_bytes(b"\x00\x01\x02")
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "unsupported"))
        self.assertFalse((self.wt / "b.bin").exists())
        (folder / "b.bin").write_bytes(b"\xff\xfe\xfd")  # not text either
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "unsupported"))

    def test_a_dotdot_path_and_an_absolute_path_are_refused(self):
        for rel in ("../outside/a.py", "x/../../outside/a.py", "/etc/hosts"):
            text = self.GOOD.replace("a/a.py", "a/" + rel).replace("b/a.py", "b/" + rel)
            self.assertEqual(self.reuse(text), (0, "unsupported"), rel)
        self.assertEqual((self.outside / "a.py").read_text(), "one\ntwo\nthree\n")

    def test_a_link_as_the_file_and_a_link_as_a_folder_of_the_path_are_refused(self):
        (self.wt / "a.py").unlink()
        (self.wt / "a.py").symlink_to(self.outside / "a.py")
        self.assertEqual(self.reuse(self.GOOD), (0, "path_refused"))  # the last part is a link
        (self.wt / "a.py").unlink()
        (self.wt / "link").symlink_to(self.outside)
        text = self.GOOD.replace("a/a.py", "a/link/a.py").replace("b/a.py", "b/link/a.py")
        self.assertEqual(self.reuse(text), (0, "path_refused"))  # a folder of the path is a link out of the tree (the gap this change closes)
        self.assertEqual((self.outside / "a.py").read_text(), "one\ntwo\nthree\n")

    def test_an_untracked_file_is_never_copied_through_a_link_or_from_a_link(self):
        self.patch.write_text("")
        folder = self.base / "T-01.outside"
        (folder / "link").mkdir(parents=True)
        (folder / "link" / "c.py").write_text("new\n")
        (self.wt / "link").symlink_to(self.outside)
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "path_refused"))
        self.assertFalse((self.outside / "c.py").exists())
        (self.wt / "link").unlink()
        (folder / "link" / "c.py").unlink()
        (folder / "d.py").symlink_to(self.outside / "a.py")  # a source that is a link
        self.assertEqual(goalpatch.reuse(self.patch, self.wt, lambda rel: True), (0, "unsupported"))

    def test_a_good_patch_still_applies(self):
        self.assertEqual(self.reuse(self.GOOD), (1, None))
        self.assertEqual((self.wt / "a.py").read_text(), "one\nTWO\nthree\n")


class Ask4StaleGoals(GoalCase):
    def halted(self, n=1):
        goal = self.approved(n=n)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        return goal

    def age_all(self, goal, hours):
        base = Path(gs.goal_dir(self.root, goal))
        then = time.time() - hours * 3600
        for f in [base / "goal.json", *base.glob("T-??.json")]:
            os.utime(f, (then, then))

    def close(self):
        out = []
        got = shadowresolve.close_stale_goals(self.root, time.time(), self.when, True, out.append, lambda g, rels: "B-1", lambda b, a: None)
        return got, out

    def test_the_age_is_one_day(self):
        self.assertEqual(shadowresolve.STALE_HOURS, 24)

    def test_a_goal_touched_in_the_last_24_hours_is_not_closed_and_an_older_one_is(self):
        goal = self.halted()
        self.age_all(goal, 23)
        self.assertEqual(self.close()[0], [])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])
        self.age_all(goal, 25)
        got, out = self.close()
        self.assertEqual(got, [goal])
        self.assertEqual(gs.read_goal(self.root, goal)["stopped"], "supervisor")
        self.assertIn(f"backup B-1; put it back with: {panelbackup.revert_text('B-1')}", out[0])  # the backup id and the revert path are said

    def test_one_fresh_record_keeps_the_whole_goal_open(self):
        goal = self.halted()
        self.age_all(goal, 100)
        fresh = Path(gs.goal_dir(self.root, goal)) / "T-01.json"  # the owner answered or approved: that writes a record
        os.utime(fresh, None)
        self.assertEqual(self.close()[0], [])

    def test_queued_running_and_waiting_work_keeps_the_goal_open_however_old(self):
        goal = self.halted(n=2)  # T-02 is queued
        self.age_all(goal, 1000)
        self.assertEqual(self.close()[0], [])
        self.move(goal, "T-02", "running", "start")
        self.age_all(goal, 1000)
        self.assertEqual(self.close()[0], [])
        self.move(goal, "T-02", "needs owner", "unclear")
        self.age_all(goal, 1000)
        self.assertEqual(self.close()[0], [])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])
        other = self.halted(n=2)  # a second goal whose T-02 waits for review
        self.move(other, "T-02", "running", "start")
        self.move(other, "T-02", "in review", "checked", branch=f"umwayi/{other.lower()}-t-02", tip="b" * 40, spent_uu=1)
        self.age_all(other, 1000)
        self.age_all(goal, 1000)
        self.assertNotIn(other, self.close()[0])  # work waiting for review is not finished either

    def test_shadow_mode_off_closes_nothing(self):
        goal = self.halted()
        self.age_all(goal, 100)
        self.assertEqual(shadowresolve.close_stale_goals(self.root, time.time(), self.when, False, lambda s: None, lambda g, r: "B", lambda b, a: None), [])
        self.assertFalse(gs.read_goal(self.root, goal)["stopped"])


class Ask6HermesPin(unittest.TestCase):
    def segment(self):
        chain = imagecmds._HERMES_CHAIN  # the braces of the check hold `&&` and `||` themselves, so cut by the steps around it
        return chain[chain.index('{ echo "'):chain.index(" && sha256sum /tmp/hermes-install.sh >>")]

    def run_check(self, content, pinned):
        with tempfile.TemporaryDirectory() as d:
            script, info, ran = Path(d, "install.sh"), Path(d, "info"), Path(d, "RAN")
            script.write_bytes(content)
            seg = self.segment().replace("/tmp/hermes-install.sh", str(script)).replace(imagecmds.BUILD_INFO, str(info))
            seg = seg.replace(imagecmds.HERMES_INSTALLER_SHA256, pinned)
            p = subprocess.run(["sh", "-c", f"{seg} && touch {ran}"], capture_output=True, text=True, check=False)
            return p.returncode, ran.exists(), info.read_text() if info.exists() else ""

    def test_a_script_that_differs_from_the_pin_fails_the_chain_and_never_reaches_the_installer(self):
        body = b"#!/bin/sh\necho changed\n"
        code, ran, info = self.run_check(body, imagecmds.HERMES_INSTALLER_SHA256)
        self.assertNotEqual(code, 0)
        self.assertFalse(ran)  # the next step of the chain (`bash install.sh`) is behind this one with `&&`
        self.assertIn(imagecmds.HERMES_HASH_MARK + ": expected " + imagecmds.HERMES_INSTALLER_SHA256 + ", real " + hashlib.sha256(body).hexdigest(), info)

    def test_a_script_that_matches_the_pin_goes_on(self):
        body = b"#!/bin/sh\necho same\n"
        code, ran, _info = self.run_check(body, hashlib.sha256(body).hexdigest())
        self.assertEqual((code, ran), (0, True))

    def test_the_script_is_a_file_never_piped_into_a_shell_and_the_checkout_is_pinned_to_a_commit(self):  # a supply chain guard on the command text, on purpose
        chain = imagecmds._HERMES_CHAIN
        self.assertIn("curl -fsSLo /tmp/hermes-install.sh", chain)
        self.assertNotRegex(chain, r"\|\s*(ba)?sh\b")  # nothing is piped into a shell
        # the order (check before install) is proved by running the check segment above: a script that differs from the pin never reaches the next step
        self.assertIn(f"--commit {imagecmds.HERMES_COMMIT}", chain)
        self.assertNotIn(imagecmds.HERMES_COMMIT, imagecmds.HERMES_INSTALLER_URL)  # the URL itself is not pinned: the hash of its bytes is
        self.assertTrue(imagecmds.HERMES_COMMANDS[0].startswith("mkdir -p"))
        self.assertIn("not installed at build", imagecmds.HERMES_COMMANDS[0])  # `guarded`: a failed chain leaves Hermes absent and the image builds


if __name__ == "__main__":
    unittest.main()
