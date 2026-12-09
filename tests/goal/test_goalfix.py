"""G-0016 T-01: the failure reader. `fix_packet` turns a failed or needs-owner task into a fix packet, and `read_fix`
reads one from a goal folder without changing it (docs/goal-fix-loop-design.md, part 1)."""

import hashlib
import json
import os
import unittest

from tests.goal import goalsupport
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

GOAL = "G-0012"
SECRET = "G0016-SECRET-log-text-never-copied"
TIP = "0123456789abcdef0123456789abcdef01234567"


def packet(checks=3):
    return {"id": "T-01", "goal": "Do the numbered piece of work number 1 now.", "context": ["docs/goals.md"],
            "checks": [f"Check number {i} of the piece can be answered pass or fail." for i in range(1, checks + 1)],
            "outcome": {"status_file": f"docs-parts/status-log/{GOAL}-T-01.md",
                        "limits_file": f"docs-parts/known-limits/{GOAL}-T-01.md", "branch": "umwayi/g-0012-t-01"},
            "size": 40, "model": "sonnet", "effort": "high", "files": ["umwayi/piece1.py", "tests/goal/test_piece1.py"],
            "budget_uu": 30}


def record(state="failed", reason="tester", checks=3):
    return {"version": 1, "id": "T-01", "state": state, "reason": reason, "seq": 3, "dropped": False,
            "packet": packet(checks), "sha256": "", "approval": None, "base": "", "branch": "umwayi/g-0012-t-01",
            "tip": TIP, "commit": "", "spent_uu": 7}


def ev(kind, **data):
    return {"n": 1, "at": "2026-12-08T00:00:00Z", "kind": kind, "data": data, "crc": "00000000"}


def tester_run(verdicts):
    return [ev("started", role="tester", agent="kiro-test", cap_uu=5, pid=1)] + [
        ev("check_result", n=i, verdict=v) for i, v in enumerate(verdicts, 1)]


class FixPacketTests(unittest.TestCase):
    def test_max_tries_is_three(self):
        self.assertEqual(gf.MAX_TRIES, 3)
        self.assertTrue(callable(gf.fix_packet) and callable(gf.read_fix))

    def test_the_goal_sentence_is_the_fix_sentence_and_packet_from_dict_accepts_it(self):
        out = gf.fix_packet(GOAL, record(), tester_run(("pass", "fail", "pass")), 1)
        self.assertEqual(out["packet"]["goal"], "Fix the failing checks of task T-01 of goal G-0012.")
        p = gp.packet_from_dict(out["packet"])
        self.assertEqual(p.goal, "Fix the failing checks of task T-01 of goal G-0012.")
        self.assertEqual(p.id, "T-01")

    def test_every_other_field_equals_the_original_packet(self):
        original = packet()
        out = gf.fix_packet(GOAL, record(), tester_run(("fail", "pass", "pass")), 2)["packet"]
        self.assertEqual(set(out), set(gp.PACKET_KEYS))
        for key in gp.PACKET_KEYS:
            if key == "goal":
                self.assertNotEqual(out[key], original[key])
            else:
                with self.subTest(field=key):
                    self.assertEqual(out[key], original[key])

    def test_the_fix_part_holds_the_try_the_reason_and_the_bad_checks(self):
        events = tester_run(("fail", "pass", "unclear"))
        fix = gf.fix_packet(GOAL, record("failed", "tester"), events, 2)["fix"]
        self.assertEqual(fix["try_n"], 2)
        self.assertEqual(fix["reason"], "tester")
        self.assertEqual(fix["checks"], [1, 3])
        self.assertEqual((fix["state"], fix["branch"], fix["tip"]), ("failed", "umwayi/g-0012-t-01", TIP))

    def test_a_needs_owner_task_gives_its_reason_and_unclear_checks(self):
        events = tester_run(("pass", "unclear", "pass"))
        fix = gf.fix_packet(GOAL, record("needs owner", "unclear"), events, 1)["fix"]
        self.assertEqual((fix["state"], fix["reason"], fix["checks"]), ("needs owner", "unclear", [2]))

    def test_only_the_last_tester_run_counts(self):
        events = tester_run(("fail", "fail", "fail")) + [ev("started", role="builder", agent="claude-build", cap_uu=5, pid=2)]
        events += tester_run(("pass", "pass", "fail"))
        self.assertEqual(gf.fix_packet(GOAL, record(), events, 1)["fix"]["checks"], [3])

    def test_a_number_outside_the_checks_or_not_whole_is_left_out(self):
        events = tester_run(()) + [ev("check_result", n=9, verdict="fail"), ev("check_result", n=True, verdict="fail"),
                                   ev("check_result", n="2", verdict="fail"), ev("check_result", n=2, verdict="fail")]
        self.assertEqual(gf.fix_packet(GOAL, record(), events, 1)["fix"]["checks"], [2])

    def test_a_task_that_is_not_failed_needs_owner_or_in_review_is_refused(self):
        # G-0033 T-01: a task in review takes a fix too (its pull request failed CI), so in review is not in this list
        for state, reason in (("queued", "approved"), ("running", "start"),
                              ("merged", "observed"), ("stopped", "owner"), ("plan", ""), ("dropped", "")):
            with self.subTest(state=state):
                with self.assertRaises(ValueError):
                    gf.fix_packet(GOAL, record(state, reason), (), 1)

    def test_a_try_of_0_or_max_tries_plus_1_is_refused(self):
        for bad in (0, gf.MAX_TRIES + 1, -1, True, "1", None):
            with self.subTest(try_n=bad):
                with self.assertRaises(ValueError):
                    gf.fix_packet(GOAL, record(), (), bad)
        for good in range(1, gf.MAX_TRIES + 1):
            self.assertEqual(gf.fix_packet(GOAL, record(), (), good)["fix"]["try_n"], good)

    def test_a_reason_that_does_not_belong_to_the_state_is_refused(self):
        with self.assertRaises(ValueError):
            gf.fix_packet(GOAL, record("failed", "unclear"), (), 1)

    def test_fix_packet_does_not_change_its_input(self):
        r = record()
        before = json.dumps(r, sort_keys=True)
        gf.fix_packet(GOAL, r, tester_run(("fail",)), 1)
        self.assertEqual(json.dumps(r, sort_keys=True), before)


