"""Muse try 8, part 3: projects and modules. Planted temp roots, real FileStore, stdlib only."""
import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path

from umwayi import accounts
from umwayi import accountprojects as projects

NOW = "2026-12-17"
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-projects-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def module(slug="pack", name="Pack", goal="Pack goal", state="draft"):
    return {"id": slug, "name": name, "main_goal": goal, "state": state}


class Base(unittest.TestCase):
    def make_users(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        admin = accounts.create_user(store, "Owner@example.test", "Owner", ADMIN_EMAILS, NOW)
        user_a = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, NOW)
        user_b = accounts.create_user(store, "b@example.test", "User B", ADMIN_EMAILS, NOW)
        return root, store, admin, user_a, user_b

    def refused(self, func, *args):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def project_files(self, root, uid, pid):
        folder = root / "accounts" / uid / "projects" / pid
        return folder / "project.json", folder / "goal-versions.jsonl"


class CreateTests(Base):
    def test_create_writes_the_record_and_the_project_file(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Orchard", NOW)
        self.assertEqual(record["owner"], user_a["id"])
        self.assertEqual(record["name"], "Orchard")
        self.assertEqual(record["created"], NOW)
        self.assertEqual(record["state"], "draft")
        self.assertEqual(record["modules"], [])
        self.assertEqual(record["goal_version"], 0)
        self.assertIsNone(record["goal"])
        path, versions = self.project_files(root, user_a["id"], record["id"])
        self.assertTrue(path.is_file())
        self.assertFalse(versions.exists())
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored, {
            "id": record["id"],
            "owner": user_a["id"],
            "name": "Orchard",
            "created": NOW,
            "modules": [],
        })

    def test_create_joins_the_part_1_list_with_the_same_name(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "  spaced   out  ", NOW)
        self.assertEqual(record["name"], "spaced out")
        listed = accounts.list_projects(store, user_a)
        self.assertEqual([(entry["id"], entry["name"]) for entry in listed],
                         [(record["id"], "spaced out")])

    def test_a_bad_name_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for bad in ("", "   ", "x" * 81, "has\nnewline", "has\ttab",
                    "has\x00null", "has\x7fdel", None, 7):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(projects.create_project, store, user_a, bad, NOW)
        self.assertEqual(projects.create_project(store, user_a, "y" * 80, NOW)["name"], "y" * 80)

    def test_the_11th_project_is_refused_with_the_part_1_line(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for num in range(10):
            projects.create_project(store, user_a, f"Project {num}", NOW)
        with self.assertRaises(accounts.AccountsError) as caught:
            projects.create_project(store, user_a, "One too many", NOW)
        self.assertEqual(str(caught.exception), accounts.TOO_MANY_PROJECTS)
        self.assertEqual(len(projects.list_projects(store, user_a, NOW)), 10)

    def test_a_forged_actor_is_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        record = projects.create_project(store, user_b, "Bee", NOW)
        forged = dict(user_a, role="admin")
        self.refused(projects.get_project, store, forged, record["id"], NOW)
        self.refused(projects.get_project, store, {"id": "0" * 16}, record["id"], NOW)
        self.refused(projects.get_project, store, None, record["id"], NOW)


class IsolationTests(Base):
    def test_one_user_never_reads_or_writes_another_users_project(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        proj_a = projects.create_project(store, user_a, "Apricot", NOW)
        proj_b = projects.create_project(store, user_b, "Berry", NOW)
        projects.save_goal(store, user_b, proj_b["id"], "Grow berries.", NOW)
        for reader, pid in ((user_a, proj_b["id"]), (user_b, proj_a["id"])):
            with self.subTest(reader=reader["email"]):
                self.refused(projects.get_project, store, reader, pid, NOW)
                self.refused(projects.current_goal, store, reader, pid, NOW)
                self.refused(projects.goal_history, store, reader, pid, NOW)
                self.refused(projects.goal_at, store, reader, pid, 1, NOW)
                self.refused(projects.project_outline, store, reader, pid, NOW)
                self.refused(projects.save_goal, store, reader, pid, "Take over.", NOW)
                self.refused(projects.set_modules, store, reader, pid, [module()], NOW)

    def test_list_shows_only_the_session_users_own_projects(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        projects.create_project(store, user_a, "Apricot", NOW)
        projects.create_project(store, user_b, "Berry", NOW)
        projects.create_project(store, user_b, "Bilberry", NOW)
        self.assertEqual([entry["name"] for entry in projects.list_projects(store, user_a, NOW)],
                         ["Apricot"])
        self.assertEqual([entry["name"] for entry in projects.list_projects(store, user_b, NOW)],
                         ["Berry", "Bilberry"])

    def test_an_unknown_pid_is_refused_for_owner_and_admin(self):
        _root, store, admin, user_a, _b = self.make_users()
        projects.create_project(store, user_a, "Apricot", NOW)
        for actor in (user_a, admin):
            self.refused(projects.get_project, store, actor, "0" * 16, NOW)
            self.refused(projects.save_goal, store, actor, "0" * 16, "Nope.", NOW)

    def test_an_admin_write_to_another_users_project_is_refused(self):
        _root, store, admin, _a, user_b = self.make_users()
        record = projects.create_project(store, user_b, "Berry", NOW)
        self.refused(projects.save_goal, store, admin, record["id"], "Admin edit.", NOW)
        self.refused(projects.set_modules, store, admin, record["id"], [module()], NOW)
        self.assertIsNone(projects.current_goal(store, user_b, record["id"], NOW))


class AdminTests(Base):
    def test_admin_reads_are_audited_and_shown_to_the_user(self):
        _root, store, admin, _a, user_b = self.make_users()
        record = projects.create_project(store, user_b, "Berry", NOW)
        projects.save_goal(store, user_b, record["id"], "Grow berries.", NOW)
        seen = projects.get_project(store, admin, record["id"], NOW)
        self.assertEqual((seen["name"], seen["owner"]), ("Berry", user_b["id"]))
        self.assertEqual(projects.current_goal(store, admin, record["id"], NOW)["text"],
                         "Grow berries.")
        lines = accounts.audit_for(store, user_b)
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(entry["who"] == admin["id"] for entry in lines))
        self.assertTrue(all(entry["what"] == "get_project" for entry in lines))
        self.assertTrue(all(entry["user"] == user_b["id"] for entry in lines))

    def test_admin_lists_all_and_each_project_is_audited(self):
        _root, store, admin, user_a, user_b = self.make_users()
        projects.create_project(store, user_a, "Apricot", NOW)
        projects.create_project(store, user_b, "Berry", NOW)
        projects.create_project(store, user_b, "Bilberry", NOW)
        every = projects.list_projects(store, admin, NOW)
        self.assertEqual({entry["name"] for entry in every},
                         {"Apricot", "Berry", "Bilberry"})
        owners = {entry["name"]: entry["owner"] for entry in every}
        self.assertEqual(owners["Apricot"], user_a["id"])
        self.assertEqual(owners["Berry"], user_b["id"])
        lines_b = accounts.audit_for(store, user_b)
        self.assertEqual(len(lines_b), 2)
        self.assertTrue(all(entry["what"] == "get_project" for entry in lines_b))
        lines_a = accounts.audit_for(store, user_a)
        self.assertEqual(len(lines_a), 1)

    def test_own_reads_log_nothing(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        projects.save_goal(store, user_a, record["id"], "Grow apricots.", NOW)
        projects.get_project(store, user_a, record["id"], NOW)
        projects.list_projects(store, user_a, NOW)
        projects.current_goal(store, user_a, record["id"], NOW)
        self.assertEqual(accounts.audit_for(store, user_a), [])


class GoalTests(Base):
    def test_save_appends_a_version_only_when_the_text_differs(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        self.assertEqual(projects.save_goal(store, user_a, pid, "Grow more.", NOW), 1)
        self.assertEqual(projects.save_goal(store, user_a, pid, "Grow more.", NOW), 1)
        self.assertEqual(projects.save_goal(store, user_a, pid, "Grow more fruit.", NOW), 2)
        _path, versions_path = self.project_files(root, user_a["id"], pid)
        lines = versions_path.read_text(encoding="utf-8").strip().split("\n")
        self.assertEqual(len(lines), 2)
        first = json.loads(lines[0])
        self.assertEqual(first["n"], 1)
        self.assertEqual(first["sha256"], hashlib.sha256(b"Grow more.").hexdigest())
        self.assertEqual(first["size"], len(b"Grow more."))
        self.assertEqual(first["when"], NOW)
        self.assertEqual(first["by"], user_a["id"])
        self.assertEqual(first["text"], "Grow more.")

    def test_save_refuses_text_over_256_kib_and_accepts_the_boundary(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        self.assertEqual(projects.save_goal(store, user_a, record["id"], "x" * (256 * 1024), NOW), 1)
        self.refused(projects.save_goal, store, user_a, record["id"], "x" * (256 * 1024 + 1), NOW)
        self.refused(projects.save_goal, store, user_a, record["id"], None, NOW)
        self.assertEqual(projects.current_goal(store, user_a, record["id"], NOW)["n"], 1)

    def test_current_goal_is_none_until_the_first_save(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        self.assertIsNone(projects.current_goal(store, user_a, record["id"], NOW))
        projects.save_goal(store, user_a, record["id"], "First.", NOW)
        projects.save_goal(store, user_a, record["id"], "Second.", NOW)
        current = projects.current_goal(store, user_a, record["id"], NOW)
        self.assertEqual((current["n"], current["text"]), (2, "Second."))

    def test_history_counts_growth_without_the_text(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        projects.save_goal(store, user_a, pid, "alpha\nbeta", NOW)
        projects.save_goal(store, user_a, pid, "alpha\nbeta\ngamma", NOW)
        projects.save_goal(store, user_a, pid, "alpha\ngamma", NOW)
        history = projects.goal_history(store, user_a, pid, NOW)
        self.assertEqual([(entry["n"], entry["added_lines"], entry["removed_lines"])
                          for entry in history], [(1, 2, 0), (2, 1, 0), (3, 0, 1)])
        for entry in history:
            self.assertNotIn("text", entry)
            self.assertEqual(set(entry),
                             {"n", "sha256", "size", "when", "by", "added_lines", "removed_lines"})
        self.assertEqual(history[0]["by"], user_a["id"])

    def test_goal_at_reads_any_version_and_refuses_bad_numbers(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        projects.save_goal(store, user_a, pid, "First.", NOW)
        projects.save_goal(store, user_a, pid, "Second.", NOW)
        self.assertEqual(projects.goal_at(store, user_a, pid, 1, NOW)["text"], "First.")
        self.assertEqual(projects.goal_at(store, user_a, pid, 2, NOW)["text"], "Second.")
        for bad in (0, -1, 3, 99, "1", 2.0, True, None):
            with self.subTest(bad=repr(bad)):
                self.refused(projects.goal_at, store, user_a, pid, bad, NOW)


class ModuleTests(Base):
    def test_set_modules_stores_and_returns_them(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        given = [module("soil", "Soil", "Feed the soil.", "building"),
                 module("seeds", "Seeds", "Sow the seeds.", "draft")]
        updated = projects.set_modules(store, user_a, pid, given, NOW)
        self.assertEqual(updated["modules"], given)
        self.assertEqual(updated["state"], "building")
        path, _versions = self.project_files(root, user_a["id"], pid)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["modules"], given)
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["modules"], given)

    def test_project_state_follows_the_modules(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["state"], "draft")
        projects.set_modules(store, user_a, pid, [module("a", state="draft")], NOW)
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["state"], "draft")
        projects.set_modules(store, user_a, pid,
                             [module("a", state="done"), module("b", state="draft")], NOW)
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["state"], "building")
        projects.set_modules(store, user_a, pid,
                             [module("a", state="done"), module("b", state="done")], NOW)
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["state"], "done")
        projects.set_modules(store, user_a, pid, [], NOW)
        self.assertEqual(projects.get_project(store, user_a, pid, NOW)["state"], "draft")

    def test_twelve_modules_pass_and_thirteen_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        twelve = [module(f"m{num}") for num in range(12)]
        self.assertEqual(len(projects.set_modules(store, user_a, record["id"], twelve, NOW)["modules"]), 12)
        self.refused(projects.set_modules, store, user_a, record["id"],
                     [module(f"m{num}") for num in range(13)], NOW)

    def test_duplicate_ids_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        self.refused(projects.set_modules, store, user_a, record["id"],
                     [module("same"), module("same")], NOW)

    def test_bad_slugs_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        for bad in ("", "Abc", "a_b", "a b", "a/b", "..", "x" * 41, "caf\u00e9", None, 7):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(projects.set_modules, store, user_a, record["id"],
                             [module(bad)], NOW)
        for good in ("a", "0-9-", "-edges-ok-", "x" * 40):
            with self.subTest(good=good):
                kept = projects.set_modules(store, user_a, record["id"], [module(good)], NOW)
                self.assertEqual(kept["modules"][0]["id"], good)

    def test_a_bad_module_shape_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        self.refused(projects.set_modules, store, user_a, pid, "not-a-list", NOW)
        self.refused(projects.set_modules, store, user_a, pid, ["not-a-dict"], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [{}], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [module(state="paused")], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [module(name="")], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [module(name="n" * 81)], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [module(name="has\nline")], NOW)
        self.refused(projects.set_modules, store, user_a, pid, [module(goal=None)], NOW)
        self.refused(projects.set_modules, store, user_a, pid,
                     [module(goal="y" * (8 * 1024 + 1))], NOW)
        kept = projects.set_modules(store, user_a, pid, [module(goal="y" * (8 * 1024))], NOW)
        self.assertEqual(len(kept["modules"][0]["main_goal"]), 8 * 1024)


class OutlineTests(Base):
    def test_outline_has_the_tree_shape(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Orchard", NOW)
        pid = record["id"]
        projects.save_goal(store, user_a, pid, "Feed the town.\nSell the rest.", NOW)
        projects.set_modules(store, user_a, pid,
                             [module("soil", "Soil", "Feed the soil.\nCompost.", "building"),
                              module("seeds", "Seeds", "Sow.", "draft")], NOW)
        self.assertEqual(projects.project_outline(store, user_a, pid, NOW), {
            "project": "Orchard",
            "main_goal_first_line": "Feed the town.",
            "modules": [
                {"id": "soil", "name": "Soil", "state": "building",
                 "main_goal_first_line": "Feed the soil."},
                {"id": "seeds", "name": "Seeds", "state": "draft",
                 "main_goal_first_line": "Sow."},
            ],
        })

    def test_outline_of_an_empty_project(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Orchard", NOW)
        self.assertEqual(projects.project_outline(store, user_a, record["id"], NOW), {
            "project": "Orchard",
            "main_goal_first_line": "",
            "modules": [],
        })


class PathTrickTests(Base):
    def test_path_tricks_in_pid_are_refused_everywhere(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        tricks = ("..", "../" + record["id"], record["id"] + "/x", "/abs",
                  "a@example.test", "", "x" * 15, "X" * 16, "z" * 16, None, 7)
        for bad in tricks:
            with self.subTest(bad=repr(bad)[:24]):
                self.refused(projects.get_project, store, user_a, bad, NOW)
                self.refused(projects.current_goal, store, user_a, bad, NOW)
                self.refused(projects.goal_history, store, user_a, bad, NOW)
                self.refused(projects.goal_at, store, user_a, bad, 1, NOW)
                self.refused(projects.project_outline, store, user_a, bad, NOW)
                self.refused(projects.save_goal, store, user_a, bad, "Nope.", NOW)
                self.refused(projects.set_modules, store, user_a, bad, [], NOW)

    def test_never_an_email_in_a_path(self):
        root, store, _admin, user_a, user_b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        projects.save_goal(store, user_a, record["id"], "Grow.", NOW)
        projects.set_modules(store, user_a, record["id"], [module()], NOW)
        projects.create_project(store, user_b, "Berry", NOW)
        for path in sorted(root.rglob("*")):
            for part in path.relative_to(root).parts:
                self.assertNotIn("@", part, part)
                self.assertNotIn("example", part, part)


class CorruptTests(Base):
    def test_a_corrupt_project_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        path, _versions = self.project_files(root, user_a["id"], record["id"])
        for poison in ("{nope", "[1, 2]",
                       json.dumps({"id": record["id"], "owner": user_a["id"],
                                   "name": "Apricot", "created": NOW, "modules": {}}),
                       json.dumps({"id": "1" * 16, "owner": user_a["id"],
                                   "name": "Apricot", "created": NOW, "modules": []}),
                       json.dumps({"id": record["id"], "owner": user_a["id"],
                                   "name": "Apricot", "created": NOW,
                                   "modules": [{"id": "Bad slug"}]})):
            with self.subTest(poison=poison[:24]):
                path.write_text(poison, encoding="utf-8")
                self.refused(projects.get_project, store, user_a, record["id"], NOW)
                self.refused(projects.list_projects, store, user_a, NOW)

    def test_a_corrupt_versions_file_fails_closed(self):
        root, store, _admin, user_a, user_b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        projects.save_goal(store, user_a, record["id"], "First.", NOW)
        _path, versions_path = self.project_files(root, user_a["id"], record["id"])
        good = json.loads(versions_path.read_text(encoding="utf-8").strip())
        wrong_sha = dict(good, text="Tampered.")
        gap = dict(good, n=3)
        wrong_by = dict(good, by=user_b["id"])
        for poison in ("not json\n",
                       versions_path.read_text(encoding="utf-8") + "not json\n",
                       json.dumps(gap) + "\n",
                       json.dumps(wrong_sha) + "\n",
                       json.dumps(wrong_by) + "\n",
                       json.dumps(dict(good, size=999)) + "\n"):
            with self.subTest(poison=poison[:24]):
                versions_path.write_text(poison, encoding="utf-8")
                self.refused(projects.current_goal, store, user_a, record["id"], NOW)
                self.refused(projects.goal_history, store, user_a, record["id"], NOW)
                self.refused(projects.goal_at, store, user_a, record["id"], 1, NOW)

    def test_an_oversize_project_file_is_refused(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        path, _versions = self.project_files(root, user_a["id"], record["id"])
        path.write_text(json.dumps({"pad": "x" * (300 * 1024)}), encoding="utf-8")
        self.refused(projects.get_project, store, user_a, record["id"], NOW)


class ThreadsTests(Base):
    def test_two_threads_saving_goals_lose_no_version(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = projects.create_project(store, user_a, "Apricot", NOW)
        pid = record["id"]
        errors = []

        def save_many(worker):
            try:
                for num in range(5):
                    projects.save_goal(store, user_a, pid, f"goal {worker} {num}", NOW)
            except Exception as exc:  # noqa: BLE001 - the test fails below
                errors.append(exc)

        workers = [threading.Thread(target=save_many, args=(num,)) for num in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(errors, [])
        history = projects.goal_history(store, user_a, pid, NOW)
        self.assertEqual([entry["n"] for entry in history], list(range(1, 41)))


if __name__ == "__main__":
    unittest.main()
