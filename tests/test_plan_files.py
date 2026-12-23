"""What the files of a plan hold, read by code for the judges of the plan (the owner, 2026-12-14).

Three plans in a row listed files that do not hold the code their tasks name (G-0193 T-02, G-0197, G-0204). The judges
of a plan read its text and use no tool, so they could not see it. `umwayi/planfiles.py` reads the tree and the plan's
text for a judge now carries what it found. It decides nothing.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep
from umwayi import planfiles as pf

SHADOW = '''MAX_DIFF_CHARS = 9
def judge_prompt(number, nonce):
    return ""


class Roles:
    def seat_of(self):
        pass


async def read_pull(number):
    pass
'''
PANEL = "CODES = ('ok',)\n\n\ndef may_answer(reason):\n    return False\n"


class TreeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for rel, text in (("deploy/shadow.py", SHADOW), ("umwayi/panel.py", PANEL),
                          ("tests/test_shadow.py", "def judge_prompt():\n    pass\n"),
                          (".hidden/x.py", "def judge_prompt():\n    pass\n"),
                          ("umwayi/notes.md", "def judge_prompt():\n")):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")


class NamesTests(TreeCase):
    def test_functions_classes_methods_and_constants_are_names(self):
        self.assertEqual(pf.names_in(SHADOW), ["MAX_DIFF_CHARS", "judge_prompt", "Roles", "seat_of", "read_pull"])
        self.assertEqual(pf.names_in("x = 1\nprint('def nothing')\n# def also_not\n"), [])
        self.assertEqual(pf.names_in(None), [])

    def test_the_index_leaves_out_tests_hidden_folders_and_files_that_are_not_python(self):
        names = pf.index(self.root)
        self.assertEqual(names["judge_prompt"], {"deploy/shadow.py"})
        self.assertEqual(names["may_answer"], {"umwayi/panel.py"})
        self.assertEqual(names["max_diff_chars"], {"deploy/shadow.py"})

    def test_plain_words_are_no_name_but_written_identifiers_are(self):
        got = pf.mentioned("Render the judge prompt, and keep may_answer and `judge_prompt` as it is.")
        self.assertIn("judge_prompt", got)
        self.assertIn("may_answer", got)
        self.assertNotIn("render_the_judge", got)
        self.assertEqual(pf.mentioned("Render the judge prompt."), set())
        self.assertNotIn("roles", pf.mentioned("Change Roles and GoalState."), "CamelCase needs two humps")
        self.assertIn("goalstate", pf.mentioned("Change GoalState."))
        self.assertEqual(pf.mentioned(None), set())


class ElsewhereTests(TreeCase):
    def setUp(self):
        super().setUp()
        self.names = pf.index(self.root)

    def test_a_name_defined_only_in_a_file_the_task_does_not_list_is_found(self):
        # goal G-0204 task T-01 as it was planned
        got = pf.elsewhere("List open goals in the judge_prompt.", ["umwayi/panel.py"], self.names)
        self.assertEqual(got, [("judge_prompt", ["deploy/shadow.py"])])

    def test_a_name_whose_file_is_listed_is_not_found(self):
        self.assertEqual(pf.elsewhere("List open goals in the judge_prompt.", ["deploy/shadow.py"], self.names), [])

    def test_a_short_name_and_a_name_many_files_define_are_left_out(self):
        self.assertEqual(pf.elsewhere("Keep seat_of as it is.", [], self.names), [], "seat_of is shorter than MIN_NAME")
        common = {"judge_prompt": {"a.py", "b.py", "c.py"}}
        self.assertEqual(pf.elsewhere("the judge_prompt", [], common), [])

    def test_at_most_six_names_are_given(self):
        many = {f"name_number{i}": {"x.py"} for i in range(20)}
        text = " ".join(f"name_number{i}." for i in range(20))
        self.assertEqual(len(pf.elsewhere(text, [], many)), pf.MAX_FOUND)


class FactsTests(TreeCase):
    def facts(self, files, context=(), text="List open goals in the judge_prompt."):
        return pf.facts(self.root, [("T-01", text, files, context)]).get("T-01", [])

    def test_a_listed_file_says_what_it_defines_and_the_name_elsewhere_is_named(self):
        got = self.facts(["umwayi/panel.py", "tests/goal/test_judge_scope.py"])
        self.assertEqual(got, ["umwayi/panel.py defines: CODES, may_answer.",
                               "The task's words match the name judge_prompt, which is defined in deploy/shadow.py: a "
                               "file the task does not list."])

    def test_a_file_named_as_context_only_does_not_count_as_elsewhere(self):
        got = self.facts(["umwayi/panel.py"], context=["deploy/shadow.py"])
        self.assertEqual(got, ["umwayi/panel.py defines: CODES, may_answer."])

    def test_a_listed_file_that_is_not_there_is_new(self):
        self.assertEqual(self.facts(["umwayi/fresh.py"], text="Add one thing."),
                         ["umwayi/fresh.py is not in the tree: the task makes it."])

    def test_test_files_docs_and_bad_paths_give_no_line(self):
        self.assertEqual(self.facts(["tests/test_x.py", "docs/a.md", "bad path.py", 7, "../../etc/x.py\n"], text="Add."), [])

    def test_a_long_file_is_cut_with_the_count_of_the_rest(self):
        (self.root / "umwayi" / "big.py").write_text("".join(f"def fn_{i}():\n    pass\n" for i in range(60)), encoding="utf-8")
        line = self.facts(["umwayi/big.py"], text="Add.")[0]
        self.assertIn("fn_39", line)
        self.assertNotIn("fn_40,", line)
        self.assertTrue(line.endswith("and 20 more."), line)

    def test_a_task_with_nothing_to_say_has_no_entry(self):
        self.assertEqual(pf.facts(self.root, [("T-01", "Add.", ["docs/a.md"], ())]), {})


class JudgeTextTests(TreeCase):
    """The text the judges of a plan read (`panelstep._plan_text`)."""

    def text(self, packets):
        from umwayi import goal as gl
        from umwayi import goalstate as gs
        with mock.patch.object(gs, "read_goal", lambda root, goal: {"text": "The goal."}), \
                mock.patch.object(gl, "make_ctx", lambda root: None), \
                mock.patch.object(gl, "_packets", lambda ctx, goal: [(p, None) for p in packets]):
            return panelstep._plan_text(self.root, "G-0204")

    def packet(self, files, context=()):
        return SimpleNamespace(id="T-01", size=60, goal="List open goals in the judge_prompt.",
                               checks=("The judge prompt renders every open goal.",), files=tuple(files),
                               context=tuple(context))

    def test_the_judges_are_given_what_umwayi_read_in_the_tree(self):
        text = self.text([self.packet(["umwayi/panel.py"])])
        self.assertIn("  files: umwayi/panel.py\n", text)
        self.assertIn("  read by umwayi in the tree: umwayi/panel.py defines: CODES, may_answer.", text)
        self.assertIn("  read by umwayi in the tree: The task's words match the name judge_prompt, which is defined in "
                      "deploy/shadow.py: a file the task does not list.", text)

    def test_a_plan_with_the_right_file_has_no_such_line(self):
        text = self.text([self.packet(["deploy/shadow.py"])])
        self.assertIn("deploy/shadow.py defines: MAX_DIFF_CHARS, judge_prompt", text)
        self.assertNotIn("does not list", text)

    def test_a_tree_that_cannot_be_read_gives_the_plan_text_as_before(self):
        with mock.patch.object(pf, "facts", mock.Mock(side_effect=OSError("no"))):
            text = self.text([self.packet(["umwayi/panel.py"])])
        self.assertIn("  files: umwayi/panel.py", text)
        self.assertNotIn("read by umwayi", text)


if __name__ == "__main__":
    unittest.main()
