"""G-0057 T-01: a task with no failed check gets a fix packet with its own goal, checks and files, and a fix part that
tells the builder to finish the work on the task branch."""

import json
import unittest

from tests.goal import goalsupport
from tests.goal.test_goalfix import GOAL, SECRET, TIP, packet, record, snapshot, tester_run
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalrun
from umwayi import goalstate as gs

SENTENCE = "Fix the failing checks of task T-01 of goal G-0012."


class FinishPacketTests(unittest.TestCase):
    def test_no_failed_check_keeps_the_original_goal(self):
        for events in ((), tester_run(("pass", "pass", "pass"))):
            with self.subTest(events=len(events)):
                out = gf.fix_packet(GOAL, record(), events, 1)
                self.assertEqual(out["packet"]["goal"], packet()["goal"])
                self.assertNotEqual(out["packet"]["goal"], SENTENCE)

    def test_the_packet_keeps_checks_and_files_unchanged(self):
        original = packet()
        out = gf.fix_packet(GOAL, record(), (), 1)["packet"]
        self.assertEqual(out, original)
        self.assertEqual(out["checks"], original["checks"])
        self.assertEqual(out["files"], original["files"])

    def test_the_fix_part_tells_the_builder_to_finish_on_the_task_branch(self):
        fix = gf.fix_packet(GOAL, record(), (), 1)["fix"]
        self.assertEqual(fix["checks"], [])
        self.assertIn("finish", fix["finish"])
        self.assertIn("task branch", fix["finish"])
        prompt = goalrun.fix_builder_prompt(gf.gp.packet_from_dict(packet()), fix, GOAL, "T-01", "umwayi/g-0012-t-01",
                                            "2026-12-09", "0123456789abcdef")
        self.assertIn(fix["finish"], prompt)
        self.assertNotIn("Make the failing acceptance checks", prompt)

    def test_a_failed_check_still_gets_the_fix_sentence(self):
        out = gf.fix_packet(GOAL, record(), tester_run(("pass", "fail", "pass")), 1)
        self.assertEqual(out["packet"]["goal"], SENTENCE)
        self.assertEqual(out["fix"]["checks"], [2])
        self.assertNotIn("finish", out["fix"])

    def test_in_review_without_branch_and_tip_is_still_refused(self):
        for branch, tip in (("", ""), ("umwayi/g-0012-t-01", ""), ("", TIP), ("bad branch", TIP)):
            with self.subTest(branch=branch, tip=bool(tip)):
                r = record("in review", "checked")
                r["branch"], r["tip"] = branch, tip
                with self.assertRaises(ValueError):
                    gf.fix_packet(GOAL, r, tester_run(("pass", "pass", "pass")), 1)


class ReadFinishTests(goalsupport.GoalCase):
    def test_read_fix_writes_nothing_and_holds_no_log_text(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "running", "start")
        w = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("started", {"role": "builder", "agent": "claude-build", "cap_uu": 5, "pid": 42})
        self.move(goal, "T-01", "failed", "builder")
        with open(gs.events_path(self.root, goal, "T-01"), "ab") as f:
            f.write(f'{{"text": "{SECRET}"}}\n'.encode("utf-8"))
        gdir = gs.goal_dir(self.root, goal)
        (gdir / "builder.log").write_text(f"{SECRET}\n", encoding="utf-8")
        (gdir / "T-01.diff").write_text(f"diff --git a/x b/x\n+{SECRET}\n", encoding="utf-8")
        before = snapshot(self.root)
        out = gf.read_fix(self.root, goal, "T-01", 1)
        self.assertEqual(snapshot(self.root), before)
        text = json.dumps(out)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("diff --git", text)
        self.assertEqual(out["fix"]["checks"], [])
        self.assertEqual(out["fix"]["finish"], gf.FINISH_TEXT)
        self.assertNotIn("Fix the failing checks", out["packet"]["goal"])


if __name__ == "__main__":
    unittest.main()
