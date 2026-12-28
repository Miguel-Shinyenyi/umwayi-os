"""Muse try 8, part 10: the Modal web app. Planted temp roots, real FileStore.

Fakes stand in for the network and for part 9: `google_keys` returns [], the
verifier is monkeypatched, `panel_reply`/`prove`/`queue_add` are plain
functions, and `ctx.admin` is a fake module object with the four contract
function names. Token shaped values are built from pieces, never written as
literals. `deploy/modal_web.py` is never imported (no modal installed here):
it is read as source and checked by parse and by grep.
"""
import ast
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import accountauth
from umwayi import accountchat
from umwayi import accountreports
from umwayi import accounts
from umwayi import accountroutes as routes
from umwayi import accounttools as tools
from deploy import accountwire as wire

NOW = 1700000000
ADMIN_EMAILS = ["owner@example.test"]
KEY = b"test-session-key-for-part-10"
CLIENT_ID = "test-client-id.example"


class Ctx:
    pass


class FakeAdmin:
    """The part 9 contract shape: four functions, admin only, one fixed line."""

    @staticmethod
    def _me(store, actor):
        record = store.get(actor["id"]) if isinstance(actor, dict) else None
        if record is None:
            raise accounts.AccountsError(accounts.REFUSED)
        return record

    @classmethod
    def all_users(cls, store, session_user, admin_emails, now):
        me = cls._me(store, session_user)
        if me["role"] != "admin":
            raise accounts.AccountsError(accounts.REFUSED)
        return [
            {"id": u["id"], "display_name": u["display_name"], "role": u["role"],
             "created": u["created"], "projects": len(store.get_projects(u["id"]))}
            for u in store.list()
        ]

    @classmethod
    def all_projects(cls, store, session_user, admin_emails, now):
        me = cls._me(store, session_user)
        if me["role"] != "admin":
            raise accounts.AccountsError(accounts.REFUSED)
        return []

    @classmethod
    def all_reports(cls, store, session_user, admin_emails, now, state=None):
        me = cls._me(store, session_user)
        if me["role"] != "admin":
            raise accounts.AccountsError(accounts.REFUSED)
        return []

    @classmethod
    def hand_off(cls, store, session_user, admin_emails, report_ref, queue_add):
        me = cls._me(store, session_user)
        if me["role"] != "admin":
            raise accounts.AccountsError(accounts.REFUSED)
        return {"user": report_ref["user"], "n": report_ref["n"], "state": "queued"}


def make_ctx(testcase, admin_emails=ADMIN_EMAILS, static=None):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-routes-")
    testcase.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    store = accounts.FileStore.open(root)
    admin = accounts.create_user(store, "Owner@example.test", "Owner", admin_emails, NOW)
    user = accounts.create_user(store, "a@example.test", "User A", admin_emails, NOW)
    other = accounts.create_user(store, "b@example.test", "User B", admin_emails, NOW)
    ctx = Ctx()
    ctx.store = store
    ctx.admin_emails = list(admin_emails)
    ctx.session_key = KEY
    ctx.client_id = CLIENT_ID
    ctx.google_keys = lambda: []
    ctx.panel_reply = lambda context: {"text": "panel says hi", "goal": None}
    ctx.prove = lambda tool, secret_ref: {"ok": True, "account": "Grace Hopper"}
    ctx.queue_add = lambda title: "Q-0007"
    ctx.static = dict(static) if static is not None else {"index.html": b"<h1>hi</h1>"}
    ctx.admin = FakeAdmin
    return ctx, store, admin, user, other


def alter_middle(token):
    """Q-1835: a token with one character of the middle of its signature changed. A middle character carries 6 bits of the mac, so the
    decoded bytes always differ (the last character carries only 4)."""
    head, mac = token.rsplit(".", 1)
    at = len(mac) // 2
    return head + "." + mac[:at] + ("B" if mac[at] != "B" else "C") + mac[at + 1:]


def cookie_for(uid, now=NOW):
    return "session=" + accountauth.make_session(uid, KEY, now)


