"""Muse try 4 (2026-12-14): three shadow-mode faults seen live after try 3 merged.

1. The merge fix try of a conflicting pull request started no builder: every
   conflicted path had a `fix_scope_word`, so `_MergeRun.begin_builder`
   refused, although four of the five paths were generated files or a
   number-only limits part the code can resolve itself. The supervisor now
   resolves those by code first (a listed generated file takes main's version
   and is regenerated after the builder; a number-only limits part takes
   main's number; clashing numbers are freed for the regenerate), and only
   the paths that are left go to the builder and into its scope. With nothing
   left no builder starts: the merge is finished, regenerated, checked and
   published. A left path a builder may not touch still refuses as before.
2. A `try` after which the task went to `running` and came back to `in
   review` with no helper start did not count, so the loop may try that head
   once more. A try in which a builder did run still counts, and so does a
   second try however it ended: only one builder-less run is forgiven. A `try`
   with no run back to `in review` after it counts as before.
3. A failed task whose clean worktree is still the registered worktree of the
   same task on its branch gets no `worktree_leftover` refusal: the try
   removes it and makes it again, as for a missing worktree. Anything else is
   refused as before.
"""

import json
import os
import unittest
from pathlib import Path

from tests.goal import runsupport as rs
from umwayi import goallog, goalcommit, goalloop, goalstate as gs
from umwayi import goalgit as gg
from umwayi import goalrun as gr

T1 = "T-01"

PART_HEAD = "section: Shadow mode, try 4\ntitle: {title}\n"
PART_BODY = "\nA small part for the merge tests.\n"


def part_text(number, title="A part for the merge tests"):
    return PART_HEAD.format(title=title) + f"number: {number}\n" + PART_BODY


class LimitsNumberResolutionTests(unittest.TestCase):
    """The number-only resolution is main's number with the branch's words."""

    ours = part_text(9)
    theirs = part_text(8)

    def test_a_number_only_change_takes_mains_number(self):
        self.assertEqual(goalcommit.limits_number_resolution(self.ours, self.theirs), part_text(8))

    def test_the_same_number_is_no_resolution(self):
        self.assertIsNone(goalcommit.limits_number_resolution(self.ours, part_text(9, title="Other words")))

    def test_a_change_past_the_number_line_is_no_resolution(self):
        self.assertIsNone(goalcommit.limits_number_resolution(self.ours + "more\n", self.theirs))

    def test_a_missing_number_line_is_no_resolution(self):
        self.assertIsNone(goalcommit.limits_number_resolution("section: X\ntitle: Y\n\nBody.\n", self.theirs))

    def test_a_non_text_side_is_no_resolution(self):
        self.assertIsNone(goalcommit.limits_number_resolution(None, self.theirs))
        self.assertIsNone(goalcommit.limits_number_resolution(self.ours, b"bytes"))


