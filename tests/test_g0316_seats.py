"""G-0316 (G-0304 part 3): a run asks the seats for a helper and tells them how it ended. Fakes only: no CLI starts.

Checks written before the code: a known stop swaps and the incoming helper gets the hand over; the first unknown stop
swaps nobody; a held lock changes nothing; a route with a failed probe is never seated; seat 0 (Claude Code) is never
moved and needs no file; a task with a user's text never seats a free route; a broken or half written routes file
leaves the old state; a switch waits for answers without stopping the next run; the call site is not in an owner file.

Some checks need the fixes of G-0309 in `routeswitch.py` (the data rule, the unknown stop, the lock). They are skipped
when those are not in the tree and run when they are. Part 3 depends on them: see docs-parts/status-log.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import seatwire  # noqa: E402
from umwayi import routeswitch as rsw  # noqa: E402
from umwayi import seats  # noqa: E402

NOW = 1_800_000_000
KEY = "sk-" + "planted" + "0123456789abcdef"  # a key shape, built from pieces
HAS_RULE = callable(getattr(rsw, "eligible", None))
HAS_UNKNOWN_RULE = hasattr(rsw, "UNKNOWN_SWAP_AT")
HAS_LOCK = callable(getattr(rsw, "held", None))
LIMIT = (1, "Error: rate limit reached")


def make_root(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-seats-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def accept(root, *names, ok=True):
    """The owner's accept lines and a probe record for each name. The good record comes from the switch tests (which
    keep it in step with the probe rules of the tree: a stamped, summed record once G-0308 is in). A failed probe is
    one where the program did not run, or ran out of time."""
    from tests.test_g0304_switch import accept as good
    good(root, *names)
    if not ok:
        path = root / ".umwayi" / "probes.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for n in names:
            data["probes"][n].update({"ran": False, "timed_out": True})
        path.write_text(json.dumps(data), encoding="utf-8")


def state_bytes(root):
    return (root / ".umwayi" / "routes.json").read_bytes()


FINE = {"ok": True, "line": "Hand over: fine", "notes": "", "slice": "", "restart_name": "x"}


def quiet_hand_over(testcase):
    """A root with no git history has no code map, so the real hand over would fail. Tests that do not look at the hand
    over use this fixed good one; the tests of the hand over itself do not."""
    patcher = mock.patch.object(seats, "_hand_over", return_value=dict(FINE))
    patcher.start()
    testcase.addCleanup(patcher.stop)


def runner(code, text):
    return lambda helper: (code, text)


class SeatZeroTests(unittest.TestCase):
    def test_seat_zero_is_claude_code_with_no_file_read(self):
        root = make_root(self)
        self.assertEqual(seats.helper_for(root, 0, NOW), {"helper": "claude-code", "line": None})
        self.assertFalse((root / ".umwayi").exists())

    def test_a_broken_routes_file_leaves_claude_code_and_the_file_untouched(self):
        root = make_root(self)
        (root / ".umwayi").mkdir()
        (root / ".umwayi" / "routes.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(seats.helper_for(root, 0, NOW)["helper"], "claude-code")
        got = seats.helper_for(root, 1, NOW)
        self.assertEqual((got["helper"], got["line"]), (None, seats.LINE_BAD_STATE % 1))
        self.assertEqual(state_bytes(root), b"{not json")

    def test_a_limit_in_seat_zero_moves_nobody(self):
        root = make_root(self)
        seats.helper_for(root, 1, NOW)
        got = seats.after_run(root, 0, *LIMIT, NOW)
        self.assertEqual((got["line"], got["switch"]), (None, None))
        self.assertEqual(rsw.read_state(root)["seats"][0], "claude-code")

    def test_an_odd_seat_seats_nobody(self):
        root = make_root(self)
        for seat in (3, -1, True, "1", None):
            with self.subTest(seat=seat):
                self.assertIsNone(seats.helper_for(root, seat, NOW)["helper"])


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.quiet = mock.patch.object(seats, "_hand_over", return_value=dict(FINE))
        self.quiet.start()
        self.addCleanup(self.quiet.stop)

    def test_a_known_limit_gives_the_seat_to_the_next_accepted_route(self):
        root = make_root(self)
        accept(root, "amp")
        got = seats.run_in_seat(root, 1, runner(*LIMIT), NOW, task="G-0001-T-01")
        self.assertEqual(got["helper"], "opencode")
        self.assertEqual(got["switch"]["to"], "amp")
        self.assertEqual(got["lines"], ["Switch: seat 1, helper opencode reached its limit, helper amp takes over"])
        state = rsw.read_state(root)
        self.assertEqual(state["seats"], ["claude-code", "amp", "muse"])
        self.assertEqual(state["used_up"]["opencode"], NOW + rsw.DEFAULT_RESET_S)

    def test_the_incoming_helper_gets_the_hand_over(self):
        self.quiet.stop()
        root = make_root(self)
        accept(root, "amp")
        (root / ".umwayi" / "handover").mkdir()
        (root / ".umwayi" / "handover" / "G-0001-T-01.md").write_text("done: step one\n", encoding="utf-8")
        record = {"files": {}}
        with mock.patch.object(rsw, "handover", create=True) as ho, \
                mock.patch.object(rsw, "handover_notes", create=True) as hn:
            ho.return_value = hn.return_value = {"ok": True, "line": "x", "notes": "done: step one\n", "slice": ""}
            got = seats.run_in_seat(root, 1, runner(*LIMIT), NOW, task="G-0001-T-01", files=["umwayi/a.py"],
                                    record=record)
        args = ho.call_args[0]
        self.assertIn("G-0001-T-01", args)
        self.assertIn("opencode", args)
        self.assertIn(["umwayi/a.py"], args)
        self.assertIn(record, args)
        self.assertEqual(got["handover"]["notes"], "done: step one\n")

    def test_a_failed_hand_over_leaves_the_seat_empty_with_a_fixed_line(self):
        self.quiet.stop()
        root = make_root(self)
        accept(root, "amp")
        with mock.patch("umwayi.codemap.build", side_effect=RuntimeError("boom")):
            got = seats.run_in_seat(root, 1, runner(*LIMIT), NOW, task="G-0001-T-01", files=["umwayi/a.py"])
        self.assertFalse(got["handover"]["ok"])
        self.assertIsNone(rsw.read_state(root)["seats"][1])
        self.assertIn("Hand over:", got["lines"][-1])
        self.assertNotIn("boom", "".join(got["lines"]))

    def test_a_run_that_raises_counts_as_exit_minus_one_and_no_text(self):
        root = make_root(self)

        def boom(helper):
            raise RuntimeError("secret " + KEY)
        got = seats.run_in_seat(root, 1, boom, NOW)
        self.assertEqual(got["code"], -1)
        self.assertNotIn(KEY, json.dumps(got))
        self.assertNotIn(KEY.encode(), state_bytes(root))

    def test_the_run_text_is_never_stored(self):
        root = make_root(self)
        seats.run_in_seat(root, 1, runner(1, "429 rate limit " + KEY), NOW)
        self.assertNotIn(KEY.encode(), state_bytes(root))

    def test_the_text_read_is_capped(self):
        root = make_root(self)
        late = "x" * seats.MAX_TEXT + " rate limit"
        got = seats.run_in_seat(root, 1, runner(1, late), NOW)
        self.assertNotEqual((got["switch"] or {}).get("kind"), "known")  # the limit words lie beyond the cap

    def test_a_clean_exit_swaps_nobody(self):
        root = make_root(self)
        got = seats.run_in_seat(root, 1, runner(0, "all done"), NOW)
        self.assertEqual((got["switch"], got["lines"]), (None, []))

    @unittest.skipUnless(HAS_UNKNOWN_RULE, "needs the unknown stop rule of G-0309 point 1")
    def test_the_first_unknown_stop_swaps_nobody_and_the_second_does(self):
        root = make_root(self)
        accept(root, "amp")
        first = seats.run_in_seat(root, 1, runner(2, "bad flag"), NOW)
        self.assertIsNone(first["switch"])
        self.assertIn("Unknown stop", first["lines"][0])
        self.assertEqual(rsw.read_state(root)["seats"][1], "opencode")
        second = seats.run_in_seat(root, 1, runner(2, "bad flag"), NOW)
        self.assertEqual(second["switch"]["kind"], "unknown")
        self.assertEqual(rsw.read_state(root)["seats"][1], "amp")


class ProbeAndDataTests(unittest.TestCase):
    def setUp(self):
        quiet_hand_over(self)

    def test_a_route_with_a_failed_probe_is_never_seated(self):
        root = make_root(self)
        accept(root, "codex", ok=False)
        for _ in range(4):
            seats.run_in_seat(root, 1, runner(*LIMIT), NOW)
            seats.run_in_seat(root, 2, runner(*LIMIT), NOW)
        self.assertNotIn("codex", rsw.read_state(root)["seats"])
        self.assertNotIn("codex", rsw.pool(root))

    @unittest.skipUnless(HAS_RULE, "needs the data rule of G-0309 point 4")
    def test_a_user_text_task_seats_only_a_helper_the_rule_allows(self):
        root = make_root(self)
        accept(root, "amp")
        seen = []
        got = seats.run_in_seat(root, 1, lambda h: seen.append(h) or (0, ""), NOW, user_text=True,
                                may_see=lambda h: h == "muse")
        self.assertEqual(seen, ["muse"])
        self.assertEqual(got["helper"], "muse")
        self.assertNotIn("opencode", rsw.read_state(root)["seats"])
        self.assertNotIn("amp", rsw.read_state(root)["seats"])

    @unittest.skipUnless(HAS_RULE, "needs the data rule of G-0309 point 4")
    def test_a_user_text_task_with_no_rule_or_a_failing_rule_seats_nobody(self):
        for rule in (None, mock.Mock(side_effect=RuntimeError("x")), lambda h: "yes"):
            with self.subTest(rule=rule):
                root = make_root(self)
                called = []
                got = seats.run_in_seat(root, 1, lambda h: called.append(h) or (0, ""), NOW, user_text=True,
                                        may_see=rule)
                self.assertEqual((got["helper"], called), (None, []))

    @unittest.skipIf(HAS_RULE, "this tree has the data rule")
    def test_without_the_data_rule_a_user_text_task_seats_nobody(self):
        root = make_root(self)
        called = []
        got = seats.run_in_seat(root, 1, lambda h: called.append(h) or (0, ""), NOW, user_text=True,
                                may_see=lambda h: True)
        self.assertEqual((got["helper"], called, got["lines"]), (None, [], [seats.LINE_NEEDS_RULE % 1]))

    def test_a_task_without_user_text_may_use_any_pool_helper(self):
        root = make_root(self)
        self.assertEqual(seats.helper_for(root, 1, NOW)["helper"], "opencode")
        self.assertEqual(seats.helper_for(root, 2, NOW)["helper"], "muse")


class StateTests(unittest.TestCase):
    def setUp(self):
        quiet_hand_over(self)

    def test_a_write_that_fails_leaves_the_old_file_whole(self):
        root = make_root(self)
        accept(root, "amp")
        seats.helper_for(root, 1, NOW)
        before = state_bytes(root)
        with mock.patch("umwayi.routeswitch.fsutil.atomic_write", side_effect=OSError("disk full")):
            got = seats.after_run(root, 1, *LIMIT, NOW)
        self.assertEqual(got["line"], seats.LINE_NOT_WRITTEN)
        self.assertEqual(state_bytes(root), before)
        again = seats.run_in_seat(root, 1, runner(*LIMIT), NOW)  # the next run works from the old state
        self.assertEqual(again["switch"]["to"], "amp")

    @unittest.skipUnless(HAS_LOCK, "needs the routes lock of G-0309 point 2")
    def test_a_held_lock_changes_nothing_and_says_so(self):
        root = make_root(self)
        seats.helper_for(root, 1, NOW)
        before = state_bytes(root)
        with mock.patch.object(rsw, "LOCK_WAIT_S", 0.2), rsw.held(root):
            got = seats.after_run(root, 1, *LIMIT, NOW)
        self.assertEqual((got["line"], got["switch"]), (rsw.LINE_BUSY, None))
        self.assertEqual(state_bytes(root), before)

    def test_a_switch_waits_for_answers_and_the_next_run_does_not(self):
        root = make_root(self)
        accept(root, "amp")
        seats.run_in_seat(root, 1, runner(*LIMIT), NOW)
        self.assertEqual([s["n"] for s in seats.waiting(root, "user")], [1])
        self.assertEqual([s["n"] for s in seats.waiting(root, "admin")], [1])
        nxt = seats.run_in_seat(root, 2, runner(0, "ok"), NOW + 5)  # no answer given, still runs
        self.assertEqual(nxt["helper"], "muse")
        self.assertEqual(seats.answer(root, 1, "user", True, NOW + 6), {"ok": True})
        self.assertEqual(seats.waiting(root, "user"), [])
        self.assertEqual(len(seats.waiting(root, "admin")), 1)
        self.assertEqual(set(seats.waiting(root, "admin")[0]), {"n", "seat", "from", "to", "kind", "when"})

    def test_waiting_with_a_bad_party_or_a_broken_file_is_empty(self):
        root = make_root(self)
        self.assertEqual(seats.waiting(root, "stranger"), [])
        (root / ".umwayi").mkdir()
        (root / ".umwayi" / "routes.json").write_text("[", encoding="utf-8")
        self.assertEqual(seats.waiting(root, "user"), [])


class WireTests(unittest.TestCase):
    def setUp(self):
        quiet_hand_over(self)

    def done(self, code, out="", err=""):
        return subprocess.CompletedProcess([], code, stdout=out, stderr=err)

    def test_the_runner_returns_both_streams_and_the_exit_code(self):
        with mock.patch("deploy.shadow.subprocess.run", return_value=self.done(1, "a", "429 rate limit")) as run:
            code, text = seatwire.runner("/r", "prompt")("opencode")
        self.assertEqual(code, 1)
        self.assertIn("rate limit", text)
        self.assertEqual(run.call_args.kwargs["input"], "prompt")
        self.assertIn("opencode", run.call_args.args[0])

    def test_a_timeout_or_a_missing_program_is_exit_minus_one(self):
        for exc in (subprocess.TimeoutExpired("x", 1), OSError("no")):
            with self.subTest(exc=exc), mock.patch("deploy.shadow.subprocess.run", side_effect=exc):
                self.assertEqual(seatwire.runner("/r", "p")("opencode"), (-1, ""))

    def test_run_task_ends_to_end_and_prints_the_fixed_lines(self):
        root = make_root(self)
        accept(root, "amp")
        lines = []
        with mock.patch("deploy.shadow.subprocess.run", return_value=self.done(1, "", "HTTP 429")):
            got = seatwire.run_task(root, 1, "do it", task="G-0001-T-01", now=NOW, out=lines.append)
        self.assertEqual(got["switch"]["to"], "amp")
        self.assertEqual(lines, ["Switch: seat 1, helper opencode reached its limit, helper amp takes over"])

    def test_the_data_rule_is_the_account_wire_rule(self):
        with mock.patch("deploy.seatwire.accountwire.reads_user_text", return_value=False) as rule:
            self.assertFalse(seatwire.may_see_for("/r")("muse"))
        rule.assert_called_once_with("/r", "muse")


class EdgeTests(unittest.TestCase):
    """The seats are built and tested, not yet called by the driver: the call site is an owner file."""

    def naming(self, word, folders=("umwayi", "deploy")):
        found = []
        for folder in folders:
            for path in sorted((REPO / folder).rglob("*.py")):
                if "__pycache__" not in path.parts and word in path.read_text(encoding="utf-8", errors="replace"):
                    found.append(str(path.relative_to(REPO)))
        return found

    def test_only_the_seat_modules_name_the_switch(self):
        self.assertEqual([p for p in self.naming("routeswitch") if p != "umwayi/routeswitch.py"], ["umwayi/seats.py"])

    def test_only_the_wire_the_shadow_run_and_the_account_part_name_the_seats_and_no_owner_file_does(self):
        named = self.naming("seatwire") + [p for p in self.naming("from umwayi import seats")]
        # G-0318: the one caller of the wire is shadow._agent_run; the account part lists and answers through seats
        self.assertEqual(sorted(set(named)), ["deploy/seatwire.py", "deploy/shadow.py", "umwayi/accountswitches.py"])
        for owner_file in ("deploy/driver.py", "deploy/panelstep.py", "umwayi/panel.py", "umwayi/goalloop.py"):
            text = (REPO / owner_file).read_text(encoding="utf-8")
            self.assertNotIn("seatwire", text, owner_file)
            self.assertNotIn("umwayi import seats", text, owner_file)

    def test_the_seat_modules_have_no_key_shape_no_em_dash_and_no_program_start(self):
        import re
        for rel in ("umwayi/seats.py", "deploy/seatwire.py", "tests/test_g0316_seats.py"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertNotIn(chr(0x2014), text, rel)
            self.assertIsNone(re.search("sk" + "-[A-Za-z0-9]{16,}|" + "-" * 5 + "BEGIN", text), rel)
        pure = (REPO / "umwayi/seats.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*(import|from)\s+(subprocess|socket|urllib|http|deploy)\b", pure, re.M))


if __name__ == "__main__":
    unittest.main()
