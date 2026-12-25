"""G-0659: the per-agent result table of a slice. Fakes only: no network, no subprocess."""
import json
import tempfile
import threading
import unittest
from pathlib import Path

from deploy import judgelog
from umwayi import agentresults as ar, panel

ROSTER = [("u-a", "claude-code"), ("u-b", "opencode"), ("u-c", "kiro")]
N = "ab12cd34"
GOOD = f"{panel.TAG} {N} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})


def stamp(root, s="S1"):
    p = Path(root) / ".umwayi"
    p.mkdir(parents=True, exist_ok=True)
    (p / "judges-out-slice.json").write_text(json.dumps({"slice": s}))


class Records(unittest.TestCase):
    def test_record_and_read_by_slice(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            self.assertTrue(ar.record(d, "u-a", "builder", "ok", 12))
            ar.record(d, "u-a", "check", "no_commit", 3, slice_stamp="OLD")
            runs = ar.read(d)
            self.assertEqual(runs, [{"a": "u-a", "r": "builder", "o": "ok", "t": 12}])

    def test_bad_input_is_refused_or_unclear(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            self.assertFalse(ar.record(d, "bad name; rm", "builder", "ok"))
            ar.record(d, "u-a", "check", "weird")
            self.assertEqual(ar.read(d), [{"a": "u-a", "r": "reader", "o": "unclear", "t": 0}])

    def test_amend_turns_ok_into_failure(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            ar.record(d, "u-a", "builder", "ok", 5)
            ar.record(d, "u-a", "builder", "no_commit", 7, amend=True)
            self.assertEqual(ar.read(d), [{"a": "u-a", "r": "builder", "o": "no_commit", "t": 7}])

    def test_two_appends_at_once(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            ts = [threading.Thread(target=lambda: [ar.record(d, "u-a", "builder", "ok", 1) for _ in range(50)]) for _ in range(2)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertEqual(len(ar.read(d)), 100)

    def test_broken_line_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            ar.record(d, "u-a", "builder", "ok")
            with open(Path(d) / ar.FILE, "a") as f:
                f.write("not json\n")
            self.assertEqual(len(ar.read(d)), 1)


class Table(unittest.TestCase):
    def runs(self):
        return [{"a": "u-a", "r": "builder", "o": "ok", "t": 9}, {"a": "u-a", "r": "tester", "o": "ok", "t": 4},
                {"a": "u-b", "r": "builder", "o": "no_commit", "t": 8}, {"a": "u-b", "r": "judge", "o": "usage_limit", "t": 2},
                {"a": "u-b", "r": "judge", "o": "usage_limit", "t": 2}]

    def test_aggregation_per_agent_and_cause(self):
        t = ar.table(self.runs(), ROSTER)
        a, b = t["rows"]
        self.assertEqual((a["agent"], a["runs"], a["ok"], a["fail"], a["roles"]), ("u-a", 2, 2, {}, ["builder", "tester"]))
        self.assertEqual((b["platform"], b["runs"], b["ok"], b["fail"]), ("opencode", 3, 0, {"no_commit": 1, "usage_limit": 2}))
        self.assertEqual(b["last"], "judge usage_limit after 2 s")

    def test_fault_rule_and_did_not_run(self):
        t = ar.table(self.runs(), ROSTER)
        self.assertEqual((t["clean"], t["faulty"], t["idle"]), (["u-a"], ["u-b"], ["u-c"]))

    def test_run_without_record_did_not_run(self):
        t = ar.table([], ROSTER)
        self.assertEqual((t["rows"], t["clean"], t["faulty"], t["idle"]), ([], [], [], ["u-a", "u-b", "u-c"]))

    def test_print(self):
        lines = ar.render(ar.table(self.runs(), ROSTER))
        self.assertEqual(lines[0], "Agent results")
        self.assertIn("| u-a | claude-code | builder, tester | 2 | 2 | none | none |", lines)
        self.assertIn("Did not run: u-c.", lines)
        self.assertTrue(lines[-1].startswith("1 agents ran without a fault, 1 with faults, 1 did not run."))
        self.assertIn("Without a fault: u-a.", lines[-1])
        self.assertIn("With faults: u-b.", lines[-1])

    def test_write_file(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            self.assertTrue(ar.write_file(d, ["Agent results"], "2026-12-25"))
            self.assertIn("## Slice S1", (Path(d) / ar.DIR / "2026-12-25.md").read_text())
            self.assertFalse(ar.write_file(d, ["x"], "../x"))


class JudgeHook(unittest.TestCase):
    def run_one(self, d, answer):
        ticks = iter(range(100, 400))
        log = judgelog.JudgeLog(lambda s: None, inner=lambda root, agent, p, *a, **k: answer, clock=lambda: float(next(ticks)), retry=False)
        log.run(d, "u-a", f"You are a judge.\nNonce: {N}")

    def test_judge_run_is_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            stamp(d)
            self.run_one(d, GOOD)
            self.run_one(d, "")
            got = [r for r in ar.read(d) if r["r"] == "judge"]
            self.assertEqual(len(got), 2)
            self.assertEqual(got[0]["o"], "ok")
            self.assertNotEqual(got[1]["o"], "ok")


if __name__ == "__main__":
    unittest.main()
