"""G-0313 and G-0314: tests for what the first real Modal build and the enable change left untested.

Everything runs on temporary folders with fake archives, fake download tools and fake commands. No `modal`, no network,
no real sign in. The shell lines of `deploy/imagecmds.py` are run with the real `sh`, with their absolute paths moved
into a temporary folder, so a test proves what the line does and not only what it says."""
import ast
import hashlib
import io
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, imagecmds, projects as pj

REPO = Path(__file__).resolve().parent.parent
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
DOC = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
LIMITS = (REPO / "docs-parts" / "known-limits" / "G-0313-14-tests.md").read_text(encoding="utf-8")
SETUP = REPO / "docs" / "umwayi-modal-setup.sh"
DEPLOY_YML = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
FIXED_LINE = "Ask me first: project toy cannot start: {text}. Nothing was started."


def modal_constant(name):
    for node in ast.parse(MODAL).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def program(text):
    """A one line fake program: a shell script that prints `text` and exits 0."""
    return f"#!/bin/sh\necho {text}\n".encode()


def tar_of(path, members):
    """A .tar.gz at `path` holding `members` ({name: bytes}), each an executable file."""
    with tarfile.open(path, "w:gz") as t:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            t.addfile(info, io.BytesIO(data))


class Sandbox(unittest.TestCase):
    """A temporary folder that stands in for `/opt` and `/usr/local/bin`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()

    def run_line(self, line, **fmt):
        """Run an image line with `/opt/` and `/usr/local/bin` moved into the sandbox. Returns the CompletedProcess."""
        line = line.format(**fmt).replace("/usr/local/bin", str(self.bin)).replace("/opt/", f"{self.root}/opt/")
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.root), "LANG": "C.UTF-8"}
        return subprocess.run(["sh", "-c", line], capture_output=True, text=True, env=env, timeout=60, check=False)


class AntigravityLineTests(Sandbox):
    def archive(self, members):
        path = self.root / "agy.tar.gz"
        tar_of(path, members)
        return str(path)

    def test_the_program_named_antigravity_is_found_and_the_wrapper_runs_it_with_updates_off(self):
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"pkg/antigravity": program("agy-1.6.0")}))
        self.assertEqual(r.returncode, 0, r.stderr)
        wrapper = (self.bin / "agy").read_text()
        self.assertIn("AGY_CLI_DISABLE_AUTO_UPDATE=true exec ", wrapper)
        self.assertTrue(os.access(self.bin / "agy", os.X_OK))
        out = subprocess.run([str(self.bin / "agy"), "--version"], capture_output=True, text=True, check=False)
        self.assertEqual(out.stdout.strip(), "agy-1.6.0")

    def test_the_program_named_agy_is_found_too(self):
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"agy": program("ok")}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_no_matching_file_fails_the_build_and_writes_no_wrapper(self):
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"pkg/other": program("ok")}))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.bin / "agy").exists())

    def test_both_names_in_the_archive_fail_the_build_so_the_choice_never_depends_on_folder_order(self):
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"a/antigravity": program("one"), "b/agy": program("two")}))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.bin / "agy").exists())

    def test_two_files_of_the_same_name_fail_the_build(self):
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"a/antigravity": program("one"), "b/antigravity": program("two")}))
        self.assertNotEqual(r.returncode, 0)

    def test_a_program_that_cannot_print_its_version_fails_the_build(self):
        broken = b"#!/bin/sh\nexit 3\n"
        r = self.run_line(imagecmds.AGY_UNPACK, file=self.archive({"pkg/antigravity": broken}))
        self.assertNotEqual(r.returncode, 0)

    def test_the_download_line_carries_the_unpack_step_and_the_sha512_check(self):
        line = imagecmds.AGY_COMMANDS[0]
        self.assertIn(imagecmds.AGY_UNPACK.format(file="/tmp/" + imagecmds.AGY_FILE), line)
        self.assertIn("sha512sum -c -", line)
        self.assertIn(imagecmds.AGY_SHA512, line)


class OpenCodeAndDroidLineTests(Sandbox):
    def test_opencode_is_unpacked_to_its_own_folder_found_by_name_and_installed(self):
        path = self.root / "oc.tar.gz"
        tar_of(path, {"dist/bin/opencode": program("oc-2.3.0"), "dist/README": b"text"})
        r = self.run_line(imagecmds.OPENCODE_UNPACK, file=str(path))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.access(self.bin / "opencode", os.X_OK))
        self.assertTrue((self.root / "opt" / "opencode" / "dist" / "bin" / "opencode").exists())

    def test_an_opencode_archive_without_the_program_fails_the_build(self):
        path = self.root / "oc.tar.gz"
        tar_of(path, {"dist/README": b"text"})
        r = self.run_line(imagecmds.OPENCODE_UNPACK, file=str(path))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.bin / "opencode").exists())

    def test_an_opencode_that_cannot_start_fails_the_build(self):
        path = self.root / "oc.tar.gz"
        tar_of(path, {"opencode": b"#!/bin/sh\nexit 1\n"})
        self.assertNotEqual(self.run_line(imagecmds.OPENCODE_UNPACK, file=str(path)).returncode, 0)

    def test_droid_is_installed_and_must_start(self):
        good = self.root / "droid"
        good.write_bytes(program("droid-1.36.0"))
        self.assertEqual(self.run_line(imagecmds.DROID_UNPACK, file=str(good)).returncode, 0)
        self.assertTrue(os.access(self.bin / "droid", os.X_OK))
        bad = self.root / "droid2"
        bad.write_bytes(b"#!/bin/sh\nexit 2\n")
        self.assertNotEqual(self.run_line(imagecmds.DROID_UNPACK, file=str(bad)).returncode, 0)


FAKE_CURL = """#!/bin/sh
# the line calls: curl -fsSLo PATH URL
if [ -f "$FAKE_CURL_FAIL" ]; then exit 22; fi
cp "$FAKE_DOWNLOAD" "$2"
"""
FAKE_SUM = """#!/usr/bin/env python3
import hashlib, sys
algo = "sha512" if "sha512" in sys.argv[0] else "sha256"
failed = False
for line in sys.stdin:
    want, _, path = line.rstrip("\\n").partition("  ")
    got = hashlib.new(algo, open(path, "rb").read()).hexdigest()
    if got == want:
        print(path + ": OK")
    else:
        print(path + ": FAILED")
        failed = True
