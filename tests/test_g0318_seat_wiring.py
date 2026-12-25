"""G-0318: the seats are wired into the one helper run (`shadow._agent_run`), and a user answers the waiting switches of
their own projects. Fakes only: no CLI starts, no network.

Checks written before the code:
  wiring: a named helper whose seat holds another route runs that route; a known stop swaps and the next run uses the
  new route; Claude Code (seat 0) never moves and reads no routes file; a user text run never seats a free route; a
  broken routes file runs the named helper as it was and says so; a run that was not seated is not reported to the
  switch; the one caller of the seat wire is `deploy/shadow.py` and no owner file names it.
  route: a signed in user lists and answers the switches of their own project only; the admin lists and answers any
  project (audited by the existing get_project row); another user's project is refused with the fixed line; the answer
  is one word of a fixed set; the route follows the CSRF, content type and size rules of the account routes; the answer
  is rate limited; the answer is stored as fixed words only.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import seatwire, shadow  # noqa: E402
from tests.test_muse_try_08_routes import NOW, call, make_ctx  # noqa: E402
from umwayi import accountprojects as projects  # noqa: E402
from umwayi import accounts  # noqa: E402
from umwayi import accountswitches as sw  # noqa: E402
from umwayi import routeswitch as rsw  # noqa: E402
from umwayi import seats  # noqa: E402

HAS_UNKNOWN_RULE = hasattr(rsw, "UNKNOWN_SWAP_AT")
HAS_RULE = callable(getattr(rsw, "eligible", None))
LIMIT_TEXT = "Error: rate limit reached"
FINE_HAND_OVER = {"ok": True, "line": "Hand over: fine", "notes": "", "slice": "", "restart_name": "x"}


def make_root(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-wiring-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def accept(root, *names):
    from tests.test_g0304_switch import accept as good
    good(root, *names)


def accept_at(root, now, *names):
    """`accept`, then the probe records dated at `now`: a test that patches the clock needs records fresh at that clock
    (a record is only fresh within a few days of it, G-0308 point 4)."""
    import json
    import time
    from umwayi import routetable
    good = accept
    good(root, *names)
    when = time.strftime("%Y-%m-%d", time.gmtime(now))
    probes = {n: routetable.stamp({"ran": True, "timed_out": False, "exit_code": 0, "when": when}, routetable.get(n))
              for n in names}
    (root / ".umwayi" / "probes.json").write_text(json.dumps({"probes": probes}), encoding="utf-8")


def plant(work, seats_list=("claude-code", "opencode", "muse"), switches=()):
    """A routes file with the given seats and switches, written through the switch's own writer."""
    rsw.write_state(work, {"ok": True, "used_up": {}, "seats": list(seats_list), "switches": [dict(s) for s in switches]})


def a_switch(n=1, seat=1, old="opencode", new="muse", answers=()):
    return {"n": n, "seat": seat, "from": old, "to": new, "when": NOW, "kind": "known", "answers": list(answers)}


class RunFake:
    """Stands in for the helper process of `shadow._agent_run`: records the helper asked for and returns a chosen
    exit code and text."""

    def __init__(self, code=0, out="the answer", err=""):
        self.code, self.out, self.err, self.helpers = code, out, err, []

    def __call__(self, argv, **kwargs):
        self.helpers.append(argv[argv.index("run") + 1])
        return mock.Mock(returncode=self.code, stdout=self.out, stderr=self.err)


