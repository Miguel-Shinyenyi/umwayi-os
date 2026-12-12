"""G-0256 (T-00 of the plan): goal pull request mode. One branch and one draft pull request for a goal; each task in review
is one more commit on it (umwayi/goalbranch.py).

Git is real and `origin` is a bare repo on this computer; the tasks run through the real supervisor with fake helpers;
GitHub is a stand-in at `goalpr._gh`. Nothing uses the network. The planted faults are the five of the plan: a commit on
the wrong line, two pushes, a rewritten history, ready too early, a merge that leaves a task unmerged."""
import json
import shutil
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalbranch, goalloop, goalpr, goalpush, goalrun as gr, goalstate as gs, kill

REPO = "owner/project"
PR = 12
PUBLISH_YES = "  - id: publish-yes\n    title: goal branches may be published\n    text: Allowed.\n    verdict: yes\n" \
              "    matchers:\n      type: goal_publish\n"


class FakeGitHub:
    def __init__(self):
        self.open, self.creates, self.readies, self.other = [], [], [], []

    def __call__(self, argv):
        words = argv[1:]
        if words[:2] == ["pr", "list"]:
            if "--head" in words:
                head = words[words.index("--head") + 1]
                return 0, json.dumps([d for d in self.open if d["headRefName"] == head]).encode()
            return 0, json.dumps([{"number": d["number"], "headRefName": d["headRefName"]} for d in self.open]).encode()
        if words[:2] == ["pr", "create"]:
            self.creates.append(words)
            self.open.append({"number": PR, "headRefName": words[words.index("--head") + 1], "isCrossRepository": False})
            return 0, f"https://github.com/{REPO}/pull/{PR}\n".encode()
        if words[:2] == ["pr", "ready"]:
            self.readies.append(words)
            return 0, b""
        self.other.append(words)
        return 1, b""


