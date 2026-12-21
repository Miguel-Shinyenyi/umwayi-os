"""G-0381 (queue rows Q-1086 to Q-1088, Q-1090, Q-1094 to Q-1097): the faults the fifth Modal session probe test and the one prompt test
on the owner's machine showed.

The real output shapes of copilot, vibe, agy and amp (read from one trivial prompt each, ids made up here) give the session id and the
reply. A Muse session that was made in a folder this run cannot use is dropped and made again. Session text in the kept history folders
is not scrubbed: a test pins that, and the limits say so. The expected request count covers the longest path of a helper.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import json
import re
import tarfile
import tempfile
import unittest
from pathlib import Path

from deploy import container, snapshot
from umwayi import clisession, helpersession, switches

REPO = Path(__file__).resolve().parent.parent
UUID = "3f2b8c1e-aaaa-4bbb-8ccc-1234567890ab"
THREAD = "T-" + UUID
FAKE = "tok" + "en-" + "FAKE-0123456789abcdef"  # built by concatenation: no key-shaped literal
PROMPT = "Reply with the single word: ready"


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def copilot_out(answer="ready"):
    """The JSON lines of `copilot -p P --output-format json` (shape read on a real run): session.start first, the prompt echoed."""
    lines = [{"type": "session.start", "data": {"sessionId": UUID, "version": 1}},
             {"type": "user.message", "data": {"content": PROMPT}},
             {"type": "assistant.message", "data": {"content": answer}},
             {"type": "result"}]
    return "\n".join(json.dumps(x) for x in lines) + "\n"


def vibe_out(answer="ready"):
    """The array of `vibe -p P --output json`: every message carries the sessionId, the prompt is the first (role user)."""
    return json.dumps([{"type": "message", "role": "user", "sessionId": UUID, "content": [{"type": "text", "text": PROMPT}]},
                       {"type": "message", "role": "assistant", "sessionId": UUID, "content": [{"type": "text", "text": answer}]}], indent=2)


def agy_out(answer="ready"):
    return json.dumps({"conversation_id": UUID, "status": "SUCCESS", "response": answer + "\n", "num_turns": 1})


def amp_out(answer="ready"):
    lines = [{"type": "system", "subtype": "init", "session_id": THREAD},
             {"type": "user", "message": {"content": [{"type": "text", "text": PROMPT}]}, "session_id": THREAD},
             {"type": "result", "subtype": "success", "result": answer, "is_error": False, "session_id": THREAD}]
    return "\n".join(json.dumps(x) for x in lines) + "\n"


OUT = {"copilot": copilot_out, "vibe": vibe_out, "agy": agy_out, "amp": amp_out}


class IdAndAnswerTests(unittest.TestCase):
    def test_the_id_is_read_from_every_real_shape(self):
        for cli, maker in OUT.items():
            want = THREAD if cli == "amp" else UUID
            self.assertEqual(clisession.read_id(cli, maker()), want, cli)

    def test_the_reply_is_read_and_the_echo_of_the_prompt_never_counts(self):
        for cli, maker in OUT.items():
            self.assertTrue(clisession.answer_ok(cli, 0, False, maker("ready")), cli)
            self.assertTrue(clisession.answer_ok(cli, 0, False, maker("Ready.")), cli)
            self.assertFalse(clisession.answer_ok(cli, 0, False, maker("ok")), cli)  # the prompt holds the word `ready`, the reply does not
            self.assertFalse(clisession.answer_ok(cli, 1, False, maker("ready")), cli)
            self.assertFalse(clisession.answer_ok(cli, 0, True, maker("ready")), cli)

    def test_an_output_with_no_reply_field_is_judged_as_plain_text(self):
        self.assertTrue(clisession.answer_ok("copilot", 0, False, "ready\n"))
        self.assertFalse(clisession.answer_ok("copilot", 0, False, "no\n"))
        self.assertIsNone(clisession.answer_text("amp", None))
        self.assertIsNone(clisession.answer_text("vibe", "not json"))

    def test_the_cli_list_of_the_reply_reader(self):
        self.assertEqual(set(clisession.ANSWER_CLIS), {"copilot", "vibe", "agy", "amp"})


class ArgvTests(unittest.TestCase):
    def test_copilot_asks_for_json_and_resumes_with_the_read_id(self):
        self.assertEqual(clisession.turn_argv("copilot", "/c", "P", None, False),
                         ["/c", "--no-auto-update", "--no-color", "-p", "P", "--output-format", "json"])
        self.assertEqual(clisession.turn_argv("copilot", "/c", "P", UUID, True),
                         ["/c", "--no-auto-update", "--no-color", "-p", "P", "--output-format", "json", "--resume", UUID])
        self.assertNotIn("--silent", clisession.turn_argv("copilot", "/c", "P", None, False))
        self.assertEqual(clisession.turn_argv("copilot", "/c", "P", None, False, minimal=True), ["/c", "-p", "P", "--output-format", "json"])

    def test_vibe_and_agy_ask_for_json(self):
        self.assertEqual(clisession.turn_argv("vibe", "/v", "P", UUID, True), ["/v", "--trust", "-p", "P", "--output", "json", "--resume", UUID])
        self.assertEqual(clisession.turn_argv("agy", "/a", "P", UUID, True),
                         ["/a", "--mode", "plan", "--conversation", UUID, "-p", "P", "--output-format", "json"])

    def test_amp_creates_in_its_first_turn_and_continues_by_the_thread_id(self):
        self.assertIsNone(clisession.pre_argv("amp", "/m"))
        self.assertEqual(clisession.turn_argv("amp", "/m", "P", None, False), ["/m", "-x", "P", "--stream-json"])
        self.assertEqual(clisession.turn_argv("amp", "/m", "P", THREAD, True), ["/m", "threads", "continue", THREAD, "-x", "P", "--stream-json"])
        self.assertEqual(clisession.pre_argv("cursor", "/a"), ["/a", "create-chat"])  # cursor keeps its create command


class MuseDropTests(unittest.TestCase):
    def test_the_workspace_refusal_is_recognised(self):
        self.assertTrue(clisession.workspace_refused("Error: session abc was created in workspace /h/.probe-cwd; refusing to resume"))
        self.assertFalse(clisession.workspace_refused("not logged in"))
        self.assertFalse(clisession.workspace_refused(None))

    def session(self, d, record):
        s = helpersession.Session.__new__(helpersession.Session)
        s.locked, s.record, s.generation = True, record, 1
        s.root, s.agent_name, s.platform, s.project = Path(d), "u-muse2", "muse", "p"
        s.id, s.resume, s.flags = helpersession.helper_session_id("p", "shared-muse", 1), True, []  # G-0382: the one shared Muse session
        return s

    def test_a_new_generation_is_a_new_id_with_no_resume_and_a_clean_record(self):
        with tempfile.TemporaryDirectory() as d:
            old = {"agent": "u-muse2", "platform": "muse", "project": "p", "generation": 1, "started": "2026-12-19", "count": 4,
                   "oriented": {"date": "2026-12-19", "bytes": 5}, "cwd": "probe"}
            s = self.session(d, old)
            before = s.id
            self.assertTrue(s.new_generation())
            self.assertNotEqual(s.id, before)
            self.assertEqual(s.id, helpersession.helper_session_id("p", "shared-muse", 2))
            self.assertFalse(s.resume)
            self.assertEqual(s.flags, [])  # G-0398: Muse makes the id; the new generation names none
            self.assertTrue(s.note_start(cwd="agent"))
            record = helpersession.read_record(Path(d), "shared-muse")
            self.assertEqual((record["generation"], record["count"], record["cwd"]), (2, 1, "agent"))
            self.assertNotIn("oriented", record)

    def test_a_session_that_is_not_held_cannot_start_over(self):
        with tempfile.TemporaryDirectory() as d:
            s = self.session(d, None)
            s.locked = False
            self.assertFalse(s.new_generation())
            self.assertEqual(s.generation, 1)

    def test_the_slice_drops_and_makes_again_when_the_workspace_is_refused(self):
        text = (REPO / "deploy/container.py").read_text(encoding="utf-8")
        start = text.index("clisession.workspace_refused(last[2])")
        block = text[start:start + 1800]  # G-0382: the block grew by a comment and the audit line
        self.assertIn("clisession.MUSE_DROPPED_LINE % name", block)
        self.assertIn("sess.new_generation()", block)
        self.assertIn('("agent", folder) if folder else ("probe", None)', block)
        self.assertEqual(clisession.MUSE_DROPPED_LINE % "u-muse2", "Session probe: u-muse2 muse session dropped (made in another folder), created again")


class HistoryTextTests(unittest.TestCase):
    """Q-1086 (guide G-0350 point 2): the snapshot looks at names, not at text. A token typed into a chat stays in the kept history."""

    def test_the_history_folders_are_kept_paths(self):
        for path in (".claude/projects", ".factory/sessions", ".copilot/session-state", ".kimi-code/sessions", ".grok/sessions"):
            self.assertIn(path, snapshot.SESSION_PATHS)

    def test_a_token_inside_a_session_file_is_not_scrubbed_and_the_limits_say_so(self):
        with tempfile.TemporaryDirectory() as d:
            home, store = Path(d) / "home", Path(d) / "store"
            (home / ".factory/sessions/a").mkdir(parents=True)
            store.mkdir()
            (home / ".factory/sessions/a/s.jsonl").write_bytes(("pasted " + FAKE).encode())
            self.assertIsNotNone(snapshot.save(home, store))
            with tarfile.open(next(store.glob("snap-*.tar"))) as t:
                blob = b"".join(t.extractfile(m).read() for m in t.getmembers() if m.isfile())
            self.assertIn(FAKE.encode(), blob, "the snapshot has no text scrub: if it gets one, change this test and the limit")
        limits = (REPO / "docs-parts/known-limits/G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertRegex(limits, r"(?i)session text is not scrubbed")

    def test_codex_history_is_kept_as_state_files_only_never_as_the_whole_folder(self):
        # G-0382: the owner asked for codex history; it is kept by file name (STATE_FILES), never as a whole folder path.
        self.assertFalse(any(p.startswith(".codex") and p != ".codex/sessions" for p in snapshot.SESSION_PATHS))  # G-0383: only the sessions folder, never the whole .codex
        self.assertTrue(snapshot.STATE_FILES)
        limits = (REPO / "docs-parts/known-limits/G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertRegex(limits, r"(?i)codex state files")


class ChildListPinTests(unittest.TestCase):
    """Q-1087 (guide G-0350 point 1): a name added to a child list must be a decision the tests make the author see."""

    def test_the_child_token_list_is_exactly_the_three_reviewed_names(self):
        self.assertEqual(container.CHILD_TOKEN_NAMES, ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"),
                         "a new name in the child list needs a line in docs/modal-deploy.md and a new reviewed test")
        self.assertEqual(container.HELPER_VARS, ("CLAUDE_CODE_OAUTH_TOKEN",))

    def test_the_docs_table_names_the_same_lines_as_the_code(self):
        text = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        for name, path in (("CHILD_TOKEN_NAMES", "deploy/container.py"), ("HELPER_VARS", "deploy/container.py"),
                           ("CHILD_ENV_NAMES", "deploy/seedqueue.py")):
            found = re.search(r"`%s`[^\n]*`%s:(\d+)`" % (name, re.escape(path)), text)
            self.assertIsNotNone(found, name)
            line = (REPO / path).read_text(encoding="utf-8").splitlines()[int(found.group(1)) - 1]
            self.assertTrue(line.startswith(name + " ="), (name, line))


class ExpectedCountTests(unittest.TestCase):
    def test_the_count_allows_the_longest_path_of_a_helper(self):
        self.assertEqual(switches.TURNS_PER_HELPER, 5)
        line = switches.expected_line(10)
        self.assertIn("up to 50 session probe turns", line)

    def test_the_longest_muse_path_is_five_turns(self):
        # two folders tried, the session dropped and made again, the orientation turn, the plain turn: 2 + 1 + 1 + 1
        self.assertEqual(2 + 1 + 1 + 1, switches.TURNS_PER_HELPER)


class KimiNoteTests(unittest.TestCase):
    def test_the_kimi_failure_reads_as_failed_and_the_docs_say_it_fails_on_the_owners_machine_too(self):
        self.assertEqual(clisession.fail_word("error: failed to run prompt: Prompt turn ended with reason: failed"), "failed")
        status = (REPO / "docs-parts/status-log/G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertRegex(status, r"(?i)kimi[^\n]*owner's machine")


if __name__ == "__main__":
    unittest.main()
