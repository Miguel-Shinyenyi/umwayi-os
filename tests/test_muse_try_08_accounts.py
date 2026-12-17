"""Muse try 8, part 1: the accounts core. Planted temp roots, real FileStore, stdlib only."""
import ast
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from umwayi import accounts

NOW = "2026-12-17"
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-accounts-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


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


class CreateUserTests(Base):
    def test_create_user_stores_the_record_on_disk(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "New@example.test", "New User", ADMIN_EMAILS, NOW)
        self.assertEqual(user["email"], "new@example.test")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["display_name"], "New User")
        self.assertEqual(user["created"], NOW)
        path = root / "accounts" / user["id"] / "user.json"
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["email"], "new@example.test")

    def test_the_user_whose_email_is_in_the_admin_list_is_admin_and_nobody_else(self):
        _root, _store, admin, user_a, user_b = self.make_users()
        self.assertEqual(admin["role"], "admin")
        self.assertEqual(user_a["role"], "user")
        self.assertEqual(user_b["role"], "user")

    def test_admin_matching_ignores_case_of_the_given_email(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "OWNER@EXAMPLE.TEST", "Owner", ADMIN_EMAILS, NOW)
        self.assertEqual((user["email"], user["role"]), ("owner@example.test", "admin"))

    def test_a_second_account_with_the_same_email_is_refused(self):
        _root, store, _admin, _a, _b = self.make_users()
        self.refused(accounts.create_user, store, "a@example.test", "Again", ADMIN_EMAILS, NOW)
        self.refused(accounts.create_user, store, "A@EXAMPLE.TEST", "Again", ADMIN_EMAILS, NOW)

    def test_a_bad_email_is_refused(self):
        _root, store, _admin, _a, _b = self.make_users()
        for bad in ("", "   ", "no-at-sign", "a@b@c.example.test", "a b@example.test",
                    "a@nodot", "@example.test", "a@", "a@example.test" * 30, None, 7, ["a@example.test"]):
            with self.subTest(bad=bad):
                self.refused(accounts.create_user, store, bad, "Name", ADMIN_EMAILS, NOW)

    def test_a_bad_display_name_is_refused(self):
        _root, store, _admin, _a, _b = self.make_users()
        for bad in ("", "   ", "x" * 81, None, 7):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(accounts.create_user, store, "ok@example.test", bad, ADMIN_EMAILS, NOW)

    def test_a_bad_admin_list_is_refused(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        for bad in (None, "owner@example.test", ["Owner@example.test"], [None], "ADMIN"):
            with self.subTest(bad=repr(bad)[:30]):
                self.refused(accounts.create_user, store, "n@example.test", "N", bad, NOW)

    def test_never_an_email_in_a_path(self):
        root, _store, _admin, _a, _b = self.make_users()
        for path in sorted(root.rglob("*")):
            for part in path.relative_to(root).parts:
                self.assertNotIn("@", part, part)
                self.assertNotIn("example", part, part)


class IsolationTests(Base):
    def test_user_a_cannot_read_b_projects_or_user_file(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        self.refused(accounts.get_user, store, user_a, user_b["id"], NOW)
        self.refused(accounts.get_projects_of, store, user_a, user_b["id"], NOW)
        self.refused(accounts.list_users, store, user_a, NOW)
        self.refused(accounts.get_user, store, user_b, user_a["id"], NOW)

    def test_admin_can_read_and_it_is_audited_and_b_sees_the_audit_line(self):
        _root, store, admin, user_a, user_b = self.make_users()
        accounts.add_project(store, user_b, "B project", NOW)
        seen = accounts.get_user(store, admin, user_b["id"], NOW)
        self.assertEqual(seen["email"], "b@example.test")
        projects = accounts.get_projects_of(store, admin, user_b["id"], NOW)
        self.assertEqual([entry["name"] for entry in projects], ["B project"])
        users = accounts.list_users(store, admin, NOW)
        self.assertEqual({entry["email"] for entry in users},
                         {"owner@example.test", "a@example.test", "b@example.test"})
        lines = accounts.audit_for(store, user_b)
        self.assertEqual([(entry["who"], entry["what"], entry["user"], entry["when"]) for entry in lines],
                         [(admin["id"], "get_user", user_b["id"], NOW),
                          (admin["id"], "get_projects", user_b["id"], NOW),
                          (admin["id"], "list_users", user_b["id"], NOW)])
        whats_a = [entry["what"] for entry in accounts.audit_for(store, user_a)]
        self.assertEqual(whats_a, ["list_users"])
        self.assertTrue(all(entry["user"] == user_a["id"] for entry in accounts.audit_for(store, user_a)))

    def test_own_reads_write_no_audit(self):
        _root, store, _admin, user_a, _b = self.make_users()
        accounts.add_project(store, user_a, "A project", NOW)
        self.assertEqual(accounts.get_user(store, user_a, user_a["id"], NOW)["email"], "a@example.test")
        self.assertEqual(len(accounts.list_projects(store, user_a)), 1)
        self.assertEqual(len(accounts.get_projects_of(store, user_a, user_a["id"], NOW)), 1)
        self.assertEqual(accounts.audit_for(store, user_a), [])

    def test_a_forged_actor_with_admin_role_is_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        forged = dict(user_a, role="admin")
        self.refused(accounts.get_user, store, forged, user_b["id"], NOW)
        self.refused(accounts.list_users, store, forged, NOW)
        self.refused(accounts.get_projects_of, store, forged, user_b["id"], NOW)

    def test_an_unknown_or_bad_actor_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(accounts.get_user, store, {"id": "0" * 16}, user_a["id"], NOW)
        self.refused(accounts.list_users, store, {"id": "0" * 16}, NOW)
        self.refused(accounts.list_projects, store, {"id": "0" * 16})
        self.refused(accounts.audit_for, store, {"id": "0" * 16})
        for bad in (None, {}, {"id": ".."}, {"id": None}, "0" * 16):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(accounts.list_projects, store, bad)

    def test_an_admin_read_of_a_missing_user_is_refused(self):
        _root, store, admin, _a, _b = self.make_users()
        self.refused(accounts.get_user, store, admin, "0" * 16, NOW)
        self.refused(accounts.get_projects_of, store, admin, "0" * 16, NOW)


class ProjectLimitTests(Base):
    def test_the_11th_project_is_refused_with_one_fixed_line(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for num in range(10):
            project = accounts.add_project(store, user_a, f"project {num}", NOW)
            self.assertEqual(project["name"], f"project {num}")
        with self.assertRaises(accounts.AccountsError) as caught:
            accounts.add_project(store, user_a, "project 10", NOW)
        self.assertEqual(str(caught.exception), "A user has up to 10 projects for now.")
        self.assertEqual(str(caught.exception), accounts.TOO_MANY_PROJECTS)
        self.assertEqual(len(accounts.list_projects(store, user_a)), 10)

    def test_a_bad_project_name_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for bad in ("", "   ", "x" * 81, None):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(accounts.add_project, store, user_a, bad, NOW)

    def test_two_threads_adding_projects_do_not_exceed_10(self):
        _root, store, _admin, user_a, _b = self.make_users()
        errors = []

        def add_many(num):
            try:
                for num2 in range(6):
                    try:
                        accounts.add_project(store, user_a, f"p-{num}-{num2}", NOW)
                    except accounts.AccountsError:
                        pass
            except Exception as exc:  # noqa: BLE001 - surfaced below, never hidden
                errors.append(exc)

        threads = [threading.Thread(target=add_many, args=(num,)) for num in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        projects = accounts.list_projects(store, user_a)
        self.assertLessEqual(len(projects), 10)
        self.assertEqual(len(projects), 10)
        self.assertEqual(len({entry["id"] for entry in projects}), 10)


class PathTrickTests(Base):
    TRICKS = ["..", "../x", "a/b", "/abs", "", "x" * 15, "x" * 17, "ABCDEF0123456789",
              "abcdef012345678!", "owner@example.test", " . ", None, 7, ["0" * 16]]

    def test_path_tricks_are_refused_everywhere_an_id_is_used(self):
        _root, store, admin, user_a, _b = self.make_users()
        for bad in self.TRICKS:
            with self.subTest(bad=repr(bad)[:30]):
                self.refused(accounts.get_user, store, admin, bad, NOW)
                self.refused(accounts.get_projects_of, store, admin, bad, NOW)
                self.refused(accounts.audit_for, store, {"id": bad})
                self.refused(store.get, bad)
                self.refused(store.get_projects, bad)

    def test_a_path_trick_writes_no_file_outside_its_place(self):
        root, store, admin, _a, _b = self.make_users()
        before = {path.relative_to(root).as_posix() for path in root.rglob("*")}
        for bad in self.TRICKS:
            with self.subTest(bad=repr(bad)[:30]):
                try:
                    accounts.get_user(store, admin, bad, NOW)
                except accounts.AccountsError:
                    pass
        after = {path.relative_to(root).as_posix() for path in root.rglob("*")}
        self.assertEqual(before, after)


class CorruptFileTests(Base):
    def test_a_corrupt_user_file_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        path = store._accounts / user_a["id"] / "user.json"
        path.write_text("{ not json", encoding="utf-8")
        self.refused(accounts.get_user, store, user_a, user_a["id"], NOW)
        self.refused(accounts.list_projects, store, user_a)

    def test_a_user_file_of_the_wrong_shape_is_refused(self):
        _root, store, admin, user_a, _b = self.make_users()
        path = store._accounts / user_a["id"] / "user.json"
        for bad in ({"id": user_a["id"]}, {"id": "1" * 16, "display_name": "A",
                                           "email": "a@example.test", "role": "user", "created": NOW},
                    ["not", "a", "dict"], {"id": user_a["id"], "display_name": "A",
                                           "email": "a@example.test", "role": "owner", "created": NOW}):
            with self.subTest(bad=repr(bad)[:40]):
                path.write_text(json.dumps(bad), encoding="utf-8")
                self.refused(accounts.get_user, store, admin, user_a["id"], NOW)
                self.refused(accounts.list_users, store, admin, NOW)

    def test_a_file_over_64_kib_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        path = store._accounts / user_a["id"] / "user.json"
        path.write_text(json.dumps({"pad": "x" * (accounts.MAX_FILE_BYTES + 1)}), encoding="utf-8")
        self.refused(accounts.get_user, store, user_a, user_a["id"], NOW)
        self.assertGreater(path.stat().st_size, accounts.MAX_FILE_BYTES)

    def test_a_corrupt_projects_file_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        accounts.add_project(store, user_a, "first", NOW)
        path = store._accounts / user_a["id"] / "projects.json"
        path.write_text("[ broken", encoding="utf-8")
        self.refused(accounts.list_projects, store, user_a)
        self.refused(accounts.add_project, store, user_a, "second", NOW)

    def test_a_corrupt_audit_line_is_refused(self):
        _root, store, admin, _a, user_b = self.make_users()
        accounts.get_user(store, admin, user_b["id"], NOW)
        with open(store._accounts / "audit.jsonl", "a", encoding="utf-8") as handle:
            handle.write("{ broken\n")
        self.refused(accounts.audit_for, store, user_b)


class AtomicWriteTests(Base):
    def test_an_exception_mid_write_leaves_the_old_file_in_place(self):
        _root, store, _admin, user_a, _b = self.make_users()
        accounts.add_project(store, user_a, "first", NOW)
        path = store._accounts / user_a["id"] / "projects.json"
        before = path.read_bytes()
        with mock.patch("umwayi.fsutil.atomic_write", side_effect=OSError("disk gone")):
            with self.assertRaises(OSError):
                accounts.add_project(store, user_a, "second", NOW)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(accounts.list_projects(store, user_a)), 1)
        accounts.add_project(store, user_a, "second", NOW)
        self.assertEqual(len(accounts.list_projects(store, user_a)), 2)


class BoundaryTests(Base):
    def test_the_module_imports_no_network_no_clock_no_subprocess(self):
        tree = ast.parse(Path(accounts.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "abc", "contextlib", "json", "os", "re",
                                 "secrets", "threading", "pathlib", "umwayi"})
        for word in ("socket", "urllib", "requests", "subprocess", "datetime", "time"):
            self.assertNotIn(word, Path(accounts.__file__).read_text(encoding="utf-8"), word)


if __name__ == "__main__":
    unittest.main()
