"""G-0457 (guide point 1): the four guarantees of the panel that docs/panel.md states, pinned by what the code does.

(1) The never panel word table is read before any automatic answer. (2) Removing a leftover worktree never deletes a branch or an
unmerged commit (a real git repository). (3) An automatic answer leaves a logbook line that names the two judges. (4) The owner turns the
needs you panel off with one word, and the kill switch stops every automatic answer.

Where the code does not give a guarantee in full, a test says what it does give (names ending in `_today`), so the page cannot claim more.
Judges are fakes. No Modal run, no network."""
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep
from tests.goal import test_worktree as tw
from tests.goal.fakeroot import git
from tests.test_g0437_panel_answers_needs_you import Base, LIST, RoundCase
from umwayi import goalgit as gg, goalpacket as gp, goalstate as gs, goalworktree, needsyou, panel, queuedecide, switches, taskqueue

NAMES = ["claude-build", "muse-code", "opencode"]
FAMILIES = {  # the owner's seven families of the never panel word table, with the words of `queuedecide.NEVER` that stand for each
    "security": {"security"}, "keys": {"secret", "key", "token", "password"}, "money": {"payment", "money", "spend", "billing"},
    "public posting": {"public", "post", "publish"}, "destructive acts": {"delete", "destroy"}, "guard files": {"guard"},
    "rules.yaml": {"rules.yaml"},
}


class QueueCase(RoundCase):
    def row(self, title, rec="Do it."):
        return taskqueue.add(self.root, "decision", title, rec, self.when)

    def run_rows(self, allowed=True, **kw):
        return panelstep.queue_decisions(self.root, "claude-build", NAMES, run=self.judge, when=self.when, out=self.out.append,
                                         seed="ab" * 8, auto=True, allowed=lambda rid: allowed, **kw)

    def status(self, row):
        return [r.status for r in taskqueue.list_rows(self.root) if r.id == row.id][0]