class RenumberTests(unittest.TestCase):
    """`renumber_clashes` frees a branch number main also holds, and keeps main's."""

    def make_repo(self, top, main_parts, branch_parts):
        rs.git(top, "init", "-q", "-b", "main")
        rs.git(top, "config", "user.name", "test")
        rs.git(top, "config", "user.email", "test@example.invalid")
        rs.git(top, "config", "commit.gpgsign", "false")
        folder = Path(top) / "docs-parts" / "known-limits"
        folder.mkdir(parents=True)
        (folder / "00-base.md").write_text("section: Base\ntitle: Base\n\nBase.\n", encoding="utf-8")
        for name, text in main_parts.items():
            (folder / name).write_text(text, encoding="utf-8")
        rs.git(top, "add", "-A")
        rs.git(top, "commit", "-q", "-m", "main")
        main = rs.git(top, "rev-parse", "HEAD")
        rs.git(top, "checkout", "-q", "-b", "branch")
        for name, text in branch_parts.items():
            (folder / name).write_text(text, encoding="utf-8")
        rs.git(top, "add", "-A")
        rs.git(top, "commit", "-q", "-m", "branch")
        return main

    def test_a_clashing_branch_number_is_freed_and_mains_part_is_kept(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            main = self.make_repo(tmp, {"M.md": part_text(7, title="Main")},
                                  {"B.md": part_text(7, title="Branch"), "C.md": part_text(3, title="Other")})
            goalcommit._renumber_clashes(tmp, main)
            folder = Path(tmp) / "docs-parts" / "known-limits"
            self.assertNotIn("number:", (folder / "B.md").read_text(encoding="utf-8"))
            self.assertIn("number: 3", (folder / "C.md").read_text(encoding="utf-8"))

    def test_without_a_clash_nothing_changes(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            main = self.make_repo(tmp, {"M.md": part_text(7, title="Main")}, {"B.md": part_text(8, title="Branch")})
            goalcommit._renumber_clashes(tmp, main)
            folder = Path(tmp) / "docs-parts" / "known-limits"
            self.assertIn("number: 8", (folder / "B.md").read_text(encoding="utf-8"))


REGEN = {"path": "gen.txt",
         "regenerate": [{"argv": ["python", "-c", "import pathlib; pathlib.Path('gen.txt').write_text('regenerated\\n')"]}],
         "verify": []}


def merge_argv():
    return [["python3", "-m", "unittest", "tests.test_mine"]]


class MergeCase(rs.RunCase):
    """One task in review whose branch conflicts with main in three ways: a
    generated file, a number-only limits part, and a real hand-written change."""

    part = "docs-parts/known-limits/G-0001-T-01.md"

    def setUp(self):
        super().setUp()
        tools = self.root / "tools"
        tools.mkdir(exist_ok=True)
        (tools / "__init__.py").write_text("", encoding="utf-8")
        (tools / "generated_files.json").write_text(json.dumps({"version": 1, "files": [REGEN]}), encoding="utf-8")
        (self.root / "gen.txt").write_text("base gen\n", encoding="utf-8")
        rs.git(self.root, "add", "tools", "gen.txt")
        rs.git(self.root, "commit", "-q", "-m", "the generated list")
        self.goal = self.approved(n=1)
        out = self.run_task(self.goal, T1, self.good_scripts())
        self.assertEqual(out.state, "in review", self.out)
        self.base = gs.read_task(self.root, self.goal, T1)["tip"]
        self.branch = "umwayi/g-0001-t-01"
        # the branch changes the generated file, adds its limits part, and edits the piece
        rs.git(self.root, "checkout", "-q", self.branch)
        (self.root / "gen.txt").write_text("task gen\n", encoding="utf-8")
        part = self.root / self.part
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(part_text(9), encoding="utf-8")
        (self.root / "umwayi" / "piece1.py").write_text("x = 2\n", encoding="utf-8")
        rs.git(self.root, "add", "-A")
        rs.git(self.root, "commit", "-q", "-m", "the task changes more")
        self.head = rs.git(self.root, "rev-parse", "HEAD")
        # main changes the same generated file, adds the same part with main's
        # number, and edits the same piece another way
        rs.git(self.root, "checkout", "-q", "main")
        (self.root / "gen.txt").write_text("main gen\n", encoding="utf-8")
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(part_text(8), encoding="utf-8")
        (self.root / "umwayi" / "piece1.py").write_text("x = 3\n", encoding="utf-8")
        rs.git(self.root, "add", "-A")
        rs.git(self.root, "commit", "-q", "-m", "main moves on")
        self.main = rs.git(self.root, "rev-parse", "HEAD")
        rs.git(self.root, "update-ref", "refs/remotes/origin/main", self.main)

    def try_merge(self, scripts):
        self.make_env(scripts)
        with gr.time_limit(120):  # as the goal loop holds it: a repair try goes back to in review
            return gr.run_merge_try(self.env, self.goal, T1, self.head, merge_argv(), lambda new: "pushed")

    def test_the_code_resolves_what_a_builder_may_not_touch(self):
        out = self.try_merge([{"steps": [{"write": "umwayi/piece1.py", "text": "x = 4\n"}, {"exit": 0}], "spend": 1}])
        self.assertEqual((out.exit, out.state, out.word), (0, "in review", "pushed"), self.out)
        self.assertEqual(self.children.started(), 1)  # one builder, for the one real conflict
        new = rs.git(self.root, "rev-parse", self.branch)
        self.assertEqual(rs.git(self.root, "rev-parse", f"{new}^1", f"{new}^2").split(), [self.head, self.main])
        show = lambda ref: rs.git(self.root, "show", f"{new}:{ref}")
        self.assertEqual(show("gen.txt"), "regenerated")  # main's version, then regenerated
        self.assertEqual(show(self.part), part_text(8).strip())  # main's number, the branch's words
        self.assertEqual(show("umwayi/piece1.py"), "x = 4")  # the builder's resolution
        scope = json.loads((gs.goal_dir(self.root, self.goal) / f"scope-{T1}-builder.json").read_bytes())
        self.assertEqual(sorted(scope["files"]), ["umwayi/piece1.py"])  # only what is left

    def test_with_nothing_left_no_builder_starts(self):
        rs.git(self.root, "checkout", "-q", self.branch)
        (self.root / "umwayi" / "piece1.py").write_text("x = 3\n", encoding="utf-8")
        rs.git(self.root, "commit", "-q", "-am", "take mains piece")
        self.head = rs.git(self.root, "rev-parse", "HEAD")
        rs.git(self.root, "checkout", "-q", "main")
        out = self.try_merge([])
        self.assertEqual((out.exit, out.state, out.word), (0, "in review", "pushed"), self.out)
        self.assertEqual(self.children.started(), 0)  # the code resolved every conflicted path
        new = rs.git(self.root, "rev-parse", self.branch)
        self.assertEqual(rs.git(self.root, "rev-parse", f"{new}^1", f"{new}^2").split(), [self.head, self.main])
        self.assertEqual(rs.git(self.root, "show", f"{new}:gen.txt"), "regenerated")
        self.assertEqual(rs.git(self.root, "show", f"{new}:{self.part}"), part_text(8).strip())

    def test_a_left_test_file_still_refuses_with_no_builder(self):
        rs.git(self.root, "checkout", "-q", self.branch)
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_piece1.py").write_text("TASK = 1\n", encoding="utf-8")
        rs.git(self.root, "add", "-A")
        rs.git(self.root, "commit", "-q", "-m", "the task adds a test")
        self.head = rs.git(self.root, "rev-parse", "HEAD")
        rs.git(self.root, "checkout", "-q", "main")
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_piece1.py").write_text("TASK = 2\n", encoding="utf-8")
        rs.git(self.root, "add", "-A")
        rs.git(self.root, "commit", "-q", "-m", "main adds the same test")
        self.main = rs.git(self.root, "rev-parse", "HEAD")
        rs.git(self.root, "update-ref", "refs/remotes/origin/main", self.main)
        out = self.try_merge([])
        self.assertEqual((out.exit, out.state, out.word), (2, "in review", "fix_scope"), self.out)
        self.assertEqual(self.children.started(), 0)
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)  # the branch did not move


class MergeTryRanTests(unittest.TestCase):
    """A `try` after which the task ran back to `in review` with no helper
    start does not count: the loop may try that head once more. Any other
    record still stops a new try."""

    HEAD = "a" * 40
    OTHER = "b" * 40

    def log(self, *events):
        import tempfile

        tmp = tempfile.mkdtemp()
        path = gs.events_path(tmp, "G-0001", T1)
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = goallog.Writer(path, lambda: 1700000000).open()
        for kind, data in events:
            writer.append(kind, data)
        return tmp

    def tried(self, head):
        return ("main_merge", {"result": "try", "pr": 0, "head": head})

    def asked(self, head):
        return ("main_merge", {"result": "asked", "pr": 0, "head": head})

    def started(self, role="builder"):
        return ("started", {"role": role, "agent": "a", "cap_uu": 1, "pid": 100})

    def out(self):
        return ("state", {"from": "in review", "to": "running", "reason": "start", "recovered": False})

    def back(self):
        return ("state", {"from": "running", "to": "in review", "reason": "checked", "recovered": False})

    def ctx(self, root):
        import types

        return types.SimpleNamespace(root=root)

    def test_a_try_whose_run_came_back_with_no_builder_start_does_not_count(self):
        root = self.log(self.tried(self.HEAD), self.out(), self.back(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), [])

    def test_a_try_with_no_run_back_to_in_review_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD),
                         ["try", "asked"])

    def test_a_try_whose_run_never_came_back_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.out(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD),
                         ["try", "asked"])

    def test_a_try_in_which_a_builder_ran_still_counts(self):
        root = self.log(self.tried(self.HEAD), self.started(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD),
                         ["try", "asked"])

    def test_a_second_try_counts_however_it_ended(self):
        root = self.log(self.tried(self.HEAD), self.asked(self.HEAD), self.tried(self.HEAD), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD),
                         ["try", "asked", "try", "asked"])

    def test_a_try_of_another_head_is_not_mixed_in(self):
        root = self.log(self.tried(self.OTHER), self.started(), self.asked(self.OTHER),
                        self.tried(self.HEAD), self.out(), self.back(), self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), [])
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.OTHER), ["try", "asked"])

    def test_a_started_tester_is_not_a_builder_start(self):
        root = self.log(self.tried(self.HEAD), self.out(), self.started(role="tester"), self.back(),
                        self.asked(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), [])

    def test_a_try_without_an_ask_still_stops(self):
        root = self.log(self.tried(self.HEAD))
        self.assertEqual(goalloop._merge_open(self.ctx(root), "G-0001", T1, self.HEAD), ["try"])

    def test_no_record_stops_nothing(self):
        import tempfile

        self.assertEqual(goalloop._merge_open(self.ctx(tempfile.mkdtemp()), "G-0001", T1, self.HEAD), [])


