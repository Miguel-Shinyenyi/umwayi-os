"""G-0336: the guide's eight points on PR 508 (G-0327 of the channel). Fakes only: no network, no model call, no helper.

1. A malformed seat state never raises out of the seat code. 2. A seat fault is said, and the slice summary counts the seat
lines. 3 and 8. Docs. 4. The seed names the reason words of what it skipped. 5. The state folder's secrets are counted and
not copied. 6 and 7. Two sections of docs/builder-seats.md."""
import collections
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import driver, seed  # noqa: E402
from umwayi import routeswitch as rsw  # noqa: E402
from umwayi import seats  # noqa: E402

import tests.test_deploy_driver as td  # noqa: E402

BY = {"muse": "u-muse-build", "opencode": "u-opencode-build"}


def put_state(root, raw: bytes) -> None:
    path = Path(root) / rsw.STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


class CorruptStateTests(unittest.TestCase):
    """Point 1: a corrupt or odd state never raises out of builder_choice or builder_limited."""

    FILES = {
        "not json": b"{not json",
        "a list": b"[1, 2, 3]",
        "seats of the wrong type": b'{"seats": 5}',
        "seats too short": b'{"seats": ["claude-code"]}',
        "an unknown key": b'{"seats": ["claude-code", null, null], "extra": 1}',
        "a huge value": b'{"seats": ["claude-code", "' + b"x" * (rsw.MAX_STATE + 10) + b'", null]}',
        "empty": b"",
    }

    SHAPES = {
        "ok but no seats key": {"ok": True},
        "seats is a number": {"ok": True, "seats": 5, "used_up": {}, "switches": []},
        "seats is empty": {"ok": True, "seats": [], "used_up": {}, "switches": []},
        "seats is a string": {"ok": True, "seats": "xyz", "used_up": {}, "switches": []},
        "seats holds a big int": {"ok": True, "seats": [10 ** 400, None, None], "used_up": {}, "switches": []},
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def both(self):
        got = seats.builder_choice(self.root, "u-muse-build", "muse", BY, 1000, may_see=lambda n: True)
        lim = seats.builder_limited(self.root, "muse", 1000)
        self.assertEqual(got["agent"], "u-muse-build")
        self.assertIsInstance(lim, dict)
        self.assertIn("line", lim)
        return got, lim

    def test_each_corrupt_state_file_gives_the_builder_as_named(self):
        for name, raw in self.FILES.items():
            with self.subTest(name):
                put_state(self.root, raw)
                got, _lim = self.both()
                self.assertIsInstance(got["line"], str)
                self.assertTrue(got["line"].startswith("Seat "))

    def test_a_state_file_that_is_a_folder_does_not_raise(self):
        (Path(self.root) / rsw.STATE_FILE).mkdir(parents=True)
        self.both()

    def test_each_odd_shape_from_the_reader_does_not_raise(self):
        for name, shape in self.SHAPES.items():
            with self.subTest(name), mock.patch.object(rsw, "read_state", return_value=shape):
                got, lim = self.both()
                self.assertTrue(got["line"] is None or got["line"].startswith("Seat "))

    def test_a_reader_that_raises_gives_the_fixed_lines(self):
        for exc in (RuntimeError("x"), KeyError("seats"), IndexError("i"), TypeError("t"), OverflowError("o")):
            with self.subTest(type(exc).__name__), mock.patch.object(rsw, "read_state", side_effect=exc):
                got = seats.builder_choice(self.root, "u-muse-build", "muse", BY, 1000, may_see=lambda n: True)
                lim = seats.builder_limited(self.root, "muse", 1000)
                self.assertEqual(got["agent"], "u-muse-build")
                self.assertRegex(got["line"], r"^Seat \S+: the seat state could not be used.* \(%s\)\.$" % type(exc).__name__)
                self.assertRegex(lim["line"], r"^Seat \S+: a usage limit could not be recorded.* \(%s\)\.$" % type(exc).__name__)

    def test_a_fault_inside_the_choice_is_caught_whatever_it_is(self):
        with mock.patch.object(seats, "helper_for", side_effect=ValueError("v")):
            with mock.patch.object(rsw, "read_state", return_value={"ok": True, "seats": ["claude-code", "muse", None],
                                                                    "used_up": {}, "switches": []}):
                got = seats.builder_choice(self.root, "u-muse-build", "muse", BY, 1000, may_see=lambda n: True)
        self.assertEqual(got["agent"], "u-muse-build")
        self.assertRegex(got["line"], r"^Seat \S+: the seat state could not be used.* \(ValueError\)\.$")

    def test_the_fault_lines_carry_no_value(self):
        for template in (seats.LINE_BUILDER_FAULT, seats.LINE_BUILDER_LIMIT_FAULT, seats.LINE_ROW_FAULT):
            line = seats.fault_line(template, "2", KeyError("/private/secret/path"))  # G-0328 point 3: the class, never the text
            self.assertNotIn("secret", line)
            self.assertNotRegex(line, r"[%{]")
            self.assertLess(len(line), 160)


class RefusedSwapLineTests(unittest.TestCase):
    """Point 6: the line printed in docs/builder-seats.md is the line the code makes."""

    def test_the_documented_refusal_line_is_the_real_one(self):
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(seats, "helper_for", return_value={"helper": "opencode", "line": None}):
            got = seats.builder_choice(root, "u-muse-build", "muse", BY, 1000, may_see=lambda n: False)
        self.assertEqual(got["agent"], "u-muse-build")
        text = (REPO / "docs" / "builder-seats.md").read_text(encoding="utf-8")
        self.assertIn("## A refused swap", text)
        self.assertIn(got["line"], text)

    def test_the_open_decision_names_the_owner_the_recommendation_and_the_task(self):
        text = (REPO / "docs" / "builder-seats.md").read_text(encoding="utf-8")
        section = text[text.index("## Open decisions"):]
        for word in ("Q-0905", "owner", "recommendation", "usage limit", "units"):
            self.assertIn(word, section)


class SeatSummaryTests(td.Case):
    """Point 2: the slice summary counts the seat lines of the loops."""

    def feed(self, d, lines):
        proc = SimpleNamespace(stdout=iter(line + "\n" for line in lines))
        tail = collections.deque(maxlen=driver.KEPT_LINES)
        d._read(proc, tail)

    def test_seat_lines_are_counted_and_printed_at_the_end(self):
        d = self.driver()
        stamp = "2026-12-18T14:57:09Z "
        fault = seats.fault_line(seats.LINE_BUILDER_FAULT, "2", KeyError("k"))
        self.feed(d, [stamp + fault, stamp + fault, "other output",
                      stamp + seats.LINE_BUILDER_DATA % (2, "opencode")])
        before = len(self.out)
        d.seat_summary()
        said = self.out[before:]
        self.assertEqual(said[0], "Project " + d.p.id + ": 3 seat lines in this slice, 2 different:")
        self.assertIn("Project " + d.p.id + ":   x2 " + fault, said)
        self.assertIn("Project " + d.p.id + ": Seat faults: 2", said)  # G-0328 point 3
        self.assertIn("Project " + d.p.id + ":   x1 " + seats.LINE_BUILDER_DATA % (2, "opencode"), said)

    def test_no_seat_line_prints_nothing(self):
        d = self.driver()
        self.feed(d, ["a line", "Seats are mentioned but this is no seat line"])
        before = len(self.out)
        d.seat_summary()
        self.assertEqual(self.out[before:], [])

    def test_different_lines_are_capped(self):
        d = self.driver()
        self.feed(d, ["Seat %d: line number %d" % (i, i) for i in range(driver.MAX_SEAT_LINES + 30)])
        self.assertEqual(len(d.seat_counts), driver.MAX_SEAT_LINES)
        before = len(self.out)
        d.seat_summary()
        self.assertEqual(len(self.out[before:]), 1 + driver.SEAT_SHOWN)

    def test_the_summary_is_called_after_the_slice(self):
        text = (REPO / "deploy" / "driver.py").read_text(encoding="utf-8")
        self.assertLess(text.index("result = self.slice()"), text.index("self.seat_summary)"))  # G-0703: `self._timed("seats", self.seat_summary)`
        self.assertLess(text.index("self.seat_summary)"), text.index("self.review_wait)"))


class SeedReasonTests(unittest.TestCase):
    """Point 4: the seed output names the reason words of what it skipped, counts only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.lines = []

    def test_apply_names_symlink_and_kind_counts(self):
        store, home = self.base / "store", self.base / "home"
        seed_dir = store / seed.SEED_DIR
        seed_dir.mkdir(parents=True)
        home.mkdir()
        (seed_dir / "queue.md").write_text("q\n")
        os.symlink(seed_dir / "queue.md", seed_dir / "link.md")
        os.symlink(seed_dir / "queue.md", seed_dir / "link2.md")
        os.mkfifo(seed_dir / "pipe")
        got = seed.apply(store, home, None, None, self.lines.append, "self")
        self.assertEqual(got, {"staged": 1, "refused": 3})
        self.assertEqual(self.lines[0], "project self: seed staged, 1 files, refused 3. By reason: symlink 2, kind 1.")

    def test_apply_with_nothing_refused_adds_no_reason_text(self):
        store, home = self.base / "store", self.base / "home"
        seed_dir = store / seed.SEED_DIR
        seed_dir.mkdir(parents=True)
        home.mkdir()
        (seed_dir / "queue.md").write_text("q\n")
        seed.apply(store, home, None, None, self.lines.append, "self")
        self.assertEqual(self.lines[0], "project self: seed staged, 1 files, none refused.")

    def test_place_names_exists_and_kind(self):
        home, root = self.base / "home", self.base / "root"
        stage = home / seed.STAGE_DIR
        stage.mkdir(parents=True)
        root.mkdir()
        (stage / "queue.md").write_text("new\n")
        (stage / "agents.yaml").write_text("new\n")
        (root / "agents.yaml").write_text("old\n")
        os.mkfifo(stage / "pipe")
        got = seed.place(home, root, self.lines.append, "self")
        self.assertEqual(got, {"placed": 1, "skipped": 2})
        self.assertEqual(self.lines[0], "project self: seeded 1 files, skipped 2 that already exist. By reason: kind 1, exists 1.")

    def test_no_name_is_printed(self):
        store, home = self.base / "store", self.base / "home"
        seed_dir = store / seed.SEED_DIR
        seed_dir.mkdir(parents=True)
        home.mkdir()
        os.mkfifo(seed_dir / "secret-name-pipe")
        seed.apply(store, home, None, None, self.lines.append, "self")
        self.assertNotIn("secret-name-pipe", "\n".join(self.lines))

    def test_by_reason_is_in_a_fixed_order_and_skips_zero(self):
        self.assertEqual(seed.by_reason({"exists": 2, "symlink": 1, "kind": 0}), " By reason: symlink 1, exists 2.")
        self.assertEqual(seed.by_reason({}), "")


class StateSecretTests(unittest.TestCase):
    """Point 5: in `--with-state`, sockets, pids, locks, backups and anything named token or auth are counted, not copied."""

    PATTERNS = {
        "socket": "run.sock", "pid": "daemon.pid", "lock": "queue.lock", "tmp": "x.tmp", "token_suffix": "notify.token",
        "token_word": "my-Token-file.txt", "auth_word": "oauth.json", "secret_word": "Secret_notes.md",
        "key_word": "api_key.txt", "key_upper": "KEYS.json", "credential_word": "credentials.json",
        "password_word": "password.txt", "backup_folder": "backup/old.md", "secret_folder": "tokens/a.md",
        "auth_folder": "auth/b.md", "nested_secret_folder": "deep/keys/c.md",
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi").mkdir()
        (self.root / ".umwayi" / "state.json").write_text("{}\n")  # an ordinary file that does travel

    def planned(self, rel):
        path = self.root / ".umwayi" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")
        return seed.plan(self.root, "queue.md", with_state=True)

    def test_an_ordinary_state_file_is_copied(self):
        got = seed.plan(self.root, "queue.md", with_state=True)
        self.assertIn(".umwayi/state.json", [rel for rel, _ in got["files"]])
        self.assertEqual(got["left_out"], 0)

    def test_without_the_flag_the_state_folder_is_not_looked_at(self):
        (self.root / ".umwayi" / "run.sock").write_text("x")
        got = seed.plan(self.root, "queue.md", with_state=False)
        self.assertEqual((got["files"], got["left_out"]), ([], 0))


def _make(rel):
    def test(self):
        got = self.planned(rel)
        names = [name for name, _ in got["files"]]
        self.assertFalse([n for n in names if n != ".umwayi/state.json"], names)
        self.assertEqual(got["refused"], [])
        self.assertEqual(got["left_out"], 1)
    return test


for _key, _rel in StateSecretTests.PATTERNS.items():
    setattr(StateSecretTests, "test_left_out_and_counted_" + _key, _make(_rel))


class DocsTests(unittest.TestCase):
    def test_the_volume_section_names_who_can_read_it_and_what_was_not_verified(self):
        text = (REPO / "docs" / "modal-seed-and-sync.md").read_text(encoding="utf-8")
        section = text[text.index("## Who can read the project Volume"):text.index("## The sync, proposed")]
        for word in ("never mounts", "docs/multi-user-linux-model.md", "workspace", "could not", "set_flag", "shell_project"):
            self.assertIn(word, section)

    def test_the_known_limit_and_status_part_exist_and_say_unverified(self):
        status = (REPO / "docs-parts" / "status-log" / "G-0336-guide-points-508.md").read_text(encoding="utf-8")
        self.assertRegex(status, r"(?m)^pr: ")
        self.assertIn("UNVERIFIED", status)
        self.assertIn("renumbers", status)
        limits = (REPO / "docs-parts" / "known-limits" / "G-0336-guide-points-508.md").read_text(encoding="utf-8")
        # the parent renumbers limits parts at every merge, so only the header line is pinned, not its value
        self.assertRegex(limits, r"(?m)^number: [0-9]+$")


if __name__ == "__main__":
    unittest.main()
