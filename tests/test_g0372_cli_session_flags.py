"""G-0372: every CLI's real session words (read from each CLI's own `--help` on 2026-12-20). The session probe creates or resumes
the ONE project session of each CLI. A CLI that can be given an id gets it; a CLI that cannot has its id read from its first
turn, kept in the session record and passed back next time; an id that cannot be read, a resume that does not answer and a
session word the CLI refuses are all reported and never take a working helper out of the shuffle.

Runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import json
import os
import unittest
import uuid
from pathlib import Path

from tests.test_g0370_session_probe import ALL, Base, Done, NOW  # noqa: F401
from umwayi import clisession, helpersession, sessionprobe

ALL = ALL + ("kimi", "amp")  # G-0427: both are off by default; this module switches them on and probes them

UUID = "0199aaaa-bbbb-4ccc-8ddd-eeeeffff0001"
THREAD = "T-" + UUID
CHAT = "0199aaaa-bbbb-4ccc-8ddd-eeeeffff0002"
OC_ID = "ses_abc12345XYZ67890"  # G-0374: OpenCode makes its own id and prints it as sessionID in `run --format json`


def setUpModule():
    """G-0427: kimi and amp are off by default (the free rule); these tests still exercise their probe code."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Fake:
    """Answers `ready`, prints an id where the real CLI is assumed to, and records every argv."""

    def __init__(self, fail=(), no_id=(), refuse=(), no_resume=()):
        self.calls, self.fail, self.no_id, self.refuse, self.no_resume = [], set(fail), set(no_id), set(refuse), set(no_resume)
        self.home = None  # set by the test: where Claude's own session file is planted
        self.created = set()  # a CLI that made a session in this fake can resume it (the first resume is the one that fails)

    @staticmethod
    def cli_of(words):
        return next((os.path.basename(w) for w in words if os.path.basename(w) in ALL), "")

    def __call__(self, argv, **kw):
        words = list(argv)
        self.calls.append(words)
        cli = self.cli_of(words)
        if cli in self.fail:
            return Done(1, b"nothing")
        if cli in self.refuse and ("--resume" in words or "-r" in words or "-s" in words or "-S" in words or "--conversation" in words):
            return Done(2, b"error: unknown option")
        resuming = ("resume" in words or "--resume" in words or "-S" in words or words[1:3] == ["threads", "continue"]
                    or (cli in ("droid", "opencode") and "-s" in words) or (cli == "grok" and "-r" in words))
        if cli in self.no_resume and resuming and cli not in self.created:
            return Done(1, b"no such session")
        if not resuming:
            self.created.add(cli)
        if cli == "claude" and "--resume" not in words and self.home is not None:  # G-0398: the CLI makes its own id and writes its file
            target = Path(self.home) / ".claude" / "projects" / "-root"
            target.mkdir(parents=True, exist_ok=True)
            (target / (str(uuid.uuid4()) + ".jsonl")).write_text("{}\n")
        if cli == "muse" and "--session-id" not in words:  # G-0398: Muse names the session it made in its event stream
            stream = {"kind": "session", "id": str(uuid.uuid4())}
            done = {"stream": stream, "payload_type": "run.terminal.completed", "payload": {"terminal": "completed", "text": "ready"}}
            return Done(0, (json.dumps(done) + "\n").encode())
        if cli == "cursor" and words[1:2] == ["create-chat"]:
            return Done(0, (CHAT + "\n").encode())
        if cli == "amp" and "-x" in words and cli not in self.no_id:  # G-0381: `-x P --stream-json` prints JSON lines with the thread id
            return Done(0, ('{"type":"system","session_id":"%s"}\n{"type":"result","subtype":"success","result":"ready","session_id":"%s"}\n'
                            % (THREAD, THREAD)).encode())
        if cli == "agy" and "-p" in words and cli not in self.no_id:  # G-0381: `--output-format json` prints one object
            return Done(0, ('{"conversation_id":"%s","status":"SUCCESS","response":"ready"}\n' % UUID).encode())
        if cli == "opencode" and "run" in words and "--format" in words and cli not in self.no_id:
            return Done(0, ('{"type":"text","sessionID":"%s","part":{"text":"ready"}}\n' % OC_ID).encode())
        if cli in ("copilot", "vibe") and cli not in self.no_id:  # G-0378: the CLI makes its own id and prints it
            return Done(0, ("ready\nsession id: %s\n" % UUID).encode())
        if cli == "grok" and cli not in self.no_id:
            return Done(0, ('{"session_id":"%s","text":"ready"}\n' % UUID).encode())
        if cli == "codex" and cli not in self.no_id:
            return Done(0, ('{"type":"thread.started","thread_id":"%s"}\n{"type":"message","text":"ready"}\n' % UUID).encode())
        if cli == "droid" and cli not in self.no_id:
            return Done(0, ('{"type":"result","session_id":"%s","result":"ready"}\n' % UUID).encode())
        return Done()

    def of(self, cli):
        """The session turns of a CLI. G-0373: the read only sign in check and `opencode models` are not turns."""
        return [c for c in self.calls if self.cli_of(c) == cli and not is_check(c)]


