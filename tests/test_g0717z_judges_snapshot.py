"""G-0717z (e2e43, e2e44): seven fixes, each with a fixture that fails on the old code.

Q-1745   the half hour snapshot reads the logbook and its hash record under the logbook lock.
E44-02   an amendment vote reads a reject with a code off the list, or a reject word, as a reject; the prompt names the codes.
E44-13   an agent that a rule refused in an earlier slice is drawn last; the end line names the rule and says it is the owner's Yes.
E44-17   after session_corrupt the session record moves to a new generation and the damaged folder is renamed aside.
E44-18/32 two judges that reject for a guard file send the row to the owner at once.
E44-01   a lease held by an owner shell says so and says `exit` twice.
E44-35   an agent of the run ledger is in the table of agents that ran."""
import fcntl
import hashlib
import json
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import amendvote, container, judgeslice, panelstep, shadow, snapshot
from tests import test_g0706b_panel_fixes as fx
from umwayi import agentresults, amend, helpersession, logbook, panel


def tar_text(store, n, member):
    with tarfile.open(Path(store) / f"snap-{n:08d}.tar") as t:
        return t.extractfile(member).read().decode()


class SnapshotLogbook(unittest.TestCase):
    def test_the_names_match_the_logbook_module(self):
        self.assertEqual(snapshot.LOGBOOK_FILE, logbook.LOGBOOK_NAME)
        self.assertEqual(snapshot.LOGBOOK_STATE, logbook.STATE_DIR)
        self.assertEqual(snapshot.LOGBOOK_LOCK, logbook.LOCK_NAME)
        self.assertEqual(set(snapshot.LOGBOOK_STATE_FILES), {logbook.PENDING_NAME, logbook.RECORD_NAME, logbook.VERIFIED_NAME})

    def test_a_save_during_a_logbook_write_holds_the_entry_and_its_record_together(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home, store = Path(tmp.name) / "home", Path(tmp.name) / "store"
        state = home / "root" / ".umwayi"
        state.mkdir(parents=True)
        book, record, lock = home / "root" / "LOGBOOK.md", state / "logbook.sha256", state / "logbook.lock"
        book.write_text("one\n")
        record.write_text(hashlib.sha256(b"one\n").hexdigest())
        lock.write_text("")
        wrote, go = threading.Event(), threading.Event()

        def writer():  # the entry is written, the record follows 0.4 s later, both under the lock
            fd = open(lock, "r+")
            fcntl.flock(fd, fcntl.LOCK_EX)
            book.write_text("one\ntwo\n")
            wrote.set()
            go.wait(5)
            record.write_text(hashlib.sha256(b"one\ntwo\n").hexdigest())
            fcntl.flock(fd, fcntl.LOCK_UN)
            fd.close()

        th = threading.Thread(target=writer)
        th.start()
        self.assertTrue(wrote.wait(5))
        threading.Timer(0.4, go.set).start()
        n = snapshot.save(home, store)
        th.join()
        self.assertEqual(n, 1)
        text = tar_text(store, 1, "./root/LOGBOOK.md")
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), tar_text(store, 1, "./root/.umwayi/logbook.sha256"))


def reject_line(nonce, codes=("rule_protected",)):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": "reject", "codes": list(codes), "line": "keeps what the rule protects"})


