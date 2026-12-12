"""A Muse Code agent as a goal builder (the owner, 2026-12-12: Muse Code builds too).

`agent run` of a writing Muse agent is tested in tests/agents/test_muse_platform.py. Here is the goal side: what the
owner's commands accept. A Muse builder takes no effort from umwayi and picks its own model, so the fixed word `muse` is
recorded. It must be a writing agent (`writes: true`): one that is started read only can build nothing. The commands of
umwayi never need Muse Code to be installed here: the gate is the test's own.
"""

from tests.goal import cmdsupport as cs
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

MUSE_AGENTS = """  - name: m-build
    platform: muse
    command: muse
    workdir: {work}
    timeout_minutes: 90
    writes: true
  - name: m-read
    platform: muse
    command: muse
    workdir: {work}
"""


class MuseBuilderTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + MUSE_AGENTS.replace("{work}", str(self.work)),
                        encoding="utf-8")

    def test_a_writing_muse_builder_is_approved_with_no_model_and_no_effort(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, builder="m-build", model=None, effort=None), 0, self.err)
        p = gp.packet_from_dict(gs.read_task(self.root, goal, "T-01")["packet"])
        self.assertEqual((p.model, p.effort), ("muse", ""))
        self.assertEqual(gs.read_goal(self.root, goal)["builder"], "m-build")

    def test_the_word_muse_may_be_given_and_another_model_or_any_effort_is_refused(self):
        goal = self.g_start()
        for kw in (dict(model="opus", effort=None), dict(model=None, effort="high"), dict(model="muse", effort="low")):
            with self.subTest(**kw):
                self.err.clear()
                self.assertEqual(self.g_approve(goal, builder="m-build", **kw), 2, self.err)
                self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        self.assertEqual(self.g_approve(goal, builder="m-build", model="muse", effort=None), 0, self.err)

    def test_a_muse_agent_that_is_started_read_only_cannot_be_the_builder(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, builder="m-read", model=None, effort=None), 2, self.err)
        self.assertIn("is a Muse agent that is started read only, so it cannot build", "\n".join(self.err))
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])

    def test_the_supervisor_gives_a_muse_run_no_model_and_no_effort_argument(self):
        argv = gr.child_argv("m-build", 30, "/w", gr.options_for("muse", "muse", ""))
        self.assertNotIn("--model", argv)
        self.assertNotIn("--effort", argv)
