"""G-0723a, audit defect 1: the FINISH flag is set on the Volume by the owner's Modal entrypoint, because a flag made inside the container
is deleted again by the mirror. The Modal package is not needed: the source text of `deploy/modal_projects.py` is read."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "deploy" / "modal_projects.py").read_text(encoding="utf-8")


class FinishFlagOnTheVolume(unittest.TestCase):
    def test_set_flag_takes_a_kind_and_makes_the_file_of_that_kind(self):
        self.assertRegex(SRC, r'def set_flag\(project_id: str, stop: bool, kind: str = "stop"\)')
        self.assertIn('f"{VOLUMES}/{project.id}/{kind.upper()}"', SRC)
        self.assertIn('("stop", "finish")', SRC)

    def test_the_entrypoint_passes_the_kind_on(self):
        self.assertRegex(SRC, r'def flag\(project: str, stop: bool = True, kind: str = "stop"\)')
        self.assertRegex(SRC, r"set_flag\.remote\(pj\.find\(PROJECTS, project\)\.id, stop, kind\)")

    def test_the_usage_line_names_the_finish_kind(self):
        self.assertIn("::flag --project self --kind finish", SRC)

    def test_the_stop_message_keeps_its_old_words(self):
        self.assertRegex(SRC, r"\{kind\} flag \{'set' if stop else 'gone'\}")
        self.assertEqual(len(re.findall(r"def set_flag", SRC)), 1)


if __name__ == "__main__":
    unittest.main()
