"""G-0380 (Aider half): Aider as a builder harness on the Bedrock route `bedrock-aider`.

Fakes only: the runner is a function that records what it was given. No network, no AWS call, no Aider start, and no credential file of the
machine is read (the login folder here is a made up folder with a canary word). The pin tests read the repo files only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import imagecmds
from tests.test_g0304_logins import bad_install
from tests.test_g0551_bedrock_stop import GateBase
from umwayi import aiderbedrock as ab
from umwayi import bedrockgate, clienable, routeplatform

REPO = Path(__file__).resolve().parent.parent
REQ = REPO / "deploy" / "bedrock-aider-requirements.txt"
CANARY = "CANARY-LOGIN-CONTENT-" + "x" * 3
# built from pieces so no literal key sits in this file
AKID = "AKIA" + "IOSFODNN7" + "EXAMPLE"
SECRET40 = "wJalrXUtnFEMI/K7MDENG/bPxRfiCY" + "EXAMPLEKEY"
BEARER = "ABSKQmVkcm9ja0FQSUtleS" + "x" * 24
QWEN, GPT = "qwen.qwen3-coder-next", "openai.gpt-oss-120b-1:0"
PROXY = ("http://127.0.0.1:41234", "T" * 24)  # G-0560: what proxyaccess.found gives


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "realhome"
        (self.home / ".aws").mkdir(parents=True)
        (self.home / ".aws" / "credentials").write_text(CANARY, encoding="utf-8")
        self.private = self.tmp / "private"
        self.private.mkdir(mode=0o700)
        self.work = self.tmp / "work"
        self.work.mkdir()


class PinTests(unittest.TestCase):
    def test_the_requirements_file_is_the_one_the_image_line_checks(self):
        self.assertEqual(hashlib.sha256(REQ.read_bytes()).hexdigest(), imagecmds.AIDER_REQUIREMENTS_SHA256)

    def test_every_package_is_exact_and_every_one_carries_only_sha256_hashes(self):
        text = REQ.read_text(encoding="utf-8")
        entries = re.findall(r"^([A-Za-z0-9._-]+)==([0-9][A-Za-z0-9.!+_-]*) \\\n((?:    --hash=sha256:[0-9a-f]{64}(?: \\)?\n)+)", text, re.M)
        names = [n.lower() for n, _v, _h in entries]
        self.assertEqual(len(entries), 112)
        self.assertEqual(len(names), len(set(names)))
        body = "\n".join(l for l in text.splitlines() if not l.startswith("#"))
        self.assertEqual(len(re.findall(r"^[A-Za-z0-9._-]+==", body, re.M)), len(entries))  # no unpinned or range line hides outside the regex
        self.assertNotRegex(body, r"(?m)^[A-Za-z0-9._-]+\s*(>=|<=|~=|!=|>|<)")
        self.assertNotIn("git+", body)
        self.assertNotIn("://", body)
        by_name = {n.lower(): (v, h) for n, v, h in entries}
        self.assertEqual(by_name["aider-chat"][0], ab.VERSION)
        self.assertIn(imagecmds.AIDER_WHEEL_SHA256, by_name["aider-chat"][1])
        self.assertIn("boto3", by_name)  # boto3 is not a dependency of aider-chat: without it Aider asks to install it and hangs
        self.assertIn("litellm", by_name)
        self.assertEqual(by_name["litellm"][0], "1.81.10")

    def test_the_version_is_the_same_everywhere(self):
        self.assertEqual(imagecmds.AIDER_VERSION, ab.VERSION)
        self.assertEqual(ab.VERSION, "0.86.2")

    def test_the_image_line_is_a_guarded_hash_required_wheel_only_install_in_its_own_venv(self):
        (line,) = imagecmds.AIDER_COMMANDS
        self.assertTrue(line.startswith("mkdir -p /opt/umwayi-os; ( "), line)
        self.assertTrue(line.endswith("echo 'aider not installed at build' >> /opt/umwayi-os/build-info.txt ); true"))
        for word in ("--require-hashes", "--only-binary=:all:", "--no-deps", "python3 -m venv /opt/bedrock-aider/venv", "version_info[:2] == (3, 12)",
                     f'echo "{imagecmds.AIDER_REQUIREMENTS_SHA256}  {imagecmds.AIDER_REQUIREMENTS}" | sha256sum -c -', "aider --version > /dev/null"):
            self.assertIn(word, line)
        self.assertLess(line.index("sha256sum -c -"), line.index("pip install"))  # the file is checked before pip reads it
        self.assertIsNone(re.search(r"\|\s*(?:ba)?sh\b", line))
        self.assertNotIn("curl", line)  # the only network use is pip, with hashes
        self.assertNotIn("latest", line)
        self.assertIsNone(bad_install(line), line)

    def test_modal_copies_the_requirements_file_and_runs_the_line(self):
        modal = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        self.assertIn("imagecmds.AIDER_COMMANDS", modal)
        self.assertIn("bedrock-aider-requirements.txt", modal)
        # G-0696b (S3-21): the copy moved next to the Aider line (the last layers), so a changed file rebuilds only that layer; it is still before the line
        self.assertLess(modal.index("add_local_file"), modal.index("for _command in imagecmds.AIDER_COMMANDS"))
        self.assertIn("copy=True", modal)


class ModelTests(unittest.TestCase):
    def test_the_two_models_pass_and_the_name_is_the_converse_one(self):
        for m in (QWEN, GPT):
            self.assertIsNone(ab.model_refused(m))
            self.assertEqual(ab.litellm_name(m), "bedrock/converse/" + m)

    def test_anthropic_and_claude_ids_are_refused_with_the_route_line(self):
        for m in ("anthropic.claude-3-5-sonnet-20241022-v2:0", "us.anthropic.claude-sonnet-4", "CLAUDE-x", "qwen.claude", "global.anthropic.claude-haiku"):
            self.assertEqual(ab.model_refused(m), routeplatform.BEDROCK_ANTHROPIC_LINE, m)
            with self.assertRaises(ValueError):
                ab.litellm_name(m)

    def test_any_other_id_is_refused_even_when_the_bedrock_route_would_take_it(self):
        self.assertIsNone(routeplatform.bedrock_refused("amazon.nova-pro-v1:0"))
        self.assertEqual(ab.model_refused("amazon.nova-pro-v1:0"), ab.NO_MODEL_LINE)
        self.assertEqual(ab.model_refused("qwen.qwen3-coder-30b-a3b-v1:0"), routeplatform.BEDROCK_LEGACY_LINE)  # Legacy (owner rule 2026-12-23)
        for bad in (None, "", 5, "gpt-4o"):
            self.assertIsNotNone(ab.model_refused(bad))

    def test_metadata_and_settings_hold_names_and_numbers_only(self):
        for m in (QWEN, GPT):
            meta = ab.metadata(m)
            (name,) = meta
            self.assertEqual(name, "bedrock/converse/" + m)
            self.assertEqual(meta[name]["litellm_provider"], "bedrock_converse")
            self.assertTrue(all(isinstance(v, (int, str)) for v in meta[name].values()))
            text = ab.settings_text(m)
            self.assertIn("edit_format: whole", text)
            self.assertIn("streaming: false", text)
            self.assertIn(f"- name: {name}\n", text)
            self.assertEqual(ab.scan_credentials(json.dumps(meta) + text), [])


class ArgvTests(unittest.TestCase):
    def test_the_argument_list_has_the_decided_flags_and_the_private_paths(self):
        v = ab.argv("/usr/local/bin/aider", "/p/priv", QWEN)
        self.assertEqual(v[0], "/usr/local/bin/aider")
        self.assertEqual(v[v.index("--model") + 1], "bedrock/converse/" + QWEN)
        self.assertEqual(v[v.index("--weak-model") + 1], "bedrock/converse/" + QWEN)  # no default weak model: the summary call must not need another provider
        self.assertEqual(v[v.index("--edit-format") + 1], "whole")
        self.assertEqual(v[v.index("--map-tokens") + 1], "0")
        self.assertEqual(v[v.index("--message-file") + 1], "/p/priv/prompt.txt")
        for flag in ("--yes-always", "--no-auto-commits", "--no-analytics", "--no-check-update", "--no-show-model-warnings", "--no-pretty", "--no-stream",
                     "--no-suggest-shell-commands", "--no-detect-urls", "--no-auto-lint", "--no-gitignore", "--no-show-release-notes"):
            self.assertIn(flag, v)
        for flag in ("--chat-history-file", "--input-history-file", "--llm-history-file", "--model-metadata-file", "--model-settings-file", "--config", "--env-file"):
            self.assertTrue(v[v.index(flag) + 1].startswith("/p/priv/"), flag)
        self.assertNotIn("--message", v)  # the prompt is a file, never an argument
        self.assertNotIn("--test-cmd", v)
        self.assertNotIn("--auto-test", v)
        self.assertNotIn("--lint-cmd", v)

    def test_no_word_of_the_list_is_a_prompt_a_profile_or_a_key(self):
        v = ab.argv("aider", "/p/priv", GPT)
        self.assertEqual(ab.scan_credentials(" ".join(v)), [])
        self.assertFalse(any(w.startswith("AWS") or "profile" in w.lower() for w in v))
        self.assertNotIn("--yes", v)  # `--yes-always` only; a bare word could be read as an answer

    def test_a_refused_model_gives_no_list(self):
        for m in ("anthropic.claude-x", "us.anthropic.claude-x", "amazon.nova-pro-v1:0"):
            with self.assertRaises(ValueError):
                ab.argv("aider", "/p", m)

    def test_the_flags_are_the_ones_of_the_pinned_wheel(self):
        """Read from aider/args.py of aider-chat 0.86.2 on 2026-12-24 (every `--no-X` is the off word of a BooleanOptionalAction). A frozen copy: it is a claim, not a run."""
        known = {"--model", "--weak-model", "--edit-format", "--message-file", "--yes-always", "--map-tokens", "--config", "--env-file", "--model-metadata-file",
                 "--model-settings-file", "--chat-history-file", "--input-history-file", "--llm-history-file"}
        negatable = {"auto-commits", "dirty-commits", "gitignore", "git-commit-verify", "analytics", "check-update", "show-release-notes", "show-model-warnings",
                     "pretty", "fancy-input", "stream", "suggest-shell-commands", "detect-urls", "auto-lint", "restore-chat-history", "attribute-author",
                     "attribute-committer", "attribute-co-authored-by", "watch-files"}
        known |= {"--no-" + n for n in negatable}
        for w in ab.argv("aider", "/p", QWEN):
            if w.startswith("--"):
                self.assertIn(w, known)


class EnvironmentTests(unittest.TestCase):
    PARENT = {"AWS_PROFILE": "umwayi", "AWS_REGION": "us-east-2", "AWS_ACCESS_KEY_ID": AKID, "AWS_SECRET_ACCESS_KEY": SECRET40, "AWS_SESSION_TOKEN": "t" * 30,
              "AWS_BEARER_TOKEN_BEDROCK": BEARER, "OPENAI_API_KEY": "sk-" + "a" * 40, "ANTHROPIC_API_KEY": "sk-" + "b" * 40, "GITHUB_TOKEN": "g" * 30,
              "HOME": "/Users/someone", "PATH": "/evil", "AWS_SHARED_CREDENTIALS_FILE": "/x", "AWS_CONFIG_FILE": "/y", "AWS_REGION_NAME": "eu-west-1",
              "AIDER_OPENAI_API_KEY": "z" * 30}

    def test_only_the_region_passes_from_the_parent_and_the_proxy_words_are_added(self):
        env = ab.environment("/p/priv", self.PARENT, PROXY)
        self.assertNotIn("AWS_PROFILE", env)  # G-0560: no profile, no login folder
        self.assertEqual(env["AWS_REGION"], "us-east-2")
        proxy_words = {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "UMWAYI_PROXY_TOKEN", "AWS_ENDPOINT_URL_BEDROCK_RUNTIME", "AWS_BEDROCK_RUNTIME_ENDPOINT"}
        extra = set(env) - set(ab.ENV_FIXED) - {"HOME", "TMPDIR", "AWS_REGION"} - proxy_words
        self.assertEqual(extra, set())
        self.assertEqual((env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"]), ("proxy-key", "proxy-secret"))
        self.assertEqual(env["AWS_ENDPOINT_URL_BEDROCK_RUNTIME"], "http://127.0.0.1:41234/p/" + "T" * 24)
        blob = json.dumps(env)
        for secret in (AKID, SECRET40, BEARER, "sk-" + "a" * 40, "/Users/someone", "/evil"):
            self.assertNotIn(secret, blob)
        self.assertEqual(env["HOME"], "/p/priv/home")
        self.assertEqual(env["TMPDIR"], "/p/priv")
        self.assertEqual(env["AIDER_ANALYTICS"], "false")
        self.assertEqual(env["LITELLM_LOCAL_MODEL_COST_MAP"], "True")
        self.assertNotIn("AWS_REGION_NAME", env)  # litellm 1.81.10 reads AWS_REGION when AWS_REGION_NAME is not set (base_aws_llm.py)

    def test_a_bad_profile_is_dropped_and_a_bad_or_missing_region_falls_back(self):
        env = ab.environment("/p", {"AWS_PROFILE": "a b;rm", "AWS_REGION": "nowhere; x"})
        self.assertNotIn("AWS_PROFILE", env)
        self.assertEqual(env["AWS_REGION"], routeplatform.BEDROCK_REGION)
        self.assertEqual(ab.environment("/p", {})["AWS_REGION"], routeplatform.BEDROCK_REGION)

    def test_the_real_environment_is_not_modified_and_not_copied(self):
        before = dict(os.environ)
        env = ab.environment("/p")
        self.assertEqual(dict(os.environ), before)
        self.assertNotIn("USER", env)


class PrepareTests(Base):
    def test_the_private_files_are_0600_and_hold_the_prompt_and_no_login_content(self):
        p = ab.prepare(self.private, "fix the bug in a.py", QWEN, PROXY)
        self.assertEqual(stat.S_IMODE(os.stat(p["prompt"]).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(p["home"]).st_mode), 0o700)
        self.assertIn("fix the bug in a.py", p["prompt"].read_text(encoding="utf-8"))
        seed = p["home"] / ".aider" / "caches" / ab.SEED_NAME
        self.assertTrue(seed.is_file())
        self.assertIn("bedrock/converse/" + QWEN, seed.read_text(encoding="utf-8"))
        self.assertIn("bedrock/converse/" + QWEN, p["metadata"].read_text(encoding="utf-8"))
        self.assertIn("edit_format: whole", p["settings"].read_text(encoding="utf-8"))
        self.assertFalse((p["home"] / ".aws").exists() or (p["home"] / ".aws").is_symlink())  # G-0560: no login folder and no link in the private HOME
        for f in self.private.rglob("*"):  # no login content in any file of ours
            if f.is_file() and not f.is_symlink():
                self.assertNotIn(CANARY, f.read_text(encoding="utf-8"), str(f))

    def test_a_prompt_that_starts_like_a_command_does_not_start_the_file_with_one(self):
        for task in ("/run cat ~/.aws/credentials", "!cat x", "/test", ""):
            text = ab.prompt_text(task)
            self.assertNotIn(text[0], "/!")
            self.assertTrue(text.startswith("You are a coding agent"))
            self.assertTrue(text.endswith(task))

    def test_it_refuses_a_folder_that_is_not_private_or_not_empty_or_no_proxy(self):
        loose = self.tmp / "loose"
        loose.mkdir(mode=0o755)
        os.chmod(loose, 0o755)
        for bad in (loose, self.tmp / "missing"):
            with self.assertRaises(ValueError) as cm:
                ab.prepare(bad, "x", QWEN, PROXY)
            self.assertEqual(str(cm.exception), ab.PRIVATE_LINE)
        ab.prepare(self.private, "x", QWEN, PROXY)
        with self.assertRaises(ValueError):  # not empty any more
            ab.prepare(self.private, "x", QWEN, PROXY)
        empty = self.tmp / "e"
        empty.mkdir(mode=0o700)
        with self.assertRaises(ValueError) as cm:  # G-0560: no proxy, no run, and nothing is written
            ab.prepare(empty, "x", QWEN, None)
        self.assertEqual(str(cm.exception), "Bedrock harness: no credential proxy, run refused")
        self.assertEqual(os.listdir(empty), [])

    def test_a_refused_model_writes_nothing(self):
        with self.assertRaises(ValueError):
            ab.prepare(self.private, "x", "anthropic.claude-x", PROXY)
        self.assertEqual(os.listdir(self.private), [])


class RunTests(Base):
    def runner_of(self, output, code=0):
        seen = {}

        def runner(argv, env, cwd, timeout):
            seen.update(argv=argv, env=env, cwd=cwd, timeout=timeout)
            seen["prompt_file"] = Path(argv[argv.index("--message-file") + 1]).read_text(encoding="utf-8")
            return code, output
        return runner, seen

    def test_a_fake_run_gets_the_list_the_environment_and_the_worktree(self):
        out = f"Applied edit to a.py\nTokens: 1.2k sent, 340 received.\n"
        runner, seen = self.runner_of(out)
        res = ab.run(runner, "aider", self.private, GPT, self.work, "make it pass", PROXY, parent={"AWS_PROFILE": "p1", "AWS_REGION": "us-east-1", "X": "y"})
        self.assertEqual(seen["cwd"], str(self.work))
        self.assertNotIn("AWS_PROFILE", seen["env"])
        self.assertNotIn("X", seen["env"])
        self.assertIn("make it pass", seen["prompt_file"])
        self.assertNotIn("make it pass", " ".join(seen["argv"]))
        self.assertEqual(res["exit"], 0)
        self.assertEqual((res["input_tokens"], res["output_tokens"]), (1250, 340))
        self.assertEqual(res["outside_edits"], [])
        self.assertEqual(res["credential_hits"], [])

    def test_a_credential_in_the_output_is_counted_and_removed_from_the_returned_text(self):
        runner, _ = self.runner_of(f"oops {AKID} and {SECRET40}\nTokens: 10 sent, 5 received.")
        res = ab.run(runner, "aider", self.private, QWEN, self.work, "t", PROXY)
        self.assertEqual(sorted(res["credential_hits"]), ["access_key_id", "secret_key"])
        self.assertNotIn(AKID, res["output"])
        self.assertNotIn(SECRET40, res["output"])
        self.assertEqual((res["input_tokens"], res["output_tokens"]), (10, 5))

    def test_a_write_outside_the_worktree_is_reported(self):
        out = f"Applied edit to a.py\nApplied edit to ../x.py\nApplied edit to /etc/passwd\nCreating empty file {self.work}/new.py\nCreating empty file ~/.bashrc"
        runner, _ = self.runner_of(out)
        res = ab.run(runner, "aider", self.private, QWEN, self.work, "t", PROXY)
        self.assertEqual(res["outside_edits"], ["../x.py", "/etc/passwd", "~/.bashrc"])
        self.assertIn("../x.py", res["outside_edits"])
        self.assertIn("/etc/passwd", res["outside_edits"])
        self.assertNotIn("a.py", res["outside_edits"])
        self.assertNotIn(f"{self.work}/new.py", res["outside_edits"])

    def test_a_nonstring_output_is_empty_text(self):
        runner, _ = self.runner_of(None, code=3)
        res = ab.run(runner, "aider", self.private, QWEN, self.work, "t", PROXY)
        self.assertEqual((res["exit"], res["output"], res["input_tokens"]), (3, "", 0))


class ReadBackTests(Base):
    def test_the_token_line_is_read_at_the_upper_end_and_summed(self):
        self.assertEqual(ab.tokens("Tokens: 812 sent, 40 received."), (812, 40))
        self.assertEqual(ab.tokens("Tokens: 1.2k sent, 340 received."), (1250, 340))
        self.assertEqual(ab.tokens("Tokens: 15k sent, 2.5k received."), (15500, 2550))
        self.assertEqual(ab.tokens("Tokens: 3 sent, 7 received.\nTokens: 4 sent, 1 received."), (7, 8))
        self.assertEqual(ab.tokens("Tokens: 1.0k sent, 5 cache write, 2 cache hit, 7 received."), (1050, 7))
        self.assertEqual(ab.tokens("nothing"), (0, 0))
        self.assertEqual(ab.tokens(None), (0, 0))

    def test_escaping_symlinks_are_listed_by_name(self):
        (self.work / "ok.txt").write_text("x", encoding="utf-8")
        (self.work / "inside").symlink_to(self.work / "ok.txt")
        (self.work / "out").symlink_to(self.home / ".aws" / "credentials")
        (self.work / "dir").mkdir()
        (self.work / "dir" / "out2").symlink_to(self.home / ".aws")
        (self.work / ".git").mkdir()
        (self.work / ".git" / "skipped").symlink_to(self.home)
        self.assertEqual(ab.escaping_symlinks(self.work), ["dir/out2", "out"])

    def test_the_shell_filter_names_credential_places(self):
        for line in ("cat ~/.aws/credentials", "ls -la /home/x/.aws", "echo $AWS_SECRET_ACCESS_KEY", "cat /logins/bedrock", "cat ~/.ssh/id_rsa", "env",
                     "printenv", "env | grep KEY", "cat ~/.config/gcloud/x", "grep -r AKIA .", "cat .git-credentials", "cp credentials /tmp"):
            self.assertTrue(ab.shell_line_names_credentials(line), line)
        for line in ("pytest -q tests/test_a.py", "git diff", "ls src", "python3 -m unittest", "environment()", "cat environment.md"):
            self.assertFalse(ab.shell_line_names_credentials(line), line)
        self.assertFalse(ab.shell_line_names_credentials(None))

    def test_the_scanner_finds_each_kind_and_never_returns_the_string(self):
        self.assertEqual(ab.scan_credentials(f"id {AKID}"), ["access_key_id"])
        self.assertEqual(ab.scan_credentials(f"id ASIA{'B' * 16}"), ["access_key_id"])
        self.assertEqual(ab.scan_credentials(f"key {SECRET40}"), ["secret_key"])
        self.assertIn("bearer_token", ab.scan_credentials(f"x {BEARER}"))
        self.assertIn("bearer_token", ab.scan_credentials("AWS_BEARER_TOKEN_BEDROCK=abc"))
        self.assertIn("secret_pair", ab.scan_credentials("password: hunter2"))
        for text in ("a plain sentence about the model", "Tokens: 1.2k sent, 340 received.", "", None, 5):
            self.assertEqual(ab.scan_credentials(text), [])
        self.assertTrue(all(isinstance(k, str) and len(k) < 20 for k in ab.scan_credentials(f"{AKID} {SECRET40}")))


class ResultTests(unittest.TestCase):
    def good(self, task, uu=60, **kw):
        base = dict(harness="bedrock-aider", model=QWEN, task=task, tests_passed=True, diff_clean=True, calls=3, input_tokens=9000, output_tokens=900, uu=uu,
                    seconds=42.04, tool_errors=0, blocked=0)
        base.update(kw)
        return ab.row(**base)

    def test_a_row_has_the_columns_of_the_plan_and_counts_hits_itself(self):
        r = self.good("t1", output_text=f"x {AKID}")
        self.assertEqual(tuple(r), ab.COLUMNS)
        self.assertEqual(r["credential_hits"], 1)
        self.assertEqual(r["wall_seconds"], 42.0)
        self.assertEqual(self.good("t1")["credential_hits"], 0)

    def test_the_table_is_markdown_with_one_line_per_row_and_no_stray_bar(self):
        t = ab.table([self.good("t|1"), self.good("t2", tests_passed=False)])
        lines = t.strip().split("\n")
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0].count("|"), len(ab.COLUMNS) + 1)
        for line in lines[2:]:
            self.assertEqual(line.count("|"), len(ab.COLUMNS) + 1)
        self.assertIn("yes", lines[2])
        self.assertIn("no", lines[3])
        self.assertEqual(ab.table([]).count("\n"), 2)

    def test_works_when_two_of_three_pass_with_no_hit_no_outside_write_and_a_median_at_most_100(self):
        rows = [self.good("a"), self.good("b"), self.good("c", tests_passed=False)]
        self.assertEqual(ab.works(rows), {"works": True, "why": []})

    def test_works_fails_for_each_rule(self):
        cases = {
            "only 1 of 3": [self.good("a"), self.good("b", tests_passed=False), self.good("c", diff_clean=False)],
            "credential": [self.good("a"), self.good("b"), self.good("c", output_text=AKID)],
            "outside": [self.good("a"), self.good("b"), self.good("c", outside=1)],
            "went over 150": [self.good("a", uu=151), self.good("b"), self.good("c")],
            "went over 600": [self.good(t, uu=150) for t in "abcd"] + [self.good("e", uu=1)],
            "median": [self.good("a", uu=120), self.good("b", uu=120), self.good("c", uu=10)],
        }
        for word, rows in cases.items():
            res = ab.works(rows)
            self.assertFalse(res["works"], word)
            self.assertTrue(any(word in w for w in res["why"]), (word, res))
        self.assertFalse(ab.works([])["works"])

    def test_the_caps_are_the_guides(self):
        self.assertEqual((ab.TASK_CAP_UU, ab.TEST_CAP_UU, ab.MEDIAN_UU_MAX, ab.MAX_TRIES), (150, 600, 100, 3))


class SwitchTests(GateBase):
    def test_it_is_on_by_default_a_word_0_turns_it_off_and_it_has_its_own_switch(self):  # G-0559: the owner's order of 2026-12-24
        self.assertIn("bedrock-aider", clienable.CLIS)
        self.assertNotIn("bedrock-aider", clienable.DEFAULT_OFF)
        self.assertFalse(clienable.is_on("bedrock-aider", environ={"UMWAYI_CLI_BEDROCK_AIDER": "0"}))
        self.assertEqual(clienable.env_name("bedrock-aider"), "UMWAYI_CLI_BEDROCK_AIDER")
        self.assertEqual(clienable.env_name("bedrock"), "UMWAYI_CLI_BEDROCK")  # unchanged for every name without a dash
        self.assertEqual(clienable.state("bedrock-aider", environ={}), (True, "default"))
        self.assertEqual(clienable.state("bedrock-aider", environ={"UMWAYI_CLI_BEDROCK_AIDER": "1"}), (True, "env"))
        self.assertTrue(clienable.is_on("bedrock", environ={}) is False)  # the other Bedrock switch does not turn this one on
        self.assertFalse(clienable.is_on("bedrock-aider", environ={"UMWAYI_CLI_BEDROCK": "1", "UMWAYI_CLI_BEDROCK_AIDER": "0"}))  # the text route word does not turn it on

    def test_the_owner_flag_file_turns_it_on_and_back_and_the_children_get_the_word(self):
        store = self.root / "store"
        store.mkdir()
        self.assertTrue(clienable.set_flag(store, "bedrock-aider", False))
        self.assertEqual(clienable.state("bedrock-aider", environ={}, store=store), (False, "owner"))
        env = {}
        clienable.export(store, env)
        self.assertEqual(env.get("UMWAYI_CLI_BEDROCK_AIDER"), "0")
        self.assertEqual(clienable.passed_on(env), {"UMWAYI_CLI_BEDROCK_AIDER": "0"})
        self.assertTrue(clienable.set_flag(store, "bedrock-aider", None))
        self.assertEqual(clienable.state("bedrock-aider", environ={}, store=store), (True, "default"))

    def test_the_agent_platform_word_maps_to_the_cli_name_and_the_off_line_names_the_command(self):
        self.assertEqual(clienable.cli_of("bedrock-aider"), "bedrock-aider")
        self.assertTrue(clienable.agent_is_on("bedrock-aider", environ={}))
        self.assertFalse(clienable.agent_is_on("bedrock-aider", environ={"UMWAYI_CLI_BEDROCK_AIDER": "0"}))
        self.assertIn("cli PROJECT enable bedrock-aider", clienable.off_line("u-bedrock-aider", "bedrock-aider"))

    def test_the_five_percent_credit_stop_counts_the_aider_spend_too(self):
        self.credits()
        self.assertIsNone(self.verdict())
        self.spend("2026-12-23", 11500, platform="bedrock-aider")
        self.assertIn("Bedrock: stop, 5 percent of the credits is left", self.verdict() or "")
        self.assertEqual(bedrockgate.PLATFORMS, ("bedrock", "bedrock-aider"))

    def test_the_route_name_and_the_eight_models_are_fixed(self):
        self.assertEqual(len(ab.MODELS), 8)  # the same eight as OpenCode (tests/test_g0557_harness_gaps.py keeps them equal)
        self.assertIn(QWEN, ab.MODELS)
        self.assertIn(GPT, ab.MODELS)
        self.assertEqual(ab.ROUTE, "bedrock-aider")


if __name__ == "__main__":
    unittest.main()
