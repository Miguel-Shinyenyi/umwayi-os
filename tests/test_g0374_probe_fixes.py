"""G-0374: the faults the first real Modal run of the session probe showed (2026-12-20), and the guide points of G-0345 and G-0346
that are cheap. A failed probe turn says why in one scrubbed line; Muse falls back to its plain turn; OpenCode reads its own `ses_`
id; Copilot and Vibe retry with the session word alone; Droid's sign-in check reads its real JSON; the model rows have their own
share of the slice and a daily start row; the queue goal start gets an environment allowlist; the clear-lock command writes an audit
line; no child of the probe gets a secret name; `cli_id` never leaves the session record and the probe lines.

Everything runs on temporary folders with a fake runner. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import inspect
import io
import json
import os
import re
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from deploy import container, driver, seedqueue
from tests.test_g0370_session_probe import ALL, NOW, Base, Done
from umwayi import accountauth, accounts, clisession, helpersession, modelrows, sessionprobe, signincheck

OC_ID = "ses_abc12345XYZ67890"
SECRETS = {"AWS_SECRET_ACCESS_KEY": "x", "OPENAI_API_KEY": "x", "NTFY_TOPIC": "x", "SOME_OTHER_TOKEN": "x", "MODAL_TOKEN_SECRET": "x",
           "GITLAB_TOKEN": "x", "UMWAYI_ADMIN_KEY": "x"}


def setUpModule():
    """G-0427: kimi and amp are off by default (the free rule); these tests still exercise their probe code."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Runner:
    """A fake runner: `rule(words)` returns a Done or None (then the turn answers `ready`). Records argv and the env it was given."""

    def __init__(self, rule=None, home=None):
        self.rule, self.calls, self.envs, self.home = rule, [], [], home

    def __call__(self, argv, **kw):
        words = list(argv)
        self.calls.append(words)
        self.envs.append(dict(kw.get("env") or {}))
        done = self.rule(words) if self.rule else None
        if done is not None:
            return done
        cli = self.cli(words)
        if cli == "claude" and "--resume" not in words and self.home is not None:  # G-0398: the CLI makes its own id and writes its file
            target = Path(self.home) / ".claude" / "projects" / "-root"
            target.mkdir(parents=True, exist_ok=True)
            (target / (str(uuid.uuid4()) + ".jsonl")).write_text("{}\n")
        if cli == "muse" and "--session-id" not in words:  # G-0398: Muse names the session it made in its event stream
            stream = {"kind": "session", "id": str(uuid.uuid4())}
            event = {"stream": stream, "payload_type": "run.terminal.completed", "payload": {"terminal": "completed", "text": "ready"}}
            return Done(0, (json.dumps(event) + "\n").encode())
        return Done()

    def cli(self, words):
        return next((os.path.basename(w) for w in words if os.path.basename(w) in ALL), "")


class ReasonTests(Base):
    def test_a_failed_turn_says_why_in_one_scrubbed_line(self):
        run = Runner(lambda w: Done(3, b"Error: the model is gone\nmore text\n") if "kimi" in w[0] else None)
        self.step(run)
        text = self.text()
        self.assertIn("Session probe: kimi first turn failed (exit 3: Error: the model is gone)", text)
        self.assertIn("Session probe: kimi created, its session flag was refused, probed in a fresh turn (works)", text)
        self.assertNotIn("more text", text)

    def test_an_id_or_a_long_run_in_the_reason_is_redacted_and_the_line_is_cut(self):
        why = container.turn_reason(1, False, "bad session 3f2b8c1e-aaaa-bbbb-cccc-1234567890ab in the project folder and the words after it " * 3)
        self.assertNotIn("3f2b8c1e", why)
        self.assertTrue("<redacted>" in why or "<id>" in why, why)  # G-0409: a uuid shows as <id>, a long run of other characters as <redacted>
        self.assertLessEqual(len(why), len("exit 1: ") + container.REASON_MAX)

    def test_no_reason_when_there_is_nothing_to_say(self):
        self.assertEqual(container.turn_reason(None, False, ""), "")
        self.assertEqual(container.turn_reason(None, True, ""), "timed out")

    def test_a_secret_shaped_line_shows_nothing_of_it(self):
        why = container.turn_reason(1, False, "token=" + "A1b2C3d4" * 6)
        self.assertNotIn("A1b2C3d4", why)


