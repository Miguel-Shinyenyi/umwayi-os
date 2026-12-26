"""G-0630: gaps found in the audit of PR 563. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalloop, rolerotation


class GuideRepeatOnce(unittest.TestCase):
    """R15: the guide repeat note prints once per slice, not on every pass."""

    def test_second_pass_is_silent(self):
        rolerotation._SAID.clear()
        said = []
        ctx = mock.Mock(say=said.append)
        ctx.root = tempfile.mkdtemp()
        agent = mock.Mock(platform="opencode")
        agent.name = "u-guide"
        with mock.patch("umwayi.agents.load", return_value=[agent]), \
                mock.patch.object(rolerotation, "last_helpers", return_value={"guide": "opencode"}), \
                mock.patch.object(rolerotation, "save"), mock.patch("umwayi.roleseats.mark"), \
                mock.patch("umwayi.roleseats.mark_guide_tried"):
            goalloop._note_guide(ctx, "u-guide")
            first = list(said)
            goalloop._note_guide(ctx, "u-guide")
        # G-0686d (R2-15): the first pass may add the one pool line (why the pool is small); the second pass says nothing at all
        self.assertEqual(first[0], rolerotation.LINE_REPEAT % ("u-guide", "guide"))
        self.assertEqual(said, first)


if __name__ == "__main__":
    unittest.main()
