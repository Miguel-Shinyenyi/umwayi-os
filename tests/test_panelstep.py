"""deploy/panelstep.py (G-0256, plan part B): the draw, the merge step behind every condition and the gate, and the
votes on a plan and on an answer. Made up judges and a stand-in for GitHub: nothing here merges anything."""
import json
import unittest
from pathlib import Path

from deploy import judgeslice, panelstep, shadow
from tests.goal import runsupport as rs
from tests.test_panel import NAMES, SEED, fake_platforms, line
from umwayi import kill, logbook, panel

HEAD = "a" * 40
YES = ("  - id: {id}\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n    matchers:\n      type: {type}\n{more}")


class Case(rs.RunCase):
    def setUp(self):
        super().setUp()
        # G-0698: the fixture change is a test file, not docs only (a docs only change is never rejected tests_missing)
        self.facts = {"paths": ["tests/test_a.py"], "merged": False, "mergeable": True, "ci_green": True, "diff": "+ one added line\n"}
        self.heads = [HEAD, HEAD]
        self.merges, self.asked, self.posts, self.said, self.naps = [], [], [], [], 0
        self.answers = {}
        self.shadow = self.root.parent / "panel-shadow.jsonl"
        self.on_nap = None
        from unittest import mock
        p = mock.patch.object(shadow, "platforms_of", fake_platforms)
        p.start()
        self.addCleanup(p.stop)

    def allow(self, action="goal_merge", cls="tests"):
        more = f"      class: {cls}\n" if cls else ""
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(YES.format(id=f"{action}-{cls or 'any'}", type=action, more=more))

    def shadow_rows(self, n=20, cls="tests"):
        with open(self.shadow, "a", encoding="utf-8") as f:
            for i in range(1, n + 1):
                f.write(json.dumps(panel.shadow_row(1000 + i, cls, "merge", True)) + "\n")

    def judge(self, root, agent, prompt):
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        self.asked.append(agent)
        verdict = self.answers.get(agent, "accept")
        return line(nonce, verdict, ["ok"] if verdict == "accept" else ["tests_missing"], "x")

    def nap(self, seconds):
        self.naps += 1
        if self.on_nap:
            self.on_nap()

    def merge(self, **kw):
        args = dict(shadow_file=self.shadow, run=self.judge, gh=lambda r, n: self.facts,
                    head_of=lambda r, n: self.heads.pop(0) if self.heads else None,
                    do_merge=lambda r, n, h: self.merges.append((n, h)) or True, sleep=self.nap, veto_s=3, when=self.when,
                    out=self.said.append, environ={"NTFY_TOPIC": "t" * 20},
                    post=lambda u, d, h: self.posts.append(d.decode()) or 200, seed=SEED)
        args.update(kw)
        return panelstep.merge(self.root, 7, "claude-code", NAMES, "G-0001", "T-01", **args)

    def ready(self):
        self.allow()
        self.shadow_rows()


