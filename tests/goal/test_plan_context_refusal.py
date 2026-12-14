"""G-0194 T-01: a plan refused because one task's context is over the size limit records and shows the task number,
the context total in KB and the limit in KB, never a path. Standard library only.
"""

import json
import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goalpacket as gp
from umwayi import goalstate as gs
from umwayi import logbook

BIG = "umwayi/big-context-file.md"
BIG_BYTES = 250 * 1024 + 1  # shown rounded up, as 251 KB
NOTES = "umwayi/notes.md"


def two_tasks(second_context):
    line = cs.plan_line(tasks=2)
    line["body"]["tasks"][1]["context"] = second_context
    return line


class ParserTests(unittest.TestCase):
    def refused(self, sizes, context):
        data = json.dumps(two_tasks(context)["body"]).encode("utf-8")
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(data, file_size=sizes.get)
        return cm.exception

    def test_the_error_carries_the_task_number_and_the_total_bytes(self):
        sizes = {NOTES: 10, BIG: BIG_BYTES}
        err = self.refused(sizes, [NOTES, BIG])
        self.assertEqual((err.word, err.index, err.total), ("context", 2, BIG_BYTES + 10))
        self.assertEqual((err.entry, err.why), (0, None))
        self.assertNotIn(BIG, str(err))

    def test_a_refused_entry_carries_no_total(self):
        err = self.refused({NOTES: 10}, ["umwayi/missing.md"])
        self.assertEqual((err.entry, err.why, err.total), (1, "missing", 0))


class RefusedPlanTests(cs.CmdCase):
    def refuse(self, context):
        (self.root / BIG).write_bytes(b"x" * BIG_BYTES)
        rs.git(self.root, "add", BIG)
        rs.git(self.root, "commit", "-q", "-m", "a big context file")
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20,
                         scripts=[{"steps": [two_tasks(context)], "spend": 4}])
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def status(self, goal):
        self.out.clear()
        self.assertEqual(self.call("status", goal), 0)
        return "\n".join(self.out)

    def entry(self, goal):
        found = [e for e in logbook.read_checked(self.root)
                 if e.source == gs.SOURCE and e.added.startswith(f"Goal {goal} plan refused")]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_the_record_and_the_status_name_the_task_the_total_and_the_limit(self):
        goal = self.refuse([BIG])
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["refused"], g[gs.REFUSED_SIZE_KEY]),
                         ("context", {"task": 2, "total_kb": 251, "limit_kb": 200}))
        self.assertNotIn(gs.REFUSED_CONTEXT_KEY, g)
        words = "context: task 2, 251 KB of context, limit 200 KB"
        status = self.status(goal)
        self.assertIn(f"The plan was refused ({words}).", status)
        self.assertIn(f"was refused ({words})", "\n".join(self.err))
        self.assertNotIn(BIG, status + "\n".join(self.err))

    def test_the_logbook_entry_names_the_task_and_the_total_and_no_path(self):
        goal = self.refuse([NOTES, BIG])
        e = self.entry(goal)
        self.assertIn("Context of task 2: 251 KB, limit 200 KB.", e.checked)
        text = "\n".join((e.added, e.checked, e.not_done))
        for path in (BIG, NOTES, "big-context-file", "notes.md"):
            self.assertNotIn(path, text)
        self.assertEqual(gs.parse_entry(e).kind, "plan_refused")

    def test_a_goal_file_with_a_size_detail_of_a_wrong_shape_does_not_read(self):
        goal = self.refuse([BIG])
        path = gs.goal_dir(self.root, goal) / "goal.json"
        g = json.loads(path.read_text(encoding="utf-8"))
        good = g[gs.REFUSED_SIZE_KEY]
        for bad in (dict(good, path=BIG), {"task": 2, "total_kb": 251}, dict(good, total_kb=BIG),
                    dict(good, total_kb=True), dict(good, task=0), dict(good, task=1000),
                    dict(good, total_kb=200), dict(good, limit_kb=-1), "251", None):
            with self.subTest(bad=bad):
                path.write_text(json.dumps(dict(g, **{gs.REFUSED_SIZE_KEY: bad})), encoding="utf-8")
                with self.assertRaises(gs.GoalError):
                    gs.read_goal(self.root, goal)

    def test_a_goal_file_refused_for_one_context_entry_reads_as_before(self):
        goal = self.refuse(["umwayi/missing.md"])
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g[gs.REFUSED_CONTEXT_KEY], {"task": 2, "entry": 1, "why": "missing"})
        self.assertNotIn(gs.REFUSED_SIZE_KEY, g)
        self.assertIn("The plan was refused (context: task 2, entry 1, missing).", self.status(goal))
        self.assertNotIn("KB", self.entry(goal).checked)


if __name__ == "__main__":
    unittest.main()
