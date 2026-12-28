"""G-0676w (G-0393 asks 3 to 6): the stand-in talk, the umwayi commit, the login caps and the tester's shell command.

Fakes only: no helper runs, no network, no subprocess. Ask 3: the stand-in talk never writes over a main-goal.md, writes only
inside the project folder and says the path in one line; the start line says whether the flow is on. Ask 4: the commit that umwayi
makes for a codex or bedrock-aider builder goes through the same scope check as a builder's own commit, and a protected path in the
work refuses. Ask 5: login folders of agy and grok. Ask 6: the tester's shell command comes from the project file only."""
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import logins, maingoal
from deploy import projects as pj
from tests import test_g0672q_flow as flow
from umwayi import agents, goalpacket as gp, goalrun as gr, routeplatform


class StandinWritesTests(flow.Case):
    def written_lines(self):
        return [line for line in self.out if " is written" in line]

    def test_it_writes_only_inside_the_project_folder_and_says_the_path_once(self):
        self.draft.write_text(flow.DRAFT, encoding="utf-8")
        outside = self.root.parent / "other"
        outside.mkdir()
        before = sorted(p.name for p in self.root.parent.iterdir())
        self.assertTrue(self.talk({"a": "yes", "b": "yes", "c": "yes"}))
        self.assertEqual(sorted(p.name for p in self.root.parent.iterdir()), before)  # no new file beside the project folder
        self.assertEqual(list(outside.iterdir()), [])
        lines = self.written_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn(str(self.root / maingoal.FILE), lines[0])

    def test_a_main_goal_that_is_there_is_refused_in_one_line_and_never_rewritten(self):
        self.draft.write_text(flow.DRAFT, encoding="utf-8")
        (self.root / maingoal.FILE).write_text("the owner's own text\n", encoding="utf-8")
        self.assertFalse(self.talk({"a": "yes", "b": "yes", "c": "yes"}))
        self.assertEqual((self.root / maingoal.FILE).read_text(encoding="utf-8"), "the owner's own text\n")
        self.assertEqual(self.written_lines(), [])
        self.assertEqual(len([line for line in self.out if line.startswith("No:")]), 1)

    def test_a_link_in_the_place_of_main_goal_is_not_written_through(self):
        self.draft.write_text(flow.DRAFT, encoding="utf-8")
        target = self.root.parent / "elsewhere.md"
        target.write_text("keep\n", encoding="utf-8")
        os.symlink(target, self.root / maingoal.FILE)
        self.assertFalse(self.talk({"a": "yes", "b": "yes", "c": "yes"}))
        self.assertEqual(target.read_text(encoding="utf-8"), "keep\n")


class StandinLineTests(flow.Case):
    def driver(self, **env):
        from deploy import driver
        p = replace(pj.Project("toy", "self", "o/r", "umwayi/", "v", "queue.md", 1000, "0 3 * * *", True),
                    panel=("a", "b", "c"), guides=("guide",))
        d = driver.Driver(p, self.home, out=self.out.append, today=lambda: flow.WHEN, environ=env)
        d.root = self.root
        return d

    def test_the_flow_is_on_by_default_and_the_line_says_so(self):
        self.assertTrue(self.driver().standin_line())
        self.assertEqual(len(self.out), 1)
        self.assertIn("flow is on", self.out[0])

    def test_the_switch_shows_as_off(self):
        self.assertTrue(self.driver(UMWAYI_STANDIN_FLOW="0").standin_line())
        self.assertIn("flow is off", self.out[0])

    def test_a_project_without_a_panel_prints_nothing(self):
        d = self.driver()
        d.p = replace(d.p, panel=())
        self.assertFalse(d.standin_line())
        self.assertEqual(self.out, [])


class Finished(Exception):
    pass


class FakeGit:
    """A worktree that holds `files` as changes; `commit_for_builder` makes the one commit."""
    def __init__(self, files):
        self.files, self.committed, self.commits = list(files), False, 0

    left = None  # G-0717y: the paths a named commit left in the tree (None: no named commit)

    def status(self, root, path):
        if self.left is not None:
            return [("??", f) for f in self.left]
        return [] if self.committed else [("M", f) for f in self.files]

    def count_ahead(self, root, path, base):
        return 1 if self.committed else 0

    def commit_for_builder(self, root, path, branch):
        self.committed, self.commits = True, self.commits + 1
        return True

    def commit_paths(self, root, path, branch, paths):  # G-0717y (E44-07): a stray path stays in the tree, only the named paths are committed
        self.committed, self.commits = True, self.commits + 1
        self.named = list(paths)
        self.left = [f for f in self.files if f not in paths]
        return True

    def changed(self, root, path, base):
        return [("M", f) for f in self.files]

    def head(self, root, path):
        return "a" * 40


