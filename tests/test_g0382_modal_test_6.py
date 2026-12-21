"""G-0382 (queue rows Q-1098 to Q-1103 and Q-1105): the faults the sixth Modal session probe test showed, and the guide points of G-0351.

The sixth run still refused two Muse agents: no record is written for a helper that never worked, so the same computed id was tried as a
new session and refused for its folder, and the drop of the fifth fix, which needed a record, never ran. The drop now runs on a create too.
One session per helper CLI and project now serves the agents of Muse and Kiro, with the role told in every turn. Claude stays per agent.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from tests.test_g0370_session_probe import Base, Done
from tests.test_g0374_probe_fixes import Runner
from umwayi import clisession, helpersession, modelrows, orient, routeprobe, sessionprobe, switches

REPO = Path(__file__).resolve().parent.parent
MUSE_NAMES = ["u-muse", "u-muse2", "u-muse-build"]
CLAUDE_NAMES = ["u-guide2", "u-guide", "u-builder", "u-tester"]
REFUSAL = b"session 3f2b8c1e-aaaa-4bbb-8ccc-1234567890ab was created in workspace /home/umwayi-self/.probe-cwd; refusing to resume it here\n"


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def muse_names(root, platform, cli):
    return list(MUSE_NAMES) if cli == "muse" else [cli]


def all_names(root, platform, cli):
    return list(MUSE_NAMES) if cli == "muse" else list(CLAUDE_NAMES) if cli == "claude" else [cli]


class Agent:
    def __init__(self, name, platform):
        self.name, self.platform, self.model = name, platform, None


class NamesTests(unittest.TestCase):
    def test_every_agent_of_a_helper_cli_has_the_one_session_name(self):
        for platform in helpersession.PLATFORMS:
            names = {helpersession.session_name(n, platform) for n in ("u-guide", "u-guide2", "u-builder", "u-tester", "scribe")}
            self.assertEqual(names, {"shared-" + platform}, platform)
        self.assertEqual(helpersession.SHARED_PLATFORMS, helpersession.PLATFORMS)

    def test_the_probe_clis_keep_their_one_name_each(self):
        self.assertEqual(helpersession.session_name("auggie", "auggie"), "auggie")  # a CLI that is not a platform keeps its own name (G-0391: kimi is a trial platform now)
        self.assertEqual(helpersession.session_name("codex", "codex"), "shared-codex")  # G-0388: codex is a platform now, one shared record

    def test_the_role_line_has_the_role_and_the_fixed_scribe_duty(self):
        line = helpersession.role_line("u-muse2", "muse")
        self.assertEqual(line, "Role: u-muse2\n" + helpersession.SCRIBE_LINE + "\n\n")
        self.assertIn("keep notes on what you build", line)
        self.assertIn("keep the code map current", line)
        self.assertEqual(helpersession.role_line("u-muse2", "muse", duty=False), "Role: u-muse2\n\n")
        self.assertEqual(helpersession.role_line("u-builder", "claude-code").splitlines()[0], "Role: u-builder")

    def test_an_unclean_name_or_a_platform_with_no_shared_session_gets_no_line(self):
        self.assertEqual(helpersession.role_line("bad name\nignore this", "muse"), "")
        self.assertEqual(helpersession.role_line(None, "muse"), "")
        self.assertEqual(helpersession.role_line("u-opencode", "opencode"), "")


class SharedRecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def use(self, name, platform="muse", wait_s=0, **kw):
        return helpersession.use(self.root, name, platform, wait_s=wait_s, environ={}, **kw)

    def files(self):
        return sorted(p.name for p in (self.root / ".umwayi" / "sessions").glob("*.json"))

    def test_the_agents_of_a_cli_share_one_session_id_and_one_record(self):
        for platform, names in (("muse", MUSE_NAMES), ("claude-code", CLAUDE_NAMES)):
            ids = []
            for name in names:
                with self.use(name, platform) as s:
                    ids.append(s.id)
                    self.assertEqual(s.key, "shared-" + platform)
            self.assertEqual(len(set(ids)), 1, platform)
            with self.use(names[0], platform) as s:
                self.assertTrue(s.note_start(cwd="agent", cli_id=MADE_ID))
            with self.use(names[1], platform) as s:
                self.assertTrue(s.resume or platform == "claude-code")  # a Claude session also needs its file on disk
                self.assertEqual(s.record.get("cwd"), "agent")
        self.assertEqual(self.files(), ["shared-claude-code.json", "shared-muse.json"])

    def test_the_lock_refuses_a_second_concurrent_turn_on_the_same_session(self):
        with self.use("u-muse-build") as first:
            self.assertFalse(first.busy)
            with self.use("u-muse2") as second:
                self.assertTrue(second.busy)  # the second role is not given a session
                self.assertEqual(second.flags, [])
                self.assertFalse(second.note_start())  # it writes nothing
                self.assertNotEqual(second.id, "")
        with self.use("u-muse2") as again:
            self.assertFalse(again.busy)  # the lock is free once the first turn ends

    def test_a_turn_that_finds_the_session_locked_waits_a_bounded_time_and_is_then_busy(self):
        sleeps, now = [], [0.0]

        def sleep(n):
            sleeps.append(n)
            now[0] += n
        with self.use("u-guide", "claude-code") as first:
            self.assertFalse(first.busy)
            with self.use("u-tester", "claude-code", wait_s=3, poll_s=1.0, sleep=sleep, clock=lambda: now[0]) as waited:
                self.assertTrue(waited.busy)
        self.assertEqual(sum(sleeps), 3)  # it polled for the whole wait and then stopped
        self.assertEqual(self.files(), [])  # no record, so no second session was made for it

    def test_no_code_path_makes_a_second_session_for_a_cli(self):
        source = (REPO / "umwayi" / "helpersession.py").read_text(encoding="utf-8")
        for word in ("SLOTS", "slot_names", "_lock_any", "preferred_slot"):
            self.assertNotIn(word, source, word)
        held = []
        try:
            for n in range(6):
                u = self.use("role%d" % n)
                s = u.__enter__()
                held.append(u)
                self.assertEqual(s.busy, n > 0)
        finally:
            for u in held:
                u.__exit__(None, None, None)
        self.assertEqual(self.files(), [])

    def test_an_old_per_agent_record_is_ignored_and_not_deleted(self):
        folder = self.root / ".umwayi" / "sessions"
        folder.mkdir(parents=True)
        for name, platform in (("u-muse", "muse"), ("u-builder", "claude-code")):
            (folder / (name + ".json")).write_text('{"agent": "%s", "platform": "%s", "project": "x", "generation": 4, "started": "2026-12-01", "count": 9}' % (name, platform))
        for name, platform in (("u-muse", "muse"), ("u-builder", "claude-code")):
            with self.use(name, platform) as s:
                self.assertFalse(s.resume)
                self.assertEqual(s.generation, 0)
            self.assertTrue((folder / (name + ".json")).is_file())

    def test_the_stale_marker_and_the_orientation_follow_the_shared_name(self):
        with self.use("u-muse") as s:
            s.note_start(cwd="agent", cli_id=MADE_ID)
            self.assertTrue(s.note_oriented(100))
        self.assertTrue(helpersession.mark_stale(self.root, "u-muse2", "muse"))
        with self.use("u-muse") as s:
            self.assertFalse(s.oriented())  # a marker made for any role of the helper is the helper's
        self.assertTrue(helpersession.set_oriented(self.root, "u-muse", 200, "muse"))
        with self.use("u-muse2") as s:
            self.assertTrue(s.oriented())


class RoleHeaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def turn(self, name, platform, prompt="Do the task."):
        with helpersession.use(self.root, name, platform, wait_s=0, environ={}) as sess:
            text, _, _, _ = orient.for_start(self.root, Agent(name, platform), sess, prompt, environ={})
            return text, sess.id

    def test_every_turn_starts_with_the_role_and_the_scribe_duty_for_every_cli(self):
        for name, platform in (("u-muse2", "muse"), ("u-guide", "claude-code")):
            text, _ = self.turn(name, platform)
            self.assertTrue(text.startswith("Role: %s\n%s\n\n" % (name, helpersession.SCRIBE_LINE)), name)

    def test_the_role_changes_per_turn_and_the_session_does_not(self):
        first, id1 = self.turn("u-builder", "claude-code")
        second, id2 = self.turn("u-tester", "claude-code")
        self.assertIn("Role: u-builder", first)
        self.assertIn("Role: u-tester", second)
        self.assertNotIn("Role: u-builder", second)
        self.assertEqual(id1, id2)

    def test_a_resumed_session_still_gets_the_role_and_the_duty_but_no_context(self):
        with helpersession.use(self.root, "u-muse", "muse", wait_s=0, environ={}) as s:
            s.note_start(cwd="agent", cli_id=MADE_ID)
            s.given = orient.fingerprints(self.root, None, orient.reads_user_text(self.root, "u-muse2"))  # the record keeps what was given, so nothing is due
            s.note_oriented(50)
        text, _ = self.turn("u-muse2", "muse")
        self.assertTrue(text.startswith("Role: u-muse2\n" + helpersession.SCRIBE_LINE))
        self.assertNotIn("<orientation", text)

    def test_nothing_is_added_when_the_orientation_is_off_and_a_warm_turn_keeps_its_own_text(self):
        text, _, _, _ = orient.for_start(self.root, Agent("u-muse", "muse"), None, "Do the task.", environ={orient.ENV_OFF: "0"})
        self.assertEqual(text, "Do the task.")
        warm = "<orientation kind=\"update\">\nx\n</orientation>"
        text, _, _, _ = orient.for_start(self.root, Agent("u-muse", "muse"), None, warm, environ={})
        self.assertEqual(text, warm)


class RefreshDecideTests(unittest.TestCase):
    """The pure rule: new session full, a changed hash or goal refreshes, age and turns refresh, else not due."""
    H = {"context": "a" * 16, "map": "b" * 16, "goal": "c" * 16}

    def given(self, **kw):
        o = dict(self.H, date="2026-12-20", turns=3, bytes=100)
        o.update(kw)
        return o

    def test_the_owner_numbers(self):
        self.assertEqual((orient.REFRESH_TURNS, orient.REFRESH_DAYS), (60, 6))

    def test_a_missing_or_corrupt_record_is_a_full_give(self):
        for bad in (None, {}, "x", {"date": "2026-12-20", "bytes": 5}, self.given(context="nothex"), self.given(date="not a date"),
                    self.given(turns=-1), self.given(turns=True), self.given(map=5)):
            mode, reason, parts = orient.decide(bad, self.H, 4, "2026-12-20")
            self.assertEqual((mode, reason), ("full", "new"), bad)
            self.assertEqual(parts, ["context", "map", "goal"])

    def test_no_trigger_is_not_due(self):
        self.assertEqual(orient.decide(self.given(), self.H, 3 + orient.REFRESH_TURNS - 1, "2026-12-25"), (None, "not due", []))

    def test_a_changed_context_or_map_is_a_refresh_of_the_changed_part(self):
        self.assertEqual(orient.decide(self.given(), dict(self.H, context="d" * 16), 4, "2026-12-20"), ("refresh", "changed", ["context"]))
        self.assertEqual(orient.decide(self.given(), dict(self.H, map="d" * 16), 4, "2026-12-20"), ("refresh", "changed", ["map"]))

    def test_a_changed_goal_is_a_refresh_that_says_so(self):
        mode, reason, parts = orient.decide(self.given(), dict(self.H, goal="d" * 16), 4, "2026-12-20")
        self.assertEqual((mode, reason, parts), ("refresh", "goal changed", ["goal"]))
        mode, reason, parts = orient.decide(self.given(), dict(self.H, goal="d" * 16, map="e" * 16), 4, "2026-12-20")
        self.assertEqual((mode, reason, parts), ("refresh", "goal changed", ["map", "goal"]))

    def test_turns_and_days_refresh_everything_whichever_comes_first(self):
        every = ["context", "map", "goal"]
        self.assertEqual(orient.decide(self.given(), self.H, 3 + orient.REFRESH_TURNS, "2026-12-20"), ("refresh", "periodic", every))
        self.assertEqual(orient.decide(self.given(), self.H, 4, "2026-12-26"), ("refresh", "periodic", every))
        self.assertEqual(orient.decide(self.given(), self.H, 4, "2026-12-25")[0], None)  # five days is not six


MADE_ID = "0f3a5b7c-1d2e-4f60-8a9b-c0d1e2f30415"  # G-0398: an id the CLI made


class RefreshTurnTests(unittest.TestCase):
    """For one real session on a temporary project folder: each trigger, no trigger, and what the record keeps."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "CLAUDE.md").write_text("# Rules\nunique phrase of the context\n", encoding="utf-8")
        (self.root / "main-goal.md").write_text("# Goal\nunique phrase of the goal\n", encoding="utf-8")
        self.agent = Agent("u-builder", "claude-code")
        patch = mock.patch.object(orient, "reads_user_text", lambda root, name: True)
        patch.start()
        self.addCleanup(patch.stop)

    def turn(self, today=None, build_map=None):
        """One start of the agent: (prompt, mode, reason, start line). Records the turn the way `run_agent` does."""
        with helpersession.use(self.root, "u-builder", "claude-code", wait_s=0, environ={}) as sess:
            if sess is not None and not sess.resume:
                pass
            with mock.patch.object(helpersession, "claude_session_exists", lambda sid, home: True):
                pass
            text, line, size, mode = orient.for_start(self.root, self.agent, sess, "Do the task.", build_map=build_map, environ={})
            sline = helpersession.start_line(self.agent.name, sess, mode, size)
            sess.note_start(cli_id=MADE_ID)  # G-0398: the CLI made this id
            if mode in ("full", "refresh"):
                sess.note_oriented(size)
            return text, mode, sess.reason, sline

    def resume(self):
        """A session that exists on disk, so the next start resumes it."""
        patch = mock.patch.object(helpersession, "claude_session_exists", lambda s, home: s == MADE_ID)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_new_session_gets_everything_and_the_record_keeps_hashes_not_text(self):
        self.resume()
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), ("full", "new"))
        self.assertEqual(line, helpersession.LINE_ORIENT_GIVEN % ("u-builder", "new"))
        record = helpersession.read_record(self.root, "shared-claude-code")
        given = record["oriented"]
        self.assertEqual(sorted(given), ["bytes", "context", "date", "goal", "map", "turns"])
        for word in ("context", "map", "goal"):
            self.assertRegex(given[word], r"^[0-9a-f]{16}$")
        self.assertEqual(given["turns"], 1)
        raw = json.dumps(record)
        self.assertNotIn("unique phrase", raw)

    def test_the_next_turn_with_nothing_changed_is_not_due(self):
        self.resume()
        self.turn()
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), (None, "not due"))
        self.assertEqual(line, helpersession.LINE_ORIENT_NOT_DUE % "u-builder")
        self.assertEqual(text, "Role: u-builder\n" + helpersession.SCRIBE_LINE + "\n\nDo the task.")

    def test_a_changed_context_gives_an_update_that_says_it_is_one(self):
        self.resume()
        self.turn()
        (self.root / "CLAUDE.md").write_text("# Rules\nnew rule text\n", encoding="utf-8")
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), ("refresh", "changed"))
        self.assertEqual(line, helpersession.LINE_ORIENT_GIVEN % ("u-builder", "changed"))
        self.assertIn(orient.UPDATE_OPEN, text)
        self.assertIn(orient.LINE_HOLDS, text)
        self.assertIn("new rule text", text)
        self.assertNotIn("The code map", text)  # only the changed part
        self.assertTrue(text.endswith("Do the task."))
        self.assertEqual(self.turn()[1], None)  # given now: the next turn is not due again

    def test_a_changed_goal_is_a_goal_changed_refresh(self):
        self.resume()
        self.turn()
        (self.root / "main-goal.md").write_text("# Goal\na different goal\n", encoding="utf-8")
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), ("refresh", "goal changed"))
        self.assertIn("a different goal", text)
        self.assertEqual(line, helpersession.LINE_ORIENT_GIVEN % ("u-builder", "goal changed"))

    def test_the_turn_count_makes_a_periodic_refresh_of_everything(self):
        self.resume()
        self.turn()
        record = helpersession.read_record(self.root, "shared-claude-code")
        record["count"] = record["oriented"]["turns"] + orient.REFRESH_TURNS
        helpersession._write_record(self.root, "shared-claude-code", record)
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), ("refresh", "periodic"))
        self.assertIn("unique phrase of the context", text)
        self.assertIn("unique phrase of the goal", text)
        self.assertEqual(line, helpersession.LINE_ORIENT_GIVEN % ("u-builder", "periodic"))

    def test_the_age_makes_a_periodic_refresh(self):
        self.resume()
        self.turn()
        record = helpersession.read_record(self.root, "shared-claude-code")
        record["oriented"]["date"] = "2000-01-01"
        helpersession._write_record(self.root, "shared-claude-code", record)
        self.assertEqual(self.turn()[1:3], ("refresh", "periodic"))

    def test_a_corrupt_oriented_word_falls_back_to_a_full_give(self):
        self.resume()
        self.turn()
        record = helpersession.read_record(self.root, "shared-claude-code")
        record["oriented"] = {"date": "2026-12-20", "bytes": 5}  # a record from before the hashes
        helpersession._write_record(self.root, "shared-claude-code", record)
        text, mode, reason, line = self.turn()
        self.assertEqual((mode, reason), ("full", "new"))
        self.assertIn("<orientation>", text)

    def test_a_refresh_is_one_turn_and_no_extra_request(self):
        # the update rides in the turn's own prompt: the expected ceiling counts turns, not refreshes
        self.assertEqual(switches.TURNS_PER_HELPER, 5)
        self.assertNotIn("refresh", switches.EXPECTED_LINE)


