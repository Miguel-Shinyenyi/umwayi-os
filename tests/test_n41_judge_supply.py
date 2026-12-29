"""n41 (e2e56 and e2e57 built nothing for an hour: every plan vote sat at ONE live judge).

1. The rules are read in the first draw for every roster member: an agent that `agent_run` refuses is never seated, never the reserve.
2. A judge with recorded slow starts or a rule refusal is dropped from the seats when two or more other judges remain.
3. One `Judge supply:` line per slice (again when the count changes) names who can judge and why the others cannot.
4. `Panel seat: NAME not drawn: usage_limit` carries the return time.
5. A usage limit mark holds a return time, never the end of the UTC day (pinned, not changed).
Fakes only: a scratch root, no helper, no network."""
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import judgesupply, shadow
from tests.test_g0713a_judge_roster import ROWS, PANEL3, PLAT, SEED, Base
from umwayi import agentresults, agents, limitwindows, modelturn, pool, roleseats, rules

REFUSED = {"b1", "b2"}  # the OpenCode agents the rules answer `Ask me first` to (as the codex pool agents in e2e57)


def rules_text(refused=REFUSED):
    names = [r.name for r in ROWS if r.name not in refused]
    return ("rules:\n  - id: agent-yes\n    title: agents may start\n    text: These agents may start.\n    verdict: yes\n    matchers:\n"
            f"      type: agent_run\n      agent: [{', '.join(names)}]\n"
            "  - id: agent-ask\n    title: pool agents ask\n    text: The owner decides.\n    verdict: ask\n    matchers:\n"
            f"      type: agent_run\n      agent: [{', '.join(sorted(refused))}]\n")


class RuleBase(Base):
    def setUp(self):
        super().setUp()
        Path(self.root, "rules.yaml").write_text(rules_text())  # a real rule set that covers agent_run (N43: read by rules.load_rules, not faked)
        rows = [NS(**vars(r), transport="cli") for r in ROWS]
        for p in (mock.patch.object(agents, "load", return_value=rows),):
            p.start()
            self.addCleanup(p.stop)


class RuleOpen(RuleBase):
    def test_a_refused_agent_is_closed_a_yes_agent_is_open(self):
        self.assertFalse(roleseats.rule_open(self.root, "b1"))
        self.assertTrue(roleseats.rule_open(self.root, "a1"))

    def test_no_rules_file_keeps_the_agent(self):
        Path(self.root, "rules.yaml").unlink()
        self.assertTrue(roleseats.rule_open(self.root, "b1"))

    def test_an_unreadable_rules_answer_keeps_the_agent(self):
        Path(self.root, "rules.yaml").write_text("rules: [this is: not, valid\n")
        self.assertTrue(roleseats.rule_open(self.root, "b1"))
        self.assertFalse(pool.rule_yes(self.root, "b1"))  # the learner test stays closed, as before

    def test_the_roster_leaves_a_refused_agent_out(self):
        got = shadow.judge_roster(self.root, ["a1", "c1"])
        self.assertNotIn("b1", got)
        self.assertNotIn("b2", got)
        self.assertIn("b3", got)

    def test_a_refused_agent_never_takes_a_seat_or_the_reserve(self):
        names = shadow.judge_roster(self.root, ["a1", "b1", "c1"])  # the owner's panel names b1: it is still not drawn
        for i in range(12):
            roles = shadow.judges_for("a1", names, SEED, f"pr {i}", root=self.root)
            self.assertFalse({"b1", "b2"} & {*roles.judges, roles.reserve}, roles)

    def test_the_closed_set_and_the_reserve_see_the_refusal(self):
        closed = shadow._closed_for_judges(self.root, ["a1", "b1", "b3", "c1"])
        self.assertIn("b1", closed)
        self.assertNotIn("b3", closed)
        self.assertEqual(shadow.reseat_next(self.root, "a1", ["a1", "b1", "c1"], shadow.panel.Roles("a1", ("c1", "a2")), "a2"), None)


class Rank(RuleBase):
    def slow(self, name):
        agentresults.record(self.root, name, "judge", "slow_start", 90, slice_stamp="s1")

    def test_a_slow_judge_is_dropped_when_two_others_remain(self):
        self.slow("c1")
        members = [("a1", "claude-code"), ("b3", "opencode"), ("c1", "vibe"), ("c2", "vibe")]
        order, _used = shadow.rank_judges(self.root, members, {}, skip_plat="claude-code")
        self.assertEqual([n for n, _p in order], ["a1", "b3", "c2"])

    def test_the_e2e57_case_vibe_is_kept_as_the_second_helper(self):
        self.slow("c1")
        self.slow("c2")
        self.slow("c3")
        self.slow("c4")
        for i in range(8):
            roles = shadow.judges_for("a1", ["a1", "b3", "b4", "c1", "c2"], SEED, f"plan {i}", root=self.root)
            self.assertFalse(roles.same_helper, roles)  # N43 (audit 5, R2): only opencode and vibe are left besides the author, so vibe stays last in its helper and is not dropped (a same-helper pair is worse)

    def test_a_slow_judge_stays_when_fewer_than_two_others_remain(self):
        self.slow("c1")
        members = [("a1", "claude-code"), ("b3", "opencode"), ("c1", "vibe")]
        order, used = shadow.rank_judges(self.root, members, {"b3": 3}, skip_plat="claude-code")
        self.assertEqual([n for n, _p in order], ["a1", "b3", "c1"])
        self.assertGreater(used["c1"], 3)  # still last in its helper

    def test_a_judge_refused_in_an_earlier_slice_is_dropped_too(self):
        agentresults.record(self.root, "c1", "judge", "rule_refused", 2, slice_stamp="old")
        members = [("a1", "claude-code"), ("b3", "opencode"), ("c1", "vibe"), ("c2", "vibe")]
        with mock.patch.object(agentresults, "slice_id", return_value="now"):
            order, _used = shadow.rank_judges(self.root, members, {}, skip_plat="claude-code")
        self.assertNotIn("c1", [n for n, _p in order])


