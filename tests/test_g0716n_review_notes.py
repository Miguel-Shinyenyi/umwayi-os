"""G-0716n: the review notes of the guide row G-0409 (PR 581). Real functions, scratch roots, fake helpers, no network.
Each class names the note it pins. The companions of the tests that PR 581 loosened run the real release of uncounted tries (no mock)."""
from __future__ import annotations

import json
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import driver
from tests.goal import cmdsupport as cs
from tests import test_g0715l_pool as poolcase
from tests.goal import test_goal_loop as tl
from tests.goal import test_goal_loop_all as ta
from tests.goal import test_loop_keeps_ready as keeps
from umwayi import budget, goalloop, pool, rulesdiff, units
from umwayi import goalrun as gr
from umwayi import goalstate as gs

MICROS = units.MICROS_PER_UU


class Guarded(unittest.TestCase):
    """A hang is a failure, not a stuck run: the guard ends a test after 90 seconds."""

    def setUp(self):
        super().setUp()
        signal.signal(signal.SIGALRM, lambda *_a: (_ for _ in ()).throw(AssertionError("the test ran over 90 seconds")))
        signal.alarm(90)
        self.addCleanup(signal.alarm, 0)


class FreeRestartsUnmocked(keeps.ReadyCase, Guarded):
    """Note 1: the loose twin of `test_a_task_that_fails_and_ends_the_loop_starts_no_planning` switched the release of uncounted tries off. This one
    leaves it on. Pinned: the first loop run ends 2 and plans nothing; the next run starts the fix try, which ends as a free restart (the fake
    task has no branch) and its key is given back exactly 3 times (RELEASE_MAX), then the lane goes on and ends 0; no run plans.
    n58: since Q-1942 (n49) the back-off of a free restart is a not-before time of the task, not a sleep of the lane, so the nap of the loop must move the
    fake clock, as a real nap does; with a frozen clock the loop waits for ever and ends after one release."""

    def nap(self, seconds):
        super().nap(seconds)
        self.clock.advance(max(seconds, 60))  # long enough for the longest back-off of the three free restarts (10, 20, 40 s)

    def test_a_failed_task_with_free_restarts_plans_nothing_and_releases_exactly_three_times(self):
        self.ending = "failed"
        goal = self.g_ready(1)
        self.task_row()
        self.assertEqual(self.run_loop(goal), 2, self.text() if hasattr(self, "text") else self.err)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_loop(goal, passes=6), 0)  # n58: each free restart now needs one waiting pass for its back-off, so six passes and not four
        released = [x for x in self.out + self.err if "so its key is released" in x]
        self.assertEqual(len(released), goalloop.RELEASE_MAX, released)
        for n in range(1, goalloop.RELEASE_MAX + 1):
            self.assertIn(f"({n} of {goalloop.RELEASE_MAX})", released[n - 1])
        self.assertEqual(self.calls, [], "no planning call went out in either run")


class HaltLineUnmocked(ta.AllCase, Guarded):
    """Note 1: twin of `test_the_halted_line_names_only_the_goal_and_says_the_others_go_on` with the release left on. Pinned: the halt line is said
    exactly once for the goal (it says the fix try starts by itself and no later task starts before it ends, as the mocked twin does), and the free restarts of the fake task (no branch) are each said as not counted and are bounded by RELEASE_MAX.
    n58: the nap moves the fake clock (see FreeRestartsUnmocked), so the back-off of Q-1942 can pass."""

    def nap(self, seconds):
        super().nap(seconds)
        self.clock.advance(max(seconds, 60))  # long enough for the longest back-off of the three free restarts (10, 20, 40 s)

    def test_the_halt_line_is_said_once_while_the_fake_task_restarts_free(self):
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "scope")
        self.loop_all()
        lines = [x for x in self.out if "is halted" in x]
        self.assertEqual(len(lines), 1, self.out)
        # n58: since Q-1942 (n49) a free restart does not count and its back-off holds the task, not the lane. The task still has its fix try 1 of 3 due, so the
        # line says that it starts by itself (it did say "Nothing more starts" when the lane slept inside the try and the key was held at the line).
        self.assertIn(f"Its fix try 1 of 3 starts by itself; no later task of goal {goal} starts before it ends, and the other goals go on.", lines[0])
        released = [x for x in self.out + self.err if "so its key is released" in x]
        self.assertLessEqual(len(released), goalloop.RELEASE_MAX, released)


