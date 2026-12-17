"""Q-0767: the shadow guard in goalci fails diffs that drop a test name or delete most test lines."""

import unittest

from umwayi import goalci


OLD = """import unittest

class Sample(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)

    def test_two(self):
        self.assertTrue(True)
"""

DROP_TWO = """import unittest

class Sample(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)
"""

OLD_LONG = """import unittest

HELPER = 1
EXTRA = 2
MORE = 3
PADDING = 4

class Sample(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)
        self.assertTrue(True)
        self.assertTrue(True)

    def test_two(self):
        self.assertTrue(True)
        self.assertTrue(True)
        self.assertTrue(True)
"""

SHORT_KEPT = """import unittest

class Sample(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)
    def test_two(self):
        self.assertTrue(True)
"""

ADDED = OLD + """
    def test_three(self):
        self.assertTrue(True)
"""

PATH = "tests/goal/test_sample.py"

DIFF_DROP = """diff --git a/tests/goal/test_sample.py b/tests/goal/test_sample.py
--- a/tests/goal/test_sample.py
+++ b/tests/goal/test_sample.py
@@ -1,8 +1,5 @@
 import unittest
-def test_one():
-    assert True
-
 def test_two():
     assert True
"""

DIFF_BULK = """diff --git a/tests/goal/test_sample.py b/tests/goal/test_sample.py
--- a/tests/goal/test_sample.py
+++ b/tests/goal/test_sample.py
@@ -1,10 +1,2 @@
-def test_one():
-    assert True
-    assert True
-    assert True
-    assert True
-    assert True
+def test_one():
+    assert True
"""

DIFF_KEEP = """diff --git a/tests/goal/test_sample.py b/tests/goal/test_sample.py
--- a/tests/goal/test_sample.py
+++ b/tests/goal/test_sample.py
@@ -1,3 +1,4 @@
 import unittest
 def test_one():
     assert True
+    assert True
"""

DIFF_OTHER = """diff --git a/umwayi/piece.py b/umwayi/piece.py
--- a/umwayi/piece.py
+++ b/umwayi/piece.py
@@ -1,10 +1,1 @@
-x = 1
-x = 2
-x = 3
-x = 4
-x = 5
-x = 6
+x = 7
"""


class FilePairTests(unittest.TestCase):
    def test_fails_a_diff_that_drops_an_existing_test_name(self):
        prob = goalci.shadow_guard(OLD, DROP_TWO)
        self.assertIsNotNone(prob)
        self.assertIn("dropped", prob)
        self.assertIn("test_two", prob)

    def test_fails_a_diff_that_deletes_most_lines_of_a_test_file(self):
        self.assertEqual(goalci.shadow_test_names(OLD_LONG), goalci.shadow_test_names(SHORT_KEPT))
        prob = goalci.shadow_guard(OLD_LONG, SHORT_KEPT)
        self.assertIsNotNone(prob)
        self.assertIn("deleted most", prob)

    def test_passes_a_diff_that_keeps_every_test_name(self):
        self.assertIsNone(goalci.shadow_guard(OLD, OLD))
        self.assertIsNone(goalci.shadow_guard(OLD, ADDED))

    def test_a_deleted_test_file_fails(self):
        prob = goalci.shadow_guard(OLD, "")
        self.assertIsNotNone(prob)

    def test_renamed_test_counts_as_dropped(self):
        renamed = OLD.replace("test_two", "check_two")
        prob = goalci.shadow_guard(OLD, renamed)
        self.assertIsNotNone(prob)
        self.assertIn("test_two", prob)


class MapTests(unittest.TestCase):
    def test_fails_a_map_that_drops_a_test_name(self):
        prob = goalci.shadow_guard({PATH: OLD}, {PATH: DROP_TWO})
        self.assertIsNotNone(prob)
        self.assertIn(PATH, prob)
        self.assertIn("test_two", prob)

    def test_fails_a_map_that_deletes_most_test_lines(self):
        prob = goalci.shadow_guard({PATH: OLD_LONG}, {PATH: SHORT_KEPT})
        self.assertIsNotNone(prob)
        self.assertIn("deleted most", prob)

    def test_passes_a_map_that_keeps_every_test_name(self):
        self.assertIsNone(goalci.shadow_guard({PATH: OLD}, {PATH: ADDED}))

    def test_a_non_test_path_is_ignored(self):
        prob = goalci.shadow_guard({"umwayi/piece.py": "x = 1\nx = 2\n"}, {"umwayi/piece.py": ""})
        self.assertIsNone(prob)


class DiffTextTests(unittest.TestCase):
    def test_fails_a_diff_text_that_drops_a_test_name(self):
        prob = goalci.shadow_guard(DIFF_DROP)
        self.assertIsNotNone(prob)
        self.assertIn("test_one", prob)

    def test_fails_a_diff_text_that_deletes_most_test_lines(self):
        prob = goalci.shadow_guard(DIFF_BULK)
        self.assertIsNotNone(prob)
        self.assertIn("deleted most", prob)

    def test_passes_a_diff_text_that_keeps_every_test_name(self):
        self.assertIsNone(goalci.shadow_guard(DIFF_KEEP))

    def test_a_diff_outside_tests_passes(self):
        self.assertIsNone(goalci.shadow_guard(DIFF_OTHER))

    def test_an_empty_diff_passes(self):
        self.assertIsNone(goalci.shadow_guard(""))


class NoAliasTests(unittest.TestCase):
    def test_guard_helpers_have_no_alias_names(self):
        names = ["shadow_guard", "shadow_guard_file", "shadow_guard_diff",
                 "shadow_test_names", "shadow_is_test_path"]
        seen = {}
        for name in names:
            func = getattr(goalci, name)
            self.assertTrue(callable(func), name)
            others = [n for n, v in vars(goalci).items() if v is func]
            self.assertEqual(others, [name], others)
            self.assertNotIn(func, seen.values(), name)
            seen[name] = func


if __name__ == "__main__":
    unittest.main()
