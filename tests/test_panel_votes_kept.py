"""One vote for one head (the owner, 2026-12-13: "a lot of unneeded waiting"). The judges read a pull request while its
checks still run, what they said is kept with the head they read, and the shadow step and the merge step read it there
and ask no judge again. Nothing is merged on a kept vote alone: the checks, the head and the owner's rule are read
again every time. Made up judges and a stand-in for GitHub."""
import dataclasses
import json
import unittest
from unittest import mock

from deploy import driver, panelstep, rootstate, shadow
from tests import test_deploy_driver as td
from tests import test_panelstep as tp
from tests.test_panel import NAMES, NO, OK, SEED
from umwayi import panel

HEAD, OTHER = "a" * 40, "b" * 40


class KeptCase(tp.Case):
    def setUp(self):
        super().setUp()
        self.facts["head"] = HEAD
        self.votes = shadow.votes_path(self.shadow)

    def keep(self, first=OK, second=OK, head=HEAD, round_n=1, names=NAMES):
        roles = shadow.judges_for("claude-code", names, SEED, "pr 7", root=self.root)
        self.assertTrue(shadow.keep_vote(self.votes, 7, head, SEED, roles, first, second, round_n))
        return roles

    def kept(self, head=HEAD, names=NAMES, builder="claude-code"):
        return shadow.kept_vote(self.votes, 7, head, builder, names, self.root)


class KeepTests(KeptCase):
    def test_a_kept_vote_is_read_back_at_its_head_with_the_same_judges(self):
        roles = self.keep(OK, NO, round_n=2)
        got = self.kept()
        self.assertEqual((got[0].judges, got[1], got[2], got[3], got[4]), (roles.judges, OK, NO, 2, SEED))
        self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.OWNER)

    def test_another_head_another_pull_request_or_no_file_is_no_kept_vote(self):
        self.keep()
        self.assertIsNone(self.kept(head=OTHER))
        self.assertIsNone(shadow.kept_vote(self.votes, 8, HEAD, "claude-code", NAMES, self.root))
        self.assertIsNone(shadow.kept_vote(None, 7, HEAD, "claude-code", NAMES, self.root))
        self.assertIsNone(shadow.kept_vote(self.votes, 7, None, "claude-code", NAMES, self.root))
        self.assertIsNone(shadow.kept_says(self.votes, 7, OTHER))

    def test_a_panel_or_an_author_that_changed_since_is_no_kept_vote(self):
        roles = self.keep()
        self.assertIsNone(self.kept(builder=roles.judges[0]))  # a judge of the kept vote would now be the author
        self.assertIsNone(self.kept(names=["claude-code", "muse-code", "opencode-2"]))

    def test_a_row_that_was_changed_by_hand_is_no_kept_vote_and_never_an_accept(self):
        self.keep()
        row = json.loads(self.votes.read_text(encoding="utf-8"))
        for change in ({"judges": ["x", "y"]}, {"round": 3}, {"votes": [row["votes"][0]]}, {"seed": 5}):
            self.votes.write_text(json.dumps({**row, **change}) + "\n", encoding="utf-8")
            self.assertIsNone(self.kept(), change)
        bad = [dict(row["votes"][0], verdict="accept", codes=["scope"]), row["votes"][1]]
        self.votes.write_text(json.dumps({**row, "votes": bad}) + "\n", encoding="utf-8")
        self.assertIsNone(self.kept()[1])  # a verdict that is not well formed is no verdict
        self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.OWNER)

    def test_a_head_that_is_not_a_commit_id_is_not_kept(self):
        roles = shadow.judges_for("claude-code", NAMES, SEED, "pr 7", root=self.root)
        self.assertFalse(shadow.keep_vote(self.votes, 7, "main", SEED, roles, OK, OK, 1))
        self.assertFalse(self.votes.exists())

    def test_the_newest_vote_at_a_head_is_the_one_read(self):
        self.keep(NO, NO)
        self.keep(OK, OK)
        self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.MERGE)


