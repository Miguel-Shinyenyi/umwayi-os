"""G-0323: copy only the known credential file, say why a CLI was refused, show a redacted status head.

Everything runs on temporary folders with planted fake files and fake commands. No `modal`, no account and no real
sign in exist here."""
import os
import stat
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, logins, snapshot

PLANT = b"planted-fake-login-" + b"z" * 16
PLANT_TEXT = PLANT.decode()
FAKE_KEY = "AB12" + "cd34" * 6  # joined here so no key shaped literal sits in the file


def put(base, rel, data=PLANT):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.mount, self.home = self.base / "logins", self.base / "home"
        self.mount.mkdir()
        self.home.mkdir()

    def install(self):
        return logins.install(self.mount, self.home, None, lambda *a: None)

    def files_in_home(self):
        return sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*") if p.is_file())


class AllowlistTests(Base):
    def test_the_list_names_files_under_login_paths_and_the_folders_stay_excluded(self):
        self.assertEqual(sorted(snapshot.LOGIN_FILES), ["bedrock", "codex", "droid", "muse", "opencode"])  # G-0548
        self.assertEqual(snapshot.LOGIN_FILES["codex"], (".codex/auth.json",))
        self.assertEqual(snapshot.LOGIN_FILES["muse"], (".config/muse/auth.json",))
        self.assertEqual(snapshot.LOGIN_FILES["droid"], (".factory/auth.v2.file", ".factory/auth.v2.key"))  # from the owner's listing
        self.assertEqual(snapshot.LOGIN_FILES["opencode"], (".config/opencode/export.json",))  # G-0323: auth.json was falsified by the owner's listing
        for cli, files in snapshot.LOGIN_FILES.items():
            for rel in files:
                self.assertTrue(any(rel.startswith(path + "/") for path in snapshot.LOGIN_PATHS[cli]), rel)
                self.assertTrue(any(rel.startswith(path + "/") for path in snapshot.LOGIN_EXCLUDES), rel)
        for path in snapshot.LOGIN_PATHS["codex"] + snapshot.LOGIN_PATHS["muse"]:
            self.assertIn(path, snapshot.LOGIN_EXCLUDES, "the whole folder stays out of a snapshot")

    def test_a_codex_folder_with_200_files_and_a_big_sessions_file_copies_only_auth_json(self):
        put(self.mount, ".codex/auth.json")
        for i in range(200):
            put(self.mount, f".codex/sessions/s{i}.jsonl", b"x")
        put(self.mount, ".codex/sessions/huge.jsonl", b"x" * (logins.MAX_FILE + 10))
        report = self.install()
        self.assertEqual(report["present"], ["codex"])
        self.assertEqual(report["refused"], [])
        self.assertEqual(report["reasons"], {})
        self.assertEqual(self.files_in_home(), [".codex/auth.json"])
        self.assertEqual(stat.S_IMODE(os.stat(self.home / ".codex" / "auth.json").st_mode), 0o600)

    def test_muse_and_opencode_copy_only_their_credential_file(self):
        put(self.mount, ".config/muse/auth.json")
        put(self.mount, ".config/muse/cache.bin")
        put(self.mount, ".config/opencode/export.json")
        put(self.mount, ".config/opencode/opencode.json")
        put(self.mount, ".local/share/opencode/log/a.log")
        report = self.install()
        self.assertEqual(sorted(report["present"]), ["muse", "opencode"])
        self.assertEqual(self.files_in_home(), [".config/muse/auth.json", ".config/opencode/export.json"])

    def test_the_opencode_database_is_never_copied(self):
        for name in ("opencode.db", "opencode.db-wal", "opencode.db-shm"):
            put(self.mount, ".local/share/opencode/" + name, b"sessions " + PLANT)
        put(self.mount, ".config/opencode/export.json")
        self.install()
        self.assertEqual(self.files_in_home(), [".config/opencode/export.json"])
        self.assertIn(".local/share/opencode", snapshot.LOGIN_EXCLUDES)

    def test_a_symlink_named_auth_json_is_refused_with_the_reason_symlink(self):
        outside = put(self.base, "outside/secret")
        (self.mount / ".codex").mkdir()
        os.symlink(outside, self.mount / ".codex" / "auth.json")
        report = self.install()
        self.assertEqual(report["refused"], ["codex"])
        self.assertEqual(report["reasons"], {"codex": "symlink"})
        self.assertEqual(self.files_in_home(), [])

    def test_a_symlinked_folder_and_an_oversize_auth_json_are_refused_with_their_words(self):
        outside = put(self.base, "outside/auth.json")
        os.symlink(outside.parent, self.mount / ".codex")
        put(self.mount, ".config/muse/auth.json", b"x" * (logins.MAX_FILE + 1))
        report = self.install()
        self.assertEqual(report["reasons"], {"codex": "symlink", "muse": "too_big"})
        self.assertEqual(self.files_in_home(), [])

    def test_auth_json_that_is_a_folder_is_refused_as_a_kind(self):
        (self.mount / ".codex" / "auth.json").mkdir(parents=True)
        self.assertEqual(self.install()["reasons"], {"codex": "kind"})

    def test_a_cli_without_a_known_file_keeps_the_folder_rule_and_says_why(self):
        for i in range(logins.MAX_FILES + 1):
            put(self.mount, f".kimi-code/f{i}", b"x")
        put(self.mount, ".vibe/big", b"x" * (logins.MAX_FILE + 1))
        put(self.mount, ".config/amp/ok")
        os.symlink(self.base, self.mount / ".gemini")
        os.mkfifo(self.mount / ".copilot")
        report = self.install()
        self.assertEqual(report["reasons"], {"kimi": "too_many", "vibe": "too_big", "copilot": "kind", "agy": "symlink"})
        self.assertEqual(report["present"], ["amp"])
        self.assertTrue(set(report["reasons"].values()) <= set(logins.REASONS))

    def test_droid_copies_only_its_two_credential_files(self):
        put(self.mount, ".factory/auth.v2.file", b"f")
        put(self.mount, ".factory/auth.v2.key", b"k")
        put(self.mount, ".factory/sessions/chat.jsonl", b"private")
        put(self.mount, ".factory/bin/big", b"x" * (logins.MAX_FILE + 1))
        report = self.install()
        self.assertEqual(report["present"], ["droid"])
        self.assertEqual(report["refused"], [])
        home = self.home
        self.assertTrue((home / ".factory" / "auth.v2.file").is_file())
        self.assertTrue((home / ".factory" / "auth.v2.key").is_file())
        self.assertFalse((home / ".factory" / "sessions").exists())
        self.assertFalse((home / ".factory" / "bin").exists())

    def test_no_file_name_or_content_is_in_a_report_or_a_printed_line(self):
        put(self.mount, ".codex/auth.json")
        put(self.mount, ".codex/sessions/secret-session-name.jsonl", b"x")
        for i in range(logins.MAX_FILES + 1):
            put(self.mount, f".kimi-code/leaky-name-{i}", PLANT)
        report = self.install()
        text = logins.line("toy", report) + repr(report)
        for forbidden in (PLANT_TEXT, "secret-session-name", "leaky-name", "auth.json", ".jsonl"):
            self.assertNotIn(forbidden, text)
        self.assertIn("kimi refused (too_many)", logins.line("toy", report))

    def test_the_line_without_reasons_is_the_old_line(self):
        self.assertEqual(logins.line("toy", {"present": ["a"], "absent": [], "refused": ["b"]}),
                         "project toy: login files on the private Volume (a file is not proof that a sign in works; the probe is): a present, b refused.")

    def test_a_slice_that_never_got_a_mount_reports_absent_and_no_reasons(self):
        report = logins.install(None, self.home)
        self.assertEqual(report["reasons"], {})
        self.assertEqual(report["refused"], [])

    def test_present_looks_at_the_credential_file_only(self):
        put(self.mount, ".codex/sessions/a")
        self.assertFalse(logins.present(self.mount)["codex"])
        put(self.mount, ".codex/auth.json")
        self.assertTrue(logins.present(self.mount)["codex"])


