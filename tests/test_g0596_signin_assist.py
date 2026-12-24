"""G-0596: deploy/signin_assist.py checks every CLI, offers each sign in, and never prints what a credential holds. Real code, no network."""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from deploy import container, signin_assist as sa

ID = "0123456789abcdef"
SECRET = "sk-live-THIS-MUST-NEVER-BE-PRINTED-0123456789"


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name

    def write(self, rel, text=""):
        p = Path(self.home, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class States(Home):
    def test_vibe_needs_a_key_line_with_a_value_and_prints_no_value(self):
        self.assertEqual(sa.vibe_state(self.home), sa.NOT_SIGNED)
        self.write(".vibe/logs/x.log", "log")
        self.assertEqual(sa.vibe_state(self.home), sa.NOT_SIGNED)  # a folder with only logs is the e2e26 case
        self.write(".vibe/.env", "MISTRAL_API_KEY=\n")
        self.assertEqual(sa.vibe_state(self.home), sa.NOT_SIGNED)
        self.write(".vibe/.env", f"MISTRAL_API_KEY={SECRET}\n")
        self.assertEqual(sa.vibe_state(self.home), sa.SIGNED)

    def test_a_credential_file_set_must_be_whole(self):
        self.write(".factory/auth.v2.file", "x")
        self.assertEqual(sa.files_state("droid", self.home), sa.NOT_SIGNED)  # the key file beside it is missing
        self.write(".factory/auth.v2.key", "y")
        self.assertEqual(sa.files_state("droid", self.home), sa.SIGNED)

    def test_a_symlink_is_not_a_login(self):
        os.symlink("/etc/hostname", os.path.join(self.home, ".vibe-link"))
        self.write(".vibe/real", "x")
        os.makedirs(os.path.join(self.home, ".aws"))
        os.symlink("/etc/hostname", os.path.join(self.home, ".aws", "credentials"))
        self.assertEqual(sa.files_state("bedrock", self.home), sa.NOT_SIGNED)

    def test_a_status_command_decides_and_a_missing_program_is_not_known(self):
        calls = []

        def runner(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=b"Logged in as someone", stderr=b"")
        self.assertEqual(sa.state_of("codex", self.home, {}, runner, which=lambda p: "/bin/" + p), sa.SIGNED)
        self.assertEqual(calls[0][1:], ["login", "status"])
        self.assertEqual(sa.state_of("codex", self.home, {}, runner, which=lambda p: None), sa.UNKNOWN)
        bad = lambda argv, **kw: SimpleNamespace(returncode=1, stdout=b"", stderr=b"x")  # noqa: E731
        self.assertEqual(sa.state_of("muse", self.home, {}, bad, which=lambda p: "/bin/" + p), sa.NOT_SIGNED)


class VerifiedWords(unittest.TestCase):
    """Read from each CLI's own `--help` on the Mac, 2026-12-24."""
    def test_agy_signs_in_without_a_browser_and_is_checked_by_its_status_flag(self):
        self.assertEqual(sa.LOGIN["agy"], ("login", "--no-browser"))
        self.assertEqual(sa.EXIT_STATUS["agy"], ("login", "--status"))
        calls = []

        def runner(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
        self.assertEqual(sa.state_of("agy", "/nowhere", {}, runner, which=lambda p: "/bin/" + p), sa.NOT_SIGNED)
        self.assertEqual(calls[0][1:], ["login", "--status"])

    def test_the_other_login_words(self):
        self.assertEqual(sa.LOGIN["codex"], ("login", "--device-auth"))
        self.assertEqual(sa.LOGIN["grok"], ("login", "--device-auth"))
        self.assertEqual(sa.LOGIN["copilot"], ("login", "--device-code"))


class Main(Home):
    def run_main(self, argv, answers, which=lambda p: "/bin/" + p, runner=None, tty=True):
        out, started, it = [], [], iter(answers)

        def call(argv, env=None):
            started.append((argv, env["HOME"]))
            self.write(".vibe/.env", f"MISTRAL_API_KEY={SECRET}\n")  # the CLI writes its own key; this program never sees it typed
            return 0
        code = sa.main(argv + ["--home", self.home], environ={}, out=out.append, ask=lambda q: next(it), tty=tty,
                       runner=runner or (lambda a, **kw: SimpleNamespace(returncode=1, stdout=b"", stderr=b"")), which=which, call=call)
        return code, out, started

    def test_it_offers_each_login_starts_it_on_a_yes_and_checks_again(self):
        code, out, started = self.run_main(["--only", "vibe"], ["y"])
        self.assertEqual(code, 0)
        self.assertEqual(started, [(["/bin/vibe", "--setup"], self.home)])
        self.assertIn("Sign-in check: vibe not signed in", out)
        self.assertIn("Sign-in check: vibe signed in", out)
        self.assertTrue(any("Type exit now" in x for x in out))
        self.assertNotIn(SECRET, "\n".join(out))

    def test_a_no_starts_nothing_and_a_q_stops(self):
        code, out, started = self.run_main(["--only", "vibe,grok"], ["n", "q"], runner=lambda a, **kw: SimpleNamespace(returncode=1, stdout=b"", stderr=b""))
        self.assertEqual(started, [])
        self.assertEqual(code, 1)

    def test_check_only_starts_no_login_and_asks_nothing(self):
        code, out, started = self.run_main(["--check", "--only", "vibe"], [])
        self.assertEqual((code, started), (1, []))
        self.assertTrue(any("Still not signed in: vibe" in x for x in out))

    def test_the_login_folder_is_closed_to_the_group_after_it_ran(self):
        self.write(".vibe/.env", f"MISTRAL_API_KEY={SECRET}\n")
        os.chmod(os.path.join(self.home, ".vibe", ".env"), 0o644)
        self.run_main(["--check", "--only", "vibe"], [])
        mode = stat.S_IMODE(os.stat(os.path.join(self.home, ".vibe", ".env")).st_mode)
        self.assertEqual(mode, 0o600)

    def test_claude_gets_its_own_words_and_no_login(self):
        code, out, started = self.run_main(["--only", "claude"], [])
        self.assertTrue(any("setup-token" in x for x in out))
        self.assertEqual(started, [])


class Home_(unittest.TestCase):
    def test_the_login_home_is_home_when_it_is_a_logins_folder_else_the_owner_of_self(self):
        self.assertEqual(sa.login_home({"HOME": f"/logins/{ID}"}), f"/logins/{ID}")
        made = []
        got = sa.login_home({"HOME": "/root"}, load=lambda: SimpleNamespace(owner=ID), makedirs=lambda p, **kw: made.append(p))
        self.assertEqual((got, made), (f"/logins/{ID}", [f"/logins/{ID}"]))
        self.assertIsNone(sa.login_home({"HOME": "/root"}, load=lambda: SimpleNamespace(owner="../x")))
        self.assertIsNone(sa.login_home({"HOME": "/logins/../etc"}, load=lambda: SimpleNamespace(owner=None)))


class Hint(unittest.TestCase):
    def test_the_slice_says_how_to_sign_in(self):
        self.assertIn("python3 -m deploy.signin_assist", container.SIGNIN_FIX_LINE)
        self.assertIn("login_shell", container.SIGNIN_FIX_LINE)
        self.assertIn("vibe, grok", container.SIGNIN_FIX_LINE % "vibe, grok")

    def test_the_module_imports_no_network_library(self):
        text = (Path(sa.__file__)).read_text(encoding="utf-8")
        for word in ("urllib", "requests", "socket", "http.client"):
            self.assertNotIn("import " + word, text)


if __name__ == "__main__":
    unittest.main()