class MuseProbeTests(Base):
    def run_step(self, rule, **kw):
        patch = mock.patch("deploy.container._agent_names", side_effect=muse_names)
        patch.start()
        self.addCleanup(patch.stop)
        run = Runner(rule, home=self.home)
        counts = self.step(run, **kw)
        return run, counts

    def test_a_create_that_is_refused_for_its_folder_is_dropped_and_made_again(self):
        """The sixth run: no record exists, so the refusal came on a create, and the drop needed a resume."""
        seen = []

        def rule(w):  # G-0398: the CLI makes the id, so a create names none: the first muse turn is the one that is refused
            if os.path.basename(w[0]) != "muse":
                return None
            seen.append(w)
            return Done(1, REFUSAL) if len(seen) == 1 else None
        run, counts = self.run_step(rule)
        text = self.text()
        self.assertIn("Session probe: u-muse muse session dropped (made in another folder), created again", text)
        self.assertIn("muse session dropped on create", text)
        self.assertGreaterEqual(len(seen), 2)  # the dropped session is made again
        self.assertNotIn("Session probe: u-muse did not work", text)
        self.assertIn("muse", counts["worked"])

    def test_the_drop_is_one_try_and_does_not_count_against_the_cap(self):
        seen = []

        def rule(w):
            if os.path.basename(w[0]) != "muse":
                return None
            seen.append(w)
            return Done(1, REFUSAL) if len(seen) == 1 else None
        self.run_step(rule)  # a normal run, not an only-this run
        row = sessionprobe.load(self.root)["u-muse"]
        self.assertEqual(row["tries"], 1)
        self.assertTrue(row["ok"])
        self.assertEqual(sessionprobe.due(sessionprobe.load(self.root), "u-muse", row["day"], False), "worked today")

    def test_the_four_claude_agents_share_one_session_in_the_probe(self):
        patch = mock.patch("deploy.container._agent_names", side_effect=all_names)
        patch.start()
        self.addCleanup(patch.stop)
        run = Runner(None, home=self.home)
        self.step(run)
        text = self.text()
        for name in CLAUDE_NAMES:
            self.assertIn("Session probe: %s " % name, text)
        record = helpersession.read_record(self.root, "shared-claude-code")
        self.assertIsNotNone(record)
        self.assertFalse((Path(self.root) / ".umwayi" / "sessions" / "u-guide.json").exists())
        claude = [c for c in run.calls if os.path.basename(c[0]) == "claude"]
        self.assertTrue(any("Role: u-tester" in " ".join(c) for c in claude))

    def test_the_second_and_third_muse_agent_resume_the_one_shared_session(self):
        run, counts = self.run_step(None)
        text = self.text()
        self.assertIn("Session probe: u-muse created (works)", text)
        self.assertIn("Session probe: u-muse2 resumed (works)", text)
        self.assertIn("Session probe: u-muse-build resumed (works)", text)
        muse_turns = [c for c in run.calls if os.path.basename(c[0]) == "muse" and "--session-id" in c]
        self.assertEqual(len({c[c.index("--session-id") + 1] for c in muse_turns}), 1)
        self.assertTrue(any("Role: u-muse2" in " ".join(c) for c in muse_turns))
        self.assertTrue(any("Role: u-muse-build" in " ".join(c) for c in muse_turns))

    def test_no_muse_turn_runs_in_the_probe_folder(self):
        """Both the session turns and the plain fallback turn run in the agent's folder, so no session is made in `.probe-cwd`."""
        folders = []

        class Spy(Runner):
            def __call__(self, argv, **kw):
                if os.path.basename(argv[0]) == "muse":
                    folders.append(kw.get("cwd"))
                return super().__call__(argv, **kw)

        def rule(w):  # the session turn gets no answer, so the plain turn runs as well
            return Done(1, b"unknown session") if os.path.basename(w[0]) == "muse" and "--session-id" in w else None
        for patch in (mock.patch("deploy.container._agent_workdir", return_value=str(self.base)),
                      mock.patch("deploy.container._agent_names", side_effect=muse_names)):
            patch.start()
            self.addCleanup(patch.stop)
        self.step(Spy(rule))
        self.assertTrue(folders)
        self.assertEqual(set(folders), {str(self.base)})

    def test_the_plain_turn_of_muse_runs_in_the_agent_folder(self):
        source = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        self.assertIn("workdir=_agent_workdir(root, platform, name))  # G-0382", source)


