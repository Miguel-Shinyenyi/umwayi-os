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

    def test_rule_b_passes_paths_said_dropped_or_not_built(self):
        put(self.root, "docs/a.md",
            "The script `tools/pr_body.py` was dropped.\n"
            "Maybe `tools/next.py` is not built.\n"
            "The old `tools/old.py` was dropped, not built.\n")
        self.assertEqual(sd.find_doc_refs(self.root), [])

    def test_rule_b_still_finds_a_missing_umwayi_path_with_no_such_words(self):
        put(self.root, "docs/a.md", "See `umwayi/missing.py` for the details.\n")
        self.assertEqual([f["key"] for f in sd.find_doc_refs(self.root)], ["doc:a.md:umwayi/missing.py"])

    def test_rule_b_real_design_doc_has_no_finding_naming_pr_body(self):
        repo = Path(__file__).resolve().parents[1]
        findings = sd.find_doc_refs(repo)
        self.assertFalse(any("tools/pr_body.py" in f["key"] for f in findings))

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
        self.assertEqual(self.said, ["Dead code scan: 9 candidates, 3 rows queued"])  # G-0655: named apart from the project scan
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
        self.assertEqual(self.said[-1], sd.LINE_SKIPPED)  # G-0655: the text names the dead code scan
        self.assertTrue(sd.maybe_run(self.root, self.home, "2026-12-24", out=self.said.append))


class Guard0512Tests(Case):
    NEVER = ("rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
             "queue.md", "main-goal.md", ".github/workflows/x.yml", "deploy/panelstep.py", "umwayi/panel.py", "deploy/shadow.py",
             "deploy/judgelog.py", "deploy/driver.py", "deploy/judgeprime.py", "deploy/autocount.py", "umwayi/goalloop.py")

    def test_no_never_path_makes_a_row_as_module_or_doc_finding(self):
        findings = []
        for rel in self.NEVER:
            findings.append({"key": "module:" + rel, "kind": "module", "file": rel, "why": "no import, test, doc or command names it"})
            findings.append({"key": "doc:a.md:" + rel, "kind": "doc", "file": "docs/a.md", "why": "names %s, which is not there" % rel})
        self.assertEqual(sd.queue(self.root, findings, WHEN), 0)
        self.assertEqual(self.rows(), [])
        self.assertTrue(all(sd.guarded(f) for f in findings))
        ok = {"key": "module:umwayi/dead0.py", "kind": "module", "file": "umwayi/dead0.py", "why": "w"}
        self.assertFalse(sd.guarded(ok))

    def test_never_files_in_the_tree_are_not_found(self):
        for rel in self.NEVER:
            if not rel.startswith(".github") and rel != "queue.md":
                put(self.root, rel)
        put(self.root, "docs/b.md", "".join("See `%s`.\n" % r for r in self.NEVER if r.startswith(("deploy/", "umwayi/"))))
        self.assertEqual([f["file"] for f in sd.find(self.root)], ["docs/a.md"])  # the one doc finding of the fixture, not a guard file
        sd.run(self.root, WHEN, out=self.said.append)
        for r in self.rows():
            self.assertFalse(sd.guarded({"file": "", "why": r.title}), r.title)

    def test_title_words_plan_and_never_delete_or_remove(self):
        self.add_dead(1)
        sd.run(self.root, WHEN, out=self.said.append)
        t = self.rows()[0].title
        self.assertTrue(t.startswith("Shadow: scan: dead code candidate: "), t)
        self.assertTrue(t.endswith("plan whether it is still needed"), t)
        self.assertFalse(any(w in (t + sd.RECOMMENDATION).lower() for w in ("delete", "remove")), t)
        long_title = sd.title({"kind": "doc", "file": "docs/a.md", "why": "x" * 400})
        self.assertLessEqual(len(long_title), 200)
        self.assertTrue(long_title.endswith("plan whether it is still needed"))

    def test_the_guard_list_is_read_live(self):
        from umwayi import goalpacket
        for name in goalpacket.PROTECTED:
            self.assertTrue(sd._never(name.rstrip("/") + ("/x" if name.endswith("/") else "")), name)

    def test_stamp_lands_in_the_home_and_nothing_in_the_repo(self):
        self.add_dead(2)

        def listing(base):
            return sorted(str(p.relative_to(base)) for p in Path(base).rglob("*") if p.is_file())
        before = listing(self.root)
        sd.maybe_run(self.root, self.home, WHEN, out=self.said.append)
        added = [f for f in listing(self.root) if f not in before]
        self.assertEqual(listing(self.home), [sd.STAMP])
        self.assertEqual(sorted(Path(self.home / sd.STAMP).parent.iterdir()), [self.home / sd.STAMP])
        for f in added:  # the only files that may appear in the tree are the queue rows' own file
            self.assertNotIn(sd.STAMP, f)
        self.assertEqual(listing(self.root).count(sd.STAMP), 0)

    def test_the_driver_gives_the_project_home_not_the_root(self):
        import types
        from deploy import driver
        said = []
        d = driver.Driver.__new__(driver.Driver)
        d.home, d.root, d.out = self.home, self.home / "root", said.append
        d.p = types.SimpleNamespace(id="x", home=str(self.home))
        d.today = lambda: WHEN
        self.root = d.root
        d.root.mkdir(parents=True, exist_ok=True)
        put(d.root, "umwayi/dead0.py")
        self.assertTrue(d.maybe_scan_dead())
        self.assertTrue((self.home / sd.STAMP).exists())
        self.assertEqual([p for p in d.root.rglob(sd.STAMP)], [])


if __name__ == "__main__":
    unittest.main()
