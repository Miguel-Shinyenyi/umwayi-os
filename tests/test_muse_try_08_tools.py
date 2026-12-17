"""Muse try 8, part 7: linked tools. Planted temp roots, real FileStore, stdlib only.

Fakes stand in for the proof calls: `prove` takes (tool, secret_ref) and
returns {"ok", "account"}. Token shaped values are built from pieces, never
written as literals.
"""
import json
import tempfile
import unittest
from pathlib import Path

from umwayi import accounts
from umwayi import accountchat
from umwayi import accounttools as tools

NOW = 1700000000
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-tools-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def good_prover(account="Grace Hopper"):
    def prove(tool, secret_ref):
        return {"ok": True, "account": account}
    return prove


def bad_prover():
    def prove(tool, secret_ref):
        return {"ok": False, "account": None}
    return prove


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

    def verify_refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), tools.VERIFY_REFUSED)

    def secret_refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accountchat.SECRET_REFUSED)

    def tools_path(self, root, uid):
        return root / "accounts" / uid / "tools.json"

    def secret(self, *pieces):
        return "".join(pieces)


class LinkTests(Base):
    def test_link_stores_one_unverified_record(self):
        root, store, _admin, user_a, _b = self.make_users()
        record = tools.link(store, user_a, "github", "work", "gh-work-alice", NOW)
        self.assertEqual(record["tool"], "github")
        self.assertEqual(record["label"], "work")
        self.assertEqual(record["state"], "unverified")
        self.assertEqual(record["secret_ref"], "gh-work-alice")
        self.assertIsNone(record["account"])
        self.assertIsNone(record["verified_at"])
        self.assertEqual(record["added"], NOW)
        self.assertNotIn("name", record)
        self.assertNotIn("token", record)
        stored = json.loads(self.tools_path(root, user_a["id"]).read_text(encoding="utf-8"))
        self.assertEqual(stored, [record])

    def test_link_other_needs_a_name(self):
        _root, store, _admin, user_a, _b = self.make_users()
        record = tools.link(store, user_a, "other", "forge", "forge-main", NOW, name="myforge")
        self.assertEqual(record["name"], "myforge")
        self.assertEqual(tools.list_tools(store, user_a)[0]["name"], "myforge")

    def test_link_other_without_a_name_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(tools.link, store, user_a, "other", "forge", "forge-main", NOW)
        self.assertEqual(tools.list_tools(store, user_a), [])

    def test_link_name_on_a_known_tool_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(tools.link, store, user_a, "github", "work", "gh-work", NOW, name="x")
        self.assertEqual(tools.list_tools(store, user_a), [])

    def test_link_bad_tool_bad_label_bad_ref_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(tools.link, store, user_a, "gitlab", "work", "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "", "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "   ", "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "x" * 81, "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "has\nnewline", "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "work", "UPPER-CASE", NOW)
        self.refused(tools.link, store, user_a, "github", "work", "has/slash", NOW)
        self.refused(tools.link, store, user_a, "github", "work", "", NOW)
        self.refused(tools.link, store, user_a, "github", "work", "x" * 65, NOW)
        self.refused(tools.link, store, user_a, "github", "work", "ref-one", NOW, name="x" * 41)
        self.assertEqual(tools.list_tools(store, user_a), [])

    def test_link_duplicate_tool_and_label_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        self.refused(tools.link, store, user_a, "github", "work", "ref-two", NOW + 1)
        self.assertEqual(len(tools.list_tools(store, user_a)), 1)

    def test_link_same_label_on_another_tool_is_allowed(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        tools.link(store, user_a, "vercel", "work", "ref-two", NOW)
        self.assertEqual(len(tools.list_tools(store, user_a)), 2)

    def test_link_fourth_record_for_one_tool_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for n in range(3):
            tools.link(store, user_a, "github", f"slot-{n}", f"ref-{n}", NOW)
        self.refused(tools.link, store, user_a, "github", "slot-3", "ref-3", NOW)
        self.assertEqual(len(tools.list_tools(store, user_a)), 3)

    def test_link_full_house_fifteen_records_then_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for tool in ("google", "github", "vercel", "neon", "other"):
            for n in range(3):
                extra = {"name": f"n-{tool}-{n}"} if tool == "other" else {}
                tools.link(store, user_a, tool, f"{tool}-{n}", f"ref-{tool}-{n}", NOW, **extra)
        self.assertEqual(len(tools.list_tools(store, user_a)), 15)
        self.refused(tools.link, store, user_a, "github", "slot-3", "ref-3", NOW)
        self.refused(tools.link, store, user_a, "neon", "extra", "ref-extra", NOW)


class ListTests(Base):
    def test_list_starts_empty_and_grows_in_order(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.assertEqual(tools.list_tools(store, user_a), [])
        tools.link(store, user_a, "github", "b-label", "ref-b", NOW)
        tools.link(store, user_a, "github", "a-label", "ref-a", NOW)
        found = tools.list_tools(store, user_a)
        self.assertEqual([entry["label"] for entry in found], ["b-label", "a-label"])


class UnlinkTests(Base):
    def test_unlink_removes_the_record(self):
        root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        tools.link(store, user_a, "vercel", "site", "ref-two", NOW)
        removed = tools.unlink(store, user_a, "github", "work")
        self.assertEqual(removed["label"], "work")
        self.assertEqual([e["label"] for e in tools.list_tools(store, user_a)], ["site"])
        stored = json.loads(self.tools_path(root, user_a["id"]).read_text(encoding="utf-8"))
        self.assertEqual([entry["label"] for entry in stored], ["site"])

    def test_unlink_missing_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(tools.unlink, store, user_a, "github", "nope")
        self.refused(tools.unlink, store, user_a, "gitlab", "nope")


class VerifyTests(Base):
    def test_good_proof_flips_to_verified_and_keeps_both_names(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "gh-work-alice", NOW)
        record = tools.verify(store, user_a, "github", "work", NOW + 10, good_prover("alice-login"))
        self.assertEqual(record["state"], "verified")
        self.assertEqual(record["label"], "work")
        self.assertEqual(record["account"], "alice-login")
        self.assertEqual(record["verified_at"], NOW + 10)
        self.assertEqual(tools.list_tools(store, user_a)[0]["state"], "verified")

    def test_bad_proof_leaves_it_unverified(self):
        root, store, _admin, user_a, _b = self.make_users()
        before = tools.link(store, user_a, "github", "work", "ref-one", NOW)
        self.verify_refused(tools.verify, store, user_a, "github", "work", NOW + 1, bad_prover())
        self.assertEqual(tools.list_tools(store, user_a), [before])
        after = json.loads(self.tools_path(root, user_a["id"]).read_text(encoding="utf-8"))
        self.assertEqual(after, [before])

    def test_raising_prover_leaves_it_unverified(self):
        _root, store, _admin, user_a, _b = self.make_users()
        before = tools.link(store, user_a, "github", "work", "ref-one", NOW)

        def boom(tool, secret_ref):
            raise RuntimeError("the network is down")

        self.verify_refused(tools.verify, store, user_a, "github", "work", NOW + 1, boom)
        self.assertEqual(tools.list_tools(store, user_a), [before])

    def test_bad_shapes_leave_it_unverified(self):
        _root, store, _admin, user_a, _b = self.make_users()
        before = tools.link(store, user_a, "github", "work", "ref-one", NOW)
        shapes = [
            None,
            "ok",
            {},
            {"ok": "yes", "account": "alice"},
            {"ok": True},
            {"ok": True, "account": None},
            {"ok": True, "account": ""},
            {"ok": True, "account": "   "},
            {"ok": True, "account": "x" * 81},
            {"ok": True, "account": "has\nnewline"},
            {"ok": 1, "account": "alice"},
        ]
        for shape in shapes:
            self.verify_refused(
                tools.verify, store, user_a, "github", "work", NOW + 1,
                lambda tool, ref, shape=shape: shape,
            )
        self.assertEqual(tools.list_tools(store, user_a), [before])

    def test_reverify_failing_demotes(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        tools.verify(store, user_a, "github", "work", NOW + 1, good_prover("alice"))
        self.verify_refused(tools.verify, store, user_a, "github", "work", NOW + 2, bad_prover())
        found = tools.list_tools(store, user_a)[0]
        self.assertEqual(found["state"], "unverified")
        self.assertIsNone(found["account"])
        self.assertIsNone(found["verified_at"])

    def test_reverify_good_keeps_it_verified(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        tools.verify(store, user_a, "github", "work", NOW + 1, good_prover("alice"))
        record = tools.verify(store, user_a, "github", "work", NOW + 2, good_prover("alice-new"))
        self.assertEqual((record["state"], record["account"]), ("verified", "alice-new"))

    def test_verify_missing_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        self.refused(tools.verify, store, user_a, "github", "nope", NOW, good_prover())

    def test_verify_other_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        before = tools.link(store, user_a, "other", "forge", "forge-main", NOW, name="myforge")
        self.verify_refused(tools.verify, store, user_a, "other", "forge", NOW + 1, good_prover())
        self.assertEqual(tools.list_tools(store, user_a), [before])

    def test_prover_gets_tool_and_secret_ref_not_the_value(self):
        _root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "vercel", "site", "vercel-site-ref", NOW)
        seen = {}

        def spy(tool, secret_ref):
            seen["tool"] = tool
            seen["secret_ref"] = secret_ref
            return {"ok": True, "account": "site-user"}

        tools.verify(store, user_a, "vercel", "site", NOW + 1, spy)
        self.assertEqual(seen, {"tool": "vercel", "secret_ref": "vercel-site-ref"})


class IsolationTests(Base):
    def test_other_user_cannot_touch_tools(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        self.refused(tools.list_tools, store, user_b, user_a["id"], NOW)
        self.refused(tools.unlink, store, user_b, "github", "work")
        self.refused(
            tools.verify, store, user_b, "github", "work", NOW, good_prover()
        )
        self.refused(tools.link, store, {"id": "nope"}, "github", "x", "ref-x", NOW)
        self.assertEqual(len(tools.list_tools(store, user_a)), 1)

    def test_admin_read_is_audited_and_visible(self):
        _root, store, admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        found = tools.list_tools(store, admin, user_a["id"], NOW + 1)
        self.assertEqual(len(found), 1)
        lines = accounts.audit_for(store, user_a)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["who"], admin["id"])
        self.assertEqual(lines[0]["user"], user_a["id"])
        self.assertEqual(lines[0]["when"], NOW + 1)

    def test_admin_cannot_write_others_tools(self):
        _root, store, admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        self.refused(tools.unlink, store, admin, "github", "work")
        self.refused(
            tools.verify, store, admin, "github", "work", NOW, good_prover()
        )
        self.assertEqual(len(tools.list_tools(store, user_a)), 1)

    def test_path_tricks_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for trick in ("..", "../x", "/abs", "a@example.test", "", 16 * "g", 15 * "a"):
            self.refused(tools.list_tools, store, user_a, trick, NOW)
        self.assertEqual(tools.list_tools(store, user_a), [])


class FileTests(Base):
    def test_corrupt_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        tools.link(store, user_a, "github", "work", "ref-one", NOW)
        self.tools_path(root, user_a["id"]).write_text("nope", encoding="utf-8")
        self.refused(tools.list_tools, store, user_a)
        with self.assertRaises(accounts.AccountsError):
            tools.link(store, user_a, "vercel", "site", "ref-two", NOW)

    def test_oversize_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        self.tools_path(root, user_a["id"]).parent.mkdir(parents=True, exist_ok=True)
        self.tools_path(root, user_a["id"]).write_bytes(b"x" * (64 * 1024 + 1))
        self.refused(tools.list_tools, store, user_a)


class GuardTests(Base):
    def shaped_values(self):
        return [
            self.secret("GOC", "SPX-", "abc123def456ghi789"),
            self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0"),
            self.secret("github_pat_", "abc123XYZ_789"),
            self.secret("sk-", "abcdefghij1234567890"),
            self.secret("Authorization: Bearer ", "sometokenvalue"),
            self.secret("-----", "BEGIN RSA PRIVATE ", "KEY-----"),
            self.secret("AKIA", "IOSFODNN7EXAMPLE"),
        ]

    def test_link_refuses_token_shaped_ref_and_label(self):
        _root, store, _admin, user_a, _b = self.make_users()
        for shaped in self.shaped_values():
            with self.assertRaises(accounts.AccountsError):
                tools.link(store, user_a, "github", "plain", shaped, NOW)
            self.secret_refused(tools.link, store, user_a, "github", shaped, "plain-ref", NOW)
        self.assertEqual(tools.list_tools(store, user_a), [])

    def test_link_refuses_a_lowercase_token_shaped_ref_as_a_secret(self):
        _root, store, _admin, user_a, _b = self.make_users()
        shaped = self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0")
        self.secret_refused(tools.link, store, user_a, "github", "plain", shaped, NOW)
        self.assertEqual(tools.list_tools(store, user_a), [])

    def test_no_stored_byte_holds_a_token_shape(self):
        root, store, _admin, user_a, _b = self.make_users()
        for shaped in self.shaped_values():
            with self.assertRaises(accounts.AccountsError):
                tools.link(store, user_a, "github", "plain", shaped, NOW)
        tools.link(store, user_a, "github", "work", "gh-work-ref", NOW)
        tools.link(store, user_a, "other", "forge", "forge-main", NOW, name="myforge")
        tools.verify(store, user_a, "github", "work", NOW + 1, good_prover("alice"))
        blob = b"".join(path.read_bytes() for path in (root / "accounts").rglob("*") if path.is_file())
        for shaped in self.shaped_values():
            self.assertNotIn(shaped.encode("utf-8"), blob)

    def test_no_secret_shaped_string_lives_in_the_tools_module(self):
        text = Path(tools.__file__).read_text(encoding="utf-8")
        for shape in self.shaped_pieces():
            self.assertNotIn(shape, text, shape)

    def shaped_pieces(self):
        return (
            self.secret("GOC", "SPX-"),
            self.secret("-----", "BEGIN PRIVATE ", "KEY-----"),
            self.secret("-----", "BEGIN RSA PRIVATE ", "KEY-----"),
            self.secret("-----", "BEGIN EC PRIVATE ", "KEY-----"),
            self.secret("-----", "BEGIN OPENSSH PRIVATE ", "KEY-----"),
            self.secret("-----", "BEGIN PUBLIC ", "KEY-----"),
            self.secret(".apps.google", "usercontent.com"),
        )


class TableTests(Base):
    def test_whoami_covers_every_tool_with_bearer(self):
        self.assertEqual(set(tools.WHOAMI), set(tools.TOOLS))
        for tool in tools.TOOLS:
            entry = tools.WHOAMI[tool]
            if tool == "other":
                self.assertIsNone(entry)
                continue
            self.assertTrue(entry["url"].startswith("https://"))
            self.assertTrue(entry["account"])
            self.assertEqual(entry["auth"], "Bearer")

    def test_known_endpoints(self):
        self.assertEqual(
            tools.WHOAMI["google"]["url"], "https://openidconnect.googleapis.com/v1/userinfo"
        )
        self.assertEqual(tools.WHOAMI["github"]["url"], "https://api.github.com/user")
        self.assertEqual(tools.WHOAMI["vercel"]["url"], "https://api.vercel.com/v2/user")
        self.assertEqual(
            tools.WHOAMI["neon"]["url"], "https://console.neon.tech/api/v2/users/me"
        )

    def test_module_boundary_no_network_no_clock(self):
        import ast

        tree = ast.parse(Path(tools.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "json", "re", "umwayi"})
        text = Path(tools.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "datetime",
                     "import time", "from time"):
            self.assertNotIn(word, text, word)


if __name__ == "__main__":
    unittest.main()
