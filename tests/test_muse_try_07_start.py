"""Muse try 7, step 20 (2026-12-16): one command starts a project from nothing.

`umwayi/projectstart.py` runs the five parts in order after an agree
recorded in the talk, once per agreement id, and resumes a stopped
start without creating a second repository. These tests run on the
planted web front and database of tests/planted.py with a fake gh and
a fake file store, never on Python files of this repository and with
no network. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import projectstart  # noqa: E402

HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
TODAY = "2026-12-16"
AGREED = json.dumps({"outcome": "agreed", "agreement_id": "A-1", "rounds": 1,
                     "open_questions": []})


def seed_registry() -> str:
    return json.dumps({"version": 1, "projects": [
        {"id": "self", "kind": "self",
         "repo": "https://github.com/acme/driver",
         "branch_prefix": "driver/", "volume": "driver-data",
         "queue_file": "queue.md", "daily_cap_uu": 300,
         "schedule": "0 */6 * * *", "enabled": False}]})


class FakeStore:
    """A small read/write/exists object over a dict."""

    def __init__(self):
        self.files = {}

    def read(self, path):
        if path not in self.files:
            raise OSError("no such file: %s" % path)
        return self.files[path]

    def write(self, path, text):
        self.files[path] = text

    def exists(self, path):
        return path in self.files


class FakeGh:
    """A fake hosting service command line: gh(args) -> (code, text)."""

    def __init__(self, fail=()):
        self.calls = []
        self.fail = list(fail)

    def __call__(self, args):
        self.calls.append(list(args))
        if self.fail and self.fail[0](list(args)):
            self.fail.pop(0)
            return (1, "the service blew up")
        return (0, "ok")

    def creates(self):
        return [c for c in self.calls if c[:2] == ["repo", "create"]]


def start_argv(folder, registry, record=AGREED, aim="Show the cart count on the page.",
               name="shop-cart", extra=()):
    return (["--owner", "acme", "--name", name, "--folder", str(folder),
             "--registry", str(registry), "--record", record, "--aim", aim,
             "--language", "other", "--check-command", "npm test",
             "--day", TODAY] + list(extra))


class StartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = make_planted_project(Path(self.tmp.name) / "planted")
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

    def test_a_start_creates_exactly_one_public_repo_and_one_root(self):
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        self.assertEqual(out, ["started acme/shop-cart."])
        self.assertEqual(len(self.gh.creates()), 1)
        create = self.gh.creates()[0]
        self.assertEqual(create[:2], ["repo", "create"])
        self.assertIn("--public", create)
        self.assertNotIn("--private", " ".join(create))
        self.assertIn("MIT", create)
        root = str(self.base / "shop-cart")
        for name in ("main-goal.md", "rules.yaml", "queue.md", "autonomy.yaml",
                     "units.yaml", ".github/workflows/check.yml",
                     "start-shop-cart.json"):
            self.assertIn(root + "/" + name, self.store.files, name)
        state = json.loads(self.store.files[root + "/start-shop-cart.json"])
        self.assertEqual(state["records"][-1], "done")

    def test_the_new_root_files_are_in_shape(self):
        from deploy import maingoal
        from umwayi import autonomy, rules, taskqueue, units
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        root = self.base / "shop-cart"
        for name in ("main-goal.md", "rules.yaml", "queue.md",
                     "autonomy.yaml", "units.yaml"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(self.store.files[str(root / name)],
                                     encoding="utf-8")
        self.assertIn("Where this ends", maingoal.read(root))
        self.assertEqual(rules.parse_rules((root / "rules.yaml").read_text()), [])
        self.assertTrue(taskqueue.parse(taskqueue.TEMPLATE) is not None)
        self.assertEqual(autonomy.validate(root)[0], 0)
        self.assertEqual(units.validate(root, TODAY)[0], 0)

    def test_the_registry_gains_an_off_hackathon_entry(self):
        from deploy import projects
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        found = projects.parse(self.store.files[self.registry])
        mine = [p for p in found if p.id == "shop-cart"]
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0].kind, mine[0].enabled, mine[0].licence),
                         ("hackathon", False, "MIT"))

    def test_a_second_run_with_the_same_agreement_creates_nothing(self):
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        calls = len(self.gh.calls)
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        self.assertEqual(out, [projectstart.ALREADY])
        self.assertEqual(len(self.gh.calls), calls)
        self.assertEqual(len(self.gh.creates()), 1)

    def test_a_failed_workflow_goes_on_at_part_three_without_a_new_repo(self):
        self.gh.fail.append(lambda args: args[0] == "api" and "workflows" in args[1])
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 1, out)
        self.assertTrue(out[0].startswith("stopped at workflow"), out)
        self.assertEqual(len(self.gh.creates()), 1)
        code, out = self.start(start_argv(self.base, self.registry))
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.gh.creates()), 1)
        state = json.loads(self.store.files[str(self.base / "shop-cart")
                                             + "/start-shop-cart.json"])
        self.assertEqual(state["records"][-1], "done")

    def test_private_is_refused_with_the_fixed_line_and_gh_is_not_called(self):
        for extra in (["--private"], ["--plan", "team"]):
            with self.subTest(extra=extra):
                store = FakeStore()
                store.write(self.registry, seed_registry())
                gh = FakeGh()
                out = []
                code = projectstart.main(start_argv(self.base, self.registry,
                                                    extra=extra),
                                         out.append, gh, store)
                self.assertEqual(code, 1, out)
                self.assertEqual(out, [projectstart.PRIVATE])
                self.assertEqual(gh.calls, [])

    def test_no_agree_gives_nothing(self):
        for record in (json.dumps({"outcome": "stopped", "rounds": 2,
                                   "open_questions": []}),
                       json.dumps({"outcome": "agreed", "rounds": 1,
                                   "open_questions": []}),
                       "not json"):
            with self.subTest(record=record):
                store = FakeStore()
                store.write(self.registry, seed_registry())
                gh = FakeGh()
                out = []
                code = projectstart.main(start_argv(self.base, self.registry,
                                                    record=record),
                                         out.append, gh, store)
                self.assertEqual(code, 0, out)
                self.assertEqual(out, [projectstart.NO_AGREE])
                self.assertEqual(gh.calls, [])
                self.assertEqual(set(store.files), {self.registry})

    def test_a_secret_value_reaches_neither_the_workflow_nor_the_logbook(self):
        aim = "Show the cart. The key is api_key=live-SECRET99 and ghp_FAKETOKEN99."
        code, out = self.start(start_argv(self.base, self.registry, aim=aim))
        self.assertEqual(code, 0, out)
        root = str(self.base / "shop-cart")
        workflow = self.store.files[root + "/.github/workflows/check.yml"]
        state = self.store.files[root + "/start-shop-cart.json"]
        goal = self.store.files[root + "/main-goal.md"]
        for text in (workflow, state):
            self.assertNotIn("SECRET99", text)
            self.assertNotIn("FAKETOKEN99", text)
        self.assertNotIn("SECRET99", goal)
        self.assertNotIn("FAKETOKEN99", goal)
        self.assertIn("REDACTED", goal)

    def test_a_name_with_a_slash_dot_newline_or_empty_is_refused(self):
        for bad in ("shop/cart", "shop.cart", "shop\ncart", "", "shop cart\n", "shop-cart\n"):
            with self.subTest(name=repr(bad)):
                store = FakeStore()
                store.write(self.registry, seed_registry())
                gh = FakeGh()
                out = []
                code = projectstart.main(start_argv(self.base, self.registry,
                                                    name=bad),
                                         out.append, gh, store)
                self.assertEqual(code, 1, out)
                self.assertEqual(out, [projectstart.BAD_NAME])
                self.assertEqual(gh.calls, [])
                self.assertEqual(set(store.files), {self.registry})

    def test_an_owner_with_a_slash_newline_or_empty_is_refused(self):
        for bad in ("ac/me", "acme\n", "", "ac.me"):
            with self.subTest(owner=repr(bad)):
                store = FakeStore()
                store.write(self.registry, seed_registry())
                gh = FakeGh()
                argv = start_argv(self.base, self.registry)
                argv[argv.index("--owner") + 1] = bad
                out = []
                code = projectstart.main(argv, out.append, gh, store)
                self.assertEqual(code, 1, out)
                self.assertEqual(out, [projectstart.BAD_NAME])
                self.assertEqual(gh.calls, [])
                self.assertEqual(set(store.files), {self.registry})

    def test_a_bad_name_is_refused_and_a_bad_entry_id_is_refused(self):
        out = []
        code = projectstart.main(start_argv(self.base, self.registry,
                                            name="shop cart"),
                                 out.append, self.gh, self.store)
        self.assertEqual(code, 1, out)
        self.assertEqual(out, [projectstart.BAD_NAME])
        self.assertEqual(self.gh.calls, [])
        out = []
        code = projectstart.main(start_argv(self.base, self.registry,
                                            name="9lives"),
                                 out.append, self.gh, self.store)
        self.assertEqual(code, 1, out)
        self.assertEqual(out, [projectstart.BAD_ENTRY])
        self.assertEqual(self.gh.calls, [])

    def test_a_closed_licence_is_refused(self):
        out = []
        code = projectstart.main(start_argv(self.base, self.registry,
                                            extra=["--licence", "Proprietary"]),
                                 out.append, self.gh, self.store)
        self.assertEqual(code, 1, out)
        self.assertEqual(out, [projectstart.BAD_LICENCE])
        self.assertEqual(self.gh.calls, [])

    def test_a_python_project_checks_with_the_test_suite_by_default(self):
        argv = start_argv(self.base, self.registry)
        argv[argv.index("--language") + 1] = "python"
        del argv[argv.index("--check-command"):argv.index("--check-command") + 2]
        code, out = self.start(argv)
        self.assertEqual(code, 0, out)
        workflow = self.store.files[str(self.base / "shop-cart")
                                    + "/.github/workflows/check.yml"]
        self.assertIn("python3 -m unittest", workflow)

    def test_the_source_holds_no_name_or_path_of_this_repository(self):
        src = (REPO / "umwayi" / "projectstart.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, src, word)


if __name__ == "__main__":
    unittest.main()
