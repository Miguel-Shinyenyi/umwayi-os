"""The owner, 2026-12-12: all three helpers hold every role. The guide of the next goal the loop plans takes turns over
the project's `guides` (`deploy/driver.py` passes them to the loop in UMWAYI_GUIDES). Before this the guide of the newest
approved goal planned every goal, so one helper planned everything."""

import unittest

from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalstate as gs

OC = """  - name: oc-guide
    platform: opencode
    command: opencode
    workdir: {work}
    provider: ollama
    model: ollama/g
  - name: claude-guide2
    platform: claude-code
    command: claude
    workdir: {work}
"""


class GuideTurnTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        # G-0447: these tests prove the turn over the project's own list; the extra helpers of `roleseats.pool` are tested in test_g0447
        from unittest import mock
        from umwayi import roleseats
        patch = mock.patch.object(roleseats, "pool", lambda root, kind, listed, environ=None: tuple(listed))
        patch.start()
        self.addCleanup(patch.stop)
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + OC.replace("{work}", str(self.work)),
                        encoding="utf-8")
        goal = self.g_approved()
        self.g = gs.read_goal(self.root, goal)
        self.ctx = gl.make_ctx(self.root)

    def turn(self, names):
        return goalloop._guide_turn(self.ctx, self.g, {goalloop.GUIDES_ENV: names})

    def test_the_list_is_one_to_twelve_different_names_or_none(self):
        self.assertEqual(goalloop.guides_named({goalloop.GUIDES_ENV: "a,b"}), ("a", "b"))
        for bad in ("", "a,a", "A", "a b", ",".join("abcdefghijklm"), "a;rm"):
            self.assertEqual(goalloop.guides_named({goalloop.GUIDES_ENV: bad}), ())
        self.assertEqual(goalloop.guides_named({}), ())

    def test_no_list_keeps_the_last_guide_with_its_words(self):
        same = (self.g["guide"], self.g["guide_model"], self.g["guide_effort"])
        self.assertEqual(self.turn(""), same)
        self.assertEqual(self.turn(self.g["guide"]), same)  # a list of the last guide alone
        self.assertEqual(self.turn("no-such-agent"), same)  # an agent that is not in agents.yaml is passed over

    def test_the_name_after_the_last_guide_plans_next(self):
        last = self.g["guide"]
        self.assertEqual(self.turn(f"{last},oc-guide"), ("oc-guide", "", ""))  # OpenCode picks its own model
        # a guide of the same helper takes the model and effort recorded for that helper
        self.assertEqual(self.turn(f"{last},claude-guide2"), ("claude-guide2", self.g["guide_model"], self.g["guide_effort"]))
        self.assertEqual(self.turn(f"oc-guide,{last}")[0], "oc-guide")  # after the last name the first one again
        self.assertEqual(self.turn("oc-guide,claude-guide2")[0], "oc-guide")  # the last guide is not in the list: the first


if __name__ == "__main__":
    unittest.main()