class MuseFallbackTests(Base):
    def test_muse_falls_back_to_its_plain_turn_when_the_session_turn_gets_no_answer(self):
        turns = []

        def rule(w):  # G-0398: a create names no id, so the session turn is the first muse turn, the plain turn the second
            if os.path.basename(w[0]) != "muse":
                return None
            turns.append(w)
            return Done(1, b"unknown session") if len(turns) <= 1 else None
        run = Runner(rule)
        counts = self.step(run)
        text = self.text()
        self.assertIn("session turn failed, probed in a fresh turn (works)", text)
        self.assertNotIn("Session probe: muse did not work", text)
        self.assertIn("muse", counts["worked"])

    def test_muse_that_fails_both_turns_is_reported_failed_with_a_reason(self):
        run = Runner(lambda w: Done(1, b"not logged in") if os.path.basename(w[0]) == "muse" else None)
        self.step(run)
        text = self.text()
        # G-0707c: `not logged in` is a real sign in text. The old word list (`log.?in`) did not match "logged in" and printed no_answer,
        # a misnamed cause; the one classifier (umwayi/failcause.py) says not_signed_in.
        self.assertIn("did not work (not_signed_in)", text)
        self.assertIn("first turn failed (exit 1: not logged in)", text)


def oc_rule(w):
    """OpenCode prints JSON events with its own `ses_` id (`run --format json`); the listing command prints nothing of it."""
    if os.path.basename(w[0]) != "opencode" or "models" in w:
        return None
    return Done(0, json.dumps({"type": "text", "sessionID": OC_ID, "part": {"text": "ready"}}).encode() + b"\n")


class OpenCodeTests(Base):

    def test_opencode_creates_without_our_uuid_and_keeps_the_id_it_printed(self):
        run = Runner(oc_rule)
        self.step(run)
        argv = next(c for c in run.calls if os.path.basename(c[0]) == "opencode" and "run" in c and "--format" in c)
        self.assertNotIn("-s", argv)
        self.assertEqual(argv[argv.index("--format") + 1], "json")
        self.assertIn("Session probe: opencode created (works), session id kept", self.text())
        record = json.loads((Path(self.root) / ".umwayi" / "sessions" / "opencode.json").read_text())
        self.assertEqual(record["cli_id"], OC_ID)

    def test_the_next_slice_resumes_it_with_dash_s_and_the_kept_id(self):
        self.step(Runner(oc_rule))
        self.lines.clear()
        run = Runner(oc_rule)
        self.step(run, only=True)
        argv = [c for c in run.calls if os.path.basename(c[0]) == "opencode" and "run" in c and "--format" in c][0]
        self.assertEqual(argv[argv.index("-s") + 1], OC_ID)
        self.assertIn("Session probe: opencode resumed (works)", self.text())

    def test_the_shapes_of_an_opencode_id(self):
        self.assertTrue(clisession.valid_id(OC_ID, "opencode"))
        self.assertFalse(clisession.valid_id("3f2b8c1e-aaaa-4bbb-8ccc-1234567890ab", "opencode"))
        self.assertFalse(clisession.valid_id("ses_x; rm", "opencode"))
        self.assertEqual(clisession.read_id("opencode", '{"sessionID": "%s"}' % OC_ID), OC_ID)
        self.assertIsNone(clisession.read_id("opencode", '{"sessionID": "not an id"}'))


class MinimalRetryTests(Base):
    def test_copilot_retries_with_the_session_word_alone_when_its_other_flags_fail(self):
        run = Runner(lambda w: Done(2, b"unexpected argument") if os.path.basename(w[0]) == "copilot" and "--no-auto-update" in w else None)
        self.step(run)
        text = self.text()
        self.assertIn("Session probe: copilot created, session id not readable from its output, probed in a fresh turn (works)", text)
        self.assertIn("Session probe: copilot first turn failed (exit 2: unexpected argument)", text)
        retry = [c for c in run.calls if os.path.basename(c[0]) == "copilot" and "-p" in c and "--no-auto-update" not in c]
        self.assertTrue(retry)

    def test_the_minimal_argv_keeps_the_session_word_and_drops_the_optional_ones(self):
        full = clisession.turn_argv("vibe", "v", "hi", "ID", True)
        mini = clisession.turn_argv("vibe", "v", "hi", "ID", True, minimal=True)
        self.assertIn("--trust", full)
        self.assertNotIn("--trust", mini)
        self.assertIn("--resume", mini)


