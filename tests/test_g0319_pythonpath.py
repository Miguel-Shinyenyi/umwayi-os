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


if __name__ == "__main__":
    unittest.main()