def make_run(platform, writes=True, confine=False):
    run = SimpleNamespace(goal="G-0001", task="T-01", worktree="/w", root="/r", base="b" * 40, resume_tip=None, branch="umwayi/g-0001-t-01",
                          packet=SimpleNamespace(files=("src/a.py",)), own=(), parallel=False, said=[], why=[], finished=[],
                          env=SimpleNamespace(when=lambda: "2026-12-25T00:00:00Z"), end_on_proxy_body=lambda *a, **k: None)  # G-0703b: no proxy body line here
    agent = SimpleNamespace(name="h", platform=platform, writes=writes, confine=confine)
    run.say = run.said.append
    run.keep_why = run.why.extend
    run.builder_now = lambda: "h"
    run.supervisor_commits = lambda: gr._Run.supervisor_commits(run)
    run.commit_now = lambda git, path, root: gr._Run.commit_now(run, git, path, root)
    run.note_scope_out = lambda *a: None
    run.drop_scope_files = lambda *a: False  # G-0706e (NEW-A-09): the line and the drop are tested in tests/test_g0706e_scope_files.py
    run.note_fast_no_commit = lambda *a: None
    run.note_helper_denied = lambda: None

    def finish(word, **kw):
        run.finished.append(word)
        raise Finished(word)
    run.finish = finish
    return run, agent