class SignInTests(Base):
    DROID = {"ok": True, "results": [{"id": "env.info", "category": "environment", "status": "pass"},
                                    {"id": "auth.credentials", "category": "auth", "status": "pass"},
                                    {"id": "auth.verify", "category": "auth", "status": "pass"}]}

    def test_droid_real_shape_is_signed_in(self):
        self.assertEqual(signincheck.judge("droid", 0, json.dumps(self.DROID)), signincheck.SIGNED)

    def test_droid_with_a_failed_auth_entry_is_not_signed_in(self):
        bad = json.loads(json.dumps(self.DROID))
        bad["results"][2]["status"] = "fail"
        self.assertEqual(signincheck.judge("droid", 1, json.dumps(bad)), signincheck.NOT_SIGNED)

    def test_droid_without_an_auth_entry_or_with_a_warning_is_not_known(self):
        none = {"ok": True, "results": [{"id": "env.info", "category": "environment", "status": "pass"}]}
        warn = json.loads(json.dumps(self.DROID))
        warn["results"][1]["status"] = "warn"
        self.assertEqual(signincheck.judge("droid", 0, json.dumps(none)), signincheck.UNKNOWN)
        self.assertEqual(signincheck.judge("droid", 0, json.dumps(warn)), signincheck.UNKNOWN)

    def test_a_not_known_line_carries_the_reason_and_the_others_do_not(self):
        self.assertEqual(signincheck.line("amp", signincheck.UNKNOWN), signincheck.UNKNOWN_LINE % "amp")
        self.assertIn("; exit 1: boom)", signincheck.line("amp", signincheck.UNKNOWN, "exit 1: boom"))
        self.assertEqual(signincheck.line("amp", signincheck.SIGNED, "exit 1: boom"), signincheck.LINE % ("amp", "signed in"))

    def test_the_check_is_advisory_a_not_signed_in_state_never_skips_a_probe(self):
        with mock.patch("deploy.container.signin_check_step", return_value={c: signincheck.NOT_SIGNED for c in ALL}):
            counts = self.step(Runner())
        self.assertEqual(counts["failed"], 0)
        self.assertIn("Session probe: opencode ", self.text())
        self.assertGreaterEqual(len(counts["worked"]), 10)

    def test_a_fault_in_the_check_does_not_stop_the_probe(self):
        with mock.patch("deploy.container.signin_check_step", side_effect=RuntimeError("boom")):
            counts = self.step(Runner())
        self.assertIn("sign in check step failed, the slice goes on.", self.text())
        self.assertGreater(len(counts["worked"]), 0)


