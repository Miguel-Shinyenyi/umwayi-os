"""Muse try 8, part 9: the admin view. Planted temp roots, fakes only.

The admin lists every user, project, and report. A non admin is refused
with the part 1 fixed line. Every admin read appends audit entries the
named user sees. The view writes nothing but audit entries. A corrupt file
fails closed for the whole call. `hand_off` passes through to part 8.
"""
import json
import tempfile
import unittest
from pathlib import Path

from umwayi import accountadmin
from umwayi import accountprojects
from umwayi import accountreports
from umwayi import accounts

NOW = "2026-12-17T00:00:00Z"
TICK = 1700000000
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-admin-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def module(slug, state):
    return {"id": slug, "name": "Module " + slug, "main_goal": "goal", "state": state}


class Base(unittest.TestCase):
    def make_world(self):
        """Three users, four projects, two reports on a fresh temp root."""
        root = root_of(self)
        store = accounts.FileStore.open(root)
        admin = accounts.create_user(
            store, "Owner@example.test", "Owner", ADMIN_EMAILS, NOW
        )
        user_a = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, NOW)
        user_b = accounts.create_user(store, "b@example.test", "User B", ADMIN_EMAILS, NOW)
        proj_a1 = accountprojects.create_project(store, user_a, "Alpha", NOW)
        proj_a2 = accountprojects.create_project(store, user_a, "Beta", NOW)
        proj_b1 = accountprojects.create_project(store, user_b, "Gamma", NOW)
        proj_b2 = accountprojects.create_project(store, user_b, "Delta", NOW)
        accountprojects.set_modules(
            store, user_a, proj_a1["id"], [module("m1", "done")], NOW
        )
        accountprojects.set_modules(
            store,
            user_b,
            proj_b1["id"],
            [module("m1", "done"), module("m2", "draft")],
            NOW,
        )
        accountreports.report(
            store, user_a, "error", "the build broke", None, TICK
        )
        accountreports.report(
            store, user_b, "gap", "a view is missing", None, TICK + 1
        )
        return root, store, admin, user_a, user_b

    def refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def snapshot(self, root):
        """Every file under the root except the audit log, as path to bytes."""
        found = {}
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.name != "audit.jsonl":
                found[str(path.relative_to(root))] = path.read_bytes()
        return found


class ListUsersTests(Base):
    def test_admin_lists_all_users_without_email(self):
        _root, store, admin, user_a, user_b = self.make_world()
        users = accountadmin.all_users(store, admin, ADMIN_EMAILS, NOW)
        self.assertEqual(len(users), 3)
        by_id = {user["id"]: user for user in users}
        self.assertEqual(
            set(users[0].keys()), {"id", "display_name", "role", "created", "projects"}
        )
        self.assertEqual(by_id[admin["id"]]["role"], "admin")
        self.assertEqual(by_id[admin["id"]]["projects"], 0)
        self.assertEqual(by_id[user_a["id"]]["projects"], 2)
        self.assertEqual(by_id[user_b["id"]]["projects"], 2)
        for user in users:
            self.assertNotIn("email", user)

    def test_non_admin_refused_and_nothing_audited(self):
        _root, store, _admin, user_a, _user_b = self.make_world()
        before = store.read_audit()
        self.refused(accountadmin.all_users, store, user_a, ADMIN_EMAILS, NOW)
        self.assertEqual(store.read_audit(), before)

    def test_admin_list_audits_each_user_and_users_see_it(self):
        _root, store, admin, user_a, user_b = self.make_world()
        accountadmin.all_users(store, admin, ADMIN_EMAILS, NOW)
        for user in (admin, user_a, user_b):
            seen = accounts.audit_for(store, user)
            self.assertTrue(
                [entry for entry in seen if entry["what"] == "list_users"],
                "expected a list_users line for " + user["display_name"],
            )
            for entry in seen:
                self.assertEqual(entry["who"], admin["id"])


