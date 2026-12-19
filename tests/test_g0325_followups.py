"""G-0325: the login limits the owner raised, the merge step run as code, the guide's points on PR 501 and PR 502.

Everything runs on temporary folders with fake files and fake commands. `modal` is used by one test only, and that test is
skipped when it is not installed."""
import ast
import inspect
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from deploy import container, logins, panelstep, projects as pj, shadow
from tests.test_g0323_login_copy import FAKE_KEY, Base, FakeBase, put

ROOT = pathlib.Path(__file__).resolve().parents[1]
RANDOM_RUN = "Qx7" + "Lm2P" * 9 + "z"  # 40 characters of letters and digits, built here so no key shaped literal sits in the file
JWT_SHAPED = ".".join(["eyJ" + "hbGciOiJIUzI1NiIs", "eyJ" + "zdWIiOiIxMjM0NTY3", "SflKxwRJ" + "SMeKKF2QT4fw"])  # three base64url parts of 20 characters


class LimitTests(Base):
    def test_the_limits_are_the_owner_numbers(self):
        self.assertEqual(logins.MAX_FILE, 8 << 20)
        self.assertEqual(logins.MAX_FILES, 256)

    def test_a_cli_not_on_the_allowlist_may_have_70_files_and_a_2_mib_file(self):
        for i in range(70):
            put(self.mount, f".kimi-code/f{i}", b"x")
        put(self.mount, ".kimi-code/big", b"x" * (2 << 20))
        report = self.install()
        self.assertEqual(report["present"], ["kimi"])
        self.assertEqual(report["refused"], [])

    def test_257_files_or_one_file_over_8_mib_is_still_refused_with_its_reason(self):
        for i in range(logins.MAX_FILES + 1):
            put(self.mount, f".kimi-code/f{i}", b"x")
        put(self.mount, ".vibe/big", b"x" * (logins.MAX_FILE + 1))
        report = self.install()
        self.assertEqual(report["reasons"], {"kimi": "too_many", "vibe": "too_big"})

    def test_a_folder_whose_files_add_up_to_more_than_the_total_cap_is_refused_too_big(self):
        self.assertEqual(logins.MAX_TOTAL, 64 << 20)
        old = logins.MAX_TOTAL
        logins.MAX_TOTAL = 3 * 1024
        self.addCleanup(setattr, logins, "MAX_TOTAL", old)
        for i in range(4):
            put(self.mount, f".kimi-code/f{i}", b"x" * 1000)
        self.assertEqual(self.install()["reasons"], {"kimi": "too_big"})

    def test_a_symlink_is_still_refused(self):
        put(self.mount, ".kimi-code/real", b"x")
        os.symlink(self.mount / ".kimi-code/real", self.mount / ".kimi-code/link")
        self.assertEqual(self.install()["reasons"], {"kimi": "symlink"})

    def test_the_docs_state_the_new_numbers_and_not_the_old_ones(self):
        text = (ROOT / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("8 MiB", text)
        self.assertIn("256 files", text)
        self.assertNotIn("a file over 1 MiB or more than 64 files is refused", text)  # the rule; the history sentence stays
        self.assertNotIn("at most 1 MiB and 64 files per folder", text)


class MissingFileTests(Base):
    def test_droid_with_only_one_of_its_two_files_says_missing_file_and_copies_nothing(self):
        put(self.mount, ".factory/auth.v2.file", b"f")
        put(self.mount, ".factory/sessions/chat", b"private")
        report = self.install()
        self.assertEqual(report["reasons"], {"droid": "missing_file"})
        self.assertIn("droid", report["refused"])
        self.assertEqual(self.files_in_home(), [])
        self.assertIn("missing_file", logins.REASONS)
        self.assertIn("droid refused (missing_file)", logins.line("toy", report))

    def test_droid_with_none_of_its_files_is_absent_and_with_both_it_is_present(self):
        self.assertNotIn("droid", self.install()["reasons"])
        put(self.mount, ".factory/auth.v2.file", b"f")
        put(self.mount, ".factory/auth.v2.key", b"k")
        report = self.install()
        self.assertIn("droid", report["present"])
        self.assertEqual(report["reasons"], {})

    def test_a_one_file_cli_with_no_file_is_not_a_missing_file(self):
        put(self.mount, ".codex/other", b"x")
        report = self.install()
        self.assertNotIn("codex", report["reasons"])


class ScrubAllowlistTests(unittest.TestCase):
    def test_a_random_run_of_40_characters_inside_a_sentence_becomes_the_placeholder(self):
        head = container.scrub_head(f"Login failed for the id {RANDOM_RUN} on this machine today, sorry")
        self.assertEqual(head, "Login failed for the id <redacted> on this machine today, sorry")
        self.assertNotIn(RANDOM_RUN, head)

    def test_a_jwt_shaped_string_becomes_one_placeholder(self):
        head = container.scrub_head(f"Login failed for the stored session {JWT_SHAPED} on this machine today, sorry about that, please run it again")
        self.assertEqual(head, "Login failed for the stored session <redacted> on this machine today, sorry about that, please run it again")
        self.assertNotIn("eyJ", head)

    def test_a_run_of_exactly_20_is_redacted_and_19_stays(self):
        self.assertIn("<redacted>", container.scrub_head("the value was " + "a" * 20 + " in the file named here"))
        self.assertIn("a" * 19, container.scrub_head("the value was " + "a" * 19 + " in the file named here"))

    def test_a_plain_long_word_is_redacted_too_because_the_rule_is_by_shape_only(self):
        head = container.scrub_head("error: installed_binary_is_missing here, please run the installer first")
        self.assertIn("<redacted>", head)
        self.assertNotIn("installed_binary_is_missing", head)

    def test_only_letters_digits_spaces_and_a_fixed_punctuation_set_survive(self):
        head = container.scrub_head("Not signed in é中\x1b[31m {braces} | pipe ~ tilde ` tick $ dollar # hash, retry later please now")
        for bad in ("é", "中", "\x1b", "{", "}", "|", "~", "`", "$", "#"):
            self.assertNotIn(bad, head)
        self.assertIn("Not signed in", head)
        self.assertIn("retry later please now", head)

    def test_a_line_that_is_mostly_removed_shows_nothing(self):
        self.assertIsNone(container.scrub_head(RANDOM_RUN))
        self.assertIsNone(container.scrub_head(JWT_SHAPED))
        self.assertIsNone(container.scrub_head("{}|~`$#{}|~`$#{}|~`$# ok"))

    def test_an_email_address_is_still_masked(self):
        head = container.scrub_head("Not signed in as someone@example.test, run the login again for this account")
        self.assertNotIn("@", head)
        self.assertNotIn("someone", head)


class FallbackOnceTests(FakeBase):
    TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"

    def claude(self, status_exit, fallback_exit):
        log = self.base / "calls"
        self.fake("claude", f'case "$1" in auth) exit {status_exit};; -p) echo x >> "{log}"; exit {fallback_exit};; esac; exit 9')
        return log

    def report_with(self, state, environ):
        self.p.owner = "a" * 16  # G-0310: the subscription token goes to the admin's project only
        environ = dict(environ, **{container.ADMIN_OWNER_ENV: "a" * 16})
        return container.signin_report(self.p, environ, self.which, self.run_as_self, None, fallback=state)

    def test_the_fallback_runs_once_per_slice_and_the_second_report_gets_the_same_answer(self):
        log = self.claude(1, 0)
        state = {}
        first = self.report_with(state, {self.TOKEN: FAKE_KEY})
        second = self.report_with(state, {self.TOKEN: FAKE_KEY})
        self.assertEqual(len(log.read_text().split()), 1)
        self.assertEqual(first["signed"], 1)
        self.assertEqual(second["signed"], 1)

    def test_a_failed_fallback_is_also_asked_once_and_stays_failed(self):
        log = self.claude(1, 3)
        state = {}
        self.assertEqual(self.report_with(state, {self.TOKEN: FAKE_KEY})["signed"], 0)
        self.assertEqual(self.report_with(state, {self.TOKEN: FAKE_KEY})["signed"], 0)
        self.assertEqual(len(log.read_text().split()), 1)

    def test_one_fixed_line_with_the_exit_code_is_printed_when_it_runs_and_not_when_it_does_not(self):
        self.claude(1, 3)
        state = {}
        first = self.report_with(state, {self.TOKEN: FAKE_KEY})["lines"]
        second = self.report_with(state, {self.TOKEN: FAKE_KEY})["lines"]
        self.assertEqual([ln for ln in first if "fallback call ran" in ln], ["project toy: claude fallback call ran (exit 3)"])
        self.assertEqual([ln for ln in second if "fallback call ran" in ln], [])

    def test_with_the_status_command_working_no_fallback_runs_and_no_line_is_printed(self):
        log = self.claude(0, 0)
        lines = self.report_with({}, {self.TOKEN: FAKE_KEY})["lines"]
        self.assertFalse(log.exists())
        self.assertFalse(any("fallback call ran" in ln for ln in lines))

    def test_the_timeout_is_kept(self):
        self.assertEqual(container.FALLBACK_S, 90)

    def test_run_slice_hands_one_state_to_both_of_its_reports(self):
        source = inspect.getsource(container.run_slice)
        self.assertEqual(source.count("fallback=fallback"), 2)
        self.assertIn("fallback = {}", source)


class PlanNamesTests(unittest.TestCase):
    def test_the_inner_name_of_plan_is_not_the_outer_one(self):
        source = inspect.getsource(logins._plan)
        tree = ast.parse(source)
        for comp in (n for n in ast.walk(tree) if isinstance(n, ast.ListComp)):
            targets = [g.target.id for g in comp.generators if isinstance(g.target, ast.Name)]
            self.assertEqual(len(targets), len(set(targets)), targets)


class PanelStepRunnerTests(unittest.TestCase):
    def test_the_merge_step_runs_its_helper_as_code(self):
        default = inspect.signature(panelstep.merge).parameters["run"].default
        self.assertIs(default, shadow._code_run)
        self.assertIsNot(default, shadow._agent_run)


def _projects():
    return json.loads((ROOT / "deploy" / "projects.json").read_text(encoding="utf-8"))["projects"]


class VolumeLookupTests(unittest.TestCase):
    """G-0320 point 1: the function finds its Volume by name in the container. Every project must name the same Volume the
    module level lookup `volumes[project.id]` (built from `p.volume`) names."""

    def test_every_project_has_one_valid_unique_volume_name(self):
        names = [p["volume"] for p in _projects()]
        self.assertTrue(names)
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertRegex(name, pj._VOLUME)

    def test_the_loaded_project_object_carries_the_same_name_as_the_file(self):
        loaded = {p.id: p.volume for p in pj.load(str(ROOT / "deploy" / "projects.json"))}
        self.assertEqual(loaded, {p["id"]: p["volume"] for p in _projects()})

    def test_both_lookups_in_the_module_read_the_one_attribute(self):
        text = (ROOT / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        self.assertIn("{p.id: modal.Volume.from_name(p.volume", text)
        self.assertIn("modal.Volume.from_name(project.volume)", text)


class RealSerializerTests(unittest.TestCase):
    """G-0320 point 2: pickle the project function with Modal's own serializer and load it in a clean interpreter that has
    only the repo folder on its path. Skipped when `modal` is not installed (the tests workflow does not install it)."""

    def setUp(self):
        try:
            import modal  # noqa: F401
        except ImportError:
            self.skipTest("modal is not installed here: the real serializer check needs it")

    def test_the_pickle_loads_with_only_the_repo_on_the_path_and_names_no_module_of_the_file(self):
        build = (
            "import importlib.util, sys, os\n"
            "os.environ['MODAL_CONFIG_PATH'] = os.devnull\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            f"spec = importlib.util.spec_from_file_location('modal_projects', {str(ROOT / 'deploy' / 'modal_projects.py')!r})\n"
            "m = importlib.util.module_from_spec(spec); sys.modules['modal_projects'] = m; spec.loader.exec_module(m)\n"
            "from modal import _serialization as s\n"
            "fn = m.FUNCTIONS[next(iter(m.FUNCTIONS))]\n"
            "raw = getattr(fn, '_raw_f_', None)\n"
            "if raw is None:\n    sys.exit(77)\n"
            "sys.stdout.buffer.write(s.serialize(raw))\n")
        made = subprocess.run([sys.executable, "-c", build], capture_output=True, cwd=tempfile.gettempdir(), timeout=120)
        if made.returncode == 77:
            self.skipTest("this version of modal does not keep the raw function where the test looks")
        self.assertEqual(made.returncode, 0, made.stderr.decode("utf-8", "replace")[-300:])
        with tempfile.TemporaryDirectory() as tmp:
            blob = pathlib.Path(tmp) / "f.pickle"
            blob.write_bytes(made.stdout)
            load = f"import pickle\nf = pickle.loads(open({str(blob)!r}, 'rb').read())\nprint(f.__name__)\n"
            # `-I` ignores PYTHONPATH, so the repo folder is put on the path inside the interpreter, as the image does.
            with_repo = f"import sys\nsys.path.insert(0, {str(ROOT)!r})\n" + load
            ok = subprocess.run([sys.executable, "-I", "-c", with_repo], capture_output=True, cwd=tmp, timeout=60,
                                env={"PATH": os.environ.get("PATH", "")})
            self.assertEqual(ok.returncode, 0, ok.stderr.decode("utf-8", "replace")[-300:])
            bare = subprocess.run([sys.executable, "-I", "-c", load], capture_output=True, cwd=tmp, timeout=60,
                                  env={"PATH": os.environ.get("PATH", "")})
            err = bare.stderr.decode("utf-8", "replace")
            self.assertNotIn("modal_projects", err)


if __name__ == "__main__":
    unittest.main()