class WiringTests(unittest.TestCase):
    def setUp(self):
        self.root = make_root(self)
        accept(self.root, "gemini")
        patcher = mock.patch.object(seats, "_hand_over", return_value=dict(FINE_HAND_OVER))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_agent(self, agent, fake, user_text=False):
        with mock.patch.object(shadow.subprocess, "run", fake):
            return shadow._agent_run(str(self.root), agent, "prompt", user_text=user_text)

    def test_a_helper_seated_where_it_sits_runs_as_named(self):
        fake = RunFake()
        self.assertEqual(self.run_agent("opencode", fake), "the answer")
        self.assertEqual(fake.helpers, ["opencode"])

    def test_a_known_stop_swaps_and_the_next_run_uses_the_new_route(self):
        stop = RunFake(code=1, err=LIMIT_TEXT)
        self.assertEqual(self.run_agent("opencode", stop), "")
        self.assertEqual(stop.helpers, ["opencode"])
        state = rsw.read_state(self.root)
        self.assertEqual(state["seats"][1], "gemini")
        nxt = RunFake()
        self.assertEqual(self.run_agent("opencode", nxt), "the answer")
        self.assertEqual(nxt.helpers, ["gemini"])

    def test_the_helper_swapped_out_is_replaced_by_the_one_in_its_home_seat(self):
        plant(self.root, ("claude-code", "gemini", "muse"))
        fake = RunFake()
        self.run_agent("opencode", fake)
        self.assertEqual(fake.helpers, ["gemini"])

    def test_a_helper_that_sits_in_the_other_seat_runs_there(self):
        plant(self.root, ("claude-code", "muse", "opencode"))
        fake = RunFake()
        self.run_agent("opencode", fake)
        self.assertEqual(fake.helpers, ["opencode"])
        stop = RunFake(code=1, err=LIMIT_TEXT)
        self.run_agent("opencode", stop)
        self.assertEqual(rsw.read_state(self.root)["seats"][2], "gemini")

    def test_claude_code_never_moves_and_reads_no_routes_file(self):
        fake = RunFake(code=1, err=LIMIT_TEXT)
        self.run_agent("claude-code", fake)
        self.assertEqual(fake.helpers, ["claude-code"])
        self.assertFalse((self.root / ".umwayi" / "routes.json").exists())

    def test_a_clean_run_changes_no_seat_and_writes_no_switch(self):
        self.run_agent("muse", RunFake())
        self.assertEqual(rsw.read_state(self.root)["switches"], [])

    def test_a_name_that_is_no_seat_helper_runs_as_named_and_is_not_reported(self):
        fake = RunFake(code=1, err=LIMIT_TEXT)
        self.run_agent("someone-else", fake)
        self.assertEqual(fake.helpers, ["someone-else"])
        self.assertEqual(rsw.read_state(self.root)["switches"], [])

    def test_a_broken_routes_file_runs_the_named_helper_and_keeps_the_file(self):
        path = self.root / ".umwayi" / "routes.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        fake, lines = RunFake(code=1, err=LIMIT_TEXT), []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: lines.append(" ".join(map(str, a)))):
            self.run_agent("opencode", fake)
        self.assertEqual(fake.helpers, ["opencode"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")
        self.assertTrue(any("routes file cannot be read" in line for line in lines))

    def test_a_seat_with_no_free_helper_starts_nothing_and_says_so(self):
        plant(self.root, ("claude-code", None, "muse"))
        rsw_state = rsw.read_state(self.root)
        rsw_state["used_up"] = {"opencode": NOW * 2, "gemini": NOW * 2}
        rsw.write_state(self.root, rsw_state)
        fake = RunFake()
        with mock.patch.object(seatwire.time, "time", return_value=NOW):
            self.assertEqual(self.run_agent("opencode", fake), "")
        self.assertEqual(fake.helpers, [])

    def test_a_program_that_cannot_start_still_raises_as_before_and_the_switch_is_told(self):
        def broken(argv, **kwargs):
            raise OSError("no such program")
        with mock.patch.object(shadow.subprocess, "run", broken):
            with self.assertRaises(OSError):
                shadow._agent_run(str(self.root), "opencode", "prompt", user_text=False)
        # the switch was told: with the G-0309 unknown stop rule the first one keeps the seat and is only counted
        self.assertEqual(len(rsw.read_state(self.root)["switches"]), 0 if HAS_UNKNOWN_RULE else 1)

    @unittest.skipUnless(HAS_UNKNOWN_RULE, "needs the unknown stop rule of G-0309 point 1")
    def test_the_first_unknown_stop_swaps_nobody(self):
        self.run_agent("opencode", RunFake(code=2, err="odd"))
        self.assertEqual(rsw.read_state(self.root)["seats"][1], "opencode")

    @unittest.skipIf(HAS_UNKNOWN_RULE, "this tree has the unknown stop rule")
    def test_without_the_unknown_stop_rule_an_unknown_stop_swaps_like_a_limit(self):
        self.run_agent("opencode", RunFake(code=2, err="odd"))
        self.assertEqual(rsw.read_state(self.root)["seats"][1], "gemini")

    @unittest.skipUnless(HAS_RULE, "needs the data rule of G-0309 point 4")
    def test_a_user_text_run_never_seats_a_free_route(self):
        fake = RunFake()
        with mock.patch.object(seatwire.accountwire, "reads_user_text", return_value=False):
            self.run_agent("opencode", fake, user_text=True)
        self.assertEqual(fake.helpers, [])

    @unittest.skipIf(HAS_RULE, "this tree has the data rule")
    def test_without_the_data_rule_a_user_text_run_starts_nothing(self):
        fake = RunFake()
        self.assertEqual(self.run_agent("opencode", fake, user_text=True), "")
        self.assertEqual(fake.helpers, [])

    def test_seat_for_is_zero_for_claude_code_a_seat_for_the_pool_and_none_for_others(self):
        self.assertEqual(seats.seat_for(self.root, "claude-code"), 0)
        self.assertEqual(seats.seat_for(self.root, "opencode"), 1)
        self.assertEqual(seats.seat_for(self.root, "muse"), 2)
        self.assertIsNone(seats.seat_for(self.root, "someone-else"))
        self.assertIsNone(seats.seat_for(self.root, 7))
        plant(self.root, ("claude-code", "muse", "gemini"))
        self.assertEqual(seats.seat_for(self.root, "gemini"), 2)
        self.assertEqual(seats.seat_for(self.root, "muse"), 1)


class CallerTests(unittest.TestCase):
    def sources(self, folder):
        out = {}
        for path in sorted((REPO / folder).rglob("*.py")):
            if "__pycache__" not in path.parts:
                out[str(path.relative_to(REPO))] = path.read_text(encoding="utf-8", errors="replace")
        return out

    def test_only_shadow_names_the_seat_wire_and_no_owner_file_does(self):
        named = [p for folder in ("umwayi", "deploy") for p, t in self.sources(folder).items()
                 if "seatwire" in t or "umwayi import seats" in t]
        self.assertEqual(sorted(named), ["deploy/seatwire.py", "deploy/shadow.py", "umwayi/accountswitches.py"])
        for owner_file in ("deploy/driver.py", "deploy/panelstep.py", "umwayi/panel.py"):
            text = (REPO / owner_file).read_text(encoding="utf-8")
            self.assertNotIn("seatwire", text, owner_file)
            self.assertNotIn("umwayi import seats", text, owner_file)

    def test_the_panel_reply_passes_the_user_text_flag(self):
        # G-0316 point 2: a behaviour check, not a regex on the source. The panel function built from the environment
        # asks the helper path with user_text True.
        from deploy import accountwire
        seen = []

        def fake(root, agent, prompt, user_text=None):
            seen.append((agent, user_text))
            return "x"

        env = {accountwire.PANEL_AGENT_ENV: "opencode", "UMWAYI_PANEL_ROOT": ".", "UMWAYI_RESEARCH": "0"}  # G-0682c: research has its own tests
        with mock.patch.object(shadow, "_agent_run", fake), \
                mock.patch.object(accountwire, "reads_user_text", return_value=True), \
                mock.patch.object(accountwire, "panel_prompt", return_value="p"), \
                mock.patch.object(accountwire, "parse_panel_answer", return_value={"text": "t", "goal": None}):
            accountwire.panel_reply_from_env(env)({"blocked_agents": []})
        self.assertEqual(seen, [("opencode", True)])

    def test_the_new_code_has_no_key_shape_no_em_dash_and_no_program_start_in_the_pure_modules(self):
        for rel in ("umwayi/accountswitches.py", "umwayi/seats.py", "deploy/seatwire.py", "tests/test_g0318_seat_wiring.py"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertNotIn(chr(0x2014), text, rel)
            self.assertIsNone(re.search("sk" + "-[A-Za-z0-9]{16,}|" + "-" * 5 + "BEGIN", text), rel)
        for rel in ("umwayi/accountswitches.py", "umwayi/seats.py"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*(import|from)\s+(subprocess|socket|urllib|http|deploy)\b", text, re.M), rel)


class UserTextSafetyTests(unittest.TestCase):
    """G-0316 points 1 to 3, 5 and 6: the safe default, a behaviour check that no free route gets a user's text, the
    fail open path, a lost outcome that is never silent, and nothing key shaped reaches the routes file."""

    def setUp(self):
        self.root = make_root(self)
        accept_at(self.root, NOW, "gemini")
        patcher = mock.patch.object(seats, "_hand_over", return_value=dict(FINE_HAND_OVER))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_default(self, fake, agent="opencode", **kw):
        with mock.patch.object(shadow.subprocess, "run", fake), mock.patch.object(seatwire.time, "time", return_value=NOW):
            return shadow._agent_run(str(self.root), agent, "prompt", **kw)

    def test_an_unmarked_caller_is_the_safe_one_and_the_judges_are_marked_no(self):
        import inspect
        self.assertIs(inspect.signature(shadow._agent_run).parameters["user_text"].default, True)
        for name in ("vote_at", "judge_early", "vote", "judge", "judge_outside"):
            self.assertIs(inspect.signature(getattr(shadow, name)).parameters["run"].default, shadow._code_run, name)

    def test_a_run_nobody_marked_with_only_a_free_route_fresh_starts_nothing(self):
        plant(self.root, ("claude-code", None, "muse"))
        state = rsw.read_state(self.root)
        state["used_up"] = {"opencode": NOW * 2}
        rsw.write_state(self.root, state)
        fake = RunFake()
        self.assertEqual(self.run_default(fake), "")  # user_text was not given: the default, True
        self.assertEqual(fake.helpers, [])

    def test_the_code_runner_is_marked_no_and_may_seat_a_free_route(self):
        seen = []

        def spy(root, agent, prompt, user_text=True):
            seen.append(user_text)
            return "ok"

        with mock.patch.object(shadow, "_agent_run", spy):
            shadow._code_run("r", "a", "p")
        self.assertEqual(seen, [False])

    def test_a_seat_code_fault_stops_a_user_text_run_and_says_so(self):
        fake = RunFake()
        out = io.StringIO()
        with mock.patch.object(seatwire, "pick", side_effect=RuntimeError("boom")), contextlib.redirect_stdout(out):
            self.assertEqual(self.run_default(fake), "")
        self.assertEqual(fake.helpers, [])
        self.assertIn(shadow.SEAT_FAULT_LINE, out.getvalue())

    def test_a_seat_code_fault_runs_a_code_run_as_named_as_before(self):
        fake = RunFake()
        with mock.patch.object(seatwire, "pick", side_effect=RuntimeError("boom")):
            self.assertEqual(self.run_default(fake, user_text=False), "the answer")
        self.assertEqual(fake.helpers, ["opencode"])

    def test_finish_prints_one_fixed_line_when_it_swallows_an_error(self):
        lines = []
        with mock.patch.object(seats, "after_run", side_effect=RuntimeError("boom")):
            self.assertIsNone(seatwire.finish(self.root, 1, 0, "text", out=lines.append))
        self.assertEqual(lines, [seatwire.LINE_OUTCOME_LOST % 1])

    def test_a_key_shaped_string_in_the_helper_output_is_never_written_anywhere_under_the_root(self):
        shaped = "sk" + "-" + "A1b2" * 6  # built from pieces: no key shaped literal in this file
        fake = RunFake(code=1, err=LIMIT_TEXT + " " + shaped, out="out " + shaped)
        self.run_default(fake, user_text=False)
        self.assertEqual(rsw.read_state(self.root)["seats"][1], "gemini")  # the run did swap, so the file was written
        found = []
        for path in self.root.rglob("*"):
            if path.is_file() and shaped in path.read_text(encoding="utf-8", errors="replace"):
                found.append(path.name)
        self.assertEqual(found, [])


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.ctx, self.store, self.admin, self.user, self.other = make_ctx(self)
        self.pid = self.make_project(self.user)
        self.work = projects.project_root(self.store, self.user, self.pid)
        plant(self.work, switches=[a_switch(1), a_switch(2, seat=2, old="muse", new="gemini")])
        self.other_pid = self.make_project(self.other)
        self.other_work = projects.project_root(self.store, self.other, self.other_pid)
        plant(self.other_work, switches=[a_switch(1)])

    def make_project(self, who):
        status, _, _, parsed = call(self.ctx, "POST", "/api/projects", uid=who["id"], body={"name": "Site"})
        self.assertEqual(status, 200)
        return parsed["project"]["id"]

    def path(self, pid=None, tail="switches"):
        return f"/api/projects/{pid or self.pid}/{tail}"

    def test_a_user_lists_the_waiting_switches_of_their_own_project_newest_first(self):
        status, _, _, parsed = call(self.ctx, "GET", self.path(), uid=self.user["id"])
        self.assertEqual(status, 200)
        self.assertEqual([s["n"] for s in parsed["switches"]], [2, 1])
        self.assertEqual(set(parsed["switches"][0]), {"n", "seat", "from", "to", "kind", "when"})

    def test_a_user_answers_one_word_and_the_answer_is_stored_as_fixed_words(self):
        status, _, _, parsed = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"],
                                    body={"answer": "agree"})
        self.assertEqual((status, parsed), (200, {"ok": True}))
        stored = rsw.read_state(self.work)["switches"][0]["answers"]
        self.assertEqual([(a["by"], a["agree"]) for a in stored], [("user", True)])
        self.assertEqual(set(stored[0]), {"by", "agree", "when"})
        status, _, _, parsed = call(self.ctx, "GET", self.path(), uid=self.user["id"])
        self.assertEqual([s["n"] for s in parsed["switches"]], [2])

    def test_the_answer_is_one_word_of_a_fixed_set_and_nothing_else(self):
        for bad in ("yes", "Agree", "agree ", "", None, True, 1, ["agree"], {"a": 1}, "agree" * 40):
            status, _, _, _ = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"],
                                   body={"answer": bad})
            self.assertEqual(status, 400, repr(bad))
        status, _, _, _ = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"], body={})
        self.assertEqual(status, 400)
        status, _, _, _ = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"],
                               body={"answer": "agree", "text": "free words"})
        self.assertEqual(status, 400)
        self.assertEqual(rsw.read_state(self.work)["switches"][0]["answers"], [])
        self.assertEqual(sw.ANSWERS, {"agree": True, "disagree": False})

    def test_disagree_is_stored_and_the_last_answer_of_a_party_wins(self):
        for word in ("agree", "disagree"):
            call(self.ctx, "POST", self.path(tail="switches/2/answer"), uid=self.user["id"], body={"answer": word})
        stored = rsw.read_state(self.work)["switches"][1]["answers"]
        self.assertEqual([(a["by"], a["agree"]) for a in stored], [("user", False)])

    def test_a_switch_number_that_is_not_a_number_or_does_not_exist_is_refused(self):
        for tail in ("switches/x/answer", "switches/-1/answer", "switches/99/answer"):
            status, _, _, _ = call(self.ctx, "POST", self.path(tail=tail), uid=self.user["id"], body={"answer": "agree"})
            self.assertIn(status, (400, 403, 404), tail)
            self.assertNotEqual(status, 200)

    def test_another_users_project_is_refused_for_list_and_answer(self):
        status, _, _, parsed = call(self.ctx, "GET", self.path(self.other_pid), uid=self.user["id"])
        self.assertEqual((status, parsed), (403, {"error": accounts.REFUSED}))
        status, _, _, parsed = call(self.ctx, "POST", self.path(self.other_pid, "switches/1/answer"),
                                    uid=self.user["id"], body={"answer": "agree"})
        self.assertEqual((status, parsed), (403, {"error": accounts.REFUSED}))
        self.assertEqual(rsw.read_state(self.other_work)["switches"][0]["answers"], [])

    def test_a_bad_project_id_is_refused(self):
        status, _, _, _ = call(self.ctx, "GET", "/api/projects/../switches", uid=self.user["id"])
        self.assertNotEqual(status, 200)
        status, _, _, _ = call(self.ctx, "GET", "/api/projects/zz/switches", uid=self.user["id"])
        self.assertEqual(status, 400)

    def test_signed_out_is_refused(self):
        status, _, _, _ = call(self.ctx, "GET", self.path())
        self.assertEqual(status, 401)
        status, _, _, _ = call(self.ctx, "POST", self.path(tail="switches/1/answer"), body={"answer": "agree"})
        self.assertEqual(status, 401)

    def test_the_admin_lists_and_answers_a_users_project_as_admin_and_it_is_audited(self):
        status, _, _, parsed = call(self.ctx, "GET", self.path(), uid=self.admin["id"])
        self.assertEqual(status, 200)
        self.assertEqual([s["n"] for s in parsed["switches"]], [2, 1])
        status, _, _, parsed = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.admin["id"],
                                    body={"answer": "disagree"})
        self.assertEqual((status, parsed), (200, {"ok": True}))
        stored = rsw.read_state(self.work)["switches"][0]["answers"]
        self.assertEqual([(a["by"], a["agree"]) for a in stored], [("admin", False)])
        audit = [e for e in self.store.read_audit() if e["who"] == self.admin["id"] and e["user"] == self.user["id"]]
        self.assertTrue(audit)
        self.assertTrue(all(e["what"] == "get_project" for e in audit))
        _, _, _, mine = call(self.ctx, "GET", "/api/audit", uid=self.user["id"])
        self.assertTrue(any(e["what"] == "get_project" for e in mine["entries"]))

    def test_the_user_and_the_admin_each_keep_their_own_answer(self):
        call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"], body={"answer": "agree"})
        call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.admin["id"], body={"answer": "disagree"})
        stored = rsw.read_state(self.work)["switches"][0]["answers"]
        self.assertEqual(sorted((a["by"], a["agree"]) for a in stored), [("admin", False), ("user", True)])

    def test_a_broken_routes_file_lists_nothing_and_answers_nothing(self):
        (self.work / ".umwayi" / "routes.json").write_text("{bad", encoding="utf-8")
        status, _, _, parsed = call(self.ctx, "GET", self.path(), uid=self.user["id"])
        self.assertEqual((status, parsed), (200, {"switches": []}))
        status, _, _, _ = call(self.ctx, "POST", self.path(tail="switches/1/answer"), uid=self.user["id"],
                               body={"answer": "agree"})
        self.assertEqual(status, 403)
        self.assertEqual((self.work / ".umwayi" / "routes.json").read_text(encoding="utf-8"), "{bad")

    def test_a_project_with_no_routes_file_lists_nothing(self):
        (self.work / ".umwayi" / "routes.json").unlink()
        status, _, _, parsed = call(self.ctx, "GET", self.path(), uid=self.user["id"])
        self.assertEqual((status, parsed), (200, {"switches": []}))

    def test_the_csrf_content_type_and_size_rules_apply_to_the_answer(self):
        url = self.path(tail="switches/1/answer")
        status, _, _, _ = call(self.ctx, "POST", url, uid=self.user["id"], body={"answer": "agree"},
                               headers={"Origin": "https://evil.example.test", "Host": "app.example.test"})
        self.assertIn(status, (400, 403))
        status, _, _, _ = call(self.ctx, "POST", url, uid=self.user["id"], body={"answer": "agree"},
                               headers={"Content-Type": "text/plain"})
        self.assertIn(status, (400, 415))
        status, _, _, _ = call(self.ctx, "POST", url, uid=self.user["id"], raw=b"x" * (64 * 1024 + 1))
        self.assertEqual(status, 413)
        self.assertEqual(rsw.read_state(self.work)["switches"][0]["answers"], [])

    def test_a_wrong_method_is_405(self):
        status, _, _, _ = call(self.ctx, "PUT", self.path(), uid=self.user["id"], body={})
        self.assertEqual(status, 405)
        status, _, _, _ = call(self.ctx, "GET", self.path(tail="switches/1/answer"), uid=self.user["id"])
        self.assertEqual(status, 405)

    def test_the_answer_is_rate_limited_per_user(self):
        url = self.path(tail="switches/1/answer")
        codes = [call(self.ctx, "POST", url, uid=self.user["id"], body={"answer": "agree"})[0]
                 for _ in range(sw.RATE_MAX + 5)]
        self.assertEqual(codes[:sw.RATE_MAX], [200] * sw.RATE_MAX)
        self.assertEqual(set(codes[sw.RATE_MAX:]), {429})
        status, _, _, _ = call(self.ctx, "POST", url, uid=self.user["id"], body={"answer": "agree"},
                               now=NOW + sw.RATE_WINDOW_S + 1)
        self.assertEqual(status, 200)
        status, _, _, _ = call(self.ctx, "POST", self.path(self.other_pid, "switches/1/answer"), uid=self.other["id"],
                               body={"answer": "agree"})
        self.assertEqual(status, 200)

    def test_the_admin_self_project_is_listed_and_answered_only_by_the_admin(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-self-")
        self.addCleanup(tmp.cleanup)
        self_root = Path(tmp.name)
        plant(self_root, switches=[a_switch(5)])
        self.ctx.self_root = self_root
        status, _, _, parsed = call(self.ctx, "GET", "/api/admin/switches", uid=self.admin["id"])
        self.assertEqual((status, [s["n"] for s in parsed["switches"]]), (200, [5]))
        status, _, _, parsed = call(self.ctx, "POST", "/api/admin/switches/5/answer", uid=self.admin["id"],
                                    body={"answer": "agree"})
        self.assertEqual((status, parsed), (200, {"ok": True}))
        self.assertEqual([a["by"] for a in rsw.read_state(self_root)["switches"][0]["answers"]], ["admin"])
        for uid in (self.user["id"], self.other["id"]):
            status, _, _, _ = call(self.ctx, "GET", "/api/admin/switches", uid=uid)
            self.assertEqual(status, 403)
            status, _, _, _ = call(self.ctx, "POST", "/api/admin/switches/5/answer", uid=uid, body={"answer": "agree"})
            self.assertEqual(status, 403)

    def test_the_admin_self_project_shows_nothing_when_no_self_root_is_wired(self):
        status, _, _, parsed = call(self.ctx, "GET", "/api/admin/switches", uid=self.admin["id"])
        self.assertEqual((status, parsed), (200, {"switches": []}))
        status, _, _, _ = call(self.ctx, "POST", "/api/admin/switches/5/answer", uid=self.admin["id"],
                               body={"answer": "agree"})
        self.assertEqual(status, 403)

    def test_the_route_rows_are_in_the_contract_doc(self):
        doc = (REPO / "docs" / "accounts-routes.md").read_text(encoding="utf-8")
        for needle in ("/api/projects/{pid}/switches", "/api/projects/{pid}/switches/{n}/answer",
                       "/api/admin/switches", "/api/admin/switches/{n}/answer"):
            self.assertIn(needle, doc)


class PageTests(unittest.TestCase):
    def test_the_project_page_has_a_switches_block_and_the_script_calls_the_two_routes(self):
        page = (REPO / "accounts-ui" / "project.html").read_text(encoding="utf-8")
        script = (REPO / "accounts-ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="switches"', page)
        self.assertIn("/switches", script)
        self.assertIn("/answer", script)
        self.assertNotIn(chr(0x2014), page + script)


if __name__ == "__main__":
    unittest.main()
