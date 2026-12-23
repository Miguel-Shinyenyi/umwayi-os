"""G-0539 (owner, 2026-12-23): a fix try that follows a failed try gets what the earlier tries did and why they failed, in ONE block of
its prompt: files, cause, failed check and the end of the tester's output, the code map slice, a `Do not repeat these approaches` line,
and where set aside work is. The scribe notes of the earlier tries survive in the notes file. Real fix tries through `goal fix --run`
with fake agents; the first build never has the block."""
import json
import unittest

from tests.goal import runsupport as rs
from tests.goal import test_goal_fix_run_cmd as base
from tests.goal.test_fix_try_runner import fix_builder
from umwayi import handover, scribe

T1 = "T-01"
TESTF = "tests/goal/test_piece1.py"


def failing_try(n, path, evidence, files=None):
    checks = [{"n": 1, "verdict": "fail", "evidence": evidence}]
    steps = [{"prompt_to": str(path)}] + fix_builder(n, files=files)
    return [{"steps": steps, "spend": 1}, {"steps": [{"result": "UMWAYI-RESULT", "body": {"checks": checks}}], "spend": 1}]


class CarryCase(base.RunCmdCase):
    def tid(self, goal):
        return scribe.handover_id(goal, T1)

    def prompt(self, name):
        return (self.root.parent / name).read_text(encoding="utf-8")


class FixCarryTests(CarryCase):
    def test_try_two_and_three_prompts_hold_the_block_and_the_first_build_does_not(self):
        goal = self.failed_task()
        p1, p2, p3 = (self.root.parent / f"fix-prompt-{n}.txt" for n in (1, 2, 3))
        self.assertEqual(self.cmd(goal, failing_try(1, p1, "ran it: AssertionError: first 1 != 2")), 0, self.warned)
        self.cmd(goal, failing_try(2, p2, "ran it: AssertionError: second 3 != 4", files={TESTF: "y = 3\n"}))
        text1, text2 = p1.read_text(encoding="utf-8"), p2.read_text(encoding="utf-8")
        # try 1 follows a failed first build: the block names it, its files and its cause
        self.assertIn(handover.FIX_HEAD, text1)
        self.assertIn("The first build", text1)
        self.assertEqual(text1.count(handover.FIX_HEAD), 1)
        self.assertIn(handover.FIX_NOT, text1)
        self.assertIn("umwayi/piece1.py", text1.split(handover.FIX_MAP_HEAD)[1])
        # try 2 holds try 1 (files, check text, end of the output, code map slice) and the first build
        self.assertIn(handover.FIX_HEAD, text2)
        self.assertIn("Fix try 1", text2)
        self.assertIn("check 1 failed:", text2)
        self.assertIn("AssertionError: first 1 != 2", text2)
        self.assertIn("umwayi/piece1.py | ", text2.split(handover.FIX_MAP_HEAD)[1])
        not_line = [x for x in text2.splitlines() if x.startswith(handover.FIX_NOT)]
        self.assertEqual(len(not_line), 1, text2)
        self.assertIn("umwayi/piece1.py", not_line[0])
        self.assertIn("failed (check 1 failed:", not_line[0])
        self.assertLess(text2.index(handover.FIX_HEAD), text2.index("Nonce: "))

    def test_the_third_try_holds_both_earlier_tries_and_the_notes_keep_every_earlier_part(self):
        goal = self.failed_task()
        names = [self.root.parent / f"fix-p{n}.txt" for n in (1, 2, 3)]
        self.cmd(goal, failing_try(1, names[0], "boom one"))
        self.cmd(goal, failing_try(2, names[1], "boom two", files={TESTF: "y = 3\n"}))
        self.cmd(goal, failing_try(3, names[2], "boom three", files={TESTF: "y = 4\n"}))
        text3 = names[2].read_text(encoding="utf-8")
        self.assertIn("Fix try 1", text3)
        self.assertIn("Fix try 2", text3)
        self.assertIn("boom one", text3)
        self.assertIn("boom two", text3)
        self.assertNotIn("boom three", text3)
        self.assertIn(TESTF, text3.split(handover.FIX_MAP_HEAD)[1])
        self.assertIn("umwayi/piece1.py", text3.split(handover.FIX_MAP_HEAD)[1])
        notes = scribe.read(self.root, self.tid(goal))["notes"]
        self.assertIn("Try: 3", notes)
        for k in (0, 1, 2):
            self.assertIn(f"{scribe.EARLIER_TRY_HEAD}{k} by ", notes)
        self.assertLessEqual(len("\n".join(scribe.earlier_part(notes, "x", 4)).encode()), scribe.EARLIER_MAX)

    def test_a_try_with_nothing_kept_has_no_block(self):
        goal = self.failed_task()
        (self.root / ".umwayi" / "handover" / self.tid(goal) / scribe.TRIES_NAME).unlink()
        p = self.root.parent / "fix-none.txt"
        self.cmd(goal, failing_try(1, p, "x"))
        self.assertNotIn(handover.FIX_HEAD, p.read_text(encoding="utf-8"))