class MergeTests(Case):
    def test_everything_right_merges_once_at_the_judged_head_after_the_veto_window(self):
        self.ready()
        self.assertEqual(self.merge(), ("merged", "agree"))
        self.assertEqual(self.merges, [(7, HEAD)])
        self.assertEqual(self.naps, 3)
        self.assertEqual(sorted(self.asked), ["muse-code", "opencode"])  # the builder did not judge
        self.assertTrue(any("merges in 0 minutes unless you say stop" in p for p in self.posts))
        self.assertIn("goal_merge", self.logbook_text())

    def test_with_defer_the_veto_window_is_not_slept_through_and_finish_merges_after_it(self):
        # the owner, 2026-12-12: the driver sat 30 minutes in the window and did nothing else
        self.ready()
        self.assertEqual(self.merge(defer=True), (panelstep.WAITING, HEAD))
        self.assertEqual((self.merges, self.naps), ([], 0))                 # nothing merged yet, and nobody slept
        self.assertTrue(any("merges in" in p for p in self.posts))          # the owner was told the window opened
        self.assertTrue(any("Other work goes on meanwhile" in line for line in self.said))
        judged = len(self.asked)

        def finish(**kw):
            args = dict(gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD,
                        do_merge=lambda r, n, h: self.merges.append((n, h)) or True, out=self.said.append,
                        environ={"NTFY_TOPIC": "t" * 20}, post=lambda u, d, h: self.posts.append(d.decode()) or 200)
            args.update(kw)
            return panelstep.finish(self.root, 7, HEAD, **args)

        (self.root / panelstep.VETO_FILE).touch()
        self.assertEqual(finish(), ("not_merged", "owner_said_stop"))       # the owner's stop file still stops it
        (self.root / panelstep.VETO_FILE).unlink()
        self.assertEqual(finish(head_of=lambda r, n: "f" * 40), ("not_merged", "head_moved"))
        for change, word in (({"merged": True}, "already_merged"), ({"ci_green": False}, "not_green_now"),
                             ({"mergeable": False}, "not_green_now"), ({"paths": ["rules.yaml"]}, "never_list")):
            self.assertEqual(finish(gh=lambda r, n: dict(self.facts, **change)), ("not_merged", word), change)
        self.assertEqual(finish(gh=lambda r, n: None), ("not_merged", "unreadable"))
        self.assertEqual(finish(do_merge=lambda r, n, h: False), ("not_merged", "merge_failed"))
        self.assertEqual(self.merges, [])
        self.assertEqual(finish(), ("merged", "agree"))
        self.assertEqual(self.merges, [(7, HEAD)])                          # once, at the judged head
        self.assertEqual(len(self.asked), judged)                           # no judge was asked again

    def test_a_change_that_cannot_be_read_or_is_too_large_merges_nothing_and_asks_no_judge(self):
        for word, diff in (("unreadable", None), ("too_large", "+x\n" * (shadow.MAX_DIFF_CHARS // 3 + 1))):
            self.ready()
            self.facts["diff"] = diff
            self.assertEqual(self.merge(), ("not_merged", word), word)
            self.assertEqual((self.merges, self.asked), ([], []), word)

    def test_with_the_projects_number_0_no_rows_are_needed_and_every_other_condition_still_is(self):
        """The owner, 2026-12-12: `panel_after: 0`. Two accepts, green CI, the never list, the Yes rule and the veto
        window are all still asked for; only the count of shadow rows is not."""
        def go(**kw):
            self.heads = [HEAD, HEAD]
            return self.merge(**kw)

        self.assertEqual(go(needed=0), ("not_merged", "gate_asks"))  # no rows, and no Yes rule of the owner
        self.allow()
        self.assertEqual(go(), ("not_merged", "shadow_not_enough"))  # the default is still 20
        self.facts["ci_green"] = False
        self.assertEqual(go(needed=0)[0], "not_merged")
        self.facts["ci_green"] = True
        self.facts["paths"] = ["tests/test_a.py", "rules.yaml"]
        self.assertEqual(go(needed=0), ("not_merged", panel.never_delegated(self.facts["paths"])))
        self.assertTrue(panel.never_delegated(self.facts["paths"]))
        self.facts["paths"] = ["tests/test_a.py"]
        self.answers = {"muse-code": "reject"}
        self.assertEqual(go(needed=0)[0], "not_merged")
        self.answers = {}
        self.assertEqual(self.merges, [])
        self.assertEqual(go(needed=0), ("merged", "agree"))
        self.assertEqual(self.merges, [(7, HEAD)])
        self.assertIn("Panel vote on pull request #7 (merge step)", self.logbook_text())

    def test_each_thing_that_is_not_right_merges_nothing(self):
        cases = {
            "gate_asks": lambda: self.shadow_rows(),  # no Yes rule of the owner
            "shadow_not_enough": lambda: (self.allow(), self.shadow_rows(19)),
            "guard_list": lambda: (self.ready(), self.facts.update(paths=["tests/test_a.py", "rules.yaml"])),
            "ci_not_green": lambda: (self.ready(), self.facts.update(ci_green=False)),
            "conflict": lambda: (self.ready(), self.facts.update(mergeable=False)),
            "already_merged": lambda: (self.ready(), self.facts.update(merged=True)),
            "fix:tests_missing": lambda: (self.ready(), self.answers.update({"muse-code": "reject", "opencode": "reject"})),
            "tests_missing": lambda: (self.ready(), self.answers.update({"muse-code": "reject"})),  # a split, twice
            "head_moved": lambda: (self.ready(), self.heads.__setitem__(1, "b" * 40)),
            "unreadable": lambda: (self.ready(), self.heads.clear()),
            "kill_switch": lambda: (self.ready(), kill.turn_on(self.root, self.when)),
        }
        for word, arrange in cases.items():
            with self.subTest(word=word):
                self.tearDown_state()
                arrange()
                self.assertEqual(self.merge(), ("not_merged", word), self.said)
                self.assertEqual(self.merges, [])

    def tearDown_state(self):
        """A fresh root state for the next case of the loop above."""
        self.doCleanups()
        self.setUp()

    def test_green_ci_alone_merges_nothing_without_yes_veto_and_never_list(self):
        self.shadow_rows()
        self.facts["ci_green"] = True
        self.heads = [HEAD, HEAD]
        self.assertEqual(self.merge(), ("not_merged", "gate_asks"))
        self.assertEqual(self.merges, [])
        self.allow()
        (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.heads = [HEAD, HEAD]
        self.assertEqual(self.merge(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])

        def finish(**kw):
            args = dict(gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD,
                        do_merge=lambda r, n, h: self.merges.append((n, h)) or True, out=self.said.append,
                        environ={"NTFY_TOPIC": "t" * 20}, post=lambda u, d, h: self.posts.append(d.decode()) or 200)
            args.update(kw)
            return panelstep.finish(self.root, 7, HEAD, **args)

        self.assertEqual(finish(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])
        (self.root / panelstep.VETO_FILE).unlink()
        self.asked.clear()
        self.heads = [HEAD, HEAD]
        self.facts["paths"] = ["tests/test_a.py", "rules.yaml"]
        self.facts["ci_green"] = True
        result, _word = self.merge()
        self.assertEqual(result, "not_merged")
        self.assertEqual(self.merges, [])
        self.assertEqual(self.asked, [])
        self.assertEqual(finish(), ("not_merged", "never_list"))
        self.assertEqual(self.merges, [])

    def test_a_wrong_class_rule_the_owners_stop_a_failed_merge_and_a_builder_outside_the_panel(self):
        self.allow(cls="code")
        self.shadow_rows()
        self.assertEqual(self.merge(), ("not_merged", "gate_asks"))  # the Yes rule is for another class
        self.allow()
        self.on_nap = lambda: (self.root / panelstep.VETO_FILE).write_text("")
        self.assertEqual(self.merge(), ("not_merged", "owner_said_stop"))
        (self.root / panelstep.VETO_FILE).unlink()
        self.on_nap = None
        self.heads = [HEAD, HEAD]
        self.assertEqual(self.merge(do_merge=lambda r, n, h: False), ("not_merged", "merge_failed"))
        self.heads = [HEAD, HEAD]
        self.assertEqual(panelstep.merge(self.root, 7, "someone-else", NAMES, "G-0001", "T-01", shadow_file=self.shadow,
                                         run=self.judge, gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD,
                                         do_merge=lambda r, n, h: self.merges.append(1) or True, out=self.said.append),
                         ("not_merged", "not_three_agents"))
        self.assertEqual(self.merges, [])

    def test_two_rejects_start_one_fix_try_only_when_asked_and_only_for_a_task_in_review(self):
        from umwayi import goalrun as gr
        self.ready()
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        tries = []

        def run_fix(env, goal, task, ci_head=None):
            tries.append((goal, task, ci_head))
            return gr.Outcome(0, "in review", "checked", "in_review")

        self.assertEqual(self.merge(run_fix=run_fix)[1], "fix:tests_missing")  # not asked for: no try
        self.assertEqual(tries, [])
        goal = self.approved(1)
        self.heads = [HEAD, HEAD]
        self.assertEqual(panelstep.merge(self.root, 7, "claude-code", NAMES, goal, "T-01", shadow_file=self.shadow, run=self.judge,
                                         gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD, out=self.said.append,
                                         do_merge=lambda r, n, h: self.merges.append(1) or True, seed=SEED, start_fix=True,
                                         run_fix=run_fix)[1], "fix:tests_missing")
        self.assertEqual(tries, [])  # the task is queued, not in review: nothing starts
        self.assertTrue(any("did not start" in line for line in self.said))
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked", branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40)
        self.assertEqual(panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, self.said.append, run_fix), "in review")
        self.assertEqual(tries, [(goal, "T-01", HEAD)])
        self.assertEqual(self.merges, [])

    def in_review(self):
        goal = self.approved(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked", branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40)
        return goal

    def reject_events(self, goal):
        from umwayi import goallog
        from umwayi import goalstate as gs
        path = gs.events_path(self.root, goal, "T-01")
        events = goallog.read(path.read_bytes())[0] if path.exists() else []
        return [e["data"] for e in events if e["kind"] == goallog.PANEL_KIND]

    def fix_merge(self, goal, run_fix, **kw):
        self.heads = [HEAD, HEAD]
        return panelstep.merge(self.root, 7, "claude-code", NAMES, goal, "T-01", shadow_file=self.shadow, run=self.judge,
                               gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD, out=self.said.append,
                               do_merge=lambda r, n, h: self.merges.append(1) or True, seed=SEED, start_fix=True,
                               run_fix=run_fix, environ={"NTFY_TOPIC": "t" * 20},
                               post=lambda u, d, h: self.posts.append(d.decode()) or 200, **kw)

    def test_two_rejects_write_the_judges_words_and_each_judges_line_to_the_task_before_the_fix_try(self):
        from umwayi import goalfix
        from umwayi import goalrun as gr
        self.ready()
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        goal = self.in_review()
        seen = []

        def run_fix(env, g, t, ci_head=None):
            seen.append(goalfix.read_fix(self.root, g, t)["fix"])  # what the try's packet holds at its start
            return gr.Outcome(0, "in review", "checked", "in_review")

        waited = [{"codes": ["tests_missing"], "line": "x"}, {"codes": ["tests_missing"], "line": "x"}]
        self.assertEqual(self.fix_merge(goal, run_fix)[1], "fix:tests_missing")
        self.assertEqual([f.get("panel") for f in seen], [["tests_missing"]])
        self.assertEqual([f.get("panel_lines") for f in seen], [waited])
        self.assertEqual(self.reject_events(goal), [{"pr": 7, "head": HEAD, "codes": ["tests_missing"], "rejects": 2,
                                                     "lines": waited}])
        # a later start with no codes (the try could not start before) writes no second event and uses the first
        self.assertEqual(panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, self.said.append, run_fix), "in review")
        self.assertEqual((len(self.reject_events(goal)), seen[-1].get("panel")), (1, ["tests_missing"]))

    def test_a_fix_try_that_must_wait_for_a_build_still_leaves_the_judges_words_for_its_later_start(self):
        from umwayi import goalrun as gr
        self.ready()
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        goal = self.in_review()
        with gr.run_lock(self.root):  # a task is being built: the root is not free
            self.assertEqual(self.fix_merge(goal, None, fix_waits=True)[1], panelstep.FIX_WAITS + "tests_missing")
        waited = [{"codes": ["tests_missing"], "line": "x"}, {"codes": ["tests_missing"], "line": "x"}]
        self.assertEqual(self.reject_events(goal), [{"pr": 7, "head": HEAD, "codes": ["tests_missing"], "rejects": 2,
                                                     "lines": waited}])

    def test_a_fix_try_that_left_the_task_in_review_unfixed_is_blocked_and_waits_to_be_tried_again(self):
        from umwayi import goalrun as gr
        self.ready()
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        goal = self.in_review()

        def run_fix(env, g, t, ci_head=None):
            return gr.Outcome(2, "in review", "checked", "tool_blocked_by_rule")

        self.assertEqual(self.fix_merge(goal, run_fix)[1], "fix:tests_missing")
        self.assertTrue(any("ended as blocked" in line for line in self.said))
        self.assertEqual(self.fix_merge(goal, run_fix, fix_waits=True)[1], panelstep.FIX_WAITS + "tests_missing")

    def test_a_split_vote_starts_one_fix_try_with_the_words_of_the_judge_who_rejected_and_the_next_split_is_the_owners(self):
        from umwayi import goalrun as gr
        self.ready()
        self.answers = {"muse-code": "reject"}  # the other judge accepts, in both rounds
        goal = self.in_review()
        tries = []

        def run_fix(env, g, t, ci_head=None):
            tries.append(ci_head)
            return gr.Outcome(0, "in review", "checked", "in_review")

        self.assertEqual(self.merge()[1], "tests_missing")  # not asked to start a fix: the owner's, as before
        self.assertEqual((tries, len(self.posts)), ([], 1))
        self.assertEqual(self.fix_merge(goal, run_fix), (panelstep.REFUSED, "fix:tests_missing"))
        self.assertEqual(tries, [HEAD])
        self.assertEqual(self.reject_events(goal), [{"pr": 7, "head": HEAD, "codes": ["tests_missing"], "rejects": 1,
                                                     "lines": [{"codes": ["tests_missing"], "line": "x"}]}])
        self.assertEqual(len(self.posts), 1)  # the owner was not asked about the split that went to a fix
        self.assertTrue(any("the judges split on pull request #7 (tests_missing). A fix try" in line for line in self.said))
        self.assertEqual(self.fix_merge(goal, run_fix), (panelstep.REFUSED, "tests_missing"))  # a second split of this task
        self.assertEqual((tries, len(self.posts)), ([HEAD], 2))
        self.assertEqual(self.merges, [])

    def test_the_draw_prints_the_approve_line_for_a_person(self):
        roles = panelstep.draw(self.root, "G-0001", "T-01", NAMES, SEED, when=self.when, out=self.said.append)
        self.assertIn(f"umwayi goal approve G-0001 --builder {roles.builder} --tester {roles.judges[0]}", self.said[-1])

    def test_every_item_of_the_never_list_stops_the_merge_before_any_judge_is_asked(self):
        self.ready()
        for path in ("rules.yaml", "units.yaml", "agents.yaml", ".github/workflows/ci.yml", "umwayi/kill.py", "umwayi/budget.py",
                     "tools/merge_main.py", "deploy/safety.py", ".env", ".kiro/specs/umwayi-os/requirements.md"):
            self.asked.clear()
            self.heads = [HEAD, HEAD]
            self.facts["paths"] = ["tests/test_a.py", path]
            result, word = self.merge()
            self.assertEqual((result, self.merges, self.asked), ("not_merged", [], []), path)
            self.assertIsNotNone(word)

    def test_a_panel_of_one_helper_merges_nothing_and_asks_no_judge(self):
        self.ready()
        names = ["claude-code", "claude-two", "claude-three"]
        got = panelstep.merge(self.root, 7, "claude-code", names, "G-0001", "T-01", shadow_file=self.shadow, run=self.judge,
                              gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD, out=self.said.append,
                              do_merge=lambda r, n, h: self.merges.append(1) or True, seed=SEED)
        self.assertEqual((got, self.merges, self.asked), (("not_merged", "not_three_platforms"), [], []))
        for step in (lambda: panelstep.plan(self.root, "G-0001", "claude-code", names, run=self.judge, out=self.said.append),
                     lambda: panelstep.answer(self.root, "G-0001", "T-01", "claude-code", names, run=self.judge, out=self.said.append),
                     lambda: panelstep.draw(self.root, "G-0001", "T-01", names, SEED, when=self.when, out=self.said.append)):
            with self.assertRaises(panel.PanelError):
                step()
        self.assertEqual(self.asked, [])

    def test_the_merge_command_is_in_one_place_and_names_the_head(self):
        src = Path(panelstep.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count('"merge", str(number)'), 1)
        self.assertIn('"--match-head-commit", head', src)
        for word in ("--admin", "--auto", "--squash", "--delete-branch", "goal\", \"approve", "goal\", \"answer"):
            self.assertNotIn(word, src)


class DrawAndVoteTests(Case):
    def test_the_draw_writes_the_role_entry_and_starts_nothing(self):
        roles = panelstep.draw(self.root, "G-0001", "T-01", NAMES, SEED, when=self.when, out=self.said.append)
        self.assertEqual(roles, panel.draw(SEED, NAMES, "G-0001 T-01"))
        added = [e.added for e in logbook.read_checked(self.root) if e.source == panel.SOURCE]
        self.assertEqual(len(added), 1)
        self.assertIn(f"builder {roles.builder}", added[0])

    def test_a_plan_vote_never_approves_and_needs_the_gate_for_its_line(self):
        self.assertEqual(panelstep.plan(self.root, "G-0001", "claude-code", NAMES, run=self.judge, when=self.when,
                                        out=self.said.append, seed=SEED), "owner")  # two accepts, but no Yes rule
        self.allow("panel_approve", None)
        self.assertEqual(panelstep.plan(self.root, "G-0001", "claude-code", NAMES, run=self.judge, when=self.when,
                                        out=self.said.append, seed=SEED), "approve")
        self.assertIn("A person runs: umwayi goal approve G-0001", self.said[-1])
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        judgeslice.begin(self.root, "another-slice")  # G-0640: the same input is not asked again in one slice
        self.assertEqual(panelstep.plan(self.root, "G-0001", "claude-code", NAMES, run=self.judge, when=self.when,
                                        out=self.said.append, seed=SEED), "refuse")
        self.assertEqual(self.task_state_or_none(), None)  # no goal was made, approved or changed by any of it

    def task_state_or_none(self):
        from umwayi import goalstate as gs
        return gs.list_goals(self.root) or None

    def test_an_answer_vote_prints_the_line_for_a_person_or_goes_to_the_owner(self):
        self.allow("panel_answer", None)
        got = panelstep.answer(self.root, "G-0001", "T-02", "claude-code", NAMES, run=self.judge, when=self.when,
                               out=self.said.append, seed=SEED)
        self.assertEqual(got, "yes")
        self.assertIn("A person runs: umwayi goal answer G-0001 T-02 yes", self.said[-1])
        self.answers = {"muse-code": "reject"}
        judgeslice.begin(self.root, "another-slice")  # G-0640: the same input is not asked again in one slice
        got = panelstep.answer(self.root, "G-0001", "T-02", "claude-code", NAMES, run=self.judge, when=self.when,
                               out=self.said.append, seed=SEED, environ={"NTFY_TOPIC": "t" * 20},
                               post=lambda u, d, h: self.posts.append(d.decode()) or 200)
        self.assertEqual(got, "owner")
        self.assertTrue(any("waits for your answer" in p for p in self.posts))

    def test_the_commands(self):
        for bad in ([], ["merge"], ["draw", str(self.root), "G-0001", "T-01", "--panel", "a", "b"],
                    ["merge", str(self.root), "x", "--builder", "a", "--panel", *NAMES, "--goal", "G", "--task", "T"],
                    ["nope", str(self.root), "--panel", *NAMES], ["draw", str(self.root / "missing"), "G", "T", "--panel", *NAMES]):
            self.assertEqual(panelstep.main(bad, out=self.said.append), 64, bad)
        self.assertEqual(panelstep.main(["draw", str(self.root), "G-0001", "T-01", "--panel", *NAMES, "--seed", SEED],
                                        out=self.said.append), 0)


if __name__ == "__main__":
    unittest.main()