class Supply(RuleBase):
    def test_the_line_names_who_can_judge_and_why_the_others_cannot(self):
        t = int(time.time())
        roleseats.mark_out(self.root, "b3", until=t + 3600, now=t)
        names = shadow.judge_roster(self.root, ["a1", "b3", "c1"])
        text = judgesupply.lines(self.root, names, "a1", set(), now=t)
        self.assertTrue(text[0].startswith("Judge supply: "), text)
        self.assertIn("can judge now (names: ", text[0])
        self.assertIn("a1 author_helper", text[0])
        self.assertIn("b3 usage_limit (back " + limitwindows.back_text(t + 3600) + ")", text[0])
        self.assertNotIn("b1 ", text[0].split("out: ")[0])  # a refused agent is not in the roster, so it is not listed as a name that can judge
        self.assertEqual(len(text), 1, text)

    def test_the_rule_refusal_has_its_word(self):
        free, out = judgesupply.reasons(self.root, ["a1", "b1", "c1"], "a1", set())
        self.assertEqual(out["b1"], "rule_refused")
        self.assertEqual([n for n, _p in free], ["c1"])

    def test_fewer_than_two_helpers_say_when_the_earliest_comes_back(self):
        t = int(time.time())
        for n in ("b1", "b2", "b3", "b4"):
            roleseats.mark_out(self.root, n, until=t + 1800, now=t)
        roleseats.mark_out(self.root, "c1", until=t + 7200, now=t)
        text = judgesupply.lines(self.root, ["a1", "b3", "c1"], "a1", set(), now=t)
        self.assertEqual(len(text), 2, text)
        self.assertIn("only 0 helpers can judge; plan votes cannot reach two answers until one comes back (earliest return "
                      + limitwindows.back_text(t + 1800) + ")", text[1])

    def test_the_line_is_said_once_per_slice_and_again_when_the_count_changes(self):
        out = []
        names = ["a1", "b3", "c1"]
        judgesupply.say(self.root, names, "a1", out.append)
        judgesupply.say(self.root, names, "a1", out.append)
        self.assertEqual(len([l for l in out if "can judge now" in l]), 1, out)
        roleseats.mark_out(self.root, "c1", until=int(time.time()) + 3600)
        judgesupply.say(self.root, names, "a1", out.append)
        self.assertEqual(len([l for l in out if "can judge now" in l]), 2, out)

    def test_the_draw_says_it(self):
        shadow.judges_for("a1", shadow.judge_roster(self.root, PANEL3), SEED, "plan G-1", root=self.root)
        self.assertEqual(len([l for l in self.said if l.startswith("Judge supply: ")]), 1, self.said)


class SeatLine(RuleBase):
    def test_not_drawn_usage_limit_names_the_return_time(self):
        t = int(time.time())
        roleseats.mark_out(self.root, "b3", until=t + 5400, now=t)
        said = []
        with mock.patch.object(shadow, "SAY", said.append), mock.patch.object(shadow, "_SEAT_SAID", set()):
            shadow._say_not_drawn(self.root, ["a1", "b3"], set(), set(), {"b3"}, set())
        self.assertEqual(said, ["Panel seat: b3 not drawn: usage_limit (back at " + limitwindows.back_text(t + 5400) + ")."])


class MarkIsATime(RuleBase):
    """The owner (2026-12-22): "free usage limits are restored after a specific time period for each agent", not a day. A helper mark is held
    until the return time of its window, never the end of the UTC day. This pins the path of e2e57 (codex limit at 09:49, back 14:49)."""

    def test_a_limit_at_nine_forty_nine_is_back_five_hours_later_not_at_midnight(self):
        t = 1798537789  # 2026-12-29 09:49:49 UTC
        modelturn.note_usage_limit(self.root, "a1", "2026-12-29", "claude-code", "You've hit your usage limit.", now=t)
        modelturn.note_helper_limit(self.root, "claude-code", "You've hit your usage limit.", now=t)
        back = t + 5 * 3600
        end_of_day = limitwindows.end_of_day("2026-12-29")
        for rel, key in ((roleseats.LIMIT_FILE, "names"), (roleseats.HELPER_FILE, "helpers"), (roleseats.PLATFORM_LIMIT_FILE, "names")):
            marks = roleseats.read_until(self.root, rel, key)
            self.assertTrue(marks and all(v == back for v in marks.values()), (rel, marks))
        self.assertLess(back, end_of_day)
        self.assertEqual(roleseats.return_time(self.root, "a2", now=t + 4 * 3600), back)
        self.assertIn("a2", roleseats.out_today(self.root, now=t + 4 * 3600))
        self.assertNotIn("a2", roleseats.out_today(self.root, now=back + 1))
        self.assertIsNone(roleseats.return_time(self.root, "a2", now=back + 1))
        self.assertNotIn("a2", roleseats.draw_gone(self.root, "judge", now=back + 1))


if __name__ == "__main__":
    import unittest
    unittest.main()