class PublishRetryTests(unittest.TestCase):
    """The live G-0187 case at loop level: main deleted the task's file, so the
    merge cannot start and the try starts no builder. The next pass tries the
    same head once more, then stops."""

    def test_a_builder_less_try_is_tried_once_more_then_stops(self):
        from tests.test_muse_try_03 import PublishConflictCase

        class DeletingCase(PublishConflictCase):
            def move_main(self, files):
                main = super().move_main(files)
                other = self.root.parent / "other"
                rs.git(other, "rm", "-q", "lines.txt")
                rs.git(other, "-c", "user.name=other", "-c", "user.email=o@example.invalid",
                       "-c", "commit.gpgsign=false", "commit", "-q", "-m", "main deletes the line")
                rs.git(other, "push", "-q", "origin", "main")
                return rs.git(other, "rev-parse", "HEAD")

        case = DeletingCase("runTest")
        case.setUp()
        self.addCleanup(case.doCleanups)
        try:
            case.loop(passes=1)
            self.assertEqual(case.children.started(), 0, case.text())  # no builder started
            self.assertEqual(case.results(), ["try", "asked"])
            case.loop(passes=1)
            self.assertEqual(case.children.started(), 0, case.text())  # the head is tried once more
            self.assertEqual(case.results(), ["try", "asked", "try", "asked"])
            case.loop(passes=2)
            self.assertEqual(case.children.started(), 0, case.text())  # then it stops
            self.assertEqual(case.results(), ["try", "asked", "try", "asked"])
        finally:
            case.tearDown()