class TaskFaultResumeLine(tl.LoopCase, Guarded):
    """Note 6: each odd task exit that goes back to the queue says its cause word and the resume count, before the line of the task fault."""

    def setUp(self):
        super().setUp()
        self.calls = 0

    def fake_supervise(self, env, goal):
        task = gr.next_queued(self.root, goal)
        if task is None:
            return gr.Outcome(0, "in review", "checked", "waiting")
        self.calls += 1
        self.started.append((goal, task))
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())
        return gr.Outcome(2, "running", "", "unlogged")  # every run ends with no end state and no record

    def test_each_resume_is_said_with_its_cause_and_the_fourth_exit_is_a_stop(self):
        goal = self.g_ready(1)
        with mock.patch.object(goalloop, "TASK_FAULT_WAIT_S", 0, create=True):
            self.loop(goal, passes=8)
        lines = [x for x in self.out if "was resumed (odd exit" in x]
        want = [f"Loop: goal {goal} task T-01 was resumed (odd exit, cause unlogged), resume {n} of 3." for n in (1, 2, 3)]
        self.assertEqual([x.split(" (lane")[0].split(" [")[0] for x in lines][:3], want, self.out)
        self.assertEqual(len(lines), 3, "the fourth odd exit is a stop, not a resume")
        text = "\n".join(self.out)
        first = text.index("resume 1 of 3")
        self.assertLess(first, text.index("ended in a way the loop did not expect"), "the resume line comes before the task fault line")
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "stopped")


class PoolForget(unittest.TestCase):
    """Note 5: `pool.forget` deletes only the four umwayi session files of the named pool agent."""

    def test_it_never_touches_a_login_the_logbook_or_another_agents_files(self):
        root = Path(tempfile.mkdtemp(prefix="g716n"))
        self.addCleanup(shutil.rmtree, root, True)
        sess = root / ".umwayi" / "sessions"
        sess.mkdir(parents=True)
        mine = [sess / ("pool-x" + t) for t in (".json", ".stale", ".lock", ".ledger.json")]
        keep = [sess / "pool-xy.json", sess / "other.json", sess / "pool-x.login", sess / "pool-x.credentials.json", sess / "auth.json"]
        for extra in (root / ".umwayi" / "opencode" / "auth.json", root / ".umwayi" / "claude" / ".credentials.json",
                      root / ".umwayi" / "pool.json", root / "LOGBOOK.md", root / "agents.yaml", root / ".umwayi" / "credentials"):
            extra.parent.mkdir(parents=True, exist_ok=True)
            keep.append(extra)
        for f in mine + keep:
            f.write_text("planted\n", encoding="utf-8")
        pool.forget(root, "pool-x")
        self.assertEqual([f.exists() for f in mine], [False] * 4)
        self.assertEqual([f for f in keep if not f.exists()], [], "a login, the logbook or another file was deleted")
        for bad in ("../../LOGBOOK", "..", "a/b", "", "Pool-X", None, "pool-x\x00"):  # a name that is no pool name reaches no delete
            pool.forget(root, bad)
        self.assertEqual([f for f in keep if not f.exists()], [])
        (root / "x.json").write_text("planted\n", encoding="utf-8")
        pool.forget(root, "../../x")
        self.assertTrue((root / "x.json").exists())


def _led(settled):
    led = budget.Ledger()
    for run, (agent, uu) in settled.items():
        led.reserves[run] = budget.Reserve(run, agent, "opencode", 600 * MICROS, "2026-12-27")
        led.settles[run] = budget.Settle(run, agent, "opencode", "measured", uu * MICROS, (), (0, 0, 0, 0), 1, 0)
    return led


