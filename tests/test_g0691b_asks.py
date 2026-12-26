"""G-0691b (guide row G-0397, asks 4, 5 and 6): (4) the two fallbacks of a hands-off run, the fixed story and a report accepted with no research id,
are named in the pull request text and in the slice end line; (5) the token totals folder holds only counts and run words, and it is closed to
every user but the project user when the launcher is root; (6) the Hermes checksum runs before the install in the real chain (run with stub
commands), and the two tests of test_g0687c no longer skip on any exception. Fakes and temporary folders only; no network."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy, imagecmds, proxylaunch
from tests.test_goalpr import GOAL, TASK, TASKFILE, GOALFILE, VERDICTS
from umwayi import goal as gl, goalloop, goallog, goalpr, goalstate as gs, proxyaccess

PLAIN = " ".join(["The change adds a plain reason to every stopped task so that the owner can read it."] * 9)


def plant_events(root, goal, task, kinds, at="2026-12-26T10:00:00Z"):
    """A real event log file of the task with one event of each kind in `kinds`."""
    folder = Path(root) / ".umwayi" / "goals" / goal
    folder.mkdir(parents=True, exist_ok=True)
    path = gs.events_path(root, goal, task)
    lines = b"".join(goallog.make_line(n, at, kind, {"by": "umwayi"}) for n, kind in enumerate(kinds, 1))
    path.write_bytes(lines)
    return path


class Ask4PullRequestText(unittest.TestCase):
    def test_the_fixed_story_line_is_in_the_pull_request_when_the_fallback_was_used(self):
        _t, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=PLAIN, story_fallback=True)
        self.assertIn(goalpr.STORY_FALLBACK_LINE, body)
        self.assertNotIn(goalpr.SOURCE_NOTE_LINE, body)

    def test_the_no_source_line_is_in_the_pull_request_when_the_note_was_used(self):
        _t, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=PLAIN, source_note=True)
        self.assertIn(goalpr.SOURCE_NOTE_LINE, body)
        self.assertNotIn(goalpr.STORY_FALLBACK_LINE, body)
        _t, plain = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=PLAIN)
        self.assertNotIn(goalpr.SOURCE_NOTE_LINE, plain)  # without the flag the text is as before

    def test_the_flags_are_read_from_the_event_log_of_the_task(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(goalpr.source_note_used(d, "G-0001", "T-01"))  # no log: no flag
            plant_events(d, "G-0001", "T-01", [goallog.SOURCE_NOTE_KIND])
            self.assertTrue(goalpr.source_note_used(d, "G-0001", "T-01"))
            self.assertFalse(goalpr.story_fallback_used(d, "G-0001", "T-01"))
            plant_events(d, "G-0001", "T-01", [goallog.STORY_FALLBACK_KIND])
            self.assertTrue(goalpr.story_fallback_used(d, "G-0001", "T-01"))
            self.assertFalse(goalpr.source_note_used(d, "G-0001", "T-01"))

    def test_the_run_records_the_note_event_only_for_the_accepted_report(self):
        from tests.test_g0689b_partials import fake_run, report, TOPIC, TODAY
        from umwayi import goalrun, research
        for refused, want in ((0, []), (goalrun.SOURCE_REFUSALS_MAX, [(goallog.SOURCE_NOTE_KIND, {"by": "umwayi"})])):
            with tempfile.TemporaryDirectory() as d:
                research.append(Path(d), TOPIC, "https://docs.example.org/widget", "a widget runner copies queues", "x", TODAY)
                fake, _said, events = fake_run(Path(d), refused=refused)
                try:
                    report(fake, ["Research: none"])
                except Exception:  # the first refusal ends the try with a raise; its event is the refusal, not the note
                    pass
                self.assertEqual([e for e in events if e[0] == goallog.SOURCE_NOTE_KIND], want, refused)


class Ask4SliceEndLine(unittest.TestCase):
    def test_the_slice_end_line_names_both_fallbacks_and_is_as_before_with_none(self):
        base = goalloop.slice_end_text(0, 747, 3, 2)
        self.assertEqual(goalloop.slice_end_text(0, 747, 3, 2, fallbacks=(0, 0)), base)
        line = goalloop.slice_end_text(0, 747, 3, 2, fallbacks=(2, 1))
        self.assertTrue(line.startswith(base), line)
        self.assertIn("umwayi told its fixed story in 2 task(s)", line)
        self.assertIn("1 builder report(s) with no research id were accepted with a note", line)
        opened = goalloop.slice_end_text(1, 747, 0, 0, opened=(("G-0001", "T-01"),), fallbacks=(1, 0))
        self.assertIn("umwayi told its fixed story in 1 task(s)", opened)
        self.assertNotIn("no research id", opened)

    def test_the_counts_are_read_from_the_task_logs_of_this_slice_only(self):
        with tempfile.TemporaryDirectory() as d:
            now = time.time()
            stamp = goallog._stamp(now + 5)
            old = goallog._stamp(now - 3600)
            plant_events(d, "G-0001", "T-01", [goallog.STORY_FALLBACK_KIND, goallog.STORY_FALLBACK_KIND, goallog.SOURCE_NOTE_KIND], at=stamp)  # counted once each
            plant_events(d, "G-0001", "T-02", [goallog.SOURCE_NOTE_KIND], at=stamp)
            plant_events(d, "G-0001", "T-03", [goallog.STORY_FALLBACK_KIND], at=old)  # an earlier slice
            with mock.patch.object(goalloop.gs, "list_goals", return_value=["G-0001"]), \
                    mock.patch.object(goalloop.gs, "list_tasks", return_value=["T-01", "T-02", "T-03", "T-04"]):  # T-04 has no log
                self.assertEqual(goalloop.fallback_counts(d, now), (1, 2))

    def test_the_loop_end_line_carries_the_counts(self):
        with tempfile.TemporaryDirectory() as d:
            said = []
            ctx = gl.make_ctx(d, out=said.append)
            st = goalloop._State()
            st.began = time.time() - 10
            plant_events(d, "G-0001", "T-01", [goallog.STORY_FALLBACK_KIND], at=goallog._stamp(time.time()))
            with mock.patch.object(goalloop, "waiting_for_owner", return_value=[]), mock.patch.object(goalloop, "handled_lines", return_value=[]), \
                    mock.patch.object(goalloop, "needs_causes", return_value=({}, 0)), mock.patch.object(goalloop.gs, "list_goals", return_value=["G-0001"]), \
                    mock.patch.object(goalloop.gs, "list_tasks", return_value=["T-01"]):
                goalloop._slice_end(ctx, st)
            self.assertTrue(any(l.startswith("Slice end") and "umwayi told its fixed story in 1 task(s)" in l for l in said), said)


class Ask5TokenTotals(unittest.TestCase):
    SECRET = "sk-ant-PLANTED-SECRET-0123456789 AKIAPLANTEDKEY1234 password=hunter2"

    def test_the_file_holds_only_counts_and_the_run_word(self):
        tail = ('{"output":{"message":{"content":[{"text":"%s"}]}},"stopReason":"end_turn","usage":{"inputTokens":120,"outputTokens":45}}' % self.SECRET).encode()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            proxy = bedrockproxy.Proxy("AKIA" + "A" * 16, "s" * 40, "t" * 24, tokens_file=path)
            proxy.record("m", "converse", 200, len(self.SECRET), 10, "run-1", bedrockproxy.tokens_of(tail))
            raw = Path(path).read_text(encoding="ascii")
            self.assertEqual(json.loads(raw), {"run-1": [120, 45]})
            for planted in ("PLANTED", "AKIA", "hunter2", "sk-ant", "s" * 40, "t" * 24, "converse"):
                self.assertNotIn(planted, raw)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)  # root writes it; the project user reads it through its own folder

    def test_a_run_word_that_carries_text_is_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            proxy = bedrockproxy.Proxy("AKIA" + "A" * 16, "s" * 40, "t" * 24, tokens_file=path)
            proxy.record("m", "converse", 200, 1, 1, self.SECRET, (1, 1))  # spaces and a long text are no run word
            self.assertFalse(os.path.exists(path))
            self.assertIsNone(proxyaccess.run_tokens({proxyaccess.TOKENS_ENV: path}, "run-1"))

    def launch(self, uid, chown):
        class Proc:
            def __init__(self):
                self.stdin = types.SimpleNamespace(write=lambda s: None, flush=lambda: None)
                self.stdout = types.SimpleNamespace(readline=lambda: "bedrockproxy listening 127.0.0.1:41999\n")

            def terminate(self): pass
            def wait(self, timeout=None): pass
        with proxylaunch.running("/x/.aws", popen=lambda argv, **k: Proc(), make_token=lambda: "t" * 24, timeout_s=2, getuid=lambda: uid,
                                 owner=(4242, 4243), chown=chown) as info:
            folder = os.path.dirname(info["tokens_file"])
            return stat.S_IMODE(os.stat(folder).st_mode)

    def test_the_folder_is_the_project_users_alone_when_the_launcher_is_root(self):
        calls = []
        self.assertEqual(self.launch(0, lambda path, uid, gid: calls.append((os.path.basename(path), uid, gid))), 0o700)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0].startswith("umwayi-tokens-"))
        self.assertEqual(calls[0][1:], (4242, 4243))

    def test_a_launcher_that_is_not_root_or_cannot_chown_keeps_the_folder_readable(self):
        calls = []
        self.assertEqual(self.launch(1000, lambda *a: calls.append(a)), 0o755)  # not separated: nothing to narrow, nothing owned
        self.assertEqual(calls, [])

        def refuse(*a):
            raise PermissionError("no")
        self.assertEqual(self.launch(0, refuse), 0o755)

    def test_the_handler_passes_the_project_users_ids_to_the_launcher(self):
        seen = []

        @__import__("contextlib").contextmanager
        def starter(login, **kw):
            seen.append(kw)
            yield {"env": {}, "usage_file": "u", "stop_file": "s", "tokens_file": "/x/t.json"}
        from deploy import container
        with mock.patch.dict(os.environ, {}, clear=False):
            with container.harness_proxy("/logins/u", {"UMWAYI_CLI_BEDROCK_AIDER": "1"}, lambda s: None, "p1", starter=starter, owner=(5, 6)) as env:
                self.assertEqual(env[proxyaccess.TOKENS_ENV], "/x/t.json")
        self.assertEqual(seen, [{"require_root": True, "owner": (5, 6)}])


class Ask6HermesOrder(unittest.TestCase):
    """Runs the real `imagecmds._HERMES_CHAIN` with its paths moved into a temporary folder and every command that would change the machine
    replaced by a stub that writes one word to a log. The log proves the order, and a changed script never reaches the install."""

    def run_chain(self, body, pin=None):
        real_sum = shutil.which("sha256sum")
        self.assertTrue(real_sum, "sha256sum is needed")
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d)
            bin_dir, log = Path(d, "bin"), Path(d, "log")
            bin_dir.mkdir()
            planted = Path(d, "planted.sh")
            planted.write_bytes(body)
            stubs = {
                "useradd": 'echo useradd >> "$LOG"',
                "chown": 'echo chown >> "$LOG"',
                "curl": 'echo curl >> "$LOG"; cp "$PLANTED" "$2"',
                "runuser": 'echo "install-or-run: $*" >> "$LOG"',
                "sha256sum": f'case "$*" in *-c*) echo check >> "$LOG";; esac; exec {real_sum} "$@"',
            }
            for name, text in stubs.items():
                stub = bin_dir / name
                stub.write_text("#!/bin/bash\n" + text + "\n")
                stub.chmod(0o755)
            # the curl stub must write to the file named after -o: `curl -fsSLo FILE URL` has FILE as its second word
            chain = imagecmds._HERMES_CHAIN
            chain = chain.replace(imagecmds.HERMES_WRAPPER, str(Path(d, "wrapper")))
            chain = chain.replace("/tmp/hermes-install.sh", str(Path(d, "install.sh")))
            chain = chain.replace(imagecmds.BUILD_INFO, str(Path(d, "info")))
            chain = chain.replace(imagecmds.HERMES_DIR, str(Path(d, "hermes")))
            if pin:
                chain = chain.replace(imagecmds.HERMES_INSTALLER_SHA256, pin)
            env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "LOG": str(log), "PLANTED": str(planted)}
            subprocess.run(["bash", "-c", chain], env=env, capture_output=True, text=True, check=False)
            return log.read_text().splitlines() if log.exists() else []

    def test_the_checksum_runs_before_the_install_in_the_real_chain(self):
        import hashlib
        body = b"#!/bin/sh\necho planted installer\n"
        log = self.run_chain(body, pin=hashlib.sha256(body).hexdigest())
        words = [line.split(":")[0] for line in log]
        self.assertIn("check", words, log)
        install = [i for i, line in enumerate(log) if line.startswith("install-or-run:") and "install.sh" in line]
        self.assertTrue(install, log)
        self.assertLess(words.index("curl"), words.index("check"))
        self.assertLess(words.index("check"), install[0])  # the check of the downloaded file is done before the installer runs

    def test_a_script_that_differs_from_the_pin_never_reaches_the_install(self):
        log = self.run_chain(b"#!/bin/sh\necho changed\n")  # the pin of the repo does not match this body
        self.assertIn("curl", log)
        self.assertIn("check", log)
        self.assertFalse([line for line in log if line.startswith("install-or-run:") and "install.sh" in line], log)


if __name__ == "__main__":
    unittest.main()
