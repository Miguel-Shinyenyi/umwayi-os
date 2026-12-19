"""G-0310: the fixes to the Modal deploy (PR 493). No `modal` package, no account and no real sign in exist here: the Modal
file, the workflow and the docs are read as text, and the rest runs on a temporary folder with fake CLI programs."""
import ast
import os
import re
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, imagecmds, logins, snapshot
from tests.test_g0304_logins import MUSE_EXCEPTION_URL, bad_install

REPO = Path(__file__).resolve().parent.parent
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
WORKFLOW = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
ADMIN, OTHER = "0123456789abcdef", "fedcba9876543210"


def project(pid="toy", owner=ADMIN):
    return types.SimpleNamespace(id=pid, user="umwayi-" + pid, home="/nonexistent-home", enabled=True, owner=owner)


class MuseInstallerTests(unittest.TestCase):
    LINE = imagecmds.MUSE_COMMANDS[0]

    def test_the_script_is_checked_against_a_pinned_hash_before_it_runs(self):
        self.assertRegex(imagecmds.MUSE_INSTALLER_SHA256, r"^[0-9a-f]{64}$")
        self.assertIn(f'echo "{imagecmds.MUSE_INSTALLER_SHA256}  /tmp/muse-install.sh" | sha256sum -c -', self.LINE)
        self.assertLess(self.LINE.index("sha256sum -c -"), self.LINE.index("bash /tmp/muse-install.sh"))
        self.assertIsNone(bad_install(self.LINE))

    def test_the_script_runs_as_an_unprivileged_user_and_edits_no_profile(self):
        runs = re.findall(r"runuser -u (\w+) -- env ([^&]*?)bash /tmp/muse-install\.sh", self.LINE)
        self.assertEqual([user for user, _env in runs], [imagecmds.MUSE_USER])
        self.assertNotEqual(imagecmds.MUSE_USER, "root")
        self.assertIn("MUSE_NO_MODIFY_PATH=1", runs[0][1])
        self.assertEqual(self.LINE.count("bash /tmp/muse-install.sh"), 1)
        # every later command that starts the launcher also runs as that user
        for start in re.finditer(r"/opt/muse/bin/muse(?! \"\$@\")", self.LINE):
            before = self.LINE[:start.start()]
            self.assertTrue(before.rstrip().endswith("MUSE_NO_MODIFY_PATH=1") or "MUSE_LAUNCHER_INSTALL=1" in before[-40:]
                            or "runuser" in before[-160:], self.LINE[start.start() - 60:start.end()])

    def test_the_exception_still_names_one_url_and_nothing_else(self):
        self.assertEqual(re.findall(r"https?://[^\s\"']+", self.LINE), [MUSE_EXCEPTION_URL])

    def test_the_rule_refuses_the_old_line_that_ran_as_root_with_no_hash_check(self):
        old = (f"mkdir -p /opt/umwayi-os /opt/muse/bin && curl -fsSLo /tmp/muse-install.sh {MUSE_EXCEPTION_URL} && "
               "sha256sum /tmp/muse-install.sh > /opt/umwayi-os/build-info.txt && MUSE_INSTALL_DIR=/opt/muse/bin HOME=/opt/muse "
               "bash /tmp/muse-install.sh && (HOME=/opt/muse /opt/muse/bin/muse --version >> /opt/umwayi-os/build-info.txt 2>&1 "
               "|| true) && test -x /usr/local/bin/muse")
        self.assertIsNotNone(bad_install(old))

    def test_the_rule_refuses_each_weakening_of_the_new_line(self):
        for name, weaker in {
            "no hash check": self.LINE.replace(f' && echo "{imagecmds.MUSE_INSTALLER_SHA256}  /tmp/muse-install.sh" | sha256sum -c -', ""),
            "hash checked after the run": self.LINE.replace("bash /tmp/muse-install.sh", "bash /tmp/muse-install.sh; echo", 1)
            .replace("runuser -u museinst -- env", "env", 1),
            "runs as root": self.LINE.replace("runuser -u museinst -- env HOME=/opt/muse MUSE_INSTALL_DIR=/opt/muse/bin "
                                              "MUSE_NO_MODIFY_PATH=1 bash", "bash", 1),
            "edits profiles": self.LINE.replace("MUSE_NO_MODIFY_PATH=1 ", ""),
        }.items():
            with self.subTest(change=name):
                self.assertNotEqual(weaker, self.LINE)
                self.assertIsNotNone(bad_install(weaker))


class SaveLoginsOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mount = Path(self.tmp.name)
        self.projects = (project("a", ADMIN), project("b", OTHER), project("none", None))
        for owner in (ADMIN, OTHER):
            (self.mount / owner / ".codex").mkdir(parents=True)
            (self.mount / owner / ".codex" / "auth.json").write_bytes(b"old-" + owner.encode())

    def test_the_owner_comes_from_the_project_never_from_the_caller(self):
        self.assertEqual(logins.owner_for_project(self.projects, "a"), ADMIN)
        self.assertEqual(logins.owner_for_project(self.projects, "b"), OTHER)
        self.assertEqual(str(logins.bound_base(self.mount, self.projects, "b")), str(self.mount / OTHER))

    def test_a_mismatch_between_the_claimed_owner_and_the_projects_owner_is_refused(self):
        self.assertIsNone(logins.bound_base(self.mount, self.projects, "b", claimed_owner=ADMIN))
        self.assertIsNone(logins.bound_base(self.mount, self.projects, "a", claimed_owner=OTHER))
        self.assertEqual(str(logins.bound_base(self.mount, self.projects, "a", claimed_owner=ADMIN)), str(self.mount / ADMIN))

    def test_an_unknown_project_an_ownerless_project_and_a_bad_id_get_no_folder(self):
        for pid in ("missing", "none", "", None, 7, ["a"], {"a": 1}):
            with self.subTest(project=pid):
                self.assertIsNone(logins.owner_for_project(self.projects, pid))
                self.assertIsNone(logins.bound_base(self.mount, self.projects, pid))

    def test_a_bad_owner_in_the_list_is_never_a_folder(self):
        evil = (project("x", "../" + ADMIN), project("y", ADMIN.upper()))
        for pid in ("x", "y"):
            self.assertIsNone(logins.bound_base(self.mount, evil, pid))

    def test_the_modal_function_takes_a_project_id_and_the_slice_passes_its_own(self):
        tree = ast.parse(MODAL)
        save = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "save_logins")
        self.assertEqual([a.arg for a in save.args.args], ["project_id", "payload"])
        self.assertIn("logins.bound_base(LOGINS, PROJECTS, project_id)", MODAL)
        self.assertNotIn("owner_base(LOGINS, owner)", MODAL)
        self.assertIn('.remote(project.id, payload)', MODAL)  # the slice passes its own project id (G-0322 closure)
        self.assertNotIn('.remote(project.owner', MODAL)

    def test_a_write_for_the_wrong_owner_leaves_the_other_folder_untouched(self):
        base = logins.bound_base(self.mount, self.projects, "b")
        written, refused = logins.write_back(base, {".codex/auth.json": b"new"})
        self.assertEqual((written, refused), (1, 0))
        self.assertEqual((self.mount / ADMIN / ".codex" / "auth.json").read_bytes(), b"old-" + ADMIN.encode())
        self.assertEqual((self.mount / OTHER / ".codex" / "auth.json").read_bytes(), b"new")


class AdminTokenTests(unittest.TestCase):
    TOKEN = {"CLAUDE_CODE_OAUTH_TOKEN": "planted-token-value", "GH_TOKEN": "g", container.ADMIN_OWNER_ENV: ADMIN}

    def test_the_admins_project_gets_the_token_variable(self):
        env = container.child_environ(project(owner=ADMIN), self.TOKEN)
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "planted-token-value")
        self.assertEqual(env["GH_TOKEN"], "g")

    def test_another_owners_project_gets_no_token_variable(self):
        env = container.child_environ(project(owner=OTHER), self.TOKEN)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
        self.assertEqual(env["GH_TOKEN"], "g", "the other variables are unchanged")

    def test_no_owner_and_no_admin_name_mean_no_token(self):
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", container.child_environ(project(owner=None), self.TOKEN))
        unnamed = {k: v for k, v in self.TOKEN.items() if k != container.ADMIN_OWNER_ENV}
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", container.child_environ(project(owner=ADMIN), unnamed))
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", container.child_environ(project(owner=ADMIN), {**self.TOKEN, container.ADMIN_OWNER_ENV: ""}))

    def test_the_admin_name_itself_is_not_passed_to_the_child(self):
        self.assertNotIn(container.ADMIN_OWNER_ENV, container.child_environ(project(owner=ADMIN), self.TOKEN))

    def test_the_claude_status_command_gets_the_token_only_for_the_admins_project(self):
        seen = []

        def run(argv, **kw):
            seen.append(kw["env"])
            return 0

        for owner, expect in ((ADMIN, True), (OTHER, False)):
            seen.clear()
            self.assertTrue(container._signed_in("claude", self.TOKEN, project(owner=owner), lambda n: "/bin/" + n, run))
            self.assertEqual("CLAUDE_CODE_OAUTH_TOKEN" in seen[0], expect, owner)

    def test_the_name_of_the_variable_holds_no_real_id(self):
        self.assertEqual(container.ADMIN_OWNER_ENV, "UMWAYI_ADMIN_OWNER")
        self.assertIsNone(re.search(r"[0-9a-f]{16}", Path(container.__file__).read_text(encoding="utf-8")))


class SymlinkRestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home, self.store, self.back, self.outside = base / "home", base / "vol", base / "back", base / "outside"
        (self.home / "root").mkdir(parents=True)
        (self.home / "root" / "note.txt").write_text("kept\n")
        self.outside.mkdir()

    def test_a_symlink_member_is_not_unpacked_and_the_files_beside_it_are(self):
        os.symlink(self.outside, self.home / "root" / "escape")
        os.symlink("note.txt", self.home / "root" / "inner")
        self.assertEqual(snapshot.save(self.home, self.store), 1)
        self.assertEqual(snapshot.restore(self.store, self.back), 1)
        self.assertEqual((self.back / "root" / "note.txt").read_text(), "kept\n")
        for name in ("escape", "inner"):
            self.assertFalse(os.path.lexists(self.back / "root" / name), name)

    def test_a_planted_snapshot_cannot_write_through_a_symlink_it_carries(self):
        import io
        import tarfile
        tar, sums = snapshot._paths(self.store, 1)
        self.store.mkdir()
        with tarfile.open(tar, "w") as t:
            link = tarfile.TarInfo("root/escape")
            link.type, link.linkname = tarfile.SYMTYPE, str(self.outside)
            t.addfile(link)
            data = b"planted"
            member = tarfile.TarInfo("root/escape/pwned.txt")
            member.size = len(data)
            t.addfile(member, io.BytesIO(data))
        sums.write_text(snapshot._sha256(tar) + "\n", encoding="ascii")
        snapshot.restore(self.store, self.back)
        self.assertEqual(list(self.outside.iterdir()), [], "nothing was written outside the home")
        self.assertFalse(os.path.islink(self.back / "root" / "escape"))

    def test_a_hard_link_that_leaves_the_home_still_makes_the_snapshot_invalid(self):
        import tarfile
        member = tarfile.TarInfo("root/h")
        member.type, member.linkname = tarfile.LNKTYPE, "../../etc/passwd"
        self.assertFalse(snapshot._inside(member))


class SignInGateTests(unittest.TestCase):
    def test_a_file_that_is_present_does_not_pass_the_gate_on_its_own_at_the_second_look(self):
        report = {"installed": True, "signed": 0, "lines": []}
        self.assertIsNone(container.sign_in_problem(report, True), "before the copy a present file only allows the restore")
        self.assertEqual(container.sign_in_problem(report), container.NO_SIGN_IN, "after the copy only the status counts")
        self.assertEqual(container.sign_in_problem(dict(report, signed=1)), None)
        self.assertEqual(container.sign_in_problem(dict(report, installed=False)), container.HELPER_MISSING)
        self.assertEqual(container.sign_in_problem(dict(report, installed=False), True), container.HELPER_MISSING)

    def test_both_gates_in_run_slice_use_the_one_rule(self):
        text = Path(container.__file__).read_text(encoding="utf-8")
        self.assertEqual(text.count("sign_in_problem("), 3, "the definition and the two gates")
        self.assertNotIn('again["signed"] < 1', text)
        self.assertNotIn('any(on_volume.values()) else NO_SIGN_IN', text)


class WorkflowNoticeTests(unittest.TestCase):
    def test_with_no_tokens_the_run_summary_holds_one_notice_line_and_the_step_exits_green(self):
        block = WORKFLOW.split("if [ -z \"$MODAL_TOKEN_ID\" ]")[1].split("fi\n")[0]
        self.assertEqual(block.count("NOTICE:"), 1)
        self.assertRegex(block, r'NOTICE: [^"\n]*MODAL_TOKEN_ID and MODAL_TOKEN_SECRET[^"\n]*" >> "\$GITHUB_STEP_SUMMARY"')
        self.assertIn("exit 0", block)
        self.assertNotIn("exit 1", block)
        self.assertLess(block.index("GITHUB_STEP_SUMMARY"), block.index("exit 0"))
        self.assertIn("Nothing was deployed", block, "the log line is kept")

    def test_the_notice_does_not_print_a_token(self):
        for line in WORKFLOW.splitlines():
            if "NOTICE" in line:
                self.assertNotIn("${{", line)
                self.assertNotIn("$MODAL_TOKEN_ID\"", line.replace("MODAL_TOKEN_ID and", ""))


class Point8Tests(unittest.TestCase):
    def test_the_rule_fails_on_an_unpinned_install_line(self):
        for line in ("npm install --global @openai/codex", "npm install --global @openai/codex@latest",
                     "pip install mistral-vibe", "pip install mistral-vibe>=3"):
            self.assertIsNotNone(bad_install(line), line)
        self.assertIsNone(bad_install("npm install --global @openai/codex@0.178.0"))


if __name__ == "__main__":
    unittest.main()
