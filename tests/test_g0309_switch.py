"""G-0309: the seven points on the helper switch (PR 492). Fakes only, no CLI is started.

1 an unknown stop is shown first and swaps only on a repeat; 2 one writer at a time; 3 a code map failure is a fixed
line and an empty seat; 4 a task with user text never seats a route the data rule refuses; 5 one test per key shape
and one for a key split across lines; 6 the notes cap at exactly 8 KiB; 7 nothing imports routeswitch yet.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import routeswitch as rsw  # noqa: E402

NOW = 1_800_000_000


def make_root(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0309-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def accept(root, *names):
    from tests.test_g0304_switch import accept as _accept
    _accept(root, *names)


class UnknownStopTests(unittest.TestCase):
    def seated(self, root):
        rsw.fill_seats(root, NOW)
        return rsw.read_state(root)["seats"]

    def test_the_first_unknown_stop_is_shown_to_the_owner_and_swaps_nothing(self):
        root = make_root(self)
        self.seated(root)
        out = rsw.on_run_end(root, 1, 2, "usage: bad flag --nope", NOW)
        self.assertIsNone(out["switch"])
        self.assertEqual(out["line"], rsw.LINE_UNKNOWN % (1, "opencode", 2))
        self.assertEqual(out["unknown"], {"seat": 1, "helper": "opencode", "code": 2, "count": 1})
        state = rsw.read_state(root)
        self.assertEqual(state["seats"], ["claude-code", "opencode", "muse"])
        self.assertEqual(state["strikes"], {"opencode": 1})
        self.assertEqual(state["used_up"], {})

    def test_the_second_unknown_stop_in_a_row_swaps_and_forgets_the_strike(self):
        root = make_root(self)
        accept(root, "amp")
        self.seated(root)
        rsw.on_run_end(root, 1, 2, "crash", NOW)
        out = rsw.on_run_end(root, 1, 2, "crash", NOW + 10)
        self.assertEqual(out["switch"]["kind"], "unknown")
        self.assertEqual(out["switch"]["to"], "amp")
        state = rsw.read_state(root)
        self.assertEqual(state["strikes"], {})
        self.assertEqual(state["used_up"], {"opencode": NOW + 10 + rsw.DEFAULT_RESET_S})

    def test_a_known_limit_message_swaps_at_once_whatever_the_strikes(self):
        root = make_root(self)
        accept(root, "amp")
        self.seated(root)
        rsw.on_run_end(root, 1, 2, "crash", NOW)
        out = rsw.on_run_end(root, 1, 1, "Error: rate limit reached", NOW + 1)
        self.assertEqual(out["switch"]["kind"], "known")
        self.assertEqual(rsw.read_state(root)["strikes"], {})

    def test_a_clean_run_between_two_unknown_stops_forgets_the_first(self):
        root = make_root(self)
        self.seated(root)
        rsw.on_run_end(root, 1, 2, "crash", NOW)
        self.assertEqual(rsw.on_run_end(root, 1, 0, "", NOW + 1), {"line": None, "switch": None})
        self.assertEqual(rsw.read_state(root)["strikes"], {})
        again = rsw.on_run_end(root, 1, 2, "crash", NOW + 2)
        self.assertIsNone(again["switch"])  # shown again, not swapped

    def test_two_helpers_keep_their_own_strikes(self):
        root = make_root(self)
        self.seated(root)
        rsw.on_run_end(root, 1, 2, "crash", NOW)
        out = rsw.on_run_end(root, 2, 2, "crash", NOW)
        self.assertIsNone(out["switch"])
        self.assertEqual(rsw.read_state(root)["strikes"], {"opencode": 1, "muse": 1})

    def test_claude_code_never_collects_a_strike(self):
        root = make_root(self)
        self.seated(root)
        self.assertEqual(rsw.on_run_end(root, 0, 2, "crash", NOW), {"line": None, "switch": None})
        self.assertEqual(rsw.read_state(root)["strikes"], {})

    def test_a_planted_key_in_the_message_reaches_neither_the_line_nor_the_file(self):
        root = make_root(self)
        self.seated(root)
        key = "sk-" + "planted" + "0123456789abcdef"
        out = rsw.on_run_end(root, 1, 2, "fail " + key, NOW)
        self.assertNotIn(key, json.dumps(out))
        self.assertNotIn(key, (root / rsw.STATE_FILE).read_text(encoding="utf-8"))

    def test_a_bad_strikes_entry_makes_the_file_bad(self):
        root = make_root(self)
        (root / ".umwayi").mkdir()
        for bad in ('{"strikes": {"opencode": "one"}}', '{"strikes": []}', '{"strikes": {"Bad Name": 1}}',
                    '{"strikes": {"opencode": 0}}'):
            with self.subTest(bad=bad):
                (root / rsw.STATE_FILE).write_text(bad, encoding="utf-8")
                self.assertFalse(rsw.read_state(root)["ok"])


class LockTests(unittest.TestCase):
    def seed_switches(self, root, count):
        state = rsw.read_state(root)
        state["switches"] = [{"n": i + 1, "seat": 1, "from": "opencode", "to": "muse", "when": NOW, "kind": "known",
                              "answers": []} for i in range(count)]
        rsw.write_state(root, state)

    def test_a_second_writer_waits_for_the_first(self):
        root = make_root(self)
        self.seed_switches(root, 1)
        done = []
        with rsw.held(root):
            t = threading.Thread(target=lambda: done.append(rsw.answer(root, 1, "user", True, NOW)))
            t.start()
            time.sleep(0.4)
            self.assertTrue(t.is_alive(), "the second writer did not wait for the lock")
            self.assertEqual(done, [])
        t.join(10)
        self.assertEqual(done, [{"ok": True}])
        self.assertEqual(len(rsw.read_state(root)["switches"][0]["answers"]), 1)

    def test_a_writer_that_cannot_get_the_lock_changes_nothing_and_says_so(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        before = (root / rsw.STATE_FILE).read_bytes()
        out = []
        with mock.patch.object(rsw, "LOCK_WAIT_S", 0.2), rsw.held(root):
            t = threading.Thread(target=lambda: out.append(rsw.on_run_end(root, 1, 1, "rate limit", NOW)))
            t.start()
            t.join(10)
        self.assertEqual(out, [{"line": rsw.LINE_BUSY, "switch": None}])
        self.assertEqual((root / rsw.STATE_FILE).read_bytes(), before)

    def test_eight_processes_answering_at_once_lose_no_record(self):
        root = make_root(self)
        self.seed_switches(root, 8)
        code = ("import sys; sys.path.insert(0, %r); from pathlib import Path; from umwayi import routeswitch as r;"
                "print(r.answer(Path(%r), int(sys.argv[1]), 'user', True, %d)['ok'])" % (str(REPO), str(root), NOW))
        procs = [subprocess.Popen([sys.executable, "-c", code, str(i + 1)], stdout=subprocess.PIPE, text=True)
                 for i in range(8)]
        outs = [p.communicate(timeout=60)[0].strip() for p in procs]
        self.assertEqual(outs, ["True"] * 8)
        got = [len(s["answers"]) for s in rsw.read_state(root)["switches"]]
        self.assertEqual(got, [1] * 8, "a switch record was lost")


class HandoverFailureTests(unittest.TestCase):
    def test_a_code_map_that_cannot_be_built_is_a_fixed_line_and_no_slice(self):
        root = make_root(self)
        with mock.patch("umwayi.codemap.build", side_effect=RuntimeError("boom secret detail")):
            got = rsw.handover_notes(root, "G-0001-T-01", "opencode", ["umwayi/a.py"])
        self.assertFalse(got["ok"])
        self.assertEqual(got["line"], rsw.LINE_MAP_FAILED)
        self.assertEqual((got["slice"], got["notes"]), ("", ""))
        self.assertNotIn("boom", json.dumps(got))

    def test_a_slice_that_fails_is_the_same_fixed_line(self):
        root = make_root(self)
        with mock.patch("umwayi.codeslice.slice_text", side_effect=ValueError("bad record")):
            got = rsw.handover_notes(root, "G-0001-T-01", "opencode", ["umwayi/a.py"], record={"files": {}})
        self.assertEqual((got["ok"], got["line"]), (False, rsw.LINE_MAP_FAILED))

    def test_handover_leaves_the_seat_empty_when_the_map_fails(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        with mock.patch("umwayi.codemap.build", side_effect=OSError("disk")):
            got = rsw.handover(root, 1, "G-0001-T-01", "opencode", ["umwayi/a.py"])
        self.assertTrue(got["seat_empty"])
        self.assertEqual(rsw.read_state(root)["seats"], ["claude-code", None, "muse"])

    def test_handover_keeps_the_seat_when_the_map_is_good(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        got = rsw.handover(root, 1, "G-0001-T-01", "opencode", ["umwayi/a.py"], record={"files": {}})
        self.assertTrue(got["ok"])
        self.assertFalse(got["seat_empty"])
        self.assertEqual(rsw.read_state(root)["seats"], ["claude-code", "opencode", "muse"])


class UserTextTests(unittest.TestCase):
    def test_a_task_with_user_text_and_no_rule_seats_nobody_but_claude_code(self):
        root = make_root(self)
        accept(root, "amp")
        state = rsw.fill_seats(root, NOW, user_text=True)
        self.assertEqual(state["seats"], ["claude-code", None, None])

    def test_a_task_with_user_text_seats_only_helpers_the_rule_allows(self):
        root = make_root(self)
        accept(root, "amp")  # a free route, flagged out by the rule below like Muse today
        rule = lambda helper: helper == "opencode"  # noqa: E731
        state = rsw.fill_seats(root, NOW, user_text=True, may_see=rule)
        self.assertEqual(state["seats"], ["claude-code", "opencode", None])
        for seated in state["seats"][1:]:
            self.assertNotIn(seated, ("muse", "amp"))

    def test_a_rule_that_raises_seats_nobody(self):
        root = make_root(self)
        def broken(_helper):
            raise RuntimeError("no data")
        state = rsw.fill_seats(root, NOW, user_text=True, may_see=broken)
        self.assertEqual(state["seats"], ["claude-code", None, None])

    def test_a_rule_must_answer_true_exactly(self):
        root = make_root(self)
        state = rsw.fill_seats(root, NOW, user_text=True, may_see=lambda _h: "yes")
        self.assertEqual(state["seats"], ["claude-code", None, None])

    def test_a_task_without_user_text_seats_the_whole_pool_as_before(self):
        root = make_root(self)
        accept(root, "amp")
        self.assertEqual(rsw.fill_seats(root, NOW)["seats"], ["claude-code", "opencode", "muse"])

    def test_a_seated_free_route_leaves_its_seat_for_a_user_text_task(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)  # opencode and muse sit
        state = rsw.fill_seats(root, NOW, user_text=True, may_see=lambda h: h == "opencode")
        self.assertEqual(state["seats"], ["claude-code", "opencode", None])

    def test_a_swap_on_a_user_text_task_never_picks_a_refused_route(self):
        root = make_root(self)
        accept(root, "amp")
        rsw.fill_seats(root, NOW, user_text=True, may_see=lambda h: h in ("opencode", "muse"))
        out = rsw.on_run_end(root, 1, 1, "rate limit", NOW, user_text=True, may_see=lambda h: h == "opencode")
        self.assertEqual(out["switch"]["from"], "opencode")
        self.assertIsNone(out["switch"]["to"])  # muse and amp are fresh but refused
        self.assertIn("no fresh helper is left", out["line"])

    def test_the_real_data_rule_keeps_every_route_out_of_a_root_it_cannot_read(self):
        from deploy import accountwire
        root = make_root(self)
        accept(root, "amp")
        state = rsw.fill_seats(root, NOW, user_text=True, may_see=lambda h: accountwire.reads_user_text(root, h))
        self.assertEqual(state["seats"], ["claude-code", None, None])  # no agents file: it fails closed


SHAPES = {  # every shape of the _SECRET list, built from pieces so no literal key sits in this file
    "sk": "sk-" + "a1B2c3D4" * 2,
    "ghp": "ghp" + "_" + "a1B2c3D4",
    "ghs": "ghs" + "_" + "a1B2c3D4",
    "github_pat": "github" + "_pat_" + "a1B2c3",
    "aws": "AKIA" + "A1B2C3D4",
    "block": "-" * 5 + "BEGIN" + " PRIVATE KEY" + "-" * 5,
    "google": "GOCSPX" + "-" + "a1B2c3",
}


class KeyShapeTests(unittest.TestCase):
    def notes(self, root, text):
        folder = root / rsw.NOTES_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "G-0001-T-01.md").write_text(text, encoding="utf-8")

    def handed(self, root):
        return rsw.handover_notes(root, "G-0001-T-01", "opencode", ["umwayi/a.py"], record={"files": {}})

    def test_every_shape_of_the_list_refuses_the_notes_whole(self):
        self.assertEqual(len(SHAPES), 7)
        for name, shape in SHAPES.items():
            with self.subTest(shape=name):
                root = make_root(self)
                self.notes(root, "Done: part one.\nKey for the test: %s\nLeft: part two." % shape)
                got = self.handed(root)
                self.assertEqual(got["line"], rsw.LINE_REFUSED_NOTES)
                self.assertEqual(got["notes"], "")

    def test_notes_with_no_shape_pass(self):
        root = make_root(self)
        self.notes(root, "Done: part one. Left: the test for part two, then the docs.\nThe disk was 80 percent full.")
        got = self.handed(root)
        self.assertEqual(got["notes"].startswith("Done: part one."), True)

    def test_prose_that_names_a_key_prefix_and_then_words_is_refused_on_purpose(self):
        # joining the lines makes "gh" + "p_" + words look like a key: the safe side is to refuse, and the limits say so
        root = make_root(self)
        self.notes(root, "The ghp_ prefix then some words follow here.")
        self.assertEqual(self.handed(root)["line"], rsw.LINE_REFUSED_NOTES)

    def test_a_key_split_over_two_lines_is_refused(self):
        root = make_root(self)
        key = SHAPES["sk"]
        self.notes(root, "Key: %s\n%s\nend" % (key[:10], key[10:]))
        self.assertEqual(self.handed(root)["line"], rsw.LINE_REFUSED_NOTES)

    def test_a_key_split_with_spaces_or_a_backslash_is_refused(self):
        key = SHAPES["github_pat"]
        for glue in (" ", "  \n  ", " \\\n", "\\\n"):
            with self.subTest(glue=repr(glue)):
                root = make_root(self)
                self.notes(root, "x " + key[:12] + glue + key[12:] + " y")
                self.assertEqual(self.handed(root)["line"], rsw.LINE_REFUSED_NOTES)

    def test_a_split_key_helper_finds_the_shape_and_ignores_plain_prose(self):
        self.assertTrue(rsw._has_key(SHAPES["aws"][:6] + "\n" + SHAPES["aws"][6:]))
        self.assertFalse(rsw._has_key("The disk was 80 percent full after the build, so I cleaned it."))


class SizeCapTests(unittest.TestCase):
    def handed_with(self, size):
        root = make_root(self)
        folder = root / rsw.NOTES_DIR
        folder.mkdir(parents=True)
        (folder / "G-0001-T-01.md").write_bytes(b"x" * size)
        return rsw.handover_notes(root, "G-0001-T-01", "opencode", ["umwayi/a.py"], record={"files": {}})

    def test_the_cap_is_8_kib(self):
        self.assertEqual(rsw.MAX_NOTES, 8 * 1024)

    def test_exactly_8_kib_passes(self):
        got = self.handed_with(8 * 1024)
        self.assertEqual(len(got["notes"]), 8 * 1024)
        self.assertNotEqual(got["line"], rsw.LINE_REFUSED_NOTES)

    def test_8_kib_minus_one_passes(self):
        got = self.handed_with(8 * 1024 - 1)
        self.assertEqual(len(got["notes"]), 8 * 1024 - 1)

    def test_8_kib_plus_one_is_refused(self):
        got = self.handed_with(8 * 1024 + 1)
        self.assertEqual((got["notes"], got["line"]), ("", rsw.LINE_REFUSED_NOTES))


def modules_naming(folder_names, skip=("routeswitch.py",)):
    """The python files under the folders (relative to the repo) whose source names routeswitch at all."""
    found = []
    for folder in folder_names:
        for path in sorted((REPO / folder).rglob("*.py")):
            if path.name in skip or "__pycache__" in path.parts:
                continue
            if "routeswitch" in path.read_text(encoding="utf-8", errors="replace"):
                found.append(str(path.relative_to(REPO)))
    return found


class UnwiredTests(unittest.TestCase):
    """The claim 'nothing calls the switch yet' is checked, not only written (G-0309 point 7). G-0332 wired it at the seat
    and changed this test in the same pull request, on purpose."""

    def test_no_module_under_umwayi_or_deploy_names_routeswitch(self):
        self.assertTrue((REPO / "umwayi" / "routeswitch.py").is_file())
        # G-0332 wired the switch at the goal loop seat (umwayi/seats.py). Any other module naming it still fails here.
        self.assertEqual(modules_naming(("umwayi", "deploy")), ["umwayi/seats.py"])

    def test_the_scan_does_find_a_module_that_imports_it(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-unwired-")
        self.addCleanup(tmp.cleanup)
        fake = Path(tmp.name)
        (fake / "deploy").mkdir()
        (fake / "deploy" / "driver_copy.py").write_text("from umwayi import routeswitch\n", encoding="utf-8")
        with mock.patch(__name__ + ".REPO", fake):
            self.assertEqual(modules_naming(("deploy",)), ["deploy/driver_copy.py"])


if __name__ == "__main__":
    unittest.main()
