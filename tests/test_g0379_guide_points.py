"""G-0379 (guide G-0348 points 1 to 5, G-0349 points 1 to 5; queue rows Q-1063 to Q-1068, Q-1075 to Q-1079): the child
environments are named in the docs with file and line and tested for the three tokens and for every other secret name; the
first line of every slice shows the four switches; an only-this run prints its expected request count first and can be set by
exactly one function; every reason line is scrubbed before it is cut, on the three paths that print one; a planted secret in a
fake CLI output reaches no log line, no status row and no record file; the status text says who started the third Modal run.

Everything runs on temporary folders with fake runners. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import re
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, seedqueue, snapshot
from tests.test_g0370_session_probe import ALL, Base, Done, Fake
from umwayi import modelrows, switches

REPO = Path(__file__).resolve().parents[1]
TOKENS = ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


def secret_names():
    """Names that look like secrets, built by concatenation: no key shaped literal sits in this file."""
    return ("FOO_" + "API_" + "KEY", "AWS_" + "SECRET_" + "ACCESS_" + "KEY", "OPENAI_" + "API_" + "KEY", "SLACK_BOT_" + "TOKEN",
            "UMWAYI_SIGNIN_" + "PASSWORD", "MODAL_TOKEN_" + "SECRET", "DB_" + "PASSWORD", "NPM_" + "TOKEN")


# a fake secret of 24 characters, built from parts; the short one is 12
SECRET = "Zq7" + "Lm2" + "Pw9" + "Xk4" + "Vb8" + "Nc3" + "Hd6" + "Ja5"
SHORT = "Rt5" + "Yu1" + "Wo8" + "Ep2"
PREFIX70 = ("error while reading the answer of the remote host and the proxy " + "x" * 10)[:70]


def shapes():
    """(name, text, the secret that must not show): the four shapes of the guide."""
    return [("bearer", "request refused Authorization: Bearer " + SECRET, SECRET),
            ("key=value", "request refused key=" + SHORT, SHORT),
            ("snake key=value", "request refused api_" + "key=" + SECRET, SECRET),
            ("url with a token", "failed to open https://example.test/cb?token=" + SHORT, SHORT),
            ("token split by the cut", PREFIX70 + SECRET + " end", SECRET)]


class ChildNamesInTheDocsTests(unittest.TestCase):
    """Q-1068: the docs name the file and line where each list of child names is defined, and the line is the right one."""

    NAMES = {"CHILD_TOKEN_NAMES": "deploy/container.py", "HELPER_VARS": "deploy/container.py",
             "CHILD_ENV_NAMES": "deploy/seedqueue.py"}

    def test_every_named_file_and_line_holds_the_definition(self):
        text = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("### Where the child names are defined (G-0379)", text)
        for name, path in self.NAMES.items():
            found = re.search(r"`%s`[^\n]*`%s:(\d+)`" % (name, re.escape(path)), text)
            self.assertIsNotNone(found, name)
            line = (REPO / path).read_text(encoding="utf-8").splitlines()[int(found.group(1)) - 1]
            self.assertTrue(line.startswith(name + " ="), (name, line))

    def test_the_agents_py_list_of_the_same_name_is_named_as_a_different_one(self):
        text = (REPO / "docs/modal-deploy.md").read_text(encoding="utf-8")
        found = re.search(r"`umwayi/agents.py:(\d+)`", text)
        self.assertIsNotNone(found)
        line = (REPO / "umwayi/agents.py").read_text(encoding="utf-8").splitlines()[int(found.group(1)) - 1]
        self.assertTrue(line.startswith("CHILD_ENV_NAMES ="), line)


class TokensReachOnlyTheChildrenThatNeedThemTests(unittest.TestCase):
    def setUp(self):
        self.admin = "0123456789abcdef"
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home="/home/umwayi-toy", owner=self.admin)
        self.environ = {name: "x" for name in secret_names()}
        self.environ.update({name: "t" for name in TOKENS})
        self.environ.update({"PATH": "/bin", "HOME": "/h", "LANG": "C", container.ADMIN_OWNER_ENV: self.admin})

    def test_the_goal_next_child_gets_the_three_tokens_and_no_other_secret(self):
        env = seedqueue.child_env(self.environ, "/tool", container.CHILD_TOKEN_NAMES)
        for name in TOKENS:
            self.assertIn(name, env, name)
        for name in secret_names():
            self.assertNotIn(name, env, name)

    def test_no_status_or_turn_child_gets_a_github_token(self):
        for cli in ALL + ("gemini", "hermes"):
            for env in (container.status_env(cli, self.environ, self.project),
                        container.platform_env(cli, "/home/umwayi-toy", "/tmp/x", self.environ)):
                for name in ("GH_TOKEN", "GITHUB_TOKEN"):
                    self.assertNotIn(name, env, (cli, name))
                for name in secret_names():
                    self.assertNotIn(name, env, (cli, name))

    def test_the_claude_token_reaches_the_claude_status_check_of_the_admins_project_only(self):
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", container.status_env("claude", self.environ, self.project))
        for cli in ALL + ("gemini", "hermes"):
            if cli != "claude":
                self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", container.status_env(cli, self.environ, self.project), cli)
        other = types.SimpleNamespace(id="toy", user="u", home="/h", owner="fedcba9876543210")
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", container.status_env("claude", self.environ, other))

    def test_the_session_and_model_row_turns_get_no_other_secret_and_no_github_token(self):
        seen = []

        class Spy(Fake):
            def __call__(self, argv, **kw):
                seen.append((os.path.basename(list(argv)[0]), dict(kw.get("env") or {})))
                return super().__call__(argv, **kw)

        case = type("Case", (Base,), {"runTest": lambda self: None})()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.step(Spy(case.home), environ=dict(self.environ), rows_on=True)
        self.assertTrue(seen)
        for cli, env in seen:
            for name in secret_names() + ("GH_TOKEN", "GITHUB_TOKEN"):
                self.assertNotIn(name, env, (cli, name))
            if cli != "claude":
                self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env, cli)


class FirstLineAndExpectedCountTests(unittest.TestCase):
    def test_the_first_line_names_all_four_switches_in_order(self):
        self.assertEqual(switches.first_line({}), "Switches: session_probe off, model_rows off, seed_goal off, seed_queue off")
        self.assertEqual(switches.first_line({"model_rows": True, "seed_queue": True}),
                         "Switches: session_probe off, model_rows on, seed_goal off, seed_queue on")
        self.assertEqual(switches.first_line(None), "Switches: session_probe off, model_rows off, seed_goal off, seed_queue off")

    def test_the_expected_count_comes_from_the_limits_in_the_code(self):
        rows = sum(len(modelrows.rows(cli)) for cli in modelrows.ORDER)
        line = switches.expected_line(len(container.session_clis({})))
        self.assertEqual(line, "Expected requests this run (ceiling): up to %d session probe turns and %d model row turns"
                         % (switches.TURNS_PER_HELPER * len(container.session_clis({})), rows))
        self.assertGreater(rows, modelrows.MAX_ROWS_PER_SLICE, "an only-this run is not held to the 12 row cap")

    def run_slice_up_to_the_first_report(self, store, only):
        if only:
            self.assertTrue(snapshot.set_session_probe_only(store, True))
        lines = []

        def stop(*a, **k):
            raise RuntimeError("stop after the first lines")

        project = types.SimpleNamespace(id="toy", user="u", home="/nowhere", owner=None, enabled=True)
        from unittest import mock
        with mock.patch("deploy.container.signin_report", side_effect=stop):
            with self.assertRaises(RuntimeError):
                container.run_slice(project, 60, store, environ={}, out=lines.append)
        return lines

    def test_the_first_line_of_a_slice_is_the_switch_line_and_nothing_comes_before_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines = self.run_slice_up_to_the_first_report(tmp, only=False)
            self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^Switches: session_probe off, model_rows off, seed_goal off, seed_queue off, LIMITS PAUSED until \d{4}-\d\d-\d\d$")  # G-0396, G-0399: on by default, with its last day

    def test_an_only_this_run_prints_the_expected_count_right_after_the_first_line_and_before_anything_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines = self.run_slice_up_to_the_first_report(tmp, only=True)
            self.assertEqual(len(lines), 2, lines)
            self.assertTrue(lines[0].startswith("Switches: "))
            self.assertEqual(lines[1], switches.expected_line(len(container.session_clis({}))))

    def test_a_flag_file_turns_a_switch_on_in_the_first_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot.set_switch(tmp, "model_rows", True)
            lines = self.run_slice_up_to_the_first_report(tmp, only=False)
            self.assertIn("model_rows on", lines[0])


class OnlyThisFlagCanBeSetByOneFunctionTests(unittest.TestCase):
    """Q-1065: the SESSION_PROBE_ONLY flag is set by `session-probe-now` and by nothing else: not the seed, not a default, not a name
    in the environment."""

    def sources(self):
        for folder in ("deploy", "umwayi"):
            for path in sorted((REPO / folder).glob("*.py")):
                yield path, path.read_text(encoding="utf-8")

    def test_exactly_one_function_calls_the_setter_with_true(self):
        callers = []
        for path, text in self.sources():
            for number, line in enumerate(text.splitlines(), 1):
                if "set_session_probe_only(" in line and not line.lstrip().startswith(("def ", "#", '"""')) and "True" in line:
                    callers.append((path.name, number))
        self.assertEqual(len(callers), 1, callers)
        self.assertEqual(callers[0][0], "container.py")
        text = (REPO / "deploy/container.py").read_text(encoding="utf-8").splitlines()
        owner = next(l for l in reversed(text[:callers[0][1]]) if l.startswith("def "))
        self.assertTrue(owner.startswith("def session_probe_now("), owner)

    def test_the_seed_files_never_name_the_flag_or_its_setter(self):
        for path in sorted((REPO / "deploy").glob("seed*.py")) + [REPO / "deploy/driver.py", REPO / "deploy/boot.py"]:
            text = path.read_text(encoding="utf-8")
            for word in ("SESSION_PROBE_ONLY", "set_session_probe_only", "session_probe_only_asked"):
                self.assertNotIn(word, text, (path.name, word))

    def test_no_environment_name_turns_the_flag_on(self):
        for path, text in self.sources():
            for line in text.splitlines():
                if "SESSION_PROBE_ONLY" in line or "session_probe_only" in line.lower():
                    self.assertNotRegex(line, r"environ(\.get|\[)|os\.getenv", (path.name, line))
        snap = (REPO / "deploy/snapshot.py").read_text(encoding="utf-8")
        body = snap[snap.index("def session_probe_only_asked"):].split("\ndef ")[0]
        self.assertNotIn("environ", body)

    def test_a_default_run_does_not_set_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(snapshot.session_probe_only_asked(tmp))
            self.assertFalse(snapshot.session_probe_only_asked(None))
            for name in switches.NAMES:
                snapshot.set_switch(tmp, name, True)  # every switch on does not make an only-this run
            self.assertFalse(snapshot.session_probe_only_asked(tmp))


