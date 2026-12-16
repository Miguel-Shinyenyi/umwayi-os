"""Q-0726: the queue guard fails a diff that drops test names.

The guard lives in umwayi.goalci. A diff that removes a test definition
from an existing test file fails. A rename only diff passes, and a diff
that only adds test names passes.
"""

import unittest

from umwayi import goalci

DROP_DIFF = """diff --git a/tests/test_example.py b/tests/test_example.py
index 1111111..2222222 100644
--- a/tests/test_example.py
+++ b/tests/test_example.py
@@ -1,6 +1,3 @@
-def test_alpha():
-    assert True
-
 def test_beta():
     assert True
"""

RENAME_DIFF = """diff --git a/tests/test_example.py b/tests/test_renamed.py
similarity index 100%
rename from tests/test_example.py
rename to tests/test_renamed.py
"""

ADD_DIFF = """diff --git a/tests/test_example.py b/tests/test_example.py
index 1111111..3333333 100644
--- a/tests/test_example.py
+++ b/tests/test_example.py
@@ -1,2 +1,5 @@
 def test_beta():
     assert True
+
+def test_gamma():
+    assert True
"""


class QueueGuardTests(unittest.TestCase):
    def test_drop_fails(self):
        self.assertTrue(goalci.diff_drops_tests(DROP_DIFF))
        self.assertEqual(goalci.dropped_test_names(DROP_DIFF), ["test_alpha"])
        passes, _ = goalci.queue_guard(DROP_DIFF)
        self.assertFalse(passes)

    def test_rename_only_passes(self):
        self.assertFalse(goalci.diff_drops_tests(RENAME_DIFF))
        self.assertEqual(goalci.dropped_test_names(RENAME_DIFF), [])
        passes, _ = goalci.queue_guard(RENAME_DIFF)
        self.assertTrue(passes)

    def test_add_only_passes(self):
        self.assertFalse(goalci.diff_drops_tests(ADD_DIFF))
        self.assertEqual(goalci.dropped_test_names(ADD_DIFF), [])
        passes, _ = goalci.queue_guard(ADD_DIFF)
        self.assertTrue(passes)


if __name__ == "__main__":
    unittest.main()
