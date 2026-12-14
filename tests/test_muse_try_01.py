"""Muse try 1 (2026-12-14): three fixes toward a flawless shadow mode, each seen live that day.

1. `deploy.shadow.checks_green` reads only the newest run of each required check (Q-0534, pull request 422).
2. `tools.merge_main` takes main's number when both sides changed only the `number:` line of one known-limits
   part, then lets the clash repair renumber this branch's own parts (Q-0519).
3. The goal loop fast-forwards the local task branch when the remote one is strictly ahead of it, never when they
   diverged (Q-0533, pull request 420).
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DRAFT = "https://github.com/o/r/actions/runs/100/job/1"
REAL = "https://github.com/o/r/actions/runs/200/job/9"
HEAD = "a" * 40
TIP = "b" * 40

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
           "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=GIT_ENV)
    if r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}: {r.stderr}")
    return r.stdout.strip()


def check_job(name, conclusion, url, workflow="tests"):
    entry = {"workflowName": workflow, "name": name, "status": "COMPLETED", "conclusion": conclusion}
    if url is not None:
        entry["detailsUrl"] = url
    return entry


def limits_part(number=None):
    head = "section: s\ntitle: t\n"
    if number is not None:
        head += f"number: {number}\n"
    return head + "\nA body for t.\n"


class NewestRunTests(unittest.TestCase):
    """Q-0534: the draft run stayed in GitHub's list beside the real run; only the newest run counts."""

    def test_the_draft_run_beside_the_real_green_run_is_green(self):
        from deploy import shadow
        draft = [check_job("plan", "SKIPPED", DRAFT), check_job("quick", "SKIPPED", DRAFT),
                 check_job("node", "SKIPPED", DRAFT), check_job("result", "SKIPPED", DRAFT),
                 check_job("test (3.13, shard 1/1)", "SKIPPED", DRAFT)]
        real = [check_job("plan", "SUCCESS", REAL), check_job("quick", "SUCCESS", REAL),
                check_job("node", "SUCCESS", REAL), check_job("result", "SUCCESS", REAL),
                check_job("test (3.13, shard 1/6)", "SUCCESS", REAL),
                check_job("test (3.13, shard 2/6)", "SUCCESS", REAL)]
        self.assertTrue(shadow.checks_green(draft + real))
        self.assertTrue(shadow.checks_green(real + draft))

    def test_a_skipped_run_alone_is_still_not_green(self):
        from deploy import shadow
        draft = [check_job("plan", "SKIPPED", DRAFT), check_job("result", "SKIPPED", DRAFT)]
        self.assertFalse(shadow.checks_green(draft))

    def test_a_newer_failed_or_skipped_result_is_not_green(self):
        from deploy import shadow
        old = [check_job("result", "SUCCESS", DRAFT), check_job("test (3.13, shard 1/6)", "SUCCESS", DRAFT)]
        for conclusion in ("FAILURE", "SKIPPED"):
            new = [check_job("result", conclusion, REAL), check_job("test (3.13, shard 1/6)", "SUCCESS", REAL)]
            self.assertFalse(shadow.checks_green(old + new), conclusion)

    def test_an_older_ok_entry_does_not_save_a_newer_skipped_one(self):
        from deploy import shadow
        old = [check_job("result", "SUCCESS", DRAFT)]
        new = [check_job("result", "SKIPPED", REAL)]
        self.assertFalse(shadow.checks_green(old + new))

    def test_entries_with_no_readable_run_number_read_as_before(self):
        from deploy import shadow
        self.assertTrue(shadow.checks_green([check_job("plan", "SUCCESS", None),
                                            check_job("result", "SUCCESS", None)]))
        self.assertFalse(shadow.checks_green([check_job("plan", "SKIPPED", None),
                                             check_job("result", "SKIPPED", None)]))
        mixed = [check_job("result", "SKIPPED", DRAFT), check_job("result", "SUCCESS", None)]
        self.assertTrue(shadow.checks_green(mixed))

    def test_the_run_number_comes_from_the_details_url(self):
        from deploy import shadow
        self.assertEqual(shadow._run_number({"detailsUrl": REAL}), 200)
        self.assertEqual(shadow._run_number({"detailsUrl": "https://github.com/o/r/actions/runs/7"}), 7)
        for entry in ({}, {"detailsUrl": None}, {"detailsUrl": "https://example.com/x"},
                      {"detailsUrl": "https://github.com/o/r/actions/runs/abc"}, "x", None):
            self.assertIsNone(shadow._run_number(entry), entry)