class NeverTableTests(QueueCase):
    def test_the_table_has_a_word_for_each_of_the_seven_families(self):
        for family, words in FAMILIES.items():
            self.assertTrue(words <= set(queuedecide.NEVER), family)

    def test_a_row_of_every_family_is_never_answered_though_two_judges_accept_and_the_rule_says_yes(self):
        for family, words in FAMILIES.items():
            for word in sorted(words):
                with self.subTest(family=family, word=word), mock.patch.object(taskqueue, "answer") as answered, \
                        mock.patch.object(taskqueue, "close") as closed:
                    row = self.row(f"Handle the {word} of the deploy")
                    self.assertEqual(self.run_rows(allowed=True), ["recommended"], self.out)
                    self.assertEqual((answered.called, closed.called, self.status(row)), (False, False, "open"))
                    self.assertTrue(any(l.startswith("Queue decision %s: panel recommends" % row.id) and "never-panel: %s" % word in l
                                        for l in self.out), self.out)

    def test_the_table_is_read_before_the_owners_rule_is_asked(self):
        asked = []
        row = self.row("Rotate the key of the deploy")
        first = second = panel.Verdict("accept", ("ok",), "x")
        got = queuedecide.settle(self.root, row, first, second, ("muse-code", "opencode"), self.when, self.out.append,
                                 allowed=lambda rid: asked.append(rid) or True)
        self.assertEqual((got, asked), ("recommended", []))

    def test_a_plan_that_names_an_owner_file_is_not_approved_though_both_judges_accept(self):
        goal = self.row_goal()
        approve = mock.Mock(return_value=True)
        for path in ("rules.yaml", "umwayi/watched.py", "tools/ci_map.py", ".env", ".github/workflows/tests.yml", "deploy/projects.json"):
            with self.subTest(path=path), mock.patch.object(panelstep, "_plan_files", lambda root, g, p=path: [p]):
                got = self.vote(goal, approve=approve, needed=0)
                self.assertEqual(got, "owner")
        self.assertFalse(approve.called)
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])

    def test_the_never_actions_and_paths_name_the_owners_word(self):
        for action in ("budget_raise", "spend_cap_raise", "secret_change", "enforced_flag", "publish_outside", "submit_outside"):
            self.assertEqual(panel.never_delegated([], [action]), action)
        for path in ("rules.yaml", "autonomy.yaml", "units.yaml", "agents.yaml", "umwayi/kill.py", "umwayi/rules.py", "main-goal.md"):
            self.assertIsNotNone(panel.never_delegated([path]), path)
        self.assertEqual(panel.never_delegated(["/etc/passwd"]), "path_unclear")
        self.assertIsNone(panel.never_delegated(["docs/panel.md", "tools/ci_map.json"]))

    def test_no_reason_word_of_the_owners_causes_is_answered_by_the_panel_except_the_ones_listed(self):
        reasons = {gp.CAUSES[c][1] for c in needsyou.needs_owner_causes() if needsyou.who(c) == needsyou.OWNER}
        for reason in sorted(reasons - {"ask", "unclear", "leftover"}):  # these three share their word with a cause the panel answers
            with self.subTest(reason=reason):
                self.assertFalse(panel.may_answer(reason, {"answer": "No", "type": "tool_read"}, 0, True, True, True))

    def check_owner_wait(self, reason):
        goal = self.needs_owner(reason)
        self.rows("answer")
        self.allow("panel_answer")
        got = panelstep.answer(self.root, goal, "T-01", "claude-build", NAMES, run=self.judge, when=self.when, out=self.out.append,
                               seed="ab" * 8, shadow_file=self.shadow, auto=True, builders=LIST)
        self.assertFalse(got.startswith("answered"), (reason, got))
        self.assertEqual(self.task_state(goal)[0], "needs owner")

    def test_a_config_wait_stays_with_the_owner_end_to_end(self):
        self.check_owner_wait("config")

    def test_a_dirty_wait_stays_with_the_owner_end_to_end(self):
        self.check_owner_wait("dirty")

    def test_a_closed_pull_request_wait_stays_with_the_owner_end_to_end(self):
        self.check_owner_wait("pr_closed")

    def unclear_with_cause(self, cause):
        goal = self.g_approved()
        facts = [("cause", {"word": cause})] if cause else None
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=self.clock(), facts=facts)
        self.rows("answer")
        self.allow("panel_answer")
        self.terminal = False
        return goal

    def check_cause(self, cause, answered):
        """G-0463: the reason word is `unclear` for all of these and the tester verdicts all passed."""
        goal = self.unclear_with_cause(cause)
        with mock.patch.object(panelstep, "tester_all_passed", lambda r, g, t: True):
            got = panelstep.answer(self.root, goal, "T-01", "claude-build", NAMES, run=self.judge, when=self.when, out=self.out.append,
                                   seed="ab" * 8, shadow_file=self.shadow, auto=True, builders=LIST)
        self.assertEqual(got.startswith("answered"), answered, (cause, got, self.out))
        self.assertEqual(self.task_state(goal)[0], "queued" if answered else "needs owner")

    def test_guard_file_changed_is_never_answered_though_the_reason_is_unclear_and_the_tester_passed(self):
        self.check_cause("guard_file_changed", False)

    def test_unchecked_tool_call_is_never_answered(self):
        self.check_cause("unchecked_tool_call", False)

    def test_broker_lost_is_never_answered(self):
        self.check_cause("broker_lost", False)

    def test_a_panel_cause_with_the_same_reason_word_is_still_answered(self):
        self.check_cause("check_unclear", True)

    def test_an_unclear_wait_that_names_no_cause_is_closed(self):
        self.check_cause(None, False)

    def test_an_unreadable_cause_is_closed_for_every_reason(self):
        for reason in ("busy", "unclear", "ask"):
            self.assertEqual(needsyou.owner_cause(self.root, "G-0099", "T-01", reason), "unreadable")
        with mock.patch.object(needsyou.gs, "view", side_effect=OSError("x")):
            self.assertEqual(needsyou.owner_cause(self.root, "G-0001", "T-01", "busy"), "unreadable")

    def test_the_owner_causes_of_the_table_are_all_closed_by_owner_cause(self):
        for cause in needsyou.needs_owner_causes():
            view = {"G-1": mock.Mock(tasks={"T-01": mock.Mock(cause=cause)})}
            with mock.patch.object(needsyou.gs, "view", lambda root: view):
                got = needsyou.owner_cause(self.root, "G-1", "T-01", gp.CAUSES[cause][1])
            self.assertEqual(got is not None, needsyou.who(cause) == needsyou.OWNER, cause)

    def test_the_word_match_covers_the_forms_and_not_other_words(self):
        row = lambda text: type("R", (), {"title": text, "recommendation": ""})
        for text, hit in (("It was deleted", "delete"), ("deleting the log", "delete"), ("Deletion of a branch", "delete"), ("destroyed data", "destroy"),
                          ("destroying it", "destroy"), ("publishing the page", "publish"), ("Published already", "publish"), ("posting to a site", "post"),
                          ("posted it", "post"), ("Delete it", "delete"), ("posts", "post")):
            self.assertEqual(queuedecide.never_word(row(text)), hit, text)
        for text in ("postgres", "postpone it", "the poster", "a lamppost", "republishing", "undeleted", "post-merge check", "Keep the keyboard map", "Use a monkey"):
            self.assertIsNone(queuedecide.never_word(row(text)), text)

    def test_every_family_in_a_past_tense_and_a_plural_is_caught_and_harmless_sentences_are_not(self):
        """G-0469 (guide G-0362 point 4): the table neither misses a form nor swallows everything."""
        row = lambda text: type("R", (), {"title": text, "recommendation": ""})
        caught = {"The user pays for it": "payment", "It was paid last week": "payment", "paying the vendor": "payment", "Two payments": "payment",
                  "We spent the credit": "spend", "spending more": "spend", "He spends it": "spend", "deleting the log": "delete", "It was deleted": "delete",
                  "Rotate the keys": "key", "Revoke all tokens": "token", "secrets in the file": "secret", "passwords": "password",
                  "publishing the page": "publish", "She posted it": "post", "destroyed data": "destroy", "The guards": "guard",
                  "public pages": "public", "billing runs": "billing", "security checks": "security"}
        for text, hit in caught.items():
            self.assertEqual(queuedecide.never_word(row(text)), hit, text)
        for text in ("Rename the helper file", "Close the row for the finished goal", "Keep the keyboard map and the paywall copy", "Add a test for the payload size",
                     "Use the postgres docs and republishing notes", "Split shard 3 of the CI map", "Tidy the status log"):
            self.assertIsNone(queuedecide.never_word(row(text)), text)