class LeftoverRemakeTests(rs.RunCase):
    """A clean leftover that is still the registered worktree of the same task
    on its branch is removed and made again, as for a missing worktree."""

    def failed_task(self):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 2},
                                       {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual((out.state, out.reason), ("failed", "tests"))
        return goal

    def fix(self, goal, scripts):
        self.make_env(scripts)
        return gr.run_fix_try(self.env, goal, T1)

    def passing(self, goal):
        return self.fix(goal, [{"steps": rs.builder_steps(files={"umwayi/piece1.py": "x = 2\n"}), "spend": 1},
                               {"steps": rs.tester_steps(), "spend": 1},
                               {"steps": rs.check_steps(), "spend": 1}])

    def test_a_clean_leftover_on_the_branch_is_remade_and_the_try_runs(self):
        from umwayi import goalgit as gg

        goal = self.failed_task()
        path = gg.worktree_path(gg.real_root(self.root), goal, T1)
        self.assertTrue(os.path.lexists(path))  # the failed run left the task worktree behind
        rs.git(path, "reset", "--quiet", "--keep", "HEAD~1")  # behind the tip, clean, on the branch
        out = self.passing(goal)
        self.assertEqual((out.state, out.reason), ("in review", "checked"), self.out)
        self.assertEqual(self.children.started(), 3)
        tries = [e["data"] for e in goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0]
                 if e["kind"] == "fix_try"]
        self.assertEqual([(d["try_n"], d["result"]) for d in tries], [(1, "passed")])

    def test_a_dirty_leftover_is_still_refused(self):
        from umwayi import goalgit as gg

        goal = self.failed_task()
        path = gg.worktree_path(gg.real_root(self.root), goal, T1)
        (Path(path) / "umwayi" / "piece1.py").write_text("x = 9\n", encoding="utf-8")
        out = self.passing(goal)
        self.assertEqual((out.exit, out.state, out.word), (3, "failed", "worktree_not_clean"), self.out)
        self.assertEqual(self.children.started(), 0)

    def test_a_leftover_on_another_branch_is_still_refused(self):
        from umwayi import goalgit as gg

        goal = self.failed_task()
        path = gg.worktree_path(gg.real_root(self.root), goal, T1)
        rs.git(path, "checkout", "-q", "HEAD~1")  # detached and behind the tip: not the task branch
        out = self.passing(goal)
        self.assertEqual((out.exit, out.state, out.word), (3, "failed", "worktree_leftover"), self.out)
        self.assertEqual(self.children.started(), 0)


if __name__ == "__main__":
    unittest.main()