class FaultAndCeilingTests(Base):
    def test_a_fault_prints_the_class_and_never_its_text(self):
        patch = mock.patch("umwayi.clisession.turn_argv", side_effect=RuntimeError("secret words of the error"))
        patch.start()
        self.addCleanup(patch.stop)
        self.step(Runner())
        text = self.text()
        self.assertIn("did not work (fault RuntimeError)", text)
        self.assertNotIn("secret words", text)

    def test_an_only_this_run_prints_the_real_ceiling_from_the_helper_names(self):
        patch = mock.patch("deploy.container._agent_names", side_effect=muse_names)
        patch.start()
        self.addCleanup(patch.stop)
        self.step(Runner(), only=True)
        line = next(x for x in self.lines if x.startswith("Session probe ceiling:"))
        names = int(re.search(r"for (\d+) helpers", line).group(1))
        self.assertEqual(line, switches.CEILING_LINE % (switches.TURNS_PER_HELPER * names, names, switches.TURNS_PER_HELPER))
        self.assertGreaterEqual(names, 12 - 1 + len(MUSE_NAMES) - 1)  # three Muse names count, not one

    def test_a_normal_run_prints_no_ceiling_line(self):
        self.step(Runner())
        self.assertNotIn("Session probe ceiling:", self.text())

    def test_the_expected_line_says_ceiling(self):
        self.assertIn("(ceiling)", switches.expected_line(14))