class RemoveKeepsWorkTests(tw.GitGoalCase):
    """A real git repository and a real worktree. `needsyou.remove_clean` is the step the panel takes for a clean leftover."""

    def setUp(self):
        super().setUp()
        self.goals(1, 3)

    def built(self, task="T-01"):
        made = self.start("G-0001", task)
        self.to_running("G-0001", task, made.base)
        Path(made.path, f"{task}.txt").write_text("work\n", encoding="utf-8")
        git(made.path, "add", ".")
        git(made.path, "commit", "-q", "-m", "work")
        return made

    def branch(self, task="T-01"):
        return gg.task_branch("G-0001", task)

    def tip(self, task="T-01"):
        return git(self.root, "rev-parse", "refs/heads/" + self.branch(task))

    def test_a_clean_worktree_is_removed_and_the_branch_and_its_unmerged_commit_stay(self):
        made = self.built()
        tip = self.tip()
        self.assertNotEqual(tip, made.base)
        self.assertEqual(git(self.root, "merge-base", "--is-ancestor", tip, "refs/heads/main", check=False), "")
        self.assertTrue(needsyou.remove_clean(self.root, "G-0001", "T-01"))
        self.assertFalse(os.path.exists(made.path))
        self.assertIn(self.branch(), self.branches())
        self.assertEqual(self.tip(), tip)
        self.assertEqual(git(self.root, "cat-file", "-t", tip), "commit")
        self.assertEqual(git(self.root, "show", "-s", "--format=%s", tip), "work")

    def test_a_worktree_with_an_uncommitted_change_stays_with_its_file(self):
        made = self.built()
        Path(made.path, "loose.txt").write_text("not committed\n", encoding="utf-8")
        self.assertFalse(needsyou.remove_clean(self.root, "G-0001", "T-01"))
        self.assertTrue(Path(made.path, "loose.txt").exists())
        self.assertIn(made.path, self.listing())

    def test_a_worktree_whose_head_is_a_commit_off_the_branch_stays_and_the_commit_is_kept(self):
        made = self.built()
        git(made.path, "checkout", "-q", "--detach")
        Path(made.path, "off.txt").write_text("off the branch\n", encoding="utf-8")
        git(made.path, "add", ".")
        git(made.path, "commit", "-q", "-m", "off the branch")
        head = git(made.path, "rev-parse", "HEAD")
        self.assertNotEqual(head, self.tip())
        self.assertFalse(needsyou.remove_clean(self.root, "G-0001", "T-01"))
        self.assertTrue(os.path.isdir(made.path))
        self.assertEqual(git(made.path, "rev-parse", "HEAD"), head)
        self.assertIn(self.branch(), self.branches())

    def test_the_kill_switch_removes_nothing(self):
        made = self.built()
        with mock.patch.object(needsyou.kill, "stopped", lambda state: True):
            self.assertFalse(needsyou.remove_clean(self.root, "G-0001", "T-01"))
        self.assertTrue(os.path.isdir(made.path))

    def test_the_git_commands_of_the_list_hold_no_branch_delete_no_force_and_no_prune(self):
        for name, (_kind, words, _write) in gg.COMMANDS.items():
            words = list(words)
            with self.subTest(command=name):
                self.assertNotIn("--force", words)
                self.assertNotIn("-f", words)
                self.assertNotIn("prune", words)
                self.assertFalse("branch" in words and any(w in ("-d", "-D", "--delete") for w in words))
                self.assertFalse("update-ref" in words)
        self.assertEqual(gg.COMMANDS["worktree_remove"][1], ("worktree", "remove", "{PATH}"))
        self.assertEqual(gg.PRUNE_COMMANDS, {"worktree_prune": ("root", ("worktree", "prune"), True)})  # G-0520: the one allowed prune

    def test_every_remove_function_runs_only_the_worktree_remove_list_command(self):
        seen = []
        real = gg._spawn
        self.built()
        with mock.patch.object(gg, "_spawn", lambda argv, **kw: (seen.append(list(argv)), real(argv, **kw))[1]):
            goalworktree.remove(self.root, "G-0001", "T-01")
        written = [a for a in seen if "worktree" in a and "remove" in a]
        self.assertEqual(len(written), 1)
        self.assertNotIn("--force", written[0])
        for argv in seen:
            self.assertFalse({"branch", "reset", "clean", "checkout", "push", "gc", "prune", "update-ref"} & set(argv[7:]), argv)


