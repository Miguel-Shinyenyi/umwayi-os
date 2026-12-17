"""Muse try 8, part 6: stories, videos and the project bible. Planted temp roots, real FileStore, stdlib only."""

import ast
import json
import os
import socket
import subprocess
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from umwayi import accounts
from umwayi import accountprojects as projects
from umwayi import accountstory as storymod
from umwayi import goalpacket as gp
from umwayi import taskqueue

NOW = "2026-12-17"
ADMIN_EMAILS = ["owner@example.test"]
EPOCH = 1794000000


def plan_packets(n=2):
    tasks = [{"goal": f"Do the numbered piece of work number {i} now.", "context": [],
              "checks": [f"Check number {i} of the piece can be answered pass or fail."], "size": 40,
              "files": [f"umwayi/piece{i}.py", f"tests/goal/test_piece{i}.py"]} for i in range(1, n + 1)]
    return gp.parse_plan(json.dumps({"tasks": tasks}).encode("utf-8"))


class Base(unittest.TestCase):
    def make_users(self):
        root = Path(tempfile.mkdtemp(prefix="umwayi-story-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        store = accounts.FileStore.open(root)
        admin = accounts.create_user(store, "Owner@example.test", "Owner", ADMIN_EMAILS, NOW)
        user_a = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, NOW)
        user_b = accounts.create_user(store, "b@example.test", "User B", ADMIN_EMAILS, NOW)
        return root, store, admin, user_a, user_b

    def make_project(self, store, user, name="Orchard"):
        record = projects.create_project(store, user, name, NOW)
        work = projects.project_root(store, user, record["id"])
        return record["id"], work

    def refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def plant_goal(self, work, gid, text, states=("merged",), spent=0):
        folder = work / ".umwayi" / "goals" / gid
        folder.mkdir(parents=True, exist_ok=True)
        digest = sha256(text.encode("utf-8")).hexdigest()
        goal = {"version": 1, "goal": gid, "text": text, "length": len(text),
                "text_sha256": digest, "created": EPOCH, "guide": "claude-guide",
                "guide_model": "", "guide_effort": "", "plan_budget_uu": 20,
                "plan_hours": 168, "wait_hours": 24, "plan": None, "approved": False,
                "builder": "", "tester": "", "goal_budget_uu": 0,
                "tester_model": "", "tester_effort": "", "stopped": None, "refused": None}
        (folder / "goal.json").write_text(json.dumps(goal), encoding="utf-8")
        packets = plan_packets(len(states))
        for i, (packet, state) in enumerate(zip(packets, states)):
            task = {"version": 1, "id": packet.id, "state": state, "reason": "approved",
                    "seq": i, "dropped": False, "packet": packet.to_dict(),
                    "sha256": packet.sha256(), "approval": None, "base": "",
                    "branch": "", "tip": "", "commit": "", "spent_uu": spent}
            (folder / f"{packet.id}.json").write_text(json.dumps(task), encoding="utf-8")
        return [packet.id for packet in packets]

    def plant_queue(self, work, rows):
        text = taskqueue.TEMPLATE + "".join(
            "| " + " | ".join(["Q-%04d" % num, kind, title, status, rec, answer, answered]) + " |\n"
            for num, kind, title, status, rec, answer, answered in rows)
        (work / "queue.md").write_text(text, encoding="utf-8")

    def plant_part(self, work, gid, tid, body="The story.", pr="12"):
        folder = work / "docs-parts" / "status-log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{gid}-{tid}.md").write_text(
            f"date: {NOW}\npr: {pr}\nwhat: Built the piece.\ntests: Ran the checks.\n\n{body}\n",
            encoding="utf-8")

    def plant_clip(self, work, pr="12"):
        folder = work / "videos"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"pr-{pr}.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

    def plant_project(self, store, user, goal_text="Grow an orchard for the village. It feeds people."):
        pid, work = self.make_project(store, user)
        self.plant_queue(work, [
            (1, "task", "Orchard work", "open", "Grow it. [node 1.1]", "", ""),
        ])
        projects.save_goal(store, user, pid, goal_text, NOW)
        tids = self.plant_goal(work, "G-0001", "Plan the queue task Q-0001: grow an orchard.",
                               states=("merged",), spent=3)
        return pid, work, tids[0]