class LimitsNumberMergeTests(unittest.TestCase):
    """Q-0519: a textual conflict on a `number:` line of one known-limits part takes main's number."""

    def test_only_a_number_line_changed_resolves_to_mains_number(self):
        from tools.merge_main import limits_number_resolution as resolve
        self.assertEqual(resolve(limits_part(432), limits_part(438)), limits_part(438))
        self.assertIsNone(resolve(limits_part(432), limits_part(432)))
        self.assertIsNone(resolve(limits_part(432), "section: s\ntitle: t\n\nA body for t.\n"))
        self.assertIsNone(resolve("section: s\ntitle: t\n\nA body for t.\n", limits_part(438)))
        self.assertIsNone(resolve(limits_part(432), limits_part(438).replace("A body", "Another body")))
        self.assertIsNone(resolve(None, limits_part(438)))
        self.assertIsNone(resolve(limits_part(432), None))
        self.assertIsNone(resolve(limits_part(432), 7))

    def test_the_merge_takes_mains_number_and_renumbers_this_branchs_own_part(self):
        from tools import merge_main
        tmp = Path(tempfile.mkdtemp(prefix="umwayi-try-01-mm-"))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(tmp)], check=False))
        origin, a, b = tmp / "origin.git", tmp / "a", tmp / "b"
        git(tmp, "init", "-q", "--bare", str(origin))
        gen = {"version": 1, "files": [{"path": "gen.txt",
                                       "regenerate": [{"argv": ["python", "-c", "pass"]}],
                                       "verify": [{"argv": ["python", "-c", "pass"]}],
                                       "writes": ["docs-parts"]}]}
        (a).mkdir()
        git(tmp, "clone", "-q", str(origin), str(a))
        (a / "tools").mkdir()
        (a / "tools" / "generated_files.json").write_text(json.dumps(gen), encoding="utf-8")
        (a / "gen.txt").write_text("gen\n", encoding="utf-8")
        (a / "docs-parts" / "known-limits").mkdir(parents=True)
        (a / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(430), encoding="utf-8")
        git(a, "add", "-A")
        git(a, "commit", "-qm", "base")
        git(a, "push", "-q", "origin", "HEAD:main")
        git(tmp, "clone", "-q", "-b", "main", str(origin), str(b))
        git(b, "checkout", "-qb", "branch-b")
        (b / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(432), encoding="utf-8")
        (b / "docs-parts" / "known-limits" / "g.md").write_text(limits_part(500), encoding="utf-8")
        git(b, "add", "-A")
        git(b, "commit", "-qm", "branch")
        (a / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(431), encoding="utf-8")
        (a / "docs-parts" / "known-limits" / "h.md").write_text(limits_part(500), encoding="utf-8")
        git(a, "add", "-A")
        git(a, "commit", "-qm", "main")
        git(a, "push", "-q", "origin", "HEAD:main")
        git(b, "fetch", "-q", "origin")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
                                          "GIT_COMMITTER_NAME": "Test",
                                          "GIT_COMMITTER_EMAIL": "test@example.invalid"}):
            lines = merge_main.merge_and_repair(merge_main.Git(b), b)
        self.assertTrue(any("took main's number 431" in line for line in lines), lines)
        self.assertTrue(any("is taken on main" in line for line in lines), lines)
        self.assertEqual((b / "docs-parts" / "known-limits" / "f.md").read_text(encoding="utf-8"), limits_part(431))
        self.assertNotIn("number:", (b / "docs-parts" / "known-limits" / "g.md").read_text(encoding="utf-8"))
        self.assertEqual(len(git(b, "rev-list", "--parents", "-n", "1", "HEAD~1").split()), 3)
        self.assertEqual(git(b, "status", "--porcelain"), "")

    def test_a_change_past_the_number_line_still_asks_first(self):
        from tools import merge_main
        tmp = Path(tempfile.mkdtemp(prefix="umwayi-try-01-mm2-"))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(tmp)], check=False))
        origin, a, b = tmp / "origin.git", tmp / "a", tmp / "b"
        git(tmp, "init", "-q", "--bare", str(origin))
        gen = {"version": 1, "files": [{"path": "gen.txt",
                                       "regenerate": [{"argv": ["python", "-c", "pass"]}],
                                       "verify": [{"argv": ["python", "-c", "pass"]}],
                                       "writes": ["docs-parts"]}]}
        git(tmp, "clone", "-q", str(origin), str(a))
        (a / "tools").mkdir()
        (a / "tools" / "generated_files.json").write_text(json.dumps(gen), encoding="utf-8")
        (a / "gen.txt").write_text("gen\n", encoding="utf-8")
        (a / "docs-parts" / "known-limits").mkdir(parents=True)
        (a / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(430), encoding="utf-8")
        git(a, "add", "-A")
        git(a, "commit", "-qm", "base")
        git(a, "push", "-q", "origin", "HEAD:main")
        git(tmp, "clone", "-q", "-b", "main", str(origin), str(b))
        git(b, "checkout", "-qb", "branch-b")
        (b / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(432).replace("A body", "Other body"),
                                                                encoding="utf-8")
        git(b, "add", "-A")
        git(b, "commit", "-qm", "branch")
        (a / "docs-parts" / "known-limits" / "f.md").write_text(limits_part(431), encoding="utf-8")
        git(a, "add", "-A")
        git(a, "commit", "-qm", "main")
        git(a, "push", "-q", "origin", "HEAD:main")
        git(b, "fetch", "-q", "origin")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
                                          "GIT_COMMITTER_NAME": "Test",
                                          "GIT_COMMITTER_EMAIL": "test@example.invalid"}):
            with self.assertRaises(merge_main.Stop) as caught:
                merge_main.merge_and_repair(merge_main.Git(b), b)
        self.assertEqual(caught.exception.code, merge_main.ASK)
        self.assertTrue(any("docs-parts/known-limits/f.md" in line for line in caught.exception.lines))


