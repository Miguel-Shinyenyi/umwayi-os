"""Fewer asks reach the owner, and each ask carries the line that answers it (the owner, 2026-12-14).

Seen live on 2026-12-14: of five decisions that waited for the owner, three should not have. A conflict row stayed
open for hours after its pull request was merged. Two tasks waited as `leftover` with nothing in the way but their own
branch, where yes was the only answer that made sense. And each notice said only that something waited: the owner
opened the log to find the line to type.

Five parts: the notice (deploy/notify.py), the conflict row of a settled task (umwayi/taskqueue.py, the close in
umwayi/goalrun.py), the leftover wait the panel may answer (umwayi/panel.py, deploy/panelstep.py), a job of the CI
that was cut off, which the loop reruns once (umwayi/goalci.py), and a judge that gives no answer, whose stand-in is
asked (deploy/shadow.py).
"""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import notify, panelstep, shadow
from tests.goal.test_goal_ci import PR, REPO, RUN, CiCase
from tests.test_panel import SEED
from tests.test_panelstep import Case as PanelCase
from tests.test_stale_rows_of_earlier_goals import StaleRowsTests
from umwayi import goalgit, panel, taskqueue

P = "Project self"


def state(tasks=None, plans=()):
    return SimpleNamespace(kill=False, owner_rows=(), tasks=dict(tasks or {}), plans=tuple(plans), pulls={}, spent_uu=0)


def texts(old, new):
    return [m.text for m in notify.events("self", "2026-12-14", old, new, 24000)]


class NoticeTests(unittest.TestCase):
    def test_a_task_that_needs_the_owner_carries_its_whole_line(self):
        out = texts(state(), state({("G-0191", "T-02"): "needs owner"}))
        self.assertEqual(out, [f"{P}: 1 task(s) needs you (G-0191 T-02). Paste: umwayi goal answer G-0191 T-02 yes"
                               " Write no in place of yes to refuse."])

    def test_two_tasks_carry_two_lines(self):
        out = texts(state(), state({("G-0191", "T-02"): "needs owner", ("G-0194", "T-02"): "needs owner"}))
        self.assertIn("Paste: umwayi goal answer G-0191 T-02 yes Next: umwayi goal answer G-0194 T-02 yes", out[0])

    def test_a_plan_carries_the_show_and_the_approve_line(self):
        out = texts(state(), state(plans=("G-0197",)))
        self.assertEqual(out, [f"{P}: 1 plan(s) wait for your approval (G-0197). Paste: umwayi goal show G-0197"
                               " Next: umwayi goal approve G-0197 --builder NAME --tester NAME"])

    def test_a_failed_or_stopped_task_carries_no_line(self):
        for word in ("failed", "stopped"):
            with self.subTest(word=word):
                out = texts(state(), state({("G-0001", "T-01"): word}))
                self.assertEqual(len(out), 1)
                self.assertNotIn("Paste", out[0])

    def test_every_notice_is_safe_text_within_the_limit_however_many_wait(self):
        many = {(f"G-{n:04d}", "T-01"): "needs owner" for n in range(1, 40)}
        out = texts(state(), state(many, plans=tuple(f"G-{n:04d}" for n in range(50, 90))))
        self.assertEqual(len(out), 2, "neither notice was dropped for its length")
        for text in out:
            self.assertTrue(notify.safe(text), text)
            self.assertLessEqual(len(text), notify.MAX_TEXT)
            self.assertIn("Paste: umwayi goal ", text)

    def test_lines_are_added_whole_and_in_order_until_one_does_not_fit(self):
        base = "x" * 250
        self.assertEqual(notify.with_lines(base, ["a" * 30, "b" * 30]), base + " Paste: " + "a" * 30)
        self.assertEqual(notify.with_lines(base, ["a" * 60, "b"]), base, "no later line jumps ahead of one that did not fit")
        self.assertEqual(notify.with_lines(base, []), base)
        self.assertEqual(notify.with_lines(base, None), base)

    def test_a_line_that_is_not_safe_text_is_left_out(self):
        for bad in ("cd /tmp", "a; b", "x\ny", 'say "hi"', "a|b", "$(x)", "`x`", ""):
            with self.subTest(bad=bad):
                self.assertEqual(notify.with_lines("Base.", [bad, "after"]), "Base.")

    def test_no_notice_holds_a_slash(self):
        out = texts(state(), state({("G-0191", "T-02"): "needs owner"}, plans=("G-0197",)))
        self.assertFalse(any("/" in t for t in out))


