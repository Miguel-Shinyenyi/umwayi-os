"""G-0306: the guide's points on the merged accounts app, and the pages-to-routes bug found by running it.

Each test can fail: it was written against the behaviour the point asks for."""
from __future__ import annotations

import json
import re
import unittest
from unittest import mock
from pathlib import Path
from urllib.parse import urljoin

from tests.test_muse_try_08_routes import NOW, call, make_ctx
from umwayi import accountauth, accounts

REPO = Path(__file__).resolve().parent.parent
UI = REPO / "accounts-ui"


def served_like_modal_web():
    """The static mapping as deploy/modal_web.py loads it: bare file names, only .html .js .css."""
    return {p.name: p.read_bytes() for p in sorted(UI.iterdir()) if p.is_file() and p.suffix in (".html", ".js", ".css")}


class PagesReachTheirFilesTests(unittest.TestCase):
    def test_every_local_reference_of_every_page_is_served_with_200(self):
        ctx, *_ = make_ctx(self, static=served_like_modal_web())
        pages = sorted(UI.glob("*.html"))
        self.assertTrue(pages)
        seen = 0
        for page in pages:
            html = page.read_text(encoding="utf-8")
            for ref in re.findall(r"""(?:src|href)=["']([^"']+)["']""", html):
                if re.match(r"(?i)(https?:|//|#|mailto:|data:)", ref):
                    continue
                path = urljoin("/" + page.name, ref).split("#", 1)[0].split("?", 1)[0]
                status, _, body, _ = call(ctx, "GET", path)
                self.assertEqual(status, 200, "%s refers to %s" % (page.name, ref))
                self.assertTrue(body)
                seen += 1
        self.assertGreater(seen, 12)  # a stylesheet, a script and the nav of every page

    def test_a_script_is_served_only_under_static(self):
        ctx, *_ = make_ctx(self, static=served_like_modal_web())
        self.assertEqual(call(ctx, "GET", "/static/app.js")[0], 200)
        self.assertEqual(call(ctx, "GET", "/static/style.css")[0], 200)
        self.assertEqual(call(ctx, "GET", "/app.js")[0], 404)
        self.assertEqual(call(ctx, "GET", "/static/nope.js")[0], 404)

    def test_no_page_refers_to_a_file_that_does_not_exist(self):
        for page in UI.glob("*.html"):
            self.assertNotIn(".png", page.read_text(encoding="utf-8"), page.name)


class CsrfTests(unittest.TestCase):
    def setUp(self):
        self.ctx, self.store, _a, self.user, _o = make_ctx(self)
        from deploy import accountwire  # noqa: F401  imported so a broken wiring fails here too
        from umwayi import accountprojects
        self.pid = accountprojects.create_project(self.store, self.user, "Orchard", NOW)["id"]
        self.path = "/api/projects/%s/chat" % self.pid
        self.uid = self.user["id"]

    def post(self, **headers):
        return call(self.ctx, "POST", self.path, uid=self.uid, body={"text": "hi"}, headers=headers)[0]

    def test_a_foreign_origin_is_refused_and_the_same_origin_is_not(self):
        self.assertEqual(self.post(Origin="https://evil.example.test", Host="app.example.test"), 403)
        self.assertEqual(self.post(Origin="https://app.example.test", Host="app.example.test"), 200)

    def test_a_scheme_less_or_null_origin_is_refused(self):
        self.assertEqual(self.post(Origin="null", Host="app.example.test"), 403)
        self.assertEqual(self.post(Origin="app.example.test", Host="app.example.test"), 403)

    def test_an_origin_without_a_host_is_refused(self):
        self.assertEqual(self.post(Origin="https://app.example.test"), 403)

    def test_a_cross_site_fetch_metadata_is_refused(self):
        self.assertEqual(self.post(**{"Sec-Fetch-Site": "cross-site"}), 403)
        self.assertEqual(self.post(**{"Sec-Fetch-Site": "same-site"}), 403)
        self.assertEqual(self.post(**{"Sec-Fetch-Site": "same-origin"}), 200)

    def test_a_caller_with_neither_header_is_accepted_as_a_non_browser(self):
        self.assertEqual(self.post(), 200)

    def test_a_form_content_type_is_refused_on_every_state_changing_method(self):
        for method, path, body in (("POST", self.path, {"text": "hi"}), ("PUT", "/api/projects/%s/goal" % self.pid, {"text": "G"}),
                                   ("POST", "/api/signin", {"id_token": "x"}), ("DELETE", "/api/tools", {"tool": "github"})):
            for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
                status = call(self.ctx, method, path, uid=self.uid, body=body, headers={"Content-Type": kind})[0]
                self.assertEqual(status, 415, (method, path, kind))

    def test_json_with_a_charset_is_accepted_and_reads_are_not_checked(self):
        self.assertEqual(self.post(**{"Content-Type": "application/json; charset=utf-8"}), 200)
        self.assertEqual(call(self.ctx, "GET", "/api/projects", uid=self.uid,
                              headers={"Origin": "https://evil.example.test", "Host": "app.example.test"})[0], 200)


