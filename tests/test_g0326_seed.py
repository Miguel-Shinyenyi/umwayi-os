"""G-0326: the seed step. The personal root files stay out of git; the owner copies them to the project's Volume through the
terminal, and a slice puts them in the project's root once, never over a file that is there (like /etc/skel)."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, projects as pj, seed

REPO = Path(__file__).resolve().parents[1]
PLANT = "PLANTED-PRIVATE-TEXT-9d1c"


def put(base, rel, data=PLANT, mode=None):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "root-local"
        self.store = self.base / "store"
        self.home = self.base / "home"
        self.root.mkdir()
        self.home.mkdir()
        self.lines = []
        self.chowns = []

    def out(self, text):
        self.lines.append(text)

    def chown(self, path, uid, gid):
        self.chowns.append((str(path), uid, gid))

    def fill_root(self):
        for name in ("queue.md", "agents.yaml", "autonomy.yaml", "main-goal.md", "LOGBOOK.md", "LOGBOOK.record"):
            put(self.root, name)
        put(self.root, "memory/note.md")
        put(self.root, "memory/deep/other.md")


class PlanTests(Case):
    def test_the_default_set_is_the_named_files_and_the_memory_folder(self):
        self.fill_root()
        put(self.root, ".umwayi/state.json")
        put(self.root, ".codex/auth.json")  # a login is never in the set
        put(self.root, "src/app.py")
        found = seed.plan(self.root, "queue.md")
        names = sorted(rel for rel, _ in found["files"])
        self.assertEqual(names, ["LOGBOOK.md", "LOGBOOK.record", "agents.yaml", "autonomy.yaml", "main-goal.md",
                                 "memory/deep/other.md", "memory/note.md", "queue.md"])
        self.assertEqual(found["refused"], [])
        self.assertTrue(all(isinstance(size, int) and size > 0 for _, size in found["files"]))

    def test_with_state_adds_the_state_folder(self):
        self.fill_root()
        put(self.root, ".umwayi/state.json")
        names = [rel for rel, _ in seed.plan(self.root, "queue.md", with_state=True)["files"]]
        self.assertIn(".umwayi/state.json", names)

    def test_locks_pids_tokens_and_backups_of_the_state_folder_are_left_out_and_counted(self):
        put(self.root, "queue.md")
        put(self.root, ".umwayi/goals/g1.json")
        put(self.root, ".umwayi/run.lock")
        put(self.root, ".umwayi/serve.token")
        put(self.root, ".umwayi/goal.pid")
        put(self.root, ".umwayi/backup/old/a.json")
        found = seed.plan(self.root, "queue.md", with_state=True)
        names = [rel for rel, _ in found["files"]]
        self.assertIn(".umwayi/goals/g1.json", names)
        for gone in (".umwayi/run.lock", ".umwayi/serve.token", ".umwayi/goal.pid", ".umwayi/backup/old/a.json"):
            self.assertNotIn(gone, names)
        self.assertEqual(found["refused"], [])
        self.assertEqual(found["left_out"], 4)

    def test_the_queue_file_name_comes_from_the_project(self):
        put(self.root, "tasks.md")
        put(self.root, "queue.md")
        names = [rel for rel, _ in seed.plan(self.root, "tasks.md")["files"]]
        self.assertEqual(names, ["tasks.md"])

    def test_a_queue_file_name_that_is_a_path_is_refused(self):
        for bad in ("../queue.md", "/etc/passwd", "a/b.md", "", ".."):
            with self.assertRaises(ValueError):
                seed.plan(self.root, bad)

    def test_a_symlink_a_big_file_and_a_non_file_are_refused_with_a_reason_word(self):
        put(self.root, "queue.md")
        (self.root / "agents.yaml").symlink_to(self.root / "queue.md")
        put(self.root, "main-goal.md", "x" * 50)
        os.mkfifo(self.root / "autonomy.yaml")
        found = seed.plan(self.root, "queue.md", max_file=10)
        reasons = dict(found["refused"])
        self.assertEqual(reasons.get("agents.yaml"), "symlink")
        self.assertEqual(reasons.get("main-goal.md"), "too_big")
        self.assertEqual(reasons.get("autonomy.yaml"), "kind")

    def test_a_symlink_inside_a_folder_is_refused(self):
        put(self.root, "queue.md")
        put(self.root, "memory/a.md")
        (self.root / "memory" / "link.md").symlink_to(self.root / "queue.md")
        self.assertEqual(dict(seed.plan(self.root, "queue.md")["refused"]).get("memory/link.md"), "symlink")

    def test_too_many_files_is_one_refusal_word(self):
        for i in range(5):
            put(self.root, f"memory/f{i}.md")
        found = seed.plan(self.root, "queue.md", max_files=3)
        self.assertIn("too_many", [word for _, word in found["refused"]])

    def test_a_plan_holds_names_and_sizes_and_never_content(self):
        self.fill_root()
        self.assertNotIn(PLANT, json.dumps(seed.plan(self.root, "queue.md")))


class SafeNameTests(unittest.TestCase):
    def test_names_that_climb_or_start_at_the_root_are_refused(self):
        for bad in ("", "..", "../x", "a/../b", "/abs", "a//b", "./x", "a/./b", "a\\b", "a\0b"):
            self.assertFalse(seed.safe_rel(bad), bad)
        for good in ("queue.md", "memory/note.md", ".umwayi/state.json"):
            self.assertTrue(seed.safe_rel(good), good)


class StageTests(Case):
    def seeded_store(self):
        put(self.store, "seed/queue.md")
        put(self.store, "seed/memory/note.md")

    def place_and_restart(self):
        """n59: the driver places the staged files, the end snapshot reaches the Volume, the next start restores it (the marker is written then)."""
        (self.root / ".git").mkdir(exist_ok=True)
        seed.place(self.home, self.root, self.out, "toy")
        self.assertIsNone(seed.apply(self.store, self.home, None, self.chown, self.out, "toy", restored=True))

    def test_no_seed_folder_does_nothing_and_prints_nothing(self):
        self.assertIsNone(seed.apply(self.store, self.home, (7, 8), self.chown, self.out, "toy"))
        self.assertEqual(self.lines, [])

    def test_the_seed_is_staged_with_modes_and_owner(self):
        self.seeded_store()
        got = seed.apply(self.store, self.home, (7, 8), self.chown, self.out, "toy")
        self.assertEqual(got, {"staged": 2, "refused": 0})
        staged = self.home / ".seed"
        self.assertEqual((staged / "queue.md").read_text(encoding="utf-8"), PLANT)
        self.assertEqual(stat.S_IMODE((staged / "queue.md").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((staged / "memory").stat().st_mode), 0o700)
        owned = {path for path, uid, gid in self.chowns if (uid, gid) == (7, 8)}
        self.assertIn(str(staged / "queue.md"), owned)
        self.assertIn(str(staged / "memory"), owned)

    def test_the_printed_line_holds_counts_only(self):
        self.seeded_store()
        seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.assertEqual(len(self.lines), 1)
        text = self.lines[0]
        for forbidden in (PLANT, "queue.md", "note.md", "memory"):
            self.assertNotIn(forbidden, text)
        self.assertIn("2", text)

    def test_a_marker_stops_a_second_staging(self):
        self.seeded_store()
        seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.assertFalse((self.store / "seed" / ".applied").exists(), "n59: not at stage time")
        self.place_and_restart()
        self.assertTrue((self.store / "seed" / ".applied").is_file())
        self.assertNotIn("queue.md", (self.store / "seed" / ".applied").read_text(encoding="utf-8"))
        self.lines.clear()
        self.assertIsNone(seed.apply(self.store, self.home, None, self.chown, self.out, "toy"))
        self.assertFalse((self.home / ".seed").exists())
        self.assertEqual(self.lines, [])

    def test_the_again_marker_allows_one_more_staging_and_is_used_up(self):
        self.seeded_store()
        seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.place_and_restart()
        (self.store / "seed" / ".again").write_text("", encoding="utf-8")
        got = seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.assertEqual(got, {"staged": 2, "refused": 0})
        self.assertTrue((self.home / ".seed" / "queue.md").is_file())
        self.assertTrue((self.store / "seed" / ".again").exists(), "n59: used up only after the restored snapshot holds the placed files")
        self.place_and_restart()
        self.assertFalse((self.store / "seed" / ".again").exists())

    def test_a_symlink_in_the_seed_is_refused_and_counted(self):
        self.seeded_store()
        (self.store / "seed" / "evil.md").symlink_to("/etc/hostname")
        got = seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.assertEqual(got, {"staged": 2, "refused": 1})
        self.assertFalse((self.home / ".seed" / "evil.md").exists())

    def test_the_marker_files_are_not_staged(self):
        self.seeded_store()
        (self.store / "seed" / ".again").write_text("", encoding="utf-8")
        seed.apply(self.store, self.home, None, self.chown, self.out, "toy")
        self.assertFalse((self.home / ".seed" / ".again").exists())
        self.assertFalse((self.home / ".seed" / ".applied").exists())


class PlaceTests(Case):
    def setUp(self):
        super().setUp()
        self.proj_root = self.home / "root"
        (self.proj_root / ".git" / "info").mkdir(parents=True)
        put(self.home, ".seed/queue.md", "queued\n")
        put(self.home, ".seed/memory/note.md", "note\n")

    def test_an_absent_file_is_copied_with_modes_and_the_staging_goes(self):
        got = seed.place(self.home, self.proj_root, self.out, "toy")
        self.assertEqual(got, {"placed": 2, "skipped": 0})
        self.assertEqual((self.proj_root / "queue.md").read_text(encoding="utf-8"), "queued\n")
        self.assertEqual(stat.S_IMODE((self.proj_root / "queue.md").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.proj_root / "memory").stat().st_mode), 0o700)
        self.assertFalse((self.home / ".seed").exists())

    def test_a_file_that_is_there_is_never_overwritten(self):
        put(self.proj_root, "queue.md", "kept\n")
        got = seed.place(self.home, self.proj_root, self.out, "toy")
        self.assertEqual(got, {"placed": 1, "skipped": 1})
        self.assertEqual((self.proj_root / "queue.md").read_text(encoding="utf-8"), "kept\n")

    def test_a_symlink_at_the_target_is_not_followed(self):
        outside = self.base / "outside.txt"
        outside.write_text("keep", encoding="utf-8")
        (self.proj_root / "queue.md").symlink_to(outside)
        seed.place(self.home, self.proj_root, self.out, "toy")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_the_names_are_added_to_the_git_exclude_file_so_nothing_personal_can_be_committed(self):
        seed.place(self.home, self.proj_root, self.out, "toy")
        text = (self.proj_root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn("/queue.md", text.splitlines())
        self.assertIn("/memory/", text.splitlines())

    def test_the_exclude_lines_are_not_repeated_on_a_second_run(self):
        seed.place(self.home, self.proj_root, self.out, "toy")
        put(self.home, ".seed/queue.md", "again\n")
        seed.place(self.home, self.proj_root, self.out, "toy")
        lines = (self.proj_root / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count("/queue.md"), 1)

    def test_one_line_with_counts_only(self):
        seed.place(self.home, self.proj_root, self.out, "toy")
        self.assertEqual(len(self.lines), 1)
        for forbidden in ("queue.md", "note.md", "queued", "memory"):
            self.assertNotIn(forbidden, self.lines[0])
        self.assertIn("seeded 2 files", self.lines[0])
        self.assertIn("skipped 0 that already exist", self.lines[0])

    def test_no_root_yet_keeps_the_staging_for_the_next_start(self):
        import shutil
        shutil.rmtree(self.proj_root)
        self.assertIsNone(seed.place(self.home, self.proj_root, self.out, "toy"))
        self.assertTrue((self.home / ".seed" / "queue.md").is_file())

    def test_no_staging_does_nothing(self):
        import shutil
        shutil.rmtree(self.home / ".seed")
        self.assertIsNone(seed.place(self.home, self.proj_root, self.out, "toy"))
        self.assertEqual(self.lines, [])

    def test_a_staged_name_that_climbs_is_refused(self):
        bad = self.home / ".seed" / "sub"
        bad.mkdir()
        with mock.patch.object(seed, "_walk", return_value=[("../escape.md", self.home / ".seed" / "queue.md")]):
            seed.place(self.home, self.proj_root, self.out, "toy")
        self.assertFalse((self.home / "escape.md").exists())
        self.assertFalse((self.proj_root.parent / "escape.md").exists())


class HookTests(Case):
    def test_the_driver_places_the_seed_after_the_clone_and_before_the_hook(self):
        text = (REPO / "deploy" / "driver.py").read_text(encoding="utf-8")
        body = text[text.index("    def prepare(self)"):text.index("    def _behind_count")]
        self.assertIn("seed.place(", body)
        self.assertLess(body.index("self.clone("), body.index("seed.place("))
        self.assertLess(body.index("seed.place("), body.index("safety.install_hook"))

    def test_a_seed_that_fails_never_stops_the_slice(self):
        project = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md",
                             50, "0 */6 * * *", True, "MIT")
        root = self.home / "root"
        (root / ".git").mkdir(parents=True)
        d = driver.Driver(project, self.home, 60, out=self.out, environ={})
        with mock.patch.object(seed, "place", side_effect=OSError("boom")), \
                mock.patch.object(driver.safety, "install_hook", return_value=True):
            self.assertIsNone(d.prepare())

    def test_run_slice_stages_the_seed_after_the_restore(self):
        text = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        body = text[text.index("def run_slice"):text.index("def open_shell")]
        self.assertIn("seed.apply(", body)
        self.assertLess(body.index("snapshot.restore("), body.index("seed.apply("))
        self.assertLess(body.index("seed.apply("), body.index("deploy.driver"))


class ScriptTests(Case):
    SCRIPT = REPO / "docs" / "umwayi-seed.sh"

    def run_script(self, *args, env=None, cwd=None):
        e = dict(os.environ)
        e.update(env or {})
        return subprocess.run(["bash", str(self.SCRIPT), *args], capture_output=True, text=True, env=e,
                              cwd=cwd or str(REPO), timeout=60)

    def test_the_script_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", str(self.SCRIPT)], capture_output=True).returncode, 0)
        self.assertTrue(self.SCRIPT.read_text(encoding="utf-8").startswith("#!/bin/bash"))

    def test_a_dry_run_shows_names_and_sizes_and_never_content(self):
        self.fill_root()
        got = self.run_script("--project", "self", "--root", str(self.root))
        self.assertEqual(got.returncode, 0, got.stderr)
        text = got.stdout + got.stderr
        self.assertIn("queue.md", text)
        self.assertIn("modal volume put", text)
        self.assertNotIn(PLANT, text)
        self.assertIn("dry run", text.lower())

    def test_a_dry_run_runs_no_modal(self):
        self.fill_root()
        log = self.base / "modal.log"
        fake = self.base / "fake-modal"
        fake.write_text(f"#!/bin/bash\necho \"$@\" >> {log}\n", encoding="utf-8")
        fake.chmod(0o755)
        self.run_script("--project", "self", "--root", str(self.root), env={"MODAL_BIN": str(fake)})
        self.assertFalse(log.exists())

    def test_go_puts_each_top_level_entry_into_the_seed_folder_of_the_project_volume(self):
        self.fill_root()
        log = self.base / "modal.log"
        fake = self.base / "fake-modal"
        fake.write_text(f"#!/bin/bash\necho \"$@\" >> {log}\n", encoding="utf-8")
        fake.chmod(0o755)
        got = self.run_script("--project", "self", "--root", str(self.root), "--go", env={"MODAL_BIN": str(fake)})
        self.assertEqual(got.returncode, 0, got.stderr)
        calls = log.read_text(encoding="utf-8").splitlines()
        volume = [p for p in json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))["projects"]
                  if p["id"] == "self"][0]["volume"]
        self.assertTrue(all(c.startswith(f"volume put {volume} ") for c in calls), calls)
        self.assertTrue(any(c.endswith(" /seed/queue.md") for c in calls), calls)
        self.assertTrue(any(c.endswith(" /seed/memory") for c in calls), calls)
        self.assertNotIn(PLANT, got.stdout + got.stderr)

    def test_go_refuses_when_the_plan_has_a_refused_entry(self):
        self.fill_root()
        (self.root / "agents.yaml").unlink()
        (self.root / "agents.yaml").symlink_to(self.root / "queue.md")
        log = self.base / "modal.log"
        fake = self.base / "fake-modal"
        fake.write_text(f"#!/bin/bash\necho \"$@\" >> {log}\n", encoding="utf-8")
        fake.chmod(0o755)
        got = self.run_script("--project", "self", "--root", str(self.root), "--go", env={"MODAL_BIN": str(fake)})
        self.assertNotEqual(got.returncode, 0)
        self.assertFalse(log.exists())

    def test_again_adds_the_marker_and_forces_the_put(self):
        self.fill_root()
        log = self.base / "modal.log"
        fake = self.base / "fake-modal"
        fake.write_text(f"#!/bin/bash\necho \"$@\" >> {log}\n", encoding="utf-8")
        fake.chmod(0o755)
        self.run_script("--project", "self", "--root", str(self.root), "--again", "--go", env={"MODAL_BIN": str(fake)})
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(all("--force" in c for c in calls if c.endswith("/seed/queue.md")), calls)
        self.assertTrue(any(c.endswith(" /seed/.again") for c in calls), calls)

    def test_extra_words_and_unknown_projects_are_refused(self):
        self.assertEqual(self.run_script("--project", "self", "--root", str(self.root), "--rm-rf").returncode, 64)
        self.assertNotEqual(self.run_script("--project", "no-such-project", "--root", str(self.root)).returncode, 0)
        self.assertEqual(self.run_script().returncode, 64)

    def test_a_project_that_is_not_self_works(self):
        data = json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))
        data["projects"].append({"id": "toy", "kind": "hackathon", "repo": "https://github.com/someone/toy",
                                 "branch_prefix": "umwayi/", "volume": "umwayi-project-toy", "queue_file": "tasks.md",
                                 "daily_cap_uu": 50, "schedule": "0 */6 * * *", "enabled": True, "licence": "MIT"})
        projects = self.base / "projects.json"
        projects.write_text(json.dumps(data), encoding="utf-8")
        put(self.root, "tasks.md")
        got = self.run_script("--project", "toy", "--root", str(self.root), env={"UMWAYI_PROJECTS": str(projects)})
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("tasks.md", got.stdout)
        self.assertIn("umwayi-project-toy", got.stdout)


class CliTests(Case):
    def test_info_prints_the_volume_and_queue_file_of_a_project(self):
        got = subprocess.run([sys.executable, "-m", "deploy.seed", "info", "self"], capture_output=True, text=True, cwd=str(REPO))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("volume=umwayi-project-self", got.stdout)
        self.assertIn("queue_file=queue.md", got.stdout)


class DocTests(unittest.TestCase):
    def test_the_two_pages_exist_and_the_design_says_it_is_not_built(self):
        design = (REPO / "docs" / "modal-seed-and-sync.md").read_text(encoding="utf-8")
        self.assertIn("DESIGN, NOT BUILT", design)
        for word in ("lease", "standby", "rsync", "skel"):
            self.assertIn(word, design.lower())
        onboard = (REPO / "docs" / "onboard-existing-project.md").read_text(encoding="utf-8")
        self.assertIn("umwayi --root", onboard)
        self.assertIn("map build", onboard)
        self.assertIn("unverified", onboard.lower())

    def test_no_em_dash_in_the_new_files(self):
        for name in ("docs/modal-seed-and-sync.md", "docs/onboard-existing-project.md", "docs/umwayi-seed.sh", "deploy/seed.py"):
            self.assertNotIn("—", (REPO / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
