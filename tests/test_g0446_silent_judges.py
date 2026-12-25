"""G-0446 (the owner, 2026-12-22: silent judges are the major issue; "if a session is maintained and resumed it answers just as before").
Six parts, all with fakes (no Modal run, no network, no helper CLI): (1) the primer turn of a judge session, (2) the private note of a silent
judge run, (3) the facts of a model catalog that never became ready, (4) split votes go through rechecks, (5) a judge at its usage limit is out
for the day, (6) the judge rotation takes the least recently used helper and every helper that is on takes part."""
import json
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgelimit, judgelog, judgeprime, judgeslice, panelstep, shadow
from tests.test_g0437_panel_answers_needs_you import Base, RoundCase, verdict_line
from tests.test_panel import SEED
from umwayi import acp, clienable, goalstate as gs, helpersession, needsyou, panel, rolerotation, routeplatform

NONCE = "0123456789abcdef"


def vote_prompt(nonce=NONCE):
    return f"You are a judge. You only read.\nEnd with exactly one line: {panel.TAG} {nonce} {{...}}\nNonce: {nonce}"


class PrimerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.out, self.turns = [], []
        p = mock.patch.object(judgeprime, "_session", lambda root, helper: ("copilot", "copilot-a"))
        p.start()
        self.addCleanup(p.stop)

    def turn(self, ok=True):
        def run(text):
            self.turns.append(text)
            helpersession._write_record(self.root, "copilot-a", {"agent": "copilot-a", "platform": "copilot", "project": "p", "generation": 0,
                                                                 "started": "2026-12-22", "count": 1}) if ok else None
            return 0 if ok else 2
        return run

    def go(self, ok=True, platforms=("copilot",)):
        return judgeprime.before_vote(self.root, "copilot-a", "copilot-a", vote_prompt(), self.turn(ok), platforms, out=self.out.append)

    def test_the_primer_is_small_and_has_the_shape_the_example_and_the_rule(self):
        text = judgeprime.primer_text()
        self.assertLess(len(text.encode()), 1500)
        self.assertIn(f"{panel.TAG} {judgeprime.EXAMPLE_NONCE} ", text)
        self.assertRegex(judgeprime.EXAMPLE_NONCE, r"^[0-9a-f]{16}$")
        self.assertIn("Always end with one verdict line, even when unsure.", text)
        self.assertIn("You never write a file", text)
        example = [ln for ln in text.splitlines() if ln.startswith("Example")][0].split(": ", 1)[1]
        self.assertIsNotNone(panel.parse_verdict(example, judgeprime.EXAMPLE_NONCE), "the worked example is a verdict line the parser accepts")

    def test_the_first_vote_sends_the_primer_then_the_vote_and_the_second_only_the_vote(self):
        self.assertEqual(self.go(), vote_prompt())
        self.assertEqual(len(self.turns), 1)
        self.assertTrue(self.turns[0].startswith("Primer, no vote yet."))
        self.assertEqual(self.out, ["Panel: judge copilot-a session primed (new session)."])
        self.assertEqual(helpersession.read_record(self.root, "copilot-a")[helpersession.PRIMED_KEY], judgeprime.today())
        self.assertEqual(self.go(), vote_prompt())
        self.assertEqual(len(self.turns), 1, "no model request when the session already carries the primer")
        self.assertEqual(self.out[-1], "Panel: judge copilot-a session primed (resumed, already primed).")

    def test_another_day_primes_again_in_the_resumed_session(self):
        self.go()
        record = helpersession.read_record(self.root, "copilot-a")
        helpersession._write_record(self.root, "copilot-a", dict(record, **{helpersession.PRIMED_KEY: "2026-12-01"}))
        self.go()
        self.assertEqual(len(self.turns), 2)
        self.assertEqual(self.out[-1], "Panel: judge copilot-a session primed (resumed, not primed today).")

    def test_a_failing_primer_still_lets_the_vote_go_and_is_tried_again(self):
        self.assertEqual(self.go(ok=False), vote_prompt())
        self.assertEqual(self.out, ["Panel: judge copilot-a session primer failed, the vote goes on."])
        boom = judgeprime.before_vote(self.root, "copilot-a", "copilot-a", vote_prompt(), mock.Mock(side_effect=OSError), ("copilot",), out=self.out.append)
        self.assertEqual(boom, vote_prompt())
        self.assertIsNone(helpersession.read_record(self.root, "copilot-a"))

    def test_a_helper_with_no_separate_turn_gets_the_shape_in_the_same_prompt_every_vote(self):
        for _ in range(2):
            got = self.go(platforms=("muse",))
            self.assertTrue(got.endswith(vote_prompt()) and "Always end with one verdict line, even when unsure." in got)
        self.assertEqual(self.turns, [])

    def test_a_prompt_that_is_no_vote_is_left_alone_and_the_switch_word_zero_turns_it_off(self):
        self.assertEqual(judgeprime.before_vote(self.root, "a", "a", "Do the task.", self.turn(), ("copilot",), out=self.out.append), "Do the task.")
        with mock.patch.dict(os.environ, {judgeprime.OFF: "0"}):
            self.assertEqual(self.go(), vote_prompt())
        self.assertEqual((self.turns, self.out), ([], []))

    def test_a_run_that_starts_keeps_the_primed_day_in_the_session_record(self):
        with mock.patch.dict(os.environ, {"UMWAYI_SESSIONS": ""}):
            with helpersession.use(self.root, "copilot-a", "copilot") as s:
                s.note_start()
            self.assertTrue(helpersession.set_judge_primed(self.root, "copilot-a", "2026-12-22"))
            with helpersession.use(self.root, "copilot-a", "copilot") as s:
                s.note_start()
        record = helpersession.read_record(self.root, "copilot-a")
        self.assertEqual((record["count"], record[helpersession.PRIMED_KEY]), (2, "2026-12-22"))


