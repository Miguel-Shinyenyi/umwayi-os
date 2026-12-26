"""G-0691a (guide's row G-0397, asks 2 and 3).

Ask 2: the `public: true` mark lifts the data rule only in a public root (`umwayi/publicroot.py`, called by `units.load`). A root with no
mark, an absorbed project root (a git work tree of another repository, also one that holds a COPY of the public units.yaml), and a path
that names Global Link+ or other private data never get the lifted rule. An unknown helper and an unreadable agents file still fail closed.
Ask 3: a builder that exits 0 with no change on every try ends at a bounded number of runs and a bounded UU per task, with the free
counters (`NO_CHANGE_FREE`, `SATISFIED_FREE`) and the fix cap (`goalfix.MAX_TRIES`) as the only bounds.
Real functions, temp roots, real git, no network, no modal."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import budget, datarule, goalfix as gf, goalrun as gr, publicroot, units

AGENTS = ("agents:\n"
          "  - name: u-claude\n    platform: claude-code\n    command: claude\n    workdir: {w}\n"
          "  - name: u-codex\n    platform: codex\n    command: codex\n    workdir: {w}\n")
PUBLIC_UNITS = "version: 1\npublic: true\n"
TODAY = "2026-12-26"
HUB = "https://github.com/Miguel-Shinyenyi/UMWAYI.git"
SELF = "https://github.com/Miguel-Shinyenyi/umwayi-os"


def plant(case, units_text, origin=None, name="root", git_file=False):
    """A root with agents.yaml and units.yaml. `origin`: a git work tree with that remote (None: no .git at all)."""
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0691a-")
    case.addCleanup(tmp.cleanup)
    root = Path(tmp.name) / name
    work = Path(tmp.name) / "work"
    root.mkdir(parents=True)
    work.mkdir()
    (root / "agents.yaml").write_text(AGENTS.format(w=work), encoding="utf-8")
    if units_text is not None:
        (root / "units.yaml").write_text(units_text, encoding="utf-8")
    if origin is not None:
        git = root / ".git"
        git.mkdir()
        cfg = "[core]\n\trepositoryformatversion = 0\n"
        if origin:
            cfg += f'[remote "origin"]\n\turl = {origin}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
        (git / "config").write_text(cfg, encoding="utf-8")
    return root


class PublicRootTests(unittest.TestCase):
    def sees(self, root, name="u-codex"):
        """u-codex has no providers row: only a public root sends it a user's text."""
        return datarule.reads_user_text(root, name, TODAY)

    def test_the_owner_mark_in_a_root_with_no_git_is_kept_the_stated_limit(self):
        self.assertTrue(self.sees(plant(self, PUBLIC_UNITS)))

    def test_umwayi_os_and_the_hub_are_the_public_roots_in_every_spelling_of_the_url(self):
        for url in (SELF, SELF + ".git", HUB, "git@github.com:Miguel-Shinyenyi/umwayi-os.git",
                    "https://x-access-token:abc@github.com/Miguel-Shinyenyi/umwayi-os.git", "ssh://git@github.com/miguel-shinyenyi/UMWAYI"):
            with self.subTest(url=url):
                self.assertTrue(self.sees(plant(self, PUBLIC_UNITS, origin=url)))

    def test_a_root_without_the_mark_never_gets_the_lifted_rule_even_in_a_public_repo(self):
        root = plant(self, "version: 1\n", origin=SELF)
        self.assertFalse(units.load(root, TODAY).public)
        self.assertFalse(self.sees(root))
        self.assertTrue(self.sees(root, "u-claude"))  # the hard rule still allows the decided platform
        self.assertFalse(self.sees(plant(self, None, origin=SELF)))  # no units.yaml at all

    def test_an_absorbed_project_root_with_no_mark_is_not_public(self):
        root = plant(self, "version: 1\n", origin="https://github.com/Miguel-Shinyenyi/some-private-project.git")
        self.assertFalse(units.load(root, TODAY).public)
        self.assertFalse(self.sees(root))

    def test_an_absorbed_project_root_with_a_copy_of_the_public_units_file_is_refused(self):
        # the seed step (deploy/seed.py REPLACE_TRACKED) can copy the owner's live units.yaml into any project root
        for url in ("https://github.com/Miguel-Shinyenyi/some-private-project.git", "https://github.com/someone/umwayi-os.git",
                    "https://example.org/Miguel-Shinyenyi/umwayi-os.git", "/Users/someone/clone-of-umwayi-os", ""):
            with self.subTest(origin=url):
                root = plant(self, PUBLIC_UNITS, origin=url)
                self.assertFalse(units.load(root, TODAY).public)
                self.assertFalse(self.sees(root))

    def test_the_real_units_file_of_this_repo_is_public_only_for_its_own_remote(self):
        text = (Path(__file__).resolve().parent.parent / "units.yaml").read_text(encoding="utf-8")
        self.assertIn("\npublic: true", text)
        self.assertTrue(self.sees(plant(self, text, origin=SELF)))
        self.assertFalse(self.sees(plant(self, text, origin="https://github.com/Miguel-Shinyenyi/global-link-plus.git")))

    def test_a_linked_work_tree_reads_the_config_of_the_common_folder(self):
        main = plant(self, PUBLIC_UNITS, origin="https://github.com/Miguel-Shinyenyi/other.git", name="main")
        tree = plant(self, PUBLIC_UNITS, name="tree")
        (main / ".git" / "worktrees" / "tree").mkdir(parents=True)
        (main / ".git" / "worktrees" / "tree" / "commondir").write_text("../..\n", encoding="utf-8")
        (tree / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'tree'}\n", encoding="utf-8")
        self.assertEqual(publicroot.origin_url(tree), "https://github.com/Miguel-Shinyenyi/other.git")
        self.assertFalse(self.sees(tree))
        (main / ".git" / "config").write_text(f'[remote "origin"]\n\turl = {SELF}\n', encoding="utf-8")
        self.assertTrue(self.sees(tree))

    def test_a_path_that_names_global_link_or_private_data_never_gets_the_lifted_rule(self):
        for part in ("Global Link+", "global-link", "GlobalLink", "global_link_plus", "confidential-notes"):
            with self.subTest(path=part):
                for url in (None, SELF):  # no git, and even the public remote
                    root = plant(self, PUBLIC_UNITS, origin=url, name=part)
                    self.assertFalse(publicroot.may_be_public(root))
                    self.assertFalse(units.load(root, TODAY).public)
                    self.assertFalse(self.sees(root))

    def test_a_repo_named_as_global_link_is_not_in_the_public_list(self):
        for repo in publicroot.PUBLIC_REPOS:
            self.assertNotRegex(repo, publicroot.PRIVATE_PATH)
        self.assertEqual(sorted(publicroot.PUBLIC_REPOS), ["github.com/miguel-shinyenyi/umwayi", "github.com/miguel-shinyenyi/umwayi-os"])

    def test_a_fault_reading_the_git_config_fails_closed(self):
        root = plant(self, PUBLIC_UNITS, origin=SELF)
        with mock.patch.object(publicroot, "origin_url", side_effect=OSError("denied")):
            self.assertFalse(publicroot.may_be_public(root))
            self.assertFalse(self.sees(root))

    def test_an_unknown_helper_and_an_unreadable_agents_file_still_fail_closed_in_a_public_root(self):
        root = plant(self, PUBLIC_UNITS, origin=SELF)
        self.assertTrue(self.sees(root))
        self.assertFalse(self.sees(root, "u-nobody"))
        self.assertFalse(self.sees(str(root) + "-missing", "u-claude"))
        (root / "agents.yaml").write_text("agents: [not: valid", encoding="utf-8")
        self.assertFalse(self.sees(root, "u-codex"))

    def test_the_free_route_gates_read_the_same_answer(self):
        # agents.py and muse.py read `units.load(...).public`, so a refused root is refused there too
        root = plant(self, PUBLIC_UNITS, origin="https://github.com/Miguel-Shinyenyi/some-private-project.git")
        self.assertFalse(units.load(root, TODAY).public)
        self.assertNotIn("public", units.load(root, TODAY).state())


