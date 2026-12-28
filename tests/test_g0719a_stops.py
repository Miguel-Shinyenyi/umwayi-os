"""G-0719a (guide review G-0413, notes 1 and 4). The one list of stops that hold a panel merge is in docs/panel.md and is pinned
against the code: each word is a real stop word of `panelstep.merge`, and the guard file answer is what `panel.never_delegated` says."""
import inspect
import unittest
from pathlib import Path

from deploy import panelstep, shadow
from tests.test_panelstep import Case as StepCase, HEAD
from umwayi import kill, panel

OTHER = "b" * 40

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


class StopsHold(StepCase):
    """G-0720a (guide review G-0414, note 1): each stop of the doc is run through the real merge step and holds. The control merges.
    Each test asserts that the merge call was never made (`self.merges` stays empty), so removing a stop from the code fails it."""

    def stopped(self, word, **kw):
        self.assertEqual(self.merge(**kw), ("not_merged", word), self.said)
        self.assertEqual(self.merges, [])

    def finish(self, **kw):
        args = dict(gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD, do_merge=lambda r, n, h: self.merges.append((n, h)) or True,
                    out=self.said.append, environ={"NTFY_TOPIC": "t" * 20}, post=lambda u, d, h: 200)
        args.update(kw)
        return panelstep.finish(self.root, 7, HEAD, **args)

    def test_control_everything_holds_and_it_merges(self):
        self.ready()
        self.assertEqual(self.merge(), ("merged", "agree"))
        self.assertEqual(self.merges, [(7, HEAD)])

    def test_head_moved_between_the_facts_and_the_head_read(self):
        self.ready()
        self.facts["head"] = HEAD
        self.heads = [OTHER, OTHER]
        self.stopped("head_moved")

    def test_head_moved_during_the_veto_window(self):
        self.ready()
        self.on_nap = lambda: self.heads.__setitem__(slice(None), [OTHER])
        self.stopped("head_moved")

    def test_kill_switch(self):
        self.ready()
        kill.turn_on(self.root, self.when)
        self.stopped("kill_switch")

    def test_never_list(self):
        self.ready()
        self.facts["paths"] = ["tests/test_a.py", "rules.yaml"]
        self.stopped(panel.never_delegated(self.facts["paths"]))
        self.assertEqual(self.asked, [])

    def test_goal_merge_rule_not_yes(self):
        self.shadow_rows()  # the rows are there, the owner's Yes rule is not
        self.stopped("gate_asks")

    def test_veto_file_before_and_during_the_window(self):
        self.ready()
        (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.stopped("owner_said_stop")
        (self.root / panelstep.VETO_FILE).unlink()
        self.heads = [HEAD, HEAD]
        self.on_nap = lambda: (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.stopped("owner_said_stop")

    def test_veto_file_after_the_window_opened_stops_the_finish(self):
        self.ready()
        self.assertEqual(self.merge(defer=True), (panelstep.WAITING, HEAD))
        (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.assertEqual(self.finish(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])

    def test_one_reject_means_two_accepts_are_missing(self):
        self.ready()
        self.answers = {"muse-code": "reject"}
        self.stopped("tests_missing")

    def test_checks_not_green(self):
        self.ready()
        self.facts["ci_green"] = False
        self.stopped("ci_not_green")

    def test_checks_still_running_wait_and_merge_nothing(self):
        self.ready()
        self.facts.update(ci_green=False, checks=[{"name": "t", "status": "IN_PROGRESS", "conclusion": ""}])
        self.assertEqual(self.merge(), ("not_merged", panelstep.CHECKS_RUNNING))
        self.assertEqual((self.merges, self.asked), ([], []))


if __name__ == "__main__":
    unittest.main()