class RefreshTests(Base):
    def test_collect_keeps_only_the_listed_file_even_when_the_folder_is_huge(self):
        put(self.mount, ".codex/auth.json", b"old")
        put(self.home, ".codex/auth.json", b"new")
        for i in range(200):
            put(self.mount, f".codex/sessions/s{i}", b"old")
            put(self.home, f".codex/sessions/s{i}", b"new")
        self.assertEqual(logins.collect(self.mount, self.home), {".codex/auth.json": b"new"})

    def test_write_back_refuses_other_files_of_an_allowlisted_folder(self):
        put(self.mount, ".codex/auth.json", b"old")
        put(self.mount, ".codex/sessions/s1", b"old")
        written, refused = logins.write_back(self.mount, {".codex/auth.json": b"new", ".codex/sessions/s1": b"new"})
        self.assertEqual((written, refused), (1, 1))
        self.assertEqual((self.mount / ".codex" / "auth.json").read_bytes(), b"new")
        self.assertEqual((self.mount / ".codex" / "sessions" / "s1").read_bytes(), b"old")

    def test_a_file_that_does_not_exist_yet_is_still_not_written(self):
        (self.mount / ".codex").mkdir()
        self.assertEqual(logins.write_back(self.mount, {".codex/auth.json": b"new"}), (0, 1))


