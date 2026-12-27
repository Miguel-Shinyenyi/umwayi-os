"""G-0304 PR 4: the Modal deploy pipeline. No `modal` package and no account exist here, so the Modal file, the workflow
and the docs are read as text, and the sign-in check runs against fake CLI programs on a temporary path."""
import ast
import os
import re
import stat
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container

REPO = Path(__file__).resolve().parent.parent
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
CONTAINER = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
WORKFLOW = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
DOC = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
CODE = "\n".join(line for line in WORKFLOW.splitlines() if not line.lstrip().startswith("#"))
PLANT = "sk-planted-" + "z" * 24


def constant(name):
    for node in ast.parse(MODAL).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def code_of(text):
    """Python source without docstrings and comments."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(getattr(node.body[0], "value", None), ast.Constant) and isinstance(node.body[0].value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
    return ast.unparse(tree)


class SecretTests(unittest.TestCase):
    def test_the_secret_names_are_exact_and_the_helper_secret_is_gone(self):
        self.assertEqual(constant("SECRET_NAMES"), ("umwayi-github", "umwayi-ntfy", "umwayi-blocklist", "umwayi-cli-signin"))
        self.assertNotIn("umwayi-helper", code_of(MODAL))

    def test_no_api_key_variable_is_read_or_passed_on_by_the_container(self):
        code = code_of(CONTAINER)
        for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENCODE_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "META_API_KEY"):
            self.assertNotIn(name, code, name)
        self.assertIsNone(re.search(r"API_KEY", code.replace("MUSE_API_KEY", "")), "an API key variable is named")
        for name in container.PASSED_ON + container.HELPER_VARS:
            self.assertNotIn("API_KEY", name)

    def test_the_helper_versions_are_exact_and_none_is_latest(self):
        self.assertRegex(constant("HELPER_VERSION"), r"^\d+\.\d+\.\d+$")
        for package, version in constant("EXTRA_HELPERS") + constant("EXTRA_PIP"):
            self.assertRegex(version, r"^\d+\.\d+\.\d+(-[0-9a-z]+)?$", package)
        self.assertNotIn("@latest", MODAL)
        self.assertIn("{_package}@{_version}", MODAL)

    def test_the_extra_helpers_are_the_confirmed_ones_and_the_doc_names_what_is_left_out(self):
        packages = [p for p, _v in constant("EXTRA_HELPERS")]
        self.assertEqual(packages, ["@openai/codex", "@github/copilot", "@moonshot-ai/kimi-code", "@sourcegraph/amp", "@xai-official/grok", "@google/gemini-cli"])  # G-0403: Grok added, owner yes 2026-12-21; G-0689d: Gemini CLI added last (e2e34 install check)
        self.assertIn("Muse Code", DOC)
        self.assertIn("Hermes Agent", DOC)
        self.assertIn("checksum", DOC)


def fake_cli(folder, name, exit_code, prints=PLANT):
    """A program that prints a planted key and exits with `exit_code`, and records its arguments."""
    path = Path(folder) / name
    path.write_text("#!/bin/sh\necho \"%s $*\" >> \"%s/calls.txt\"\necho %s\nexit %d\n" % (name, folder, prints, exit_code),
                    encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


class SignInCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        home = self.dir / "home"
        home.mkdir()
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(home), enabled=True)
        self.seen = []
        self.exits = {}

    def which(self, name):
        found = self.dir / name
        return str(found) if found.exists() else None

    def run_as_self(self, argv, **kw):
        """Runs the program for real, minus the `runuser` prefix (this machine has no such user), with the output
        thrown away as the real call does. The environment and the arguments are recorded."""
        self.seen.append((list(argv), kw))
        argv = argv[4:] if argv[:2] == ["runuser", "-u"] else argv
        return subprocess.run(argv, check=False, env=kw.get("env"), stdout=kw.get("stdout"), stderr=kw.get("stderr"),
                              stdin=kw.get("stdin"), timeout=kw.get("timeout")).returncode

    def report(self, environ=None):
        return container.signin_report(self.p, environ or {}, self.which, self.run_as_self)

    def test_signed_in_and_not_signed_in_follow_the_exit_code_of_the_status_command(self):
        fake_cli(self.dir, "claude", 0)
        fake_cli(self.dir, "codex", 1)
        r = self.report()
        self.assertTrue(r["installed"])
        text = "\n".join(r["lines"])
        self.assertIn("helper claude: signed in.", text)
        self.assertIn("helper codex: not signed in", text)
        self.assertEqual(r["signed"], 1)  # codex is not a panel platform
        calls = (self.dir / "calls.txt").read_text()
        self.assertIn("claude auth status", calls)
        self.assertIn("codex login status", calls)

    def test_a_cli_with_no_status_command_is_unchecked_never_signed_in(self):
        fake_cli(self.dir, "opencode", 0)
        fake_cli(self.dir, "kimi", 0)
        r = self.report({"OPENCODE_API_KEY": "x", "GEMINI_API_KEY": "x"})
        text = "\n".join(r["lines"])
        self.assertIn("helper opencode: installed, sign_in_unchecked", text)
        self.assertIn("helper kimi: installed, off by default (sign_in_unchecked: no status command, and it is not probed), so it sits out.", text)  # G-0713d: kimi is off by default, still installed and unchecked
        self.assertEqual(r["signed"], 0)
        self.assertEqual(container.helper_problem({}, self.which, self.p, self.run_as_self), container.NO_SIGN_IN)
        self.assertFalse((self.dir / "calls.txt").exists())  # nothing was run for them

    def test_a_planted_key_printed_by_a_cli_is_never_echoed_or_kept(self):
        fake_cli(self.dir, "claude", 0)
        fake_cli(self.dir, "codex", 1)
        r = self.report({"CLAUDE_CODE_OAUTH_TOKEN": PLANT})
        self.assertNotIn(PLANT, "\n".join(r["lines"]))
        problem = container.helper_problem({}, self.which, self.p, self.run_as_self)
        self.assertIsNone(problem)

    def test_the_status_command_runs_with_an_environment_built_from_nothing(self):
        fake_cli(self.dir, "claude", 0)
        self.p.owner = "0123456789abcdef"  # G-0310 point 5: the token reaches the admin's project only
        env_in = {"GH_TOKEN": "g", "ANTHROPIC_API_KEY": "a", "OPENAI_API_KEY": "o", "CLAUDE_CODE_OAUTH_TOKEN": "tok",
                  container.ADMIN_OWNER_ENV: self.p.owner}
        self.report(env_in)
        argv, kw = self.seen[-1]
        self.assertEqual(argv[:4], ["runuser", "-u", "umwayi-toy", "--"])
        self.assertEqual(sorted(kw["env"]), ["CLAUDE_CODE_OAUTH_TOKEN", "HOME", "LANG", "LOGNAME", "PATH", "USER"])
        self.assertEqual(kw["env"]["HOME"], self.p.home)
        self.assertEqual(kw["stdout"], subprocess.DEVNULL)
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertLessEqual(kw["timeout"], 60)

    def test_only_claude_gets_a_token_variable(self):
        fake_cli(self.dir, "codex", 0)
        self.report({"CLAUDE_CODE_OAUTH_TOKEN": "tok"})
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", self.seen[-1][1]["env"])

    def test_a_missing_command_a_hang_and_a_refusal_all_read_as_not_signed_in(self):
        self.assertFalse(container._signed_in("claude", {}, self.p, self.which, self.run_as_self))  # not installed
        fake_cli(self.dir, "claude", 0)

        def hang(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 60)

        def refuse(argv, **kw):
            raise PermissionError("no")
        self.assertFalse(container._signed_in("claude", {}, self.p, self.which, hang))
        self.assertFalse(container._signed_in("claude", {}, self.p, self.which, refuse))
        self.assertFalse(container._signed_in("claude", {}))  # no project and no runner: nothing runs

    def test_the_start_line_names_the_secret_and_no_value(self):
        text = container.HELPER_TEXT[container.NO_SIGN_IN]
        self.assertIn("umwayi-cli-signin", text)
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", text)
        self.assertNotIn("umwayi-helper", text)


class WorkflowTests(unittest.TestCase):
    def test_it_never_runs_on_a_pull_request(self):
        on = re.search(r"^on:\n((?:  .*\n)+)", CODE, re.M).group(1)
        self.assertEqual(re.findall(r"^  (\w+):", on, re.M), ["workflow_run", "workflow_dispatch"])
        self.assertNotIn("pull_request", CODE)
        self.assertIn("workflows: [tests]", CODE)
        self.assertIn("branches: [main]", CODE)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", CODE)
        self.assertIn("github.event.workflow_run.event == 'push'", CODE)

    def test_every_action_is_pinned_by_a_full_commit_sha(self):
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", CODE, re.M)
        self.assertGreaterEqual(len(uses), 2)
        for use in uses:
            self.assertRegex(use, r"^[\w./-]+@[0-9a-f]{40}$", use)

    def test_one_deploy_at_a_time_and_none_is_cancelled(self):
        self.assertRegex(CODE, r"concurrency:\n  group: deploy\n  cancel-in-progress: false")

    def test_the_token_is_read_in_one_step_and_only_the_two_modal_lines_use_secrets(self):
        lines = [ln.strip() for ln in CODE.splitlines() if "secrets." in ln]
        self.assertEqual(lines, ["MODAL_TOKEN_ID: ${{ secrets.MODAL_TOKEN_ID }}",
                                 "MODAL_TOKEN_SECRET: ${{ secrets.MODAL_TOKEN_SECRET }}"])
        self.assertEqual(CODE.count("${{ secrets."), 2)
        self.assertNotIn("secrets.GITHUB_TOKEN", CODE)

    def test_nothing_is_traced_or_echoed_and_permissions_are_read_only(self):
        self.assertNotIn("set -x", CODE)
        self.assertIsNone(re.search(r"\bset\s+-[a-zA-Z]*x|bash\s+-[a-zA-Z]*x|ACTIONS_STEP_DEBUG", CODE))
        self.assertIsNone(re.search(r"echo[^\n]*\$\{?MODAL_TOKEN", CODE))
        self.assertRegex(CODE, r"permissions:\n  contents: read\n")
        self.assertNotIn("write", CODE.split("jobs:")[0].replace("workflow_dispatch", ""))

    def test_it_deploys_both_apps_the_accounts_one_only_on_the_variable_and_prints_the_commit(self):
        self.assertIn("python -m modal deploy deploy/modal_projects.py", CODE)
        self.assertIn("python -m modal deploy deploy/modal_web.py", CODE)
        self.assertLess(CODE.index("DEPLOY_ACCOUNTS\" = \"true\""), CODE.index("deploy/modal_web.py"))
        self.assertIn("vars.DEPLOY_ACCOUNTS", CODE)
        self.assertIn("git rev-parse HEAD", CODE)
        self.assertRegex(CODE, r'pip install "modal==\d+\.\d+\.\d+"')

    def test_a_rollback_target_must_be_on_main_and_a_missing_token_deploys_nothing(self):
        self.assertIn("git merge-base --is-ancestor HEAD origin/main", CODE)
        self.assertIn("fetch-depth: 0", CODE)
        self.assertIn("persist-credentials: false", CODE)
        self.assertIn("Nothing was deployed", CODE)

    def test_a_deploy_is_cut_after_thirty_minutes(self):
        self.assertIn("timeout-minutes: 30", CODE)


class DocTests(unittest.TestCase):
    def test_the_doc_names_every_secret_and_github_name(self):
        for name in ("umwayi-github", "umwayi-ntfy", "umwayi-blocklist", "umwayi-cli-signin", "umwayi-accounts",
                     "MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET", "DEPLOY_ACCOUNTS", "CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN",
                     "NTFY_TOPIC", "UMWAYI_BLOCKLIST", "deploy.yml"):
            self.assertIn(name, DOC, name)

    def test_the_doc_lists_each_helper_and_the_owner_decisions_and_holds_no_real_value(self):
        for name in ("Claude Code", "Codex", "Muse Code", "OpenCode", "Kimi Code", "Antigravity", "Owner decisions", "Rollback"):
            self.assertIn(name, DOC, name)
        self.assertNotIn("umwayi-helper` sets", DOC)
        self.assertIsNone(re.search(r"(ghp_|github_pat_|sk-ant-|sk-[A-Za-z0-9]{20}|ak-[A-Za-z0-9]{16})", DOC + WORKFLOW))
        self.assertNotIn(chr(0x2014), DOC + WORKFLOW + CONTAINER + MODAL)  # no em dash


if __name__ == "__main__":
    unittest.main()
