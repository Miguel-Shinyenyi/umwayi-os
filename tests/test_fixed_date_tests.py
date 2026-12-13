"""tools/fixed_date_tests.py: a planted tree for each thing it must list and each thing it must leave alone."""

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from tools import fixed_date_tests as fdt

REPO = Path(__file__).resolve().parents[1]

CHILD = """\
import json
import subprocess
import sys


def test_child(path):
    path.write_text(json.dumps({"expires": "2026-12-12"}))
    subprocess.run([sys.executable, "-m", "umwayi", "serve"])
"""

NO_CHILD = """\
import subprocess

RECORD = {"expires": "2026-12-12"}
subprocess.run(["git", "status"])
"""

FROM_TODAY = """\
import datetime
import subprocess
import sys


def test_child(path):
    until = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
    path.write_text(f"until: {until}\\n")
    path.write_text(str({"expires": until, "created": "2026-01-01"}))
    subprocess.run([sys.executable, "-m", "umwayi", "serve"])
"""


class PlantedTree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "tests").mkdir()

    def plant(self, name, text):
        path = self.root / "tests" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")

    def command(self):
        return subprocess.run([sys.executable, "-B", "-m", "tools.fixed_date_tests", "--root", str(self.root)],
                              cwd=REPO, capture_output=True, text=True, timeout=60)


class FindTests(PlantedTree):
    def test_a_child_with_a_fixed_date_in_a_record_is_listed_with_its_line(self):
        self.plant("test_child.py", CHILD)
        self.assertEqual(fdt.find(self.root), [("tests/test_child.py", 7, "expires 2026-12-12")])

    def test_a_fixed_date_with_no_child_of_umwayi_is_not_listed(self):
        self.plant("test_no_child.py", NO_CHILD)
        self.assertEqual(fdt.find(self.root), [])

    def test_a_date_computed_from_today_is_not_listed(self):
        self.plant("test_today.py", FROM_TODAY)
        self.assertEqual(fdt.find(self.root), [])

    def test_a_date_in_a_name_an_fstring_and_an_option_is_listed(self):
        self.plant("test_forms.py", """\
            import subprocess
            import sys

            LAST = "2026-12-12"
            TEXT = f"enforcement: cooperative\\nuntil: {LAST}\\n"
            ARGV = [sys.executable, "-B", "-m", "umwayi", "enforce", "--until", LAST]
            subprocess.Popen(ARGV)
            """)
        self.assertEqual([line for _, line, _ in fdt.find(self.root)], [5, 6])

    def test_a_date_and_a_child_that_come_from_a_helper_are_listed(self):
        self.plant("serve/support.py", """\
            import subprocess
            import sys


            def make_root(expires="2026-12-12"):
                return expires


            class Server:
                def start(self):
                    subprocess.Popen([sys.executable, "-m", "umwayi", "serve"])
            """)
        self.plant("serve/test_wire.py", """\
            from tests.serve import support as S
            from tests.serve.support import Server

            S.make_root()
            Server().start()
            """)
        self.plant("serve/test_in_process.py", """\
            from . import support

            support.make_root()
            """)
        self.assertEqual(fdt.find(self.root),
                         [("tests/serve/test_wire.py", 4, "expires 2026-12-12 from tests/serve/support.py:5")])

    def test_it_reads_every_test_file_of_this_repository(self):
        for rel, line, _ in fdt.find(REPO):
            self.assertTrue((REPO / rel).is_file() and line > 0, f"{rel}:{line}")


class CommandTests(PlantedTree):
    def test_a_finding_is_exit_1_and_names_the_file(self):
        self.plant("test_child.py", CHILD)
        r = self.command()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("tests/test_child.py:7:", r.stdout)

    def test_no_finding_is_exit_0(self):
        self.plant("test_no_child.py", NO_CHILD)
        self.plant("test_today.py", FROM_TODAY)
        r = self.command()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_file_that_does_not_parse_is_exit_2(self):
        self.plant("test_broken.py", "def (:\n")
        r = self.command()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("tests/test_broken.py", r.stderr)


if __name__ == "__main__":
    unittest.main()