def is_check(argv):
    """True for a G-0373 status command (`umwayi/signincheck.py`) or the `opencode models` listing: no model turn."""
    from umwayi import signincheck
    words = list(argv)
    tails = [list(t) for t in signincheck.COMMANDS.values()] + [["models"]]
    if any(words[1:] == t or words[-len(t):] == t for t in tails) and "-p" not in words:
        return True
    from umwayi import modelrows, routeprobe  # a model row turn (G-0373, M2) is a one model probe, not a session turn
    return any(words == modelrows.turn_argv(cli, words[0], m, routeprobe.PROMPT) for cli in modelrows.ORDER for m in modelrows.rows(cli))


class ShapeTests(unittest.TestCase):
    def test_every_cli_starts_without_an_id_of_ours_and_resumes_with_the_read_one(self):
        # G-0378, owner 2026-12-20: the CLI makes its own id, we read it from the first turn
        flags = ("--session-id", "-s", "--conversation")
        for cli in clisession.SHAPES:
            first = clisession.turn_argv(cli, "/x", "P", None, False)
            for word in flags:
                if cli == "droid" or cli == "opencode":
                    continue
                self.assertNotIn(word, first, cli)
        self.assertEqual(set(clisession.KIND.values()), {clisession.READ})
        self.assertEqual(clisession.turn_argv("copilot", "/c", "P", None, False), ["/c", "--no-auto-update", "--no-color", "-p", "P", "--output-format", "json"])
        self.assertEqual(clisession.turn_argv("copilot", "/c", "P", "ID", True),
                         ["/c", "--no-auto-update", "--no-color", "-p", "P", "--output-format", "json", "--resume", "ID"])
        self.assertEqual(clisession.turn_argv("vibe", "/v", "P", None, False), ["/v", "--trust", "-p", "P", "--output", "json"])
        self.assertEqual(clisession.turn_argv("vibe", "/v", "P", "ID", True), ["/v", "--trust", "-p", "P", "--output", "json", "--resume", "ID"])
        # G-0374: OpenCode makes its own `ses_` id: no -s on the first turn, `-s ID` when resuming, JSON output both times
        first = clisession.turn_argv("opencode", "/o", "P", None, False)
        self.assertNotIn("-s", first)
        self.assertEqual(first[first.index("--format") + 1], "json")
        again = clisession.turn_argv("opencode", "/o", "P", OC_ID, True)
        self.assertEqual(again[again.index("-s"):again.index("-s") + 2], ["-s", OC_ID])

    def test_read_clis_create_plain_and_resume_with_the_read_id(self):
        self.assertEqual(clisession.turn_argv("codex", "/x", "P", None, False),
                         ["/x", "exec", "-c", 'approval_policy="never"', "--skip-git-repo-check", "--json", "P"])
        self.assertEqual(clisession.turn_argv("codex", "/x", "P", "ID", True),
                         ["/x", "exec", "resume", "-c", 'approval_policy="never"', "--skip-git-repo-check", "--json", "ID", "P"])
        self.assertEqual(clisession.turn_argv("droid", "/d", "P", None, False), ["/d", "exec", "-o", "json", "P"])
        self.assertEqual(clisession.turn_argv("droid", "/d", "P", "ID", True), ["/d", "exec", "-o", "json", "-s", "ID", "P"])
        self.assertEqual(clisession.turn_argv("kimi", "/k", "P", "ID", True), ["/k", "-S", "ID", "-p", "P"])
        self.assertEqual(clisession.turn_argv("kimi", "/k", "P", None, False), ["/k", "-p", "P"])
        self.assertEqual(clisession.turn_argv("agy", "/a", "P", "ID", True), ["/a", "--mode", "plan", "--conversation", "ID", "-p", "P", "--output-format", "json"])
        self.assertIsNone(clisession.pre_argv("amp", "/m"))  # G-0381: amp makes its thread in its first `-x` turn
        self.assertEqual(clisession.turn_argv("amp", "/m", "P", THREAD, True), ["/m", "threads", "continue", THREAD, "-x", "P", "--stream-json"])
        self.assertEqual(clisession.turn_argv("amp", "/m", "P", None, False), ["/m", "-x", "P", "--stream-json"])
        self.assertIsNone(clisession.pre_argv("codex", "/x"))

    def test_grok_and_cursor_shapes(self):
        self.assertEqual(clisession.turn_argv("grok", "/g", "P", None, False),
                         ["/g", "--output-format", "json", "--permission-mode", "plan", "-p", "P"])
        self.assertEqual(clisession.turn_argv("grok", "/g", "P", "ID", True),
                         ["/g", "--output-format", "json", "--permission-mode", "plan", "-r", "ID", "-p", "P"])
        self.assertEqual(clisession.pre_argv("cursor", "/a"), ["/a", "create-chat"])
        self.assertEqual(clisession.turn_argv("cursor", "/a", "P", "ID", True), ["/a", "--trust", "--mode", "ask", "-p", "P", "--output-format", "json", "--resume", "ID"])
        self.assertEqual(clisession.turn_argv("cursor", "/a", "P", None, False), ["/a", "--trust", "--mode", "ask", "-p", "P", "--output-format", "json"])
        self.assertEqual(clisession.read_id("cursor", CHAT + "\n"), CHAT)
        self.assertIsNone(clisession.read_id("cursor", "no id here"))
        self.assertIsNone(clisession.read_id("cursor", "x" + CHAT + "x"))

    def test_an_unknown_cli_has_no_shape(self):
        for cli in ("claude", "muse", "kiro-cli"):
            self.assertNotIn(cli, clisession.SHAPES)
        with self.assertRaises(ValueError):
            clisession.turn_argv("kiro-cli", "/c", "P", "ID", False)

    def test_cursor_is_found_by_the_command_of_its_route(self):
        from deploy import container
        self.assertEqual(container._session_program("cursor", lambda c: "/bin/agent" if c == "agent" else None), "/bin/agent")
        self.assertIsNone(container._session_program("cursor", lambda c: None))
        self.assertEqual(container._session_program("grok", lambda c: "/bin/" + c), "/bin/grok")


