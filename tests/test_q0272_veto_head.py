"""Q-0272: a pull request head that moves inside the veto window is never merged on the vote of the old head.

The queue driver (`Driver.merge_judged`) and the panel's merge step (`panelstep.merge` and `panelstep.finish`) are the
real ones. Only GitHub, the judges, the clock and the state of the root are stand-ins. "Deployed" is the commit that
the main of the stand-in GitHub holds: what the driver would take at its next slice start."""
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, notify, panelstep, projects as pj, rootstate, shadow
from tests.test_panel import NAMES, fake_platforms, line
from umwayi import goalstate as gs
from umwayi import panel

OLD = "0" * 40    # what is deployed before anything merges
HEAD = "a" * 40   # the head the judges read
MOVED = "b" * 40  # the head pushed afterwards
NUMBER = 7
WINDOW_S = panel.VETO_MINUTES * 60
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
RULES = """rules:
  - id: merge-yes
    title: the panel may merge
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_merge
      class: docs
"""


class VetoHeadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        (self.home / "root").mkdir(parents=True)
        (self.home / "root" / "rules.yaml").write_text(RULES, encoding="utf-8")
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(NUMBER, "docs", "merge", True)) + "\n",
                                                    encoding="utf-8")
        self.head, self.deployed, self.clock = HEAD, OLD, 1000.0
        self.asked, self.merge_calls, self.said = [], [], []
        self.during_finish, self.before_merge = None, None
        state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review"}, (), {("G-0001", "T-01"): NUMBER})
        for patch in (mock.patch.object(rootstate, "read", return_value=state),
                      mock.patch.object(gs, "builder_of", return_value="claude-code"),
                      mock.patch.object(shadow, "platforms_of", fake_platforms),
                      mock.patch.object(shadow, "ci_running", return_value=False),
                      mock.patch.object(panelstep, "_gh_head", lambda root, number: self.head)):
            patch.start()
            self.addCleanup(patch.stop)
        project = dataclasses.replace(PROJECT, panel=tuple(NAMES), panel_merges=True, panel_after=0)
        self.driver = driver.Driver(project, self.home, 400, out=self.said.append, post=lambda url, data, headers: 200,
                                    environ={notify.TOPIC_ENV: "t" * 24})
        self.driver.now = lambda: self.clock

    # ---- the stand-ins

    def facts(self, root, number):
        return {"paths": ["docs/a.md"], "merged": False, "mergeable": True, "ci_green": True, "head": self.head,
                "diff": f"+ the change at {self.head}\n"}

    def judge(self, root, agent, prompt):
        self.asked.append(agent)
        return line(prompt.rsplit("Nonce: ", 1)[1].strip(), "accept", ["ok"], "x")

    def do_merge(self, root, number, head):
        """As `gh pr merge --match-head-commit`: main takes the change only when the named head is still the head."""
        if self.before_merge:
            self.before_merge()
        self.merge_calls.append(head)
        if head != self.head:
            return False
        self.deployed = head
        return True

    def merge(self, root, number, builder, names, goal, task, **kw):
        return panelstep.merge(root, number, builder, names, goal, task, run=self.judge, gh=self.facts,
                               head_of=lambda r, n: self.head, do_merge=self.do_merge, **kw)

    def finish(self, root, number, head, **kw):
        def facts(r, n):
            if self.during_finish:
                self.during_finish()
            return self.facts(r, n)

        return panelstep.finish(root, number, head, gh=facts, head_of=lambda r, n: self.head, do_merge=self.do_merge, **kw)

    def look(self):
        """One pass of the queue driver's merge step."""
        return self.driver.merge_judged(merge=self.merge, finish=self.finish)

    def move(self):
        self.head = MOVED

    def waiting(self):
        return json.loads((self.home / driver.MERGE_WAITS).read_text(encoding="utf-8"))

    def open_window(self):
        self.assertEqual(self.look(), 1, self.said)
        self.assertEqual(self.waiting(), {str(NUMBER): {"head": HEAD, "at": self.clock + WINDOW_S}}, self.said)
        self.assertEqual((len(self.asked), self.merge_calls, self.deployed), (2, [], OLD))

    # ---- the tests

    def test_a_head_that_stays_is_merged_after_the_window(self):
        """The control: with nothing moved this same setup does merge, so the tests below block for the move."""
        self.open_window()
        self.clock += WINDOW_S
        self.assertEqual(self.look(), 1, self.said)
        self.assertEqual((self.merge_calls, self.deployed, len(self.asked)), ([HEAD], HEAD, 2), self.said)

    def test_a_head_that_moves_inside_the_window_blocks_the_merge(self):
        self.open_window()
        first_end = self.clock + WINDOW_S
        self.clock += 60
        self.move()
        self.assertTrue(self.driver.panel_work())  # the move is seen at once, not only when the window ends
        self.assertEqual(self.look(), 1, self.said)
        self.assertEqual((self.merge_calls, self.deployed), ([], OLD), self.said)
        # the old window is dropped: the new head got its own vote and its own full window
        self.assertEqual(len(self.asked), 4)
        self.assertEqual(self.waiting(), {str(NUMBER): {"head": MOVED, "at": self.clock + WINDOW_S}})
        self.clock = first_end  # the time the old head would have merged
        self.assertEqual(self.look(), 0, self.said)
        self.assertEqual((self.merge_calls, self.deployed), ([], OLD), self.said)

    def test_a_head_that_moves_after_the_last_look_of_the_driver_is_refused_by_finish(self):
        self.open_window()
        self.clock += WINDOW_S
        self.during_finish = self.move  # the driver read the old head; the push lands while `finish` reads the facts
        self.assertEqual(self.look(), 1, self.said)
        self.assertEqual((self.merge_calls, self.deployed), ([], OLD), self.said)
        self.assertTrue(any("(head_moved)" in text for text in self.said), self.said)
        self.assertEqual(self.waiting(), {})

    def test_a_head_that_moves_after_every_check_is_refused_by_the_merge_command(self):
        self.open_window()
        self.clock += WINDOW_S
        self.before_merge = self.move
        self.assertEqual(self.look(), 1, self.said)
        self.assertEqual((self.merge_calls, self.deployed), ([HEAD], OLD), self.said)  # only the judged head was named
        self.assertTrue(any("(merge_failed)" in text for text in self.said), self.said)

    def test_the_real_merge_command_names_the_judged_head(self):
        """What the stand-in `do_merge` above takes for granted: GitHub is told which head it may merge."""
        with mock.patch.object(panelstep.subprocess, "run", return_value=mock.Mock(returncode=1)) as run:
            self.assertFalse(panelstep._gh_merge(str(self.home / "root"), NUMBER, HEAD))
        self.assertEqual(run.call_args.args[0],
                         ["gh", "pr", "merge", str(NUMBER), "--merge", "--match-head-commit", HEAD])


if __name__ == "__main__":
    unittest.main()
