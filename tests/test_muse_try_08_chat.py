"""Muse try 8, part 4: project chat with the panel. Planted temp roots, real FileStore, stdlib only.

A fake panel stands in for the real one: `panel_reply` takes the context and
returns {"text", "goal"}. Secret shapes are built from pieces, never written
as real values.
"""
import json
import tempfile
import threading
import unittest
from pathlib import Path

from umwayi import accounts
from umwayi import accountprojects as projects
from umwayi import accountchat as chat

NOW = 1700000000
ADMIN_EMAILS = ["owner@example.test"]


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-chat-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def echo_panel(text="Noted."):
    def reply(context):
        return {"text": text}
    return reply


class Base(unittest.TestCase):
    def make_users(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        admin = accounts.create_user(store, "Owner@example.test", "Owner", ADMIN_EMAILS, NOW)
        user_a = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, NOW)
        user_b = accounts.create_user(store, "b@example.test", "User B", ADMIN_EMAILS, NOW)
        return root, store, admin, user_a, user_b

    def make_project(self, store, user, name="Orchard"):
        return projects.create_project(store, user, name, NOW)

    def refused(self, func, *args, **kwargs):
        with self.assertRaises(accounts.AccountsError) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accounts.REFUSED)

    def chat_path(self, root, uid, pid):
        return root / "accounts" / uid / "projects" / pid / "chat.jsonl"