class ScrubTests(unittest.TestCase):
    def test_a_plain_line_stays_and_the_first_line_only_is_used(self):
        self.assertEqual(container.scrub_head("\n  Not logged in\nsecond line\n"), "Not logged in")

    def test_email_key_shaped_run_and_bearer_are_removed(self):
        text = ("Not signed in, the stored login was not accepted by the service this time, as someone@example.test with "
                f"{FAKE_KEY} and Bearer abc.def now")
        head = container.scrub_head(text)
        self.assertNotIn("@", head)
        self.assertNotIn(FAKE_KEY, head)
        self.assertNotIn("abc.def", head)
        self.assertIn("Not signed in", head)

    def test_a_long_plain_word_run_is_redacted_too_because_the_rule_is_by_shape_only(self):
        # G-0321: the head is an allowlist, so any run of 20 or more token characters becomes `<redacted>`
        head = container.scrub_head("error: installed_binary_is_missing here, please run the installer once more")
        self.assertIn("<redacted>", head)
        self.assertNotIn("installed_binary_is_missing", head)

    def test_after_a_colon_that_follows_token_key_or_secret_is_removed(self):
        for word in ("token", "API key", "Secret"):
            head = container.scrub_head(f"invalid login, the stored {word} was refused by the service: hunter2 and more")
            self.assertNotIn("hunter2", head, word)
            self.assertIn("invalid", head)

    def test_a_line_that_is_mostly_a_secret_shows_nothing(self):
        self.assertIsNone(container.scrub_head(FAKE_KEY * 3))
        self.assertIsNone(container.scrub_head("a@example.test"))
        self.assertIsNone(container.scrub_head(""))
        self.assertIsNone(container.scrub_head(None))

    def test_the_head_is_at_most_120_characters(self):
        self.assertEqual(len(container.scrub_head("word " * 100)), container.STATUS_HEAD_MAX)
        self.assertEqual(container.STATUS_HEAD_MAX, 120)


class FakeBase(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None)

    def fake(self, name, script):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)

    def which(self, name):
        found = self.bin / name
        return str(found) if found.exists() else None

    @staticmethod
    def run_as_self(argv, **kw):  # the runner of a slice: the exit code only
        argv = argv[4:] if argv[:2] == ["runuser", "-u"] else argv
        return subprocess.run(argv, check=False, env=kw.get("env"), stdout=kw.get("stdout"), stderr=kw.get("stderr"),
                              stdin=kw.get("stdin"), timeout=kw.get("timeout")).returncode

    @staticmethod
    def capture(argv, **kw):  # the same without `runuser`, output kept
        argv = argv[4:] if argv[:2] == ["runuser", "-u"] else argv
        r = subprocess.run(argv, check=False, capture_output=True, text=True, env=kw.get("env"), timeout=kw.get("timeout"))
        return r.returncode, r.stdout + r.stderr

    def pick(self, lines, name):
        return next(ln for ln in lines if f"helper {name}" in ln and "variables" not in ln)

    def report(self, capture="default"):
        return container.signin_report(self.p, {}, self.which, self.run_as_self, self.capture if capture == "default" else capture)