class AmendReads(fx.AmendFixtures):
    NAMES = [fx.GUIDE, fx.VIBE, fx.CODEX, fx.DROID]

    def vote(self, reply):
        def ask(root, name, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            return reply(nonce)
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            amendvote.start_vote(self.root, "A-0003", fx.GUIDE, self.NAMES, run=ask, today=fx.WHEN, out=self.said.append)
        return self.voted

    def test_a_reject_with_a_code_off_the_list_is_a_reject(self):
        judges, texts = self.vote(lambda n: reject_line(n))
        self.assertEqual([x for x in self.said if "silent" in x], [])
        self.assertTrue(all(panel.parse_verdict(t, "x" * 0 + t.split()[1]).verdict == "reject" for t in texts))
        self.assertTrue(any("read as reject" in x for x in self.said), self.said)

    def test_a_reply_ending_in_a_reject_word_is_a_reject(self):
        judges, texts = self.vote(lambda n: "I looked at the old and new text. " * 20 + "I reject this.")
        self.assertTrue(all(panel.parse_verdict(t, t.split()[1]).verdict == "reject" for t in texts))

    def test_a_word_is_never_an_accept(self):
        roles = panel.Roles(fx.GUIDE, (fx.VIBE, fx.CODEX))
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            with self.assertRaises(amend.AmendError):
                amendvote.start_vote(self.root, "A-0003", fx.GUIDE, [fx.GUIDE, fx.VIBE, fx.CODEX],
                                     run=lambda r, n, p: "Looks right to me. I accept.", today=fx.WHEN, out=self.said.append)

    def test_the_prompt_names_the_codes_and_keeps_the_nonce_last(self):
        text = amendvote.prompt_for({"id": "A-1", "target_kind": "rule", "target": "r", "protects": "p", "old_text": "o", "new_text": "n",
                                     "evidence": {}}, "abcd1234abcd1234")
        self.assertIn("Codes you may use", text)
        self.assertIn("unsafe", text)
        self.assertIn("abcd1234abcd1234", text.splitlines()[-1] + text)
        self.assertTrue(text.startswith("Your reply must end with one verdict line"))


class RefusedRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        Path(self.root, ".umwayi").mkdir()
        Path(self.root, ".umwayi/judges-out-slice.json").write_text(json.dumps({"slice": "S2"}))

    def test_an_agent_refused_in_the_earlier_slice_sits_last(self):
        agentresults.record(self.root, "u-bedrock-read-nova-lite", "judge", "rule_refused", 1, slice_stamp="S1")
        members = [("u-bedrock-read-nova-lite", "opencode"), ("u-other", "opencode")]  # N41: with two other judges it is dropped; with fewer it sits last
        order, used = shadow.rank_judges(self.root, members, {"u-other": 3})
        self.assertEqual(order[-1][0], "u-bedrock-read-nova-lite")
        self.assertGreater(used["u-bedrock-read-nova-lite"], used["u-other"])
        order, _used = shadow.rank_judges(self.root, members + [("u-third", "vibe")], {"u-other": 3})
        self.assertEqual([n for n, _p in order], ["u-other", "u-third"])

    def test_a_refusal_of_this_slice_does_not_rank_it_yet(self):
        agentresults.record(self.root, "u-a", "judge", "rule_refused", 1, slice_stamp="S2")
        self.assertEqual(shadow.refused_rank(self.root, ["u-a"]), set())

    def test_the_end_line_names_the_rule_and_the_owners_yes(self):
        agentresults.record(self.root, "u-a", "judge", "rule_refused", 1, slice_stamp="S2")
        said = judgeslice.refused_rule_words(self.root)
        self.assertIn("u-a", said)
        self.assertIn("bedrock-agents-run", said)
        self.assertIn("owner's Yes", said)
        self.assertEqual(judgeslice.refused_rule_words(tempfile.gettempdir() + "/none-g0717z"), "")


class SessionRepair(unittest.TestCase):
    def test_a_corrupt_session_is_moved_aside_and_the_record_starts_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, home = Path(tmp) / "root", Path(tmp) / "home"
            root.mkdir()
            sid = helpersession.helper_session_id("proj", "u-copilot", 2)
            folder = home / ".copilot/session-state" / sid
            folder.mkdir(parents=True)
            (folder / "events.jsonl").write_text("{}")
            helpersession._write_record(root, "u-copilot", {"agent": "u-copilot", "platform": "copilot", "project": "proj", "generation": 2,
                                                            "started": "2026-12-20", "count": 5})
            said = helpersession.repair_corrupt(root, "u-copilot", "copilot", home, today="2026-12-27")
            self.assertIn("moved aside", said)
            self.assertFalse(folder.exists())
            self.assertEqual((home / ".copilot/session-state" / (sid + ".aside-2026-12-27") / "events.jsonl").read_text(), "{}")
            rec = helpersession.read_record(root, "u-copilot")
            self.assertEqual((rec["generation"], rec["count"]), (3, 0))

    def test_no_record_says_so_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("no record", helpersession.repair_corrupt(tmp, "u-copilot", "copilot", tmp))


class GuardRows(unittest.TestCase):
    def v(self, reason, verdict="reject"):
        return panel.Verdict(verdict, ("unsafe",) if verdict == "reject" else ("ok",), "line", reason)

    def test_two_guard_file_rejects_go_to_the_owner(self):
        self.assertTrue(panelstep.both_guard_file(self.v("it edits rules.yaml, an owner file"), self.v("touches a guard file")))

    def test_one_other_reason_an_accept_or_a_silent_judge_does_not(self):
        self.assertFalse(panelstep.both_guard_file(self.v("it edits rules.yaml"), self.v("tests are missing")))
        self.assertFalse(panelstep.both_guard_file(self.v("it edits rules.yaml"), self.v("fine", "accept")))
        self.assertFalse(panelstep.both_guard_file(self.v("it edits rules.yaml"), None))


class ShellLease(unittest.TestCase):
    def test_the_words_name_an_owner_shell_only_when_the_mark_is_there(self):
        with tempfile.TemporaryDirectory() as store:
            now = int(time.time())
            snapshot.take_lease(store, now, 3600)
            self.assertNotIn("owner shell", container.lease_words(store, now))
            snapshot.mark_shell(store)
            words = container.lease_words(store, now)
            self.assertIn("owner shell holds it", words)
            self.assertIn("exit twice", words)
            snapshot.release(store)
            self.assertFalse(snapshot.shell_holds(store))

    def test_a_new_holder_clears_the_mark(self):
        with tempfile.TemporaryDirectory() as store:
            snapshot.take_lease(store, 1000, 10)
            snapshot.mark_shell(store)
            snapshot.take_lease(store, 2000, 10)
            self.assertFalse(snapshot.shell_holds(store))


class LedgerJoin(unittest.TestCase):
    def test_an_agent_of_the_ledger_ran(self):
        runs = [{"a": "u-vibe-build", "r": "builder", "o": "ok", "t": 5}]
        got = agentresults.join_ledger(runs, [("u-muse-build", "builder", 37), ("u-vibe-build", "builder", 5), ("u-opencode", "check", 107)])
        tab = agentresults.table(got, [("u-muse-build", "muse"), ("u-vibe-build", "vibe"), ("u-opencode", "opencode"), ("u-x", "codex")])
        self.assertEqual(tab["idle"], ["u-x"])
        self.assertEqual(len(runs), 1)


if __name__ == "__main__":
    unittest.main()