class Case(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.bare = self.root.parent / "remote" / "owner" / "project.git"
        self.bare.mkdir(parents=True)
        rs.git(self.bare, "init", "-q", "--bare", "-b", "main")
        rs.git(self.root, "remote", "add", "origin", str(self.bare))
        rs.git(self.root, "push", "-q", "origin", "main")
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(PUBLISH_YES)
        cfg = json.loads((self.root / "umwayi.json").read_text())
        cfg["goal_pr"] = "goal"
        (self.root / "umwayi.json").write_text(json.dumps(cfg))
        self.github = FakeGitHub()
        real_which = shutil.which
        for p in (mock.patch.object(goalpr, "_gh", self.github),
                  mock.patch.object(shutil, "which", lambda n, *a, **k: "/fake/gh" if n == "gh" else real_which(n, *a, **k)),
                  mock.patch.object(goalpush, "origin_repo", lambda root: REPO),
                  mock.patch.object(goalpush, "_origin_is", lambda directory, repo: True),
                  mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True)):
            p.start()
            self.addCleanup(p.stop)
        self.goal = self.approved(n=2)

    def build(self, task):
        n = int(task[-2:])
        scripts = [{"steps": rs.builder_steps(self.goal, task, n=n), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                   {"steps": rs.check_steps(), "spend": 1}]
        self.make_env(scripts)
        out = gr.supervise(self.env, self.goal)
        self.assertEqual((out.state, self.task_state(self.goal, task)[0]), ("in review", "in review"), self.out)
        return gs.read_task(self.root, self.goal, task)["tip"]

    def publish(self):
        return goalbranch.publish(self.root, self.goal, REPO, when=self.when)

    def remote(self, name="umwayi/g-0001"):
        p = rs.git(self.bare, "rev-parse", "--verify", "--quiet", "refs/heads/" + name, check=False)
        return p.strip() or None

    def numbers(self):
        return [goalpr.own_number(self.root, self.goal, t) for t in ("T-01", "T-02")]


class GoalPrTests(Case):
    def test_the_mode_is_off_unless_umwayi_json_says_goal(self):
        self.assertEqual(goalbranch.mode(self.root), "goal")
        cfg = json.loads((self.root / "umwayi.json").read_text())
        for value, want in (("task", "task"), (None, "task")):
            cfg.pop("goal_pr", None)
            if value:
                cfg["goal_pr"] = value
            (self.root / "umwayi.json").write_text(json.dumps(cfg))
            self.assertEqual(goalbranch.mode(self.root), want)
        cfg["goal_pr"] = "everything"
        (self.root / "umwayi.json").write_text(json.dumps(cfg))
        self.assertEqual(goalbranch.mode(self.root), "task")  # a config that is refused is the old way

    def test_the_first_task_opens_one_draft_and_the_second_is_one_more_commit_on_it(self):
        first = self.build("T-01")
        self.assertEqual(self.publish(), ("pushed", PR, ("T-01",)))
        self.assertEqual(self.remote(), first)
        self.assertEqual(len(self.github.creates), 1)
        self.assertIn("umwayi/g-0001", self.github.creates[0])
        self.assertIn("--draft", self.github.creates[0])
        self.assertEqual(self.github.readies, [])  # ready too early: the second task is not in review yet
        self.assertEqual(self.numbers(), [PR, None])
        second = self.build("T-02")
        self.assertEqual(self.publish(), ("pushed", PR, ("T-01", "T-02")))
        self.assertEqual(self.remote(), second)
        self.assertEqual(len(self.github.creates), 1)  # the same pull request
        self.assertEqual(self.numbers(), [PR, PR])
        self.assertEqual(len(self.github.readies), 1)  # every task is in review now
        self.assertEqual(rs.git(self.bare, "rev-list", "--count", f"{first}..{second}").strip(), "1")  # one commit a task
        self.assertEqual(self.publish()[0], "pushed")
        self.assertEqual((len(self.github.creates), len(self.github.readies)), (1, 1))  # nothing twice
        self.assertIsNone(self.remote("umwayi/g-0001-t-01"))  # no task branch was pushed
        self.assertEqual(self.github.other, [])  # no merge, no other call

    def test_a_merge_of_the_pull_request_is_seen_as_every_task_merged(self):
        self.build("T-01")
        self.build("T-02")
        self.publish()
        rs.git(self.root, "merge", "-q", "--no-ff", "-m", "the owner merged the goal", "umwayi/g-0001-t-02")
        self.make_env([])
        gr.supervise(self.env, self.goal)
        self.assertEqual([self.task_state(self.goal, t)[0] for t in ("T-01", "T-02")], ["merged", "merged"])


class PlantedFaultTests(Case):
    def test_a_task_that_is_not_on_the_line_of_the_latest_one_is_not_published(self):
        self.build("T-01")
        self.build("T-02")
        with mock.patch.object(goalbranch, "_is_ancestor", lambda directory, old, new: False):
            self.assertEqual(self.publish()[0], "not_straight")
        self.assertIsNone(self.remote())
        self.assertEqual(self.github.creates, [])

    def test_a_task_branch_that_moved_past_its_reviewed_tip_is_not_published(self):
        self.build("T-01")
        tree = self.port.worktree_path(self.root, self.goal, "T-01")
        rs.git(self.root, "branch", "-f", "umwayi/g-0001-t-01", "main") if not __import__("os").path.exists(tree) else None
        self.assertEqual(self.publish()[0], "moved")
        self.assertIsNone(self.remote())

    def test_a_rewritten_history_is_refused_by_git_and_the_remote_stays(self):
        self.build("T-01")
        self.publish()
        before = self.remote()
        rs.git(self.bare, "update-ref", "refs/heads/umwayi/g-0001", rs.git(self.bare, "rev-parse", "main").strip())
        other = rs.git(self.bare, "rev-parse", "main").strip()
        self.build("T-02")
        rs.git(self.bare, "update-ref", "refs/heads/umwayi/g-0001", before)  # back, then a history that is not ours:
        blob = rs.git(self.bare, "commit-tree", "-m", "someone else", rs.git(self.bare, "rev-parse", "main^{tree}").strip()).strip()
        rs.git(self.bare, "update-ref", "refs/heads/umwayi/g-0001", blob)
        self.assertEqual(self.publish()[0], "failed")  # not a fast-forward, and no force word exists
        self.assertEqual(self.remote(), blob)
        self.assertNotEqual(other, blob)
        argv = goalbranch.push_argv("/x", "a" * 40, "umwayi/g-0001")
        self.assertFalse(any("force" in w or w.startswith("+") for w in argv))

    def test_two_publishes_of_the_same_state_open_one_pull_request(self):
        self.build("T-01")
        self.assertEqual(self.publish()[0], "pushed")
        self.assertEqual(self.publish()[0], "pushed")
        self.assertEqual((len(self.github.creates), self.numbers()[0]), (1, PR))

    def test_the_kill_switch_no_rule_a_bad_name_and_nothing_in_review_push_nothing(self):
        self.assertEqual(self.publish()[0], "nothing")
        self.build("T-01")
        self.assertEqual(goalbranch.publish(self.root, "../x", REPO, when=self.when)[0], "name")
        self.assertEqual(goalbranch.publish(self.root, self.goal, "not a repo", when=self.when)[0], "name")
        text = (self.root / "rules.yaml").read_text().replace(PUBLISH_YES, "")
        (self.root / "rules.yaml").write_text(text)
        self.assertEqual(self.publish()[0], "ask")
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.publish()[0], "kill")
        self.assertIsNone(self.remote())
        for bad in ("main", "umwayi/g-0001-t-01", "feature", "umwayi/g-1"):
            with self.assertRaises(ValueError):
                goalbranch.push_argv("/x", "a" * 40, bad)