class ModelRowTests(Base):
    def test_the_rows_have_their_own_share_the_whole_third_of_the_slice(self):
        seen = {}
        real = container.model_rows_step

        def spy(*a, **kw):
            seen["left_s"] = a[6]
            return real(*a, **kw)
        with mock.patch("deploy.container.model_rows_step", side_effect=spy):
            self.step(Runner(), rows_on=True)
        self.assertEqual(seen["left_s"], 3000 // 3)

    def test_the_rows_are_probed_after_a_session_probe_that_used_its_third(self):
        ticks = {"n": 0}

        def clock():
            ticks["n"] += 1
            return NOW + (0 if ticks["n"] < 5 else 1500)  # the session probe's third (1000 s) is gone early
        run = Runner()
        patches = [mock.patch("deploy.container.as_user", side_effect=lambda p, a: a),
                   mock.patch("umwayi.probecount.worked", return_value=True), mock.patch("umwayi.routeprobe.sweep", return_value=None)]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        container.session_probe_step(self.p, self.signed, lambda c: "/bin/" + c, {"PATH": "/bin"}, self.lines.append, 3000, now=clock,
                                     runner=run, chown=lambda *a: None, rows_on=True)
        text = self.text()
        self.assertIn("session probe stopped, a third of the slice is used.", text)
        self.assertRegex(text, r"Model probe: \S+ works|Model probe: \S+ skipped \(the slice share is used\)|Model rows:")

    def test_the_start_row_moves_with_the_day_and_every_row_is_reached(self):
        pairs = [("opencode", m) for m in modelrows.MODELS["opencode"]] + [("agy", m) for m in modelrows.MODELS["agy"]]
        a = modelrows.rotate(pairs, "2026-12-20")
        b = modelrows.rotate(pairs, "2026-12-21")
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(sorted(a), sorted(pairs))
        starts = {modelrows.rotate(pairs, "2026-12-%02d" % d)[0] for d in range(1, 29)}
        self.assertEqual(starts, set(pairs))
        self.assertEqual(modelrows.rotate(pairs, "not a day"), pairs)
        self.assertEqual(modelrows.rotate([], "2026-12-20"), [])

    def test_a_row_that_fails_says_why_and_never_drops_the_cli(self):
        run = Runner(lambda w: Done(1, b"model not found") if "-m" in w and "opencode/iceman-free" in w else None)
        patch = mock.patch("umwayi.modelrows.MAX_ROWS_PER_SLICE", 99)  # every row, whatever the day moves to the front
        patch.start()
        self.addCleanup(patch.stop)
        self.step(run, rows_on=True)
        text = self.text()
        self.assertIn("Model probe: opencode:opencode/iceman-free did not work", text)
        self.assertIn("Model probe: opencode:opencode/iceman-free first turn failed (exit 1: model not found)", text)
        self.assertIn("Session probe: opencode ", text)


class OnlyCapTests(unittest.TestCase):
    def test_only_still_stops_after_two_tries_a_day(self):
        record = {"codex": {"day": "2026-12-20", "tries": 2, "ok": False}}
        self.assertEqual(sessionprobe.due(record, "codex", "2026-12-20", only=True), "tried twice today")
        self.assertEqual(sessionprobe.due(record, "codex", "2026-12-20", only=False), "tried twice today")

    def test_only_does_not_skip_a_helper_that_worked_once_today_but_a_second_try_is_the_last(self):
        record = {"codex": {"day": "2026-12-20", "tries": 1, "ok": True}}
        self.assertEqual(sessionprobe.due(record, "codex", "2026-12-20", only=True), "")
        self.assertEqual(sessionprobe.due(record, "codex", "2026-12-20", only=False), "worked today")


class EnvTests(Base):
    def test_no_child_of_the_probe_gets_a_secret_name(self):
        env = dict({"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "t", "GH_TOKEN": "g"}, **SECRETS)
        run = Runner()
        self.step(run, environ=env)
        self.assertTrue(run.envs)
        allowed = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "TERM", "TMPDIR", "CLAUDE_CODE_OAUTH_TOKEN", "XDG_CONFIG_HOME",
                   "XDG_DATA_HOME", "XDG_CACHE_HOME", "PYTHONPATH", "UMWAYI_CLAIM", "UMWAYI_QUEUE_SIDE"}
        for child in run.envs:
            self.assertFalse(set(child) & set(SECRETS), child.keys())
            self.assertNotIn("GH_TOKEN", child)
            self.assertLessEqual({k for k in child if not k.startswith("UMWAYI_")} - allowed, set(), child.keys())

    def test_the_status_environment_is_an_allowlist(self):
        p = type("P", (), {"home": "/h", "user": "u", "id": "x"})()
        child = container.status_env("opencode", dict({"PATH": "/bin"}, **SECRETS), p)
        self.assertEqual(set(child), {"PATH", "HOME", "USER", "LOGNAME", "LANG"})

    def test_the_platform_environment_is_an_allowlist(self):
        child = container.platform_env("muse", "/h", "/h/cwd", dict({"PATH": "/bin"}, **SECRETS))
        self.assertFalse(set(child) & set(SECRETS))


class SeedQueueEnvTests(unittest.TestCase):
    def test_the_goal_next_child_gets_the_names_it_needs_and_no_others(self):
        environ = dict({"PATH": "/bin", "HOME": "/h", "GH_TOKEN": "g", "CLAUDE_CODE_OAUTH_TOKEN": "t", "UMWAYI_CLAIM": "1",
                        "MODAL_IS_REMOTE": "1", "LANG": "C"}, **SECRETS)
        env = seedqueue.child_env(environ, "/tool", container.CHILD_TOKEN_NAMES)
        self.assertEqual(env["PYTHONPATH"], "/tool")
        for name in ("PATH", "HOME", "GH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "UMWAYI_CLAIM", "MODAL_IS_REMOTE", "LANG"):
            self.assertIn(name, env)
        for name in SECRETS:
            self.assertNotIn(name, env, name)

    def test_a_non_string_value_or_a_name_is_dropped_and_nothing_raises(self):
        env = seedqueue.child_env({"PATH": 1, 5: "x", "HOME": "/h"}, "/t")
        self.assertEqual(env, {"HOME": "/h", "PYTHONPATH": "/t"})
        self.assertEqual(seedqueue.child_env(None, "/t"), {"PYTHONPATH": "/t"})

    def test_the_driver_starts_the_child_with_the_allowlist(self):
        source = inspect.getsource(driver.Driver.push_seeded_queue)
        self.assertIn("seedqueue.child_env(os.environ", source)
        self.assertIn("container.CHILD_TOKEN_NAMES", source)
        self.assertNotIn("**os.environ", source)


class ClearLockAuditTests(unittest.TestCase):
    def test_each_run_writes_one_audit_line_with_the_time_and_the_word(self):
        with tempfile.TemporaryDirectory() as root:
            out = io.StringIO()
            self.assertEqual(accountauth.main(["clear-lock", "--store", root], out=out, now="2026-12-20T10:00:00Z"), 0)
            self.assertEqual(accountauth.main(["clear-lock", "--store", root], out=io.StringIO()), 0)
            path = accounts.FileStore.open(root).counter_path(accountauth.SIGNIN_CLEAR_AUDIT)
            lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(lines, [{"at": "2026-12-20T10:00:00Z", "what": "none"}, {"at": "unknown", "what": "none"}])

    def test_a_lock_that_was_there_is_logged_as_cleared_and_the_line_holds_no_secret(self):
        with tempfile.TemporaryDirectory() as root:
            store = accounts.FileStore.open(root)
            store.counter_path("signin-lock").write_text("{}", encoding="utf-8")
            self.assertEqual(accountauth.main(["clear-lock", "--store", root], out=io.StringIO(), now="2026-12-20T10:00:00Z"), 0)
            text = store.counter_path(accountauth.SIGNIN_CLEAR_AUDIT).read_text(encoding="utf-8")
            self.assertEqual(json.loads(text.strip()), {"at": "2026-12-20T10:00:00Z", "what": "cleared"})

    def test_a_stamp_that_is_not_a_time_is_written_as_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            accountauth.main(["clear-lock", "--store", root], out=io.StringIO(), now="x; rm -rf /")
            text = accounts.FileStore.open(root).counter_path(accountauth.SIGNIN_CLEAR_AUDIT).read_text(encoding="utf-8")
            self.assertEqual(json.loads(text.strip())["at"], "unknown")

    def test_the_owner_command_passes_the_time(self):
        self.assertIn("now=time.strftime", accountauth.SIGNIN_CLEAR_COMMAND)
        self.assertIn("clear-lock --store DIR", accountauth.SIGNIN_CLEAR_COMMAND)


class CliIdStaysInTheRecordTests(Base):
    def test_only_the_session_modules_and_the_container_name_cli_id(self):
        base = Path(__file__).resolve().parent.parent
        holders = set()
        for folder in ("umwayi", "deploy"):
            for path in (base / folder).rglob("*.py"):
                if "cli_id" in path.read_text(encoding="utf-8"):
                    holders.add(str(path.relative_to(base)))
        self.assertEqual(holders, {"umwayi/helpersession.py", "umwayi/clisession.py", "deploy/container.py",
                                   "umwayi/agents.py"})  # G-0387: a route platform run keeps its printed id in the record through agents.py

    def test_no_probe_line_shows_a_kept_session_id(self):
        run = Runner(oc_rule)
        self.step(run)
        self.assertNotIn(OC_ID, self.text())
        record = (Path(self.root) / ".umwayi" / "sessions" / "opencode.json").read_text()
        self.assertIn(OC_ID, record)

    def test_the_orientation_text_never_names_the_kept_id(self):
        run = Runner(oc_rule)
        self.step(run)
        prompts = [c[-1] for c in run.calls if os.path.basename(c[0]) == "opencode" and "run" in c and "--format" in c]
        self.assertGreaterEqual(len(prompts), 2)  # the probe turn and the orientation turn
        self.assertNotIn(OC_ID, " ".join(prompts))


class FixedLinesTests(unittest.TestCase):
    def test_the_new_lines_hold_names_and_numbers_only(self):
        for text in (clisession.REASON_LINE, clisession.FRESH_TURN_LINE, modelrows.REASON_LINE):
            self.assertNotRegex(text, r"[{}\\]")
        self.assertEqual(clisession.REASON_LINE % ("x", "exit 1"), "Session probe: x first turn failed (exit 1)")
        self.assertIsNotNone(re.fullmatch(r"Session probe: \S+ session turn failed, probed in a fresh turn \(works\)",
                                          clisession.FRESH_TURN_LINE % ("muse", "works")))


if __name__ == "__main__":
    unittest.main()
