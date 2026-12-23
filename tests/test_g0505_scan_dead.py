"""G-0505: the daily dead code scan finds candidates in a fake tree and queues at most 3 rows a day. No network, no helper."""
import tempfile
import unittest
from pathlib import Path

from umwayi import scan_dead as sd, taskqueue

WHEN = "2026-12-23"


def put(root, rel, text="x = 1\n"):
    p = Path(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.home = Path(self.tmp.name) / "home"
        self.root.mkdir()
        self.said = []
        put(self.root, "umwayi/used.py")
        put(self.root, "tests/test_used.py", "from umwayi import used\n")
        put(self.root, "docs/a.md", "See `umwayi/used.py` and `umwayi/gone.py`.\nFor example `tools/sample.py`.\nPlan `tests/NAME.py`.\n")

    def add_dead(self, n):
        for i in range(n):
            put(self.root, "umwayi/dead%d.py" % i)

    def rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if r.title.startswith(sd.PREFIX)]


class FindTests(Case):
    def test_rule_a_lists_only_the_unnamed_module(self):
        self.add_dead(2)
        self.assertEqual([f["file"] for f in sd.find_modules(self.root)], ["umwayi/dead0.py", "umwayi/dead1.py"])

    def test_rule_a_cap_is_ten(self):
        self.add_dead(14)
        self.assertEqual(len(sd.find_modules(self.root)), 10)

    def test_rule_b_finds_a_missing_file_and_passes_examples_and_placeholders(self):
        self.assertEqual([f["key"] for f in sd.find_doc_refs(self.root)], ["doc:a.md:umwayi/gone.py"])

    def test_rule_c_a_stale_goal(self):
        put(self.root, ".umwayi/goals/G-0001/goal.json", "{}")
        put(self.root, ".umwayi/goals/G-0001/T-01.json", '{"state": "queued"}')
        put(self.root, ".umwayi/goals/G-0002/goal.json", "{}")
        put(self.root, ".umwayi/goals/G-0002/T-01.json", '{"state": "done"}')
        later = __import__("time").time() + 40 * 86400
        self.assertEqual([f["file"] for f in sd.find_stale_goals(self.root, later)], ["G-0001", "G-0002"][:1])
        self.assertEqual(sd.find_stale_goals(self.root), [])

    def test_the_main_goal_text_drops_what_it_names(self):
        self.add_dead(2)
        found = sd.find(self.root, "We keep dead1 for the end.")
        self.assertNotIn("umwayi/dead1.py", [f["file"] for f in found])
        self.assertIn("umwayi/dead0.py", [f["file"] for f in found])

    def test_never_paths_are_not_findings(self):
        put(self.root, "umwayi/kill.py")
        put(self.root, "umwayi/credential_x.py")
        self.assertEqual(sd.find_modules(self.root), [])


class QueueTests(Case):
    def test_at_most_three_new_rows_and_five_open(self):
        self.add_dead(8)
        n, m = sd.run(self.root, WHEN, out=self.said.append)
        self.assertEqual((n, m), (9, 3))
        self.assertEqual(self.said, ["Scan: 9 candidates, 3 rows queued"])
        sd.run(self.root, WHEN, out=self.said.append)
        self.assertEqual(len(self.rows()), 5)
        sd.run(self.root, WHEN, out=self.said.append)
        self.assertEqual(len(self.rows()), 5)

    def test_title_shape(self):
        self.add_dead(1)
        sd.run(self.root, WHEN, out=self.said.append)
        t = self.rows()[0].title
        self.assertTrue(t.startswith("Shadow: scan: dead code candidate: module umwayi/dead0.py"), t)
        self.assertLessEqual(len(t), 200)
        self.assertNotIn("|", t)

    def test_a_closed_row_is_not_added_again(self):
        self.add_dead(1)
        sd.run(self.root, WHEN, out=self.said.append)
        row = self.rows()[0]
        taskqueue.close(self.root, row.id, WHEN)
        sd.run(self.root, WHEN, out=self.said.append)
        self.assertEqual([r for r in self.rows() if r.title == row.title], [])

    def test_nothing_is_deleted(self):
        self.add_dead(2)
        sd.run(self.root, WHEN, out=self.said.append)
        self.assertTrue(Path(self.root, "umwayi/dead0.py").exists())


class DayTests(Case):
    def test_once_per_day(self):
        self.add_dead(1)
        self.assertTrue(sd.maybe_run(self.root, self.home, WHEN, out=self.said.append))
        self.assertFalse(sd.maybe_run(self.root, self.home, WHEN, out=self.said.append))
        self.assertEqual(self.said[-1], "Scan: skipped, done today")
        self.assertTrue(sd.maybe_run(self.root, self.home, "2026-12-24", out=self.said.append))


if __name__ == "__main__":
    unittest.main()