class BlocklistTests(Case):
    """G-0256 T-06: umwayi pushes with git's hooks off, so the blocklist is checked inside the one function that pushes."""

    def test_a_push_that_holds_a_listed_name_is_refused_with_a_count_and_never_the_name(self):
        import os
        self.build("T-01")
        with mock.patch.dict(os.environ, {"UMWAYI_BLOCKLIST": "Zentrobank\npiece1\n"}):
            self.assertEqual(self.publish()[0], "blocklist")
        self.assertIsNone(self.remote())
        self.assertEqual(self.github.creates, [])
        text = self.logbook_text()
        self.assertIn("push refused by the blocklist check", text)
        self.assertIn("Entries of the blocklist found: 1.", text)
        self.assertNotIn("zentrobank", (text + "\n".join(self.out)).lower())
        self.assertNotIn("piece1\n", text.split("push refused by the blocklist check")[1][:300])

    def test_a_clean_push_goes_and_a_hackathon_project_with_no_blocklist_pushes_nothing(self):
        import os
        self.build("T-01")
        with mock.patch.dict(os.environ, {"UMWAYI_PROJECT_KIND": "hackathon"}):
            os.environ.pop("UMWAYI_BLOCKLIST", None)
            self.assertEqual(self.publish()[0], "blocklist_missing")
        self.assertIsNone(self.remote())
        with mock.patch.dict(os.environ, {"UMWAYI_BLOCKLIST": "Zentrobank", "UMWAYI_PROJECT_KIND": "hackathon"}):
            self.assertEqual(self.publish()[0], "pushed")
        self.assertIsNotNone(self.remote())

    def test_the_task_push_of_goal_publish_is_checked_too(self):
        import os
        self.build("T-01")
        with mock.patch.dict(os.environ, {"UMWAYI_BLOCKLIST": "piece1"}):
            self.assertEqual(goalpush.push(self.root, self.goal, "T-01", REPO, when=self.when), "blocklist")
        self.assertIsNone(self.remote("umwayi/g-0001-t-01"))

    def test_the_words_and_what_cannot_be_read(self):
        from umwayi import blocklist
        self.assertEqual(blocklist.words({"UMWAYI_BLOCKLIST": " Zentrobank \nab\nzentrobank,Other Client"}), ["zentrobank", "other client"])
        self.assertEqual(blocklist.refusal("/x", "not-a-tip", None, {"UMWAYI_BLOCKLIST": "zentrobank"}), ("blocklist_unread", 0))
        self.assertEqual(blocklist.refusal("/x", "a" * 40, lambda a: (1, b""), {"UMWAYI_BLOCKLIST": "zentrobank"}), ("blocklist_unread", 0))
        self.assertEqual(blocklist.refusal("/x", "a" * 40, None, {}), (None, 0))


class LoopTests(Case):
    def test_the_loop_publishes_the_goal_and_waits_for_another_goals_pull_request(self):
        self.build("T-01")
        with mock.patch.object(gl, "auto_publish") as per_task:
            goalloop._publish(self.ctx(), goalloop._State())
        per_task.assert_not_called()
        self.assertEqual(len(self.github.creates), 1)
        self.assertTrue(any("is on pull request #12 with 1 task(s)" in line for line in self.out), self.out)
        self.build("T-02")
        self.github.open.append({"number": 99, "headRefName": "umwayi/g-0042", "isCrossRepository": False})
        st = goalloop._State()
        goalloop._publish(self.ctx(), st)
        self.assertTrue(any("pull request #99 is open" in line for line in self.out), self.out)
        self.assertEqual(self.numbers(), [PR, None])  # held back: one pull request at a time


    def test_in_goal_mode_the_repair_steps_of_a_tasks_own_pull_request_say_one_line_and_do_nothing(self):
        from umwayi import goalci
        self.build("T-01")
        self.publish()
        st = goalloop._State()
        with mock.patch.object(goalci, "step") as ci, mock.patch.object(goalloop, "_bring_up") as bring, \
                mock.patch.object(goalloop, "_mark_ready") as ready:
            self.assertFalse(goalloop._conflict(self.ctx(), st))
            goalloop._ready(self.ctx(), st)
        for called in (ci, bring, ready):
            called.assert_not_called()
        self.assertTrue(any("in goal mode a conflict with main or a red check is not repaired by the loop" in line
                            for line in self.out), self.out)


if __name__ == "__main__":
    unittest.main()