sys.exit(1 if failed else 0)
"""


class ChecksumStopTests(Sandbox):
    """G-0313 point 5: `checked_download` stops on a checksum mismatch, shown by running the line it builds."""

    def setUp(self):
        super().setUp()
        for name, body in (("curl", FAKE_CURL), ("sha256sum", FAKE_SUM), ("sha512sum", FAKE_SUM)):
            tool = self.bin / name
            tool.write_text(body)
            tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
        self.payload = self.root / "payload"
        self.payload.write_bytes(b"the real file\n")
        self.name = f"g0313-{os.getpid()}-{self.id().split('.')[-1]}"
        self.addCleanup(lambda: Path("/tmp", self.name).exists() and Path("/tmp", self.name).unlink())

    def go(self, checksum, then=None, fail_download=False):
        marker = self.root / "then-ran"
        line = imagecmds.checked_download("https://example.test/f", checksum, self.name, then or f"touch {marker}")
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "FAKE_DOWNLOAD": str(self.payload),
               "FAKE_CURL_FAIL": str(self.root / "fail") if fail_download else "/nonexistent"}
        if fail_download:
            (self.root / "fail").write_text("")
        r = subprocess.run(["sh", "-c", line], capture_output=True, text=True, env=env, timeout=60, check=False)
        return r, marker

    def test_a_matching_sha256_runs_the_next_step_and_deletes_the_file(self):
        good = hashlib.sha256(self.payload.read_bytes()).hexdigest()
        r, marker = self.go(good)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(marker.exists())
        self.assertFalse(Path("/tmp", self.name).exists())

    def test_a_wrong_sha256_stops_the_line_before_the_next_step(self):
        r, marker = self.go("0" * 64)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(marker.exists(), "the file was used although its checksum did not match")
        self.assertIn("FAILED", r.stdout)

    def test_a_wrong_sha512_stops_the_line_too(self):
        r, marker = self.go("0" * 128)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(marker.exists())

    def test_a_matching_sha512_runs_the_next_step(self):
        r, marker = self.go(hashlib.sha512(self.payload.read_bytes()).hexdigest())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(marker.exists())

    def test_a_failed_download_stops_the_line(self):
        r, marker = self.go(hashlib.sha256(self.payload.read_bytes()).hexdigest(), fail_download=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(marker.exists())

    def test_the_line_picks_the_tool_by_the_checksum_length(self):
        self.assertIn("sha256sum -c -", imagecmds.checked_download("https://example.test/f", "a" * 64, "f", "true"))
        self.assertIn("sha512sum -c -", imagecmds.checked_download("https://example.test/f", "a" * 128, "f", "true"))


class SetupScriptTests(unittest.TestCase):
    def run_script(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = {"PATH": "/usr/bin:/bin", "HOME": home}
            r = subprocess.run(["bash", str(SETUP), *args], capture_output=True, text=True, env=env, timeout=60, check=False)
            return r, home, sorted(os.listdir(home))

    def test_an_unknown_word_is_refused_before_anything_is_installed(self):
        for word in ("cd", "requests", "--force", "modal==9.9.9"):
            r, home, left = self.run_script(word)
            self.assertEqual(r.returncode, 2, word)
            self.assertIn(f"refused: unknown word '{word}'", r.stderr)
            self.assertEqual(left, [], "the script made something after refusing a word")

    def test_a_refused_word_after_an_allowed_one_is_still_refused(self):
        r, _, left = self.run_script("--dry", "cd")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(left, [])

    def test_dry_prints_the_three_steps_installs_one_pinned_package_and_changes_nothing(self):
        r, home, left = self.run_script("--dry")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(left, [])
        installs = [line for line in r.stdout.splitlines() if "pip install" in line]
        self.assertEqual(len(installs), 1, r.stdout)
        self.assertTrue(installs[0].endswith("pip install modal==1.7.1"), installs[0])
        self.assertIn("-m venv", r.stdout)

    def test_dry_with_fresh_names_the_one_folder_it_would_delete_and_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            venv = Path(home, "umwayi-modal-venv312")
            venv.mkdir()
            (venv / "keep").write_text("x")
            env = {"PATH": "/usr/bin:/bin", "HOME": home}
            r = subprocess.run(["bash", str(SETUP), "--dry", "--fresh"], capture_output=True, text=True, env=env, timeout=60, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((venv / "keep").exists())
            removals = [line for line in r.stdout.splitlines() if "rm -rf" in line]
            self.assertEqual(removals, [f"would run: rm -rf {venv}"])

    def test_the_pin_matches_the_version_the_deploy_workflow_installs(self):
        self.assertIn("modal==1.7.1", DEPLOY_YML)
        self.assertIn('"modal==1.7.1"', SETUP.read_text(encoding="utf-8"))
        self.assertNotIn("—", SETUP.read_text(encoding="utf-8"))


class FakeSlice(unittest.TestCase):
    """`run_slice` with fake commands: what it starts, and what it says, when it must start nothing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.mount, self.home, self.store = base / "logins", base / "home", base / "vol"
        self.mount.mkdir()
        self.home.mkdir()
        self.owner = "0123456789abcdef"
        self.ran, self.out = [], []

    def project(self, owner):
        return types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=owner)

    def fake_run(self, argv, **kw):
        self.ran.append(list(argv))
        return 1 if argv[-2:] in (["auth", "status"], ["login", "status"]) or argv[-1] == "usage" else 0

    def slice(self, owner):
        return container.run_slice(
            self.project(owner), 300, self.store, run=self.fake_run, exists=lambda u: False, environ={},
            out=self.out.append, which=lambda name: "/usr/bin/" + name, version_of=lambda path: "1.0.0",
            now=lambda: 1000, logins=str(self.mount), owner_of=lambda project: (7, 8), chown=lambda *a: None)

    def assert_nothing_started(self, result):
        self.assertEqual((result["exit"], result["why"]), (3, container.NO_SIGN_IN))
        started = [argv for argv in self.ran if "deploy.driver" in argv or argv[0] in ("useradd", "git")]
        self.assertEqual(started, [], "something started although no helper is signed in")
        fixed = FIXED_LINE.format(text=container.HELPER_TEXT[container.NO_SIGN_IN])
        self.assertEqual(self.out.count(fixed), 1, self.out)
        self.assertFalse(os.path.isdir(self.store) and any(Path(self.store).glob("snap-*")), "a snapshot was written")

    def test_a_slice_with_no_login_folder_starts_no_helper_and_reports_one_fixed_line(self):
        self.assertFalse((self.mount / self.owner).exists())
        self.assert_nothing_started(self.slice(self.owner))

    def test_an_empty_owner_folder_starts_nothing_either(self):
        (self.mount / self.owner).mkdir()
        self.assert_nothing_started(self.slice(self.owner))

    def test_a_missing_empty_or_malformed_owner_key_starts_nothing_and_the_line_names_the_key(self):
        other = "fedcba9876543210"
        (self.mount / other / ".codex").mkdir(parents=True)
        (self.mount / other / ".codex" / "auth.json").write_text("not read")
        for bad in (None, "", "0123456789abcde", "0123456789abcdef0", "0123456789abcdef01", "0123456789ABCDEF",
                    "../fedcba9876543210", "fedcba9876543210/", "ghijklmnopqrstuv", 12345678901234567, ["fedcba9876543210"]):
            with self.subTest(owner=bad):
                self.ran.clear()
                self.out.clear()
                self.assert_nothing_started(self.slice(bad))
                text = "\n".join(self.out)
                self.assertIn("the key `owner` of its entry in deploy/projects.json", text)
                self.assertIn("16 lowercase hex characters", text)
                self.assertIn("no sign in file is copied from anyone", text)
                self.assertFalse(any(self.home.rglob("auth.json")), "another user's login was read")


