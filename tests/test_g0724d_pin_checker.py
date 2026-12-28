"""G-0724d (Q-1817, PR 595 rebuilt on main): the pin checker of deploy/imagecmds.py names an unpinned npm or pip install and passes the pinned ones."""
from __future__ import annotations

import unittest

from deploy import imagecmds as ic


class UnpinnedInstalls(unittest.TestCase):
    def test_a_bare_or_moving_install_is_named(self):
        self.assertEqual(ic.unpinned_installs("npm install --global left-pad"), ["npm install left-pad"])
        self.assertEqual(ic.unpinned_installs("npm i -g left-pad@latest"), ["npm install left-pad@latest"])
        self.assertEqual(ic.unpinned_installs("a && python3 -m pip install requests>=2"), ["pip install requests>=2"])
        self.assertEqual(ic.unpinned_installs("pip install requests"), ["pip install requests"])
        self.assertTrue(ic.unpinned_installs("/v/bin/pip install -r reqs.txt"))
        self.assertTrue(ic.unpinned_installs("pip install"))

    def test_a_pinned_install_is_clean(self):
        for line in ("npm install --global @xai-official/grok@1.0.116", "npm i left-pad@1.3.0", "pip install requests==2.32.3",
                     "pip install --require-hashes -r reqs.txt", "curl -o x https://h/x && sha256sum -c x.sum", "echo pip installation"):
            self.assertEqual(ic.unpinned_installs(line), [], line)

    def test_every_image_command_of_the_file_is_pinned(self):
        tuples = ic.command_tuples()
        self.assertIn("AIDER_COMMANDS", tuples)
        self.assertIn("NODE_COMMANDS", tuples)
        for name, lines in tuples.items():
            for line in lines:
                self.assertEqual(ic.unpinned_installs(line), [], name)


if __name__ == "__main__":
    unittest.main()
