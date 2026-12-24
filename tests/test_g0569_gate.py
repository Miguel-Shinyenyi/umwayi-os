"""G-0569: the serialized integration gate of a combined goal (umwayi/goalgate.py). Real git in a temp root, a fake
check runner and a fake worktree seam; the dependants test, the tree cache and the restack are pinned here."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import goalsupport
from umwayi import goalgate, goalgit as gg, goalpacket as gp, goalstate as gs

ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


class GateCase(goalsupport.GoalCase):
    def git(self, *args):
        r = subprocess.run(["git", *args], cwd=self.root, env=ENV, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, (args, r.stderr))
        return r.stdout.strip()

    def repo(self, goal, changes):
        """changes: {task: {file: text}}. Branches umwayi/g-NNNN-t-NN from main."""
        self.git("init", "-q", "-b", "main", ".")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (Path(self.root) / "base.txt").write_text("base\n")
        self.git("add", "base.txt")
        self.git("commit", "-qm", "base")
        self.main = self.git("rev-parse", "HEAD")
        for task, files in changes.items():
            self.git("checkout", "-qb", gp.branch_name(goal, task), "main")
            for name, text in files.items():
                (Path(self.root) / name).write_text(text)
                self.git("add", name)
            self.git("commit", "-qm", f"work {task}")
        self.git("checkout", "-q", "main")

    def run_git(self, name, **params):
        if name in ("goal_worktree", "worktree_remove"):
            return 0, ""  # the check runner is fake: no worktree is made
        r = gg.run_git(name, self.root, **params)
        return r.code, r.text()

    def combined(self, goal):
        obj = json.loads((gs.goal_dir(self.root, goal) / "goal.json").read_text(encoding="utf-8"))
        obj["pr_mode"] = "goal"
        gs.write_goal(self.root, goal, obj)

    def share(self, goal, task, name):
        path = gs.goal_dir(self.root, goal) / f"{task}.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = [name]
        path.write_text(json.dumps(obj), encoding="utf-8")

    def review_all(self, goal, tasks):
        for t in tasks:
            self.move(goal, t, "running", "start")
            self.move(goal, t, "in review", "checked")

    def gate(self, goal, tasks, verdicts=None, say=None):
        """Run the gate; `verdicts` maps a task to pass or fail (default pass). Returns (word, calls)."""
        calls = []
        verdicts = verdicts or {}

        def tester(task, checks, tip, branch, worktree):
            calls.append(task)
            v = verdicts.get(task, "pass")
            return [(i, v, "") for i in range(1, len(checks) + 1)], 0, None

        word = goalgate.combine(self.root, goal, tasks, self.main, run=self.run_git, when=self.when, run_tester=tester,
                                say=say.append if isinstance(say, list) else None, now=self.clock())
        return word, calls


class GateTests(GateCase):
    def test_all_pass_makes_one_combined_branch_in_order(self):
        goal = self.approved(3)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}, "T-03": {"c.txt": "c\n"}})
        tasks = ["T-01", "T-02", "T-03"]
        self.review_all(goal, tasks)
        word, calls = self.gate(goal, tasks)
        self.assertEqual(word[0], "ok")
        self.assertEqual(calls, tasks)  # the checks of the merged task ran after each merge, in plan order
        name = f"umwayi/{goal.lower()}"
        for f in ("a.txt", "b.txt", "c.txt"):
            self.assertEqual(self.git("show", f"{name}:{f}"), f[0])
        self.assertEqual(self.git("log", "--first-parent", "--format=%s", name).splitlines()[:3],
                         [f"Combine {goal} T-03", f"Combine {goal} T-02", f"Combine {goal} T-01"])

    def test_a_conflict_at_t2_keeps_t1_requeues_t2_and_dependants_and_keeps_disjoint_t3(self):
        goal = self.approved(4, goal_budget=200)
        self.combined(goal)
        self.repo(goal, {"T-01": {"common.txt": "one\n"}, "T-02": {"common.txt": "two\n"},
                         "T-03": {"c.txt": "c\n"}, "T-04": {"d.txt": "d\n"}})
        self.share(goal, "T-02", "umwayi/shared.py")
        self.share(goal, "T-04", "umwayi/shared.py")
        tasks = ["T-01", "T-02", "T-03", "T-04"]
        self.review_all(goal, tasks)
        said = []
        word, calls = self.gate(goal, tasks, say=said)
        self.assertEqual(word[:3], ("gate", "T-02", "gate_conflict"))
        self.assertEqual(calls, ["T-01"])
        self.assertEqual(self.state(goal, "T-01"), "in review")
        self.assertEqual(self.state(goal, "T-02"), "queued")
        self.assertEqual(gs.read_task(self.root, goal, "T-02")["reason"], "gate_conflict")
        self.assertEqual(self.state(goal, "T-03"), "in review")  # file-disjoint: not restarted
        self.assertEqual(self.state(goal, "T-04"), "queued")  # shares a plan file with T-02
        self.assertEqual(self.git("show", f"umwayi/{goal.lower()}:common.txt"), "one")
        self.assertEqual(said, [f"Gate: goal {goal} stopped at task T-02 (gate_conflict): tasks before it are kept"])

    def test_a_failed_check_after_t2_stops_there(self):
        goal = self.approved(3)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}, "T-03": {"c.txt": "c\n"}})
        self.share(goal, "T-03", "umwayi/piece2.py")  # T-03 depends on T-02
        tasks = ["T-01", "T-02", "T-03"]
        self.review_all(goal, tasks)
        word, calls = self.gate(goal, tasks, verdicts={"T-02": "fail"})
        self.assertEqual(word[:3], ("gate", "T-02", "gate_failed"))
        self.assertEqual(calls, ["T-01", "T-02"])
        self.assertEqual([self.state(goal, t) for t in tasks], ["in review", "queued", "queued"])
        name = f"umwayi/{goal.lower()}"
        self.assertEqual(self.git("rev-parse", name), word[3])  # the branch moved back to T-01
        self.assertEqual(self.git("show", f"{name}:a.txt"), "a")
        r = subprocess.run(["git", "cat-file", "-e", f"{name}:b.txt"], cwd=self.root, env=ENV, capture_output=True)
        self.assertNotEqual(r.returncode, 0)

    def test_the_second_gate_after_a_stop_goes_on_from_the_kept_tasks(self):
        goal = self.approved(2)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}})
        tasks = ["T-01", "T-02"]
        self.review_all(goal, tasks)
        word, _calls = self.gate(goal, tasks, verdicts={"T-02": "fail"})
        self.assertEqual(word[0], "gate")
        self.move(goal, "T-02", "running", "start")
        self.move(goal, "T-02", "in review", "checked")
        word, calls = self.gate(goal, tasks)
        self.assertEqual(word[0], "ok")
        self.assertEqual(calls, ["T-02"])  # T-01 was kept: it is not merged or checked again

    def test_the_same_tree_is_not_checked_twice(self):
        goal = self.approved(2)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}})
        tasks = ["T-01", "T-02"]
        self.review_all(goal, tasks)
        word, calls = self.gate(goal, tasks)
        self.assertEqual((word[0], calls), ("ok", tasks))
        self.git("branch", "-D", f"umwayi/{goal.lower()}")
        word, calls = self.gate(goal, tasks)
        self.assertEqual((word[0], calls), ("ok", []))  # both trees were checked already: cache hit
        keys = json.loads((Path(self.root) / ".umwayi" / goalgate.CACHE_NAME).read_text())
        self.assertEqual(len(keys), 2)

    def test_gate_full_checks_every_merged_task(self):
        self.assertEqual(goalgate.mode({"text": "Build it.\ngate: full\n"}), "full")
        self.assertEqual(goalgate.mode({"text": "Build it."}), "task")
        goal = self.approved(2)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}})
        tasks = ["T-01", "T-02"]
        self.review_all(goal, tasks)
        calls = []

        def tester(task, checks, tip, branch, worktree):
            calls.append(task)
            return [(1, "pass", "")], 0, None

        with mock.patch.object(goalgate, "mode", return_value="full"):
            word = goalgate.combine(self.root, goal, tasks, self.main, run=self.run_git, when=self.when, run_tester=tester)
        self.assertEqual(word[0], "ok")
        self.assertEqual(calls, ["T-01", "T-01", "T-02"])

    def test_the_gate_is_not_run_when_the_goal_is_not_combined(self):
        goal = self.approved(2)  # no pr_mode: pr: task
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}})
        tasks = ["T-01", "T-02"]
        self.review_all(goal, tasks)
        word, calls = self.gate(goal, tasks)
        self.assertEqual(word[0], "ok")
        self.assertEqual(calls, [])


class RestackTests(GateCase):
    def wanted(self, goal, later):
        real = gs.read_task
        writes = []

        def read(root, g, t):
            obj = real(root, g, t)
            return dict(obj, restack_wanted=["T-01"]) if t in later else obj  # G-0568: the LATER task names the earlier ones whose tip moved

        def write(root, g, t, obj):
            writes.append((t, obj))

        return mock.patch.object(gs, "read_task", read), mock.patch.object(gs, "write_task", write), writes

    def test_a_clean_restack_moves_the_dependant_branch(self):
        goal = self.approved(2)
        self.combined(goal)
        self.repo(goal, {"T-01": {"a.txt": "a\n"}, "T-02": {"b.txt": "b\n"}})
        self.share(goal, "T-02", "umwayi/piece1.py")
        self.review_all(goal, ["T-01", "T-02"])
        old = self.git("rev-parse", gp.branch_name(goal, "T-02"))
        r, w, writes = self.wanted(goal, ["T-02"])
        with r, w:
            word = goalgate.restack(self.root, goal, ["T-01", "T-02"], run=self.run_git, when=self.when)
        self.assertEqual(word, ("ok", ["T-02"]))
        new = self.git("rev-parse", gp.branch_name(goal, "T-02"))
        self.assertNotEqual(old, new)
        self.assertEqual(self.git("show", f"{gp.branch_name(goal, 'T-02')}:a.txt"), "a")  # now stacked on T-01
        self.assertEqual([t for t, _o in writes], ["T-02"])
        self.assertNotIn("restack_wanted", writes[-1][1])

    def test_a_restack_conflict_goes_back_to_a_fix_try(self):
        goal = self.approved(2)
        self.combined(goal)
        self.repo(goal, {"T-01": {"common.txt": "one\n"}, "T-02": {"common.txt": "two\n"}})
        self.share(goal, "T-02", "umwayi/piece1.py")
        self.review_all(goal, ["T-01", "T-02"])
        old = self.git("rev-parse", gp.branch_name(goal, "T-02"))
        said = []
        r, w, _writes = self.wanted(goal, ["T-02"])
        with r, w:
            word = goalgate.restack(self.root, goal, ["T-01", "T-02"], run=self.run_git, when=self.when,
                                    say=said.append, now=self.clock())
        self.assertEqual(word, ("conflict", "T-02"))
        self.assertEqual(self.state(goal, "T-02"), "queued")
        self.assertEqual(gs.read_task(self.root, goal, "T-02")["reason"], "restack_conflict")
        self.assertEqual(self.git("rev-parse", gp.branch_name(goal, "T-02")), old)  # nothing was forced
        self.assertEqual(said, [f"Gate: goal {goal} stopped at task T-02 (restack_conflict): tasks before it are kept"])


if __name__ == "__main__":
    unittest.main()
