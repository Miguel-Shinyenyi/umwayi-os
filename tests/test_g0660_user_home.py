"""G-0660 (e2e30 read1 #24): `useradd: warning: the home directory ... already exists. Not copying any file from skel` at every start.
The project's home is on the Volume and exists before its user does, so useradd must not be asked to create it: the next step
makes it (mode 0700). Fakes only."""
import tempfile
import unittest
from types import SimpleNamespace

from deploy import container


class EnsureUser(unittest.TestCase):
    def test_useradd_does_not_create_the_home_and_the_home_is_made_by_us(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            project = SimpleNamespace(user="umwayi-p", home=tmp + "/home-p")
            ok = container.ensure_user(project, run=lambda argv, **k: calls.append(argv) or 0, exists=lambda user: False)
            self.assertTrue(ok)
            self.assertNotIn("--create-home", calls[0])
            self.assertIn("--no-create-home", calls[0])
            import os
            self.assertTrue(os.path.isdir(project.home))
