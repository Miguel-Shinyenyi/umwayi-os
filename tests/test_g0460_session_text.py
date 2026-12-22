"""G-0460 (guide point 5): the session store copies message text as it is and refuses only a credential or account row.
The test documents what the real code does. Fakes and temp folders only."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from deploy import sessionstore


def planted() -> str:
    return "sk" + "-" + "x" * 20


class SessionText(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.home, self.store = base / "home", base / "volume"
        self.folder = self.home / "root" / ".umwayi" / "opencode"
        self.folder.mkdir(parents=True)
        self.store.mkdir()
        self.lines = []

    def db(self, name, table, text):
        p = self.folder / f"{name}.db"
        con = sqlite3.connect(p)
        con.execute(f"CREATE TABLE {table} (body TEXT)")
        con.execute(f"INSERT INTO {table} VALUES (?)", (text,))
        con.commit()
        con.close()
        return p

    def kept(self, name):
        return self.store / sessionstore.STORE / "root" / ".umwayi" / "opencode" / f"{name}.db"

    def test_message_text_with_a_token_is_kept_as_is(self):
        token = planted()
        self.db("oc-a", "message", f"please use {token} for the call")
        saved = sessionstore.save_changed(self.store, self.home, {}, out=self.lines.append, force=True)
        self.assertEqual(saved, 1)
        copy = self.kept("oc-a")
        self.assertTrue(copy.is_file())
        con = sqlite3.connect(copy)
        rows = [r[0] for r in con.execute("SELECT body FROM message")]
        con.close()
        self.assertEqual(rows, [f"please use {token} for the call"])
        self.assertIn(token.encode(), copy.read_bytes())
        self.assertFalse(any(token in line for line in self.lines))

    def test_a_credential_row_is_refused(self):
        for table in ("credential", "account", "control_account"):
            with self.subTest(table=table):
                self.db("oc-b", table, "owner")
                saved = sessionstore.save_changed(self.store, self.home, {}, out=self.lines.append, force=True)
                self.assertEqual(saved, 0)
                self.assertFalse(self.kept("oc-b").exists())
                self.assertIn(sessionstore.LINE_REFUSED % "oc-b", self.lines)
                (self.folder / "oc-b.db").unlink()
                self.lines.clear()


if __name__ == "__main__":
    unittest.main()