class PoolEndLine(unittest.TestCase):
    """Note 3: `Pool: spun up N, discarded M, UU spent U` in the slice end lines, every slice."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g716np"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_the_uu_of_pool_agents_only_from_this_slice(self):
        pool.write(self.root, {"agents": {"oc-judge1": {"template": "oc"}}, "seq": {}, "slice": "s", "ups": 1, "downs": 1, "born": ["oc-judge2"]})
        led = _led({"a" * 16: ("oc-judge1", 7), "b" * 16: ("oc-judge2", 5), "c" * 16: ("base-agent", 100), "d" * 16: ("oc-judge1", 40)})
        self.assertEqual(pool.spent_uu(self.root, led, before=frozenset({"d" * 16})), 12)  # 7 + 5: the discarded one counts, the base agent does not
        self.assertEqual(pool.spent_uu(self.root, _led({})), 0)
        self.assertEqual(pool.spent_uu(self.root / "nowhere", led), 0)

    def test_the_driver_line_has_the_counts_and_the_uu_and_stands_in_the_end_lines(self):
        pool.write(self.root, {"agents": {}, "seq": {}, "slice": "s", "ups": 2, "downs": 1, "born": ["oc-judge1"]})
        led = _led({"a" * 16: ("oc-judge1", 9)})
        said = []
        fake = NS(root=self.root, p=NS(id="p"), out=said.append, mono=lambda: 10, _slice_from_mono=0, _end_said=False, _pool_ups=2, _pool_downs=1, ask_clock_mark=lambda *a, **k: None,
                  _ids_before=frozenset())
        fake.pool_end_line = lambda: driver.Driver.pool_end_line(fake)
        fake.spent_line = lambda minutes: "Slice spent: 1 runs."
        fake.top_cost_line = lambda: "Top 1 cost: x."
        fake.run_table_lines = lambda: []
        fake.slice_end_lines = lambda: ["Votes: 0 judge runs for 0 asks in 0 votes."]
        with mock.patch.object(budget, "read_ledger", return_value=led):
            driver.Driver.say_end_lines(fake)
        self.assertIn("Project p: Pool: spun up 2, discarded 1, UU spent 9", said)
        self.assertLess(said.index("Project p: Pool: spun up 2, discarded 1, UU spent 9"), said.index("Project p: Votes: 0 judge runs for 0 asks in 0 votes."))

    def test_a_slice_with_no_pool_says_zero(self):
        fake = NS(root=self.root, _ids_before=frozenset())
        with mock.patch.object(budget, "read_ledger", return_value=_led({})):
            self.assertEqual(driver.Driver.pool_end_line(fake), "Pool: spun up 0, discarded 0, UU spent 0")


OWNER = """rules:
  - id: no-money
    title: Never move money
    text: SECRET TEXT ONE
    verdict: no
  - id: only-mine
    title: Only in my copy
    text: SECRET TEXT TWO
    verdict: yes
  - id: only-mine-too
    text: SECRET TEXT THREE
    verdict: yes
"""
TEMPLATE = """rules:
  - id: no-money
    title: Never move money
    verdict: no
  - id: template-only
    title: Only in the template
    verdict: no
"""


class RulesOnlyInOwnerCopy(unittest.TestCase):
    """Note 4: the rule ids that exist only in the owner copy of rules.yaml, and the boot line after the seed."""

    def test_the_ids_and_titles_come_out_and_no_rule_text(self):
        self.assertEqual(rulesdiff.only_in_owner(OWNER, TEMPLATE), [("only-mine", "Only in my copy"), ("only-mine-too", "")])
        self.assertEqual(rulesdiff.boot_line(OWNER, TEMPLATE), "Rules: 3 rules, 2 only in the owner copy")
        self.assertNotIn("SECRET", rulesdiff.boot_line(OWNER, TEMPLATE))
        self.assertEqual(rulesdiff.boot_line(OWNER, OWNER), "Rules: 3 rules, 0 only in the owner copy")
        self.assertIn("could not be read", rulesdiff.boot_line(OWNER, None))
        self.assertEqual(rulesdiff.boot_line("", TEMPLATE), "Rules: 0 rules, 0 only in the owner copy")

    def test_the_repo_template_has_a_known_set_and_a_missing_file_is_empty(self):
        self.assertEqual(rulesdiff.read_text("/nonexistent/rules.yaml"), "")
        root = Path(__file__).resolve().parents[1]
        self.assertIn("no-money", rulesdiff.rule_titles(rulesdiff.read_text(root / "rules.yaml")))

    def test_the_driver_says_the_line_after_the_seed_from_the_root_file_and_the_git_template(self):
        root = Path(tempfile.mkdtemp(prefix="g716nr"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "rules.yaml").write_text(OWNER, encoding="utf-8")
        said = []
        git_calls = []

        def git(where, *args):
            git_calls.append(args)
            return NS(returncode=0, stdout=TEMPLATE)
        fake = NS(root=root, p=NS(id="p"), out=said.append, git=git)
        driver.Driver.rules_line(fake)
        self.assertEqual(said, ["Project p: Rules: 3 rules, 2 only in the owner copy"])
        self.assertEqual(git_calls, [("show", "HEAD:rules.yaml")])
        said.clear()
        fake.git = lambda where, *args: NS(returncode=128, stdout="")
        driver.Driver.rules_line(fake)
        self.assertIn("could not be read", said[0])


class BornNamesStay(poolcase.Case):
    """Note 3: a spun up name is kept in the pool file after it is discarded, so its UU is still counted."""

    def test_a_discarded_name_stays_in_born(self):
        up = self.run_pass("s1")["up"]
        self.assertTrue(up)
        self.assertEqual(pool.read(self.root)["born"], sorted(up))
        st = pool.read(self.root)
        for n in up:
            st["agents"].pop(n)
        pool.write(self.root, st)
        self.assertEqual(pool.read(self.root)["born"], sorted(up), "the row left, the name stays")


if __name__ == "__main__":
    unittest.main()
