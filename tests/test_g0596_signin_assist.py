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


SIGNED_OUT = b"Error: Your sign-in has expired. Run `vibe --setup` to sign in again"  # G-0706g: the real vibe text of a missing sign in


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name

    def write(self, rel, text=""):
        p = Path(self.home, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class Probe(Home):
    def runner(self, code, text=b"ok", calls=None):
        def run(argv, **kw):
            if calls is not None:
                calls.append(argv)
            return SimpleNamespace(returncode=code, stdout=text, stderr=b"")
        return run

    def state(self, cli, code, text=b"ok"):
        return sa.state_of(cli, self.home, {}, self.runner(code, text), which=lambda p: "/bin/" + p)

    def test_signed_in_needs_exit_zero_and_the_word_ok(self):
        self.assertEqual(self.state("vibe", 0, b"ok"), sa.SIGNED)
        self.assertEqual(self.state("vibe", 0, b"Not signed in, run login"), sa.UNKNOWN)  # an exit 0 with no answer proves nothing
        # G-0706g (owner 2026-12-26): a bare non-zero exit is no longer "not signed in"; only a sign in word in the text says it (umwayi/failcause.py)
        self.assertEqual(self.state("vibe", 1, b"ok"), sa.UNKNOWN)
        self.assertEqual(self.state("droid", 2, b""), sa.UNKNOWN)
        self.assertEqual(self.state("droid", 1, b"Authentication failed. Please log in"), sa.NOT_SIGNED)

    def test_a_login_file_is_never_proof(self):
        for rel in (".vibe/.env", ".factory/auth.v2.file", ".factory/auth.v2.key", ".codex/auth.json"):
            self.write(rel, "MISTRAL_API_KEY=" + SECRET)
        self.assertEqual(self.state("vibe", 1, b""), sa.UNKNOWN)  # G-0706g: a bare exit 1 is a failure of unknown cause, not a missing sign in
        self.assertEqual(self.state("droid", 1, b""), sa.UNKNOWN)
        self.assertEqual(sa.state_of("bedrock", self.home, {}, self.runner(0), which=lambda p: "/bin/" + p), sa.UNKNOWN)  # no probe: not known
        self.assertEqual(sa.state_of("claude", self.home, {}, self.runner(0), which=lambda p: "/bin/" + p), sa.UNKNOWN)

    def test_every_probe_is_one_call_with_the_fixed_prompt_and_a_missing_program_is_not_known(self):
        calls = []
        for cli in sa.PROBE:
            sa.state_of(cli, self.home, {}, self.runner(0, calls=calls), which=lambda p: "/bin/" + p)
            self.assertEqual(calls[-1][-1], sa.PROMPT, cli)
        self.assertEqual(sa.state_of("vibe", self.home, {}, self.runner(0), which=lambda p: None), sa.UNKNOWN)

    def test_muse_asks_the_vendor_with_its_usage_command(self):
        calls = []
        self.assertEqual(sa.state_of("muse", self.home, {}, self.runner(0, b"", calls), which=lambda p: "/bin/" + p), sa.SIGNED)
        self.assertEqual(calls[0][1:], ["usage"])

    def test_stale_login_paths_are_deleted_and_a_symlink_is_not_followed(self):
        self.write(".vibe/.env", "x")
        self.write(".vibe/auth.json", "y")
        outside = Path(self.home, "keep.txt")
        outside.write_text("keep", encoding="utf-8")
        os.symlink(str(outside), os.path.join(self.home, ".vibe", "link"))
        self.assertTrue(sa.has_login_files("vibe", self.home))
        self.assertEqual(sa.remove_login("vibe", self.home), 1)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".vibe")))
        self.assertTrue(outside.exists())
        self.assertFalse(sa.has_login_files("vibe", self.home))


class Isolation(Home):
    def test_a_yes_for_one_cli_never_removes_another_clis_login_paths(self):
        for rel in (".vibe/.env", ".factory/auth.v2.file", ".factory/auth.v2.key", ".codex/auth.json", ".config/opencode/export.json", ".aws/credentials"):
            self.write(rel, "x")
        self.assertEqual(sa.remove_login("vibe", self.home), 1)
        for rel in (".factory/auth.v2.file", ".factory/auth.v2.key", ".codex/auth.json", ".config/opencode/export.json", ".aws/credentials"):
            self.assertTrue(os.path.exists(os.path.join(self.home, rel)), rel)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".vibe")))

    def test_the_opencode_probe_names_the_free_model_and_no_probe_names_bedrock(self):
        self.assertIn("opencode/big-pickle", sa.PROBE["opencode"])
        self.assertNotIn("bedrock", " ".join(" ".join(v) for v in sa.PROBE.values()).lower())
        self.assertNotIn("bedrock", sa.PROBE)


