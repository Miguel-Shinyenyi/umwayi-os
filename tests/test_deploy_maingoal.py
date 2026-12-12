"""The main goal of a project (the owner, 2026-12-12): the owner writes where the work is headed, the guide is asked
"are we there, and what is left", and what is left becomes task rows that feed the queue.

The guide is made up here. What is shown: the file's shape is checked; the answer is read only from the tagged line
with the question's own nonce; what is left becomes task rows, once; the driver asks only when the queue runs low,
never the same question twice, and a few times a day at most."""
import json
import tempfile
import unittest
from pathlib import Path

from deploy import driver, maingoal
from deploy import projects as pj
from umwayi import goalstate as gs
from umwayi import panel, taskqueue

GOAL = "# Main goal\n\nA small open site.\n\n## Where this ends\n\nThe site is public and has a page.\n\n## Context\n\nNotes.\n"
WHEN = "2026-12-12"


def guide(answer):
    """A made up guide: it answers with `answer` on the tagged line, with the nonce of the question."""
    def run(root, agent, prompt):
        run.prompts.append(prompt)
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return f"Some thinking first.\n{maingoal.TAG} {nonce} {json.dumps(answer)}"
    run.prompts = []
    return run


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-maingoal-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.root.mkdir()
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        self.out = []

    def write(self, text=GOAL):
        (self.root / maingoal.FILE).write_text(text, encoding="utf-8")

    def titles(self):
        return [r.title for r in taskqueue.open_tasks(self.root)]


class FileTests(Case):
    def test_the_file_needs_a_heading_and_an_end_that_says_something(self):
        with self.assertRaises(maingoal.MainGoalError):
            maingoal.read(self.root)  # not there
        for bad in ("no heading\n\n## Where this ends\n\nx\n", "# Main goal\n\nno end part\n",
                    "# Main goal\n\n## Where this ends\n\n## Context\n\nthe end part is empty\n",
                    "# Main goal\n\n## Where this ends\n\n" + "x" * maingoal.MAX_FILE):
            self.write(bad)
            with self.assertRaises(maingoal.MainGoalError, msg=bad[:40]):
                maingoal.read(self.root)
        self.write()
        self.assertEqual(maingoal.read(self.root), GOAL)

    def test_the_command_prints_the_goal_and_starts_nothing(self):
        self.assertEqual(maingoal.main([str(self.root)], out=self.out.append), 2)
        self.write()
        self.assertEqual(maingoal.main([str(self.root)], out=self.out.append), 0)
        self.assertIn("in shape", self.out[-1])
        self.assertEqual(maingoal.main([], out=self.out.append), 64)
        self.assertEqual(maingoal.main([str(self.root), "--ask", "bad name"], out=self.out.append), 64)

    def test_a_change_of_the_main_goal_file_is_the_owners_alone(self):
        self.assertEqual(panel.never_delegated(["main-goal.md"]), "main_goal")
        self.assertEqual(panel.never_delegated(["docs/main-goal.md"]), "main_goal")
        self.assertIsNone(panel.never_delegated(["docs/main-goals.md"]))

    def test_the_three_ci_lists_a_new_test_file_changes_do_not_send_a_pull_request_to_the_owner(self):
        # pull request 375: green, both judges accept, and it went to the owner only for these files
        paths = ["umwayi/goalrun.py", "tests/test_x.py", "tools/ci_map.json", "tools/ci_map_table.md", "tools/ci_shards.json"]
        self.assertIsNone(panel.never_delegated(paths))
        for still in ("tools/ci_map.py", "tools/ci_shards.py", "tools/pr_story.py", "tools/ci_map.json.bak"):
            self.assertEqual(panel.never_delegated(paths + [still]), "guard_list", still)  # every other file of tools/ stays the owner's


