"""G-0304 PR 2: the three helper seats and the swap on a limit. Fakes only, no CLI is started."""
from __future__ import annotations

import json
import time
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import routeswitch as rsw  # noqa: E402
from umwayi import routetable  # noqa: E402

NOW = 1_800_000_000
KEY = "sk-" + "planted" + "0123456789abcdef"  # a key shape, built from pieces


def make_root(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-switch-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def accept(root, *names):
    """The owner's accept lines and a good probe record for each name."""
    folder = root / ".umwayi"
    folder.mkdir(exist_ok=True)
    (folder / "routes-accepted.txt").write_text("".join("accept %s\n" % n for n in names), encoding="utf-8")
    today = time.strftime("%Y-%m-%d", time.gmtime())  # a probe record is stamped and fresh (G-0308 point 4)
    probes = {n: routetable.stamp({"ran": True, "timed_out": False, "exit_code": 0, "when": today}, routetable.get(n))
              for n in names}
    (folder / "probes.json").write_text(json.dumps({"probes": probes}), encoding="utf-8")


class SeatTests(unittest.TestCase):
    def test_a_blank_root_seats_claude_code_and_the_first_two_of_the_pool(self):
        root = make_root(self)
        state = rsw.fill_seats(root, NOW)
        self.assertEqual(state["seats"], ["claude-code", "opencode", "muse"])

    def test_accepted_and_probed_routes_follow_the_base_pool_in_sorted_order(self):
        root = make_root(self)
        accept(root, "vibe", "amp")
        self.assertEqual(rsw.pool(root), ("opencode", "muse", "amp", "vibe"))

    def test_an_accepted_route_without_a_probe_is_not_in_the_pool(self):
        root = make_root(self)
        (root / ".umwayi").mkdir()
        (root / ".umwayi" / "routes-accepted.txt").write_text("accept codex\n", encoding="utf-8")
        self.assertNotIn("codex", rsw.pool(root))

    def test_two_helpers_are_never_seated_twice(self):
        root = make_root(self)
        accept(root, "amp")
        state = rsw.fill_seats(root, NOW)
        seated = [s for s in state["seats"] if s]
        self.assertEqual(len(seated), len(set(seated)))
        self.assertEqual(len(state["seats"]), 3)


class LimitTests(unittest.TestCase):
    def run_limit(self, root, text, code=1, seat=1, now=NOW):
        rsw.fill_seats(root, now)
        return rsw.on_run_end(root, seat, code, text, now)

    def test_each_limit_message_form_triggers_a_swap(self):
        for text in ("Error: rate limit reached", "quota exceeded for today", "Too Many Requests", "HTTP 429",
                     "You hit your usage limit", "RESOURCE_EXHAUSTED"):
            with self.subTest(text=text):
                root = make_root(self)
                out = self.run_limit(root, text)
                self.assertEqual(out["switch"]["kind"], "known")
                self.assertEqual(out["line"], "Switch: seat 1, helper opencode reached its limit, no fresh helper is left")
                self.assertIsNone(rsw.read_state(root)["seats"][1])
                self.assertEqual(out["switch"]["from"], "opencode")

    def test_the_swap_names_the_fresh_helper_and_marks_the_old_one_used_up(self):
        root = make_root(self)
        accept(root, "amp")
        rsw.fill_seats(root, NOW)
        out = rsw.on_run_end(root, 1, 1, "rate limit", NOW)
        self.assertEqual(out["line"], "Switch: seat 1, helper opencode reached its limit, helper amp takes over")
        state = rsw.read_state(root)
        self.assertEqual(state["seats"], ["claude-code", "amp", "muse"])
        self.assertEqual(state["used_up"]["opencode"], NOW + rsw.DEFAULT_RESET_S)

    def test_an_unknown_stop_is_shown_first_and_swaps_only_on_a_repeat(self):
        # G-0309 point 1 replaced the old rule that any non-zero exit swapped at once
        root = make_root(self)
        accept(root, "amp")
        rsw.fill_seats(root, NOW)
        first = rsw.on_run_end(root, 2, 3, "something nobody listed", NOW)
        self.assertIsNone(first["switch"])
        self.assertEqual(first["line"], rsw.LINE_UNKNOWN % (2, "muse", 3))
        self.assertEqual(rsw.read_state(root)["seats"], ["claude-code", "opencode", "muse"])
        second = rsw.on_run_end(root, 2, 3, "something nobody listed", NOW + 5)
        self.assertEqual(second["switch"]["kind"], "unknown")
        self.assertEqual(second["switch"]["from"], "muse")

    def test_a_clean_exit_is_not_a_limit(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        self.assertEqual(rsw.on_run_end(root, 1, 0, "rate limit in the text but exit 0", NOW), {"line": None, "switch": None})

    def test_claude_code_is_never_swapped(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        self.assertEqual(rsw.on_run_end(root, 0, 1, "rate limit", NOW), {"line": None, "switch": None})
        self.assertEqual(rsw.classify("claude-code", 1, "rate limit"), None)
        self.assertEqual(rsw.read_state(root)["seats"][0], "claude-code")

    def test_no_fresh_helper_leaves_the_seat_empty_and_says_so(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        out = rsw.on_run_end(root, 1, 1, "quota", NOW)
        self.assertEqual(out["line"], "Switch: seat 1, helper opencode reached its limit, no fresh helper is left")
        self.assertIsNone(rsw.read_state(root)["seats"][1])

    def test_a_helper_comes_back_when_its_time_passes(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        rsw.on_run_end(root, 1, 1, "quota", NOW)
        self.assertEqual(rsw.fill_seats(root, NOW + 10)["seats"][1], None)
        later = rsw.fill_seats(root, NOW + rsw.DEFAULT_RESET_S + 1)
        self.assertEqual(later["seats"], ["claude-code", "opencode", "muse"])

    def test_a_used_up_seated_helper_is_replaced_by_fill_seats(self):
        root = make_root(self)
        accept(root, "amp")
        rsw.fill_seats(root, NOW)
        state = rsw.read_state(root)
        state["used_up"]["muse"] = NOW + 500
        rsw.write_state(root, state)
        self.assertEqual(rsw.fill_seats(root, NOW)["seats"], ["claude-code", "opencode", "amp"])

    def test_plain_words_from_a_route_with_a_non_zero_exit_are_an_unknown_limit(self):
        self.assertEqual(rsw.classify("codex", 1, "plain words"), "unknown")


class FailClosedTests(unittest.TestCase):
    def test_an_unreadable_routes_file_leaves_only_claude_code(self):
        for bad in ("not json", "[]", '{"seats": ["codex", null, null]}', '{"used_up": {"x": "soon"}}',
                    '{"seats": ["claude-code", "a-b", "a-b"]}', '{"extra": 1}'):
            with self.subTest(bad=bad):
                root = make_root(self)
                (root / ".umwayi").mkdir()
                (root / ".umwayi" / "routes.json").write_text(bad, encoding="utf-8")
                state = rsw.read_state(root)
                self.assertFalse(state["ok"])
                self.assertEqual(state["seats"], ["claude-code", None, None])
                self.assertIsNone(rsw.pick_fresh(root, state, NOW))
                self.assertEqual(rsw.fill_seats(root, NOW)["seats"], ["claude-code", None, None])
                self.assertEqual(rsw.on_run_end(root, 1, 1, "quota", NOW), {"line": None, "switch": None})
                self.assertEqual((root / ".umwayi" / "routes.json").read_text(encoding="utf-8"), bad)  # not overwritten

    def test_a_file_over_the_cap_is_bad(self):
        root = make_root(self)
        (root / ".umwayi").mkdir()
        (root / ".umwayi" / "routes.json").write_text(" " * (rsw.MAX_STATE + 1), encoding="utf-8")
        self.assertFalse(rsw.read_state(root)["ok"])

    def test_the_state_file_is_private(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        self.assertEqual((root / ".umwayi" / "routes.json").stat().st_mode & 0o777, 0o600)


class SwitchListTests(unittest.TestCase):
    def test_the_switch_list_is_capped_at_fifty(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        for i in range(60):
            state = rsw.read_state(root)
            state["used_up"].clear()
            state["seats"] = ["claude-code", "opencode", "muse"]
            rsw.write_state(root, state)
            rsw.on_run_end(root, 1, 1, "quota", NOW + i)
        state = rsw.read_state(root)
        self.assertEqual(len(state["switches"]), 50)
        self.assertEqual(state["switches"][-1]["n"], 60)

    def test_the_user_and_the_admin_each_answer_once_and_the_last_answer_wins(self):
        root = make_root(self)
        accept(root, "amp")
        rsw.fill_seats(root, NOW)
        n = rsw.on_run_end(root, 1, 1, "quota", NOW)["switch"]["n"]
        self.assertTrue(rsw.answer(root, n, "user", True, NOW + 1)["ok"])
        self.assertTrue(rsw.answer(root, n, "admin", False, NOW + 2)["ok"])
        self.assertTrue(rsw.answer(root, n, "user", False, NOW + 3)["ok"])
        answers = rsw.read_state(root)["switches"][0]["answers"]
        self.assertEqual(sorted((a["by"], a["agree"]) for a in answers), [("admin", False), ("user", False)])

    def test_a_bad_answer_is_refused(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        for args in ((1, "stranger", True), (1, "user", "yes"), (999, "user", True), ("1", "user", True)):
            self.assertEqual(rsw.answer(root, *args, NOW), {"ok": False})


class NoKeyTests(unittest.TestCase):
    def test_a_planted_key_in_the_limit_text_reaches_no_line_and_no_file(self):
        root = make_root(self)
        rsw.fill_seats(root, NOW)
        out = rsw.on_run_end(root, 1, 1, "quota exceeded for token " + KEY, NOW)
        self.assertNotIn(KEY, json.dumps(out))
        for p in (root / ".umwayi").rglob("*"):
            if p.is_file():
                self.assertNotIn(KEY, p.read_text(encoding="utf-8"), p.name)


class HandoverTests(unittest.TestCase):
    RECORD = {"version": 1, "made": "2026-12-17", "rules_as": None, "skipped": [], "areas": [
        {"area": "umwayi", "files": [{"path": "umwayi/piece.py", "lang": "py", "bytes": 10, "lines": 1,
                                       "tests": ["tests/test_piece.py"], "tests_how": "names", "rules": "yes"}]}]}

    def notes(self, root, text, task="G-0001-T-01"):
        folder = root / ".umwayi" / "handover"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (task + ".md")).write_text(text, encoding="utf-8")

    def test_the_incoming_helper_gets_the_notes_and_the_slice_and_nothing_else(self):
        root = make_root(self)
        self.notes(root, "Done: piece.py. Left: its test.")
        got = rsw.handover_notes(root, "G-0001-T-01", "opencode", ["umwayi/piece.py"], record=self.RECORD)
        self.assertEqual(sorted(got), ["line", "notes", "ok", "restart_name", "slice"])
        self.assertEqual(got["notes"], "Done: piece.py. Left: its test.")
        self.assertIn("umwayi/piece.py", got["slice"])
        self.assertNotIn("opencode", got["slice"])
        self.assertNotIn("opencode", got["notes"])

    def test_a_start_over_gets_a_fresh_path_and_nothing_is_deleted(self):
        root = make_root(self)
        self.notes(root, "x")
        got = rsw.handover_notes(root, "G-0001-T-01", "muse", ["umwayi/piece.py"], record=self.RECORD)
        self.assertEqual(got["restart_name"], ".umwayi/scratch/G-0001-T-01-restart-1")
        self.assertIn(got["restart_name"], got["line"])
        self.assertTrue((root / ".umwayi" / "handover" / "G-0001-T-01.md").exists())
        self.assertFalse((root / got["restart_name"]).exists())

    def test_notes_with_a_key_shaped_string_are_refused_whole(self):
        root = make_root(self)
        self.notes(root, "token " + KEY)
        got = rsw.handover_notes(root, "G-0001-T-01", "muse", ["umwayi/piece.py"], record=self.RECORD)
        self.assertEqual(got["notes"], "")
        self.assertEqual(got["line"], rsw.LINE_REFUSED_NOTES)
        self.assertNotIn(KEY, json.dumps(got))

    def test_oversize_notes_are_refused(self):
        root = make_root(self)
        self.notes(root, "a" * (rsw.MAX_NOTES + 1))
        got = rsw.handover_notes(root, "G-0001-T-01", "muse", [], record=self.RECORD)
        self.assertEqual((got["notes"], got["line"]), ("", rsw.LINE_REFUSED_NOTES))

    def test_no_notes_file_says_so_and_still_gives_the_slice(self):
        root = make_root(self)
        got = rsw.handover_notes(root, "G-0001-T-01", "muse", ["umwayi/piece.py"], record=self.RECORD)
        self.assertEqual((got["notes"], got["line"]), ("", rsw.LINE_NO_NOTES))
        self.assertIn("umwayi/piece.py", got["slice"])

    def test_a_real_code_map_of_a_git_root_reaches_the_incoming_helper(self):
        root = make_root(self)
        (root / "umwayi").mkdir()
        (root / "umwayi" / "piece.py").write_text("x = 1\n", encoding="utf-8")
        for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "x"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
        got = rsw.handover_notes(root, "G-0001-T-01", "muse", ["umwayi/piece.py"])
        self.assertIn("umwayi/piece.py", got["slice"])


class GuardTests(unittest.TestCase):
    def test_the_module_has_no_literal_key_shape_and_no_em_dash(self):
        text = (REPO / "umwayi" / "routeswitch.py").read_text(encoding="utf-8")
        for shape in ("-----" + "BEGIN", "sk-" + "abcdefghij", "ghp_" + "a1b2"):
            self.assertNotIn(shape, text)
        self.assertNotIn("—", text)

    def test_the_module_starts_no_program(self):
        text = (REPO / "umwayi" / "routeswitch.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*(import|from)\s+(subprocess|socket|urllib|http)\b", text, re.M))

    def test_the_seat_count_is_three_and_the_constant_is_claude_code(self):
        self.assertEqual((rsw.SEATS, rsw.CONSTANT), (3, "claude-code"))


if __name__ == "__main__":
    unittest.main()