class StatusHeadTests(FakeBase):
    def test_a_failed_status_check_prints_the_exit_code_and_a_redacted_head(self):
        self.fake("muse", f"echo 'Not signed in, please run the login command again for this account, id someone@example.test {FAKE_KEY}'; echo second >&2; exit 3")
        line = self.pick(self.report()["lines"], "muse")
        self.assertIn("not signed in", line)
        self.assertIn('exit 3, status_head: "Not signed in', line)
        self.assertNotIn("@", line)
        self.assertNotIn(FAKE_KEY, line)
        self.assertNotIn("second", line)

    def test_a_status_head_that_is_mostly_a_secret_prints_only_the_exit_code(self):
        self.fake("codex", f"echo {FAKE_KEY}{FAKE_KEY}; exit 1")
        line = self.pick(self.report()["lines"], "codex")
        self.assertIn("(exit 1)", line)
        self.assertNotIn("status_head", line)

    def test_a_signed_in_helper_prints_no_head_and_runs_nothing_more(self):
        self.fake("claude", "echo 'logged in'; exit 0")
        line = self.pick(self.report()["lines"], "claude")
        self.assertEqual(line, "project toy: helper claude: signed in.")

    def test_without_a_capture_function_the_line_is_the_old_line(self):
        self.fake("muse", "echo nope; exit 1")
        line = self.pick(self.report(None)["lines"], "muse")
        self.assertNotIn("status_head", line)
        self.assertTrue(line.startswith("project toy: helper muse: not signed in (repair:"))

    def test_a_capture_that_fails_to_run_prints_the_old_line(self):
        self.fake("muse", "exit 1")

        def broken(argv, **kw):
            raise OSError("no")
        line = self.pick(self.report(broken)["lines"], "muse")
        self.assertNotIn("status_head", line)


class FallbackTests(FakeBase):
    TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"

    def claude(self, status_exit, fallback_exit):
        self.fake("claude", f'case "$1" in auth) exit {status_exit};; -p) echo "$@" > "{self.base}/fallback_args"; exit {fallback_exit};; esac; exit 9')

    ADMIN = "a" * 16  # G-0310: the subscription token goes to the admin's project only

    def lines(self, environ):
        self.p.owner = self.ADMIN
        environ = dict(environ, **{container.ADMIN_OWNER_ENV: self.ADMIN})
        return container.signin_report(self.p, environ, self.which, self.run_as_self, None)["lines"]

    def test_the_fallback_runs_only_with_the_token_set_and_counts_exit_0_as_signed_in(self):
        self.claude(1, 0)
        lines = self.lines({self.TOKEN: FAKE_KEY})
        self.assertIn("project toy: helper claude: signed in.", lines)
        self.assertTrue(any("one fallback call was tried and it worked" in ln for ln in lines))
        args = (self.base / "fallback_args").read_text().split()
        self.assertEqual(args, ["-p", "reply", "ok", "--no-session-persistence"])
        self.assertNotIn("--max-turns", container.CLAUDE_FALLBACK, "that flag is not in the claude help text")

    def test_a_failed_fallback_is_not_signed_in(self):
        self.claude(1, 1)
        lines = self.lines({self.TOKEN: FAKE_KEY})
        self.assertTrue(any("and it failed too" in ln for ln in lines))
        self.assertTrue(any("helper claude: not signed in" in ln for ln in lines))

    def test_without_the_token_no_fallback_is_tried(self):
        self.claude(1, 0)
        lines = self.lines({})
        self.assertFalse((self.base / "fallback_args").exists())
        self.assertTrue(any("helper claude: not signed in" in ln for ln in lines))

    def test_the_status_command_line_names_the_variables_and_never_a_value(self):
        self.claude(0, 0)
        text = "\n".join(self.lines({self.TOKEN: FAKE_KEY}))
        self.assertIn("status command was given the variables: " + ", ".join(sorted(
            ["HOME", "LANG", "LOGNAME", "PATH", "USER", self.TOKEN])), text)
        self.assertNotIn(FAKE_KEY, text)
        self.assertNotIn(self.TOKEN + "=", text)
        lines = self.lines({})
        self.assertNotIn(self.TOKEN, "\n".join(ln for ln in lines if "variables" in ln))


class VersionTests(Base):
    def test_amp_style_and_plain_versions_are_read(self):
        self.assertEqual(container._VERSION.search("0.0.1797508834-gd564a8").group(1), "0.0.1797508834")
        self.assertEqual(container._VERSION.search("opencode 2.3.0").group(1), "2.3.0")

    def test_the_version_command_gets_a_writable_home_that_is_gone_afterwards(self):
        script = self.base / "tool"
        script.write_text('#!/bin/sh\nmkdir "$HOME/log" || exit 1\necho "$HOME" > "' + str(self.base / "seen") + '"\necho 2.3.0\n')
        script.chmod(0o755)
        self.assertEqual(container._version_of(str(script)), "2.3.0")
        self.assertNotEqual((self.base / "seen").read_text().strip(), "/nonexistent")
        self.assertFalse(os.path.exists((self.base / "seen").read_text().strip()))


