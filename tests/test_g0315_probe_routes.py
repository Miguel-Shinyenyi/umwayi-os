"""G-0315: the owner key of the self project, the agy login folder and the route probe inside the container (Q-0816, Q-0817).

Nothing here starts a program: the sweep, `runuser`, `useradd` and `chown` are replaced by fakes, and a fake login folder
is built in a temporary directory. The real run is `modal run deploy/modal_projects.py::probe_routes`.
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import container, logins, projects as pj, snapshot  # noqa: E402
from umwayi import routeprobe, routetable  # noqa: E402

OWNER = "b763290f3fab2d3d"
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")


class Done:
    def __init__(self, code=0, out=b"ready\n"):
        self.returncode = code
        self.stdout = out


class OwnerAndPathsTests(unittest.TestCase):
    def test_the_self_project_names_its_owner_as_16_hex(self):
        project = pj.find(pj.load(), "self")
        self.assertEqual(project.owner, OWNER)
        self.assertRegex(project.owner, r"^[0-9a-f]{16}$")
        self.assertTrue(logins.USER_ID.fullmatch(project.owner))

    def test_agy_signs_in_under_the_gemini_folder_and_nothing_else_changed(self):
        self.assertEqual(snapshot.LOGIN_PATHS["agy"], (".gemini",))
        self.assertIn(".gemini", snapshot.LOGIN_EXCLUDES)  # a snapshot leaves it out, like every login path
        self.assertEqual(sorted(snapshot.LOGIN_PATHS), ["agy", "amp", "claude", "codex", "copilot", "cursor", "droid", "grok",
                                                       "kimi", "muse", "opencode", "vibe"])

    def test_every_probed_cli_has_a_login_path_and_a_route(self):
        for cli, route in container.PROBE_ROUTES.items():
            self.assertIn(cli, snapshot.LOGIN_PATHS, cli)
            self.assertIsNotNone(routetable.get(route), route)
            self.assertFalse(routetable.get(route).modal_step, route)


class ProbeRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mount = os.path.join(self.tmp.name, "logins")
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        base = os.path.join(self.mount, OWNER)
        for rel in (".codex/auth.json", ".copilot/state", ".gemini/creds", ".kimi-code/x"):
            path = os.path.join(base, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write("SECRET-LOGIN-TEXT")
        self.lines = []
        self.calls = []

    def run_probe(self, owner=OWNER, working=("codex",), make_user=True):
        pwd_entry = mock.Mock(pw_uid=4242, pw_gid=4242)

        def fake_run(argv, **kw):
            self.calls.append((list(argv), dict(kw)))
            tool = os.path.basename(argv[argv.index("--") + 1]) if "--" in argv else argv[0]
            code = 0 if tool in working else 1
            return Done(code, b"ready\n" if code == 0 else b"not signed in\n")

        with mock.patch("pwd.getpwnam", return_value=pwd_entry), mock.patch("os.chown"), \
                mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            return container.probe_routes(owner, self.mount, self.work, run=fake_run, ensure=lambda run: make_user,
                                          out=self.lines.append)

    def test_a_signed_in_route_is_swept_as_the_probe_user_and_reported_by_name_only(self):
        result = self.run_probe()
        self.assertEqual(result["codex"]["ok"], True)
        self.assertEqual(result["codex"]["model"], "default")  # the route has one candidate: the CLI's own default model
        self.assertEqual(result["copilot"]["ok"], False)
        self.assertEqual(result["agy"]["ok"], False)
        text = "\n".join(self.lines)
        self.assertIn("probe_routes: codex: ok", text)
        self.assertIn("probe_routes: copilot: failed", text)
        self.assertNotIn("SECRET-LOGIN-TEXT", text)
        self.assertNotIn("auth.json", text)
        for argv, _kw in self.calls:
            self.assertEqual([os.path.basename(argv[0]), *argv[1:4]], ["runuser", "-u", container.PROBE_USER, "--"])

    def test_a_cli_without_a_login_is_skipped_and_never_run(self):
        self.run_probe()
        tools = {os.path.basename(argv[4]) for argv, _ in self.calls}
        self.assertNotIn("vibe", tools)
        self.assertNotIn("amp", tools)
        self.assertNotIn("droid", tools)
        self.assertIn("probe_routes: vibe: no login in the owner's folder, skipped", self.lines)

    def test_the_copies_and_the_scratch_folder_are_gone_when_it_returns(self):
        self.run_probe()
        self.assertEqual(os.listdir(self.work), [])

    def test_home_and_tmpdir_are_put_back_even_when_the_sweep_fails(self):
        before = (os.environ.get("HOME"), os.environ.get("TMPDIR"))
        with mock.patch.object(routeprobe, "sweep", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.run_probe()
        self.assertEqual((os.environ.get("HOME"), os.environ.get("TMPDIR")), before)
        self.assertEqual(os.listdir(self.work), [])

    def test_a_missing_or_malformed_owner_reads_nothing_and_says_which_key(self):
        for bad in (None, "", "ID", "../etc", OWNER + "00", OWNER.upper()):
            self.lines.clear()
            self.assertEqual(container.probe_routes(bad, self.mount, self.work, run=mock.Mock(), out=self.lines.append),
                             {"error": "no_owner"})
            self.assertEqual(len(self.lines), 1)
            self.assertIn("owner key", self.lines[0])

    def test_no_probe_user_means_nothing_is_run(self):
        self.assertEqual(self.run_probe(make_user=False), {"error": "no_user"})
        self.assertEqual(self.calls, [])

    def test_a_login_folder_with_a_symlink_is_refused_and_not_probed(self):
        os.symlink("/etc/hostname", os.path.join(self.mount, OWNER, ".copilot", "link"))
        result = self.run_probe()
        self.assertNotIn("copilot", result)


class ModalSourceTests(unittest.TestCase):
    def function(self, name):
        return next(n for n in ast.walk(ast.parse(MODAL)) if isinstance(n, ast.FunctionDef) and n.name == name)

    def test_the_function_mounts_the_login_volume_read_only_and_takes_only_the_signin_secret(self):
        # G-0328: the platform probe needs the Claude Code token, so this function has the one Secret `umwayi-cli-signin`
        # (taken from the list of tests/test_modal_projects.py's single `Secret.from_name`), and no other.
        deco = ast.unparse(self.function("probe_routes_container").decorator_list[0])
        self.assertIn("with_mount_options(read_only=True)", deco)
        self.assertIn("secrets=signin_secret", deco)
        self.assertIn('signin_secret = [secrets[SECRET_NAMES.index("umwayi-cli-signin")]]', MODAL)

    def test_the_entrypoint_takes_the_owner_from_the_project(self):
        body = ast.unparse(self.function("probe_routes"))
        self.assertIn("pj.find(PROJECTS, project).owner", body)

    def test_this_file_starts_no_process(self):
        self.assertNotIn("subprocess", MODAL)  # tests/test_modal_projects.py lists the ten files that may


class DocsTests(unittest.TestCase):
    def test_the_docs_name_the_command(self):
        text = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("modal run deploy/modal_projects.py::probe_routes", text)


if __name__ == "__main__":
    unittest.main()
