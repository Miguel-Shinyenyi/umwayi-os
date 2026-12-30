"""Q-0901 (the owner, 2026-12-18): one session per helper and per project, for every role, resumed on every task.

Fakes only: a folder for the root, a folder for HOME, a fake clock and sleep. No CLI, no network, no model call.
Standard library and umwayi only."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import agents, helpersession as hs  # noqa: E402
from umwayi.agents import Agent  # noqa: E402


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


MADE = "0f3a5b7c-1d2e-4f60-8a9b-c0d1e2f30415"  # an id the CLI made (G-0398): a UUID


def claude_agent(**kw):
    args = dict(name="c", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=20)
    args.update(kw)
    return Agent(**args)


def muse_agent(**kw):
    args = dict(name="m", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7)
    args.update(kw)
    return Agent(**args)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "acmefolder"
        self.home = Path(self._tmp.name) / "home"
        self.root.mkdir()
        self.home.mkdir()
        self.env = {hs.ENV_PROJECT: "proj-a"}

    def store(self, session_id):
        folder = self.home / ".claude" / "projects" / "-some-folder"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (session_id + ".jsonl")).write_text("{}", encoding="utf-8")

    def use(self, name="c", platform="claude-code", session=None, **kw):
        return hs.use(self.root, name, platform, session=session, environ=self.env, home=self.home, **kw)


class IdTests(Base):
    def test_the_same_helper_and_project_always_give_the_same_uuid(self):
        a = hs.helper_session_id("proj-a", "builder")
        self.assertEqual(a, hs.helper_session_id("proj-a", "builder"))
        self.assertEqual(str(uuid.UUID(a)), a)

    def test_another_project_helper_or_generation_gives_another_id(self):
        base = hs.helper_session_id("proj-a", "builder")
        self.assertNotEqual(base, hs.helper_session_id("proj-b", "builder"))
        self.assertNotEqual(base, hs.helper_session_id("proj-a", "tester"))
        self.assertNotEqual(base, hs.helper_session_id("proj-a", "builder", 1))

    def test_the_project_key_is_the_deploy_word_or_a_hash_of_the_real_path(self):
        self.assertEqual(hs.project_key(self.root, {hs.ENV_PROJECT: "self"}), "self")
        key = hs.project_key(self.root, {})
        self.assertRegex(key, r"^root-[0-9a-f]{16}$")
        self.assertEqual(key, hs.project_key(self.root, {}))
        link = Path(self._tmp.name) / "link"
        link.symlink_to(self.root)
        self.assertEqual(key, hs.project_key(link, {}))  # the real path, so a link gives the same project

    def test_the_key_and_the_id_hold_no_path_and_no_user_name(self):
        key = hs.project_key(self.root, {})
        sid = hs.helper_session_id(key, "builder")
        for text in (key, sid):
            self.assertNotIn(os.path.basename(str(self.root)), text)
            self.assertNotIn(os.environ.get("USER", "\x01"), text)
            self.assertNotIn("/", text)

    def test_a_bad_deploy_word_is_not_used(self):
        for bad in ("", "x" * 65, "a\x00b", "a\nb"):
            self.assertTrue(hs.project_key(self.root, {hs.ENV_PROJECT: bad}).startswith("root-"))


class RuleTests(unittest.TestCase):
    def test_claude_takes_part_unless_it_says_false(self):
        self.assertTrue(hs.applies("claude-code", None))
        self.assertTrue(hs.applies("claude-code", True))
        self.assertFalse(hs.applies("claude-code", False))

    def test_muse_and_kiro_take_part_unless_they_say_false(self):
        for platform in ("muse", "kiro"):  # every helper is assumed to resume (the owner, 2026-12-18)
            self.assertTrue(hs.applies(platform, None))
            self.assertTrue(hs.applies(platform, True))
            self.assertFalse(hs.applies(platform, False))

    def test_platforms_with_no_session_flag_do_not(self):
        for platform in ("opencode", "auggie", "qwen"):  # G-0388, G-0391: the built and trial route platforms take part; auggie and qwen have no session shape
            self.assertFalse(hs.applies(platform, True))

    def test_no_platform_is_listed_as_unable_to_resume_without_a_recorded_fact(self):
        self.assertEqual(hs.NO_RESUME, ())

    def test_the_flags_are_the_platforms_own(self):
        # G-0398 (Q-1160): the CLI makes the id of Claude Code and Muse; a first turn carries no id word, a later one resumes it
        self.assertEqual(hs.flags("claude-code", "ID", False), [])
        self.assertEqual(hs.flags("claude-code", "ID", True), ["--resume", "ID"])
        self.assertEqual(hs.flags("claude-code", None, True), [])
        self.assertEqual(hs.flags("muse", "ID", False), [])
        self.assertEqual(hs.flags("muse", "ID", True), ["--session-id", "ID"])
        self.assertEqual(hs.flags("kiro", "ID", False), [])  # Kiro makes its own id: the first start has no flag
        self.assertEqual(hs.flags("kiro", "ID", True), ["--resume"])  # `kiro-cli chat --resume`
        self.assertEqual(hs.flags("opencode", "ID", True), [])


class StartAndResumeTests(Base):
    def test_the_first_start_creates_and_the_second_resumes_the_same_id(self):
        with self.use() as first:
            self.assertEqual(first.flags, [])  # G-0398: no id of ours on a first turn
            self.assertIsNone(first.line)
            self.assertTrue(first.note_start(cli_id=MADE))  # the id the CLI made, grabbed from its run
        self.store(MADE)  # the CLI wrote its own session file
        with self.use() as second:
            self.assertEqual(second.flags, ["--resume", MADE])
            self.assertIsNone(second.line)

    def test_a_record_with_no_id_of_the_cli_creates_again_and_says_nothing(self):
        with self.use() as first:
            first.note_start()  # a run that printed no id
        with self.use() as second:
            self.assertFalse(second.resume)
            self.assertEqual(second.flags, [])
            self.assertIsNone(second.line)

    def test_every_role_of_one_helper_name_shares_the_id_and_a_helper_with_another_name_does_not(self):
        with self.use("c") as a:
            ida = a.id
        with self.use("c") as b:
            self.assertEqual(b.id, ida)
        with self.use("other") as same:  # G-0382: every agent of one helper CLI has the one session
            self.assertEqual(same.id, ida)
        with self.use("other", "muse") as c:  # a different helper CLI has its own
            self.assertNotEqual(c.id, ida)

    def test_another_project_never_resumes_this_session(self):
        with self.use() as a:
            a.note_start(cli_id=MADE)
        self.store(MADE)
        self.env = {hs.ENV_PROJECT: "proj-b"}
        with self.use() as b:
            self.assertNotEqual(b.id, MADE)
            self.assertEqual(b.flags, [])  # a new session: the record of proj-a is not proj-b's

    def test_a_record_that_names_a_session_the_store_lost_starts_a_new_one_with_the_fixed_line(self):
        with self.use() as a:
            a.note_start(cli_id=MADE)
        with self.use() as b:  # no file in the store
            self.assertEqual(b.line, hs.LINE_LOST)
            self.assertEqual(b.line, "Session: not found, started a new one.")
            self.assertEqual(b.flags, [])
            self.assertTrue(b.note_start())
            self.assertEqual(hs.read_record(self.root, "shared-claude-code")["count"], 2)  # G-0382: the one session of the CLI

    def test_a_first_ever_start_says_nothing_about_a_lost_session(self):
        with self.use() as a:
            self.assertIsNone(a.line)
            self.assertEqual(a.flags, [])
            self.assertFalse(a.resume)

    def test_a_run_that_never_started_leaves_no_record_to_find_lost_later(self):
        # a refused or asked run (exit 2, 3, 64) does not call note_start, so the next start is a first start again
        with self.use() as a:
            self.assertIsNone(a.line)
        with self.use() as b:
            self.assertIsNone(b.line)
            self.assertIsNone(hs.read_record(self.root, "c"))

    def test_the_record_holds_names_only(self):
        with self.use() as a:
            a.note_start()
        record = hs.read_record(self.root, "shared-claude-code")  # G-0382: the one session of the CLI
        self.assertEqual(set(record), {"agent", "platform", "project", "generation", "started", "count"})
        self.assertEqual(record["count"], 1)
        self.assertRegex(record["started"], r"^\d{4}-\d\d-\d\d$")
        self.assertNotIn(str(self.root), json.dumps(record))

    def test_a_corrupt_record_reads_as_none_and_never_stops_a_start(self):
        folder = self.root / hs.STATE_DIR
        folder.mkdir(parents=True)
        for text in ("{not json", "[]", '{"agent": "c"}', json.dumps({"agent": "c", "platform": "claude-code", "project": "proj-a",
                                                                     "generation": -1, "started": "x", "count": 0})):
            (folder / "c.json").write_text(text, encoding="utf-8")
            self.assertIsNone(hs.read_record(self.root, "c"))
            with self.use() as s:
                self.assertEqual(s.flags, [])

    def test_a_record_that_cannot_be_written_is_ignored(self):
        with self.use() as a:
            os.chmod(self.root / hs.STATE_DIR, 0o500)
            try:
                if os.access(self.root / hs.STATE_DIR, os.W_OK):
                    self.skipTest("this user can write a read only folder")
                self.assertFalse(a.note_start())
            finally:
                os.chmod(self.root / hs.STATE_DIR, 0o700)

    def test_muse_with_session_true_carries_its_one_flag_each_time(self):
        with self.use("m", "muse", True) as a:
            self.assertEqual(a.flags, [])  # G-0398: the first turn names no id, the CLI makes it
            a.note_start(cli_id=MADE)
        with self.use("m", "muse", True) as b:
            self.assertEqual(b.flags, ["--session-id", MADE])
        with self.use("m", "muse", True) as c:
            c.note_start(cli_id=MADE, cwd="probe")  # made in the probe folder: the agent's own folder cannot resume it
        with self.use("m", "muse", True) as d:
            self.assertTrue(d.made_elsewhere())  # the probe itself still resumes it in its own folder
            d.create_here()  # an agent run creates a session of its own
            self.assertEqual(d.flags, [])
            self.assertFalse(d.resume)

    def test_a_platform_or_agent_that_does_not_take_part_gets_none(self):
        with self.use("o", "opencode", True) as s:
            self.assertIsNone(s)
        with self.use("c", "claude-code", False) as s:
            self.assertIsNone(s)
        with self.use("m", "muse", False) as s:
            self.assertIsNone(s)

    def test_kiro_first_start_creates_and_a_later_start_resumes(self):
        with self.use("k", "kiro") as a:
            self.assertEqual(a.flags, [])
            self.assertFalse(a.resume)
            a.note_start()
        with self.use("k", "kiro") as b:
            self.assertTrue(b.resume)
            self.assertEqual(b.flags, ["--resume"])

    def test_muse_without_a_session_word_takes_part_and_resumes_the_same_id(self):
        with self.use("m", "muse", None) as a:
            self.assertEqual(a.flags, [])
            a.note_start(cli_id=MADE)
        with self.use("m", "muse", None) as b:
            self.assertTrue(b.resume)
            self.assertEqual(b.flags, ["--session-id", MADE])


class LockTests(Base):
    def test_a_second_start_waits_a_bounded_time_then_is_busy_and_never_gets_a_second_session(self):
        slept = []
        clock = {"t": 0.0}

        def sleep(seconds):
            slept.append(seconds)
            clock["t"] += seconds

        with self.use() as holder:
            self.assertTrue(holder.locked)
            with self.use(wait_s=3, poll_s=1.0, sleep=sleep, clock=lambda: clock["t"]) as second:
                self.assertTrue(second.busy)
                self.assertEqual(second.flags, [])  # no id of ours: there is no second session
                self.assertFalse(second.note_start())  # never a second writer
            self.assertEqual(slept, [1.0, 1.0, 1.0])  # bounded, by the injected sleep, no busy loop

    def test_there_is_no_separate_session_line_any_more(self):
        # n52 (e2e58 G3) added a line named LINE_BUSY. It is not the old line: it says the record moved to a new generation and the NEXT run starts a fresh
        # session. No second session starts beside the open one. The old name was only a way to find the old line, so the test pins the old words.
        self.assertNotIn("separate", hs.LINE_BUSY)
        self.assertNotIn("separate", hs.LINE_BUSY_NONE)
        self.assertNotIn("started a separate one", (REPO / "umwayi" / "helpersession.py").read_text(encoding="utf-8"))
        self.assertEqual(hs.LINE_SKIPPED, "Session: helper busy and no other helper free, the run was not started.")

    def test_the_lock_is_released_after_the_run_and_after_an_error(self):
        with self.use() as a:
            self.assertTrue(a.locked)
        with self.use(wait_s=0) as b:
            self.assertTrue(b.locked)
        with self.assertRaises(RuntimeError):
            with self.use() as c:
                self.assertTrue(c.locked)
                raise RuntimeError("the run failed")
        with self.use(wait_s=0) as d:
            self.assertTrue(d.locked)

    def test_a_holder_that_died_frees_the_lock(self):
        import subprocess
        code = ("import sys; sys.path.insert(0, %r); from umwayi import helpersession as hs; "
                "s = hs.use(%r, 'c', 'claude-code', environ=%r, home=%r).__enter__(); import os; os._exit(0)"
                % (str(REPO), str(self.root), self.env, str(self.home)))
        subprocess.run([sys.executable, "-c", code], check=True, timeout=60)
        with self.use(wait_s=0) as s:
            self.assertTrue(s.locked)

    def test_two_different_helpers_do_not_block_each_other(self):
        with self.use("a", "claude-code") as a, self.use("b", "muse", wait_s=0) as b:  # G-0382: two agents of one CLI share its one session, two CLIs do not
            self.assertTrue(a.locked and b.locked)


class FakeAgent:
    def __init__(self, name, platform, writes=False):
        self.name, self.platform, self.writes = name, platform, writes


class RedirectTests(Base):
    def go(self, agents_, agent, may_see):
        """redirect_names with the row the goal loop would give it (seats.redirect_row)."""
        from umwayi import seats
        return hs.redirect_names(self.root, agents_, agent, 100, may_see=may_see, row=seats.redirect_row(self.root, 100))

    def test_no_row_means_nobody_to_go_to(self):
        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex")]
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UMWAYI_ROW", None)
            self.assertEqual(hs.redirect_names(self.root, agents_, agents_[0], 100, may_see=lambda n: True), [])
            self.assertEqual(hs.redirect_names(self.root, agents_, agents_[0], 100, may_see=lambda n: True, row=[]), [])

    def test_the_row_comes_from_the_environment_word_when_not_given(self):
        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex"), FakeAgent("oc", "opencode")]
        with unittest.mock.patch.dict(os.environ, {"UMWAYI_ROW": " claude-code, opencode ,,"}):
            self.assertEqual(hs.row_from_environ(), ["claude-code", "opencode"])
            self.assertEqual(hs.redirect_names(self.root, agents_, agents_[1], 100, may_see=lambda n: True), ["cc", "oc"])

    def test_seats_row_excludes_a_limited_helper_and_starts_with_claude_code(self):
        from umwayi import seats
        self.row(used_up={"codex": 500})
        self.assertEqual(seats.redirect_row(self.root, 100), ["claude-code", "opencode"])

    def test_seats_row_with_a_bad_routes_file_is_claude_code_only(self):
        from umwayi import routeswitch as rsw
        from umwayi import seats
        with unittest.mock.patch.object(rsw, "read_state", lambda root: {"ok": False}):
            self.assertEqual(seats.redirect_row(self.root, 100), ["claude-code"])

    def test_seats_row_with_no_routes_file_never_raises(self):
        from umwayi import seats
        got = seats.redirect_row(self.root, 100)
        self.assertEqual(got[0], "claude-code")

    def test_seats_row_fault_gives_an_empty_row(self):
        from umwayi import routeswitch as rsw
        from umwayi import seats

        def boom(root):
            raise RuntimeError("x")

        with unittest.mock.patch.object(rsw, "read_state", boom):
            self.assertEqual(seats.redirect_row(self.root, 100), [])

    def test_the_goal_loop_gives_the_child_the_row_only_with_seats_on(self):
        import types
        from umwayi import goalrun
        run = types.SimpleNamespace(root=self.root)
        put = goalrun._Run.put_row
        with unittest.mock.patch.dict(os.environ, {"UMWAYI_SEATS": "1"}):
            env = {}
            put(run, env)
            self.assertTrue(env["UMWAYI_ROW"].startswith("claude-code"))
        with unittest.mock.patch.dict(os.environ, {}):
            os.environ.pop("UMWAYI_SEATS", None)
            env = {}
            put(run, env)
            self.assertNotIn("UMWAYI_ROW", env)

    def test_a_fault_in_the_row_leaves_the_word_unset(self):
        import types
        from umwayi import goalrun, seats
        run = types.SimpleNamespace(root=self.root)
        with unittest.mock.patch.dict(os.environ, {"UMWAYI_SEATS": "1"}), \
                unittest.mock.patch.object(seats, "redirect_row_checked", side_effect=RuntimeError("x")):
            env = {"UMWAYI_ROW": "stale"}
            goalrun._Run.put_row(run, env)
            self.assertNotIn("UMWAYI_ROW", env)

    def test_the_helper_session_module_never_names_the_switch(self):
        text = (Path(hs.__file__)).read_text(encoding="utf-8")
        self.assertNotIn("route" + "switch", text)

    def row(self, used_up=None, pool=("codex", "opencode")):
        from umwayi import routeswitch as rsw
        self._p = [unittest.mock.patch.object(rsw, "pool", lambda root: tuple(pool)),
                   unittest.mock.patch.object(rsw, "read_state",
                                              lambda root: {"ok": True, "used_up": dict(used_up or {}), "seats": [None] * 3,
                                                            "switches": []})]
        for x in self._p:
            x.start()
            self.addCleanup(x.stop)

    def test_the_next_free_helper_of_the_row_is_listed_in_order(self):
        self.row()
        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex"), FakeAgent("oc", "opencode")]
        got = self.go(agents_, agents_[0], lambda n: True)
        self.assertEqual(got, ["cx", "oc"])

    def test_a_limited_helper_is_skipped(self):
        self.row(used_up={"codex": 500})
        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex"), FakeAgent("oc", "opencode")]
        self.assertEqual(self.go(agents_, agents_[0], lambda n: True), ["oc"])

    def test_the_data_rule_decides_for_every_candidate(self):
        self.row()
        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex"), FakeAgent("oc", "opencode")]
        asked = []

        def ask(name):
            asked.append(name)
            return name == "oc"

        self.assertEqual(self.go(agents_, agents_[0], ask), ["oc"])
        self.assertEqual(asked, ["cx", "oc"])

    def test_a_writer_goes_only_to_a_writer_and_the_busy_agent_never_to_itself(self):
        self.row()
        agents_ = [FakeAgent("cc", "claude-code", True), FakeAgent("cx", "codex", False), FakeAgent("cw", "codex", True)]
        self.assertEqual(self.go(agents_, agents_[0], lambda n: True), ["cw"])
        self.assertEqual(self.go(agents_, agents_[2], lambda n: True), ["cc"])

    def test_a_fault_gives_no_candidate(self):
        self.row()

        def boom(name):
            raise RuntimeError("x")

        agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex")]
        self.assertEqual(self.go(agents_, agents_[0], boom), [])

    def test_a_bad_routes_file_leaves_only_claude_code(self):
        from umwayi import routeswitch as rsw
        with unittest.mock.patch.object(rsw, "read_state", lambda root: {"ok": False}):
            agents_ = [FakeAgent("cc", "claude-code"), FakeAgent("cx", "codex"), FakeAgent("cx2", "claude-code")]
            self.assertEqual(self.go(agents_, agents_[1], lambda n: True), ["cc"])


class RunAgentBusyTests(Base):
    """The whole `run_agent` path with fakes: what a role sees when its helper is busy."""

    def setUp(self):
        super().setUp()
        import unittest.mock as m
        self.m = m
        self.started = []

        class FakeRun:
            model_gone_name = None
            model_used_up = False

            def __init__(s, root, agent, prompt, clock, **kw):
                s.agent, s.session, s.options = agent, kw.get("session"), kw.get("options")

            def go(s):
                owner.started.append((s.agent.name, None if s.session is None else list(s.session.flags)))
                return agents.Result(0, ["ran " + s.agent.name])

        owner = self
        a = agents
        self.patches = [
            m.patch.object(a, "_Run", FakeRun),
            m.patch.object(a, "load", lambda root, given=None: [claude_agent(name="c"), muse_agent(name="d", command="x")]),  # G-0382: d is another helper CLI: two Claude agents share one session
            m.patch.object(a, "with_workdir", lambda root, ag, wd: ag),
            m.patch.object(a, "check_prompt", lambda p, platform: p),
            m.patch.object(a, "check_options", lambda ag, cap, model, effort: a.RunOptions()),
            m.patch.object(hs, "project_key", lambda root, environ=None: "proj-a"),
            m.patch.object(hs, "WAIT_S", 0),
        ]
        for x in self.patches:
            x.start()
            self.addCleanup(x.stop)
        self.find = a.find

    def run_c(self, redirect=None, seats=True):
        env = {hs.ENV_SEATS: "1"} if seats else {}
        with self.m.patch.dict(os.environ, env, clear=False):
            if not seats:
                os.environ.pop(hs.ENV_SEATS, None)
            with self.m.patch.object(hs, "redirect_names", lambda *a, **k: list(redirect or [])):
                return agents.run_agent(self.root, "c", "do it", lambda: "2026-12-18")

    def test_a_free_helper_just_runs(self):
        result = self.run_c(["d"])
        self.assertEqual(result.code, 0)
        self.assertEqual([n for n, _ in self.started], ["c"])

    def test_a_busy_helper_sends_the_role_to_the_next_free_helper_with_one_line(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.home):
            with self.m.patch.object(hs, "project_key", lambda root, environ=None: "proj-a"):
                result = self.run_c(["d"])
        self.assertEqual([n for n, _ in self.started], ["d"])
        self.assertEqual(result.code, 0)
        self.assertEqual(result.lines[0], "Session: helper c is busy with another role, so helper d took this run.")

    def test_a_helper_whose_cli_is_switched_off_is_never_the_redirect_target(self):  # G-0717y (E44-05)
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.home):
            with self.m.patch.object(hs, "project_key", lambda root, environ=None: "proj-a"), \
                    self.m.patch.dict(os.environ, {"UMWAYI_CLI_MUSE": "0"}):
                result = self.run_c(["d"])
        self.assertNotIn("d", [n for n, _ in self.started])  # d is a Muse agent: nothing started under its name, so the ledger never names it
        self.assertEqual(result.code, 2)

    def test_a_busy_helper_with_no_other_free_is_not_started_with_the_fixed_line_and_exit_2(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.home):
            result = self.run_c([])
        self.assertEqual(self.started, [])
        self.assertEqual(result.code, 2)
        self.assertEqual(result.lines, ["Session: helper busy and no other helper free, the run was not started. (exit 2)"])

    def test_without_seats_a_busy_helper_waits_then_is_not_started(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.home):
            result = self.run_c(["d"], seats=False)
        self.assertEqual(self.started, [])
        self.assertEqual(result.code, 2)

    def test_the_busy_helper_is_never_started_in_a_second_session(self):
        with hs.use(self.root, "c", "claude-code", environ=self.env, home=self.home):
            self.run_c([])
        self.assertNotIn("c", [n for n, _ in self.started])


class ArgvTests(unittest.TestCase):
    def build(self, agent, session=None, task_id=None, mode=agents.RUN):
        return agents.build_argv(agent, mode, "/bin/" + agent.command, REPO, sys.executable, prompt="p", task_id=task_id,
                                 session=session)[0]

    def session(self, resume=False, platform="claude-code"):
        sid = MADE if resume else hs.helper_session_id("p", "x")
        return hs.Session("/r", "x", platform, "p", 0, sid, resume, None, None, True)

    def test_the_session_words_come_before_the_options_whose_order_callers_pin(self):
        argv = self.build(claude_agent(), session=self.session(resume=True))
        self.assertEqual(argv[-1], "p")
        i = argv.index("--resume")
        self.assertEqual(argv[i + 1], MADE)
        self.assertGreater(i, argv.index("--settings"))
        for word in ("--max-turns", "--model", "--effort"):
            if word in argv:
                self.assertGreater(argv.index(word), i)

    def test_without_a_session_the_argv_is_the_one_of_before(self):
        plain = self.build(claude_agent())
        self.assertNotIn("--session-id", plain)
        self.assertNotIn("--resume", plain)
        self.assertIn("--session-id", self.build(claude_agent(session=True), task_id="T-1"))  # the per task id of before
        self.assertIn("--no-session-persistence", self.build(claude_agent(session=False)))

    def test_a_session_adds_the_flags_for_claude(self):
        first = self.build(claude_agent(), self.session(False))
        self.assertNotIn("--session-id", first)  # G-0398: the CLI makes the id
        self.assertNotIn("--resume", first)
        again = self.build(claude_agent(), self.session(True))
        self.assertEqual(again[again.index("--resume") + 1], MADE)
        self.assertNotIn("--session-id", again)

    def test_a_session_beats_the_per_task_id(self):
        argv = self.build(claude_agent(session=True), self.session(True), task_id="T-1")
        self.assertIn("--resume", argv)
        self.assertNotIn(agents.session_id_for("T-1"), argv)

    def test_session_false_still_wins(self):
        argv = self.build(claude_agent(session=False), self.session(True))
        self.assertIn("--no-session-persistence", argv)
        self.assertNotIn("--resume", argv)

    def test_kiro_gets_resume_only_after_the_first_start(self):
        kiro = Agent(name="k", platform="kiro", command="kiro-cli", transport="cli", workdir="/w", max_turns=20)
        first = self.build(kiro, self.session(False, "kiro"))
        self.assertNotIn("--resume", first)
        again = self.build(kiro, self.session(True, "kiro"))
        self.assertIn("--resume", again)
        self.assertEqual(again[:3], ["/bin/kiro-cli", "chat", "--v3"])
        off = Agent(name="k", platform="kiro", command="kiro-cli", transport="cli", workdir="/w", max_turns=20, session=False)
        self.assertNotIn("--resume", self.build(off, self.session(True, "kiro")))

    def test_muse_gets_the_helper_id_with_its_own_flag(self):
        argv = self.build(muse_agent(session=True), self.session(True, "muse"))
        self.assertEqual(argv[argv.index("--session-id") + 1], MADE)  # G-0398: the id the CLI made, on a resume only
        self.assertNotIn("--session-id", self.build(muse_agent(session=True), self.session(False, "muse")))
        none = self.build(muse_agent())
        self.assertNotIn("--session-id", none)


class WiringTests(unittest.TestCase):
    """Every role starts through `agents.run_agent`; the wiring is read from the source."""

    def setUp(self):
        self.text = (REPO / "umwayi" / "agents.py").read_text(encoding="utf-8")

    def test_the_only_start_of_a_run_holds_the_session_lock_around_the_run(self):
        m = re.search(r"    def once\(a, text=None\):\n(?P<body>(?:        .*\n|\n)+)", self.text)
        body = m.group("body")
        m = re.search(r"    def start\(a, text, wait_s, opts=None\):\n(?P<body>(?:        .*\n|\n)+)", self.text)
        start = m.group("body")
        self.assertIn("with helpersession.use(root, a.name, a.platform", start)
        self.assertIn("result = run.go()", start)
        self.assertLess(start.index("with helpersession.use"), start.index("run.go()"))
        self.assertIn("sess.note_start(", start)  # G-0387: with the id a route CLI printed
        self.assertIn("helpersession.redirect_names", body)
        self.assertIn("helpersession.LINE_SKIPPED", body)

    def test_no_other_module_of_umwayi_starts_a_helper_with_its_own_session_words(self):
        for path in (REPO / "umwayi").glob("*.py"):
            if path.name in ("agents.py", "helpersession.py", "muse.py", "clisession.py"):  # G-0372: clisession.py holds the route CLIs' session words
                continue
            self.assertNotIn("--session-id", path.read_text(encoding="utf-8"), path.name)

    def test_the_module_imports_no_network_library_and_no_subprocess(self):
        text = (REPO / "umwayi" / "helpersession.py").read_text(encoding="utf-8")
        for word in ("import subprocess", "import socket", "import urllib", "import http", "from deploy", "import deploy"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