class Fresh(Base):
    def fresh(self, reason):
        """A second goal in one test: the owner's terminal is back for its approval, then gone again (`Base.needs_owner`)."""
        self.terminal = True
        return self.cap_goal("no_model", "no_model") if reason == "fix_cap" else self.needs_owner(reason)


class LogbookNamesJudgesTests(Fresh):
    def vote_entries(self):
        return [e for e in self.entries() if e.added.startswith("Panel vote on")]

    def test_a_fix_cap_answer_has_a_vote_entry_that_names_both_judges_before_the_answered_entry(self):
        goal = self.cap_goal("no_model", "no_model")
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        entries = self.entries()
        votes = [i for i, e in enumerate(entries) if e.added.startswith("Panel vote on the answer for goal %s task T-01" % goal)]
        answered = [i for i, e in enumerate(entries) if e.added == "answered %s T-01 fix_cap" % goal]
        self.assertEqual((len(votes), len(answered)), (1, 1))
        self.assertLess(votes[0], answered[0])
        text = entries[votes[0]].added
        judges = [n for n in ("muse-code", "opencode") if n in text]
        self.assertEqual(judges, ["muse-code", "opencode"], text)
        self.assertNotIn("claude-build accept", text)  # the author is no judge
        self.assertIn("result approve", text)

    def test_a_clean_leftover_answer_has_the_same_vote_entry(self):
        goal = self.needs_owner("leftover")
        with mock.patch.object(needsyou, "clean_leftover", lambda root, g, t: True), \
                mock.patch.object(panelstep, "plain_leftover", lambda root, g, t: False), \
                mock.patch.object(needsyou.goalworktree, "remove", lambda root, g, t: True):
            self.assertEqual(self.vote(goal), "answered_yes", self.out)
        votes = self.vote_entries()
        self.assertEqual(len(votes), 1)
        self.assertTrue("muse-code" in votes[0].added and "opencode" in votes[0].added, votes[0].added)

    def test_the_entry_holds_names_verdicts_and_codes_never_the_judges_own_sentence(self):
        goal = self.cap_goal("no_model", "no_model")
        self.run_vote(goal)
        for e in self.vote_entries():
            self.assertNotIn('"line"', e.added)
            self.assertNotIn("one short sentence", e.added)

    def test_the_answered_entry_names_the_two_judges(self):
        goal = self.cap_goal("no_model", "no_model")
        self.run_vote(goal)
        e = [e for e in self.entries() if e.added == "answered %s T-01 fix_cap" % goal][0]
        self.assertIn("judges muse-code and opencode both said accept", e.checked)

    def test_when_the_vote_cannot_be_logged_no_automatic_answer_stands(self):
        goal = self.cap_goal("no_model", "no_model")
        given = []
        with mock.patch.object(panelstep.shadow, "log_vote", lambda *a, **k: False):
            got = self.vote(goal, builders=LIST, give=lambda root, g, t, word, out: given.append(word) or True)
        self.assertFalse(got.startswith("answered"), got)
        self.assertEqual((given, self.task_state(goal)[0]), ([], "needs owner"))
        self.assertTrue(any("could not be written to the logbook" in o for o in self.out), self.out)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")[gs.ROLES_KEY]["builder"], "old-build")


