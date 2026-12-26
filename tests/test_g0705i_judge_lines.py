"""G-0705i: E37-08 (judge u-vibe `wrong_nonce` three times: a resumed vibe session printed more history than a run keeps), Q-1455 (the
`u-` agent name that skips the key mask is bounded) and E36-36 (a try that made a change is not failed for a missing source id).
The vibe shape below is the shape `vibe --output json` and `--output streaming` printed on the Mac on 2026-12-26 (keys only, no login
material). Real functions, fake roots."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0689b_partials import ON, TOPIC, fake_run, report, Stop
from umwayi import agents, clisession, goallog, goalrun, panel, pinning, refusalnote, research, routeplatform, verdictwhy

SID = "05843b30-5bae-2a94-329f-10a11b66e1ba"
NEW = "ffffffffffffffff"


def msg(i, kind, role, text, turn):
    d = {"id": f"{kind}-{i}", "sessionId": SID, "turnId": turn, "inputEntryId": None, "createdAt": 1798282191502 + i,
         "updatedAt": 1798282191502 + i, "generationStatus": "completed", "relatedEntryId": None, "type": kind}
    if kind == "message":
        d.update(role=role, content=[{"type": "text", "text": text}], source="turn_start" if role == "user" else "harness",
                 userDisplayContent=None, outcome=None if role == "user" else {"type": "committed"})
    else:
        d.update(text=text, summary=[], outcome={"type": "committed"})
    return d


def verdict(n, word="accept"):
    codes = '["ok"]' if word == "accept" else '["unclear"]'
    return f'UMWAYI-VERDICT {n} {{"verdict": "{word}", "codes": {codes}, "line": "fine"}}'


def this_turn(i=999, turn=99):
    return [msg(i, "message", "user", "vote prompt\nNonce: " + NEW, turn), msg(i + 1, "reasoning", None, "thinking", turn),
            msg(i + 2, "message", "assistant", verdict(NEW), turn)]


def history(turns, filler):
    out, i = [], 0
    for t in range(turns):
        n = "%016x" % (t + 1)
        out += [msg(i, "message", "user", "vote prompt " + filler + "\nNonce: " + n, t), msg(i + 1, "reasoning", None, "thinking", t),
                msg(i + 2, "message", "assistant", verdict(n, "reject"), t)]
        i += 3
    return out


class ResumedVibe(unittest.TestCase):
    def big(self):
        return json.dumps(history(90, "x" * 12000) + this_turn(), indent=2)  # about 1.2 MB, as a judge session grows over a day

    def test_a_history_past_the_cap_never_gives_an_earlier_vote_as_the_reply(self):
        text = self.big()
        self.assertGreater(len(text), clisession.ANSWER_MAX)
        for kept in (text, text[:agents.MUSE_OUTPUT_MAX]):
            reply = routeplatform.reply_text("vibe", kept)
            self.assertIsNone(reply)  # old code: the last whole message left, the vote with nonce 000...5a (`wrong_nonce`)
            self.assertEqual(verdictwhy.why_not(reply or "", NEW), "empty_reply")

    def test_a_cut_array_is_none_but_a_whole_one_still_reads(self):
        small = json.dumps(history(3, "x") + this_turn(), indent=2)
        self.assertEqual(panel.parse_verdict(routeplatform.reply_text("vibe", small), NEW).verdict, "accept")
        self.assertIsNone(clisession.answer_text("vibe", small[:len(small) - 400]))

    def test_the_resumed_turn_prints_this_turn_only(self):
        argv = routeplatform.exec_argv("vibe", "/x/vibe", "P", SID, True)
        self.assertEqual(argv[argv.index("--output") + 1], "streaming")
        self.assertEqual(argv[argv.index("--resume") + 1], SID)

    def test_the_first_turn_keeps_the_array(self):
        argv = routeplatform.exec_argv("vibe", "/x/vibe", "P")
        self.assertEqual(argv[argv.index("--output") + 1], "json")

    def test_a_streaming_turn_reads_its_reply_and_its_session_id(self):  # one JSON object per line, as `vibe --output streaming` printed
        out = "\n".join(json.dumps(m) for m in this_turn()) + "\n"
        self.assertEqual(panel.parse_verdict(routeplatform.reply_text("vibe", out), NEW).verdict, "accept")
        self.assertEqual(routeplatform.session_id("vibe", out), SID)

    def test_a_streaming_turn_ending_with_no_text_is_silent_not_an_old_vote(self):
        out = "\n".join(json.dumps(m) for m in this_turn()[:2]) + "\n"
        self.assertIsNone(routeplatform.reply_text("vibe", out))


class AgentName(unittest.TestCase):
    def line(self, name):
        return refusalnote.describe(name, "opencode", "builder", 2)

    def test_the_longest_name_is_shown_and_one_more_character_is_masked(self):
        ok = "u-" + "a" * 46
        self.assertEqual(len(ok), 48)
        self.assertIn(f"agent {ok}, platform", self.line(ok))
        self.assertIn("agent <redacted>, platform", self.line(ok + "a"))  # 49 characters

    def test_the_real_long_name_is_shown(self):
        self.assertIn("agent u-bedrock-opencode-gptoss120b, platform", self.line("u-bedrock-opencode-gptoss120b"))

    def test_a_key_prefix_inside_a_u_name_is_masked(self):
        for name in ("u-sk-" + "a" * 40, "u-sk-proj-abcdefghij", "u-akiaiosfodnn7example", "u-x-ghp-" + "a" * 30, "u-xoxb-" + "a" * 20):
            self.assertIn("agent <redacted>, platform", self.line(name), name)

    def test_a_name_with_other_shapes_is_masked(self):
        for name in ("sk-" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5", "AKIAIOSFODNN7EXAMPLE", "u-" + "a-" * 12 + "b"):
            self.assertNotIn(name, self.line(name))

    def test_a_short_name_is_shown(self):
        self.assertIn("agent u-codex, platform", self.line("u-codex"))
        self.assertIn("agent u-desk-build, platform", self.line("u-desk-build"))  # `desk` holds `sk` but is no key prefix


class SourcesKeepAChange(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        research.append(self.root, TOPIC, "https://docs.example.org/widget", "a widget runner copies queues", "x", "2026-12-26")

    def git(self, ahead, dirty):
        return mock.patch.object(goalrun, "GIT", mock.Mock(count_ahead=lambda *a: ahead, status=lambda *a: ["x.py"] if dirty else []))

    def run_it(self, ahead, dirty):
        fake, said, events = fake_run(self.root)
        fake.worktree, fake.base = "/w", "abc123"
        with self.git(ahead, dirty):
            report(fake, ["Research: none"])
        return said, events

    def test_a_try_with_a_commit_is_kept_with_a_note(self):  # old code: Stop("no_research_source"), the change was thrown away
        said, events = self.run_it(1, False)
        self.assertIn("Goal G-0001 task T-01: " + pinning.LINE_SOURCE_KEPT, said)
        self.assertEqual(events, [(goallog.SOURCE_NOTE_KIND, {"by": "umwayi"})])

    def test_a_try_with_a_dirty_tree_is_kept_too(self):
        said, events = self.run_it(0, True)
        self.assertIn("Goal G-0001 task T-01: " + pinning.LINE_SOURCE_KEPT, said)
        self.assertEqual(events, [(goallog.SOURCE_NOTE_KIND, {"by": "umwayi"})])

    def test_a_try_that_changed_nothing_still_fails(self):
        fake, said, events = fake_run(self.root)
        fake.worktree, fake.base = "/w", "abc123"
        with self.git(0, False), self.assertRaises(Stop) as e:
            report(fake, ["Research: none"])
        self.assertEqual(str(e.exception), "no_research_source")
        self.assertEqual(events, [(goallog.SOURCE_REFUSED_KIND, {"n": 1})])

    def test_an_unreadable_worktree_keeps_the_old_refusal(self):
        fake, _said, _events = fake_run(self.root)
        fake.worktree, fake.base = "/w", "abc123"
        with mock.patch.object(goalrun, "GIT", mock.Mock(count_ahead=mock.Mock(side_effect=OSError("x")))), self.assertRaises(Stop):
            report(fake, ["Research: none"])


if __name__ == "__main__":
    unittest.main()