class ScrubBeforeTheCutTests(unittest.TestCase):
    def assert_clean(self, shown, secret, label):
        self.assertNotIn(secret, shown, label)
        self.assertNotIn(secret[:8], shown, label)
        self.assertNotIn(secret[-8:], shown, label)

    def test_the_session_and_model_row_reason_is_scrubbed_before_it_is_cut(self):
        for name, text, secret in shapes():
            reason = container.turn_reason(1, False, text)
            self.assertTrue(reason.startswith("exit 1"), reason)
            self.assert_clean(reason, secret, name)
            self.assertLessEqual(len(reason), len("exit 1: ") + container.REASON_MAX, name)

    def test_the_token_that_straddles_the_cut_is_gone_not_cut_in_two(self):
        text = PREFIX70 + SECRET
        self.assertLess(len(PREFIX70), container.REASON_MAX)
        self.assertGreater(len(text), container.REASON_MAX)
        reason = container.turn_reason(1, False, text)
        self.assert_clean(reason, SECRET, "split")
        self.assertIn("<redacted>", reason)

    def test_the_sign_in_check_reason_is_scrubbed_before_it_is_cut(self):
        for name, text, secret in shapes():
            with tempfile.TemporaryDirectory() as tmp:
                project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
                lines = []

                def run(argv, **kw):
                    return Done(1, text.encode())

                container.signin_check_step(project, {"grok": True}, lambda n: "/bin/" + n if n == "grok" else None, {},
                                            lines.append, run=run)
            self.assertTrue(lines, name)
            for line in lines:
                self.assert_clean(line, secret, name)

    def test_the_scrub_words_cover_snake_and_kebab_names_and_passwords(self):
        for text in ("failed api_" + "key=" + SHORT, "failed db-" + "password: " + SHORT, "failed access_" + "token=" + SHORT,
                     "failed client_" + "secret = " + SHORT):
            shown = container.scrub_head(text)
            self.assertIsNotNone(shown, text)
            self.assertNotIn(SHORT, shown, text)
            self.assertNotIn(SHORT[:6], shown, text)