class Main(Home):
    def run_main(self, argv, answers, which=lambda p: "/bin/" + p, runner=None, tty=True):
        out, started, it = [], [], iter(answers)

        def call(argv, env=None):
            started.append((argv, env["HOME"]))
            self.write(".vibe/auth.json", "token")  # the CLI writes its own login; this program never sees it typed
            return 0
        code = sa.main(argv + ["--home", self.home], environ={}, out=out.append, ask=lambda q: next(it), tty=tty,
                       runner=runner or (lambda a, **kw: SimpleNamespace(returncode=1, stdout=SIGNED_OUT, stderr=b"")), which=which, call=call)  # G-0706g: the text says the sign in is missing
        return code, out, started

    def signed_after_login(self):
        return lambda a, **kw: SimpleNamespace(returncode=0 if os.path.exists(os.path.join(self.home, ".vibe", "auth.json")) else 1,
                                               stdout=b"ok" if os.path.exists(os.path.join(self.home, ".vibe", "auth.json")) else SIGNED_OUT, stderr=b"")

    def test_it_offers_each_login_starts_it_on_a_yes_and_probes_again(self):
        code, out, started = self.run_main(["--only", "vibe"], ["y"], runner=self.signed_after_login())
        self.assertEqual(code, 0)
        self.assertEqual(started, [(["/bin/vibe", "--setup"], self.home)])
        self.assertIn("Sign-in check: vibe not signed in", out)
        self.assertIn("Sign-in check: vibe signed in", out)
        self.assertTrue(any("Type exit now" in x for x in out))
        self.assertNotIn(SECRET, "\n".join(out))

    def test_stale_files_are_deleted_before_the_login_on_a_yes(self):
        self.write(".vibe/.env", "MISTRAL_API_KEY=" + SECRET)  # a file that does not work
        gone = []

        def call_probe(a, **kw):
            gone.append(os.path.exists(os.path.join(self.home, ".vibe", ".env")))
            return SimpleNamespace(returncode=1, stdout=SIGNED_OUT, stderr=b"")
        code, out, started = self.run_main(["--only", "vibe"], ["y"], runner=call_probe)
        self.assertTrue(any("stale" in x for x in out))
        self.assertTrue(any("deleted" in x for x in out))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".vibe", ".env")))
        self.assertNotIn(SECRET, "\n".join(out))

    def test_a_no_starts_nothing_and_deletes_nothing(self):
        self.write(".vibe/.env", "x")
        code, out, started = self.run_main(["--only", "vibe"], ["n"])
        self.assertEqual((code, started), (1, []))
        self.assertTrue(os.path.exists(os.path.join(self.home, ".vibe", ".env")))

    def test_check_only_starts_no_login_deletes_nothing_and_asks_nothing(self):
        self.write(".vibe/.env", "x")
        code, out, started = self.run_main(["--check", "--only", "vibe"], [])
        self.assertEqual((code, started), (1, []))
        self.assertTrue(os.path.exists(os.path.join(self.home, ".vibe", ".env")))
        self.assertTrue(any("Still not signed in: vibe" in x for x in out))

    def test_the_login_folder_is_closed_to_the_group_after_it_ran(self):
        self.write(".vibe/auth.json", "x")
        os.chmod(os.path.join(self.home, ".vibe", "auth.json"), 0o644)
        self.run_main(["--check", "--only", "vibe"], [])
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.home, ".vibe", "auth.json")).st_mode), 0o600)

    def test_claude_gets_its_own_words_and_no_login(self):
        code, out, started = self.run_main(["--only", "claude"], [])
        self.assertTrue(any("setup-token" in x for x in out))
        self.assertEqual(started, [])


class VerifiedWords(unittest.TestCase):
    """Read from each CLI's own `--help` on the Mac, 2026-12-24."""
    def test_agy_signs_in_without_a_browser(self):
        self.assertEqual(sa.LOGIN["agy"], ("login", "--no-browser"))

    def test_the_other_login_words(self):
        self.assertEqual(sa.LOGIN["codex"], ("login", "--device-auth"))
        self.assertEqual(sa.LOGIN["grok"], ("login", "--device-auth"))
        self.assertEqual(sa.LOGIN["copilot"], ("login", "--device-code"))


class Home_(unittest.TestCase):
    def test_the_login_home_is_home_when_it_is_a_logins_folder_else_the_owner_of_self(self):
        self.assertEqual(sa.login_home({"HOME": f"/logins/{ID}"}), f"/logins/{ID}")
        made = []
        got = sa.login_home({"HOME": "/root"}, load=lambda: SimpleNamespace(owner=ID), makedirs=lambda p, **kw: made.append(p))
        self.assertEqual((got, made), (f"/logins/{ID}", [f"/logins/{ID}"]))
        self.assertIsNone(sa.login_home({"HOME": "/root"}, load=lambda: SimpleNamespace(owner="../x")))
        self.assertIsNone(sa.login_home({"HOME": "/logins/../etc"}, load=lambda: SimpleNamespace(owner=None)))


class Hint(unittest.TestCase):
    def test_the_slice_environment_keeps_vibe_in_a_file_store(self):
        env = container.child_environ(SimpleNamespace(id="toy", user="umwayi-toy", home="/nonexistent-home", owner=None), {})
        self.assertEqual(env["VIBE_TOKEN_STORE"], "file")
        self.assertEqual(env["FACTORY_DISABLE_KEYRING"], "1")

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
