"""G-0014 T-01: the guide's check answer says why it is unclear or rejects, in fixed words (a why word of CHECK_WHYS and up
to 8 check numbers). check_run records it as one guide_check event of those words and numbers only, and goal status and
goal report show it as `Guide: unclear (why: tests; checks 2, 5)`. The guide's reason text is never stored or shown."""

import json
import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goallog
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

NONCE = "0123456789abcdef"
SECRET = "G0014-SECRET-guide-reason-never-shown"
CHECKS = 5


def line(body, nonce=NONCE):
    return f"UMWAYI-CHECK {nonce} {json.dumps(body, separators=(',', ':'))}"


def answer(verdict="unclear", **kw):
    body = {"verdict": verdict, "reason": SECRET}
    body.update(kw)
    return body


class CheckWhysTests(unittest.TestCase):
    def test_the_why_words_in_order(self):
        self.assertEqual(gp.CHECK_WHYS, ("checks", "scope", "tests", "evidence", "diff", "other"))


class ParseCheckTests(unittest.TestCase):
    def parse(self, body):
        return gp.parse_check(line(body), NONCE)

    def test_an_answer_without_why_and_checks_parses_as_before(self):
        for v in ("accept", "reject", "unclear"):
            with self.subTest(verdict=v):
                r = self.parse({"verdict": v, "reason": "the checks all pass"})
                self.assertTrue(r.ok)
                self.assertEqual(r.value[:2], (v, "the checks all pass"))
                self.assertEqual(r.value[2:], (None, ()))
        for b in ({"verdict": "yes", "reason": "fine and good"}, {"verdict": "accept"}, {"reason": "fine and good"},
                  {"verdict": "accept", "reason": "ok"}, {"verdict": "accept", "reason": "fine and good", "extra": 1}):
            self.assertFalse(self.parse(b).ok, b)

    def test_each_why_word_and_its_checks(self):
        for why in gp.CHECK_WHYS:
            with self.subTest(why=why):
                r = self.parse(answer("reject", why=why, checks=[5, 2]))
                self.assertTrue(r.ok)
                self.assertEqual(r.value, ("reject", SECRET, why, (2, 5)))

    def test_why_or_checks_alone(self):
        self.assertEqual(self.parse(answer(why="tests")).value[2:], ("tests", ()))
        self.assertEqual(self.parse(answer(checks=[3])).value[2:], (None, (3,)))
        self.assertEqual(self.parse(answer(why="other", checks=[])).value[2:], ("other", ()))

    def test_a_why_outside_check_whys_is_refused(self):
        for why in ("Tests", "test", "", "none", None, 1, ["tests"], {"w": "tests"}, "tests "):
            with self.subTest(why=why):
                r = self.parse(answer(why=why, checks=[1]))
                self.assertEqual((r.ok, r.word), (False, "shape"))

    def test_more_than_8_check_numbers_is_refused(self):
        self.assertTrue(self.parse(answer(why="tests", checks=list(range(1, 9)))).ok)
        r = self.parse(answer(why="tests", checks=list(range(1, 10))))
        self.assertEqual((r.ok, r.word), (False, "shape"))

    def test_a_check_number_outside_1_to_20_is_refused(self):
        self.assertTrue(self.parse(answer(why="tests", checks=[1, 20])).ok)
        for bad in (0, 21, -1, 100, True, "2", None):
            with self.subTest(n=bad):
                r = self.parse(answer(why="tests", checks=[bad]))
                self.assertEqual((r.ok, r.word), (False, "shape"))

    def test_other_bad_checks(self):
        for bad in ([2, 2], "2,5", 2, {"n": 2}, [[2]]):
            with self.subTest(checks=bad):
                self.assertFalse(self.parse(answer(why="tests", checks=bad)).ok)


