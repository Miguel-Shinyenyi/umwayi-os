"""G-0350a: the owner's TRACKED personal files (`rules.yaml`, `units.yaml`) reach a Modal root.

The clone of the public repo already has a generic `rules.yaml` and `units.yaml`, so the rule "never over a file that is there"
left the generic rules in place on Modal: no goal agent had a yes rule and the first planning run of goal G-0001 ended with
`rules_said_ask`. A staged copy now replaces the generic one (on a first seed too), the worktree prefixes of the owner's own
machine in it become this root's worktree root, and the file is hidden from git with `skip-worktree` through the driver's git
seam so the next fast forward is not refused. Fakes only: no process, no network."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from deploy import seed

MAC = "/Users/example/work/self-worktrees"  # example only
RULES = (
    "version: 1\n"
    "rules:\n"
    "  - id: goal-agents-start\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: goal_start\n"
    "      agent: [u-guide2, u-builder]\n"
    "  - id: wt-read\n"
    "    verdict: yes\n"
    "    matchers:\n"
    f"      cwd__prefix: {MAC}\n"
    f"      path__prefix: '{MAC}/'  # kept comment\n"
    f"      input_path__prefix: \"{MAC}/sub\"\n"
    f"      input_filePath__prefix: {MAC}/\n"  # G-0718d (E46-02): OpenCode 2.3.0 names the path field filePath
    "      note__prefix: /Users/example/other\n"
)
GENERIC = "version: 1\nrules: []\n"
UNITS = "version: 1\nlimits:\n  mode: open\n"


def put(base, rel, data):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


class Fake:
    """The driver's git seam: records the calls, answers with a return code."""

    def __init__(self, code=0, raises=False):
        self.calls, self.code, self.raises = [], code, raises

    def __call__(self, *args):
        self.calls.append(args)
        if self.raises:
            raise OSError("no git")
        return subprocess.CompletedProcess(args, self.code, "", "")


class TrackedPersonalFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.store, self.home = base / "store", base / "home"
        self.root = self.home / "root"
        (self.root / ".git" / "info").mkdir(parents=True)
        put(self.root, "rules.yaml", GENERIC)  # what the clone has
        put(self.root, "units.yaml", GENERIC)
        self.lines = []

    def run_seed(self, git=None, again=False):
        if again:
            (self.store / "seed").mkdir(parents=True, exist_ok=True)
            (self.store / "seed" / ".again").write_text("", encoding="utf-8")
        seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy")
        return seed.place(self.home, self.root, self.lines.append, "toy", git=git)

    def text(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def test_the_names_are_in_the_seed_plan(self):
        self.assertIn("rules.yaml", seed.NAMES)
        self.assertIn("units.yaml", seed.NAMES)
        src = Path(self.home.parent / "mac")
        put(src, "rules.yaml", RULES)
        put(src, "units.yaml", UNITS)
        put(src, "queue.md", "| Q-0001 |\n")
        names = [rel for rel, _ in seed.plan(src, "queue.md")["files"]]
        self.assertIn("rules.yaml", names)
        self.assertIn("units.yaml", names)

    def test_a_first_seed_replaces_the_generic_tracked_files(self):
        put(self.store, "seed/rules.yaml", RULES)
        put(self.store, "seed/units.yaml", UNITS)
        got = self.run_seed(git=Fake())
        self.assertEqual(self.text("units.yaml"), UNITS)
        self.assertIn("goal-agents-start", self.text("rules.yaml"))
        self.assertEqual(got["replaced"], 2)
        self.assertNotIn("skipped", {k: v for k, v in got.items() if v and k != "skipped"})

    def test_an_untracked_file_still_is_never_replaced_without_again(self):
        put(self.root, "queue.md", "root copy\n")
        put(self.store, "seed/queue.md", "seed copy\n")
        put(self.store, "seed/rules.yaml", RULES)
        self.run_seed(git=Fake())
        self.assertEqual(self.text("queue.md"), "root copy\n")

    def test_the_worktree_prefixes_name_this_roots_worktree_root(self):
        put(self.store, "seed/rules.yaml", RULES)
        got = self.run_seed(git=Fake())
        wt = str(self.root.resolve()) + "-worktrees"
        out = self.text("rules.yaml")
        self.assertEqual(got["prefixes"], 4)
        self.assertIn(f"      cwd__prefix: {wt}\n", out)
        self.assertIn(f"      path__prefix: '{wt}/'  # kept comment\n", out)
        self.assertIn(f'      input_path__prefix: "{wt}/sub"\n', out)
        self.assertIn(f"      input_filePath__prefix: {wt}/\n", out)  # G-0718d (E46-02)
        self.assertNotIn(MAC, out)

    def test_only_the_three_worktree_keys_change(self):
        put(self.store, "seed/rules.yaml", RULES)
        self.run_seed(git=Fake())
        before, after = RULES.splitlines(), self.text("rules.yaml").splitlines()
        self.assertEqual(len(before), len(after))
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual(len(changed), 4)
        for i in changed:
            self.assertIn("__prefix:", before[i])
        self.assertIn("      note__prefix: /Users/example/other", after)  # another key with a foreign path stays: not guessed

    def test_the_owner_copy_is_never_written_and_only_the_prefix_keys_of_a_worktree_root_change(self):
        """G-0719b (guide note 3): the rewrite touches the placed copy only; the source file passed to the seed stays byte for byte."""
        mac = self.home.parent / "mac"
        extra = (RULES + f"      cwd__prefix: {MAC.replace('-worktrees', '')}/plain\n"  # a prefix key whose value is no worktree root: not touched
                 "      tool: [Bash]\n      input_command__prefix: /Users/example/proj-worktrees\n")  # another key with a worktree path: not touched
        src = put(mac, "rules.yaml", extra)
        put(mac, "queue.md", "| Q-0001 |\n")
        before = src.read_bytes()
        mtime = src.stat().st_mtime_ns
        seed.plan(mac, "queue.md")  # the upload reads the owner copy
        put(self.store, "seed/rules.yaml", extra)  # what the upload put in the store (a copy)
        stored = (self.store / "seed" / "rules.yaml").read_bytes()
        self.run_seed(git=Fake())
        self.assertEqual(src.read_bytes(), before)
        self.assertEqual(src.stat().st_mtime_ns, mtime)
        self.assertEqual(sorted(p.name for p in mac.iterdir()), ["queue.md", "rules.yaml"])  # no temp file beside it
        self.assertEqual((self.store / "seed" / "rules.yaml").read_bytes(), stored)  # the store copy is the owner copy too
        wt = str(self.root.resolve()) + "-worktrees"
        old, new = extra.splitlines(), self.text("rules.yaml").splitlines()
        self.assertEqual(len(old), len(new))
        keys = ("cwd__prefix", "path__prefix", "input_path__prefix", "input_filePath__prefix")
        for a, b in zip(old, new):
            if a == b:
                continue
            self.assertTrue(any(a.strip().lstrip("- ").startswith(k + ":") for k in keys), a)
            self.assertIn(MAC, a)
            self.assertIn(wt, b)
        self.assertIn("      input_command__prefix: /Users/example/proj-worktrees", new)
        self.assertIn(f"      cwd__prefix: {MAC.replace('-worktrees', '')}/plain", new)

    def test_a_value_that_already_names_this_worktree_root_is_left_alone(self):
        wt = str(self.root.resolve()) + "-worktrees"
        put(self.store, "seed/rules.yaml", f"rules:\n  - cwd__prefix: {wt}\n")
        got = self.run_seed(git=Fake())
        self.assertNotIn("prefixes", got)
        self.assertEqual(self.text("rules.yaml"), f"rules:\n  - cwd__prefix: {wt}\n")

    def test_each_replaced_tracked_file_is_hidden_from_git(self):
        put(self.store, "seed/rules.yaml", RULES)
        put(self.store, "seed/units.yaml", UNITS)
        git = Fake()
        got = self.run_seed(git=git)
        self.assertEqual(sorted(git.calls), [("update-index", "--skip-worktree", "rules.yaml"),
                                             ("update-index", "--skip-worktree", "units.yaml")])
        self.assertEqual(got["hidden"], 2)
        self.assertIn("hidden from git 2", self.lines[-1])
        self.assertIn("rule paths rewritten 4", self.lines[-1])

    def test_an_untracked_seed_file_is_not_hidden(self):
        put(self.store, "seed/agents.yaml", "agents: []\n")
        git = Fake()
        self.run_seed(git=git)
        self.assertEqual(git.calls, [])

    def test_a_failing_git_does_not_stop_the_slice(self):
        put(self.store, "seed/rules.yaml", RULES)
        for git in (Fake(code=1), Fake(raises=True)):
            self.setUp()
            put(self.store, "seed/rules.yaml", RULES)
            got = self.run_seed(git=git)
            self.assertEqual(got["replaced"], 1)
            self.assertNotIn("hidden", got)

    def test_no_git_seam_means_no_hiding_and_the_old_report_line(self):
        put(self.store, "seed/agents.yaml", "agents: []\n")
        self.run_seed()
        self.assertNotIn("hidden", self.lines[-1])
        self.assertNotIn("rule paths", self.lines[-1])

    def test_the_tracked_files_get_no_exclude_line(self):
        put(self.store, "seed/rules.yaml", RULES)
        put(self.store, "seed/units.yaml", UNITS)
        put(self.store, "seed/queue.md", "| Q-0001 |\n")
        self.run_seed(git=Fake())
        exclude = (self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn("/queue.md", exclude)
        self.assertNotIn("rules.yaml", exclude)
        self.assertNotIn("units.yaml", exclude)

    def test_the_driver_passes_its_git_seam_to_place(self):
        text = Path(__file__).resolve().parents[1].joinpath("deploy", "driver.py").read_text(encoding="utf-8")
        self.assertIn("seed.place(self.home, self.root, self.out, self.p.id, git=", text)


if __name__ == "__main__":
    unittest.main()
