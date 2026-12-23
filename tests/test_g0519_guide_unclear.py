"""G-0519: a guide answer refused as unclear is readable (one fixed line), a codex plan line before a closing message is found,
and a plan refused as unclear from a queue row counts as a goal creation round."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.test_panel_approves import Case
from umwayi import clisession, gapfeed, goal as gl, goalrun as gr, goalstate as gs, roundloop, routeplatform, taskqueue


class Reader:
    def __init__(self, size, lines, token):
        self.byte_count, self.line_count, self.first_token = size, lines, token


def stream(*messages):
    out = [json.dumps({"type": "thread.started", "thread_id": "x"})]
    for phase, text in messages:
        out.append(json.dumps({"type": "item.completed", "item": {"id": "i", "type": "agent_message", "text": text, "phase": phase}}))
    return "\n".join(out) + "\n"


class UnclearLine(unittest.TestCase):
    def test_fixed_shape_and_first_word_set(self):
        self.assertEqual(gr.guide_unclear_line("u-codex", Reader(231, 2, "umwayi-plan")),
                         "Guide u-codex answer refused as unclear: 231 chars, 2 lines, first word plan")
        for token, word in (("Goal:", "goal"), ("task", "task"), ("secret-token-xyz", "other"), ("", "empty"), (None, "empty")):
            self.assertIn(f"first word {word}", gr.guide_unclear_line("a", Reader(5, 1, token)))
        self.assertEqual(gr.guide_unclear_line("a b;", Reader(0, 0, "x")),
                         "Guide unknown answer refused as unclear: 0 chars, 0 lines, first word empty")

    def test_the_reader_keeps_the_first_word_of_the_first_line_with_text(self):
        rd, wr = os.pipe()
        reader = gr.OutputReader(os.fdopen(rd, "rb"))
        os.write(wr, b"\n  Goal is covered\nsecond\n")
        os.close(wr)
        reader.start()
        reader.done.wait(5)
        reader._stream.close()
        self.assertEqual((reader.first_token, reader.line_count), ("goal", 3))


class CodexEarlierPlanLine(unittest.TestCase):
    PLAN = 'UMWAYI-PLAN 0123456789abcdef {"covered": true}'

    def test_a_plan_line_in_an_earlier_message_is_kept_when_the_last_has_none(self):
        text = routeplatform.reply_text("codex", stream(("commentary", "Found it.\n" + self.PLAN), ("final_answer", "Done.")))
        self.assertEqual(text.split("\n")[-1], self.PLAN)
        self.assertEqual(text.count(self.PLAN), 1)

    def test_the_last_message_alone_when_it_holds_a_tagged_line(self):
        text = routeplatform.reply_text("codex", stream(("commentary", "UMWAYI-PLAN other {}"), ("final_answer", self.PLAN)))
        self.assertEqual(text, self.PLAN)

    def test_no_other_cli_and_no_stream_changes(self):
        self.assertEqual(clisession.earlier_tagged_lines("copilot", stream(("c", self.PLAN))), [])
        self.assertEqual(clisession.earlier_tagged_lines("codex", "plain"), [])


class RefusedUnclearIsARound(Case):
    def test_a_row_plan_refused_as_unclear_goes_again_and_counts(self):
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
            ctx = gl.make_ctx(self.root, out=said.append)
            for n in range(1, 4):
                text = gl._next_text(ctx)
                self.assertIn(f"Goal creation: row {row} round {n} of 6", said)
                goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=int(self.clock()))
                gs.refuse_plan(self.root, goal, "claude-guide", "unclear", when=self.when, now=int(self.clock()))
        self.assertEqual(roundloop.reason_word({"refused": "unclear"}), roundloop.REASON_GUIDE)


if __name__ == "__main__":
    unittest.main()