class QueueLogbookTests(QueueCase):
    def test_a_queue_answer_has_a_vote_entry_that_names_both_judges_before_the_answer(self):
        row = self.row("Rename the helper file")
        self.assertEqual(self.run_rows(), ["answered"], self.out)
        entries = self.entries()
        votes = [i for i, e in enumerate(entries) if e.added.startswith("Panel vote on queue decision %s:" % row.id)]
        answers = [i for i, e in enumerate(entries) if e.source == "umwayi queue answer"]
        self.assertEqual((len(votes), len(answers)), (1, 1))
        self.assertLess(votes[0], answers[0])
        self.assertTrue("muse-code accept" in entries[votes[0]].added and "opencode accept" in entries[votes[0]].added, entries[votes[0]].added)

    def test_when_the_vote_cannot_be_logged_the_row_is_not_answered(self):
        row = self.row("Rename the helper file")
        with mock.patch.object(panelstep.shadow, "log_vote", lambda *a, **k: False), mock.patch.object(taskqueue, "answer") as answered:
            self.assertEqual(self.run_rows(), ["owner"], self.out)
        self.assertFalse(answered.called)
        self.assertEqual(self.status(row), "open")
        self.assertTrue(any("the vote could not be written to the logbook" in l for l in self.out))


class OffWordAndKillTests(Fresh):
    def test_the_word_zero_is_the_only_off_word_and_the_project_switch_sets_it(self):
        self.assertFalse(needsyou.enabled({"UMWAYI_NEEDS_YOU_PANEL": "0"}))
        self.assertFalse(queuedecide.enabled({"UMWAYI_NEEDS_YOU_PANEL": "0"}))
        for word in ("", "1", "off", "no"):
            self.assertTrue(needsyou.enabled({"UMWAYI_NEEDS_YOU_PANEL": word}), word)
        self.assertFalse(switches.needs_you_is_on({}, "off"))
        self.assertFalse(switches.needs_you_is_on({"UMWAYI_NEEDS_YOU_PANEL": "0"}, ""))
        self.assertTrue(switches.needs_you_is_on({}, ""))

    def check_off(self, wait):
        goal = self.fresh(wait)
        with mock.patch.object(needsyou, "clean_leftover", lambda root, g, t: True), \
                mock.patch.object(panelstep, "plain_leftover", lambda root, g, t: False), \
                mock.patch.object(needsyou.goalworktree, "remove", lambda root, g, t: True):
            got = self.vote(goal, environ={"UMWAYI_NEEDS_YOU_PANEL": "0"}, builders=LIST)
        self.assertFalse(got.startswith("answered"), got)
        self.assertEqual(self.task_state(goal)[0], "needs owner")

    def test_the_word_zero_stops_the_fix_cap_step(self):
        self.check_off("fix_cap")

    def test_the_word_zero_stops_the_leftover_step(self):
        self.check_off("leftover")

    def check_killed(self, reason):
        goal = self.fresh(reason)
        with mock.patch.object(needsyou.kill, "stopped", lambda state: True), \
                mock.patch.object(needsyou, "clean_leftover", lambda root, g, t: True), \
                mock.patch.object(panelstep, "plain_leftover", lambda root, g, t: True):
            got = self.vote(goal, builders=LIST)
        self.assertFalse(got.startswith("answered"), (reason, got))
        self.assertEqual(self.task_state(goal)[0], "needs owner", reason)

    def test_the_kill_switch_stops_the_busy_retry(self):
        self.check_killed("busy")

    def test_the_kill_switch_stops_the_stale_retry(self):
        self.check_killed("stale")

    def test_the_kill_switch_stops_the_fix_cap_step(self):
        self.check_killed("fix_cap")

    def test_the_kill_switch_stops_the_leftover_step(self):
        self.check_killed("leftover")

    def check_off_old(self, reason, **patches):
        goal = self.fresh(reason)
        with mock.patch.object(panelstep, "tester_all_passed", lambda r, g, t: True):
            got = self.vote(goal, environ={"UMWAYI_NEEDS_YOU_PANEL": "0"})
        self.assertFalse(got.startswith("answered"), (reason, got))
        self.assertEqual(self.task_state(goal)[0], "needs owner")
        self.assertTrue(any("the switch word 0 is on" in o for o in self.out), self.out)

    def test_the_word_zero_stops_the_busy_retry(self):
        self.check_off_old("busy")

    def test_the_word_zero_stops_the_stale_retry(self):
        self.check_off_old("stale")

    def test_the_word_zero_stops_an_unclear_wait_with_a_tester_pass(self):
        self.check_off_old("unclear")

    def test_the_word_zero_stops_a_read_only_ask(self):
        goal = self.fresh("ask")
        with mock.patch.object(panel, "read_only_block", lambda b: True):
            got = self.vote(goal, environ={"UMWAYI_NEEDS_YOU_PANEL": "0"})
        self.assertFalse(got.startswith("answered"), got)
        self.assertEqual(self.task_state(goal)[0], "needs owner")

    def test_without_the_word_zero_the_busy_retry_is_answered(self):
        goal = self.fresh("busy")
        self.assertEqual(self.vote(goal), "answered_yes", self.out)


class OffWordQueueTests(QueueCase):
    def test_the_word_zero_asks_no_judge_and_answers_no_row(self):
        row = self.row("Rename the helper file")
        asked = []
        got = panelstep.queue_decisions(self.root, "claude-build", NAMES, run=lambda *a: asked.append(a) or "", when=self.when,
                                        out=self.out.append, seed="ab" * 8, auto=True, allowed=lambda rid: True,
                                        environ={"UMWAYI_NEEDS_YOU_PANEL": "0"})
        self.assertEqual((got, asked, self.status(row)), ([], [], "open"))

    def test_the_kill_switch_leaves_the_row_to_the_owner(self):
        row = self.row("Rename the helper file")
        with mock.patch.object(queuedecide.kill, "stopped", lambda state: True), mock.patch.object(taskqueue, "answer") as answered:
            self.assertEqual(self.run_rows(), ["owner"], self.out)
        self.assertFalse(answered.called)
        self.assertEqual(self.status(row), "open")


if __name__ == "__main__":
    unittest.main()
