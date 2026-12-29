"""N-03 (guide G-0418 notes 2, 3 and 7). Made up judges and a stand-in for GitHub; no helper, no network.

Q-1888 (e2e51, pull request 599): both judges voted while the checks were pending, the vote was kept for the head, and the merge step read it
as a refusal with the checks green. A refusal or a split taken at pending is asked once more when the checks have ended.
Note 7: the line about a closed pull request is said once for each slice, not once for each pass.
Note 3: the code map lives under `.umwayi`, which git ignores, and the supervisor never stages it.
"""
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep, shadow
from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from tests.test_h06_blockers import Item2Refusal
from tests.test_panel import NAMES, NO, OK, SEED
from tests.test_panel_votes_kept import HEAD, OTHER, KeptCase
from umwayi import goalcommit, goalgit as gg, goalpacket as gp, panel

ROOT = Path(__file__).resolve().parent.parent


class ReaskTests(KeptCase):
    def merge(self, **kw):
        self.heads = [self.facts["head"], self.facts["head"]]
        return super().merge(votes_file=self.votes, **kw)

    def early(self):
        return shadow.judge_early(str(self.root), 7, "claude-code", NAMES, self.votes, run=self.judge,
                                  gh=lambda r, n: self.facts, out=self.said.append)

    def pending_refusal(self):
        self.facts["ci_green"] = None
        self.answers = {a: "reject" for a in NAMES}
        self.assertEqual(self.early(), panel.FIX)
        self.assertEqual(len(self.asked), 2)
        self.facts["ci_green"] = True
        self.ready()

    def test_a_refusal_taken_at_pending_is_asked_once_more_when_the_checks_end_green_and_then_it_merges(self):
        self.pending_refusal()
        self.answers = {a: "accept" for a in NAMES}  # the judges now see the passed checks
        self.assertEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual(len(self.asked), 4)  # the early vote (2) and exactly one re-ask (2)
        self.assertEqual(self.merges, [(7, HEAD)])
        self.assertEqual([s for s in self.said if "is asked again (head" in s],
                         [f"Panel: the checks of pull request #7 ended and the vote kept at pending checks is asked again (head {HEAD[:8]})"])
        self.assertFalse(any("was kept for this head" in s for s in self.said))
        rows = [json.loads(x) for x in self.votes.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r.get("ci_pending"), r.get("reask")) for r in rows], [(True, None), (None, 1)])

    def test_an_accept_taken_at_pending_stands(self):
        self.facts["ci_green"] = None
        self.assertEqual(self.early(), panel.MERGE)
        self.facts["ci_green"] = True
        self.ready()
        self.assertEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual(len(self.asked), 2)  # no re-ask
        self.assertTrue(any("was kept for this head" in s for s in self.said))

    def test_there_is_no_second_re_ask(self):
        self.pending_refusal()
        self.merge()
        self.assertEqual(len(self.asked), 4)
        self.assertNotEqual(self.merge()[0], panelstep.MERGED)
        self.merge()
        self.assertEqual(len(self.asked), 4)  # still the early vote and the one re-ask
        self.assertEqual(self.merges, [])
        self.assertFalse(shadow.reask_due(self.votes, 7, HEAD, NO, NO))

    def test_a_changed_head_is_a_fresh_vote_with_no_flag(self):
        self.pending_refusal()
        self.facts["head"] = OTHER
        self.answers = {a: "accept" for a in NAMES}
        self.merge()
        self.assertEqual(len(self.asked), 4)  # a new head is voted on as today
        row = json.loads(self.votes.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((row["head"], row.get("ci_pending"), row.get("reask")), (OTHER, None, None))
        self.assertFalse(any("is asked again (head" in s for s in self.said))

    def test_a_vote_taken_when_the_checks_have_ended_is_never_asked_again(self):
        self.ready()
        self.answers = {a: "reject" for a in NAMES}
        self.merge()
        self.merge()
        self.assertEqual(len(self.asked), 2)
        self.assertFalse(shadow.reask_due(self.votes, 7, HEAD, NO, NO))

    def test_a_row_of_the_old_shape_has_no_flag_and_stands(self):
        self.keep(NO, NO)
        self.assertFalse(shadow.reask_due(self.votes, 7, HEAD, NO, NO))
        self.assertFalse(shadow.reask_due(self.votes, 7, HEAD, None, NO))  # a silence has its own rule


class ReaskLineInTheShadowStep(KeptCase):
    """N-16 (guide G-0420 note 1): the shadow step (`shadow.judge`) asks again too, and it said no line, so the log did not show the re-ask."""

    def test_the_shadow_step_says_the_re_ask_once_for_the_head(self):
        self.facts["ci_green"] = None
        self.answers = {a: "reject" for a in NAMES}
        self.assertEqual(shadow.judge_early(str(self.root), 7, "claude-code", NAMES, self.votes, run=self.judge,
                                            gh=lambda r, n: self.facts, out=self.said.append), panel.FIX)
        self.facts["ci_green"] = True
        self.answers = {a: "accept" for a in NAMES}
        shadow.judge(str(self.root), 7, "claude-code", NAMES, self.shadow, run=self.judge, gh=lambda r, n: self.facts,
                     out=self.said.append, environ={}, votes_file=self.votes)
        line = f"Panel: the checks of pull request #7 ended and the vote kept at pending checks is asked again (head {HEAD[:8]})"
        self.assertEqual([s for s in self.said if "is asked again (head" in s], [line])
        self.assertEqual(len(self.asked), 4)
        shadow.judge(str(self.root), 7, "claude-code", NAMES, self.shadow, run=self.judge, gh=lambda r, n: self.facts,
                     out=self.said.append, environ={}, votes_file=self.votes)
        self.assertEqual(len([s for s in self.said if "is asked again (head" in s]), 1, "once per head")
        self.assertEqual(len(self.asked), 4)


class ClosedLineOncePerSlice(Item2Refusal):
    def test_the_closed_line_is_said_once_across_two_passes_of_a_slice(self):
        self.refuse(596, self.heads[596])
        d = self.make()
        for _ in range(2):  # two passes: the set of the pass is cleared at each, the slice's memory is not
            d.merge_judged(merge=self.merge_fn([], {597: ("merged", "agree")}), running=lambda r, n: False)
        self.assertEqual(len([x for x in self.said if "#595 is closed" in x]), 1, self.said)

    def test_a_new_slice_says_it_again(self):
        d = self.make()
        d.merge_judged(merge=self.merge_fn([], {597: ("merged", "agree")}), running=lambda r, n: False)
        d.__dict__.pop("_catch_said", None)  # what the start of a slice does
        d.merge_judged(merge=self.merge_fn([], {597: ("merged", "agree")}), running=lambda r, n: False)
        self.assertEqual(len([x for x in self.said if "#595 is closed" in x]), 2)


class CodeMapIgnored(FixCase):
    REL = ".umwayi/code-map.json"

    def test_the_code_map_path_is_under_dot_umwayi_git_ignores_it_and_the_loop_treats_it_as_noise(self):
        from umwayi import codemap
        rel = codemap.record_path(ROOT).relative_to(ROOT).as_posix()
        self.assertEqual(rel, self.REL)
        got = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT, check=False)
        self.assertEqual(got.returncode, 0, f"{rel} is not ignored by git")
        self.assertTrue(gg.is_noise(rel))

    def test_the_supervisor_commit_never_stages_the_code_map(self):
        goal = self.approved(n=1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "umwayi/other.py": "y = 1\n"})
        self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        wt = gg.worktree_path(gg.real_root(self.root), goal, T1)
        full = os.path.join(wt, *self.REL.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("{}\n")
        with open(os.path.join(wt, "umwayi", "real.py"), "w") as f:
            f.write("z = 1\n")
        before = rs.git(wt, "rev-parse", "HEAD").strip()
        self.assertTrue(goalcommit.commit_worktree(self.root, wt, gp.branch_name(goal, T1)))
        changed = rs.git(wt, "diff", "--name-only", before, "HEAD").split()
        self.assertEqual(changed, ["umwayi/real.py"])


if __name__ == "__main__":
    unittest.main()