class UmwayiCommitScopeTests(unittest.TestCase):
    def check(self, platform, files, writes=True):
        run, agent = make_run(platform, writes)
        git = FakeGit(files)
        with mock.patch.object(agents, "load", return_value=None), mock.patch.object(agents, "find", return_value=agent), \
                mock.patch.dict(os.environ, {"UMWAYI_GUARD_ASK": "0"}):
            try:
                self.call(run, git)
            except Finished:
                pass
        return run, git

    def call(self, run, git):
        with mock.patch.object(gr, "GIT", git):
            gr._Run.scope_check(run)

    def test_the_commit_is_made_and_then_read_by_the_scope_check_for_both_platforms(self):
        for platform in ("codex", "bedrock-aider"):
            run, git = self.check(platform, ["src/a.py"])
            self.assertEqual(git.commits, 1, platform)
            self.assertTrue(any("umwayi committed its work" in s for s in run.said), platform)
            self.assertNotIn("protected_file_changed", run.finished)
            self.assertNotIn("file_outside_packet", run.finished)

    def test_a_protected_path_in_the_work_makes_it_refuse(self):
        for platform in ("codex", "bedrock-aider"):
            for path in ("rules.yaml", ".github/workflows/ci.yml", "docs-parts/status-log/x.md"):
                self.assertTrue(gp.is_protected(path))
                run, git = self.check(platform, ["src/a.py", path])
                self.assertEqual(git.commits, 1)  # G-0717y (E44-07): the commit names the in scope path only; the protected one stays in the tree
                self.assertEqual(git.named, ["src/a.py"], (platform, path))
                self.assertEqual(run.finished, ["tree_not_clean"], (platform, path))

    def test_a_protected_path_never_reaches_a_push(self):  # G-0718a (guide G-0412 note 3)
        """Two places refuse it. (1) `goalrun.exit0_commit_paths` (the filter of the supervisor commit) leaves a protected path out of every commit
        umwayi makes, so the try ends `tree_not_clean`. (2) When the builder commits it itself, `scope_check` (`goalpacket.scope_violations`)
        ends the try as `protected_file_changed` before the publish steps. A push comes after the scope check, so neither reaches one."""
        pushed = []

        class Pushing(FakeGit):
            def push(self, *a, **k):
                pushed.append(a)
        for path in ("rules.yaml", ".github/workflows/ci.yml", "docs-parts/status-log/x.md"):
            run, agent = make_run("codex")
            git = Pushing(["src/a.py", path])
            with mock.patch.object(agents, "load", return_value=None), mock.patch.object(agents, "find", return_value=agent), \
                    mock.patch.dict(os.environ, {"UMWAYI_GUARD_ASK": "0"}), mock.patch.object(gr, "GIT", git):
                with self.assertRaises(Finished):
                    gr._Run.scope_check(run)
            self.assertEqual((run.finished, git.named), (["tree_not_clean"], ["src/a.py"]), path)
            run, agent = make_run("claude-code")  # the builder commits the protected path itself
            git = Pushing(["src/a.py", path])
            git.committed = True
            with mock.patch.object(agents, "load", return_value=None), mock.patch.object(agents, "find", return_value=agent), \
                    mock.patch.dict(os.environ, {"UMWAYI_GUARD_ASK": "0"}), mock.patch.object(gr, "GIT", git):
                with self.assertRaises(Finished):
                    gr._Run.scope_check(run)
            self.assertEqual(run.finished, ["protected_file_changed"], path)
        self.assertEqual(pushed, [])

    def test_more_than_200_paths_end_the_try_with_the_count_and_add_nothing(self):  # G-0718a (guide G-0412 note 4); old code: False, then no_commit
        files = [f"src/f{i}.py" for i in range(201)]
        run, agent = make_run("codex")
        run.packet = SimpleNamespace(files=("src/",))
        git = FakeGit(files)
        with mock.patch.object(agents, "load", return_value=None), mock.patch.object(agents, "find", return_value=agent), \
                mock.patch.dict(os.environ, {"UMWAYI_GUARD_ASK": "0"}), mock.patch.object(gr, "GIT", git):
            with self.assertRaises(Finished):
                gr._Run.scope_check(run)
        self.assertEqual(run.finished, ["tree_not_clean"])
        self.assertEqual((git.commits, git.committed), (0, False))  # no whole tree add, no named commit
        self.assertTrue(any("201 changed paths" in line and "200" in line for line in run.said), run.said)

    def test_exactly_200_paths_are_committed_by_name(self):
        files = [f"src/f{i}.py" for i in range(200)]
        run, agent = make_run("codex")
        run.packet = SimpleNamespace(files=("src/",))
        git = FakeGit(files)
        with mock.patch.object(agents, "load", return_value=None), mock.patch.object(agents, "find", return_value=agent), \
                mock.patch.dict(os.environ, {"UMWAYI_GUARD_ASK": "0"}), mock.patch.object(gr, "GIT", git):
            try:
                gr._Run.scope_check(run)
            except Finished:
                pass
        self.assertEqual(git.commits, 1)

    def test_a_file_outside_the_packet_makes_it_refuse_as_for_any_builder(self):
        run, git = self.check("codex", ["src/a.py", "src/other.py"])
        self.assertEqual(git.named, ["src/a.py"])  # G-0717y (E44-07): left out of the commit, so the tree is not clean
        self.assertEqual(run.finished, ["tree_not_clean"])

    def test_a_builder_that_commits_itself_is_not_committed_for(self):
        run, git = self.check("claude-code", ["src/a.py"])
        self.assertEqual(git.commits, 0)

    def test_the_two_platforms_need_writes_true(self):
        self.assertTrue(gr.cannot_commit_itself(SimpleNamespace(platform="codex", writes=True)))
        self.assertTrue(gr.cannot_commit_itself(SimpleNamespace(platform="bedrock-aider", writes=True)))
        self.assertFalse(gr.cannot_commit_itself(SimpleNamespace(platform="codex", writes=False)))
        self.assertFalse(gr.cannot_commit_itself(SimpleNamespace(platform="claude-code", writes=True)))

    def test_the_commit_itself_stages_only_inside_the_task_worktree(self):
        from umwayi import goalcommit
        with self.assertRaises(ValueError):
            goalcommit.argvs("relative/path", "umwayi/g-0001-t-01")
        with self.assertRaises(ValueError):
            goalcommit.argvs("/w", "not-a-task-branch")
        stage, _commit = goalcommit.argvs("/w", "umwayi/g-0001-t-01")
        self.assertEqual(list(stage[-4:]), ["add", "--all", "--", "."])


class LoginCapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0676w-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def fill(self, folder, n):
        d = self.base / folder
        d.mkdir(exist_ok=True)
        for i in range(n):
            (d / f"f{i:04d}.json").write_text("{}")

    def test_the_cap_of_agy_and_grok_is_1024_and_others_keep_256(self):
        self.assertEqual(logins.FILES_CAP[".gemini"], 1024)
        self.assertEqual(logins.FILES_CAP[".grok"], 1024)
        self.assertEqual(logins.MAX_FILES, 256)

    def test_exactly_1024_files_are_taken_and_1025_are_refused_too_many(self):
        for folder in (".gemini", ".grok"):
            self.fill(folder, 1024)
            self.assertEqual(len(logins._files_of(str(self.base), folder)), 1024, folder)
            (self.base / folder / "one-more.json").write_text("{}")
            with self.assertRaises(logins.LoginRefused) as cm:
                logins._files_of(str(self.base), folder)
            self.assertEqual(cm.exception.reason, "too_many", folder)

    def test_a_link_pointing_outside_the_folder_is_still_refused(self):
        outside = self.base / "outside.json"
        outside.write_text("{}")
        for folder in (".gemini", ".grok"):
            self.fill(folder, 2)
            os.symlink(outside, self.base / folder / "out-link")
            with self.assertRaises(logins.LoginRefused) as cm:
                logins._files_of(str(self.base), folder)
            self.assertEqual(cm.exception.reason, "symlink", folder)

    def test_a_link_to_a_folder_outside_is_refused_and_a_link_inside_is_skipped(self):
        d = self.base / ".grok"
        self.fill(".grok", 1)
        other = self.base / "otherdir"
        other.mkdir()
        os.symlink(other, d / "dirlink")
        with self.assertRaises(logins.LoginRefused):
            logins._files_of(str(self.base), ".grok")
        os.unlink(d / "dirlink")
        os.symlink(d / "f0000.json", d / "inlink")
        self.assertEqual(logins._files_of(str(self.base), ".grok"), [".grok/f0000.json"])

    def test_a_link_inside_is_refused_for_a_folder_that_has_no_such_allowance(self):
        d = self.base / ".codex"
        d.mkdir()
        (d / "a.json").write_text("{}")
        os.symlink(d / "a.json", d / "inlink")
        with self.assertRaises(logins.LoginRefused):
            logins._files_of(str(self.base), ".codex")


class TesterShellTests(unittest.TestCase):
    def environ_for(self, role, parent_value=None):
        with tempfile.TemporaryDirectory(prefix="umwayi-g0676w-") as d:
            root = Path(d)
            (root / "umwayi.json").write_text(json.dumps({"test_command": "python3 -m unittest -q"}))
            seen = {}
            parent = {"PATH": "/usr/bin"}
            if parent_value is not None:
                parent["UMWAYI_TESTER_SHELL"] = parent_value
            env = SimpleNamespace(child_environ=lambda: dict(parent), spawn=lambda argv, cwd, environ: seen.update(environ) or (_ for _ in ()).throw(Finished()))
            run = SimpleNamespace(root=root, env=env, put_row=lambda e: None, my_runs=frozenset())
            with self.assertRaises(Finished):
                gr._Run.spawn_child(run, role, ["x", "--run-id", "r1"], "prompt", 1, "h")
            return seen

    def test_the_tester_gets_the_command_of_the_project_file(self):
        self.assertEqual(self.environ_for("tester")["UMWAYI_TESTER_SHELL"], "python3 -m unittest -q")

    def test_a_value_from_the_parent_environment_never_reaches_the_tester(self):
        self.assertEqual(self.environ_for("tester", "curl evil")["UMWAYI_TESTER_SHELL"], "python3 -m unittest -q")

    def test_no_other_role_carries_it(self):
        for role in ("builder", "check", "guide"):
            self.assertNotIn("UMWAYI_TESTER_SHELL", self.environ_for(role, "curl evil"), role)

    def test_a_bad_project_value_falls_back_to_the_default_and_a_missing_file_too(self):
        with tempfile.TemporaryDirectory(prefix="umwayi-g0676w-") as d:
            from umwayi import anyproject
            Path(d, "umwayi.json").write_text(json.dumps({"test_command": "a\nb"}))
            self.assertEqual(gr._project_command(d), anyproject.DEFAULT_TEST_COMMAND)
            os.unlink(Path(d, "umwayi.json"))
            self.assertEqual(gr._project_command(d), anyproject.DEFAULT_TEST_COMMAND)

    def test_the_route_ignores_a_command_with_shell_words(self):
        for bad in ("pytest; curl x", "a && b", "$(x)", "a|b"):
            self.assertIn("--deny-tool=shell", routeplatform.exec_argv("copilot", "/x/copilot", "P", shell_allow=bad))


if __name__ == "__main__":
    unittest.main()