class EventShapeTests(unittest.TestCase):
    AT = "2026-12-08T00:00:00Z"

    def test_the_kind_is_an_added_kind_and_the_first_table_is_unchanged(self):
        self.assertIn("guide_check", goallog.ADDED_KINDS)
        self.assertNotIn("guide_check", goallog.KINDS)
        self.assertEqual(goallog.kind_spec("guide_check"), goallog.ADDED_KINDS["guide_check"])
        self.assertEqual(goallog.kind_spec("poll"), goallog.KINDS["poll"])
        self.assertIsNone(goallog.kind_spec("nope"))
        self.assertIsNone(goallog.kind_spec(["poll"]))
        e = json.loads(goallog.make_line(1, self.AT, "guide_check", {"verdict": "reject", "why": "diff", "checks": [1]}))
        self.assertTrue(goallog.is_real(e))
        self.assertEqual(goallog.read(goallog.make_line(1, self.AT, "guide_check",
                                                        {"verdict": "reject", "why": "diff", "checks": [1]}))[1], [])

    def test_a_guide_check_event_holds_fixed_words_and_numbers(self):
        good = {"verdict": "unclear", "why": "tests", "checks": [2, 5]}
        self.assertTrue(goallog.valid_event(json.loads(goallog.make_line(1, self.AT, "guide_check", good))))
        goallog.make_line(1, self.AT, "guide_check", {"verdict": "accept", "why": "none", "checks": []})
        for bad in ({"verdict": "unclear", "why": "tests"}, dict(good, reason=SECRET), dict(good, why="Tests"),
                    dict(good, verdict="maybe"), dict(good, checks=[21]), dict(good, checks=list(range(1, 10))),
                    dict(good, checks=[2, 2]), dict(good, checks="2")):
            with self.subTest(data=bad):
                with self.assertRaises(ValueError):
                    goallog.make_line(1, self.AT, "guide_check", bad)


class PromptTests(unittest.TestCase):
    def test_the_check_prompt_asks_for_a_why_word_and_check_numbers(self):
        packet = gp.Packet("T-01", "Do the numbered piece of work now.", (), ("Check one can be answered.",), {}, 30,
                           "sonnet", "high", ("umwayi/piece1.py",), 10)
        text = gr.check_prompt(packet, "umwayi/g-0001-t-01", "a" * 40, 1, ((1, "pass", "Looked at it."),), NONCE)
        self.assertIn("why word", text)
        self.assertIn(", ".join(gp.CHECK_WHYS), text)
        self.assertIn("check numbers", text)
        self.assertIn('"why":', text)
        self.assertIn('"checks":[', text)
        self.assertTrue(text.endswith("Nonce: " + NONCE + "\n"))


def plan_with_checks(n):
    plan = cs.plan_line()
    plan["body"]["tasks"][0]["checks"] = [f"Check number {i} of the piece can be answered pass or fail." for i in range(1, n + 1)]
    return plan


def guide_steps(verdict, **kw):
    return [{"result": "UMWAYI-CHECK", "body": answer(verdict, **kw)}]


class GuideCase(cs.CmdCase):
    def run_guide(self, verdict="unclear", code=3, **kw):
        start = self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [plan_with_checks(CHECKS)], "spend": 5}])
        self.assertEqual(start, 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        got = self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                              {"steps": rs.tester_steps(("pass",) * CHECKS), "spend": 2},
                                              {"steps": guide_steps(verdict, **kw), "spend": 1}])
        self.assertEqual(got, code, self.err)
        return goal

    def events(self, goal):
        data = gs.events_path(self.root, goal, "T-01").read_bytes()
        return data, goallog.read(data)[0]

    def text_of(self, name, goal):
        self.out.clear()
        self.assertEqual(self.call(name, goal), 0, self.err)
        return "\n".join(self.out)