class ListProjectsTests(Base):
    def test_admin_lists_all_projects(self):
        _root, store, admin, user_a, user_b = self.make_world()
        projects = accountadmin.all_projects(store, admin, ADMIN_EMAILS, NOW)
        self.assertEqual(len(projects), 4)
        for project in projects:
            self.assertEqual(
                set(project.keys()), {"uid", "pid", "name", "state"}
            )
        by_name = {project["name"]: project for project in projects}
        self.assertEqual(by_name["Alpha"]["uid"], user_a["id"])
        self.assertEqual(by_name["Alpha"]["state"], "done")
        self.assertEqual(by_name["Beta"]["state"], "draft")
        self.assertEqual(by_name["Gamma"]["uid"], user_b["id"])
        self.assertEqual(by_name["Gamma"]["state"], "building")
        self.assertEqual(by_name["Delta"]["state"], "draft")

    def test_non_admin_refused_and_nothing_audited(self):
        _root, store, _admin, user_a, _user_b = self.make_world()
        before = store.read_audit()
        self.refused(accountadmin.all_projects, store, user_a, ADMIN_EMAILS, NOW)
        self.assertEqual(store.read_audit(), before)

    def test_admin_project_read_audits_each_user_and_users_see_it(self):
        _root, store, admin, user_a, user_b = self.make_world()
        accountadmin.all_projects(store, admin, ADMIN_EMAILS, NOW)
        for user in (admin, user_a, user_b):
            seen = accounts.audit_for(store, user)
            self.assertTrue(
                [entry for entry in seen if entry["what"] == "get_projects"],
                "expected a get_projects line for " + user["display_name"],
            )

    def test_corrupt_project_file_fails_whole_call(self):
        root, store, admin, user_a, _user_b = self.make_world()
        owned = accounts.get_projects_of(store, user_a, user_a["id"], NOW)
        target = root / "accounts" / user_a["id"] / "projects" / owned[0]["id"]
        (target / "project.json").write_text("{broken", encoding="utf-8")
        self.refused(accountadmin.all_projects, store, admin, ADMIN_EMAILS, NOW)


class ListReportsTests(Base):
    def test_admin_lists_all_reports(self):
        _root, store, admin, _user_a, _user_b = self.make_world()
        found = accountadmin.all_reports(store, admin, ADMIN_EMAILS, NOW)
        self.assertEqual(len(found), 2)
        self.assertTrue(all("user" in record for record in found))

    def test_state_filter_passes_through(self):
        _root, store, admin, _user_a, _user_b = self.make_world()
        self.assertEqual(
            len(accountadmin.all_reports(store, admin, ADMIN_EMAILS, NOW, state="new")),
            2,
        )
        self.assertEqual(
            len(
                accountadmin.all_reports(
                    store, admin, ADMIN_EMAILS, NOW, state="queued"
                )
            ),
            0,
        )

    def test_non_admin_refused_and_nothing_audited(self):
        _root, store, _admin, user_a, _user_b = self.make_world()
        before = store.read_audit()
        self.refused(accountadmin.all_reports, store, user_a, ADMIN_EMAILS, NOW)
        self.assertEqual(store.read_audit(), before)

    def test_admin_report_read_audits_each_named_user(self):
        _root, store, admin, user_a, user_b = self.make_world()
        accountadmin.all_reports(store, admin, ADMIN_EMAILS, NOW)
        for user in (user_a, user_b):
            seen = accounts.audit_for(store, user)
            self.assertTrue(
                [entry for entry in seen if entry["what"] == "reports"],
                "expected a reports line for " + user["display_name"],
            )


class NoEmailTests(Base):
    def test_no_email_field_or_address_anywhere(self):
        _root, store, admin, _user_a, _user_b = self.make_world()
        dumped = json.dumps(
            [
                accountadmin.all_users(store, admin, ADMIN_EMAILS, NOW),
                accountadmin.all_projects(store, admin, ADMIN_EMAILS, NOW),
                accountadmin.all_reports(store, admin, ADMIN_EMAILS, NOW),
            ]
        )
        self.assertNotIn('"email"', dumped)
        self.assertNotIn("@", dumped)


class WritesNothingTests(Base):
    def test_lists_write_nothing_but_audit_entries(self):
        root, store, admin, _user_a, _user_b = self.make_world()
        before = self.snapshot(root)
        accountadmin.all_users(store, admin, ADMIN_EMAILS, NOW)
        accountadmin.all_projects(store, admin, ADMIN_EMAILS, NOW)
        accountadmin.all_reports(store, admin, ADMIN_EMAILS, NOW)
        self.assertEqual(self.snapshot(root), before)


class HandOffTests(Base):
    def test_hand_off_passes_through_to_part_8(self):
        _root, store, admin, user_a, _user_b = self.make_world()
        calls = []
        record = accountadmin.hand_off(
            store,
            admin,
            ADMIN_EMAILS,
            {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0007",
        )
        self.assertEqual(record["state"], "queued")
        self.assertEqual(record["queue_id"], "Q-0007")
        self.assertEqual(record["user"], user_a["id"])
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("User report (error): "))
        seen = accounts.audit_for(store, user_a)
        self.assertTrue(
            [entry for entry in seen if entry["what"] == "reports"],
            "expected a reports line after hand off",
        )

    def test_non_admin_hand_off_refused(self):
        _root, store, _admin, user_a, user_b = self.make_world()
        self.refused(
            accountadmin.hand_off,
            store,
            user_b,
            ADMIN_EMAILS,
            {"user": user_a["id"], "n": 1},
            lambda title: "Q-0001",
        )


if __name__ == "__main__":
    unittest.main()
