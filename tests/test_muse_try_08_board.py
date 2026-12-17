"""Muse try 8, part 5: the task board and the mind map. Planted temp roots, real FileStore, stdlib only."""

import ast
import json
import os
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from umwayi import accounts
from umwayi import accountboard as boardmod
from umwayi import accountprojects as projects
from umwayi import goalpacket as gp
from umwayi import goaltree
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
        root = Path(tempfile.mkdtemp(prefix="umwayi-board-"))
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

    def refused(self, func, *args):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def plant_goal(self, work, gid, text, states=("queued",), spent=0):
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

    def plant_part(self, work, gid, tid, pr="12"):
        folder = work / "docs-parts" / "status-log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{gid}-{tid}.md").write_text(
            f"date: {NOW}\npr: {pr}\nwhat: Built the piece.\ntests: Ran the checks.\n\nThe story.\n",
            encoding="utf-8")

    def plant_tree(self, work, module="pack"):
        tree = goaltree.new_tree(module, "Pack tree", "Aim text here.", ["umwayi/pack/"], NOW)
        tree = goaltree.add_child(tree, "1", "First", "Aim one.", ["umwayi/pack/"],
                                  checks=["Check one can be answered pass or fail."])
        tree = goaltree.add_child(tree, "1", "Second", "Aim two.", ["umwayi/pack/"])
        goaltree.write(work, tree)
        return tree


class ProjectRootTests(Base):
    def test_root_is_derived_and_created(self):
        root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        base = Path(os.path.realpath(root))
        self.assertEqual(work, base / "accounts" / user_a["id"] / "projects" / pid / "work")
        self.assertTrue(work.is_dir())
        again = projects.project_root(store, user_a, pid)
        self.assertEqual(again, work)

    def test_other_users_pid_is_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        pid, _work = self.make_project(store, user_a)
        self.refused(projects.project_root, store, user_b, pid)

    def test_bad_pids_and_path_tricks_refuse(self):
        _root, store, _admin, user_a, _b = self.make_users()
        _pid, _work = self.make_project(store, user_a)
        for bad in ("../x", "a/b", "", None, 7, "G-0001", "no-such-pid-0000"):
            self.refused(projects.project_root, store, user_a, bad)

    def test_admin_read_is_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        pid, _work = self.make_project(store, user_a)
        projects.project_root(store, admin, pid)
        lines = accounts.audit_for(store, user_a)
        self.assertTrue(lines)
        for entry in lines:
            self.assertEqual(entry["user"], user_a["id"])
            self.assertEqual(entry["who"], admin["id"])
            self.assertEqual(entry["what"], "get_project")

    def test_link_at_work_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Orchard", NOW)
        target = store.project_dir(user_a["id"], record["id"])
        target.mkdir(parents=True, exist_ok=True)
        os.symlink(str(target), str(target / "work"))
        self.refused(projects.project_root, store, user_a, record["id"])


