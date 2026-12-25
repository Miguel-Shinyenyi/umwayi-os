"""G-0611: a plan check `python3 -m unittest tests.X passes` is accepted only when tests/X.py exists or the plan lists it
(run e2e28, G-M0094 T-01 named a module nobody created). Fakes only: no file, no helper, no process."""
import json
import pathlib
import tempfile
import unittest

from umwayi import goalpacket as gp
from umwayi import goalrun as gr

FILES = {"tests/test_old.py": "x = 1\n", "umwayi/a.py": "a = 1\n", "docs/goals.md": "goals\n", "tests/pkg/__init__.py": "p = 1\n"}
_TREE = tempfile.TemporaryDirectory()
ROOT = pathlib.Path(_TREE.name)


def setUpModule():
    """A real temp tree: the plan check looks the file up on disk, as the goal run does (no fake lookup entry)."""
    for rel, body in FILES.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def tearDownModule():
    _TREE.cleanup()


def size(path):
    target = ROOT / path
    return target.stat().st_size if target.is_file() else None


def task(check, files=("docs/goals.md",)):
    return {"goal": "Do the numbered piece of work number 1 now.", "context": [],
            "checks": ["Check number 1 of the piece can be answered pass or fail.", check], "size": 40, "files": list(files)}


def plan(*tasks):
    return json.dumps({"tasks": list(tasks)}).encode()


def check(module):
    return f"python3 -m unittest {module} passes"


class Refused(unittest.TestCase):
    def test_a_module_that_nothing_creates_is_refused_with_task_and_module(self):
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(plan(task(check("tests.test_m0133_pinned_installs"))), file_size=size)
        err = cm.exception
        self.assertEqual((err.word, err.index, err.module), ("check_module_missing", 1, "tests.test_m0133_pinned_installs"))
        self.assertIn("task 1", str(err))
        self.assertIn("tests.test_m0133_pinned_installs", str(err))

    def test_only_the_second_task_names_it(self):
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(plan(task(check("tests.test_old")), task(check("tests.goal.test_new"))), file_size=size)
        self.assertEqual((cm.exception.word, cm.exception.index), ("check_module_missing", 2))

    def test_a_test_listed_by_another_folder_name_is_still_missing(self):
        with self.assertRaises(gp.PlanError):
            gp.parse_plan(plan(task(check("tests.goal.test_new"), ("tests/test_new.py",))), file_size=size)

    def test_the_word_has_a_rule_text_and_a_hint_for_the_guide(self):
        self.assertIn("check_module_missing", gp.SHAPE_RULES)
        self.assertNotIn("—", gp.SHAPE_RULES["check_module_missing"])
        self.assertEqual(gr.refusal_lines("check_module_missing"),
                         ["The last plan made for this text was refused before any judge read it (reason word check_module_missing): "
                          "a check ran python3 -m unittest on a test module that does not exist: list that test file in the files of the same task, "
                          "or name a module that exists."])


class Accepted(unittest.TestCase):
    def test_an_existing_module(self):
        self.assertEqual(len(gp.parse_plan(plan(task(check("tests.test_old"))), file_size=size)), 1)

    def test_an_existing_package(self):
        self.assertEqual(len(gp.parse_plan(plan(task(check("tests.pkg"))), file_size=size)), 1)

    def test_a_module_the_same_task_creates(self):
        p = plan(task(check("tests.goal.test_new"), ("tests/goal/test_new.py", "docs/goals.md")))
        self.assertEqual(len(gp.parse_plan(p, file_size=size)), 1)

    def test_a_module_an_earlier_task_creates(self):
        p = plan(task("The doc says it clearly in one line.", ("tests/test_new.py",)), task(check("tests.test_new")))
        self.assertEqual(len(gp.parse_plan(p, file_size=size)), 2)

    def test_without_a_file_lookup_nothing_is_checked(self):
        self.assertEqual(len(gp.parse_plan(plan(task(check("tests.test_unknown"))))), 1)

    def test_other_checks_are_left_alone(self):
        self.assertIsNone(gp.check_module_problem(["The module tests.test_unknown is described in docs."], [], set(), size))


if __name__ == "__main__":
    unittest.main()