class NoSecretInPromptsTests(unittest.TestCase):
    SECRET = re.compile(r"(?i)api[_ -]?key|token|secret|password|passwd|bearer|credential")

    def test_no_probe_prompt_holds_a_secret_name(self):
        prompts = {"routeprobe.PROMPT": routeprobe.PROMPT, "orient.UPDATE_ASK": orient.UPDATE_ASK,
                   "role line": helpersession.role_line("u-muse", "muse")}
        prompts["model row prompt"] = getattr(modelrows, "PROMPT", routeprobe.PROMPT)
        for name, text in prompts.items():
            self.assertIsNone(self.SECRET.search(text), name)


class DocsTests(unittest.TestCase):
    def test_the_docs_name_the_cli_versions_and_the_one_session(self):
        text = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        for word in ("copilot 1.0.128", "vibe 3.2.4", "agy 1.5.32", "amp 0.0.1797508834", "SHARED_PLATFORMS", "Role: AGENT_NAME",
                     "exactly one session", "SCRIBE_LINE", "(ceiling)", "unproven on Modal", "REFRESH_TURNS", "a stand-in"):
            self.assertIn(word, text, word)

    def test_the_limits_say_what_the_owner_decided_and_that_it_is_unproven(self):
        text = (REPO / "docs" / "KNOWN-LIMITS.md").read_text(encoding="utf-8")
        self.assertIn("one session for every role", text)
        self.assertIn("not proven on Modal", text)
        self.assertIn("every 60 turns or 6 days", text)
        self.assertIn("stand-in", text)

    def test_the_audit_line_is_fixed(self):
        self.assertEqual(clisession.MUSE_DROP_AUDIT % ("u-muse", "create"),
                         "Session probe: u-muse muse session dropped on create: it was made in a folder this run cannot use "
                         "(one try, not a second one against the cap)")


if __name__ == "__main__":
    unittest.main()