class ConflictRowTests(StaleRowsTests):
    """The real `goal start`: a guide that starts closes the conflict rows of tasks that are settled."""

    def conflict(self, task, number):
        return taskqueue.add_conflict(self.root, "G-0001", task, number, next(iter(taskqueue.CONFLICT_WHY)), self.when)[0].id

    def to_review(self, task):
        self.move(task, "running", "start")
        self.move(task, "in review", "checked")

    def test_the_row_of_a_merged_task_is_closed_and_the_row_of_an_open_one_stays(self):
        self.g_approved(tasks=2)
        for task in ("T-01", "T-02"):
            self.to_review(task)
        done, waits = self.conflict("T-01", 407), self.conflict("T-02", 410)
        self.move("T-01", "merged", "observed")
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual((self.status_of(done), self.status_of(waits)), ("closed", "open"))
        said = self.closes_of(done)
        self.assertEqual(len(said), 1)
        self.assertIn("task T-01 of goal G-0001 is merged", said[0].added + said[0].checked)

    def test_the_rows_are_found_by_their_whole_title_only(self):
        self.g_approved(tasks=1)
        row = self.conflict("T-01", 407)
        other = self.seed("Goal G-0001 task T-01: pull request #407 conflicts with main, says a person")
        task_row = self.seed("Goal G-0001 task T-01: pull request #407 conflicts with main", kind="task")
        found = [(r.id, g, t) for r, g, t in taskqueue.conflict_rows(self.root)]
        self.assertEqual(found, [(row, "G-0001", "T-01")])
        self.assertNotIn(other, [f[0] for f in found])
        self.assertNotIn(task_row, [f[0] for f in found])


class LeftoverAnswerTests(unittest.TestCase):
    def test_a_plain_leftover_wait_may_be_answered_once(self):
        self.assertTrue(panel.may_answer("leftover", None, 0, True))
        self.assertFalse(panel.may_answer("leftover", None, 1, True), "a second such wait goes to the owner")

    def test_a_leftover_wait_that_is_not_plain_goes_to_the_owner(self):
        for plain in (False, None, 1, "yes"):
            with self.subTest(plain=plain):
                self.assertFalse(panel.may_answer("leftover", None, 0, plain))
        self.assertFalse(panel.may_answer("leftover"))

    def test_the_other_reasons_are_as_before(self):
        for reason in ("busy", "stale"):
            self.assertTrue(panel.may_answer(reason))
            self.assertTrue(panel.may_answer(reason, None, 3, False))
        for reason in ("unclear", "config", "fix_cap", "dirty", "ask", None):
            with self.subTest(reason=reason):
                self.assertFalse(panel.may_answer(reason, None, 0, True), "plain opens nothing but leftover")

    def plain(self, found):
        with mock.patch.object(goalgit, "leftover", lambda root, goal, task: found):
            return panelstep.plain_leftover(".", "G-0191", "T-02")

    def test_only_the_tasks_own_branch_is_plain(self):
        self.assertTrue(self.plain([("task-branch", "umwayi/g-0191-t-02")]))
        self.assertTrue(self.plain([]))

    def test_anything_else_that_is_left_over_is_not_plain(self):
        for kind in ("folder", "registration", "unlisted", "cap", "other-task"):
            with self.subTest(kind=kind):
                self.assertFalse(self.plain([("task-branch", "umwayi/g-0191-t-02"), (kind, "x")]))

    def test_what_cannot_be_read_is_not_plain(self):
        def broken(root, goal, task):
            raise OSError("no")
        with mock.patch.object(goalgit, "leftover", broken):
            self.assertFalse(panelstep.plain_leftover(".", "G-0191", "T-02"))
        self.assertFalse(self.plain(None))
        self.assertFalse(self.plain([("task-branch",)]))


class CutOffJobTests(CiCase):
    """A job of the CI that was cut off is rerun once by the loop, and is not left to the owner (pull request 414)."""

    def cut_off(self, word="cancelled"):
        self.github.jobs = [("plan", "success"), ("node", word), ("result", "failure")]

    def test_a_cancelled_job_with_no_failed_shard_is_rerun_once(self):
        self.cut_off()
        self.look()
        self.assertEqual(self.github.made("rerun"), [["run", "rerun", str(RUN), "--failed", "--repo", REPO]])
        self.assertTrue(any("was cut off (cancelled or timed out)" in line for line in self.said), self.said)
        self.look()
        self.look(held=set())  # a restarted loop remembers nothing in memory
        self.assertEqual(len(self.github.made("rerun")), 1)
        self.assertEqual(self.children.started(), 0, "no fix try: nothing of the work failed")

    def test_a_timed_out_job_is_rerun_too(self):
        self.cut_off("timed_out")
        self.look()
        self.assertEqual(len(self.github.made("rerun")), 1)

    def test_a_job_that_is_cut_off_again_after_the_rerun_is_for_the_owner(self):
        self.cut_off()
        self.look()
        self.github.run = dict(self.github.run, attempt=2)
        self.look()
        self.assertEqual(len(self.github.made("rerun")), 1)
        self.assertTrue(any("failed outside the test shards" in line for line in self.said), self.said)
        self.assertEqual(self.children.started(), 0)

    def test_a_job_outside_the_shards_that_failed_is_still_for_the_owner(self):
        self.github.jobs = [("node", "failure"), ("result", "failure")]
        self.look()
        self.assertEqual(self.github.made("rerun"), [])
        self.assertTrue(any("failed outside the test shards" in line for line in self.said), self.said)

    def test_a_failed_shard_is_named_as_before(self):
        self.look()
        self.assertTrue(any(f"a shard of pull request #{PR} failed. Its failed jobs are rerun once." in line
                            for line in self.said), self.said)


