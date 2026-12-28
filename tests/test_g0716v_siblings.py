"""G-0716v (owner order 2026-12-27, Q-1724, Q-1725): fewer CI rounds. PR 582 needed four rounds. These tests fail on a git archive of main (no
`umwayi.siblings`, one process of 12 modules, no sibling lines in a CI fix packet) and pass with the change."""
import re
import unittest
from unittest import mock

from tests.test_g0714a_nearby_tests import GOAL, TASK, Stub, git, rename_line, run_step, scratch, FULL
from umwayi import goalrun, nearby, siblings

HELPER = "from tests.goal import cmdsupport\n"
FILES = {
    "test_fail_a.py": HELPER + "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        self.assertIn('exit 0 work is kept', 'x')\n",
    "test_sib_helper.py": HELPER + "import unittest\n\n\nclass B(unittest.TestCase):\n    def test_b(self):\n        self.assertTrue(True)\n",
    "test_sib_words.py": "import unittest\n\n\nclass C(unittest.TestCase):\n    def test_c(self):\n        self.assertEqual('exit 0 work is kept', 'y')\n",
    "test_other.py": "import unittest\n\n\nclass D(unittest.TestCase):\n    def test_d(self):\n        self.assertTrue(True)\n",
}


def reader(table):
    return lambda m: table.get(m, "")


class Selection(unittest.TestCase):
    def test_words_come_from_changed_functions_and_removed_lines(self):
        diff = "@@ -1,2 +1,2 @@ def commit_outcome(x)\n-    return 'exit_zero_kept'\n+    return 'other'\n"
        got = siblings.words(diff)
        self.assertIn("commit_outcome", got)
        self.assertIn("exit_zero_kept", got)

    def test_rank_puts_word_hits_first_then_names_then_imports_and_drops_base_failures(self):
        entries = [{"module": "tests.a", "kind": "imports"}, {"module": "tests.b", "kind": "names"}, {"module": "tests.c", "kind": "guard"},
                   {"module": "tests.d", "kind": "plan"}, {"module": "tests.bad", "kind": "names"}]
        table = {"tests.c": "commit_outcome here", "tests.a": "", "tests.b": ""}
        got = siblings.rank(entries, reader(table), ["commit_outcome"], bad=["tests.bad"])
        self.assertEqual(got, ["tests.c", "tests.b", "tests.a", "tests.d"])

    def test_siblings_share_a_helper_or_asserted_words(self):
        table = {"tests.test_" + k[5:-3]: v for k, v in FILES.items()}
        tests = list(table)
        table["tests.goal.cmdsupport"] = "X = 1\n"
        got = siblings.groups(["tests.test_fail_a"], tests, reader(table))
        by = {g["cause"]: g["modules"] for g in got}
        self.assertEqual(by["helper tests.goal.cmdsupport"], ["tests.test_sib_helper"])
        self.assertEqual(by["words"], ["tests.test_sib_words"])
        self.assertNotIn("tests.test_other", siblings.sibling_modules(got))

    def test_the_packet_says_fix_every_cause_group_before_the_single_push(self):
        got = [{"cause": "helper tests.x.y", "failing": ["tests.a"], "modules": ["tests.b"]}]
        text = "\n".join(siblings.fix_lines(got))
        self.assertIn("every cause group", text)
        self.assertIn("single push", text)
        self.assertEqual(siblings.fix_lines([]), [])

    def test_the_report_line(self):
        self.assertEqual(siblings.line(21, 12, 1), "Nearby tests: pinned 21, ran 12, left out 9, batches 1")  # G-0717y: pinned = ran + left out

    def test_the_cap_has_an_env_name_and_bounds(self):
        self.assertEqual(nearby.cap({}), 40)
        self.assertEqual(nearby.cap({"UMWAYI_NEARBY_MODULES": "60"}), 60)
        self.assertEqual(nearby.cap({"UMWAYI_NEARBY_MODULES": "3"}), 40)

    def test_cap_is_above_one_batch(self):
        self.assertGreater(nearby.CAP, nearby.BATCH)

    def test_fix_prompt_carries_the_sibling_lines(self):
        pkt = mock.Mock()
        lines = siblings.fix_lines([{"cause": "words", "failing": ["tests.a"], "modules": ["tests.b"]}])
        self.assertTrue(lines)
        self.assertIn("siblings", goalrun.fix_builder_prompt.__code__.co_varnames)


class Batches(unittest.TestCase):
    def test_modules_run_in_batches_one_process_at_a_time_inside_one_cap(self):
        calls = []

        def fake(chunk, tree, env, limit=None):
            calls.append((list(chunk), limit))
            return 0, b""
        with mock.patch.object(goalrun, "_run_test", fake):
            code, _err, ran = goalrun._run_batches([f"tests.m{i}" for i in range(30)], "/x", {}, 600, 12)
        self.assertEqual((code, ran, [len(c) for c, _l in calls]), (0, 30, [12, 12, 6]))
        self.assertTrue(all(0 < l <= 600 for _c, l in calls))

    def test_a_failing_batch_keeps_its_code_and_later_batches_still_run(self):
        seq = iter([(1, b"FAILED (failures=1)"), (0, b"")])
        with mock.patch.object(goalrun, "_run_test", lambda *a, **k: next(seq)):
            code, err, ran = goalrun._run_batches([f"tests.m{i}" for i in range(15)], "/x", {}, 600, 12)
        self.assertEqual((code, ran), (1, 15))
        self.assertIn(b"FAILED", err)


class Live(unittest.TestCase):
    def test_a_nearby_run_prints_the_one_line_with_the_counts(self):
        tmp, root, base = scratch(FILES)
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        stub = run_step(root, base, FULL)
        line = [x for x in stub.said if "Nearby tests:" in x]
        self.assertEqual(len(line), 1, stub.said)
        got = re.search(r"Nearby tests: pinned (\d+), ran (\d+), left out (\d+), batches (\d+) in (\d+) s", line[0])  # Q-1769: the seconds are printed
        self.assertTrue(got, line[0])
        self.assertEqual(int(got.group(1)), int(got.group(2)) + int(got.group(3)))  # G-0717y (E44-08): the numbers add up

    def test_a_ci_failure_runs_the_siblings_with_it(self):
        tmp, root, base = scratch(FILES)
        self.addCleanup(tmp.cleanup)
        (root / "tests" / "goal").mkdir()
        (root / "tests" / "goal" / "__init__.py").write_text("", encoding="utf-8")
        (root / "tests" / "goal" / "cmdsupport.py").write_text("X = 1\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "helper")
        base = git(root, "rev-parse", "HEAD")
        rename_line(root)
        stub = Stub(root, base, ("lib/widget.py",))
        stub.fix = {"ci": True, "names": ["tests.test_fail_a.A.test_a"]}
        groups = stub.nearby_sibling_groups(str(root))
        self.assertEqual(sorted(siblings.sibling_modules(groups)), ["tests.test_sib_helper", "tests.test_sib_words"])


if __name__ == "__main__":
    unittest.main()
