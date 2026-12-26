"""G-0697a (final auditor, Q-1394 half two): the combined pull request text (`goalcombine.combine_text`) and the goal branch text
(`goalbranch.pr_text`) pass the story fallback and the source note to `goalpr.pr_text`, as a task's own pull request does. Also: `check_start`
says its sweep line even when the run has no `say_sweep` member. Real text builders and a real event log; the goal and task files are fakes."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.test_g0691b_asks import PLAIN, plant_events
from tests.test_goalpr import GOAL, GOALFILE, TASK, TASKFILE
from umwayi import goalbranch, goalcombine, goalgit as gg, goallog, goalpr, goalrun as gr, goalstate as gs


class Done(Exception):
    pass


class CombinedText(unittest.TestCase):
    def render(self, kinds):
        root = Path(tempfile.mkdtemp())
        plant_events(root, GOAL, TASK, kinds)
        with mock.patch.object(gs, "read_goal", return_value=GOALFILE), mock.patch.object(gs, "read_task", return_value=TASKFILE), \
                mock.patch.object(goalpr, "builder_story", return_value=PLAIN), mock.patch.object(goalpr, "status_by_umwayi", return_value=False):
            combined = goalcombine.combine_text(root, GOAL, [TASK])[1]
            branch = goalbranch.pr_text(root, GOAL, [TASK])[1]
        return combined, branch

    def test_the_fallback_and_the_source_note_reach_both_goal_texts(self):
        for body in self.render([goallog.STORY_FALLBACK_KIND, goallog.SOURCE_NOTE_KIND]):
            self.assertIn(goalpr.STORY_FALLBACK_LINE, body)
            self.assertIn(goalpr.SOURCE_NOTE_LINE, body)

    def test_without_the_events_the_goal_texts_are_as_before(self):
        for body in self.render([]):
            self.assertNotIn(goalpr.STORY_FALLBACK_LINE, body)
            self.assertNotIn(goalpr.SOURCE_NOTE_LINE, body)


class SweepWithoutMember(unittest.TestCase):
    def test_check_start_says_the_plain_sweep_line_when_the_run_has_no_say_sweep(self):
        said, calls = [], {"n": 0}

        def start_check(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise gg.Refused("leftover", [("cap", "8")])
            return "BASE"

        ns = SimpleNamespace(root="r", goal="G-0001", task="T-01", say=said.append, finish=lambda c: (_ for _ in ()).throw(Done(c)),
                             task_or_none=lambda: "T-01", clear_own_leftover=lambda f: False, park_leftover_branch=lambda f: False)
        ns.check_start = lambda **kw: gr._Run.check_start(ns, **kw)
        with mock.patch.object(gg, "start_check", start_check), mock.patch.object(gr, "free_worktrees", lambda root: [("G-0002", "T-01")]):
            self.assertEqual(ns.check_start(), "BASE")
        self.assertTrue(any("given back" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