def call(ctx, method, path, uid=None, body=None, headers=None, now=NOW, raw=None):
    heads = dict(headers) if headers else {}
    if method in ("POST", "PUT", "DELETE") and "content-type" not in {k.lower() for k in heads}:
        heads["Content-Type"] = "application/json"  # every page call sends it (G-0306 point 1)
    if uid is not None and "cookie" not in {k.lower() for k in heads}:
        heads["cookie"] = cookie_for(uid, now)
    if raw is not None:
        payload = raw
    elif body is None:
        payload = b""
    else:
        payload = json.dumps(body).encode("utf-8")
    status, out_headers, out_body = routes.dispatch(ctx, method, path, heads, payload, now)
    try:
        parsed = json.loads(out_body.decode("utf-8")) if out_body else None
    except ValueError:
        parsed = None
    return status, out_headers, out_body, parsed


class HappyPathTests(unittest.TestCase):
    def test_signin_then_me_then_signout(self):
        ctx, store, admin, user, other = make_ctx(self)
        identity = {"email": "A@example.test", "name": "User A", "sub": "s1"}
        with mock.patch.object(
            accountauth, "verify_id_token", return_value=identity
        ) as verifier:
            status, heads, body, parsed = call(ctx, "POST", "/api/signin", body={"id_token": "tok"})
        self.assertEqual(status, 200)
        self.assertEqual(verifier.call_args[0][1], [])
        self.assertEqual(verifier.call_args[0][2], CLIENT_ID)
        self.assertEqual(parsed["user"]["display_name"], "User A")
        self.assertEqual(parsed["user"]["role"], "user")
        self.assertNotIn("email", parsed["user"])
        set_cookie = heads.get("Set-Cookie", "")
        for flag in ("session=", "HttpOnly", "SameSite=Strict", "Secure"):
            self.assertIn(flag, set_cookie)
        token = set_cookie.split("session=", 1)[1].split(";", 1)[0]
        self.assertEqual(accountauth.read_session(token, KEY, NOW), user["id"])
        status, heads, body, parsed = call(
            ctx, "POST", "/api/signout", headers={"cookie": "session=" + token}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {})
        self.assertIn("Max-Age=0", heads.get("Set-Cookie", ""))

    def test_each_api_row_serves_its_call(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(ctx, "GET", "/api/me", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed["user"]["id"], user["id"])
        status, _, _, parsed = call(ctx, "GET", "/api/audit", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"entries": []})
        status, _, _, parsed = call(ctx, "POST", "/api/projects", uid=user["id"], body={"name": "Site"})
        self.assertEqual(status, 200)
        pid = parsed["project"]["id"]
        status, _, _, parsed = call(ctx, "GET", "/api/projects", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(len(parsed["projects"]), 1)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}", uid=user["id"])
        self.assertEqual(status, 200)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/outline", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertIn("modules", parsed["outline"])
        modules = [{"id": "site", "name": "Site", "main_goal": "Build the site.",
                      "state": "draft"}]
        status, _, _, parsed = call(
            ctx, "PUT", f"/api/projects/{pid}/modules", uid=user["id"], body={"modules": modules}
        )
        self.assertEqual(status, 200)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/goal", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertIsNone(parsed["goal"])
        status, _, _, parsed = call(
            ctx, "PUT", f"/api/projects/{pid}/goal", uid=user["id"], body={"text": "Line one."}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"version": 1})
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/goal", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed["goal"]["n"], 1)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/goal/history", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(len(parsed["versions"]), 1)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/goal/1", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed["goal"]["text"], "Line one.")
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/chat", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed["messages"], [])
        status, _, _, parsed = call(
            ctx, "POST", f"/api/projects/{pid}/chat", uid=user["id"], body={"text": "Hello panel."}
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(parsed["messages"]), 1)
        self.assertEqual(parsed["messages"][0]["role"], "panel")
        status, _, _, parsed = call(
            ctx, "GET", f"/api/projects/{pid}/chat?after=1", uid=user["id"]
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["last_n"], 2)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/board", uid=user["id"])
        self.assertEqual(status, 200)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/mindmap", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertIn("modules", parsed)
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/stories", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"stories": []})
        status, _, _, parsed = call(
            ctx, "GET", f"/api/projects/{pid}/stories/G-0001/T-01", uid=user["id"]
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"story": None})
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}/bible", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertIn("bible", parsed)
        status, _, _, parsed = call(ctx, "GET", "/api/tools", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"tools": []})
        status, _, _, parsed = call(
            ctx, "POST", "/api/tools", uid=user["id"],
            body={"tool": "github", "label": "work", "secret_ref": "gh-work"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["tool"]["state"], "unverified")
        status, _, _, parsed = call(
            ctx, "POST", "/api/tools/verify", uid=user["id"], body={"tool": "github", "label": "work"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["tool"]["state"], "verified")
        status, _, _, parsed = call(
            ctx, "DELETE", "/api/tools", uid=user["id"], body={"tool": "github", "label": "work"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {})
        status, _, _, parsed = call(ctx, "GET", "/api/reports", uid=user["id"])
        self.assertEqual(status, 200)
        self.assertEqual(parsed, {"reports": []})
        status, _, _, parsed = call(
            ctx, "POST", "/api/reports", uid=user["id"], body={"kind": "gap", "text": "No search yet."}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["report"]["kind"], "gap")
        status, _, _, parsed = call(ctx, "GET", "/api/admin/users", uid=admin["id"])
        self.assertEqual(status, 200)
        self.assertEqual(len(parsed["users"]), 3)
        self.assertNotIn("email", parsed["users"][0])
        status, _, _, parsed = call(ctx, "GET", "/api/admin/projects", uid=admin["id"])
        self.assertEqual(status, 200)
        status, _, _, parsed = call(ctx, "GET", "/api/admin/reports", uid=admin["id"])
        self.assertEqual(status, 200)
        status, _, _, parsed = call(
            ctx, "POST", "/api/admin/reports/1/handoff", uid=admin["id"], body={"uid": user["id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["report"]["state"], "queued")

    def test_static_pages_come_from_ctx(self):
        ctx, store, admin, user, other = make_ctx(
            self, static={"index.html": b"<h1>hi</h1>", "app.js": b"var a = 1;"}
        )
        status, heads, body, parsed = call(ctx, "GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"<h1>hi</h1>")
        self.assertEqual(heads["Content-Type"], "text/html")
        status, heads, body, parsed = call(ctx, "GET", "/static/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(heads["Content-Type"], "text/javascript")
        status, _, _, parsed = call(ctx, "GET", "/nope.html")
        self.assertEqual(status, 404)
        status, _, _, parsed = call(ctx, "GET", "/static/../x")
        self.assertEqual(status, 404)
        status, _, _, _ = call(ctx, "GET", "/app.js")  # only /static/NAME serves a script
        self.assertEqual(status, 404)


class RefusalTests(unittest.TestCase):
    def test_no_cookie_is_401_and_header_only_is_401(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(ctx, "GET", "/api/me")
        self.assertEqual(status, 401)
        self.assertEqual(parsed, {"error": accountauth.AUTH_REFUSED})
        token = cookie_for(user["id"])
        status, _, _, parsed = call(
            ctx, "GET", "/api/me", headers={"authorization": "Bearer " + token}
        )
        self.assertEqual(status, 401)

    def test_expired_and_altered_tokens_are_401(self):
        ctx, store, admin, user, other = make_ctx(self)
        old = accountauth.make_session(user["id"], KEY, NOW - 90000)
        status, _, _, parsed = call(ctx, "GET", "/api/me", headers={"cookie": "session=" + old})
        self.assertEqual(status, 401)
        good = accountauth.make_session(user["id"], KEY, NOW)
        bad = alter_middle(good)
        status, _, _, parsed = call(ctx, "GET", "/api/me", headers={"cookie": "session=" + bad})
        self.assertEqual(status, 401)
        self.assertEqual(parsed, {"error": accountauth.AUTH_REFUSED})

    def test_changing_the_last_two_characters_can_leave_the_signature_unchanged(self):
        # Q-1835: the last character of a 43 character base64 signature carries 4 bits of the 32 byte mac and 2 padding bits, so some
        # swaps of the last two characters decode to the same bytes and the old test read 200 for them (about 3 in 4096 tokens).
        # This id is one such case; `alter_middle` never decodes to the same bytes.
        token = accountauth.make_session("0000000000000019", KEY, NOW)
        self.assertTrue(token.endswith("aY"))
        same = token[:-2] + "aa"
        self.assertNotEqual(same, token)
        self.assertEqual(accountauth.read_session(same, KEY, NOW), "0000000000000019")
        with self.assertRaises(accountauth.AuthRefused):
            accountauth.read_session(alter_middle(token), KEY, NOW)

    def test_signin_with_a_bad_token_is_401(self):
        ctx, store, admin, user, other = make_ctx(self)
        with mock.patch.object(
            accountauth, "verify_id_token",
            side_effect=accountauth.AuthRefused(accountauth.AUTH_REFUSED),
        ):
            status, _, _, parsed = call(ctx, "POST", "/api/signin", body={"id_token": "bad"})
        self.assertEqual(status, 401)

    def test_admin_route_as_non_admin_is_403(self):
        ctx, store, admin, user, other = make_ctx(self)
        for path in ("/api/admin/users", "/api/admin/projects", "/api/admin/reports"):
            status, _, _, parsed = call(ctx, "GET", path, uid=user["id"])
            self.assertEqual(status, 403, path)
            self.assertEqual(parsed, {"error": accounts.REFUSED})

    def test_another_users_project_is_403_not_404(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(
            ctx, "POST", "/api/projects", uid=user["id"], body={"name": "Mine"}
        )
        pid = parsed["project"]["id"]
        status, _, _, parsed = call(ctx, "GET", f"/api/projects/{pid}", uid=other["id"])
        self.assertEqual(status, 403)
        self.assertEqual(parsed, {"error": accounts.REFUSED})

    def test_unknown_is_404_and_wrong_method_is_405(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(ctx, "GET", "/api/nope", uid=user["id"])
        self.assertEqual(status, 404)
        status, _, _, parsed = call(ctx, "DELETE", "/api/projects", uid=user["id"], body={})
        self.assertEqual(status, 405)
        status, _, _, parsed = call(ctx, "POST", "/api/me", uid=user["id"], body={})
        self.assertEqual(status, 405)

    def test_body_past_64kib_is_413(self):
        ctx, store, admin, user, other = make_ctx(self)
        big = b'{"text": "' + b"x" * (64 * 1024) + b'"}'
        status, _, _, parsed = call(
            ctx, "POST", "/api/reports", uid=user["id"], raw=big
        )
        self.assertEqual(status, 413)

    def test_bad_path_and_query_values_are_400(self):
        ctx, store, admin, user, other = make_ctx(self)
        bad = [
            ("GET", "/api/projects/zzz"),
            ("GET", "/api/projects/abc123/goal/xx"),
            ("GET", "/api/projects/abc123/stories/X-1/T-01"),
            ("GET", "/api/projects/abc123/stories/G-0001/T-1"),
            ("GET", "/api/admin/reports/abc/handoff"),
            ("GET", "/api/projects"),
        ]
        for method, path in bad:
            if path == "/api/projects":
                status, _, _, _ = call(ctx, "POST", path, uid=user["id"], raw=b"{bad json")
            else:
                ids = {"abc123": "a" * 16}
                fixed = path.replace("abc123", ids["abc123"])
                if "handoff" in fixed:
                    status, _, _, _ = call(
                        ctx, "POST", fixed, uid=admin["id"], body={"uid": user["id"]}
                    )
                else:
                    status, _, _, _ = call(ctx, method, fixed, uid=user["id"])
            self.assertEqual(status, 400, (method, path))
        status, _, _, _ = call(
            ctx, "GET", "/api/admin/reports?state=bogus", uid=admin["id"]
        )
        self.assertEqual(status, 400)

    def test_secret_text_maps_to_400_with_its_line(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(
            ctx, "POST", "/api/projects", uid=user["id"], body={"name": "Site"}
        )
        pid = parsed["project"]["id"]
        shaped = "ghp_" + "a1b2c3d4e5f6g7h8i9j0"
        status, _, _, parsed = call(
            ctx, "POST", f"/api/projects/{pid}/chat", uid=user["id"], body={"text": shaped}
        )
        self.assertEqual(status, 400)
        self.assertEqual(parsed, {"error": accountchat.SECRET_REFUSED})

    def test_failed_proof_maps_to_400_with_its_line(self):
        ctx, store, admin, user, other = make_ctx(self)
        ctx.prove = lambda tool, secret_ref: {"ok": False, "account": None}
        status, _, _, parsed = call(
            ctx, "POST", "/api/tools", uid=user["id"],
            body={"tool": "github", "label": "work", "secret_ref": "gh-work"},
        )
        self.assertEqual(status, 200)
        status, _, _, parsed = call(
            ctx, "POST", "/api/tools/verify", uid=user["id"], body={"tool": "github", "label": "work"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(parsed, {"error": tools.VERIFY_REFUSED})

    def test_empty_report_maps_to_400_with_its_line(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(
            ctx, "POST", "/api/reports", uid=user["id"], body={"kind": "gap", "text": "\u0002"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(parsed, {"error": accountreports.EMPTY_REFUSED})


class WireTests(unittest.TestCase):
    def test_secret_env_name_prefixes_the_validated_ref(self):
        self.assertEqual(wire.secret_env_name("gh-work.alice"), "UMWAYI_TOOL_GH_WORK_ALICE")
        with self.assertRaises(ValueError):
            wire.secret_env_name("HAS SPACE")

    def test_prove_reads_the_token_from_the_prefixed_env_name(self):
        seen = {}

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"login": "octo"}'

        def fake_open(request, timeout=0):
            seen["url"] = request.full_url
            seen["auth"] = request.get_header("Authorization")
            seen["timeout"] = timeout
            return Reply()

        with mock.patch.dict("os.environ", {"UMWAYI_TOOL_GH_WORK": "tok-from-host"}):
            with mock.patch("urllib.request.urlopen", side_effect=fake_open):
                self.assertEqual(
                    wire.prove("github", "gh-work"), {"ok": True, "account": "octo"}
                )
        self.assertEqual(seen["url"], "https://api.github.com/user")
        self.assertEqual(seen["auth"], "Bearer tok-from-host")
        self.assertEqual(seen["timeout"], 5)

    def test_prove_never_raises_and_never_calls_without_a_token(self):
        calls = []
        with mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("UMWAYI_TOOL_GH_WORK", None)
            with mock.patch("urllib.request.urlopen", side_effect=calls.append):
                self.assertEqual(
                    wire.prove("github", "gh-work"), {"ok": False, "account": None}
                )
                self.assertEqual(
                    wire.prove("other", "some-ref"), {"ok": False, "account": None}
                )
        self.assertEqual(calls, [])

    def test_queue_add_runs_the_fixed_argv_with_a_timeout(self):
        import sys

        seen = {}

        class Done:
            returncode = 0
            stdout = "queued Q-0042\n"

        def fake_run(argv, **kwargs):
            seen["argv"] = argv
            seen["kwargs"] = kwargs
            return Done()

        with mock.patch("subprocess.run", side_effect=fake_run):
            self.assertEqual(wire.queue_add("User report (gap): no search yet."), "Q-0042")
        self.assertEqual(
            seen["argv"],
            [sys.executable, "-m", "umwayi", "queue", "add", "--kind", "task",
             "--if-not-open", "User report (gap): no search yet."],
        )
        self.assertEqual(seen["kwargs"]["timeout"], 20)
        self.assertNotIn("shell", seen["kwargs"])

    def test_queue_add_raises_on_a_bad_command(self):
        class Done:
            returncode = 1
            stdout = ""

        with mock.patch("subprocess.run", return_value=Done()):
            with self.assertRaises(RuntimeError):
                wire.queue_add("User report (gap): x")

    def test_panel_stub_keeps_the_send_shape(self):
        reply = wire.panel_reply({"project": "Site"})
        self.assertEqual(reply, {"text": wire.PANEL_STUB_LINE, "goal": None})


class TableParityTests(unittest.TestCase):
    ROUTES_DOC = Path(__file__).resolve().parent.parent / "docs" / "accounts-routes.md"

    def contract_routes(self):
        rows = []
        in_table = False
        for line in self.ROUTES_DOC.read_text(encoding="utf-8").splitlines():
            if line.startswith("| Method and path |"):
                in_table = True
                continue
            if not in_table or not line.startswith("|"):
                continue
            if line.startswith("| ---"):
                continue
            first = line.split("|")[1].strip()
            for cell in first.split(" and "):
                rows.append(cell.strip())
        out = set()
        for row in rows:
            method, _, path = row.partition(" ")
            out.add((method.strip(), path.strip().split("?")[0]))
        return out

    def test_the_dispatch_table_matches_the_contract(self):
        self.assertEqual(set(routes.ROUTES), self.contract_routes())

    def test_every_contract_path_answers_something(self):
        ctx, store, admin, user, other = make_ctx(self)
        status, _, _, parsed = call(
            ctx, "POST", "/api/projects", uid=user["id"], body={"name": "Site"}
        )
        pid = parsed["project"]["id"]
        probes = [
            ("POST", "/api/signout", user["id"], {}),
            ("GET", "/api/me", user["id"], None),
            ("GET", "/api/audit", user["id"], None),
            ("GET", "/api/projects", user["id"], None),
            ("GET", "/api/projects/%s" % pid, user["id"], None),
            ("GET", "/api/projects/%s/outline" % pid, user["id"], None),
            ("GET", "/api/projects/%s/goal" % pid, user["id"], None),
            ("GET", "/api/projects/%s/goal/history" % pid, user["id"], None),
            ("GET", "/api/projects/%s/goal/1" % pid, user["id"], None),
            ("GET", "/api/projects/%s/chat" % pid, user["id"], None),
            ("GET", "/api/projects/%s/board" % pid, user["id"], None),
            ("GET", "/api/projects/%s/mindmap" % pid, user["id"], None),
            ("GET", "/api/projects/%s/stories" % pid, user["id"], None),
            ("GET", "/api/projects/%s/stories/G-0001/T-01" % pid, user["id"], None),
            ("GET", "/api/projects/%s/bible" % pid, user["id"], None),
            ("GET", "/api/tools", user["id"], None),
            ("GET", "/api/reports", user["id"], None),
        ]
        for method, path, uid, body in probes:
            status, _, _, _ = call(ctx, method, path, uid=uid, body=body)
            self.assertNotIn(status, (404, 405, 500), (method, path))


class GuardTests(unittest.TestCase):
    REPO = Path(__file__).resolve().parent.parent
    FILES = (
        REPO / "umwayi" / "accountroutes.py",
        REPO / "deploy" / "accountwire.py",
        REPO / "deploy" / "modal_web.py",
    )

    def shapes(self):
        return (
            ".apps.googleusercontent.com",
            "GOC" + "SPX-",
            "ghp_" + "a1b2c3d4",
            "github_pat_" + "abc123",
            "sk-" + "abcdefghij1234567890",
            "AKIA" + "IOSFODNN7EXAMPLE",
            "-----" + "BEGIN",
        )

    def test_no_secret_shaped_string_lives_in_the_new_files(self):
        for path in self.FILES:
            text = path.read_text(encoding="utf-8")
            for shape in self.shapes():
                self.assertNotIn(shape, text, (path.name, shape))

    def test_modal_is_imported_by_no_file_under_umwayi(self):
        package = self.REPO / "umwayi"
        hits = []
        for path in sorted(package.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            if re.search(r"^\s*import modal\b", text, re.M):
                hits.append(path.name)
        self.assertEqual(hits, [])
        web = (self.REPO / "deploy" / "modal_web.py").read_text(encoding="utf-8")
        self.assertIn("modal", web)

    def test_the_new_modules_import_no_network_no_subprocess(self):
        tree = ast.parse((self.REPO / "umwayi" / "accountroutes.py").read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertNotIn("subprocess", roots)
        self.assertNotIn("urllib", roots)
        self.assertNotIn("modal", roots)

    def test_modal_web_names_secrets_without_reading_them(self):
        src = (self.REPO / "deploy" / "modal_web.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        self.assertTrue(tree.body)
        for const in ("APP_NAME", "SECRET_NAMES", "CLIENT_ID_ENV", "SESSION_KEY_ENV"):
            self.assertIn(const, src, const)
        self.assertIn("Secret.from_name(", src)
        for word in ("GOCSPX-", "github_pat_", "sk-ant-", "shell=True"):
            self.assertNotIn(word, src, word)


if __name__ == "__main__":
    unittest.main()