class OpencodeImportTests(FakeBase):
    EXPORT = ".config/opencode/export.json"

    def setUp(self):
        super().setUp()
        self.lines = []
        self.calls = []

    def runner(self, code=0, text=""):
        def capture(argv, **kw):
            self.calls.append((argv, kw))
            return code, text
        return capture

    def import_it(self, capture="default", run=None):
        capture = self.runner() if capture == "default" else capture
        return container.import_opencode(self.p, run or (lambda argv, **kw: self.calls.append((argv, kw)) or 0), capture,
                                         self.lines.append, which=lambda n: "/usr/local/bin/" + n)

    def plant(self):
        return put(self.home, self.EXPORT)

    def test_with_the_export_file_the_import_command_is_built_exactly_and_the_file_is_deleted(self):
        path = self.plant()
        self.assertEqual(self.import_it(), 0)
        argv, kw = self.calls[0]
        self.assertEqual([os.path.basename(argv[0])] + argv[1:], ["runuser", "-u", "umwayi-toy", "--", "/usr/local/bin/opencode", "auth", "import", "--standalone", str(path)])  # CI resolves runuser to /usr/sbin/runuser (G-0330)
        self.assertEqual(sorted(kw["env"]), ["HOME", "LANG", "LOGNAME", "PATH", "USER"])
        self.assertEqual(kw["timeout"], 60)
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        self.assertFalse(path.exists(), "the copy of the export is gone after the import")
        self.assertEqual(self.lines, ["project toy: opencode credentials imported (exit 0)"])

    def test_without_the_export_file_no_command_runs_and_nothing_is_printed(self):
        self.assertIsNone(self.import_it())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.lines, [])

    def test_a_failed_import_prints_one_fixed_line_and_a_scrubbed_head_and_still_deletes_the_file(self):
        path = self.plant()
        text = f"import failed for someone@example.test token={FAKE_KEY}\n{PLANT_TEXT}\nsecond line"
        self.assertEqual(self.import_it(self.runner(2, text)), 2)
        self.assertEqual(self.lines[0], "project toy: opencode credentials imported (exit 2)")
        joined = "\n".join(self.lines)
        for secret in (FAKE_KEY, PLANT_TEXT, "someone@example.test", "second line"):
            self.assertNotIn(secret, joined)
        self.assertFalse(path.exists())

    def test_a_successful_import_prints_no_output_of_the_command(self):
        self.plant()
        self.import_it(self.runner(0, f"imported {FAKE_KEY} {PLANT_TEXT}"))
        self.assertEqual(self.lines, ["project toy: opencode credentials imported (exit 0)"])

    def test_a_command_that_raises_reads_as_exit_minus_1_and_the_file_is_deleted(self):
        path = self.plant()

        def boom(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 60)
        self.assertEqual(self.import_it(boom), -1)
        self.assertEqual(self.lines, ["project toy: opencode credentials imported (exit -1)",
                                      "project toy: opencode import could not run: TimeoutExpired"])  # G-0330: the kind, names only
        self.assertFalse(path.exists())

    def test_without_a_capture_the_runner_gets_the_output_thrown_away(self):
        self.plant()
        self.import_it(None)
        argv, kw = self.calls[0]
        self.assertEqual(kw["stdout"], subprocess.DEVNULL)
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertEqual(self.lines, ["project toy: opencode credentials imported (exit 0)"])


class DocsTests(unittest.TestCase):
    def test_the_deploy_doc_names_the_allowlist_the_reasons_and_the_status_head(self):
        doc = (Path(__file__).resolve().parent.parent / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        for word in ("LOGIN_FILES", "status_head", "too_many", "symlink", "too_big", "kind", "unverified",
                     "auth export", "auth import"):
            self.assertIn(word, doc, word)
        self.assertNotIn(".local/share/opencode/auth.json", doc.replace("never `.local/share/opencode/auth.json`", ""))


if __name__ == "__main__":
    unittest.main()
