"""Muse try 8, part 8: issue reports and the admin handoff. Planted temp roots, fakes only.

Token and key shapes are built from pieces, never written as literals. The
queue writer is always an injected fake: no test touches a real queue file.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from umwayi import accounts
from umwayi import accountreports as reports

NOW = 1700000000
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-reports-")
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

    def refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def secret(self, *pieces):
        return "".join(pieces)

    def reports_path(self, root, uid):
        return root / "accounts" / uid / "reports.json"


class RedactTests(Base):
    def test_token_shapes_become_removed(self):
        shapes = [
            self.secret("GOC", "SPX-", "abc123def456ghi789"),
            self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0"),
            self.secret("sk-", "abcdefghij1234567890"),
            self.secret("AKIA", "IOSFODNN7EXAMPLE"),
        ]
        for shape in shapes:
            with self.subTest(shape="redacted"):
                cleaned = reports.redact("the build failed with " + shape + " here")
                self.assertNotIn(shape, cleaned)
                self.assertIn("[removed]", cleaned)

    def test_email_becomes_removed(self):
        cleaned = reports.redact("mail me at grace@example.test please")
        self.assertNotIn("grace@example.test", cleaned)
        self.assertNotIn("@", cleaned)
        self.assertIn("[removed]", cleaned)

    def test_long_run_becomes_removed(self):
        run = "a" * 24
        cleaned = reports.redact("saw value " + run + " in the log")
        self.assertNotIn(run, cleaned)
        self.assertIn("[removed]", cleaned)

    def test_short_words_survive(self):
        cleaned = reports.redact("the panel button stays grey")
        self.assertEqual(cleaned, "the panel button stays grey")

    def test_paths_become_path(self):
        cleaned = reports.redact("config lives at /Users/grace/x.md end")
        self.assertNotIn("/Users/grace", cleaned)
        self.assertIn("[path]", cleaned)
        cleaned = reports.redact("config lives at /home/grace/x.md end")
        self.assertNotIn("/home/grace", cleaned)
        self.assertIn("[path]", cleaned)

    def test_controls_dropped_and_whitespace_collapsed(self):
        cleaned = reports.redact("line one\x00\x1f\n\t  line   two")
        self.assertEqual(cleaned, "line one line two")

    def test_cut_at_500_chars(self):
        cleaned = reports.redact("word " * 150)
        self.assertEqual(len(cleaned), 500)

    def test_non_string_refused(self):
        self.refused(reports.redact, None)

    def test_empty_after_redaction_refused_on_report(self):
        _root, store, _admin, user_a, _b = self.make_users()
        with self.assertRaises(accounts.AccountsError) as caught:
            reports.report(store, user_a, "error", "   \n\t  ", None, NOW)
        self.assertEqual(str(caught.exception), reports.EMPTY_REFUSED)

    def test_blank_text_refused_with_empty_line(self):
        _root, store, _admin, user_a, _b = self.make_users()
        with self.assertRaises(accounts.AccountsError) as caught:
            reports.report(store, user_a, "gap", " \u0000 ", None, NOW)
        self.assertEqual(str(caught.exception), reports.EMPTY_REFUSED)


class ReportTests(Base):
    def test_report_stores_gapless_record(self):
        _root, store, _admin, user_a, _b = self.make_users()
        first = reports.report(store, user_a, "error", "the board is empty", None, NOW)
        second = reports.report(store, user_a, "idea", "add a dark page", None, NOW + 1)
        self.assertEqual(first["n"], 1)
        self.assertEqual(second["n"], 2)
        self.assertEqual(first["state"], "new")
        self.assertIsNone(first["queue_id"])
        self.assertIsNone(first["project"])
        self.assertEqual(first["when"], NOW)

    def test_report_with_owned_project(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = accounts.add_project(store, user_a, "Atlas", NOW)
        record = reports.report(store, user_a, "gap", "missing map", project["id"], NOW)
        self.assertEqual(record["project"], project["id"])

    def test_report_with_other_users_project_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        project = accounts.add_project(store, user_b, "Atlas", NOW)
        self.refused(reports.report, store, user_a, "gap", "missing map", project["id"], NOW)

    def test_report_with_path_trick_project_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(reports.report, store, user_a, "gap", "missing map", "../x", NOW)

    def test_bad_kind_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(reports.report, store, user_a, "bug", "broken", None, NOW)

    def test_redacted_text_stored(self):
        _root, store, _admin, user_a, _b = self.make_users()
        shape = self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0")
        record = reports.report(
            store, user_a, "error", "token " + shape + " at grace@example.test", None, NOW
        )
        self.assertNotIn(shape, record["text"])
        self.assertNotIn("@", record["text"])

    def test_rate_limit_ten_per_hour(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for index in range(10):
            reports.report(store, user_a, "gap", "gap %d" % index, None, NOW + index)
        with self.assertRaises(accounts.AccountsError) as caught:  # the rate line, answered 429 by the routes
            reports.report(store, user_a, "gap", "one more", None, NOW + 11)
        self.assertEqual(str(caught.exception), accounts.RATE_LIMITED)

    def test_rate_window_slides(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for index in range(10):
            reports.report(store, user_a, "gap", "gap %d" % index, None, NOW + index)
        record = reports.report(store, user_a, "gap", "later", None, NOW + 3700)
        self.assertEqual(record["n"], 11)

    def test_rate_limit_is_per_user(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        for index in range(10):
            reports.report(store, user_a, "gap", "gap %d" % index, None, NOW + index)
        record = reports.report(store, user_b, "gap", "mine", None, NOW + 10)
        self.assertEqual(record["n"], 1)

    def test_two_hundredth_report_then_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for index in range(20):
            for sub in range(10):
                reports.report(store, user_a, "gap", "gap %d %d" % (index, sub), None, NOW + index * 3700 + sub)
        self.assertEqual(len(reports.my_reports(store, user_a)), 200)
        self.refused(reports.report, store, user_a, "gap", "one more", None, NOW + 20 * 3700)

    def test_corrupt_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        path = self.reports_path(root, user_a["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{nope", encoding="utf-8")
        self.refused(reports.report, store, user_a, "gap", "hello", None, NOW)
        self.refused(reports.my_reports, store, user_a)

    def test_oversize_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        path = self.reports_path(root, user_a["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[" + "1," * (300 * 1024) + "]", encoding="utf-8")
        self.refused(reports.my_reports, store, user_a)

    def test_gapped_numbering_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "first", None, NOW)
        path = self.reports_path(root, user_a["id"])
        planted = json.loads(path.read_text(encoding="utf-8"))
        planted.append({**planted[0], "n": 5})
        path.write_text(json.dumps(planted), encoding="utf-8")
        self.refused(reports.my_reports, store, user_a)

    def test_planted_uid_fails_closed(self):
        root, store, _admin, user_a, user_b = self.make_users()
        reports.report(store, user_a, "gap", "first", None, NOW)
        path = self.reports_path(root, user_a["id"])
        planted = json.loads(path.read_text(encoding="utf-8"))
        planted[0]["user"] = user_b["id"]
        path.write_text(json.dumps(planted), encoding="utf-8")
        self.refused(reports.my_reports, store, user_a)


class MyReportsTests(Base):
    def test_own_only_and_no_uid_field(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        reports.report(store, user_a, "error", "mine", None, NOW)
        reports.report(store, user_b, "gap", "theirs", None, NOW)
        mine = reports.my_reports(store, user_a)
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["text"], "mine")
        for record in mine:
            self.assertNotIn("user", record)
            self.assertNotIn("uid", record)
            self.assertNotIn("email", record)

    def test_no_email_or_uid_in_stored_bytes(self):
        root, store, _admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "error", "from grace@example.test", None, NOW)
        raw = self.reports_path(root, user_a["id"]).read_text(encoding="utf-8")
        self.assertNotIn("grace@example.test", raw)
        self.assertNotIn(user_a["id"], raw)


class AdminReportsTests(Base):
    def test_non_admin_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        self.refused(reports.admin_reports, store, user_a, ADMIN_EMAILS)
        self.refused(reports.admin_reports, store, user_b, ADMIN_EMAILS)

    def test_admin_sees_all_with_user_id(self):
        _root, store, admin, user_a, user_b = self.make_users()
        reports.report(store, user_a, "error", "first", None, NOW)
        reports.report(store, user_b, "idea", "second", None, NOW)
        found = reports.admin_reports(store, admin, ADMIN_EMAILS)
        self.assertEqual(len(found), 2)
        by_user = {entry["user"] for entry in found}
        self.assertEqual(by_user, {user_a["id"], user_b["id"]})

    def test_admin_list_filtered_by_state(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "error", "first", None, NOW)
        reports.report(store, user_a, "gap", "second", None, NOW + 1)
        calls = []
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0007",
        )
        queued = reports.admin_reports(store, admin, ADMIN_EMAILS, state="queued")
        new = reports.admin_reports(store, admin, ADMIN_EMAILS, state="new")
        self.assertEqual([entry["n"] for entry in queued], [1])
        self.assertEqual([entry["n"] for entry in new], [2])

    def test_bad_state_refused(self):
        _root, store, admin, _a, _b = self.make_users()
        self.refused(reports.admin_reports, store, admin, ADMIN_EMAILS, state="open")

    def test_admin_read_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        reports.admin_reports(store, admin, ADMIN_EMAILS)
        lines = accounts.audit_for(store, user_a)
        self.assertTrue(any(entry["what"] == "reports" for entry in lines))

    def test_empty_list_audits_nothing(self):
        _root, store, admin, user_a, _b = self.make_users()
        self.assertEqual(reports.admin_reports(store, admin, ADMIN_EMAILS), [])
        self.assertEqual(accounts.audit_for(store, user_a), [])


class HandOffTests(Base):
    def test_hand_off_queues_once(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "the map is missing", None, NOW)
        calls = []
        done = reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0001",
        )
        self.assertEqual(done["state"], "queued")
        self.assertEqual(done["queue_id"], "Q-0001")
        self.assertEqual(done["user"], user_a["id"])
        self.assertEqual(calls, ["User report (gap): the map is missing"])

    def test_hand_off_twice_never_queues_twice(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "the map is missing", None, NOW)
        calls = []
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0001",
        )
        self.refused(
            reports.hand_off, store, admin, ADMIN_EMAILS,
            {"user": user_a["id"], "n": 1}, lambda title: calls.append(title) or "Q-0002",
        )
        self.assertEqual(calls, ["User report (gap): the map is missing"])

    def test_hand_off_by_non_admin_refused(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        calls = []
        self.refused(
            reports.hand_off, store, user_b, ADMIN_EMAILS,
            {"user": user_a["id"], "n": 1}, lambda title: calls.append(title) or "Q-0001",
        )
        self.assertEqual(calls, [])

    def test_raise_leaves_report_new(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "error", "broken", None, NOW)

        def boom(title):
            raise RuntimeError("queue is down")

        with self.assertRaises(accounts.AccountsError) as caught:
            reports.hand_off(store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1}, boom)
        self.assertEqual(str(caught.exception), reports.HANDOFF_FAILED)
        self.assertEqual(reports.my_reports(store, user_a)[0]["state"], "new")

    def test_bad_return_leaves_report_new(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "error", "broken", None, NOW)
        for bad in (None, "nope", "Q-1", 42, "Q-0001\n"):
            with self.subTest(bad=bad):
                with self.assertRaises(accounts.AccountsError) as caught:
                    reports.hand_off(
                        store, admin, ADMIN_EMAILS,
                        {"user": user_a["id"], "n": 1}, lambda title, bad=bad: bad,
                    )
                self.assertEqual(str(caught.exception), reports.HANDOFF_FAILED)
        self.assertEqual(reports.my_reports(store, user_a)[0]["state"], "new")
        self.assertIsNone(reports.my_reports(store, user_a)[0]["queue_id"])

    def test_title_cut_to_200_and_no_pipe(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "error", "x|y " * 120, None, NOW)
        calls = []
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0002",
        )
        title = calls[0]
        self.assertLessEqual(len(title), 200)
        self.assertNotIn("|", title)
        self.assertNotIn("\n", title)
        self.assertTrue(title.startswith("User report (error): "))

    def test_title_uses_redacted_text_only(self):
        _root, store, admin, user_a, _b = self.make_users()
        shape = self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0")
        reports.report(store, user_a, "error", "leak " + shape, None, NOW)
        calls = []
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: calls.append(title) or "Q-0003",
        )
        self.assertNotIn(shape, calls[0])
        self.assertIn("[removed]", calls[0])

    def test_hand_off_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: "Q-0004",
        )
        lines = accounts.audit_for(store, user_a)
        self.assertTrue(any(entry["what"] == "reports" for entry in lines))

    def test_bad_ref_and_non_callable_refused(self):
        _root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        self.refused(
            reports.hand_off, store, admin, ADMIN_EMAILS,
            {"user": user_a["id"], "n": 9}, lambda title: "Q-0005",
        )
        self.refused(
            reports.hand_off, store, admin, ADMIN_EMAILS,
            {"user": "../x", "n": 1}, lambda title: "Q-0005",
        )
        self.refused(
            reports.hand_off, store, admin, ADMIN_EMAILS,
            {"user": user_a["id"], "n": 1}, "not-a-function",
        )


class GuardTests(Base):
    def test_no_account_module_writes_a_queue_file(self):
        """Only the injected `queue_add` may write queue rows.

        Docstrings may name the wiring, so they are stripped first. Any other
        mention of a queue file or a direct queue add call fails.
        """
        roots = [Path("umwayi")]
        found = sorted(roots[0].glob("account*.py"))
        self.assertTrue(found)
        hits = []
        for path in found:
            text = path.read_text(encoding="utf-8")
            code = re.sub(r'"""[\s\S]*?"""', "", text)
            code = re.sub(r"'''[\s\S]*?'''", "", code)
            for shape in (r"queue\.md", r"taskqueue\.add", r"queue add"):
                if re.search(shape, code):
                    hits.append("%s: %s" % (path.name, shape))
        self.assertEqual(hits, [])

    def test_only_reads_of_the_queue_exist(self):
        """Board and story read queue rows; nothing in the set adds to them."""
        found = sorted(Path("umwayi").glob("account*.py"))
        uses = []
        for path in found:
            text = path.read_text(encoding="utf-8")
            code = re.sub(r'"""[\s\S]*?"""', "", text)
            code = re.sub(r"'''[\s\S]*?'''", "", code)
            for match in re.finditer(r"taskqueue\.([A-Za-z_]+)", code):
                uses.append("%s: taskqueue.%s" % (path.name, match.group(1)))
        for use in uses:
            self.assertTrue(
                use.endswith(".list_rows") or use.endswith(".QUEUE_NAME"),
                "queue use outside reads: %s" % use,
            )

    def test_hand_off_writes_no_queue_file(self):
        root, store, admin, user_a, _b = self.make_users()
        reports.report(store, user_a, "gap", "hello", None, NOW)
        reports.hand_off(
            store, admin, ADMIN_EMAILS, {"user": user_a["id"], "n": 1},
            lambda title: "Q-0006",
        )
        self.assertEqual(list(root.rglob("queue.md")), [])


if __name__ == "__main__":
    unittest.main()
