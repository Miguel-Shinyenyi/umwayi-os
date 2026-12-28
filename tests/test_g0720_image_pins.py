"""G-M0171: no image command installs an npm or pip package without an exact version or a hash."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deploy import imagecmds  # noqa: E402


class BareInstallChecker(unittest.TestCase):
    def test_bare_npm_is_reported(self):
        self.assertTrue(imagecmds.bare_installs("npm install --global left-pad"))
        self.assertTrue(imagecmds.bare_installs("npm install -g left-pad@latest"))

    def test_bare_pip_is_reported(self):
        self.assertTrue(imagecmds.bare_installs("pip install requests"))
        self.assertTrue(imagecmds.bare_installs("a && python3 -m pip install requests>=2"))
        self.assertTrue(imagecmds.bare_installs("/v/bin/pip install -r reqs.txt"))

    def test_pinned_lines_are_clean(self):
        self.assertEqual(imagecmds.bare_installs("npm install --global @xai-official/grok@1.0.116"), [])
        self.assertEqual(imagecmds.bare_installs("npm i left-pad@1.3.0"), [])
        self.assertEqual(imagecmds.bare_installs("pip install --require-hashes -r reqs.txt"), [])
        self.assertEqual(imagecmds.bare_installs("pip install requests==2.32.3"), [])

    def test_every_image_command_is_pinned(self):
        tuples = imagecmds.all_image_commands()
        self.assertIn("AIDER_COMMANDS", tuples)
        self.assertIn("NODE_COMMANDS", tuples)
        for name, lines in tuples.items():
            for line in lines:
                self.assertEqual(imagecmds.bare_installs(line), [], name)


if __name__ == "__main__":
    unittest.main()
