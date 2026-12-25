"""Q-1294: a refused plan names the file or the protected entry that caused it, and a row whose last two plans were refused for the same
file or entry is closed after 2 rounds, not 6. Planted root, fake goals, no helper runs."""
from pathlib import Path
from unittest import mock

from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalrun as gr, goalstate as gs, refusalnote, roundloop, taskqueue

PROT = {"task": 1, "entry": "docs-parts/"}
RULED = {"task": 2, "file": "tools/ci_map.py", "rule": "R-7"}


class Words(Case):
    def test_the_cause_names_the_protected_entry_and_the_ruled_file(self):
        p = refusalnote.describe("u-guide", "claude-code", "protected", detail=refusalnote.protected_words(PROT))
        self.assertEqual(p, "agent u-guide, platform claude-code, cause: protected: task 1, a file of the plan is under the protected entry docs-parts/")
        r = refusalnote.describe("u-guide", "claude-code", "ruled", detail=refusalnote.ruled_words(RULED))
        self.assertIn("ruled: task 2, file tools/ci_map.py, rule R-7: the owner's rules refuse every builder to write it", r)

    def test_note_refusal_of_the_real_run_object_keeps_the_detail(self):
        for word, attr, value in (("protected", "refused_protected", PROT), ("ruled", "refused_ruled", RULED)):
            run = mock.MagicMock(spec=[], root=self.root, goal="G-0001")
            run.root, run.goal = self.root, "G-0001"
            setattr(run, attr, value)
            gr._PlanRun.note_refusal(run, mock.MagicMock(), "u-guide", "claude-code", word)
            cause = refusalnote.cause_of(self.root, "G-0001")
            self.assertIn(value.get("entry") or value.get("file"), cause)

    def test_same_cause_ignores_the_agent_and_needs_a_file(self):
        a = refusalnote.describe("u-a", "claude-code", "ruled", detail=refusalnote.ruled_words(RULED))
        b = refusalnote.describe("u-b", "opencode", "ruled", detail=refusalnote.ruled_words(RULED))
        c = refusalnote.describe("u-a", "claude-code", "ruled", detail=refusalnote.ruled_words({**RULED, "file": "tools/other.py"}))
        self.assertTrue(refusalnote.same_cause(a, b))
        self.assertFalse(refusalnote.same_cause(a, c))
        bare = refusalnote.describe("u-a", "claude-code", "unclear")
        self.assertFalse(refusalnote.same_cause(bare, bare))
        self.assertFalse(refusalnote.same_cause("", ""))


class Park(Case):
    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)
        self.row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id

    def ctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def refused_goal(self, word, cause):
        text = gl._next_text(self.ctx())
        goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, goal, "claude-guide", word, when=self.when, now=int(self.clock()))
        refusalnote.note(self.root, goal, "claude-guide", "claude-code", cause, "")
        return goal

    def test_two_identical_refusals_close_the_row_and_one_does_not(self):
        cause = refusalnote.describe("claude-guide", "claude-code", "ruled", detail=refusalnote.ruled_words(RULED))
        self.refused_goal("ruled", cause)
        self.assertEqual(gl._next_row(self.ctx()).id, self.row)  # one refusal: planned again
        self.refused_goal("ruled", cause)
        self.assertIsNone(gl._next_row(self.ctx()))
        self.assertEqual({r.id: r for r in taskqueue.list_rows(self.root)}[self.row].status, "closed")
        self.assertEqual({r.id: r for r in taskqueue.list_rows(self.root)}[self.row].status, "closed")
        self.assertIn(roundloop.discard_line(self.row, 2, roundloop.SAME_WORD), self.said)

    def test_a_different_file_is_not_the_same_refusal_but_still_an_owner_file(self):
        """Q-1301: the files differ per round, so the word is not same_refusal_twice; the row still closes after 2."""
        self.refused_goal("ruled", refusalnote.describe("claude-guide", "claude-code", "ruled", detail=refusalnote.ruled_words(RULED)))
        other = {**RULED, "file": "tools/other.py"}
        self.refused_goal("ruled", refusalnote.describe("claude-guide", "claude-code", "ruled", detail=refusalnote.ruled_words(other)))
        self.assertIsNone(gl._next_row(self.ctx()))
        self.assertEqual({r.id: r for r in taskqueue.list_rows(self.root)}[self.row].status, "closed")
        self.assertNotIn(roundloop.discard_line(self.row, 2, roundloop.SAME_WORD), self.said)
        self.assertIn(roundloop.discard_line(self.row, 2, roundloop.OWNER_FILE_WORD), self.said)

    def test_other_refusals_keep_the_six_rounds(self):
        for _ in range(2):
            self.refused_goal("unclear", refusalnote.describe("claude-guide", "claude-code", "unclear"))
        self.assertEqual(gl._next_row(self.ctx()).id, self.row)