class StoryTests(Base):
    def test_present_story_has_all_fields_and_video_off(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="We planted the trees. It worked.")
        found = storymod.story(store, user_a, pid, "G-0001", tid)
        self.assertEqual(found["goal"], "G-0001")
        self.assertEqual(found["task"], tid)
        self.assertEqual(found["title"], "Orchard work")
        self.assertIn("We planted the trees.", found["text"])
        self.assertFalse(found["video"])

    def test_video_flag_on_when_clip_exists(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="We planted the trees. It worked.")
        self.plant_clip(work)
        found = storymod.story(store, user_a, pid, "G-0001", tid)
        self.assertTrue(found["video"])

    def test_video_flag_off_when_pr_is_none(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="We planted the trees.", pr="none")
        self.plant_clip(work)
        found = storymod.story(store, user_a, pid, "G-0001", tid)
        self.assertFalse(found["video"])

    def test_missing_story_returns_none(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, tid = self.plant_project(store, user_a)
        self.assertIsNone(storymod.story(store, user_a, pid, "G-0001", tid))

    def test_empty_story_text_returns_none(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="   ")
        self.assertIsNone(storymod.story(store, user_a, pid, "G-0001", tid))

    def test_corrupt_part_fails_closed(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        folder = work / "docs-parts" / "status-log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"G-0001-{tid}.md").write_text("no headers here\n", encoding="utf-8")
        self.refused(storymod.story, store, user_a, pid, "G-0001", tid)

    def test_oversize_part_file_fails_closed(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        folder = work / "docs-parts" / "status-log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"G-0001-{tid}.md").write_bytes(
            f"date: {NOW}\npr: 12\nwhat: x\ntests: y\n\n".encode() + b"z" * (64 * 1024))
        self.refused(storymod.story, store, user_a, pid, "G-0001", tid)

    def test_long_story_is_cut_with_the_fixed_marker(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="word " * 3000)
        found = storymod.story(store, user_a, pid, "G-0001", tid)
        self.assertLessEqual(len(found["text"].encode("utf-8")), 8 * 1024)
        self.assertTrue(found["text"].endswith(storymod.CUT_MARK))

    def test_bad_goal_and_task_ids_refuse(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _tid = self.plant_project(store, user_a)
        for goal, task in (("../x", "T-01"), ("G-0001", "../../x"), ("G-1", "T-01"),
                           ("G-0001", "T-1"), ("G-0001", None), (None, "T-01")):
            self.refused(storymod.story, store, user_a, pid, goal, task)

    def test_missing_task_record_fails_closed(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="A story with no task file.")
        (work / ".umwayi" / "goals" / "G-0001" / f"{tid}.json").unlink()
        self.refused(storymod.story, store, user_a, pid, "G-0001", tid)


class StoriesTests(Base):
    def plant_two(self, store, user):
        pid, work = self.make_project(store, user)
        projects.save_goal(store, user, pid, "Grow an orchard. It feeds people.", NOW)
        first = self.plant_goal(work, "G-0001", "First goal text.", states=("merged",))[0]
        second = self.plant_goal(work, "G-0002", "Second goal text.", states=("merged",))[0]
        self.plant_part(work, "G-0001", first, body="First story line.\nSecond line.")
        self.plant_part(work, "G-0002", second, body="Problem: the soil was poor. Now it grows.")
        self.plant_clip(work)
        return pid, work, first, second

    def test_newest_first_with_first_line_and_video(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, first, second = self.plant_two(store, user_a)
        found = storymod.stories(store, user_a, pid)
        self.assertEqual([(entry["goal"], entry["task"]) for entry in found],
                         [("G-0002", second), ("G-0001", first)])
        self.assertNotIn("text", found[0])
        self.assertLessEqual(len(found[1]["first_line"]), 160)
        self.assertTrue(found[0]["first_line"].startswith("Problem:"))
        self.assertTrue(all(entry["video"] for entry in found))

    def test_limit_is_honored(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _first, _second = self.plant_two(store, user_a)
        found = storymod.stories(store, user_a, pid, limit=1)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["goal"], "G-0002")

    def test_bad_limit_refuses(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _first, _second = self.plant_two(store, user_a)
        for bad in (-1, "1", None, True):
            self.refused(storymod.stories, store, user_a, pid, bad)

    def test_tasks_without_stories_are_left_out(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        projects.save_goal(store, user_a, pid, "Grow an orchard.", NOW)
        self.plant_goal(work, "G-0003", "Bare goal.", states=("merged",))
        self.assertEqual(storymod.stories(store, user_a, pid), [])


class BibleTests(Base):
    def plant_bible(self, store, user):
        pid, work = self.make_project(store, user, name="Orchard")
        projects.save_goal(
            store, user, pid,
            "Grow an orchard for the village. It feeds people all year.", NOW)
        merged = self.plant_goal(work, "G-0001", "Plan the queue task Q-0001: grow an orchard.",
                                 states=("merged", "merged"), spent=3)
        self.plant_queue(work, [
            (1, "task", "Orchard work", "open", "Grow it.", "", ""),
        ])
        self.plant_part(work, "G-0001", merged[0],
                         body="We planted the first trees. Problem: the soil was poor at first. Now it grows.")
        self.plant_part(work, "G-0001", merged[1],
                         body="We pressed the fruit. It sold well.")
        running = self.plant_goal(work, "G-0002", "Second goal text.", states=("running",))[0]
        return pid, work, merged, running

    def test_bible_sections(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _merged, _running = self.plant_bible(store, user_a)
        text = storymod.bible(store, user_a, pid)
        self.assertIn("## Why this project exists", text)
        self.assertIn("Grow an orchard for the village.", text)
        self.assertIn("## What was built", text)
        self.assertIn("## Problems solved", text)
        self.assertIn("Problem: the soil was poor at first.", text)
        self.assertIn("Now it grows.", text)
        self.assertIn("## Still open", text)
        self.assertNotIn("1794", text)
        self.assertNotIn("2026", text)

    def test_bible_built_twice_is_equal(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _merged, _running = self.plant_bible(store, user_a)
        self.assertEqual(storymod.bible(store, user_a, pid), storymod.bible(store, user_a, pid))

    def test_bible_shuffled_input_is_equal(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid_a, _w, _m, _r = self.plant_bible(store, user_a)
        first = storymod.bible(store, user_a, pid_a)
        _root2, store2, _admin2, user_c, _b2 = self.make_users()
        pid_b, work_b = self.make_project(store2, user_c, name="Orchard")
        projects.save_goal(
            store2, user_c, pid_b,
            "Grow an orchard for the village. It feeds people all year.", NOW)
        rev = self.plant_goal(work_b, "G-0002", "Second goal text.", states=("running",))[0]
        fwd = self.plant_goal(work_b, "G-0001", "Plan the queue task Q-0001: grow an orchard.",
                              states=("merged", "merged"), spent=3)
        self.plant_queue(work_b, [
            (1, "task", "Orchard work", "open", "Grow it.", "", ""),
        ])
        self.plant_part(work_b, "G-0001", fwd[1], body="We pressed the fruit. It sold well.")
        self.plant_part(work_b, "G-0001", fwd[0],
                        body="We planted the first trees. Problem: the soil was poor at first. Now it grows.")
        self.assertEqual(first, storymod.bible(store2, user_c, pid_b))

    def test_bible_changes_when_one_story_changes(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, merged, _running = self.plant_bible(store, user_a)
        before = storymod.bible(store, user_a, pid)
        self.plant_part(work, "G-0001", merged[0], body="A wholly different tale. Nothing alike.")
        self.assertNotEqual(before, storymod.bible(store, user_a, pid))

    def test_still_open_lists_unmerged_titles_only(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _merged, _running = self.plant_bible(store, user_a)
        text = storymod.bible(store, user_a, pid)
        still = text.split("## Still open")[1]
        self.assertIn("Do the numbered piece of work number 1 now.", still)
        what = text.split("## What was built")[1].split("## Problems solved")[0]
        self.assertNotIn("Do the numbered piece of work number 1 now.", what)

    def test_no_model_or_network_call(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work, _merged, _running = self.plant_bible(store, user_a)

        def _raise(*args, **kwargs):
            raise AssertionError("network is not allowed in tests")

        with mock.patch.object(socket, "socket", _raise), \
                mock.patch.object(subprocess, "Popen", _raise), \
                mock.patch.object(subprocess, "run", _raise):
            storymod.stories(store, user_a, pid)
            storymod.bible(store, user_a, pid)


class IsolationTests(Base):
    def test_other_users_pid_is_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="A private story.")
        self.refused(storymod.story, store, user_b, pid, "G-0001", tid)
        self.refused(storymod.stories, store, user_b, pid)
        self.refused(storymod.bible, store, user_b, pid)

    def test_bad_pids_and_path_tricks_refuse(self):
        _root, store, _admin, user_a, _b = self.make_users()
        _pid, _work, _tid = self.plant_project(store, user_a)
        for bad in ("../x", "a/b", "", None, 7, "G-0001", "no-such-pid-0000"):
            self.refused(storymod.story, store, user_a, bad, "G-0001", "T-01")
            self.refused(storymod.stories, store, user_a, bad)
            self.refused(storymod.bible, store, user_a, bad)

    def test_admin_read_is_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="A story the admin may read.")
        storymod.story(store, admin, pid, "G-0001", tid)
        storymod.bible(store, admin, pid)
        lines = accounts.audit_for(store, user_a)
        self.assertTrue(lines)
        for entry in lines:
            self.assertEqual(entry["user"], user_a["id"])
            self.assertEqual(entry["who"], admin["id"])
            self.assertEqual(entry["what"], "get_project")

    def test_link_at_story_part_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        folder = work / "docs-parts" / "status-log"
        folder.mkdir(parents=True, exist_ok=True)
        outside = work / "outside.md"
        outside.write_text(f"date: {NOW}\npr: none\nwhat: x\ntests: y\n\nA story.\n", encoding="utf-8")
        os.symlink(str(outside), str(folder / f"G-0001-{tid}.md"))
        self.refused(storymod.story, store, user_a, pid, "G-0001", tid)

    def test_link_at_clip_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work, tid = self.plant_project(store, user_a)
        self.plant_part(work, "G-0001", tid, body="A story with a linked clip.")
        folder = work / "videos"
        folder.mkdir(parents=True, exist_ok=True)
        outside = work / "outside.mp4"
        outside.write_bytes(b"\x00" * 16)
        os.symlink(str(outside), str(folder / "pr-12.mp4"))
        self.refused(storymod.story, store, user_a, pid, "G-0001", tid)


class BoundaryTests(Base):
    def test_the_module_imports_no_network_no_clock(self):
        tree = ast.parse(Path(storymod.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "os", "re", "umwayi"})
        text = Path(storymod.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "datetime",
                     "import time", "from time"):
            self.assertNotIn(word, text, word)

    def test_no_secret_shaped_string_lives_in_the_story_module(self):
        text = Path(storymod.__file__).read_text(encoding="utf-8")
        for shape in ("GOCSPX-", "-----BEGIN PRIVATE KEY-----",
                      "-----BEGIN RSA PRIVATE KEY-----",
                      "-----BEGIN EC PRIVATE KEY-----",
                      "-----BEGIN OPENSSH PRIVATE KEY-----",
                      "-----BEGIN PUBLIC KEY-----",
                      ".apps.googleusercontent.com"):
            self.assertNotIn(shape, text, shape)


if __name__ == "__main__":
    unittest.main()
