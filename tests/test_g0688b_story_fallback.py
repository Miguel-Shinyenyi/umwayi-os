"""G-0688b (owner, chat, 2026-12-26): (1) a story under 100 words is refused too, but an umwayi-written part never is; (2) the refusal
has its own cause word `story_no_analogy`; (3) after the second refusal umwayi tells its fixed story and the pull request says so;
(4) `goalsync.refresh_origin` fetches once per task and origin/main head in a slice. Real supervisor with fake helpers, a real local remote."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1, fix_builder
from umwayi import goalgit as gg, goallog, goalpacket as gp, goalpr, goalsync
from umwayi.goalrun import STORY_REFUSALS_MAX

HEAD = "date: 2026-11-13\npr: none\nwhat: one line\ntests: none\n\n"
PLAIN = " ".join(["The change adds a plain reason to every stopped task so that the owner can read it."] * 9)
from tests.test_goalpr import GOAL, TASK, TASKFILE, GOALFILE, VERDICTS


def bad_try(case, goal, n, text=PLAIN):
    steps = rs.builder_steps(files={"umwayi/piece1.py": f"x = {n + 1}\n"}, status=HEAD + text + "\n")
    return case.fix(goal, [{"steps": steps, "spend": 1}, {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])


class CauseTests(unittest.TestCase):
    def test_the_story_refusal_has_its_own_cause_row(self):
        self.assertEqual(gp.CAUSES["story_no_analogy"], ("failed", "outcome"))
        self.assertIn("status_file_invalid", gp.CAUSES)  # still there for a real invalid file

    def test_the_short_line_is_one_ascii_line_for_an_error_line(self):
        line = goalpr.STORY_SHORT_REFUSAL
        self.assertTrue(all(32 <= ord(c) < 127 for c in line) and len(line) <= 200)
        self.assertIn("100 words", line)

    def test_the_fixed_fallback_story_has_an_analogy_and_enough_words(self):
        self.assertIsNotNone(goalpr.story_marker(goalpr.STORY_FALLBACK_ANALOGY))
        _t, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=PLAIN, story_fallback=True)
        story = body.split("## Story", 1)[1]
        story = story.split("\n## ", 1)[0]
        self.assertGreaterEqual(len(story.split()), goalpr.STORY_MIN_WORDS)
        self.assertIsNotNone(goalpr.story_marker(story))
        self.assertIn(goalpr.STORY_FALLBACK_LINE, body)
        self.assertNotIn("Told by the builder", body)

    def test_without_the_flag_or_with_a_good_story_the_pull_request_is_as_before(self):
        plain = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=PLAIN)[1]
        self.assertNotIn(goalpr.STORY_FALLBACK_LINE, plain)
        good = "It is like a smoke alarm. " + PLAIN
        told = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=good, story_fallback=True)[1]
        self.assertIn("Told by the builder", told)
        self.assertNotIn(goalpr.STORY_FALLBACK_LINE, told)


class RunTests(FixCase):
    def refused(self, goal):
        return [e for e in self.events(goal) if e["kind"] == goallog.STORY_REFUSED_KIND]

    def first(self, text):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=HEAD + text + "\n"), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        return goal, out

    def test_a_short_story_fails_with_the_story_word(self):  # the pure test above covers a missing one
        _goal, out = self.first("A short note.")
        self.assertEqual((out.state, out.reason, out.word), ("failed", "outcome", "story_no_analogy"))

    def test_a_part_umwayi_wrote_itself_is_not_refused(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=None), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.state, "in review", out)
        self.assertIn("umwayi wrote it from its own facts", "\n".join(self.out))

    def test_the_second_refusal_is_counted_and_the_third_bad_story_falls_back(self):
        goal, out = self.first(PLAIN)
        self.assertEqual(out.word, "story_no_analogy")
        self.assertEqual(len(self.refused(goal)), 1)
        out = bad_try(self, goal, 1)
        self.assertEqual(out.word, "story_no_analogy", out)
        self.assertEqual([e["data"]["n"] for e in self.refused(goal)], [1, 2])
        self.assertEqual(STORY_REFUSALS_MAX, 2)
        out = bad_try(self, goal, 2)
        self.assertEqual((out.state, out.reason), ("in review", "checked"), out)
        said = "\n".join(self.out)
        self.assertIn(goalpr.STORY_FALLBACK_LINE, said)
        self.assertEqual(len([e for e in self.events(goal) if e["kind"] == goallog.STORY_FALLBACK_KIND]), 1)
        self.assertTrue(goalpr.story_fallback_used(self.root, goal, T1))
        self.assertEqual(len(self.refused(goal)), 2)  # no third refusal was written


def git(path, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=path, check=True, capture_output=True)


class RefreshRateTests(unittest.TestCase):
    def test_the_same_task_and_head_is_fetched_once_in_a_slice(self):
        goalsync._FETCHED.clear()
        self.addCleanup(goalsync._FETCHED.clear)
        with tempfile.TemporaryDirectory() as d:
            remote, root = os.path.join(d, "remote"), os.path.join(d, "root")
            os.mkdir(remote)
            git(remote, "init", "-q", "-b", "main")
            Path(remote, "a.txt").write_text("1\n")
            git(remote, "add", "a.txt")
            git(remote, "commit", "-q", "-m", "one")
            subprocess.run(["git", "clone", "-q", remote, root], check=True, capture_output=True)
            head = lambda: subprocess.run(["git", "rev-parse", "refs/remotes/origin/main"], cwd=root, capture_output=True, text=True).stdout.strip()

            def move(text):
                Path(remote, "a.txt").write_text(text)
                git(remote, "commit", "-q", "-am", text.strip())

            now = [1000.0]
            clock = lambda: now[0]
            with mock.patch.object(goalsync, "_switched_off", return_value=None):
                first = head()
                move("2\n")
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-01", clock=clock))
                moved = head()
                self.assertNotEqual(moved, first)
                move("3\n")
                now[0] += 10
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-01", clock=clock))
                self.assertEqual(head(), moved, "the same task in the same slice is not fetched again")
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-02", clock=clock))
                self.assertNotEqual(head(), moved, "another task is fetched")
                move("4\n")
                latest = head()
                now[0] += goalsync.REFRESH_MIN_S + 1
                self.assertTrue(goalsync.refresh_origin(root, task="G-0001-T-02", clock=clock))
                self.assertNotEqual(head(), latest, "a new slice fetches again")
                move("5\n")
                again = head()
                self.assertTrue(goalsync.refresh_origin(root, clock=clock))  # no task: never rate limited, as before
                self.assertNotEqual(head(), again)


if __name__ == "__main__":
    unittest.main()