class CheckRunEventTests(GuideCase):
    def test_check_run_writes_exactly_one_guide_check_event_of_fixed_words(self):
        goal = self.run_guide("unclear", why="tests", checks=[5, 2])
        _data, events = self.events(goal)
        found = [e for e in events if e["kind"] == "guide_check"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["data"], {"verdict": "unclear", "why": "tests", "checks": [2, 5]})
        self.assertEqual(self.task_state(goal), ("needs owner", "unclear"))

    def test_an_accept_is_recorded_too(self):
        goal = self.run_guide("accept", code=0, why="checks", checks=[])
        found = [e["data"] for e in self.events(goal)[1] if e["kind"] == "guide_check"]
        self.assertEqual(found, [{"verdict": "accept", "why": "checks", "checks": []}])

    def test_an_answer_without_why_records_the_word_none(self):
        goal = self.run_guide("reject", code=2)
        found = [e["data"] for e in self.events(goal)[1] if e["kind"] == "guide_check"]
        self.assertEqual(found, [{"verdict": "reject", "why": "none", "checks": []}])

    def test_the_reason_text_is_in_no_stored_event_and_no_output(self):
        goal = self.run_guide("reject", code=2, why="scope", checks=[1])
        data, _events = self.events(goal)
        self.assertNotIn(SECRET.encode(), data)
        self.assertNotIn(SECRET, self.logbook_text())
        for path in gs.goal_dir(self.root, goal).rglob("*"):
            if path.is_file():
                self.assertNotIn(SECRET.encode(), path.read_bytes(), path.name)
        for name in ("status", "report"):
            with self.subTest(command=name):
                self.assertNotIn(SECRET, self.text_of(name, goal))


class StatusAndReportTests(GuideCase):
    def test_a_guide_unclear_shows_its_why_in_status_and_report(self):
        goal = self.run_guide("unclear", why="tests", checks=[5, 2])
        status = self.text_of("status", goal).split("\n")
        self.assertIn("  Guide: unclear (why: tests; checks 2, 5)", status)
        report = self.text_of("report", goal).split("\n")
        self.assertIn("- Guide: unclear (why: tests; checks 2, 5)", report)
        self.assertIn("- Cause: guide_unclear", report)

    def test_a_guide_reject_shows_its_why_in_status_and_report(self):
        goal = self.run_guide("reject", code=2, why="diff", checks=[3])
        self.assertIn("  Guide: reject (why: diff; checks 3)", self.text_of("status", goal).split("\n"))
        self.assertIn("- Guide: reject (why: diff; checks 3)", self.text_of("report", goal).split("\n"))

    def test_no_why_and_no_checks(self):
        goal = self.run_guide("unclear")
        self.assertIn("  Guide: unclear (why: none)", self.text_of("status", goal).split("\n"))
        self.assertIn("- Guide: unclear (why: none)", self.text_of("report", goal).split("\n"))

    def test_an_accept_shows_no_guide_line(self):
        goal = self.run_guide("accept", code=0, why="checks", checks=[1])
        for name in ("status", "report"):
            self.assertNotIn("Guide: ", self.text_of(name, goal))


class GuideLineTests(unittest.TestCase):
    """The reader of the guide_check events, on its own."""

    def ev(self, kind, **data):
        return {"kind": kind, "data": data, "at": "2026-12-08T00:00:00Z"}

    def test_the_line(self):
        events = [self.ev("started", role="check", agent="claude-guide"),
                  self.ev("guide_check", verdict="unclear", why="tests", checks=[2, 5])]
        self.assertEqual(gl._guide_line("guide_unclear", events), "Guide: unclear (why: tests; checks 2, 5)")
        self.assertIsNone(gl._guide_line("check_unclear", events))
        self.assertIsNone(gl._guide_line(None, events))

    def test_only_the_last_check_run_counts(self):
        events = [self.ev("started", role="check", agent="claude-guide"),
                  self.ev("guide_check", verdict="unclear", why="tests", checks=[2]),
                  self.ev("started", role="check", agent="claude-guide")]
        self.assertIsNone(gl._guide_line("guide_unclear", events))
        events.append(self.ev("guide_check", verdict="reject", why="scope", checks=[]))
        self.assertEqual(gl._guide_line("guide_rejected", events), "Guide: reject (why: scope)")


if __name__ == "__main__":
    unittest.main()