class EarlyTests(KeptCase):
    def early(self):
        return shadow.judge_early(str(self.root), 7, "claude-code", NAMES, self.votes, run=self.judge,
                                  gh=lambda r, n: self.facts, out=self.said.append)

    def test_the_judges_vote_while_the_checks_run_and_nothing_else_happens(self):
        self.facts["ci_green"] = None  # the checks still run
        self.assertEqual(self.early(), panel.MERGE)
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.MERGE)
        self.assertFalse(self.shadow.exists())  # no shadow row: that is the usual step's, after the checks
        self.assertEqual((self.merges, self.posts), ([], []))
        self.assertIn("Nothing was merged.", self.said[-1])

    def test_a_judge_that_gave_no_answer_is_said_plainly_and_is_not_a_disagreement(self):
        """Seen live on 2026-12-13 (pull requests 394 and 397): the day's budget was spent, no judge could start, and
        the line said "the judges do not agree"."""
        with mock.patch.object(shadow, "vote", lambda *a, **kw: (None, None, 1)):
            self.assertIsNone(self.early())
        self.assertIn("a judge gave no answer", self.said[-1])
        self.assertNotIn("do not agree", self.said[-1])

    def test_a_vote_with_no_answer_is_kept_for_its_day_only_and_the_judges_are_asked_again_on_another_day(self):
        with mock.patch.object(shadow, "vote", lambda *a, **kw: (None, OK, 1)):
            self.early()
        self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.OWNER)  # today: one try for a head
        self.assertIsNone(self.early())
        self.assertEqual(len(self.asked), 0)
        with mock.patch.object(shadow, "_today", lambda: "2099-01-01"):
            self.assertIsNone(shadow.kept_says(self.votes, 7, HEAD))
            self.assertIsNone(shadow.kept_vote(self.votes, 7, HEAD, "claude-code", NAMES, self.root))
            self.assertEqual(self.early(), panel.MERGE)  # the judges are asked again, and answer
        self.assertEqual(len(self.asked), 2)

    def test_a_row_with_no_answer_and_no_day_is_no_kept_vote(self):
        """The rows that were kept before this change have no day: they are read as not kept."""
        roles = shadow.judges_for("claude-code", NAMES, SEED, "pr 7", root=self.root)
        row = {"pr": 7, "head": HEAD, "seed": SEED, "round": 1, "builder": roles.builder, "judges": list(roles.judges),
               "same_helper": bool(roles.same_helper), "votes": panel.votes_of(roles, None, None)}
        self.votes.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.assertIsNone(shadow.kept_says(self.votes, 7, HEAD))
        self.assertIsNone(shadow.kept_vote(self.votes, 7, HEAD, "claude-code", NAMES, self.root))

    def test_a_full_vote_is_kept_on_every_day(self):
        self.early()
        with mock.patch.object(shadow, "_today", lambda: "2099-01-01"):
            self.assertEqual(shadow.kept_says(self.votes, 7, HEAD), panel.MERGE)

    def test_a_head_with_a_kept_vote_is_not_read_again(self):
        self.early()
        self.assertIsNone(self.early())
        self.assertEqual(len(self.asked), 2)

    def test_a_new_head_is_read_again(self):
        self.early()
        self.facts["head"] = OTHER
        self.answers = {a: "reject" for a in NAMES}
        self.assertEqual(self.early(), panel.FIX)
        self.assertEqual((shadow.kept_says(self.votes, 7, HEAD), shadow.kept_says(self.votes, 7, OTHER)), (panel.MERGE, panel.FIX))

    def test_a_pull_request_that_cannot_be_read_is_merged_or_is_too_large_asks_no_judge(self):
        for change in ({"head": None}, {"diff": None}, {"merged": True}, {"diff": "+x\n" * shadow.MAX_DIFF_CHARS}):
            self.facts.update(head=HEAD, diff="+ one added line\n", merged=False)
            self.facts.update(change)
            self.assertIsNone(self.early(), change)
        self.assertEqual(self.asked, [])


class MergeStepTests(KeptCase):
    def merge(self, **kw):
        return super().merge(votes_file=self.votes, **kw)

    def test_the_merge_step_reads_the_kept_vote_and_asks_no_judge(self):
        self.ready()
        self.keep(OK, OK)
        self.assertEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual((self.asked, self.merges), ([], [(7, HEAD)]))
        self.assertTrue(any("was kept for this head" in s for s in self.said))

    def test_two_kept_accepts_never_merge_while_the_checks_are_not_green(self):
        self.ready()
        self.keep(OK, OK)
        for ci in (None, False):
            self.facts["ci_green"] = ci
            self.heads = [HEAD, HEAD]
            self.assertNotEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual(self.merges, [])

    def test_two_kept_accepts_never_merge_without_the_owners_rule(self):
        self.shadow_rows()
        self.keep(OK, OK)
        self.assertNotEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual(self.merges, [])

    def test_a_vote_kept_at_another_head_is_not_used(self):
        self.ready()
        self.keep(OK, OK, head=OTHER)
        self.answers = {a: "reject" for a in NAMES}
        self.assertNotEqual(self.merge()[0], panelstep.MERGED)
        self.assertEqual((len(self.asked), self.merges), (2, []))

    def test_a_diff_read_at_another_head_than_the_one_to_merge_ends_head_moved_and_asks_no_judge(self):
        self.ready()
        self.keep(OK, OK)
        self.facts["head"] = OTHER  # the pull request moved between the two reads
        got = self.merge()
        self.assertNotEqual(got[0], panelstep.MERGED)
        self.assertEqual((len(self.asked), self.merges), (0, []))  # G-0718a: nothing is judged or merged
        self.assertIsNone(shadow.kept_says(self.votes, 7, OTHER))

    def test_the_merge_steps_own_vote_is_kept_for_the_next_look(self):
        self.ready()
        self.facts["ci_green"] = False
        self.merge()
        self.assertEqual((len(self.asked), shadow.kept_says(self.votes, 7, HEAD)), (2, panel.MERGE))
        self.heads = [HEAD, HEAD]
        self.merge()
        self.assertEqual(len(self.asked), 2)

    def test_without_a_votes_file_the_step_votes_as_before(self):
        self.ready()
        self.assertEqual(tp.Case.merge(self)[0], panelstep.MERGED)
        self.assertEqual(len(self.asked), 2)
        self.assertFalse(self.votes.exists())