class ScheduleLimitTests(unittest.TestCase):
    """G-0314 point 3: the slice has a container time limit and a day cap, and they are written down."""

    def test_the_container_time_limit_is_the_slice_plus_a_margin_and_shorter_than_the_schedule_gap(self):
        slice_s = modal_constant("SLICE_S")
        self.assertEqual(slice_s, 18000)
        self.assertIn("TIMEOUT_S = SLICE_S + 1800", MODAL)  # an expression, so it is read as text: 19800 seconds
        self.assertIn("timeout=TIMEOUT_S", MODAL)
        self.assertLess(slice_s, 6 * 3600, "two slices of one project would meet")

    def test_the_self_project_has_a_day_cap_and_a_six_hour_schedule_so_at_most_four_slices_a_day(self):
        project = pj.find(pj.load(), "self")
        self.assertEqual(project.daily_cap_uu, 300)
        self.assertEqual(project.schedule, "0 */6 * * *")
        self.assertFalse(project.enabled, "the owner stopped the scheduled runs on 2026-12-23; the owner turns them on again here")

    def test_every_project_in_the_real_file_has_a_positive_day_cap(self):
        for project in pj.load():
            self.assertGreater(project.daily_cap_uu, 0, project.id)

    def test_the_docs_state_both_limits_and_the_limits_part_says_who_can_switch_the_schedule_off(self):
        for text in ("TIMEOUT_S = 19800", "SLICE_S = 18000", "daily_cap_uu = 300", "at most 4 slices"):
            self.assertIn(text, DOC)
        for text in ("live from the next deploy", '"enabled": false', "Modal dashboard", "modal==1.7.1",
                     "pinned by version only"):
            self.assertIn(text, LIMITS)

    def test_the_deploy_summary_prints_the_limit_the_schedule_and_the_daily_cap(self):
        # G-0315 point 2: the step reads SLICE_S from deploy/modal_projects.py (the limit is that plus 1800 s) and each
        # enabled project's schedule and daily_cap_uu from deploy/projects.json, and writes them to the run summary.
        step = DEPLOY_YML[DEPLOY_YML.index("- name: The cost stops"):]
        step = step.split("\n\n")[0]  # the last step of the file: no blank line follows it
        self.assertIn("SLICE_S", step)
        self.assertIn("container time limit of one slice", step)
        self.assertIn("$((slice + 1800))", step)  # the same sum as TIMEOUT_S = SLICE_S + 1800
        for word in ('p["schedule"]', 'p["daily_cap_uu"]', 'p["enabled"]', "deploy/projects.json"):
            self.assertIn(word, step)
        self.assertEqual(step.count("$GITHUB_STEP_SUMMARY"), 2)  # both lines reach the summary
        self.assertNotIn("does not print", DOC)  # the docs no longer say the summary lacks the values
        self.assertNotIn("does not print", LIMITS)
        self.assertIn("The cost stops", DOC)


class InstallStepListTests(unittest.TestCase):
    """G-0313 point 6: every download and install step is listed with its archive layout assumption."""

    def test_the_docs_table_names_every_download_of_the_image(self):
        for name in (imagecmds.NODE_FILE, imagecmds.OPENCODE_FILE, imagecmds.AGY_FILE, "`droid`", imagecmds.MUSE_INSTALLER_URL):
            self.assertIn(name, DOC)
        self.assertIn("Exactly one file named `antigravity` or `agy`", DOC)

    def test_every_checked_download_of_the_image_ends_with_the_program_starting(self):
        for line, program_name in ((imagecmds.OPENCODE_COMMANDS[0], "opencode"), (imagecmds.DROID_COMMANDS[0], "droid"),
                                   (imagecmds.AGY_COMMANDS[0], "agy"), (imagecmds.NODE_COMMANDS[0], "node")):
            self.assertRegex(line, re.escape(f"{program_name} --version"), program_name)

    def test_the_muse_line_is_the_one_that_does_not_fail_on_a_missing_program_and_the_docs_say_so(self):
        self.assertIn("|| true", imagecmds.MUSE_COMMANDS[0])
        self.assertIn("The build does not fail on a missing program", DOC)


if __name__ == "__main__":
    unittest.main()