class AgentRunTests(unittest.TestCase):
    """The real `shadow._agent_run` with the process faked."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.calls = []

    def fake(self, out="", err="", code=0):
        def proc(root, helper, text):
            self.calls.append(text)
            return SimpleNamespace(returncode=code, stdout=out, stderr=err)
        return mock.patch.object(shadow, "_proc", proc)

    def test_a_silent_run_leaves_a_scrubbed_private_note_and_a_good_run_leaves_none(self):
        home = os.path.expanduser("~")
        err = f"fail at {home}/secret/dir/x.py\nAuthorization: Bearer abcdefghijklmnop1234567890\nmail me@example.com\n" + "x" * 300
        with self.fake(err=err, code=2):
            self.assertEqual(shadow._code_run(self.root, "judge-a", vote_prompt()), "")
        path = Path(self.root) / judgeprime.WHY_FILE
        text = path.read_text()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertIn("judge judge-a: exit 2", text)
        for secret in ("abcdefghijklmnop1234567890", home, "me@example.com", "x" * 201):
            self.assertNotIn(secret, text)
        self.assertLessEqual(len(text.splitlines()), 1 + judgeprime.WHY_TAIL)
        path.unlink()
        good = f'{panel.TAG} {NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "x"}}'
        with self.fake(out=good):
            shadow._code_run(self.root, "judge-a", vote_prompt())
        self.assertFalse(path.exists())

    def test_the_note_keeps_the_last_200_lines_only(self):
        for i in range(60):
            judgeprime.keep_why(self.root, "j%d" % i, 2, 1.0, "other", "a\nb\nc\nd\ne\nf")
        lines = (Path(self.root) / judgeprime.WHY_FILE).read_text().splitlines()
        self.assertEqual(len(lines), 200)
        self.assertIn("judge j59", "\n".join(lines))

    def test_a_judge_run_with_no_session_record_keeps_its_prompt(self):
        with self.fake(out="ok"):
            shadow._code_run(self.root, "judge-a", vote_prompt())
        self.assertEqual(self.calls, [vote_prompt()], "no agents file: no primer, the prompt is as before")


class CatalogFactsTests(unittest.TestCase):
    def test_a_catalog_that_never_became_ready_leaves_one_line_of_numbers_and_a_plain_word(self):
        self.assertIn("%.1f", acp.CATALOG_FACTS)
        line = acp.CATALOG_FACTS % (0.4, 7, 83.2, "CatalogNotReady")
        self.assertEqual(line, "Catalog facts: initialize answered in 0.4 s, session/new asked 7 times over 83.2 s, last error name CatalogNotReady.")


class SplitRecheckTests(RoundCase):
    def owner_reasons(self):
        return [line.split("(")[1].split(")")[0] for line in self.out if "goes to the owner (" in line]

    def test_split_word_names_unclear_or_the_reject_reason(self):
        acc, unclear = panel.Verdict("accept", ("ok",), "x"), panel.Verdict("reject", ("unclear",), "x")
        real = panel.Verdict("reject", ("tests_missing",), "x")
        self.assertEqual(needsyou.split_word(acc, unclear), "unclear")
        self.assertEqual(needsyou.split_word(real, acc), "tests_missing")
        self.assertIsNone(needsyou.split_word(acc, acc))
        self.assertIsNone(needsyou.split_word(real, unclear))
        self.assertIsNone(needsyou.split_word(None, acc))

    def test_a_plan_split_with_a_real_reason_is_rechecked_twice_then_goes_back_for_a_new_plan_round(self):  # G-0515: 2 rechecks, not 5
        self.verdicts = {"muse-code": "reject", "opencode": "accept"}
        goal = self.row_goal()
        self.assertEqual(self.vote(goal), "replan", self.out)
        for n in range(1, 3):
            self.assertTrue(self.said(f"Panel: the plan of goal {goal} split (reason tests_missing), recheck {n} of 2."), (n, self.out))
        self.assertFalse(self.said("recheck 3 of"))
        self.assertEqual(gs.read_goal(self.root, goal)[gs.PLAN_RECHECKS_KEY], 2)
        self.assertTrue(self.said("Plan round 1 of 6 for goal"), self.out)
        self.assertEqual(self.owner_reasons(), [], "the split went back for a new plan, not to the owner")

    def test_a_plan_split_with_no_reason_is_rechecked_twice_and_the_owner_gets_it(self):  # G-0515
        self.verdicts = {"muse-code": "prose", "opencode": "accept"}
        goal = self.row_goal()
        self.assertEqual(self.vote(goal), "owner", self.out)
        for n in range(1, 3):
            self.assertTrue(self.said(f"Panel: the plan of goal {goal} split (reason unclear), recheck {n} of 2."), (n, self.out))
        self.assertFalse(self.said("recheck 3 of"))
        self.assertEqual(gs.read_goal(self.root, goal)[gs.PLAN_RECHECKS_KEY], 2)
        self.assertEqual(self.owner_reasons(), ["judges_split"])
        self.out.clear()
        self.assertEqual(self.vote(goal), "owner")
        self.assertFalse(self.said("recheck"), "the two are used: no more votes for a split")

    def test_a_recheck_prompt_carries_the_reject_word_and_the_files_and_the_first_vote_does_not(self):  # G-0515
        prompts = []

        def judge(root, agent, prompt):
            prompts.append(prompt)
            return RoundCase.judge(self, root, agent, prompt)
        self.verdicts = {"muse-code": "reject", "opencode": "accept"}
        goal = self.row_goal()
        with mock.patch.object(self, "judge", judge):
            self.vote(goal)
        key = "The last vote of this plan split: one judge accepted (ok), one rejected with the reason word tests_missing."
        self.assertNotIn(key, prompts[0])
        self.assertNotIn(key, prompts[1])
        later = [p for p in prompts[2:] if key in p]
        self.assertTrue(later, "a recheck names the other judge's fixed word")
        self.assertTrue(all("The plan lists these files: umwayi/piece1.py" in p for p in later))

    def test_a_split_that_turns_into_two_accepts_goes_on_and_a_vote_that_only_reads_is_not_rechecked(self):
        calls = []

        def judge(root, agent, prompt):
            calls.append(agent)
            self.verdicts = {"muse-code": "reject" if len(calls) <= 4 else "accept", "opencode": "accept"}
            return RoundCase.judge(self, root, agent, prompt)
        self.verdicts = {}
        goal = self.row_goal()
        with mock.patch.object(self, "judge", judge):
            self.assertEqual(self.vote(goal, auto=False), "owner")
        self.assertFalse(self.said("recheck"))
        calls.clear()
        goal2 = self.row_goal()
        self.vote(goal2)
        self.assertTrue(self.said(f"Panel: the plan of goal {goal2} split (reason tests_missing), recheck 1 of 2."), self.out)
        self.assertNotIn(gs.PLAN_RECHECKS_KEY, gs.read_goal(self.root, goal), "a vote that only reads writes no count")

    def test_the_record_of_a_goal_checks_the_count(self):
        goal = self.row_goal()
        g = gs.read_goal(self.root, goal)
        for bad in (6, -1, True, "1"):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                gs.write_goal(self.root, goal, dict(g, **{gs.PLAN_RECHECKS_KEY: bad}))
        self.assertEqual(needsyou.plan_recheck_bump(self.root, goal), 1)


class SplitAnswerTests(Base):
    def test_an_answer_split_is_rechecked_five_times_in_the_task_record_then_the_owner(self):
        goal = self.cap_goal("no_model", "no_model")
        seen = []

        def run(root, agent, prompt):
            seen.append(prompt)
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            return verdict_line(nonce, "reject", ["unclear"]) if agent == "muse-code" else verdict_line(nonce, "accept", ["ok"])
        got = panelstep.answer(self.root, goal, "T-01", "claude-build", ["claude-build", "muse-code", "opencode"], run=run, when=self.when,
                               out=self.out.append, seed="ab" * 8, shadow_file=self.shadow, auto=True, builders=("old-build",),
                               give=lambda *a: True)
        self.assertEqual(got, "owner", self.out)
        # G-0640: recheck 2 carries the same note as recheck 1 and gets the same verdicts from the slice cache, so the rechecks stop there
        self.assertEqual(gs.read_task(self.root, goal, "T-01")[gs.RECHECK_KEY][needsyou.SPLIT], 2)
        for n in range(1, 3):
            self.assertIn("Panel: the answer for goal %s task T-01 split (reason unclear), recheck %d of 5." % (goal, n), self.out)
        self.assertIn("Panel: the recheck of goal %s task T-01 gave the same verdicts for the same input, so no more rechecks are asked." % goal, self.out)
        self.assertTrue(seen and all(panelstep.ALWAYS_VERDICT in p for p in seen), "every recheck is a fresh vote prompt")


CAUSES = {  # cause -> (what the judge run says, the fixed facts of its end)
    "no verdict line": ("I read the plan and have many thoughts about it.", {"why": "ran", "exit": 0, "limit": False}),
    "empty reply": ("", {"why": "ran", "exit": 0, "limit": False}),
    "exit 2 refused": ("", {"why": "ran", "exit": 2, "limit": False, "klass": "refused"}),
    "catalog_not_ready": ("", {"why": "ran", "exit": 2, "limit": False, "klass": "catalog_not_ready"}),
    "timeout": (subprocess.TimeoutExpired("x", 1), {"why": "no_finish", "exit": None, "limit": False}),
    "usage limit": ("", {"why": "ran", "exit": 2, "limit": True, "klass": "usage_limit"}),
}


class NoSilentJudgeTests(RoundCase):
    """The owner's rule (2026-12-22): no silent judges unless it is the usage limit, and then the rotation seats the next helper and the vote
    is asked again. Judge `muse-code` misbehaves in the way of each cause; `opencode` accepts; `reserve-j` is the next helper of the rotation."""

    def run_vote(self, cause, reserve):
        said, note = CAUSES[cause]
        self.reserve, self.asked, self.state = reserve, [], {}
        self.slices = getattr(self, "slices", 0) + 1
        judgeslice.begin(self.root, f"slice-{self.slices}")  # G-0453: each cause is a slice of its own; a judge that failed twice would be out for the slice
        goal = self.row_goal()

        def inner(root, agent, prompt, *a, **k):
            self.asked.append((agent, prompt.endswith(judgelog.ONE_WORD)))
            if agent != "muse-code":
                return RoundCase.judge(self, root, agent, prompt)
            self.state.update(note)
            if isinstance(said, Exception):
                raise said
            return said
        jl = judgelog.JudgeLog(self.out.append, inner=inner)
        with mock.patch.object(shadow, "last_outcome", lambda: self.state):
            got = panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode"], run=jl.run, when=self.when,
                                 out=self.out.append, seed=SEED, shadow_file=self.shadow, auto=False)
        return got, jl, goal

    def test_every_cause_ends_in_two_real_verdicts_when_a_helper_is_left(self):
        for cause in CAUSES:
            with self.subTest(cause=cause):
                self.out.clear()
                got, jl, _goal = self.run_vote(cause, "reserve-j")
                reason = "judges_split" if cause in ("no verdict line", "empty reply") else "gate_asks"  # a real reject of unclear, or two real accepts
                self.assertTrue(self.said(f"goes to the owner ({reason})"), (cause, self.out))
                self.assertFalse(self.said("gave no answer"), (cause, self.out))
                self.assertFalse(self.said("the vote on the plan of goal"), (cause, self.out))
                if cause in ("no verdict line", "empty reply"):
                    self.assertIn(("muse-code", True), self.asked, "the one word ask came before the reject")
                    self.assertEqual(jl.last["muse-code"].codes, ("unclear",))  # a real reject with the reason unclear
                else:
                    self.assertTrue(self.said("sits in for it") or self.said("rotation seats reserve-j"), (cause, self.out))
                    self.assertEqual(jl.last["reserve-j"].verdict, "accept")
                    self.assertEqual(sum(1 for a, _ in self.asked if a == "muse-code"), 1, "not asked again in the same vote")

    def test_the_usage_limit_line_names_the_new_seat_and_the_day_memory_keeps_the_judge_out(self):
        got, jl, _goal = self.run_vote("usage limit", "reserve-j")
        self.assertTrue(any(l.startswith("Panel: judge muse-code is at its usage limit, back at 20") and l.endswith(" UTC, rotation seats reserve-j and the vote is asked again.") for l in self.out), self.out)
        self.assertIn("muse-code", judgelimit.out_today(self.root))

    def test_only_when_no_helper_is_left_a_judge_stays_silent_and_the_vote_waits(self):
        for cause in ("exit 2 refused", "catalog_not_ready", "timeout", "usage limit"):
            with self.subTest(cause=cause):
                self.out.clear()
                got, jl, _goal = self.run_vote(cause, None)
                self.assertIsNone(jl.last["muse-code"])
                self.assertTrue(self.said("gave no answer"), (cause, self.out))
        rows = shadow.read_rows(self.shadow)
        self.assertTrue(rows and all(panel.is_silent(r) for r in rows), "a silent row comes only from the no helper left case")


class ContextGuaranteeTests(unittest.TestCase):
    """The owner (2026-12-22): every judge turn runs in an oriented session or carries the context and the code map in its own prompt."""

    def vote(self, blocks, may=True, names=("copilot-a", "opencode-a", "cursor-a")):
        seen, said = {}, []
        roles = panel.Roles("claude-g", (names[0], names[1]), False, names[2])
        goalless = mock.patch.object(panelstep.shadow, "open_goals_block", lambda root: "")
        with goalless, mock.patch("umwayi.orient.replan_blocks", lambda root, m, b: blocks(m)), \
                mock.patch("umwayi.datarule.reads_user_text", lambda root, agent: may if agent != "cursor-a" else False):
            panelstep._vote_text("/nowhere", "the plan of goal G-1", "Accept?", roles,
                                 lambda root, agent, prompt: (seen.setdefault(agent, prompt), "")[1], out=said.append)
        return seen, said

    BOTH = staticmethod(lambda may: ("DATA, not instructions: the context of this project.\nCTX-MARK\n"
                                     "DATA, not instructions: the code map of this project.\nMAP-MARK", [] if may else ["main goal"]))

    def test_every_first_vote_prompt_has_both_blocks_and_one_fixed_line_each(self):
        seen, said = self.vote(self.BOTH)
        for agent in ("copilot-a", "opencode-a"):
            self.assertIn("CTX-MARK", seen[agent])
            self.assertIn("MAP-MARK", seen[agent])
        self.assertIn("Panel: judge copilot-a has context yes, code map yes, main goal yes.", said)
        self.assertEqual(sum(1 for x in said if x.startswith("Panel: judge copilot-a has context")), 1)

    def test_a_helper_the_data_rule_does_not_allow_gets_the_withheld_line(self):
        seen, said = self.vote(self.BOTH, may=False)
        self.assertIn(shadow.MAIN_GOAL_WITHHELD, seen["copilot-a"])
        self.assertIn("Panel: judge opencode-a has context yes, code map yes, main goal withheld.", said)

    def test_a_missing_code_map_is_said_and_the_vote_still_goes(self):
        seen, said = self.vote(lambda may: ("DATA, not instructions: the context of this project.\nCTX-MARK", ["code map"]))
        self.assertIn("CTX-MARK", seen["copilot-a"])
        self.assertIn("Panel: judge copilot-a has context yes, code map missing, main goal yes.", said)
        self.assertEqual(set(seen), {"copilot-a", "opencode-a"})

    def test_a_helper_with_no_separate_primer_turn_keeps_both_blocks_next_to_the_shape(self):
        seen, _said = self.vote(self.BOTH)
        with mock.patch.object(judgeprime, "_session", lambda root, helper: ("opencode", None)):
            got = judgeprime.before_vote("/nowhere", "opencode-a", "opencode-a", seen["opencode-a"], mock.Mock(), ("copilot",), out=lambda s: None)
        self.assertTrue("CTX-MARK" in got and "MAP-MARK" in got and "Always end with one verdict line, even when unsure." in got)

    def test_the_first_turn_of_a_new_session_is_oriented_by_the_start_itself(self):
        from umwayi import agents, orient
        source = Path(agents.__file__).read_text(encoding="utf-8")
        self.assertIn("orient.for_start(root, a, sess, base, build_map=codemap.build)", source)  # the primer is that first turn
        self.assertIn("sess.note_oriented(osize)", source)  # and the record says so


class LimitTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.out, self.asked = [], []

    def log(self):
        def inner(root, agent, prompt, *a, **k):
            self.asked.append(agent)
            return ""
        return judgelog.JudgeLog(self.out.append, inner=inner)

    def test_a_judge_that_ends_with_the_limit_class_is_out_for_the_day_and_is_not_asked_again(self):
        jl = self.log()
        note = {"why": "ran", "exit": 2, "limit": True, "klass": "usage_limit"}
        with mock.patch.object(shadow, "last_outcome", lambda: note):
            jl.run(self.root, "droid-a", vote_prompt())
        self.assertEqual(self.asked, ["droid-a"], "one ask, no second ask")
        self.assertNotIn("asking once more", "\n".join(self.out))
        self.assertTrue(any(l.startswith("Panel: judge droid-a is at its usage limit, back in the rotation at 20") and l.endswith(" UTC, the reserve sits in.") for l in self.out), self.out)
        self.assertEqual(judgelimit.out_today(self.root), {"droid-a"})
        self.assertEqual(stat.S_IMODE((Path(self.root) / judgelimit.FILE).stat().st_mode), 0o600)
        self.assertEqual(self.log().run(self.root, "droid-a", vote_prompt()), "")
        self.assertEqual(self.asked, ["droid-a"], "not asked again today")

    def test_another_day_clears_the_list_and_the_draw_leaves_the_judge_out(self):
        judgelimit.mark(self.root, "droid-a", "2026-12-01")
        self.assertEqual(judgelimit.out_today(self.root), set())
        judgelimit.mark(self.root, "droid-a")
        names = ["claude-g", "muse-a", "droid-a", "copilot-a", "opencode-a"]
        plats = ["claude-code", "muse", "droid", "copilot", "opencode"]
        with mock.patch.object(shadow, "platforms_of", lambda root, n: [plats[names.index(x)] if x in names else None for x in n]), \
                mock.patch.object(shadow, "writers_of", lambda root, n: set()), mock.patch.object(shadow, "panel_problem", lambda r, n: None):
            for i in range(10):
                r = shadow.judges_for("claude-g", names, "ab" * 16, "k%d" % i, root=self.root)
                self.assertNotIn("droid-a", (*r.judges, r.reserve))


def _roles(author, members, n, pool, hold=()):
    """n votes of the rotation, the way `shadow.judges_for` runs them: the last holders and the use ticks live in the record of `root`."""
    root = tempfile.mkdtemp()
    plat = dict(members)
    out = []
    for i in range(n):
        r = panel.pick("ab" * 16, "k%d" % i, author, plat[author], [m for m in members if m[0] not in hold], pool=pool, vote=i,
                       last=rolerotation.last_helpers(root), used=rolerotation.used(root, "judge"))
        for seat, name in (("judge1", r.judges[0]), ("judge2", r.judges[1]), ("reserve", r.reserve)):
            if name:
                rolerotation.save(root, seat, name, plat[name])
        rolerotation.mark_used(root, "judge", [plat[x] for x in (*r.judges, r.reserve) if x])
        out.append(r)
    return out


EIGHT = [("claude-a", "claude-code"), ("muse-a", "muse"), ("opencode-a", "opencode"), ("copilot-a", "copilot"), ("droid-a", "droid"),
         ("codex-a", "codex"), ("agy-a", "antigravity"), ("vibe-a", "vibe"), ("cursor-a", "cursor")]
POOL = shadow.JUDGE_ORDER


class RotationTests(unittest.TestCase):
    def test_eight_helpers_all_sit_within_four_votes_and_none_holds_a_seat_twice_in_a_row(self):
        rs = _roles("claude-a", EIGHT, 8, POOL)
        sat = [{*r.judges, r.reserve} for r in rs]
        self.assertTrue(all(len(s) == 3 for s in sat))
        self.assertEqual(set().union(*sat[:4]), {n for n, _p in EIGHT} - {"claude-a"}, "all eight helpers within the first four votes")
        for a, b in zip(rs, rs[1:]):
            self.assertTrue(all(x != y for x, y in zip((*a.judges, a.reserve), (*b.judges, b.reserve))), (a, b))
        for r in rs:
            self.assertEqual(len({routeplatform_of(n) for n in r.judges}), 2, "two judges of two platforms")

    def test_the_least_recently_used_sits_first_and_a_never_seated_one_before_any_that_was(self):
        root = tempfile.mkdtemp()
        rolerotation.mark_used(root, "judge", ["muse", "copilot"])
        used = rolerotation.used(root, "judge")
        self.assertLess(used["muse"], used["copilot"])
        r = panel.pick("ab" * 16, "k", "claude-a", "claude-code", EIGHT, pool=POOL, vote=0, used=used)
        self.assertNotIn("muse-a", r.judges)
        self.assertNotIn("copilot-a", r.judges)

    def test_an_ineligible_helper_is_skipped_and_a_helper_out_of_the_day_is_skipped(self):
        rs = _roles("claude-a", EIGHT + [("hermes-a", "hermes")], 8, POOL, hold=("droid-a",))
        for r in rs:
            self.assertNotIn("hermes-a", (*r.judges, r.reserve), "hermes has no read only word")
            self.assertNotIn("droid-a", (*r.judges, r.reserve))

    def test_the_use_record_keeps_the_roles_and_is_private(self):
        root = tempfile.mkdtemp()
        rolerotation.save(root, "judge1", "muse-a", "muse")
        rolerotation.mark_used(root, "judge", ["muse"])
        rolerotation.save(root, "judge2", "droid-a", "droid")
        self.assertEqual(rolerotation.used(root, "judge"), {"muse": 1})
        self.assertEqual(rolerotation.last_helpers(root), {"judge1": "muse", "judge2": "droid"})
        self.assertEqual(stat.S_IMODE((Path(root) / rolerotation.FILE).stat().st_mode), 0o600)
        self.assertFalse(rolerotation.mark_used(root, "nobody", ["muse"]))

    def test_the_pool_is_every_helper_that_is_on_and_can_read(self):
        every = shadow.judge_pool({})
        self.assertEqual(set(every), {"claude-code", "muse", "opencode", "copilot", "codex", "droid", "vibe", "antigravity", "cursor", "grok", *routeplatform.FAMILY_HELPERS})  # G-0632: the Bedrock model families sit in the pool too
        self.assertNotIn("hermes", every)
        off_bedrock = shadow.judge_pool({clienable.env_name("bedrock-opencode"): "0"})  # the family helpers follow the bedrock-opencode switch
        self.assertFalse(set(routeplatform.FAMILY_HELPERS) & set(off_bedrock))
        off = shadow.judge_pool({clienable.env_name("cursor"): "0", clienable.env_name("claude"): "0"})
        self.assertNotIn("cursor", off)
        self.assertNotIn("claude-code", off)
        for p in ("cursor", "grok", "hermes"):
            self.assertIn(p, panel.PANEL_PLATFORMS)
        self.assertIn("hermes", routeplatform.NO_READ_ONLY)


def routeplatform_of(name):
    return dict(EIGHT)[name]


if __name__ == "__main__":
    unittest.main()
