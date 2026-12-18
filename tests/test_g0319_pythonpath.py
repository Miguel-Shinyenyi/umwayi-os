"""G-0319: a serialized project function needs `deploy` importable while it loads in the container."""
from __future__ import annotations

import pathlib
import re
import unittest

TEXT = (pathlib.Path(__file__).resolve().parents[1] / "deploy" / "modal_projects.py").read_text(encoding="utf-8")


class PythonPathTests(unittest.TestCase):
    def test_the_repo_folder_is_on_the_path_of_the_image(self):
        self.assertRegex(TEXT, r'_base = _base\.env\(\{"PYTHONPATH": TOOL\}\)')

    def test_the_path_is_set_before_the_local_files_are_added(self):
        # Modal requires add_local_dir to be the last layer; an env layer after it fails the image build.
        self.assertLess(TEXT.index('.env({"PYTHONPATH": TOOL})'), TEXT.index("add_local_dir("))

    def test_the_path_is_the_folder_the_repo_is_copied_to(self):
        self.assertRegex(TEXT, r'TOOL = "/opt/umwayi-os"')
        self.assertIn("remote_path=TOOL", TEXT)

    def test_every_project_function_is_still_serialized(self):
        self.assertIn("serialized=True", TEXT)  # the reason the path matters: the pickle names `deploy.modal_projects`

    def test_no_other_layer_follows_add_local_dir(self):
        after = TEXT[TEXT.index("image = _base.add_local_dir("):]
        after = after[: after.index("app = modal.App")]
        self.assertIsNone(re.search(r"\.(run_commands|env|pip_install|apt_install|workdir)\(", after))


class AsDataTests(unittest.TestCase):
    """G-0317 point 1: read the image definition as data (the syntax tree), not as text. `modal` is not installed under the
    interpreter of the tests, so the real image cannot be built here. The proof that a container can import `deploy` is one
    slice on Modal: `modal run deploy/modal_projects.py::once --project self --slice-seconds 600`."""

    def setUp(self):
        import ast
        self.tree = ast.parse(TEXT)
        self.ast = ast

    def constants(self):
        out = {}
        for node in self.tree.body:
            if isinstance(node, self.ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], self.ast.Name) \
                    and isinstance(node.value, self.ast.Constant):
                out[node.targets[0].id] = node.value.value
        return out

    def calls(self, attr):
        return [n for n in self.ast.walk(self.tree) if isinstance(n, self.ast.Call) and isinstance(n.func, self.ast.Attribute)
                and n.func.attr == attr]

    def test_the_env_layer_sets_one_variable_to_the_folder_the_repo_is_copied_to(self):
        env = self.calls("env")
        self.assertEqual(len(env), 1)
        (arg,) = env[0].args
        self.assertEqual([k.value for k in arg.keys], ["PYTHONPATH"])
        self.assertEqual([v.id for v in arg.values], ["TOOL"])  # the value is the one folder, never a list or a join
        copy = self.calls("add_local_dir")
        self.assertEqual(len(copy), 1)
        remote = [k.value.id for k in copy[0].keywords if k.arg == "remote_path"]
        self.assertEqual(remote, ["TOOL"])
        self.assertEqual(self.constants()["TOOL"], "/opt/umwayi-os")

    def test_the_env_layer_comes_before_the_added_files_in_the_tree(self):
        env, copy = self.calls("env")[0], self.calls("add_local_dir")[0]
        self.assertLess(env.lineno, copy.lineno)

    def test_the_inserts_in_the_function_bodies_stay_until_a_real_slice_has_run_and_say_why(self):
        self.assertIn("sys.path.insert(0, TOOL)", TEXT)
        self.assertIn("G-0317 point 3", TEXT)


if __name__ == "__main__":
    unittest.main()
