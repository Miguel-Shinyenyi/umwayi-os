"""G-0712b (owner order 2026-12-26): open questions for the owner files. Scratch roots, no network, no helper.
O1 only a named owner file can be asked about; umwayi/panel.py and umwayi/amend.py never are;
O2 research is mandatory: a source id that is not stored refuses the question, and nothing is written;
O3 one question per file and exact change: the same proposal is not filed twice while open;
O4 a No that stands keeps the panel from filing the same question again, a different change is a new question;
O5 the row stays with the owner in shadow mode too (queuedecide.NEVER), and the owner file is never written;
O6 the owner flow lines and the slice end line show the count; none when nothing is open;
O7 an agree is listed for the owner and writes nothing."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tests import test_deploy_driver as base
from umwayi import openq, queuedecide, research, rules, taskqueue
from umwayi.errors import UsageError

TODAY = "2026-12-26"


def ask(root, path="rules.yaml", old="ask: x", new="allow: x", issue="Q-1234", sources=("R-0001",)):
    return openq.file_question(root, path, old, new, issue, "the task failed three times", "the rule blocks a read only call",
                               "keep the rule, or allow the call", "a wider allow", "allow the read only call", sources, TODAY, environ={})


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="oq"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
        research.append(self.root, "owner file change rules.yaml", "https://peps.python.org/pep-0001/",
                        "A PEP is a proposal that the council decides; the author may not decide it.", "test", TODAY)


class FileTests(Case):
    def test_o1_only_owner_files(self):
        for good in ("rules.yaml", "main-goal.md", ".github/workflows/ci.yml", "deploy/projects.json", "queue.md"):
            self.assertTrue(openq.is_owner_file(good), good)
        for bad in ("umwayi/panel.py", "umwayi/amend.py", "umwayi/openq.py", "../rules.yaml", "/etc/passwd", ".github/", ""):
            self.assertFalse(openq.is_owner_file(bad), bad)
        with self.assertRaises(UsageError):
            ask(self.root, path="umwayi/panel.py")
        self.assertEqual(openq.count(self.root), 0)

    def test_o2_research_is_mandatory(self):
        with self.assertRaises(UsageError):
            ask(self.root, sources=())
        with self.assertRaises(UsageError):
            ask(self.root, sources=("R-0009",))
        with self.assertRaises(UsageError):
            ask(self.root, issue="a sentence")
        self.assertFalse((self.root / openq.DIR).exists())
        self.assertEqual(openq.count(self.root), 0)

    def test_o3_one_question_for_one_change(self):
        row, added = ask(self.root)
        self.assertTrue(added)
        again, added2 = ask(self.root)
        self.assertFalse(added2)
        self.assertEqual(row.id, again.id)
        self.assertEqual(row.kind, "decision")
        self.assertTrue(row.title.endswith("?") and taskqueue.is_ask_title(row.title))
        self.assertIn("Everything keeps running with the file as it is until you decide.", row.recommendation)
        detail = openq.detail_path(self.root, openq.key("rules.yaml", "ask: x", "allow: x")).read_text(encoding="utf-8")
        for word in ("ask: x", "allow: x", "Q-1234", "R-0001", "Risk:", "Options:", "Recommended option:", "Evidence:"):
            self.assertIn(word, detail)
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")

    def test_o4_a_no_that_stands_is_not_asked_again(self):
        row, _ = ask(self.root)
        taskqueue.answer(self.root, row.id, "No, keep the rule", TODAY, revisit_if="none")
        again, added = ask(self.root)
        self.assertFalse(added)
        self.assertEqual(again.id, row.id)
        self.assertEqual(openq.count(self.root), 0)
        other, added = ask(self.root, new="allow: y")
        self.assertTrue(added)
        self.assertNotEqual(other.id, row.id)

    def test_o5_the_panel_never_answers_it(self):
        row, _ = ask(self.root, path="units.yaml")
        self.assertEqual(queuedecide.kept_word(row, shadow=False), "owner-file-change")
        self.assertEqual(queuedecide.kept_word(row, shadow=True), "owner-file-change")

    def test_o7_an_agree_is_listed_and_writes_nothing(self):
        row, _ = ask(self.root)
        taskqueue.answer(self.root, row.id, "Yes", TODAY, revisit_if="none")
        self.assertEqual([r.id for r in openq.agreed_rows(self.root)], [row.id])
        self.assertEqual(openq.count(self.root), 0)
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")


class DriverTests(base.Case):
    def test_o6_the_flow_and_the_end_line_show_the_count(self):
        from deploy import rootstate
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        self.assertEqual(d.open_question_lines(), [])
        self.assertFalse([x for x in d.slice_end_lines() if x.startswith("Open questions")])
        research.append(d.root, "owner file change units.yaml", "https://peps.python.org/pep-0001/", "A PEP needs a decision by the council.", "t", TODAY)
        ask(d.root, path="units.yaml")
        got = d.open_question_lines()
        self.assertEqual(got[0].split(":")[0], "Open questions for you (owner files)")
        self.assertIn(": 1.", got[0])
        self.assertEqual(len(got), 2)
        self.assertIn("Open questions: 1", d.slice_end_lines())
        state = rootstate.RootState(False, 0, (), {}, (), {})
        from unittest import mock
        with mock.patch.object(rootstate, "read", lambda r, day: state):
            d.flow_counts()
        self.assertTrue([x for x in self.out if "Open questions for you (owner files): 1." in x], self.out)


if __name__ == "__main__":
    unittest.main()