class SendTests(Base):
    def test_send_stores_user_then_panel_in_order(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        seen = {}

        def fake(context):
            seen.update(context)
            return {"text": "Good soil matters."}

        returned = chat.send(store, user_a, project["id"], "I want an orchard.", NOW, fake)
        self.assertEqual(returned["role"], "panel")
        self.assertEqual(returned["n"], 2)
        found = chat.history(store, user_a, project["id"])
        self.assertEqual([m["n"] for m in found["messages"]], [1, 2])
        self.assertEqual([m["role"] for m in found["messages"]], ["user", "panel"])
        self.assertEqual(found["messages"][0]["text"], "I want an orchard.")
        self.assertEqual(found["messages"][1]["text"], "Good soil matters.")
        self.assertEqual(found["last_n"], 2)
        self.assertEqual(seen["project"], "Orchard")
        self.assertIn("outline", seen)
        self.assertIn("goal", seen)
        self.assertEqual(len(seen["recent"]), 1)
        self.assertEqual(seen["recent"][0]["role"], "user")

    def test_context_carries_outline_goal_and_recent(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        projects.save_goal(store, user_a, project["id"], "Grow apples.", NOW)
        projects.set_modules(store, user_a, project["id"], [
            {"id": "soil", "name": "Soil", "main_goal": "Rich soil.", "state": "draft"},
        ], NOW)
        seen = {}

        def fake(context):
            seen.update(context)
            return {"text": "ok"}

        chat.send(store, user_a, project["id"], "Hello panel.", NOW + 1, fake)
        self.assertEqual(seen["project"], "Orchard")
        self.assertEqual(seen["goal"], "Grow apples.")
        self.assertEqual(seen["outline"]["project"], "Orchard")
        self.assertEqual(seen["outline"]["modules"][0]["id"], "soil")
        self.assertEqual(seen["recent"][-1]["text"], "Hello panel.")

    def test_empty_and_control_text_are_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        for bad in ("", "   ", "has\x00null", "has\x1b escape", "bell\x07"):
            self.refused(chat.send, store, user_a, project["id"], bad, NOW, echo_panel())
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 0)

    def test_a_message_over_8_kib_is_refused(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        big = "x" * (8 * 1024 + 1)
        self.refused(chat.send, store, user_a, project["id"], big, NOW, echo_panel())
        ok = "y" * (8 * 1024)
        chat.send(store, user_a, project["id"], ok, NOW, echo_panel())
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 2)


class PanelFailureTests(Base):
    def test_a_raising_panel_stores_the_system_line_and_keeps_the_user_message(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)

        def broken(_context):
            raise RuntimeError("panel is down")

        returned = chat.send(store, user_a, project["id"], "Are you there?", NOW, broken)
        self.assertEqual(returned["role"], "system")
        self.assertEqual(returned["text"], chat.PANEL_FAILED)
        found = chat.history(store, user_a, project["id"])
        self.assertEqual([m["role"] for m in found["messages"]], ["user", "system"])
        self.assertEqual(found["messages"][0]["text"], "Are you there?")
        self.assertEqual(found["messages"][1]["text"], chat.PANEL_FAILED)

    def test_bad_shapes_store_the_system_line(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        for n, bad in enumerate((None, "text", {"nope": 1}, {"text": 5},
                                 {"text": "ok", "goal": 5})):
            returned = chat.send(store, user_a, project["id"], f"msg {n}",
                                 NOW + n, lambda _c, b=bad: b)
            self.assertEqual(returned["text"], chat.PANEL_FAILED)


class GoalUpdateTests(Base):
    def test_a_reply_goal_saves_version_n_plus_1_on_the_panel_message(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        projects.save_goal(store, user_a, project["id"], "Grow apples.", NOW)

        def fake(_context):
            return {"text": "Sharpened.", "goal": "Grow apples for the school."}

        returned = chat.send(store, user_a, project["id"], "What next?", NOW, fake)
        self.assertEqual(returned.get("goal_version"), 2)
        self.assertEqual(
            projects.current_goal(store, user_a, project["id"], NOW)["text"],
            "Grow apples for the school.",
        )
        self.assertEqual(
            [v["n"] for v in projects.goal_history(store, user_a, project["id"], NOW)],
            [1, 2],
        )

    def test_an_identical_goal_saves_nothing(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        projects.save_goal(store, user_a, project["id"], "Grow apples.", NOW)
        history_before = projects.goal_history(store, user_a, project["id"], NOW)

        def fake(_context):
            return {"text": "Same.", "goal": "Grow apples."}

        returned = chat.send(store, user_a, project["id"], "Again?", NOW, fake)
        self.assertNotIn("goal_version", returned)
        self.assertEqual(
            projects.goal_history(store, user_a, project["id"], NOW), history_before
        )
        self.assertEqual(
            projects.current_goal(store, user_a, project["id"], NOW)["text"], "Grow apples."
        )

    def test_an_oversize_goal_stores_the_refusal_line_with_no_goal_change(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        projects.save_goal(store, user_a, project["id"], "Grow apples.", NOW)

        def fake(_context):
            return {"text": "Too big.", "goal": "z" * (256 * 1024 + 1)}

        returned = chat.send(store, user_a, project["id"], "Go big?", NOW, fake)
        self.assertEqual(returned["role"], "system")
        self.assertEqual(returned["text"], accounts.REFUSED)
        found = chat.history(store, user_a, project["id"])
        self.assertEqual(
            [m["role"] for m in found["messages"]], ["user", "panel", "system"]
        )
        self.assertNotIn("goal_version", found["messages"][1])
        self.assertEqual(
            projects.current_goal(store, user_a, project["id"], NOW)["text"], "Grow apples."
        )


class HistoryTests(Base):
    def test_history_pages_with_after_and_limit(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        for n in range(5):
            chat.send(store, user_a, project["id"], f"msg {n}", NOW + n, echo_panel("r"))
        page = chat.history(store, user_a, project["id"])
        self.assertEqual(page["last_n"], 10)
        self.assertEqual(len(page["messages"]), 10)
        second = chat.history(store, user_a, project["id"], after=6, limit=2)
        self.assertEqual([m["n"] for m in second["messages"]], [7, 8])
        self.assertEqual(second["last_n"], 10)
        tail = chat.history(store, user_a, project["id"], after=10)
        self.assertEqual(tail["messages"], [])
        self.assertEqual(tail["last_n"], 10)

    def test_limit_is_capped_at_200(self):
        root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        lines = [
            json.dumps({"n": n + 1, "role": "user", "text": f"m{n}",
                        "when": NOW}, sort_keys=True)
            for n in range(250)
        ]
        self.chat_path(root, user_a["id"], project["id"]).write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        page = chat.history(store, user_a, project["id"], limit=5000)
        self.assertEqual(len(page["messages"]), 200)
        self.assertEqual(page["last_n"], 250)
        self.refused(chat.history, store, user_a, project["id"], -1)
        self.refused(chat.history, store, user_a, project["id"], 0, "many")


class IsolationTests(Base):
    def test_one_user_never_reads_or_writes_another_users_chat(self):
        _root, store, _admin, user_a, user_b = self.make_users()
        project = self.make_project(store, user_a)
        chat.send(store, user_a, project["id"], "Mine.", NOW, echo_panel())
        self.refused(chat.history, store, user_b, project["id"])
        self.refused(chat.send, store, user_b, project["id"], "Nope.", NOW, echo_panel())
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 2)

    def test_an_admin_read_is_audited_and_shown_to_the_user(self):
        _root, store, admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        chat.send(store, user_a, project["id"], "Mine.", NOW, echo_panel())
        found = chat.history(store, admin, project["id"])
        self.assertEqual(found["last_n"], 2)
        lines = accounts.audit_for(store, user_a)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["who"], admin["id"])
        self.assertEqual(lines[0]["what"], "get_project")
        self.assertEqual(lines[0]["user"], user_a["id"])

    def test_an_admin_send_to_another_users_project_is_refused(self):
        _root, store, admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        self.refused(chat.send, store, admin, project["id"], "Nope.", NOW, echo_panel())
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 0)

    def test_an_unknown_pid_is_refused_for_owner_and_admin(self):
        _root, store, admin, user_a, _b = self.make_users()
        self.make_project(store, user_a)
        self.refused(chat.history, store, user_a, "0" * 16)
        self.refused(chat.history, store, admin, "0" * 16)
        self.refused(chat.send, store, user_a, "0" * 16, "Hi.", NOW, echo_panel())


class PathTrickTests(Base):
    def test_path_tricks_in_pid_are_refused_everywhere(self):
        _root, store, admin, user_a, _b = self.make_users()
        self.make_project(store, user_a)
        for trick in ("..", "../x", "/abs", "a@b", "x" * 15, "X" * 16, "", None, 42):
            self.refused(chat.history, store, user_a, trick)
            self.refused(chat.send, store, user_a, trick, "Hi.", NOW, echo_panel())
            self.refused(chat.history, store, admin, trick)


class CorruptTests(Base):
    def test_a_corrupt_chat_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        chat.send(store, user_a, project["id"], "First.", NOW, echo_panel())
        self.chat_path(root, user_a["id"], project["id"]).write_text(
            "not json\n", encoding="utf-8"
        )
        self.refused(chat.history, store, user_a, project["id"])
        self.refused(
            chat.send, store, user_a, project["id"], "Again.", NOW + 100, echo_panel()
        )

    def test_a_gapped_numbering_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        self.chat_path(root, user_a["id"], project["id"]).write_text(
            '{"n": 1, "role": "user", "text": "a", "when": 1}\n'
            '{"n": 3, "role": "user", "text": "b", "when": 2}\n',
            encoding="utf-8",
        )
        self.refused(chat.history, store, user_a, project["id"])

    def test_a_corrupt_rate_file_fails_closed(self):
        root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        (root / "accounts" / user_a["id"] / "chat-rate.json").write_text(
            "nope", encoding="utf-8"
        )
        self.refused(
            chat.send, store, user_a, project["id"], "Hi.", NOW, echo_panel()
        )


class SecretTests(Base):
    def secret(self, *pieces):
        return "".join(pieces)

    def test_secret_shapes_are_refused_and_not_stored(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        shapes = [
            self.secret("GOC", "SPX-", "abc123def456ghi789"),
            self.secret("ghp_", "a1b2c3d4e5f6g7h8i9j0"),
            self.secret("github_pat_", "abc123XYZ_789"),
            self.secret("sk-", "abcdefghij1234567890"),
            self.secret("Authorization: Bearer ", "sometokenvalue"),
            self.secret("-----", "BEGIN RSA PRIVATE ", "KEY-----"),
            self.secret("AKIA", "IOSFODNN7EXAMPLE"),
        ]
        for shaped in shapes:
            with self.assertRaises(accounts.AccountsError) as caught:
                chat.send(store, user_a, project["id"], f"use {shaped} here",
                            NOW, echo_panel())
            self.assertEqual(str(caught.exception), chat.SECRET_REFUSED)
        found = chat.history(store, user_a, project["id"])
        self.assertEqual(found["messages"], [])
        self.assertEqual(found["last_n"], 0)

    def test_plain_words_are_not_secrets(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        chat.send(store, user_a, project["id"],
                  "Link the tool in the host settings page.", NOW, echo_panel())
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 2)


class LimitTests(Base):
    def fill_chat(self, root, uid, pid, count):
        lines = [
            json.dumps({"n": n + 1, "role": "user", "text": f"m{n}",
                        "when": NOW}, sort_keys=True)
            for n in range(count)
        ]
        self.chat_path(root, uid, pid).write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

    def test_the_2001st_message_is_refused_with_the_fixed_line(self):
        root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        self.fill_chat(root, user_a["id"], project["id"], 2000)
        with self.assertRaises(accounts.AccountsError) as caught:
            chat.send(store, user_a, project["id"], "One more.", NOW, echo_panel())
        self.assertEqual(str(caught.exception), chat.CHAT_FULL)
        self.assertEqual(chat.history(store, user_a, project["id"])["last_n"], 2000)

    def test_the_rate_limit_counts_user_messages_across_projects(self):
        _root, store, _admin, user_a, _b = self.make_users()
        first = self.make_project(store, user_a, "First")
        second = self.make_project(store, user_a, "Second")
        for _ in range(30):
            chat.send(store, user_a, first["id"], "ping", NOW, echo_panel())
        for pid, text in ((first["id"], "ping 31"), (second["id"], "other project")):
            with self.assertRaises(accounts.AccountsError) as caught:  # the rate line, answered 429 by the routes
                chat.send(store, user_a, pid, text, NOW, echo_panel())
            self.assertEqual(str(caught.exception), accounts.RATE_LIMITED)
        chat.send(store, user_a, second["id"], "after a minute", NOW + 61, echo_panel())
        self.assertEqual(chat.history(store, user_a, second["id"])["last_n"], 2)


class ThreadsTests(Base):
    def test_two_threads_sending_keep_n_unique_without_gaps(self):
        _root, store, _admin, user_a, _b = self.make_users()
        project = self.make_project(store, user_a)
        errors = []

        def worker(mark):
            try:
                for n in range(10):
                    chat.send(store, user_a, project["id"], f"{mark} {n}",
                              NOW + n, echo_panel("ack"))
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(mark,)) for mark in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        found = chat.history(store, user_a, project["id"], limit=200)
        self.assertEqual([m["n"] for m in found["messages"]], list(range(1, 41)))
        self.assertEqual(found["last_n"], 40)


class BoundaryTests(Base):
    def test_the_module_imports_no_network_no_clock(self):
        import ast

        tree = ast.parse(Path(chat.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "json", "os", "re", "umwayi"})
        text = Path(chat.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "datetime",
                     "import time", "from time"):
            self.assertNotIn(word, text, word)

    def test_no_secret_shaped_string_lives_in_the_chat_module(self):
        text = Path(chat.__file__).read_text(encoding="utf-8")
        for shape in ("GOCSPX-", "-----BEGIN PRIVATE KEY-----",
                      "-----BEGIN RSA PRIVATE KEY-----",
                      "-----BEGIN EC PRIVATE KEY-----",
                      "-----BEGIN OPENSSH PRIVATE KEY-----",
                      "-----BEGIN PUBLIC KEY-----",
                      ".apps.googleusercontent.com"):
            self.assertNotIn(shape, text, shape)


if __name__ == "__main__":
    unittest.main()