class StandInTests(PanelCase):
    """A judge that gives no answer has a stand-in of its own helper, asked once (pull requests 410 and 412)."""

    PANEL = ["claude-guide", "claude-test", "muse-one", "muse-two"]
    HEAD = "c" * 40

    def setUp(self):
        super().setUp()
        self.silent = set()
        self.votes = shadow.votes_path(self.shadow)
        for patcher in (mock.patch.object(shadow, "panel_problem", lambda root, names: None),
                        mock.patch.object(shadow, "writers_of", lambda root, names: ())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_judge(self, root, agent, prompt):
        if getattr(self, "silent_first_muse", False) and agent.startswith("muse") and not self.silent:
            self.silent = {agent}
        if agent in self.silent:
            self.asked.append(agent)
            return ""
        return self.judge(root, agent, prompt)

    def vote(self, builder="claude-build"):
        return shadow.vote_at(self.root, 7, builder, self.PANEL, "+ one line\n", self.HEAD, self.votes, self.run_judge,
                              SEED)

    def test_the_stand_in_of_a_silent_judge_is_asked_and_the_vote_counts(self):
        # G-0710c (S1): the draw rotates by agent and is no longer a pure function of the seed, so a second draw before the vote would seat
        # others. The first Muse agent the vote asks is the silent one.
        self.silent_first_muse = True
        roles, first, second, _round, _seed, kept = self.vote()
        silent = self.asked[0]
        self.assertTrue(silent.startswith("muse"), self.asked)
        other = "muse-two" if silent == "muse-one" else "muse-one"
        self.assertFalse(kept)
        self.assertEqual(len({j.split('-')[0] for j in roles.judges}), 2, roles.judges)  # G-0712a: one Claude and one Muse judge, never two of one helper
        self.assertIn(other, roles.judges)
        self.assertNotIn(silent, roles.judges)
        self.assertTrue(isinstance(first, panel.Verdict) and isinstance(second, panel.Verdict))
        self.assertEqual(shadow.kept_says(self.votes, 7, self.HEAD), panel.MERGE, "the kept vote names who answered")
        self.assertEqual(self.asked.count(other), 1)

    def test_with_every_agent_of_that_helper_silent_the_vote_is_as_it_was(self):
        self.silent = {"muse-one", "muse-two"}
        _roles, first, second, _round, _seed, _kept = self.vote()
        self.assertEqual([isinstance(v, panel.Verdict) for v in (first, second)].count(False), 1)
        self.assertEqual(self.asked.count("muse-one") + self.asked.count("muse-two"), 2, "the stand-in was asked once")

    def test_two_judges_that_answer_ask_no_stand_in(self):
        self.vote()
        self.assertEqual(len(self.asked), 2)

    def test_two_silent_judges_ask_no_stand_in(self):
        self.silent = set(self.PANEL)
        self.vote()
        self.assertEqual(len(self.asked), 2, "no helper answers, as when the day's budget is spent")

    def test_the_stand_in_is_never_the_author_the_other_judge_or_an_agent_that_writes(self):
        roles = panel.Roles("muse-two", ("claude-guide", "muse-one"), True)
        self.assertIsNone(shadow.stand_in(self.root, "muse-two", self.PANEL, roles, "muse-one"), "only the author is left")
        self.assertEqual(shadow.stand_in(self.root, "muse-two", self.PANEL, roles, "claude-guide"), "claude-test")
        with mock.patch.object(shadow, "writers_of", lambda root, names: ("claude-test",)):
            self.assertIsNone(shadow.stand_in(self.root, "muse-two", self.PANEL, roles, "claude-guide"))
        self.assertIsNone(shadow.stand_in(self.root, "muse-two", self.PANEL, roles, "not-on-the-panel"))


# the base class is imported for its helpers; its own tests run in their own file
del StaleRowsTests, CiCase, PanelCase

if __name__ == "__main__":
    unittest.main()