class ReadIdTests(unittest.TestCase):
    def test_a_uuid_in_the_expected_places_is_read(self):
        self.assertEqual(clisession.read_id("codex", '{"type":"thread.started","thread_id":"%s"}\n' % UUID), UUID)
        self.assertEqual(clisession.read_id("droid", '{"result":"ready","session_id":"%s"}' % UUID), UUID)
        self.assertEqual(clisession.read_id("codex", '{"a":{"b":[{"sessionId":"%s"}]}}' % UUID), UUID)
        self.assertEqual(clisession.read_id("codex", "banner\nsession id: %s\nready\n" % UUID), UUID)
        self.assertEqual(clisession.read_id("amp", "https://x.example/threads/%s\n" % THREAD), THREAD)

    def test_junk_is_never_an_id(self):
        for text in ('{"thread_id":"not-a-uuid"}', '{"thread_id":"%s; rm -rf /"}' % UUID, '{"thread_id":"%s "}' % UUID,
                     '{"thread_id":"../../etc/passwd"}', "id: " + UUID, 'x' * 100, "", '{"thread_id": 12}', None, 7):
            self.assertIsNone(clisession.read_id("codex", text), repr(text)[:60])
        self.assertIsNone(clisession.read_id("amp", "https://x.example/threads/" + UUID))  # amp ids carry the T- mark
        self.assertFalse(clisession.valid_id(UUID + "\n"))
        self.assertFalse(clisession.valid_id("T-" + UUID + "x"))
        self.assertTrue(clisession.valid_id(UUID) and clisession.valid_id(THREAD))


