"""G-0347: when the seed puts agents.yaml into a root, a `workdir:` that is an absolute path missing in this container
(a folder of the owner's own machine) is rewritten to `<home>/agentwork`, which is created. Without it every agent fails
the check 'workdir must be an existing folder' and the first goal cannot start. Only workdir lines change."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from deploy import seed

MAC = "/Users/example/work/self-agentwork"  # a folder that does not exist here (example.test style, no real name)
AGENTS = (
    "# agents of the toy project\n"
    "agents:\n"
    "  - name: u-guide\n"
    "    platform: claude-code\n"
    "    command: claude\n"
    f"    workdir: {MAC}\n"
    "    max_turns: 40\n"
    "  - name: u-builder\n"
    "    platform: claude-code\n"
    "    command: claude\n"
    f"    workdir: '{MAC}'  # kept comment\n"
    "    max_turns: 60\n"
)


def put(base, rel, data):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


class WorkdirTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.store, self.home = base / "store", base / "home"
        self.root = self.home / "root"
        (self.root / ".git" / "info").mkdir(parents=True)
        self.lines = []
        self.agentwork = self.home / "agentwork"

    def stage(self, text=AGENTS, again=False):
        put(self.store, "seed/agents.yaml", text)
        if again:
            (self.store / "seed" / ".again").write_text("", encoding="utf-8")

    def run_seed(self):
        seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy")
        return seed.place(self.home, self.root, self.lines.append, "toy")

    def placed(self):
        return (self.root / "agents.yaml").read_text(encoding="utf-8")

    def test_the_missing_workdir_is_rewritten_and_the_agents_load(self):
        from umwayi import agents
        self.stage()
        got = self.run_seed()
        self.assertEqual(got["workdirs"], 2)
        self.assertIn(f"workdir: {self.agentwork}\n", self.placed())
        self.assertNotIn(MAC, self.placed())
        self.assertTrue(self.agentwork.is_dir())
        loaded = agents.load(self.root)  # the real check: absolute, existing, outside the root
        self.assertEqual([a.name for a in loaded], ["u-guide", "u-builder"])

    def test_only_the_workdir_lines_change(self):
        self.stage()
        self.run_seed()
        old, new = AGENTS.splitlines(), self.placed().splitlines()
        self.assertEqual(len(old), len(new))
        changed = [i for i, (a, b) in enumerate(zip(old, new)) if a != b]
        self.assertEqual(len(changed), 2)
        for i in changed:
            self.assertIn("workdir:", old[i])
        self.assertTrue(new[changed[1]].endswith("'  # kept comment") or new[changed[1]].endswith("  # kept comment"))
        self.assertEqual(old[0], new[0])

    def test_the_folder_is_made_private(self):
        self.stage()
        self.run_seed()
        self.assertEqual(self.agentwork.stat().st_mode & 0o777, 0o700)

    def test_an_existing_folder_is_left_alone(self):
        keep = self.home / "kept"
        keep.mkdir(parents=True)
        text = AGENTS.replace(MAC, str(keep))
        self.stage(text)
        got = self.run_seed()
        self.assertNotIn("workdirs", got)
        self.assertEqual(self.placed(), text)
        self.assertFalse(self.agentwork.exists())

    def test_the_report_line_is_the_old_one_when_nothing_is_rewritten(self):
        keep = self.home / "kept"
        keep.mkdir(parents=True)
        self.stage(AGENTS.replace(MAC, str(keep)))
        self.run_seed()
        self.assertIn("seeded 1 files, skipped 0 that already exist.", self.lines[-1])
        self.assertNotIn("workdirs", self.lines[-1])

    def test_the_report_line_counts_the_rewritten_workdirs(self):
        self.stage()
        self.run_seed()
        self.assertIn("seeded 1 files, workdirs rewritten 2, skipped 0 that already exist.", self.lines[-1])

    def test_a_link_in_place_of_the_folder_is_refused_and_the_file_is_not_changed(self):
        self.home.mkdir(parents=True, exist_ok=True)
        outside = self.store / "outside"
        outside.mkdir(parents=True)
        self.agentwork.symlink_to(outside)
        self.stage()
        got = self.run_seed()
        self.assertNotIn("workdirs", got)
        self.assertIn(MAC, self.placed())
        self.assertTrue(self.agentwork.is_symlink())
        self.assertEqual(list(outside.iterdir()), [])
        self.assertIn("symlink 1", self.lines[-1])

    def test_a_file_in_place_of_the_folder_is_refused(self):
        put(self.home, "agentwork", "not a folder\n")
        self.stage()
        got = self.run_seed()
        self.assertNotIn("workdirs", got)
        self.assertIn(MAC, self.placed())
        self.assertIn("kind 1", self.lines[-1])

    def test_again_replaces_agents_yaml_with_the_rewritten_text(self):
        put(self.root, "agents.yaml", "agents: []\n")
        self.stage(again=True)
        got = self.run_seed()
        self.assertEqual(got["replaced"], 1)
        self.assertEqual(got["workdirs"], 2)
        self.assertIn(str(self.agentwork), self.placed())
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.endswith(".seed-new")), [])

    def test_a_first_seed_never_overwrites_an_existing_agents_yaml(self):
        put(self.root, "agents.yaml", "agents: []\n")
        self.stage()
        got = self.run_seed()
        self.assertNotIn("workdirs", got)
        self.assertEqual(self.placed(), "agents: []\n")
        self.assertFalse(self.agentwork.exists())

    def test_other_files_are_not_touched(self):
        self.stage()
        put(self.store, "seed/main-goal.md", f"workdir: {MAC}\n")
        self.run_seed()
        self.assertEqual((self.root / "main-goal.md").read_text(encoding="utf-8"), f"workdir: {MAC}\n")


if __name__ == "__main__":
    unittest.main()