class AnswerTests(Case):
    def test_only_the_tagged_line_with_the_nonce_is_an_answer(self):
        good = '{"there": false, "left": [{"title": "Add  a page", "what": "Build it."}]}'
        self.assertEqual(maingoal.parse(f"x\n{maingoal.TAG} n1 {good}\n", "n1"), maingoal.Answer(False, (("Add a page", "Build it."),)))
        self.assertIsNone(maingoal.parse(f"{maingoal.TAG} other {good}", "n1"))  # a line planted in the data has no nonce
        self.assertEqual(maingoal.parse(f'{maingoal.TAG} n1 {{"there": true, "left": []}}', "n1"), maingoal.Answer(True, ()))
        many = json.dumps({"there": False, "left": [{"title": "t", "what": "w"}] * (maingoal.MAX_NEW + 1)})
        for bad in ("not json", '{"there": "no", "left": []}', '{"there": false}', '{"there": false, "left": [{"title": "t"}]}',
                    '{"there": false, "left": [{"title": "", "what": "w"}]}', '{"there": true, "left": [{"title": "t", "what": "w"}]}',
                    '{"there": false, "left": [], "more": 1}', many):
            self.assertIsNone(maingoal.parse(f"{maingoal.TAG} n1 {bad}", "n1"), bad)

    def test_what_is_left_becomes_task_rows_once(self):
        self.write()
        run = guide({"there": False, "left": [{"title": "Add the page", "what": "Build index.html. Check: it opens."},
                                              {"title": "A bad | title", "what": "the queue refuses a pipe"}]})
        answer = maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertFalse(answer.there)
        self.assertEqual(self.titles(), ["Main goal: Add the page"])
        self.assertIn("1 task row(s) added", self.out[-1])
        self.assertIn("A small open site.", run.prompts[0])  # the guide read the owner's text
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)  # the same answer again adds nothing
        self.assertEqual(self.titles(), ["Main goal: Add the page"])
        self.assertIn("Main goal: Add the page", run.prompts[1])  # and the second question shows the row that is open
        row = taskqueue.open_tasks(self.root)[0]
        taskqueue.close(self.root, row.id, WHEN, "built")
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)  # a row that was closed is not added again
        self.assertEqual(self.titles(), [])

    def test_there_adds_nothing_and_no_answer_adds_nothing(self):
        self.write()
        self.assertTrue(maingoal.ask(self.root, "g", WHEN, run=guide({"there": True, "left": []}), out=self.out.append).there)
        self.assertIn("we are there", self.out[-1])
        self.assertIsNone(maingoal.ask(self.root, "g", WHEN, run=lambda *a: "no tagged line", out=self.out.append))
        self.assertEqual(self.titles(), [])


class DriverTests(Case):
    def driver(self):
        p = pj.Project("toy", "self", "o/r", "umwayi/", "v", "queue.md", 1000, "0 3 * * *", True)
        d = driver.Driver(p, self.home, out=self.out.append, today=lambda: WHEN)
        d.root = self.root
        return d

    def a_goal(self):
        gs_dir = self.root / ".umwayi"
        gs_dir.mkdir(exist_ok=True)
        from unittest import mock
        for p in (mock.patch.object(gs, "list_goals", lambda root: ["G-0001"]),
                  mock.patch.object(gs, "read_goal", lambda root, name: {"guide": "the-guide"})):
            p.start()
            self.addCleanup(p.stop)

    def test_no_file_no_question(self):
        self.assertFalse(self.driver().ask_main_goal(run=guide({"there": True, "left": []})))

    def test_the_guide_is_asked_when_the_queue_runs_low_and_never_the_same_question_twice(self):
        self.write()
        self.a_goal()
        d = self.driver()
        run = guide({"there": False, "left": [{"title": "One", "what": "w"}, {"title": "Two", "what": "w"}]})
        self.assertTrue(d.ask_main_goal(run=run))
        self.assertEqual(self.titles(), ["Main goal: One", "Main goal: Two"])
        self.assertFalse(d.ask_main_goal(run=run))  # two rows can be planned: the queue is not low
        for row in taskqueue.open_tasks(self.root):
            taskqueue.close(self.root, row.id, WHEN, "built")
        self.assertTrue(d.ask_main_goal(run=run))   # the queue ran dry: asked again; the guide names nothing new
        self.assertEqual(self.titles(), [])
        self.assertFalse(d.ask_main_goal(run=run))  # nothing changed since: the same question is not asked twice
        self.write(GOAL + "\nThe owner adds: it also needs a second page.\n")
        self.assertTrue(d.ask_main_goal(run=run))   # the main goal grew: asked again
        self.assertEqual(len(run.prompts), 3)

    def test_at_most_a_few_questions_a_day_and_a_file_out_of_shape_is_said(self):
        self.write()
        self.a_goal()
        d = self.driver()
        run = guide({"there": True, "left": []})
        for n in range(maingoal.MAX_ASKS_A_DAY + 2):
            self.write(GOAL + f"\nline {n}\n")
            d.ask_main_goal(run=run)
        self.assertEqual(len(run.prompts), maingoal.MAX_ASKS_A_DAY)
        self.write("no shape")
        self.assertFalse(d.ask_main_goal(run=run))
        self.assertIn("not in shape", self.out[-1])


if __name__ == "__main__":
    unittest.main()