class ShadowStepTests(KeptCase):
    def test_the_shadow_step_writes_its_row_from_the_kept_vote(self):
        self.keep(NO, NO)
        row = shadow.judge(str(self.root), 7, "claude-code", NAMES, self.shadow, run=self.judge, gh=lambda r, n: self.facts,
                           out=self.said.append, environ={}, votes_file=self.votes)
        self.assertEqual(self.asked, [])
        self.assertEqual((row["panel"], [v["verdict"] for v in row["votes"]]), (panel.FIX, ["reject", "reject"]))


class DriverTests(td.Case):
    def setUp(self):
        super().setUp()
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        ok = mock.patch.object(shadow, "platforms_of", lambda root, names: [table.get(n) for n in names])
        ok.start()
        self.addCleanup(ok.stop)
        self.project = dataclasses.replace(td.PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.pulls = {("G-0001", "T-01"): 7, ("G-0001", "T-02"): 9}
        self.read = []

    def early(self, root, number, builder, names, file, out=print):
        self.read.append(number)
        return panel.MERGE

    def go(self, what):
        d = self.driver(self.project)
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {k: "in review" for k in self.pulls}, (), dict(self.pulls))
        from umwayi import goalstate as gs
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"builder": "b"}):
            return what(d)

    def keep(self, number, first, second, head=HEAD):
        roles = panel.Roles("b", ("a", "c"))
        self.home.mkdir(parents=True, exist_ok=True)
        self.assertTrue(shadow.keep_vote(self.home / shadow.VOTES, number, head, SEED, roles, first, second, 1))

    def test_only_a_pull_request_whose_checks_still_run_is_read_early(self):
        self.ci_runs = {7}
        self.assertEqual(self.go(lambda d: d.vote_early(early=self.early)), 1)
        self.assertEqual(self.read, [7])

    def test_a_project_with_no_panel_reads_nothing_early(self):
        self.project = td.PROJECT
        self.ci_runs = {7, 9}
        self.assertEqual(self.go(lambda d: d.vote_early(early=self.early)), 0)
        self.assertEqual(self.read, [])

    def test_an_early_read_that_breaks_changes_nothing(self):
        self.ci_runs = {7}
        boom = mock.Mock(side_effect=RuntimeError("a judge broke"))
        self.assertEqual(self.go(lambda d: d.vote_early(early=boom)), 0)

    def test_kept_rejects_send_the_pull_request_to_the_merge_step_while_its_checks_run(self):
        self.ci_runs = {7, 9}
        self.keep(7, NO, NO)
        self.keep(9, OK, OK)
        asked = []
        with mock.patch.object(panelstep, "_gh_head", lambda root, number: HEAD):
            n = self.go(lambda d: d.merge_judged(merge=lambda root, number, *a, **kw: asked.append((number, kw.get("votes_file")))
                                                 or (panelstep.REFUSED, "tests_missing")))
        self.assertEqual(asked, [(7, self.home / shadow.VOTES)])  # 9 has two accepts: it waits for its checks
        self.assertEqual(n, 1)

    def test_kept_rejects_at_an_older_head_send_nothing(self):
        self.ci_runs = {7}
        self.keep(7, NO, NO, head=OTHER)
        asked = []
        with mock.patch.object(panelstep, "_gh_head", lambda root, number: HEAD):
            self.go(lambda d: d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number)))
        self.assertEqual(asked, [])

    def test_a_pull_request_whose_checks_run_is_panel_work_until_it_has_a_vote_at_its_head(self):
        self.ci_runs = {7, 9}
        with mock.patch.object(panelstep, "_gh_head", lambda root, number: HEAD):
            self.assertTrue(self.go(lambda d: d.panel_work()))
            self.keep(7, OK, OK)
            self.keep(9, OK, OK)
            self.assertFalse(self.go(lambda d: d.panel_work()))

    def test_the_review_steps_read_early_first(self):
        d = self.driver(self.project)
        steps = []
        with mock.patch.object(d, "vote_early", lambda: steps.append("early")), \
                mock.patch.object(d, "judge_new", lambda: steps.append("judge")), \
                mock.patch.object(d, "merge_judged", lambda: steps.append("merge")), \
                mock.patch.object(d, "vote_waiting", lambda: steps.append("waiting")):
            d.review_steps()
        self.assertEqual(steps, ["early", "judge", "merge", "waiting"])


if __name__ == "__main__":
    unittest.main()
