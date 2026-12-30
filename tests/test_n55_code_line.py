"""n55 N4: the slice says which commit its code was uploaded from. Pure reads of the line, and the wiring in modal_projects.py read as source
(`modal` is not installed under the interpreter of the tests)."""
import pathlib
import subprocess
import unittest
from unittest import mock

from deploy import codecommit, container

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODAL = (ROOT / "deploy" / "modal_projects.py").read_text(encoding="utf-8")


class CodeLine(unittest.TestCase):
    def test_a_clean_checkout(self):
        self.assertEqual(container.code_line("a1b2c3d4e5f6 no"),
                         "Code: commit a1b2c3d4e5f6 of the uploaded tree (local checkout, dirty: no)")

    def test_a_dirty_checkout(self):
        self.assertIn("dirty: yes", container.code_line("a1b2c3d4e5f6 yes"))

    def test_unknown_when_unset_or_malformed(self):
        for env in ("", "main no", "a1b2c3d maybe", "a1b2c3d no; rm -rf", None):
            self.assertEqual(container.code_line(env), "Code: commit unknown", env)

    def test_the_slice_says_it_after_the_switch_line(self):
        text = (ROOT / "deploy" / "container.py").read_text(encoding="utf-8")
        self.assertLess(text.index("switches.first_line(first"), text.index("out(code_line(run_commit))"))
        self.assertLess(text.index("report = signin_report(project, environ"), text.index("out(code_line(run_commit))"))

    def test_the_line_is_printed_by_a_real_slice_after_the_first_lines(self):
        import types
        from unittest import mock
        lines = []

        def stop(*a, **k):
            raise RuntimeError("stop")
        project = types.SimpleNamespace(id="toy", user="u", home="/nowhere", owner=None, enabled=True)
        report = {"lines": ["x"], "deferred": False, "unchecked": [], "installed": True, "signed": 1}
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, mock.patch("deploy.container.signin_report", return_value=report), \
                mock.patch("deploy.container.sign_in_problem", side_effect=stop):
            with self.assertRaises(RuntimeError):
                container.run_slice(project, 60, tmp, environ={}, out=lines.append, run_commit="a1b2c3d4e5f6 yes")
        self.assertIn("Code: commit a1b2c3d4e5f6 of the uploaded tree (local checkout, dirty: yes)", lines)
        self.assertLess(lines.index("x"), lines.index("Code: commit a1b2c3d4e5f6 of the uploaded tree (local checkout, dirty: yes)"))


class Wiring(unittest.TestCase):
    def test_the_commit_is_read_on_the_local_machine_only_and_passed_to_every_project_function(self):
        self.assertIn("RUN_COMMIT = codecommit.local_commit(REPO) if modal.is_local() else \"\"", MODAL)
        self.assertNotIn("subprocess", MODAL)  # the git reads live in deploy/codecommit.py (n58)
        self.assertIn("run_commit: str = RUN_COMMIT", MODAL)
        self.assertIn("run_commit=run_commit", MODAL)
        self.assertIn(".remote(slice_seconds, test_mode, RUN_COMMIT)", MODAL)

    def test_the_helper_reads_the_checkout_it_is_in(self):
        got = codecommit.local_commit(ROOT)
        if got:
            self.assertRegex(got, r"[0-9a-f]{12} (yes|no)")
        self.assertEqual(container.code_line(got).startswith("Code: commit "), True)

    def test_the_helper_never_raises_and_answers_empty_when_git_fails(self):
        with mock.patch("deploy.codecommit.subprocess.run", side_effect=OSError("no git")):
            self.assertEqual(codecommit.local_commit(ROOT), "")
        with mock.patch("deploy.codecommit.subprocess.run", side_effect=subprocess.TimeoutExpired("git", 20)):
            self.assertEqual(codecommit.local_commit(ROOT), "")
        bad = subprocess.CompletedProcess([], 128, stdout="", stderr="fatal")
        with mock.patch("deploy.codecommit.subprocess.run", return_value=bad):
            self.assertEqual(codecommit.local_commit(ROOT), "")

    def test_the_two_reads_have_fixed_lists_and_a_twenty_second_limit(self):
        calls = []

        def fake(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0, stdout="abc123def456\n" if "rev-parse" in argv else " M x.py\n", stderr="")
        with mock.patch("deploy.codecommit.subprocess.run", side_effect=fake):
            self.assertEqual(codecommit.local_commit(ROOT), "abc123def456 yes")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(kw["timeout"] == 20 and "shell" not in kw for _, kw in calls))


if __name__ == "__main__":
    unittest.main()