class BoardTests(Base):
    def plant_mixed(self, store, user_a):
        pid, work = self.make_project(store, user_a)
        self.plant_goal(work, "G-0001", "Plan the queue task Q-0001: grow an orchard.",
                        states=("queued", "running"), spent=7)
        self.plant_goal(work, "G-0002", "Plan the queue task Q-0002: press the fruit.",
                        states=("in review", "merged"))
        self.plant_queue(work, [
            (1, "task", "Orchard work", "open", "Grow it. [node 1.1]", "", ""),
            (2, "task", "Press plan", "open", "Press it. [node 1.2]", "", ""),
            (10, "task", "Extra row", "open", "Do extra.", "", ""),
            (11, "task", "More rows", "open", "Do more.", "", ""),
        ])
        return pid, work

    def test_steps_come_from_goalpacket_in_order(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work = self.plant_mixed(store, user_a)
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["steps"], list(gp.STATES))
        self.assertEqual(found["steps"][0], "queued")

    def test_counts_per_step_on_a_mix(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work = self.plant_mixed(store, user_a)
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["project"], "Orchard")
        self.assertEqual(found["counts"]["queued"], 3)
        self.assertEqual(found["counts"]["running"], 1)
        self.assertEqual(found["counts"]["in review"], 1)
        self.assertEqual(found["counts"]["merged"], 1)
        self.assertEqual(found["counts"]["needs owner"], 0)
        self.assertEqual(found["counts"]["unreadable"], 0)
        by_task = {(entry["goal"], entry["task"]): entry for entry in found["tasks"]}
        self.assertEqual(by_task[("G-0001", "T-01")]["step"], 0)
        self.assertEqual(by_task[("G-0002", "T-01")]["step"], 2)
        self.assertEqual(by_task[("G-0002", "T-02")]["step"], 4)
        self.assertEqual(by_task[("G-0001", "T-01")]["spent_uu"], 7)
        self.assertEqual(by_task[("G-0001", "T-01")]["title"], "Orchard work")
        queued_rows = [entry for entry in found["tasks"] if entry["goal"] is None]
        self.assertEqual([entry["task"] for entry in queued_rows], ["Q-0011", "Q-0010"])
        self.assertTrue(all(entry["step"] == 0 for entry in queued_rows))

    def test_story_video_and_pr_flags(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        self.plant_part(work, "G-0001", "T-02", pr="12")
        clip = work / "videos"
        clip.mkdir(parents=True, exist_ok=True)
        (clip / "pr-12.mp4").write_bytes(b"fake-clip")
        self.plant_part(work, "G-0002", "T-01", pr="none")
        found = boardmod.board(store, user_a, pid)
        by_task = {(entry["goal"], entry["task"]): entry for entry in found["tasks"]}
        self.assertEqual((by_task[("G-0001", "T-02")]["story"], by_task[("G-0001", "T-02")]["pr"],
                          by_task[("G-0001", "T-02")]["video"]), (True, 12, True))
        self.assertEqual((by_task[("G-0002", "T-01")]["story"], by_task[("G-0002", "T-01")]["pr"],
                          by_task[("G-0002", "T-01")]["video"]), (True, None, False))
        self.assertEqual((by_task[("G-0001", "T-01")]["story"], by_task[("G-0001", "T-01")]["pr"],
                          by_task[("G-0001", "T-01")]["video"]), (False, None, False))

    def test_corrupt_task_is_skipped_and_counted(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        (work / ".umwayi" / "goals" / "G-0001" / "T-09.json").write_text("not json", encoding="utf-8")
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["counts"]["unreadable"], 1)
        self.assertNotIn(("G-0001", "T-09"), {(e["goal"], e["task"]) for e in found["tasks"]})

    def test_corrupt_goal_counts_one_and_keeps_its_tasks(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        (work / ".umwayi" / "goals" / "G-0002" / "goal.json").write_text("broken", encoding="utf-8")
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["counts"]["unreadable"], 1)
        kept = {(e["goal"], e["task"]) for e in found["tasks"]}
        self.assertIn(("G-0002", "T-01"), kept)
        self.assertIn(("G-0002", "T-02"), kept)

    def test_link_instead_of_task_is_skipped_and_counted(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        link = work / ".umwayi" / "goals" / "G-0001" / "T-03.json"
        os.symlink(str(work / ".umwayi" / "goals" / "G-0001" / "T-01.json"), str(link))
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["counts"]["unreadable"], 1)

    def test_link_instead_of_story_is_skipped_and_counted(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        self.plant_part(work, "G-0001", "T-01", pr="none")
        part = work / "docs-parts" / "status-log" / "G-0001-T-01.md"
        raw = part.read_bytes()
        part.unlink()
        os.symlink("/nonexistent-target", str(part))
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(found["counts"]["unreadable"], 1)
        self.assertNotIn(("G-0001", "T-01"), {(e["goal"], e["task"]) for e in found["tasks"]})
        part.unlink()
        part.write_bytes(raw)

    def test_five_hundred_task_cap_newest_first(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        self.plant_queue(work, [(n, "task", f"Row {n}", "open", "Do it.", "", "")
                                for n in range(1, 601)])
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(len(found["tasks"]), 500)
        self.assertEqual(found["tasks"][0]["task"], "Q-0600")
        self.assertEqual(found["tasks"][-1]["task"], "Q-0101")
        self.assertEqual(found["counts"]["queued"], 500)
        self.assertEqual(found["counts"]["unreadable"], 0)

    def test_missing_queue_is_no_rows(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        self.plant_goal(work, "G-0001", "Grow an orchard in small safe steps.", states=("queued",))
        found = boardmod.board(store, user_a, pid)
        self.assertEqual(len(found["tasks"]), 1)
        self.assertEqual(found["tasks"][0]["title"], "Do the numbered piece of work number 1 now.")
        self.assertEqual(found["counts"]["unreadable"], 0)

    def test_builders_write_nothing(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mixed(store, user_a)
        self.plant_tree(work)
        before = {}
        for path in sorted(work.rglob("*")):
            if path.is_file() and not path.is_symlink():
                before[str(path.relative_to(work))] = path.read_bytes()
        boardmod.board(store, user_a, pid)
        boardmod.mindmap(store, user_a, pid)
        after = {}
        for path in sorted(work.rglob("*")):
            if path.is_file() and not path.is_symlink():
                after[str(path.relative_to(work))] = path.read_bytes()
        self.assertEqual(before, after)


class MindmapTests(Base):
    def plant_mapped(self, store, user_a):
        pid, work = self.make_project(store, user_a)
        projects.set_modules(store, user_a, pid, [
            {"id": "pack", "name": "Pack", "main_goal": "Pack goal", "state": "building"},
            {"id": "press", "name": "Press", "main_goal": "Press goal", "state": "draft"},
        ], NOW)
        self.plant_goal(work, "G-0001", "Plan the queue task Q-0001: grow an orchard.",
                        states=("running",))
        self.plant_queue(work, [
            (1, "task", "Orchard work", "open", "Grow it. [node 1.1]", "", ""),
            (9, "task", "Extra row", "open", "Do extra. [node 1.2]", "", ""),
        ])
        return pid, work

    def test_nodes_checks_and_attached_tasks(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mapped(store, user_a)
        self.plant_tree(work)
        found = boardmod.mindmap(store, user_a, pid)
        self.assertEqual(found["project"], "Orchard")
        self.assertEqual([m["id"] for m in found["modules"]], ["pack", "press"])
        pack = found["modules"][0]
        self.assertEqual(pack["main_goal_first_line"], "Pack goal")
        self.assertEqual(len(pack["nodes"]), 1)
        root = pack["nodes"][0]
        self.assertEqual(root["id"], "1")
        self.assertEqual(len(root["children"]), 2)
        leaves = {node["id"]: node for node in root["children"]}
        self.assertEqual(leaves["1.1"]["checks"], 1)
        self.assertEqual(leaves["1.1"]["tasks"],
                         [{"goal": "G-0001", "task": "T-01",
                           "title": "Orchard work", "state": "running"}])
        self.assertEqual(leaves["1.2"]["rows"],
                         [{"row": "Q-0009", "title": "Extra row", "status": "open"}])
        self.assertEqual(found["modules"][1]["nodes"], [])

    def test_no_tree_gives_modules_only(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, _work = self.plant_mapped(store, user_a)
        found = boardmod.mindmap(store, user_a, pid)
        self.assertEqual(found["project"], "Orchard")
        self.assertTrue(all(module["nodes"] == [] for module in found["modules"]))

    def test_tree_for_another_module_attaches_nothing(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mapped(store, user_a)
        self.plant_tree(work, module="other")
        found = boardmod.mindmap(store, user_a, pid)
        self.assertTrue(all(module["nodes"] == [] for module in found["modules"]))

    def test_corrupt_tree_fails_closed(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.plant_mapped(store, user_a)
        tree_path = work / ".umwayi" / "goal-tree.json"
        tree_path.parent.mkdir(parents=True, exist_ok=True)
        tree_path.write_text("broken", encoding="utf-8")
        self.refused(boardmod.mindmap, store, user_a, pid)


class IsolationTests(Base):
    def test_other_user_is_refused_both_ways(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        pid, work = self.make_project(store, user_a)
        self.plant_goal(work, "G-0001", "Grow an orchard in small safe steps.", states=("queued",))
        self.refused(boardmod.board, store, user_b, pid)
        self.refused(boardmod.mindmap, store, user_b, pid)

    def test_admin_read_is_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        self.plant_goal(work, "G-0001", "Grow an orchard in small safe steps.", states=("queued",))
        boardmod.board(store, admin, pid)
        boardmod.mindmap(store, admin, pid)
        lines = accounts.audit_for(store, user_a)
        self.assertTrue(lines)
        for entry in lines:
            self.assertEqual(entry["user"], user_a["id"])
            self.assertEqual(entry["who"], admin["id"])
            self.assertEqual(entry["what"], "get_project")

    def test_symlink_out_of_work_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        pid, work = self.make_project(store, user_a)
        self.plant_goal(work, "G-0001", "Grow an orchard in small safe steps.", states=("queued",))
        outside = Path(tempfile.mkdtemp(prefix="umwayi-outside-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(outside, ignore_errors=True))
        goals = work / ".umwayi" / "goals"
        raw = goals / "G-0001" / "goal.json"
        text = raw.read_bytes()
        for path in sorted(goals.rglob("*"), reverse=True):
            if path.is_symlink() or path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        goals.rmdir()
        os.symlink(str(outside), str(goals))
        try:
            self.refused(boardmod.board, store, user_a, pid)
        finally:
            os.unlink(str(goals))
            goals.mkdir(parents=True, exist_ok=True)
            (goals / "G-0001").mkdir(parents=True, exist_ok=True)
            raw.write_bytes(text)


class BoundaryTests(Base):
    def test_the_module_imports_no_network_no_clock(self):
        tree = ast.parse(Path(boardmod.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "os", "re", "umwayi"})
        text = Path(boardmod.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "datetime",
                     "import time", "from time"):
            self.assertNotIn(word, text, word)

    def test_no_secret_shaped_string_lives_in_the_board_module(self):
        text = Path(boardmod.__file__).read_text(encoding="utf-8")
        for shape in ("GOCSPX-", "-----BEGIN PRIVATE KEY-----",
                      "-----BEGIN RSA PRIVATE KEY-----",
                      "-----BEGIN EC PRIVATE KEY-----",
                      "-----BEGIN OPENSSH PRIVATE KEY-----",
                      "-----BEGIN PUBLIC KEY-----",
                      ".apps.googleusercontent.com"):
            self.assertNotIn(shape, text, shape)


if __name__ == "__main__":
    unittest.main()