class BlockUnits(unittest.TestCase):
    def kept(self, tmp, rows):
        folder = tmp / ".umwayi" / "handover" / "G-1-T-01"
        folder.mkdir(parents=True)
        (folder / scribe.TRIES_NAME).write_text(json.dumps(rows), encoding="utf-8")
        return tmp

    def test_caps_hold_and_the_do_not_repeat_line_survives(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            files = [{"path": f"umwayi/{'x' * 80}{i}.py", "status": "modified", "symbols": [f"name_{j}" for j in range(12)], "tests": ["t"]}
                     for i in range(30)]
            rows = [{"try": n, "cause": "check_failed", "helper": "claude-build", "check": "check 1 failed: " + "z" * 900, "files": files,
                     "said": "s" * 900, "commit": "abcdef12"} for n in range(0, 3)]
            root = self.kept(Path(d), rows)
            text = handover.fix_block(root, "G-1-T-01", 3, cap=4096)
            self.assertLessEqual(len(text.encode()), 4096 + handover.MAX_NOT_LINE)
            self.assertTrue(text.splitlines()[-1].startswith(handover.FIX_NOT))
            self.assertIn(handover.CUT, text)
            self.assertIn("The first build", text)
            self.assertEqual(handover.fix_block(root, "G-1-T-01", 0), "")
            self.assertEqual(handover.fix_block(root, "../x", 2), "")

    def test_set_aside_and_reverted_work_is_said_not_to_be_in_the_tree(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root = self.kept(Path(d), [{"try": 1, "cause": "fix_scope", "helper": "a", "path": "docs/x.md", "files": [], "commit": "abcdef12"}])
            aside = handover.fix_block(root, "G-1-T-01", 2, outside_patch="T-01.outside.patch")
            self.assertIn("NOT in the tree", aside)
            self.assertIn("T-01.outside.patch", aside)
            gone = handover.fix_block(root, "G-1-T-01", 2, reverted=["docs/x.md"])
            self.assertIn("NOT in the tree", gone)
            kept = handover.fix_block(root, "G-1-T-01", 2)
            self.assertIn("stays on the task branch", kept)
            self.assertIn("which a fix try may not change", kept)

    def test_secrets_are_scrubbed(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root = self.kept(Path(d), [{"try": 1, "cause": "check_failed", "helper": "a", "check": "mail me at a.b@example.com", "files": []}])
            self.assertNotIn("a.b@example.com", handover.fix_block(root, "G-1-T-01", 2))


class EarlierPartUnits(unittest.TestCase):
    def notes(self, who, n, files):
        return "\n".join(["# Notes", f"Agent: {who}", f"Try: {n}", "", "## Files", *[f"- modified {f}" for f in files], "",
                          "## The last lines the builder printed (filtered)", "    did it", ""])

    def test_same_helper_earlier_try_becomes_a_part_and_older_parts_stay_in_order(self):
        one = scribe.earlier_part(self.notes("a", 1, ["x.py"]), "a", 2)
        self.assertIn("## Earlier try 1 by a", one)
        two = scribe.earlier_part(self.notes("a", 2, ["y.py"]) + "\n".join(one), "a", 3)
        heads = [x for x in two if x.startswith(scribe.EARLIER_TRY_HEAD)]
        self.assertEqual(heads, ["## Earlier try 1 by a", "## Earlier try 2 by a"])

    def test_same_try_same_helper_gives_nothing_and_oldest_goes_first_past_the_cap(self):
        self.assertEqual(scribe.earlier_part(self.notes("a", 2, ["y.py"]), "a", 2), [])
        big = scribe.earlier_part(self.notes("a", 1, [f"{'f' * 200}{i}.py" for i in range(100)]), "a", 2)
        more = scribe.earlier_part(self.notes("a", 2, ["y.py"]) + "\n".join(big), "a", 3)
        self.assertLessEqual(len("\n".join(more).encode()), scribe.EARLIER_MAX)
        self.assertIn("## Earlier try 2 by a", more)


if __name__ == "__main__":
    unittest.main()