class AdoptRemoteTipTests(unittest.TestCase):
    """Q-0533: a push from outside to the task's pull request is taken with a fast-forward, never on a diverge."""

    def make_repos(self, tmp):
        origin, w = tmp / "origin.git", tmp / "w"
        git(tmp, "init", "-q", "--bare", str(origin))
        git(tmp, "clone", "-q", str(origin), str(w))
        git(w, "config", "user.email", "test@example.invalid")
        git(w, "config", "user.name", "Test")
        (w / "f").write_text("a\n", encoding="utf-8")
        git(w, "add", "f")
        git(w, "commit", "-qm", "init")
        git(w, "push", "-q", "origin", "HEAD:main")
        return origin, w

    def task_branch(self, w, name="umwayi/g-0001-t-01"):
        git(w, "checkout", "-qb", name)
        (w / "g").write_text("b\n", encoding="utf-8")
        git(w, "add", "g")
        git(w, "commit", "-qm", "t1")
        git(w, "push", "-q", "origin", f"HEAD:{name}")
        return git(w, "rev-parse", name)

    def test_a_remote_tip_strictly_ahead_is_taken(self):
        from umwayi import goalci
        with tempfile.TemporaryDirectory(prefix="umwayi-try-01-ff-") as tmp:
            tmp = Path(tmp)
            origin, w = self.make_repos(tmp)
            tip = self.task_branch(w)
            outside = tmp / "outside"
            git(tmp, "clone", "-q", str(origin), str(outside))
            git(outside, "config", "user.email", "test@example.invalid")
            git(outside, "config", "user.name", "Test")
            git(outside, "checkout", "-q", "umwayi/g-0001-t-01")
            (outside / "h").write_text("c\n", encoding="utf-8")
            git(outside, "add", "h")
            git(outside, "commit", "-qm", "t2")
            git(outside, "push", "-q", "origin", "HEAD:umwayi/g-0001-t-01")
            head = git(outside, "rev-parse", "umwayi/g-0001-t-01")
            git(w, "checkout", "-q", "main")
            self.assertEqual(goalci._adopt_remote_tip(str(w), "umwayi/g-0001-t-01", tip, head), head)
            self.assertEqual(git(w, "rev-parse", "umwayi/g-0001-t-01"), head)

    def test_a_diverged_branch_is_never_taken(self):
        from umwayi import goalci
        with tempfile.TemporaryDirectory(prefix="umwayi-try-01-div-") as tmp:
            tmp = Path(tmp)
            origin, w = self.make_repos(tmp)
            tip = self.task_branch(w)
            outside = tmp / "outside"
            git(tmp, "clone", "-q", str(origin), str(outside))
            git(outside, "config", "user.email", "test@example.invalid")
            git(outside, "config", "user.name", "Test")
            git(outside, "checkout", "-q", "umwayi/g-0001-t-01")
            (outside / "h").write_text("c\n", encoding="utf-8")
            git(outside, "add", "h")
            git(outside, "commit", "-qm", "t2")
            git(outside, "push", "-q", "origin", "HEAD:umwayi/g-0001-t-01")
            head = git(outside, "rev-parse", "umwayi/g-0001-t-01")
            (w / "local").write_text("d\n", encoding="utf-8")
            git(w, "add", "local")
            git(w, "commit", "-qm", "local")
            local = git(w, "rev-parse", "umwayi/g-0001-t-01")
            self.assertIsNone(goalci._adopt_remote_tip(str(w), "umwayi/g-0001-t-01", local, head))
            self.assertEqual(git(w, "rev-parse", "umwayi/g-0001-t-01"), local)
            self.assertIsNone(goalci._adopt_remote_tip(str(w), "umwayi/g-0001-t-01", local, "9" * 40))
            self.assertIsNone(goalci._adopt_remote_tip(str(w), "not-a-branch", local, head))
            self.assertEqual(goalci._adopt_remote_tip(str(w), "umwayi/g-0001-t-01", local, local), local)

    def test_a_branch_checked_out_in_a_worktree_moves_with_its_files(self):
        from umwayi import goalci
        with tempfile.TemporaryDirectory(prefix="umwayi-try-01-wt-") as tmp:
            tmp = Path(tmp)
            origin, w = self.make_repos(tmp)
            tip = self.task_branch(w)
            outside = tmp / "outside"
            git(tmp, "clone", "-q", str(origin), str(outside))
            git(outside, "config", "user.email", "test@example.invalid")
            git(outside, "config", "user.name", "Test")
            git(outside, "checkout", "-q", "umwayi/g-0001-t-01")
            (outside / "h").write_text("c\n", encoding="utf-8")
            git(outside, "add", "h")
            git(outside, "commit", "-qm", "t2")
            git(outside, "push", "-q", "origin", "HEAD:umwayi/g-0001-t-01")
            head = git(outside, "rev-parse", "umwayi/g-0001-t-01")
            git(w, "checkout", "-q", "main")
            git(w, "worktree", "add", "-q", str(tmp / "wt"), "umwayi/g-0001-t-01")
            self.assertEqual(goalci._adopt_remote_tip(str(w), "umwayi/g-0001-t-01", tip, head), head)
            self.assertEqual(git(tmp / "wt", "rev-parse", "HEAD"), head)
            self.assertEqual((tmp / "wt" / "h").read_text(encoding="utf-8"), "c\n")

    def test_the_loop_step_takes_the_tip_instead_of_waiting_for_it(self):
        import types
        from umwayi import goalci
        lines, published = [], []

        def publish(ctx, say, held_, said, repo, goal, task, number, branch, head, new):
            published.append((number, head, new))
            return True

        ctx = types.SimpleNamespace(root="/nowhere")
        with mock.patch.object(goalci, "_killed", lambda c: False), \
                mock.patch.object(goalci.goalpush, "origin_repo", lambda root: "o/r"), \
                mock.patch.object(goalci, "_published", lambda c: [("G-0001", "T-01", 7, "umwayi/g-0001-t-01")]), \
                mock.patch.object(goalci.shutil, "which", lambda name: "/usr/bin/gh"), \
                mock.patch.object(goalci.goalpr, "open_numbers", lambda repo: [7]), \
                mock.patch.object(goalci.goalpr, "open_limit", lambda root: 1), \
                mock.patch.object(goalci, "one_of", lambda root, kind, mine: mine), \
                mock.patch.object(goalci, "read_head", lambda gh, repo, number, branch: HEAD), \
                mock.patch.object(goalci, "_events", lambda c, g, t: []), \
                mock.patch.object(goalci.gr.GIT, "branch_tip", lambda root, branch: TIP), \
                mock.patch.object(goalci.gr, "unpassed_repair", lambda root, g, t: False), \
                mock.patch.object(goalci, "_unpublished_fix", lambda c, g, t, branch, head, new: False), \
                mock.patch.object(goalci, "_adopt_remote_tip", lambda root, branch, tip, head: HEAD), \
                mock.patch.object(goalci, "read_runs", lambda gh, repo, head: []):
            self.assertFalse(goalci.step(ctx, lines.append, set(), said=set()))
        self.assertTrue(any("fast-forwarded" in line for line in lines), lines)
        self.assertFalse(any("does not have the tip" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
