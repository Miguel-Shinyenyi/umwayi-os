"""G-0450 (owner, 2026-12-22: "we need agents that can hold sessions" and "it needs to be outside the slice"): the session store on the
Volume outside the snapshots, OpenCode ACP session/load with a per agent database, and the umwayi ledger. Fakes and temp folders only;
no CLI is started."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import sessionstore, snapshot
from umwayi import acp, agents, opencodesession, orient, sessionledger

SID = "ses_d63c01b23ffeQw5xRz4vD00JK8"


def mkdb(path, table="session", rows=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(f"CREATE TABLE {table} (x TEXT)")
    for i in range(rows):
        con.execute(f"INSERT INTO {table} VALUES (?)", (f"row{i}",))
    con.commit()
    con.close()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home, self.store = self.base / "home", self.base / "volume"
        (self.home / "root" / ".umwayi" / "opencode").mkdir(parents=True)
        self.store.mkdir()
        self.lines = []

    def db(self, name="oc-a", **kw):
        p = self.home / "root" / ".umwayi" / "opencode" / f"{name}.db"
        mkdb(p, **kw)
        return p


class OpenCodeSessionTests(Base):
    def test_the_id_is_loaded_only_for_the_same_folder_and_an_existing_database(self):
        root = self.home / "root"
        self.assertIsNone(opencodesession.saved_id(root, "oc-a", "/w"))
        self.db()
        self.assertTrue(opencodesession.save_id(root, "oc-a", SID, "/w"))
        self.assertEqual(opencodesession.saved_id(root, "oc-a", "/w"), SID)
        self.assertIsNone(opencodesession.saved_id(root, "oc-a", "/other"))
        (root / ".umwayi" / "opencode" / "oc-a.db").unlink()
        self.assertIsNone(opencodesession.saved_id(root, "oc-a", "/w"))

    def test_a_bad_id_or_name_is_refused(self):
        root = self.home / "root"
        for bad in (SID + "\n", "x", "ses_", "../ses_abcdefgh1234"):
            self.assertFalse(opencodesession.save_id(root, "oc-a", bad, "/w"), repr(bad))
        self.assertIsNone(opencodesession.db_path(root, "../x"))
        self.assertTrue(opencodesession.db_path(root, "oc-a").endswith("/.umwayi/opencode/oc-a.db"))

    def test_the_run_loads_the_saved_session_and_keeps_the_id_it_used(self):
        root = self.home / "root"
        self.db()
        opencodesession.save_id(root, "oc-a", SID, "/w")
        seen = {}

        class FakeRun:
            sid = "ses_new0123456789abcdefgh"
            catalog_notes = catalog_facts = []

            def __init__(self, *a, **kw):
                seen.update(kw)

            def run(self):
                return ("done", "end_turn")

        me = SimpleNamespace(agent=SimpleNamespace(name="oc-a", workdir="/w", model="m", provider="opencode", platform="opencode"), mode=None, root=root, out=None, _permission=None,
                             _tick=None, _opencode_ready=None, prompt="p", proc=mock.Mock(), _track=lambda: None,
                             _end_line=lambda r: None, _end=lambda code: ("ended", code))
        me.proc.wait.return_value = 0
        with mock.patch.object(acp, "Run", FakeRun):
            self.assertEqual(agents._Run._acp_run(me), ("ended", 0))
        self.assertEqual(seen["load_id"], SID)
        self.assertEqual(json.loads((root / ".umwayi/sessions/oc-a.opencode.json").read_text())["id"], FakeRun.sid)

    def test_a_planted_opencode_db_of_the_environment_is_still_never_passed(self):
        env = agents.opencode_env({"HOME": "/h", "OPENCODE_DB": "/evil"}, "{}")
        self.assertNotIn("OPENCODE_DB", env)


class StoreTests(Base):
    def test_a_killed_slice_keeps_the_last_run_and_a_new_slice_restores_it(self):
        db = self.db(rows=3)
        opencodesession.save_id(self.home / "root", "oc-a", SID, "/w")
        seen = {}
        self.assertGreaterEqual(sessionstore.save_changed(self.store, self.home, seen, self.lines.append), 2)
        saved = [x for x in self.lines if x.startswith("Session store")]
        self.assertEqual(len(saved), 1, saved)  # G-0613: one summary line per pass; only the KB depends on the file size
        self.assertRegex(saved[0], r"^Session store: 2 unit\(s\) changed, 0 unchanged and skipped, \d+ KB\.$")
        self.assertEqual(sessionstore.save_changed(self.store, self.home, seen, self.lines.append), 0, "nothing changed, nothing copied")
        db_con = sqlite3.connect(db)
        db_con.execute("INSERT INTO session VALUES ('after the second run')")
        db_con.commit()
        db_con.close()
        self.assertEqual(sessionstore.save_changed(self.store, self.home, seen, self.lines.append), 1)
        new_home = self.base / "home2"  # the slice is killed: the container and its disk are gone
        out = []
        self.assertEqual(sessionstore.restore(self.store, new_home, out=out.append), 1)
        self.assertRegex(out[0], r"^Session store: restored 1 agents \(\d+ KB\)\.$")
        got = sqlite3.connect(new_home / "root/.umwayi/opencode/oc-a.db").execute("SELECT count(*) FROM session").fetchone()[0]
        self.assertEqual(got, 4)
        self.assertEqual(oct((new_home / "root/.umwayi/opencode/oc-a.db").stat().st_mode & 0o777), "0o600")
        self.assertEqual(opencodesession.saved_id(new_home / "root", "oc-a", "/w"), SID)

    def test_an_old_snapshot_restore_does_not_overwrite_the_store(self):
        sess = self.home / ".codex" / "sessions" / "a.jsonl"
        sess.parent.mkdir(parents=True)
        sess.write_text("old")
        n = snapshot.save(self.home, self.store)
        self.assertIsNotNone(n)
        sess.write_text("newer turn")
        sessionstore.save_changed(self.store, self.home, {}, lambda s: None)
        fresh = self.base / "fresh"
        self.assertEqual(snapshot.restore(self.store, fresh), n)
        self.assertEqual((fresh / ".codex/sessions/a.jsonl").read_text(), "old")  # the snapshot is the old state
        sessionstore.restore(self.store, fresh, out=lambda s: None)
        self.assertEqual((fresh / ".codex/sessions/a.jsonl").read_text(), "newer turn")

    def test_a_snapshot_never_holds_the_opencode_databases(self):
        self.db()
        n = snapshot.save(self.home, self.store)
        import tarfile
        with tarfile.open(snapshot._paths(self.store, n)[0]) as t:
            self.assertFalse([m.name for m in t.getmembers() if ".umwayi/opencode" in m.name and m.name.endswith(".db")])

    def test_a_database_with_a_credential_row_is_refused_and_one_without_rows_is_kept(self):
        for table in ("credential", "account", "control_account"):
            bad = self.db(name="bad", table=table, rows=1)
            out = []
            sessionstore.save_changed(self.store, self.home, {}, out.append)
            self.assertIn("Session store: bad not saved (it holds a sign in table with rows).", out, table)
            self.assertFalse((self.store / "sessions/root/.umwayi/opencode/bad.db").exists())
            bad.unlink()
        self.db(name="ok", table="credential", rows=0)
        sessionstore.save_changed(self.store, self.home, {}, lambda s: None)
        self.assertTrue((self.store / "sessions/root/.umwayi/opencode/ok.db").exists())

    def test_the_caps_hold(self):
        self.db(name="big", rows=200)
        with mock.patch.object(sessionstore, "DB_CAP", 1000):
            sessionstore.save_changed(self.store, self.home, {}, lambda s: None)
        self.assertFalse((self.store / "sessions/root/.umwayi/opencode/big.db").exists(), "a database over its cap is not kept")
        tree = self.home / ".codex" / "sessions"
        tree.mkdir(parents=True)
        (tree / "a").write_bytes(b"x" * 600)
        with mock.patch.object(sessionstore, "UNIT_CAP", 500):
            sessionstore.save_changed(self.store, self.home, {}, lambda s: None, force=True)
        self.assertFalse((self.store / "sessions/home/.codex/sessions/a").exists(), "a folder over its cap is not kept")
        for i in range(3):
            (tree / f"f{i}").write_bytes(b"y" * 300)
            os.utime(tree / f"f{i}", (1000 + i, 1000 + i))
        with mock.patch.object(sessionstore, "TOTAL_CAP", 700):
            sessionstore.save_changed(self.store, self.home, {}, lambda s: None, force=True)
        left = sorted(p.name for p in (self.store / "sessions/home/.codex/sessions").glob("f*"))
        self.assertLess(len(left), 3, "the oldest files go first")
        self.assertNotIn("f0", left)


class LedgerTests(Base):
    def test_the_ledger_keeps_five_facts_in_8_kb_and_a_scrubbed_short_gist(self):
        root = self.home / "root"
        for i in range(8):
            self.assertTrue(sessionledger.note(root, "u-muse", "judge", f"verdict accept {i}", gist="x" * 400, day="2026-12-22"))
        have = sessionledger.read(root, "u-muse")
        self.assertEqual(len(have["facts"]), 5)
        self.assertLessEqual(len(have["facts"][0]["gist"]), 120)
        path = root / ".umwayi/sessions/u-muse.ledger.json"
        self.assertLessEqual(path.stat().st_size, 8 * 1024)
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        self.assertFalse(sessionledger.note(root, "u-muse", "judge", "Bad Fact!"))
        self.assertFalse(sessionledger.note(root, "../x", "judge", "verdict accept"))

    def test_a_new_session_gets_the_ledger_in_front_and_a_resumed_one_does_not(self):
        root = self.home / "root"
        sessionledger.note(root, "u-muse", "judge", "verdict reject", day="2026-12-22")
        agent = SimpleNamespace(name="u-muse", platform="muse", model=None)
        out = orient.for_start(root, agent, None, "THE PROMPT", environ={})[0]
        self.assertIn("Ledger of this agent", out)
        self.assertIn("- verdict reject", out)
        self.assertTrue(out.endswith("THE PROMPT"))
        resumed = SimpleNamespace(resume=True, reason=None, given=None)
        self.assertNotIn("Ledger of this agent", orient.for_start(root, agent, resumed, "THE PROMPT", environ={"UMWAYI_ORIENT": "1"})[0])

    def test_a_ledger_file_is_no_session_record(self):
        from umwayi import helpersession
        root = self.home / "root"
        sessionledger.note(root, "u-muse", "judge", "verdict accept")
        opencodesession.save_id(root, "u-muse", SID, "/w")
        self.assertEqual(helpersession.records_in_mode(root, {}), 0)


if __name__ == "__main__":
    unittest.main()
