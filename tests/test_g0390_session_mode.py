"""G-0390 (Q-1146, the owner 2026-12-21): both session designs are built in, and the owner switches between them.

PER AGENT is the DEFAULT: every agent name has its own record, id, context and code map. SHARED (G-0382): one session per helper CLI and
project. The switch is `shared_sessions` (the owner's `switch` command); the word `1` in UMWAYI_SHARED_SESSIONS turns shared on and
nothing turns it off."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, snapshot
from umwayi import helpersession, orient, switches

SHARED = {"UMWAYI_SHARED_SESSIONS": "1"}
PER = {}  # the default


def clean_env():
    patcher = mock.patch.dict(os.environ, {}, clear=False)
    patcher.start()
    os.environ.pop("UMWAYI_SHARED_SESSIONS", None)
    return patcher.stop


class NamesTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(clean_env())

    def test_the_default_is_per_agent(self):
        self.assertFalse(helpersession.shared(PER))
        self.assertEqual(helpersession.mode(PER), "per_agent")
        self.assertEqual(helpersession.session_name("u-guide", "claude-code", PER), "u-guide")
        self.assertEqual(helpersession.session_name("u-builder", "claude-code", PER), "u-builder")
        self.assertEqual(helpersession.session_name("u-copilot", "copilot", PER), "u-copilot")

    def test_shared_on_gives_the_cli_record(self):
        self.assertEqual(helpersession.mode(SHARED), "shared")
        self.assertEqual(helpersession.session_name("u-guide", "claude-code", SHARED), "shared-claude-code")
        self.assertEqual(helpersession.session_name("u-builder", "claude-code", SHARED), "shared-claude-code")
        self.assertEqual(helpersession.session_name("u-copilot", "copilot", SHARED), "shared-copilot")

    def test_only_the_word_one_is_on(self):
        for word in ("0", "", "true", "yes", "2"):
            self.assertFalse(helpersession.shared({"UMWAYI_SHARED_SESSIONS": word}), word)

    def test_a_platform_without_a_shared_session_has_its_agent_name_in_both_modes(self):
        self.assertEqual(helpersession.session_name("u-opencode", "opencode", PER), "u-opencode")
        self.assertEqual(helpersession.session_name("u-opencode", "opencode", SHARED), "u-opencode")

    def test_a_name_that_cannot_be_a_record_is_refused_in_per_agent_mode(self):
        for bad in ("", "../x", "a b", "-x", "a/b", "x" * 65):
            with self.assertRaises(helpersession.SessionNameError):
                helpersession.session_name(bad, "claude-code", PER)
        self.assertEqual(helpersession.session_name("../x", "claude-code", SHARED), "shared-claude-code")

    def test_the_process_environment_decides_when_none_is_given(self):
        self.assertEqual(helpersession.session_name("u-a", "muse"), "u-a")
        with mock.patch.dict(os.environ, SHARED):
            self.assertEqual(helpersession.session_name("u-a", "muse"), "shared-muse")


class RecordsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(clean_env())
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))

    def start(self, name, platform, environ, cli_id=None):
        with helpersession.use(self.root, name, platform, wait_s=0, environ=environ) as sess:
            self.assertFalse(sess.busy)
            sess.note_start(cli_id=cli_id)
            return sess.id, sess.key

    def files(self):
        return sorted(p.name for p in (Path(self.root) / ".umwayi/sessions").glob("*.json"))

    def test_two_agents_of_one_cli_have_two_records_and_two_ids_by_default(self):
        a, b = self.start("u-guide", "claude-code", PER), self.start("u-builder", "claude-code", PER)
        self.assertNotEqual(a[0], b[0])
        self.assertEqual((a[1], b[1]), ("u-guide", "u-builder"))
        self.assertEqual(self.files(), ["u-builder.json", "u-guide.json"])

    def test_two_agents_of_one_cli_have_one_record_and_one_id_when_shared(self):
        a, b = self.start("u-guide", "claude-code", SHARED), self.start("u-builder", "claude-code", SHARED)
        self.assertEqual(a, b)
        self.assertEqual(a[1], "shared-claude-code")
        self.assertEqual(self.files(), ["shared-claude-code.json"])

    def test_switching_back_and_forth_keeps_both_record_sets(self):
        own = self.start("u-guide", "muse", PER)
        shared = self.start("u-guide", "muse", SHARED)
        self.assertNotEqual(shared[0], own[0])
        self.assertEqual(self.start("u-guide", "muse", PER), own)
        self.assertEqual(self.start("u-guide", "muse", SHARED), shared)
        self.assertEqual(self.files(), ["shared-muse.json", "u-guide.json"])

    def test_the_second_turn_of_an_agent_resumes_its_own_session_only(self):
        self.start("u-guide", "copilot", PER, cli_id="aaa")
        with helpersession.use(self.root, "u-builder", "copilot", wait_s=0, environ=PER) as fresh:
            self.assertFalse(fresh.resume)  # the builder has no session of its own yet
        with helpersession.use(self.root, "u-guide", "copilot", wait_s=0, environ=PER) as again:
            self.assertTrue(again.resume)

    def test_a_route_platform_follows_the_mode(self):
        self.assertEqual(self.start("u-copilot-build", "copilot", PER)[1], "u-copilot-build")
        self.assertEqual(self.start("u-copilot", "copilot", SHARED)[1], "shared-copilot")

    def test_a_bad_name_starts_nothing_in_per_agent_mode(self):
        with helpersession.use(self.root, "../x", "claude-code", wait_s=0, environ=PER) as sess:
            self.assertTrue(sess.fault)
            self.assertTrue(sess.busy)

    def test_the_lock_is_per_record_by_default(self):
        with helpersession.use(self.root, "u-guide", "claude-code", wait_s=0, environ=PER) as one:
            with helpersession.use(self.root, "u-builder", "claude-code", wait_s=0, environ=PER) as two:
                self.assertFalse(one.busy)
                self.assertFalse(two.busy)  # two agents of one CLI may run at the same time

    def test_the_lock_is_one_when_shared(self):
        with helpersession.use(self.root, "u-guide", "claude-code", wait_s=0, environ=SHARED) as one:
            with helpersession.use(self.root, "u-builder", "claude-code", wait_s=0, environ=SHARED) as two:
                self.assertFalse(one.busy)
                self.assertTrue(two.busy)

    def test_the_records_of_the_current_mode_are_counted(self):
        self.start("u-guide", "claude-code", PER)
        self.start("u-builder", "claude-code", PER)
        self.start("u-guide", "muse", SHARED)
        self.assertEqual(helpersession.records_in_mode(self.root, SHARED), 1)
        self.assertEqual(helpersession.records_in_mode(self.root, PER), 2)
        self.assertEqual(helpersession.mode_line(self.root, PER),
                         "Session mode: per_agent (own session per agent name; shared_sessions is off), 2 record(s) of this mode")
        self.assertEqual(helpersession.mode_line(self.root, SHARED),
                         "Session mode: shared (one session per CLI; shared_sessions is on), 1 record(s) of this mode")

    def test_the_role_line_goes_in_both_modes(self):
        for env in (PER, SHARED):
            with mock.patch.dict(os.environ, env):
                self.assertTrue(helpersession.role_line("u-guide", "claude-code").startswith("Role: u-guide\n"))


MADE_IDS = {"u-guide": "11111111-1111-4111-8111-111111111111", "u-builder": "22222222-2222-4222-8222-222222222222"}  # G-0398: made by the CLI


class RefreshPerRecordTests(unittest.TestCase):
    """Per agent by default: context and code map are given again after a change, a goal change, 60 turns or 6 days, each tracked
    per record, and one agent's refresh never marks another's."""

    def setUp(self):
        self.addCleanup(clean_env())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "CLAUDE.md").write_text("# Rules\nunique phrase of the context\n", encoding="utf-8")
        (self.root / "main-goal.md").write_text("# Goal\nunique phrase of the goal\n", encoding="utf-8")
        patch = mock.patch.object(orient, "reads_user_text", lambda root, name: True)
        patch.start()
        self.addCleanup(patch.stop)
        sids = {MADE_IDS[name]: name for name in MADE_IDS}  # G-0398: the ids the CLI made
        patch = mock.patch.object(helpersession, "claude_session_exists", lambda s, home: s in sids)
        patch.start()
        self.addCleanup(patch.stop)

    def turn(self, name, today=None):
        agent = types.SimpleNamespace(name=name, platform="claude-code", model=None)
        with helpersession.use(self.root, name, "claude-code", wait_s=0, environ=PER) as sess:
            text, line, size, mode = orient.for_start(self.root, agent, sess, "Do the task.", environ=PER)
            sess.note_start(cli_id=MADE_IDS[name])
            if mode in ("full", "refresh"):
                sess.note_oriented(size)
            return mode, sess.reason

    def test_a_new_agent_gets_everything_and_the_next_turn_is_not_due(self):
        self.assertEqual(self.turn("u-guide"), ("full", "new"))
        self.assertEqual(self.turn("u-guide")[0], None)

    def test_the_trigger_a_change_of_the_context(self):
        self.turn("u-guide")
        self.turn("u-guide")
        (self.root / "CLAUDE.md").write_text("# Rules\nchanged\n", encoding="utf-8")
        self.assertEqual(self.turn("u-guide"), ("refresh", "changed"))

    def test_the_trigger_a_goal_change(self):
        self.turn("u-guide")
        self.turn("u-guide")
        (self.root / "main-goal.md").write_text("# Goal\nanother goal\n", encoding="utf-8")
        self.assertEqual(self.turn("u-guide"), ("refresh", "goal changed"))

    def test_the_trigger_sixty_turns(self):
        self.turn("u-guide")
        record = helpersession.read_record(self.root, "u-guide")
        record["count"] = record["oriented"]["turns"] + orient.REFRESH_TURNS
        helpersession._write_record(self.root, "u-guide", record)
        self.assertEqual(self.turn("u-guide")[0], "refresh")

    def test_the_trigger_six_days(self):
        self.turn("u-guide")
        record = helpersession.read_record(self.root, "u-guide")
        record["oriented"]["date"] = "2000-01-01"
        helpersession._write_record(self.root, "u-guide", record)
        self.assertEqual(self.turn("u-guide")[0], "refresh")
        self.assertEqual(orient.REFRESH_DAYS, 6)

    def test_one_agents_refresh_never_marks_another(self):
        self.turn("u-guide")
        self.turn("u-builder")
        self.turn("u-guide")
        self.turn("u-builder")
        (self.root / "CLAUDE.md").write_text("# Rules\nchanged\n", encoding="utf-8")
        before = helpersession.read_record(self.root, "u-builder")["oriented"]
        self.assertEqual(self.turn("u-guide"), ("refresh", "changed"))  # the guide is refreshed
        self.assertEqual(helpersession.read_record(self.root, "u-builder")["oriented"], before)  # the builder's record is untouched
        self.assertEqual(self.turn("u-builder"), ("refresh", "changed"))  # the builder is still due on its own count

    def test_each_record_counts_its_own_turns(self):
        for _ in range(3):
            self.turn("u-guide")
        self.turn("u-builder")
        self.assertGreater(helpersession.read_record(self.root, "u-guide")["count"],
                           helpersession.read_record(self.root, "u-builder")["count"])


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(clean_env())
        self.store = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.store, ignore_errors=True))

    def test_the_owner_command_accepts_the_name_and_the_flag_is_read(self):
        self.assertIn("shared_sessions", container.switches_names())
        self.assertNotIn("per_agent_sessions", container.switches_names())
        self.assertTrue(snapshot.set_switch(self.store, "shared_sessions", True))
        self.assertIn("shared_sessions", snapshot.switches_asked(self.store))
        self.assertTrue(snapshot.set_switch(self.store, "shared_sessions", False))
        self.assertNotIn("shared_sessions", snapshot.switches_asked(self.store))

    def test_switch_set_says_it_and_a_wrong_name_is_refused(self):
        lines = []
        project = mock.Mock(id="self")
        self.assertEqual(container.switch_set(project, self.store, "shared_sessions", True, out=lines.append)["exit"], 0)
        self.assertIn("switch shared_sessions is now on", lines[0])
        self.assertEqual(container.switch_set(project, self.store, "per_agent_sessions", True, out=lines.append)["exit"], 64)

    def test_the_state_shows_only_when_on(self):
        project = mock.Mock(id="self")
        self.assertNotIn("shared_sessions", container.switch_states(project, self.store, {}))
        snapshot.set_switch(self.store, "shared_sessions", True)
        self.assertTrue(container.switch_states(project, self.store, {})["shared_sessions"])

    def test_the_environment_can_turn_it_on_and_never_off(self):
        self.assertTrue(switches.mode_is_on({"UMWAYI_SHARED_SESSIONS": "1"}, set()))
        self.assertFalse(switches.mode_is_on({"UMWAYI_SHARED_SESSIONS": "0"}, set()))
        self.assertTrue(switches.mode_is_on({"UMWAYI_SHARED_SESSIONS": "0"}, {"shared_sessions"}))
        self.assertFalse(switches.mode_is_on({}, set()))

    def test_the_first_line_is_as_before_by_default_and_names_the_mode_when_shared(self):
        states = {"session_probe": False, "model_rows": False, "seed_goal": True, "seed_queue": True}
        self.assertEqual(switches.first_line(states), "Switches: session_probe off, model_rows off, seed_goal on, seed_queue on")
        self.assertEqual(switches.first_line(dict(states, shared_sessions=True)),
                         "Switches: session_probe off, model_rows off, seed_goal on, seed_queue on, shared_sessions on")

    def test_the_child_environment_carries_the_word_only_when_on(self):
        project = mock.Mock(home="/h", user="u")
        with mock.patch.object(container, "token_allowed", return_value=False):
            self.assertNotIn("UMWAYI_SHARED_SESSIONS", container.child_environ(project, {}))
            self.assertEqual(container.child_environ(project, SHARED)["UMWAYI_SHARED_SESSIONS"], "1")

    def test_the_refresh_rule_is_unchanged(self):
        self.assertEqual((orient.REFRESH_TURNS, orient.REFRESH_DAYS), (60, 6))


class SliceTests(unittest.TestCase):
    """The slice prints the mode once, passes the word to the driver child and puts the process environment back."""

    def setUp(self):
        self.addCleanup(clean_env())
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        self.home, self.store = base / "home", base / "store"
        (self.home / "root" / ".umwayi").mkdir(parents=True)
        self.proj = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None, kind="x")
        self.out, self.driver_env, self.seen = [], {}, []

    def go(self):
        def run(argv, **kw):
            if "deploy.driver" in " ".join(argv):
                self.driver_env = dict(kw.get("env") or {})
                self.seen.append(os.environ.get("UMWAYI_SHARED_SESSIONS"))
            return 0

        with mock.patch("deploy.container.signin_report", return_value={"lines": [], "deferred": False, "unchecked": [],
                                                                       "installed": ["claude"], "signed": 3}), \
                mock.patch("deploy.container.as_user", side_effect=lambda p, a: a), \
                mock.patch("deploy.container.session_probe_step", mock.Mock(return_value={})):
            container.run_slice(self.proj, 600, str(self.store), run=run, exists=lambda u: True, environ={"PATH": "/bin"},
                                out=self.out.append, which=lambda c: None, now=lambda: 1_800_000_000, chown=lambda *a: None,
                                owner_of=lambda p: None, logins=str(self.home))

    def test_per_agent_is_the_default_and_the_line_says_so(self):
        self.go()
        self.assertIn("Session mode: per_agent (own session per agent name; shared_sessions is off), 0 record(s) of this mode", self.out)
        self.assertNotIn("UMWAYI_SHARED_SESSIONS", self.driver_env)
        self.assertFalse([x for x in self.out if x.startswith("Switch: shared_sessions")])
        self.assertTrue(self.out[0].startswith("Switches: session_probe off"))
        self.assertNotIn("shared_sessions", self.out[0])

    def test_shared_on_says_so_passes_the_word_on_and_restores_the_environment(self):
        snapshot.set_switch(self.store, "shared_sessions", True)
        self.go()
        self.assertTrue(self.out[0].endswith("shared_sessions on"))
        self.assertIn("Session mode: shared (one session per CLI; shared_sessions is on), 0 record(s) of this mode", self.out)
        self.assertTrue([x for x in self.out if x.startswith("Switch: shared_sessions on")])
        self.assertEqual(self.driver_env.get("UMWAYI_SHARED_SESSIONS"), "1")
        self.assertEqual(self.seen, ["1"])
        self.assertNotIn("UMWAYI_SHARED_SESSIONS", os.environ)

    def test_the_mode_line_comes_after_the_switch_lines(self):
        self.go()
        lines = [i for i, x in enumerate(self.out) if x.startswith("Switch: ") or x.startswith("Session mode:")]
        self.assertTrue(self.out[lines[-1]].startswith("Session mode"))


if __name__ == "__main__":
    unittest.main()