def snapshot(base):
    """Every path under `base` with its kind, mode, size, mtime and content hash."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(base):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            digest = ""
            if os.path.isfile(p) and not os.path.islink(p):
                with open(p, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
            out[os.path.relpath(p, base)] = (st.st_mode, st.st_size, st.st_mtime_ns, digest)
    return out


class ReadFixTests(goalsupport.GoalCase):
    def failed_goal(self, verdicts=("fail",)):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "running", "start")
        w = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("started", {"role": "tester", "agent": "kiro-test", "cap_uu": 5, "pid": 42})
        for i, v in enumerate(verdicts, 1):
            w.append("check_result", {"n": i, "verdict": v})
        self.move(goal, "T-01", "failed", "tester")
        # log text and a diff that the reader must never copy
        with open(gs.events_path(self.root, goal, "T-01"), "ab") as f:
            f.write(f'{{"text": "{SECRET}"}}\n'.encode("utf-8"))
        gdir = gs.goal_dir(self.root, goal)
        (gdir / "tester.log").write_text(f"FAIL: test_x (m.C.test_x)\n{SECRET}\n", encoding="utf-8")
        (gdir / "T-01.diff").write_text(f"diff --git a/x b/x\n+{SECRET}\n", encoding="utf-8")
        return goal

    def test_read_fix_leaves_the_goal_folder_unchanged_and_holds_no_log_text_or_diff(self):
        goal = self.failed_goal()
        umwayi_dir = self.root / ".umwayi"
        before, root_before = snapshot(umwayi_dir), snapshot(self.root)
        out = gf.read_fix(self.root, goal, "T-01", 1)
        self.assertEqual(snapshot(umwayi_dir), before)
        self.assertEqual(snapshot(self.root), root_before)
        text = json.dumps(out)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("diff --git", text)
        self.assertNotIn("FAIL:", text)
        self.assertEqual(set(out), {"packet", "fix"})
        self.assertEqual(out["fix"]["checks"], [1])
        self.assertEqual(out["fix"]["reason"], "tester")
        self.assertEqual(out["packet"]["goal"], f"Fix the failing checks of task T-01 of goal {goal}.")
        gp.packet_from_dict(out["packet"])

    def test_read_fix_refuses_a_queued_task_and_changes_nothing(self):
        goal = self.approved(n=1)
        before = snapshot(self.root)
        with self.assertRaises(ValueError):
            gf.read_fix(self.root, goal, "T-01", 1)
        self.assertEqual(snapshot(self.root), before)

    def test_read_fix_of_a_missing_goal_makes_no_folder(self):
        before = snapshot(self.root)
        with self.assertRaises(gs.GoalError):
            gf.read_fix(self.root, "G-0099", "T-01", 1)
        self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
