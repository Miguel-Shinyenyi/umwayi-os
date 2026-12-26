"""G-0712c (owner order 2026-12-26): the trigger of the open questions for the owner files (deploy/openqlane.py). Scratch roots, a fake guide.
T1 a tool_blocked_by_rule gap files one question with stored research ids and says the fixed line;
T2 the same gap twice (a new row with the same change, and the same row again) files once and asks the guide once for a row;
T3 an answered No keeps the change closed;
T4 an unparseable or unnamed answer files nothing and the gap row stays open;
T5 at most 2 new questions in a slice;
T6 the question never reaches the amend path and no owner file is written;
T7 the driver's amend lane calls the trigger."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from deploy import openqlane
from umwayi import amend, gapfeed, openq, research, taskqueue

TODAY = "2026-12-26"


def answer(file="rules.yaml", old="ask: ls", new="allow: ls", rec="allow the read only call ls"):
    return {"file": file, "old": old, "new": new, "evidence": "failed three times", "why": "a rule asks for a read only call",
            "options": "keep the rule, or allow ls", "risk": "a wider allow", "recommended": rec}


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="oqt"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
        self.asked, self.lines, self.reply = [], [], [answer()]

    def gap(self, goal="G-M0030", task="T-01", word="tool_blocked_by_rule"):
        row, _ = taskqueue.add_row(self.root, "task", gapfeed.title(goal, task, word), "Stuck task.", TODAY, True)
        return row

    def ask(self, root, name, prompt):
        self.asked.append(prompt)
        nonce = re.search(r"UMWAYI-OWNERQ ([0-9a-f]+) ", prompt).group(1)
        r = self.reply[min(len(self.asked), len(self.reply)) - 1]
        if isinstance(r, dict):
            return "Here it is.\n`UMWAYI-OWNERQ %s %s`\n" % (nonce, json.dumps(r))
        return r.replace("NONCE", nonce)

    def ensure(self, root, topic, today, out=print):
        research.append(root, topic, "https://peps.python.org/pep-0001/", "A proposal is decided by the council, not its author.", "t", today)
        return True

    def run_lane(self, cap=2):
        return openqlane.run(self.root, ["claude", "muse"], TODAY, ask=self.ask, out=self.lines.append, cap=cap, ensure=self.ensure)


class Trigger(Case):
    def test_t1_a_blocked_gap_files_one_question_with_research(self):
        gap = self.gap()
        got = self.run_lane()
        self.assertEqual(len(got), 1)
        self.assertEqual(openq.count(self.root), 1)
        self.assertTrue([x for x in self.lines if x.startswith("Open question %s filed for rules.yaml: allow the read only call" % got[0])], self.lines)
        detail = openq.detail_path(self.root, openq.key("rules.yaml", "ask: ls", "allow: ls")).read_text(encoding="utf-8")
        self.assertIn("R-0001", detail)
        self.assertIn(gap.id, detail)
        self.assertEqual(taskqueue.find_open(self.root, "task", gap.title).id, gap.id)  # the gap row keeps going

    def test_t2_the_same_gap_twice_files_once(self):
        self.gap()
        self.assertEqual(len(self.run_lane()), 1)
        self.assertEqual(self.run_lane(), [])  # the same row: not asked again
        self.assertEqual(len(self.asked), 1)
        self.gap(task="T-02")  # another row, the same change: the guide is asked, the question is not added twice
        self.assertEqual(self.run_lane(), [])
        self.assertEqual(openq.count(self.root), 1)

    def test_t3_a_no_keeps_it_closed(self):
        self.gap()
        qid = self.run_lane()[0]
        taskqueue.answer(self.root, qid, "No, keep the rule", TODAY, revisit_if="none")
        self.gap(task="T-02")
        self.assertEqual(self.run_lane(), [])
        self.assertEqual(openq.count(self.root), 0)

    def test_t4_an_unparseable_answer_files_nothing(self):
        self.gap()
        self.gap(task="T-02")
        self.gap(task="T-03")
        self.reply = ["I think rules.yaml should change.", "UMWAYI-OWNERQ NONCE none", "UMWAYI-OWNERQ NONCE " + json.dumps(answer(file="umwayi/panel.py"))]
        self.assertEqual(self.run_lane(), [])
        self.assertEqual(openq.count(self.root), 0)
        self.assertEqual(len(taskqueue.list_rows(self.root, status="open", kind="task")), 3)
        self.assertTrue([x for x in self.lines if "not filed" in x], self.lines)

    def test_t5_the_cap_is_two_per_slice(self):
        for i in range(1, 4):
            self.gap(task="T-0%d" % i)
        self.reply = [answer(new="allow: ls%d" % i) for i in range(3)]
        self.assertEqual(len(self.run_lane()), 2)
        self.assertEqual(openq.count(self.root), 2)
        self.assertEqual(len(self.run_lane()), 1)  # the next slice takes the third
        self.assertEqual(openq.count(self.root), 3)

    def test_t6_it_never_reaches_amend_or_an_owner_file(self):
        self.gap()
        self.run_lane()
        self.assertEqual(list(amend.list_all(self.root)), [])
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")
        self.assertNotIn("amend", openqlane.__dict__)

    def test_other_causes_are_not_asked(self):
        self.gap(word="failed_tests")
        self.assertEqual(self.run_lane(), [])
        self.assertEqual(self.asked, [])


class DriverHook(unittest.TestCase):
    def test_t7_the_amend_lane_calls_the_trigger(self):
        from unittest import mock
        from tests import test_deploy_driver as base

        class C(base.Case):
            def runTest(self):
                pass
        c = C()
        c.setUp()
        try:
            d = c.driver()
            with mock.patch.object(openqlane, "run", return_value=["Q-1"]) as m:
                d.amend_lane()
                d.amend_lane()
            self.assertEqual(m.call_count, 2)
            self.assertEqual(m.call_args.kwargs["cap"], 1)
        finally:
            c.tearDown()
            c.doCleanups()  # the patches that `setUp` started must end here, or later tests in the same process read them


if __name__ == "__main__":
    unittest.main()
