"""Owner yes 2026-12-18 (guide G-0323 point 1): the tests job installs the pinned Modal client on one Python version, so the
serializer test of the Modal project function runs in CI. A workflow cannot be run here; these tests read its text."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
DEPLOY = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")


class CiModalTests(unittest.TestCase):
    def test_the_step_installs_the_version_the_deploy_pins(self):
        pin = re.search(r'pip install "(modal==[0-9.]+)"', DEPLOY).group(1)
        self.assertIn(f'run: python -m pip install "{pin}"', CI)

    def test_it_runs_on_one_python_version_only_and_before_the_tests(self):
        i = CI.index("- name: Install the Modal client for the serializer test")
        block = CI[i:CI.index("- name: Run the tests of this shard", i)]
        self.assertIn("if: matrix.python-version == needs.plan.outputs.quick_python", block)
        self.assertLess(i, CI.index("- name: Run the tests of this shard"))

    def test_the_step_gets_no_secret(self):
        i = CI.index("- name: Install the Modal client for the serializer test")
        block = CI[i:CI.index("- name: Run the tests of this shard", i)]
        self.assertNotIn("secrets.", block)
        self.assertNotIn("env:", block)


if __name__ == "__main__":
    unittest.main()