class Planted(Fake):
    """Every turn fails with the secret in its stdout and in its stderr."""

    def __init__(self, home, secret):
        super().__init__(home)
        self.secret = secret

    def __call__(self, argv, **kw):
        super().__call__(argv, **kw)
        text = ("error: request failed Authorization: Bearer " + self.secret + "\napi_" + "key=" + self.secret + "\n").encode()
        done = Done(1, text)
        done.stderr = text
        return done


class PlantedSecretTests(unittest.TestCase):
    def test_a_secret_in_a_cli_output_reaches_no_log_line_status_row_or_record_file(self):
        case = type("Case", (Base,), {"runTest": lambda self: None})()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.step(Planted(case.home, SECRET), rows_on=True)
        shown = case.text()
        self.assertIn("first turn failed", shown)  # the reason lines did print, with the secret scrubbed out of them
        self.assertNotIn(SECRET, shown)
        self.assertNotIn(SECRET[:8], shown)
        hits = []
        for folder in (case.home, case.store, case.base):
            for path in Path(folder).rglob("*"):
                if path.is_file() and SECRET.encode() in path.read_bytes():
                    hits.append(str(path))
        self.assertEqual(hits, [])
        records = [p for p in Path(case.root).rglob("*.json")]
        self.assertTrue(records, "the day records exist and were scanned")

    def test_the_status_row_of_the_sign_in_check_holds_no_secret_either(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = types.SimpleNamespace(id="toy", user="u", home=tmp, enabled=True, owner=None)
            lines = []

            def run(argv, **kw):
                done = Done(1, ("error Bearer " + SECRET).encode())
                done.stderr = ("api_" + "key=" + SECRET).encode()
                return done

            container.signin_check_step(project, {"grok": True, "agy": True}, lambda n: "/bin/" + n, {}, lines.append, run=run)
            self.assertTrue(lines)
            for line in lines:
                self.assertNotIn(SECRET, line)
                self.assertNotIn(SECRET[:8], line)


class StatusAndLimitsTextTests(unittest.TestCase):
    def test_the_status_text_says_who_started_the_third_run_and_keeps_not_proven(self):
        text = (REPO / "docs-parts/status-log/G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertIn("The owner started the third real Modal run and said go", text)
        self.assertIn("Spent: session_probe 28 requests, model_rows 12, seed_goal 0, seed_queue 0", text)
        self.assertIn("not proven on Modal", text)
        self.assertIn("fourth real run", text)

    def test_the_limits_text_names_the_scrub_words_and_the_short_value_gap(self):
        text = (REPO / "docs-parts/known-limits/G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertIn("scrubbed before it is cut", text)
        self.assertIn("shorter than 20 characters", text)


if __name__ == "__main__":
    unittest.main()