class CliProbeTests(Base):
    def run_step(self, fake, **kw):
        fake.home = self.home
        return self.step(fake, **kw)

    def next_day(self):
        (Path(self.root) / sessionprobe.FILE).unlink()
        self.lines.clear()

    def test_every_cli_with_a_shape_is_created_and_every_other_is_probed_fresh(self):
        fake = Fake()
        counts = self.run_step(fake)
        text = self.text()
        for cli in ("copilot", "vibe", "grok", "opencode", "codex", "droid", "cursor"):
            self.assertIn(f"Session probe: {cli} created (works), session id kept", text, cli)
            self.assertIn(f"Session probe: {cli} created (works), context and code map given", text, cli)
        self.assertIn("Session probe: amp created (works), session id kept", text)
        self.assertIn("Session probe: agy created (works), session id kept", text)
        self.assertIn("Session probe: kimi created, session id not readable from its output, probed in a fresh turn (works)", text)
        self.assertEqual(counts["created"], 11)  # claude, muse (their own ids), opencode, copilot, vibe, grok, codex, droid, amp, cursor, agy (ids read)
        self.assertEqual(counts["no_flag"], 1)  # kimi
        self.assertEqual(counts["given"], 11)
        self.assertEqual(counts["failed"], 0)

    def test_the_read_id_is_kept_in_the_record_and_used_to_resume(self):
        self.run_step(Fake())
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("codex", "codex"))["cli_id"], UUID)
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("droid", "droid"))["cli_id"], UUID)
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("amp", "amp"))["cli_id"], THREAD)
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("cursor", "cursor"))["cli_id"], CHAT)
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("grok", "grok"))["platform"], "grok")
        self.assertIsInstance(helpersession.read_record(self.root, helpersession.session_name("codex", "codex")).get("oriented"), dict)
        self.assertIsNone(helpersession.read_record(self.root, helpersession.session_name("kimi", "kimi")))  # nothing to resume: no record
        self.next_day()
        fake = Fake()
        counts = self.run_step(fake)
        self.assertIn("Session probe: codex resumed (works)", self.text())
        self.assertIn("Session probe: droid resumed (works)", self.text())
        self.assertIn("Session probe: amp resumed (works)", self.text())
        self.assertIn("Session probe: copilot resumed (works)", self.text())
        self.assertEqual(len(fake.of("codex")), 1)
        self.assertEqual(fake.of("codex")[0][1:3], ["exec", "resume"])
        self.assertIn(UUID, fake.of("codex")[0])
        self.assertIn("-s", fake.of("droid")[0])
        self.assertEqual(fake.of("amp")[0][1:4], ["threads", "continue", THREAD])
        self.assertIn("Session probe: cursor resumed (works)", self.text())
        self.assertEqual(fake.of("cursor")[0][-2:], ["--resume", CHAT])
        self.assertIn("-r", fake.of("grok")[0])
        self.assertNotIn("create-chat", " ".join(" ".join(c) for c in fake.of("cursor")))
        self.assertIn("--resume", fake.of("vibe")[0])
        self.assertEqual(counts["given"], 0, self.text())  # a resumed session already holds the context and the code map
        for call in fake.calls:
            self.assertNotIn("<orientation", " ".join(call))

    def test_the_first_turn_of_copilot_carries_no_id_and_the_orientation_turn_the_read_one(self):
        fake = Fake()
        self.run_step(fake)
        first, second = fake.of("copilot")[0], fake.of("copilot")[1]
        self.assertNotIn("--session-id", first)
        self.assertNotIn("--resume", first)
        self.assertEqual(second[second.index("--resume") + 1], UUID)  # the id the CLI made and printed
        self.assertEqual(helpersession.read_record(self.root, helpersession.session_name("copilot", "copilot"))["cli_id"], UUID)
        self.assertIn("<orientation", " ".join(second))

    def test_a_resume_that_does_not_answer_is_created_again_with_the_line(self):
        self.run_step(Fake())
        self.next_day()
        fake = Fake(no_resume=("codex", "vibe"))
        counts = self.run_step(fake)
        text = self.text()
        self.assertIn("Session probe: codex resume failed, created again (works)", text)
        self.assertIn("Session probe: vibe resume failed, created again (works)", text)
        self.assertIn("Session probe: droid resumed (works)", text)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(len(fake.of("vibe")), 3)  # the resume that failed, the create, the orientation turn
        self.assertNotIn("--session-id", fake.of("vibe")[1])
        self.assertIn(UUID, " ".join(fake.of("codex")[0]))  # tried the old id first
        self.assertIsInstance(helpersession.read_record(self.root, helpersession.session_name("vibe", "vibe")).get("oriented"), dict)

    def test_a_cli_that_prints_no_id_stays_in_the_probe_and_is_not_guessed(self):
        fake = Fake(no_id=("copilot", "vibe", "grok"))
        counts = self.run_step(fake)
        text = self.text()
        for cli in ("copilot", "vibe", "grok"):
            self.assertIn(f"Session probe: {cli} created, session id not readable from its output, probed in a fresh turn (works)", text)
            self.assertIsNone(helpersession.read_record(self.root, helpersession.session_name(cli, cli)))  # no id, no record
        self.assertEqual(counts["failed"], 0)
        self.assertIn("copilot", counts["worked"])

    def test_a_cli_that_cannot_answer_at_all_is_failed_and_gets_nothing(self):
        fake = Fake(fail=("opencode",))
        counts = self.run_step(fake)
        self.assertIn("Session probe: opencode did not work (no_answer)", self.text())
        self.assertEqual(counts["failed"], 1)
        self.assertIsNone(helpersession.read_record(self.root, helpersession.session_name("opencode", "opencode")))
        self.assertNotIn("opencode", counts["worked"])

    def test_an_unreadable_id_keeps_the_helper_working_and_makes_no_record(self):
        fake = Fake(no_id=("codex",))
        counts = self.run_step(fake)
        self.assertIn("Session probe: codex created, session id not readable from its output, probed in a fresh turn (works)", self.text())
        self.assertIn("codex", counts["worked"])
        self.assertIsNone(helpersession.read_record(self.root, helpersession.session_name("codex", "codex")))
        self.assertEqual(len(fake.of("codex")), 1)  # no orientation turn: it would land in another session

    def test_a_junk_id_in_the_output_is_not_kept(self):
        class Junk(Fake):
            def __call__(self, argv, **kw):
                if self.cli_of(list(argv)) == "codex":
                    self.calls.append(list(argv))
                    return Done(0, b'{"thread_id":"x; echo hi","text":"ready"}\n')
                return super().__call__(argv, **kw)
        self.run_step(Junk())
        self.assertIn("Session probe: codex created, session id not readable", self.text())
        self.assertIsNone(helpersession.read_record(self.root, helpersession.session_name("codex", "codex")))

    def test_a_stored_junk_id_is_not_used_to_resume(self):
        self.run_step(Fake())
        record = helpersession.read_record(self.root, helpersession.session_name("codex", "codex"))
        helpersession._write_record(self.root, helpersession.session_name("codex", "codex"), dict(record, cli_id="--evil"))
        self.next_day()
        fake = Fake()
        self.run_step(fake)
        self.assertNotIn("--evil", " ".join(" ".join(c) for c in fake.of("codex")))
        self.assertNotIn("Session probe: codex resumed", self.text())

    def test_claude_and_muse_keep_their_old_shapes(self):
        fake = Fake()
        self.run_step(fake)
        claude = fake.of("claude")
        self.assertEqual(claude[0][1], "-p")
        self.assertNotIn("--session-id", claude[0])  # G-0398: the CLI makes the id, the first turn names none
        self.assertIn("--resume", claude[1])
        muse = fake.of("muse")
        self.assertNotIn("--session-id", muse[0])
        self.assertIn("Session probe: claude created (works), context and code map given", self.text())

    def test_no_line_holds_an_id_or_a_secret(self):
        self.run_step(Fake(), environ={"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "tok-" + "x" * 20})
        text = self.text()
        self.assertNotIn(UUID, text)
        self.assertNotIn("tok-", text)
        self.assertNotIn("https://", text)

    def test_the_free_routes_never_get_private_text(self):
        fake = Fake()
        self.run_step(fake)
        for cli in ("opencode", "copilot", "vibe", "codex", "droid", "amp"):
            for call in fake.of(cli):
                self.assertNotIn("main goal", " ".join(call).lower().replace("main goal text is not given", ""), cli)
        # the helpers are not rows of agents.yaml here: the data rule fails closed, so no user text is composed for them
        from umwayi.datarule import reads_user_text
        self.assertFalse(reads_user_text(self.root, "codex"))


if __name__ == "__main__":
    unittest.main()
