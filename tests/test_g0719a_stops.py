"""G-0719a (guide review G-0413, notes 1 and 4). The one list of stops that hold a panel merge is in docs/panel.md and is pinned
against the code: each word is a real stop word of `panelstep.merge`, and the guard file answer is what `panel.never_delegated` says."""
import inspect
import unittest
from pathlib import Path

from deploy import panelstep, shadow
from umwayi import panel

DOC = (Path(__file__).resolve().parent.parent / "docs" / "panel.md").read_text(encoding="utf-8")
SECTION = DOC.split("### What still holds a panel merge", 1)[1].split("### Shadow mode", 1)[0]
WORDS = ("kill_switch", "unreadable", "head_moved", "never_list", "guard_list", "behind_main", "split", "ci_not_green", "conflict", "chain_not_whole",
         "not_three_agents", "goal_merge", "gate_asks", "STOP-MERGE", "owner_said_stop", "backup_failed", "fix")


class Stops(unittest.TestCase):
    def test_the_doc_names_each_stop(self):
        for w in WORDS:
            self.assertIn(w, SECTION, w)

    def test_each_word_is_in_the_merge_code_or_the_panel(self):
        src = inspect.getsource(panelstep.merge) + inspect.getsource(panelstep.finish) + inspect.getsource(panel.never_delegated) + inspect.getsource(panel.merge_problem) + inspect.getsource(panel.panel_result)
        for w in WORDS:
            if w in ("goal_merge", "STOP-MERGE", "split", "fix"):
                continue
            self.assertIn(w, src, w)
        self.assertEqual(panelstep.VETO_FILE, "STOP-MERGE")
        self.assertIn("ask_merge_full", inspect.getsource(panelstep.merge))

    def test_guard_files_as_the_doc_says(self):
        self.assertEqual(panel.never_delegated(["umwayi/panel.py"]), "guard_list")
        self.assertIsNone(panel.never_delegated(["umwayi/panel.py"], shadow=True))
        for p in ("umwayi/logbook.py", "umwayi/amend.py"):
            self.assertIsNone(panel.never_delegated([p]), p)
            self.assertIsNone(panel.never_delegated([p], shadow=True), p)
        self.assertIn("`umwayi/logbook.py` and `umwayi/amend.py` are NOT on the never list", DOC)
        self.assertNotIn("`umwayi/panel.py` and `umwayi/amend.py` are guard files", DOC)

    def test_the_owner_stop_reader_is_gone(self):
        self.assertFalse(hasattr(shadow, "owner_stop_first_line"))
        self.assertFalse(hasattr(shadow, "pr_author_and_stop"))
        self.assertLessEqual(len(DOC.splitlines()), 599)


if __name__ == "__main__":
    unittest.main()