class AuditRotationTests(unittest.TestCase):
    def make(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-audit-")
        self.addCleanup(tmp.cleanup)
        store = accounts.FileStore.open(Path(tmp.name))
        admins = ["admin@example.test"]
        admin = accounts.create_user(store, "admin@example.test", "Admin", admins, NOW)
        user = accounts.create_user(store, "a@example.test", "User A", admins, NOW)
        return Path(tmp.name), store, admin, user

    def test_a_full_audit_log_is_rotated_and_the_count_is_kept(self):
        root, store, admin, user = self.make()
        entry = {"who": admin["id"], "what": "get_user", "user": user["id"], "when": NOW}
        for _ in range(accounts.AUDIT_ROTATE_BYTES // 90 + 40):
            store.append_audit(entry)
        folder = root / "accounts"
        self.assertTrue((folder / "audit-000001.jsonl").is_file())
        self.assertEqual(json.loads((folder / "audit-count.json").read_text())["rotations"], 1)
        self.assertLess((folder / "audit.jsonl").stat().st_size, accounts.AUDIT_ROTATE_BYTES)

    def test_a_user_still_reads_their_own_lines_across_a_rotation(self):
        root, store, admin, user = self.make()
        entry = {"who": admin["id"], "what": "get_user", "user": user["id"], "when": NOW}
        total = accounts.AUDIT_ROTATE_BYTES // 90 + 40
        for _ in range(total):
            store.append_audit(entry)
        self.assertEqual(len(accounts.audit_for(store, user)), total)

    def test_a_read_is_never_refused_for_size(self):
        root, store, admin, user = self.make()
        line = json.dumps({"who": admin["id"], "what": "get_user", "user": user["id"], "when": NOW}, sort_keys=True)
        big = (line + "\n") * (accounts.MAX_FILE_BYTES // len(line) + 500)  # an old log, larger than the cap
        (root / "accounts" / "audit.jsonl").write_text(big, encoding="utf-8")
        got = accounts.audit_for(store, user)
        self.assertTrue(got)  # the tail, not a refusal
        store.append_audit({"who": admin["id"], "what": "get_user", "user": user["id"], "when": NOW + 1})
        self.assertTrue((root / "accounts" / "audit-000001.jsonl").is_file())  # the next append rotates it
        self.assertEqual(accounts.audit_for(store, user)[-1]["when"], NOW + 1)

    def test_a_corrupt_line_still_refuses(self):
        root, store, admin, user = self.make()
        (root / "accounts" / "audit.jsonl").write_text("not json\n", encoding="utf-8")
        with self.assertRaises(accounts.AccountsError):
            accounts.audit_for(store, user)


class RateStatusTests(unittest.TestCase):
    def test_the_chat_rate_limit_answers_429_with_one_line(self):
        from umwayi import accountchat, accountprojects
        ctx, store, _a, user, _o = make_ctx(self)
        pid = accountprojects.create_project(store, user, "Orchard", NOW)["id"]
        path = "/api/projects/%s/chat" % pid
        for _ in range(accountchat.RATE_MAX):
            self.assertEqual(call(ctx, "POST", path, uid=user["id"], body={"text": "ping"})[0], 200)
        status, _, _, parsed = call(ctx, "POST", path, uid=user["id"], body={"text": "ping"})
        self.assertEqual((status, parsed), (429, {"error": accounts.RATE_LIMITED}))

    def test_the_report_rate_limit_answers_429(self):
        from umwayi import accountreports
        ctx, store, _a, user, _o = make_ctx(self)
        for n in range(accountreports.RATE_MAX):
            status = call(ctx, "POST", "/api/reports", uid=user["id"], body={"kind": "gap", "text": "gap %d" % n})[0]
            self.assertEqual(status, 200, n)
        status, _, _, parsed = call(ctx, "POST", "/api/reports", uid=user["id"], body={"kind": "gap", "text": "one more"})
        self.assertEqual((status, parsed), (429, {"error": accounts.RATE_LIMITED}))


class SigninLimitTests(unittest.TestCase):
    def attempt(self, ctx, source=None):
        heads = {"x-umwayi-source": source} if source else {}
        with mock.patch.object(accountauth, "verify_id_token", side_effect=accountauth.AuthRefused("bad")):
            return call(ctx, "POST", "/api/signin", body={"id_token": "t"}, headers=heads)[0]

    def test_the_eleventh_attempt_of_one_source_is_429_and_another_source_is_not(self):
        ctx, *_ = make_ctx(self)
        for n in range(accountauth.SIGNIN_MAX):
            self.assertEqual(self.attempt(ctx, "203.0.113.7"), 401, n)
        self.assertEqual(self.attempt(ctx, "203.0.113.7"), 429)
        self.assertEqual(self.attempt(ctx, "203.0.113.8"), 401)

    def test_the_window_slides(self):
        ctx, store, *_ = make_ctx(self)
        for _ in range(accountauth.SIGNIN_MAX):
            accountauth.check_signin_rate(store, "198.51.100.1", NOW)
        with self.assertRaises(accounts.AccountsError):
            accountauth.check_signin_rate(store, "198.51.100.1", NOW + 1)
        accountauth.check_signin_rate(store, "198.51.100.1", NOW + accountauth.SIGNIN_WINDOW_S + 1)

    def test_no_source_header_shares_one_bucket_and_the_record_holds_no_address(self):
        ctx, store, *_ = make_ctx(self)
        for _ in range(accountauth.SIGNIN_MAX):
            self.assertEqual(self.attempt(ctx), 401)
        self.assertEqual(self.attempt(ctx), 429)
        text = store.counter_path("signin-rate").read_text()
        self.assertNotIn("203.0.113", text)
        self.assertNotIn("unknown", text)

    def test_a_corrupt_record_refuses_closed(self):
        ctx, store, *_ = make_ctx(self)
        store.counter_path("signin-rate").write_text("not json", encoding="utf-8")
        self.assertEqual(self.attempt(ctx, "203.0.113.9"), 429)

    def test_the_record_is_capped(self):
        ctx, store, *_ = make_ctx(self)
        for n in range(accountauth.SIGNIN_SOURCES_MAX + 25):
            accountauth.check_signin_rate(store, "src-%d" % n, NOW + n % 5)
        record = json.loads(store.counter_path("signin-rate").read_text())
        self.assertLessEqual(len(record), accountauth.SIGNIN_SOURCES_MAX)


if __name__ == "__main__":
    unittest.main()
