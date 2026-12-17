"""Muse try 7, decouple (Any-6): the real goal flow on a project that is not this repository.

A planted web front and database (tests/planted.py: not this
repository, not Python) carries its own `umwayi.json` with
`project_name`, `own_files` [], `test_command` naming a shell check of
its own, and `commit_author`. It has no docs-parts folder and no tools
folder. The test runs the real flow: a plan record through the goal
commands, the supervisor with fake builder, tester and guide helpers
(tests/goal/runsupport.py and cmdsupport.py), and an opened draft pull
request with a fake GitHub (as umwayi/goalpr.py `_gh` is faked
elsewhere).

It asserts: a task goes from an approved plan to an opened draft pull
request; no file under docs-parts is required or created; the pull
request names nothing of this repository; the author of the flow's
commits is the project's own; and the same flow on this repository's
default still keeps today's two files by right.

Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal import cmdsupport as cs  # noqa: E402
from tests.goal import runsupport as rs  # noqa: E402
from tests.test_muse_try_07_start import FakeGh, FakeStore, seed_registry, start_argv  # noqa: E402
from umwayi import anyproject, goalcommit, goalpacket as gp, goalpush, goalpr, goalstate as gs, goalworktree  # noqa: E402
from umwayi import goal as gl  # noqa: E402
from umwayi import goalgit as gg, projectstart  # noqa: E402

GOAL_TEXT = cs.GOAL_TEXT
TODAY = "2026-12-16"
HOST_WORDS = ("umwayi-os", "Miguel-Shinyenyi", "raw.githubusercontent.com",
              "umwayi-os@", "amwayi-logo")
PROJECT = "acme-shop"
AUTHOR = ("fake", "fake@example.invalid")
CHECK_SH = "#!/bin/sh\nexit 0\n"
UMWAYI_JSON = {"memory_dir": "memory",
               "private_paths": [],
               "project_name": PROJECT,
               "pr_header": "Made with acme-shop",
               "own_files": [],
               "test_command": "sh check.sh",
               "commit_author": {"name": "fake", "email": "fake@example.invalid"},
               "tools": {"merge_main": True, "pr_number": True, "generated_files": True}}
PLANTED_FILES = {"src/app.ts": "const n = 1;\n",
                 "src/cart.ts": "export class Cart {\n  count(): number {\n    return 1;\n  }\n}\n",
                 "db/schema.sql": "CREATE TABLE cart (\n  id SERIAL PRIMARY KEY\n);\n",
                 "public/index.html": "<!doctype html>\n<html><body><h1>Shop</h1></body></html>\n",
                 "README.md": "# Shop\n\nA small shop with a cart.\n"}
PLAN_TASK = {"goal": "Show the cart count on the page after adding.",
             "context": ["src/cart.ts"],
             "checks": ["The cart page shows one item after adding.",
                        "The command sh check.sh exits 0."],
             "size": 40,
             "files": ["src/app.ts", "src/cart.ts"]}
NEW_APP = ("const n = 2;\n"
           "export function shown(): number {\n"
           "  return n;\n"
           "}\n")


def git(root, *args, env=None):
    return rs.git(root, *args)


class ProjectFileTests(unittest.TestCase):
    def test_this_repository_reads_today_values(self):
        self.assertEqual(anyproject.own_files_for(REPO, "G-0001", "T-01"),
                         gp.own_files("G-0001", "T-01"))
        self.assertEqual(anyproject.own_templates(REPO), list(anyproject.DEFAULT_OWN))
        self.assertEqual(anyproject.test_command(REPO), "python3 -m unittest")
        self.assertEqual(anyproject.project_tools(REPO), dict(anyproject.DEFAULT_TOOLS))
        self.assertEqual(anyproject.commit_author(REPO), ("umwayi-os supervisor", "umwayi-os@invalid"))

    def test_own_files_validation(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "umwayi.json").write_text(json.dumps({"own_files": []}), encoding="utf-8")
            self.assertEqual(anyproject.own_files_for(root, "G-0012", "T-01"), ())
            for bad in (["docs-parts/x.md"], ["a" * 201], ["no-placeholders.md"],
                        ["/abs/{goal}-{task}.md"], ["a/../b/{goal}-{task}.md"],
                        "not-a-list", ["ok/{goal}-{task}.md"] * 5, [42]):
                (root / "umwayi.json").write_text(json.dumps({"own_files": bad}), encoding="utf-8")
                with self.subTest(bad=str(bad)[:40]):
                    self.assertEqual(anyproject.own_files_for(root, "G-0012", "T-01"),
                                     ("docs-parts/status-log/G-0012-T-01.md",
                                      "docs-parts/known-limits/G-0012-T-01.md"))
            (root / "umwayi.json").write_text(json.dumps({"own_files": ["n/{goal}-{task}.md"]}), encoding="utf-8")
            self.assertEqual(anyproject.own_files_for(root, "G-0012", "T-01"), ("n/G-0012-T-01.md",))
            for bad_goal, bad_task in (("G-12", "T-01"), ("", "T-01"), (None, "T-01"),
                                       ("G-0012", "T-1"), ("G-0012", ""), ("G-0012", None)):
                with self.subTest(goal=bad_goal, task=bad_task):
                    with self.assertRaises(ValueError):
                        anyproject.own_files_for(root, bad_goal, bad_task)
        finally:
            tmp.cleanup()

    def test_other_keys_validation_and_unknown_keys_ignored(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "umwayi.json").write_text("not json", encoding="utf-8")
            self.assertEqual(anyproject.test_command(root), "python3 -m unittest")
            self.assertEqual(anyproject.project_tools(root), dict(anyproject.DEFAULT_TOOLS))
            (root / "umwayi.json").write_text(json.dumps({"test_command": "sh check.sh",
                                                          "tools": {"merge_main": False, "other": 1},
                                                          "commit_author": {"name": "a", "email": "a@b"},
                                                          "extra": 1}), encoding="utf-8")
            self.assertEqual(anyproject.test_command(root), "sh check.sh")
            self.assertEqual(anyproject.project_tools(root),
                             {"merge_main": False, "pr_number": True, "generated_files": True})
            self.assertEqual(anyproject.commit_author(root), ("a", "a@b"))
            self.assertTrue(anyproject.tool_enabled(root, "pr_number"))
            self.assertFalse(anyproject.tool_enabled(root, "merge_main"))
            self.assertFalse(anyproject.tool_enabled(root, "other"))
            (root / "umwayi.json").write_text(json.dumps({"test_command": "has\nnewline",
                                                          "tools": {"merge_main": "yes"},
                                                          "commit_author": {"name": "a"}}), encoding="utf-8")
            self.assertEqual(anyproject.test_command(root), "python3 -m unittest")
            self.assertEqual(anyproject.project_tools(root), dict(anyproject.DEFAULT_TOOLS))
            self.assertEqual(anyproject.commit_author(root), ("umwayi-os supervisor", "umwayi-os@invalid"))
        finally:
            tmp.cleanup()

    def test_anyproject_still_parses_under_3_10_with_stdlib_only_and_no_git_words(self):
        src = REPO / "umwayi" / "anyproject.py"
        text = src.read_text(encoding="utf-8")
        ast.parse(text, feature_version=(3, 10))
        roots = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        roots.discard("__future__")
        self.assertLessEqual(roots, {"json", "re", "pathlib"})
        for mark in ("subprocess", "os.system", "os.popen", "shutil.which", '"branch"', "'branch'"):
            self.assertNotIn(mark, text)


class CloneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "planted"
        self.base.mkdir()
        self.store = FakeStore()
        self.registry = str(self.base / "driver-list.json")
        self.store.write(self.registry, seed_registry())
        self.gh = FakeGh()

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, argv):
        out = []
        code = projectstart.main(argv, out.append, self.gh, self.store)
        return code, out

    def test_clone_runs_once_with_the_fixed_arguments_and_roots_the_files(self):
        code, out = self.start(start_argv(str(self.base), self.registry))
        self.assertEqual(code, 0, out)
        self.assertEqual(out, ["started acme/shop-cart."])
        clones = [c for c in self.gh.calls if c[:2] == ["repo", "clone"]]
        self.assertEqual(clones, [["repo", "clone", "acme/shop-cart", str(self.base / "shop-cart")]])
        state = json.loads(self.store.files[str(self.base / "shop-cart") + "/start-shop-cart.json"])
        self.assertEqual(state["records"],
                         ["created acme/shop-cart public MIT", "cloned acme/shop-cart",
                          "root shop-cart main-goal rules queue autonomy units",
                          "workflow shop-cart check", "registry shop-cart off", "done"])
        code, out = self.start(start_argv(str(self.base), self.registry))
        self.assertEqual(code, 0, out)
        self.assertEqual(out, [projectstart.ALREADY])
        self.assertEqual([c for c in self.gh.calls if c[:2] == ["repo", "clone"]], clones)

    def test_a_clone_failure_stops_there_and_a_rerun_goes_on(self):
        gh = FakeGh(fail=[lambda args: args[:2] == ["repo", "clone"]])
        out = []
        code = projectstart.main(start_argv(str(self.base), self.registry), out.append, gh, self.store)
        self.assertEqual(code, 1, out)
        self.assertTrue(out[0].startswith("stopped at clone"), out)
        state = json.loads(self.store.files[str(self.base / "shop-cart") + "/start-shop-cart.json"])
        self.assertEqual(state["records"], ["created acme/shop-cart public MIT"])
        out = []
        code = projectstart.main(start_argv(str(self.base), self.registry), out.append, gh, self.store)
        self.assertEqual(code, 0, out)
        self.assertEqual(len([c for c in gh.calls if c[:2] == ["repo", "create"]]), 1)
        self.assertEqual(len([c for c in gh.calls if c[:2] == ["repo", "clone"]]), 2)


def plant_own_files(root):
    """The planted web front and database with the project's own file,
    its shell check, and no docs-parts or tools folder. Committed."""
    for rel, text in PLANTED_FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "check.sh").write_text(CHECK_SH, encoding="utf-8")
    (root / "umwayi.json").write_text(json.dumps(UMWAYI_JSON, indent=2), encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "plant the shop")


def plan_step():
    return {"result": "UMWAYI-PLAN", "body": {"tasks": [dict(PLAN_TASK)]}}


class PlantedFlowTests(cs.CmdCase):
    """The real flow on a project that is not this repository."""

    def setUp(self):
        super().setUp()
        plant_own_files(self.root)

    def start_approved(self):
        code = self.call("start", GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [plan_step()], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        return goal

    def run_scripts(self):
        builder = [{"write": "src/app.ts", "text": NEW_APP},
                   {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "work"]}, {"exit": 0}]
        return [{"steps": builder, "spend": 10},
                {"steps": rs.tester_steps(("pass", "pass")), "spend": 4},
                {"steps": rs.check_steps("accept"), "spend": 3}]

    def test_an_approved_plan_reaches_an_opened_draft_with_no_docs_parts(self):
        goal = self.start_approved()
        self.assertEqual(anyproject.own_files_for(self.root, goal, "T-01"), ())
        out = self.run_task(goal, "T-01", scripts=self.run_scripts())
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        self.assertEqual(self.task_state(goal, "T-01"), ("in review", "checked"))
        for base in (self.root, Path(str(self.root) + "-worktrees")):
            if not base.exists():
                continue
            found = [str(p) for p in base.rglob("*") if ".git" not in p.parts and "docs-parts" in p.parts]
            self.assertEqual(found, [], found)
        seen = {}

        def fake_gh(argv):
            body = Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8")
            seen["title"] = argv[argv.index("--title") + 1]
            seen["body"] = body
            return 0, "https://github.com/acme/shop/pull/7\n".encode("utf-8")

        with mock.patch.object(goalpr.kill, "state", return_value="off"), \
                mock.patch.object(goalpr.kill, "stopped", return_value=False), \
                mock.patch.object(goalpr, "_origin_on_github", return_value=True), \
                mock.patch.object(goalpr.goalpublish, "decide", return_value="yes"), \
                mock.patch.object(goalpr.shutil, "which", return_value="/usr/bin/fake-gh"), \
                mock.patch.object(goalpr, "_gh", side_effect=fake_gh):
            # the logbook refuses an entry that is not dated today, so this call takes the real day, not the fixed TODAY
            real_day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
            word = goalpr.open_draft(str(self.root), goal, "T-01", "acme/shop", when=real_day,
                                     verdicts=((1, "pass"), (2, "pass")), files=1)
        self.assertEqual(word, ("opened", 7))
        for w in HOST_WORDS:
            with self.subTest(word=w):
                self.assertNotIn(w, seen["title"])
                self.assertNotIn(w, seen["body"])
        self.assertNotIn("docs-parts", seen["body"])
        self.assertIn("Made with acme-shop", seen["body"])
        self.assertIn("acme-shop", seen["body"])
        self.assertIn(f"{goal} T-01", seen["title"])
        self.assertEqual(goalpush.number_pr(self.root, goal, "T-01", "acme/shop", 7, when=TODAY), "nothing")

    def test_the_flow_commits_carry_the_project_author_and_it_is_recognised(self):
        goal = self.start_approved()
        out = self.run_task(goal, "T-01", scripts=self.run_scripts())
        self.assertEqual(out.exit, 0, out)
        branch = gp.branch_name(goal, "T-01")
        log = git(self.root, "log", "--format=%an %ae", "main.." + branch)
        self.assertTrue(log.splitlines(), log)
        for line in log.splitlines():
            self.assertEqual(line, "fake fake@example.invalid", log)
        old = git(self.root, "rev-parse", branch)
        word = goalworktree.ensure(self.root, goal, "T-01")
        self.assertIsNone(word)
        tree = gg.worktree_path(gg.real_root(self.root), goal, "T-01")
        try:
            authors = (AUTHOR, ("umwayi-os supervisor", "umwayi-os@invalid"), ("intruder", "bad@example.invalid"))
            for n, who in enumerate(authors):
                with open(str(tree) + "/docs/status-log.md", "a", encoding="utf-8") as handle:
                    handle.write(f"note {n}\n")
                env = dict(os.environ, GIT_AUTHOR_NAME=who[0], GIT_AUTHOR_EMAIL=who[1],
                           GIT_COMMITTER_NAME=who[0], GIT_COMMITTER_EMAIL=who[1])
                subprocess.run(["git", "-C", str(tree), "add", "docs/status-log.md"],
                               check=True, capture_output=True, env=env, timeout=60)
                subprocess.run(["git", "-C", str(tree), "commit", "-q", "-m",
                                f"{who[0]}: the number 7 of the pull request of {branch}"],
                               check=True, capture_output=True, env=env, timeout=60)
                new = git(self.root, "rev-parse", branch)
                if who[0] == "intruder":
                    self.assertIsNone(goalpush._past_reviewed(self.root, branch, old, new))
                else:
                    self.assertIsNotNone(goalpush._past_reviewed(self.root, branch, old, new),
                                         "the publish path must accept the project's own number commits")
        finally:
            goalworktree.remove(self.root, goal, "T-01")


class DefaultFlowTests(cs.CmdCase):
    """The same flow on this repository's default keeps today's two files."""

    def test_the_default_flow_still_requires_and_creates_the_status_part(self):
        goal = self.g_approved(1)
        self.assertEqual(anyproject.own_files_for(self.root, goal, "T-01"), gp.own_files(goal, "T-01"))
        out = self.run_task(goal, "T-01", scripts=self.good_scripts())
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        branch = gp.branch_name(goal, "T-01")
        rel = f"docs-parts/status-log/{goal}-T-01.md"
        shown = git(self.root, "show", f"{branch}:{rel}")
        self.assertIn("pr: none", shown)


if __name__ == "__main__":
    unittest.main()
