"""G-0687a (Q-1377, Q-1374): the tests that pin a task's files are named in the builder and tester prompts, stored as research, and
the builder report is checked for `Pins read:` and a research id. Standard library only."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalrun, pinning, research

ON = {"UMWAYI_RESEARCH": "1"}
TODAY = "2026-12-26"


def make_root():
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    (root / "tests").mkdir()
    (root / "tests" / "test_one.py").write_text("import unittest\nfrom umwayi import widget\n\nwidget.run()\n", encoding="utf-8")
    (root / "tests" / "test_guard.py").write_text(
        "from pathlib import Path\nfor p in Path('umwayi').rglob('*.py'):\n    assert 'bad' not in p.read_text()\n# umwayi/ is scanned\n"
        "FOLDER = 'umwayi'\n", encoding="utf-8")
    (root / "tests" / "test_names.py").write_text("PATH = 'umwayi/widget.py'\n", encoding="utf-8")
    (root / "tests" / "test_other.py").write_text("import json\n", encoding="utf-8")
    return tmp, root


def packet():
    return types.SimpleNamespace(goal="Add the thing.", context=["umwayi/widget.py"], checks=["A test passes."],
                                 files=["umwayi/widget.py"], budget_uu=1)


class Finding(unittest.TestCase):
    def test_import_name_and_guard_are_found_with_a_line(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        got = pinning.pinning_tests(root, ["umwayi/widget.py"])
        by = {e["test"]: e for e in got}
        self.assertEqual(set(by), {"tests/test_one.py", "tests/test_guard.py", "tests/test_names.py"})
        self.assertEqual((by["tests/test_one.py"]["kind"], by["tests/test_one.py"]["line"]), ("imports", 2))
        self.assertEqual(by["tests/test_names.py"]["kind"], "names")
        self.assertEqual(by["tests/test_guard.py"]["kind"], "guard")
        self.assertGreaterEqual(by["tests/test_guard.py"]["count"], 2)
        self.assertIn("umwayi", by["tests/test_guard.py"]["text"])

    def test_caps_and_a_missing_folder(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        for i in range(30):
            (root / "tests" / f"test_n{i}.py").write_text("from umwayi import widget\n", encoding="utf-8")
        self.assertLessEqual(len(pinning.pinning_tests(root, ["umwayi/widget.py"])), pinning.MAX_PINS)
        self.assertTrue(any(e["kind"] == "guard" for e in pinning.pinning_tests(root, ["umwayi/widget.py"])))  # imports do not crowd it out
        self.assertEqual(pinning.pinning_tests(root / "nothing", ["umwayi/widget.py"]), [])
        self.assertEqual(pinning.pinning_tests(root, []), [])
        self.assertEqual(pinning.pinning_tests(root, ["tests/test_one.py"]), [])


class Prompts(unittest.TestCase):
    def pins(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        return pinning.pinning_tests(root, ["umwayi/widget.py"])

    def test_builder_prompt_has_the_section_and_the_report_line(self):
        text = goalrun.builder_prompt(packet(), "G-0001", "T-01", "br", TODAY, "nonce1", pins=self.pins())
        self.assertIn("Tests that pin these files", text)
        self.assertIn("tests/test_one.py:2", text)
        self.assertIn("`Pins read:", text)
        self.assertNotIn("Tests that pin these files", goalrun.builder_prompt(packet(), "G-0001", "T-01", "br", TODAY, "nonce1"))

    def test_tester_prompt_names_at_most_five_modules_and_keeps_the_scope_rule(self):
        pins = [{"test": f"tests/test_{i}.py", "kind": "imports", "line": 1, "text": "x", "count": 1, "file": "umwayi/widget.py"}
                for i in range(9)]
        text = goalrun.tester_prompt(packet(), "br", "a" * 40, "nonce1", pins=pins)
        self.assertEqual(text.count("tests/test_"), pinning.MAX_TESTER)
        self.assertIn(goalrun.TESTER_TEST_SCOPE, text)
        self.assertIn("never a suite", text)


class Store(unittest.TestCase):
    def test_a_repo_path_with_a_line_is_a_source(self):
        self.assertTrue(research._source_ok("tests/test_one.py:12"))
        self.assertFalse(research._source_ok("tests/test_one.py:abc"))
        self.assertFalse(research._source_ok("../tests/x.py:3"))
        self.assertFalse(research._source_ok("a b.py:3"))

    def test_pins_are_stored_once_and_do_not_end_the_web_collection(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        pins = pinning.pinning_tests(root, ["umwayi/widget.py"])
        topic = "widget runner for goals"
        first = research.keep_pins(root, topic, pins, TODAY)
        self.assertEqual(len(first), research.MAX_PIN_ITEMS)
        self.assertEqual(research.keep_pins(root, topic, pins, TODAY), [])
        self.assertTrue(all(i["who"] == research.PINS_WHO and ":" in i["source"] for i in research.load(root)))
        self.assertTrue(research.needs_collect(root, topic, TODAY))
        ok, _ = research.check_reply(root, "Sources: " + first[0]["id"], topic, TODAY)
        self.assertTrue(ok)


class Report(unittest.TestCase):
    def fake(self, root, pins, web):
        said = []

        class Fake:
            goal, task = "G-0001", "T-01"
            env = mock.Mock(when=lambda: TODAY + "T00:00:00")
            research_topic = lambda self: "widget runner for goals"  # noqa: E731
            task_pins = lambda self: pins  # noqa: E731
            say = lambda self, t: said.append(t)  # noqa: E731
            keep_why = lambda self, lines: said.extend(lines)  # noqa: E731
            story_refusals = lambda self, kind=None: 99  # noqa: E731  G-0689b: the refusals of the task are used up, so the report is a note as before; the failing try is tested in test_g0689b_partials
        Fake.root = str(root)
        if web:
            research.append(root, "widget runner for goals", "https://docs.example.org/widget", "a widget runner copies queues", "x", TODAY)
        return Fake(), said

    def run_it(self, fake, tail):
        with mock.patch.dict(os.environ, ON):
            goalrun._Run.check_builder_report(fake, mock.Mock(reader=mock.Mock(tail=tail)))

    def test_no_pins_read_line_is_a_note_and_no_research_has_its_line(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        fake, said = self.fake(root, [{"test": "tests/test_one.py"}], web=False)
        self.run_it(fake, ["done"])
        text = "\n".join(said)
        self.assertIn(pinning.LINE_NO_READ, text)
        self.assertIn(pinning.LINE_NO_RESEARCH_PINS, text)

    def test_report_without_a_research_id_is_refused_when_research_exists(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        fake, said = self.fake(root, [{"test": "tests/test_one.py"}], web=True)
        self.run_it(fake, ["Pins read: tests/test_one.py", "Research: none"])
        text = "\n".join(said)
        self.assertIn(pinning.LINE_NO_SOURCE, text)
        self.assertNotIn(pinning.LINE_NO_READ, text)

    def test_report_with_pins_and_an_id_prints_nothing(self):
        tmp, root = make_root()
        self.addCleanup(tmp.cleanup)
        fake, said = self.fake(root, [{"test": "tests/test_one.py"}], web=True)
        self.run_it(fake, ["Pins read: tests/test_one.py", "Sources: R-0001"])
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
