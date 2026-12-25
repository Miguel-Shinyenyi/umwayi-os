"""G-0366: a plan whose task context is over the size limit is trimmed once, deterministically, before it is refused.

The limit is on the files the guide names in a task's `context` (200 KB in all). An entry that the task also lists in its
own `files` is redundant: the builder reads the files it changes anyway. Such entries are dropped, largest first, only while
the total is over the limit and never the last one (a code task with an empty context is refused by the layout rule). If the
total still does not fit, the plan is refused as before and the guide is asked once more. The limit itself never moves.
Standard library only; the plan is the real one, parsed by `goalpacket.parse_plan`.
"""

import json
import unittest

from umwayi import goalpacket as gp

KB = 1024


def plan(context, files, checks=("python3 -m unittest tests.test_a passes",)):
    return json.dumps({"tasks": [{"goal": "Do the change.", "context": list(context), "checks": list(checks),
                                  "size": 30, "files": list(files)}]}).encode("utf-8")


def sizer(sizes):
    return lambda path: {"tests/test_a.py": 1, **sizes}.get(path)  # G-0611: the test module the checks name exists


class TrimTests(unittest.TestCase):
    def test_a_context_that_fits_is_left_alone(self):
        trimmed = []
        packets = gp.parse_plan(plan(["a.py", "b.py"], ["a.py"]), file_size=sizer({"a.py": 10 * KB, "b.py": 20 * KB}),
                                trimmed=trimmed)
        self.assertEqual(packets[0].context, ("a.py", "b.py"))
        self.assertEqual(trimmed, [])

    def test_an_over_limit_context_drops_listed_files_largest_first_until_it_fits(self):
        sizes = {"a.py": 120 * KB, "b.py": 100 * KB, "c.py": 22 * KB, "d.py": 5 * KB}
        trimmed = []
        packets = gp.parse_plan(plan(["a.py", "b.py", "c.py", "d.py"], ["a.py", "b.py", "c.py"]), file_size=sizer(sizes),
                                trimmed=trimmed)
        self.assertEqual(packets[0].context, ("b.py", "c.py", "d.py"))  # a.py (120 KB) went; 127 KB fits
        self.assertEqual(len(trimmed), 1)
        self.assertEqual(trimmed[0]["task"], 1)
        self.assertEqual(trimmed[0]["dropped"], 1)
        self.assertEqual(trimmed[0]["before_kb"], 247)
        self.assertEqual(trimmed[0]["after_kb"], 127)

    def test_a_file_the_task_does_not_list_is_never_dropped(self):
        sizes = {"a.py": 150 * KB, "b.py": 150 * KB}
        trimmed = []
        with self.assertRaises(gp.PlanError) as ctx:
            gp.parse_plan(plan(["a.py", "b.py"], ["x.py"]), file_size=sizer(sizes), trimmed=trimmed)
        self.assertEqual(ctx.exception.word, "context")
        self.assertEqual(trimmed, [])

    def test_the_last_context_entry_is_never_dropped_and_a_total_still_over_is_refused(self):
        sizes = {"a.py": 250 * KB}
        trimmed = []
        with self.assertRaises(gp.PlanError) as ctx:
            gp.parse_plan(plan(["a.py"], ["a.py"]), file_size=sizer(sizes), trimmed=trimmed)
        self.assertEqual(ctx.exception.word, "context")
        self.assertEqual(ctx.exception.total, 250 * KB)
        self.assertEqual(trimmed, [])

    def test_a_trim_that_cannot_reach_the_limit_changes_nothing_and_refuses_with_the_first_total(self):
        sizes = {"a.py": 110 * KB, "b.py": 110 * KB, "c.py": 110 * KB}
        trimmed = []
        with self.assertRaises(gp.PlanError) as ctx:
            gp.parse_plan(plan(["a.py", "b.py", "c.py"], ["a.py"]), file_size=sizer(sizes), trimmed=trimmed)
        self.assertEqual(ctx.exception.total, 330 * KB)
        self.assertEqual(trimmed, [])

    def test_without_the_trim_list_the_old_behaviour_holds(self):
        sizes = {"a.py": 120 * KB, "b.py": 100 * KB, "c.py": 22 * KB}
        with self.assertRaises(gp.PlanError) as ctx:
            gp.parse_plan(plan(["a.py", "b.py", "c.py"], ["a.py", "b.py"]), file_size=sizer(sizes))
        self.assertEqual(ctx.exception.word, "context")

    def test_the_limit_itself_is_unchanged(self):
        self.assertEqual(gp.MAX_CONTEXT_BYTES, 200 * KB)

    def test_a_missing_or_private_file_is_still_refused_after_a_trim_would_have_helped(self):
        sizes = {"a.py": 150 * KB, "b.py": 100 * KB}
        with self.assertRaises(gp.PlanError) as ctx:
            gp.parse_plan(plan(["a.py", "b.py", "gone.py"], ["a.py"]), file_size=sizer(sizes), trimmed=[])
        self.assertEqual(ctx.exception.word, "context")
        self.assertEqual(ctx.exception.why, "missing")

    def test_the_trim_line_is_fixed_text_with_numbers_only(self):
        from umwayi import goalrun as gr
        line = gr.trim_line({"task": 2, "before_kb": 242, "after_kb": 180, "dropped": 3})
        self.assertEqual(line, "Context: task 2 was cut from 242 KB to 180 KB before the guide was asked (3 files left out, the task lists them itself).")
        self.assertNotIn("/", line)


if __name__ == "__main__":
    unittest.main()