# ---------------------------------------------------------------------------------------------------- ask 3

BUILDER_SPEND_UU = 5
NOOP = {"steps": [{"exit": 0}], "spend": BUILDER_SPEND_UU}  # a builder that exits 0 and changes nothing, every try
FIRST_BUILD_UU = 2 + 1  # the first build (spend 2) and its tester (1), from `FixCase.failed_task`


def runs_bound():
    """The most builder runs of one task: the first build, the free no change tries, the free satisfied tries, the counted tries."""
    return 1 + gr.NO_CHANGE_FREE + gr.SATISFIED_FREE + gf.MAX_TRIES


class NoChangeBoundTests(FixCase):
    def drive(self, limit):
        """Fix tries on a task whose builder changes nothing, until it needs the owner or `limit` tries were made."""
        goal = self.failed_task()
        made, last = 0, None
        while made < limit:
            self.make_env([dict(NOOP) for _ in range(2)])
            last = gr.run_fix_try(self.env, goal, T1)
            if last.exit == 3:  # needs owner (fix_cap)
                break
            made += 1
        return goal, made, last

    def booked_uu(self):
        return budget.day_totals(budget.read_ledger(self.root), self.env.when()[:10]).used // rs.U

    def test_the_constants_are_the_ones_the_arithmetic_uses(self):
        self.assertEqual((gr.NO_CHANGE_FREE, gr.SATISFIED_FREE, gf.MAX_TRIES), (3, 2, 3))
        self.assertEqual(runs_bound(), 9)

    def test_a_builder_that_exits_0_with_no_change_on_every_try_ends_at_a_bounded_number_of_runs(self):
        goal, made, last = self.drive(limit=runs_bound() + 3)
        self.assertEqual((last.exit, last.state, last.reason), (3, "needs owner", "fix_cap"))
        self.assertEqual(self.record(goal)["state"], "needs owner")
        # every try here ends `no_commit`: NO_CHANGE_FREE free tries, then MAX_TRIES counted ones, the third ends the task
        self.assertEqual(made + 1, gr.NO_CHANGE_FREE + gf.MAX_TRIES)
        self.assertEqual(gf.failed_tries(self.events(goal)), gf.MAX_TRIES)

    def test_the_total_runs_and_the_uu_booked_per_task_stay_under_the_bound(self):
        goal, made, last = self.drive(limit=runs_bound() + 3)
        events = self.events(goal)
        free = sum(1 for e in events if e["kind"] == "no_change_free")
        self.assertEqual(free, gr.NO_CHANGE_FREE)
        fix_runs = free + gf.failed_tries(events)  # a free try and a counted try each ran one builder and no tester
        total_runs = 1 + fix_runs  # plus the first build
        self.assertLessEqual(total_runs, runs_bound())
        self.assertEqual(total_runs, 1 + gr.NO_CHANGE_FREE + gf.MAX_TRIES)
        bound_uu = FIRST_BUILD_UU + (runs_bound() - 1) * BUILDER_SPEND_UU  # the first build (builder 2, tester 1) and 8 fix runs: 43
        self.assertLessEqual(self.booked_uu(), bound_uu)
        self.assertEqual(self.booked_uu(), FIRST_BUILD_UU + fix_runs * BUILDER_SPEND_UU)  # nothing else was booked: no tester ran

    def test_the_test_fails_when_a_free_counter_stops_being_bounded(self):
        # with NO_CHANGE_FREE made large the same builder is still running after the bound: the assertions above would fail
        with mock.patch.object(gr, "NO_CHANGE_FREE", 50):
            goal, made, last = self.drive(limit=runs_bound() + 1)
        self.assertNotEqual(last.exit, 3, "the task must still be running: the free tries have no end")
        self.assertGreater(1 + made, runs_bound() - 1)


if __name__ == "__main__":
    unittest.main()
