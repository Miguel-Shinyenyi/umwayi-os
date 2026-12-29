"""n37 (Q-1933, owner YES 2026-12-29; e2e56: builders spent the codex and copilot usage windows, one agent in one helper was free for the
judge seats and pull request 608 never got its second judge). The builder draw holds one judge-capable helper back while a judge is needed
(a plan waits for its vote, a task is in review), never the author's helper, and lets it go when nothing needs a judge or the loop drains.
Fakes only: a scratch root, four helpers, no network."""
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from umwayi import agents, clienable, goalstate, roleseats

ACCOUNT_LIMIT = "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 123h23m44s."


def row(name, platform, writes):
    return SimpleNamespace(name=name, platform=platform, provider=None, model="m", models=(), aliases=(), kinds=None, writes=writes,
                           timeout_minutes=60)


ROWS = [row("claude-b", "claude-code", True), row("claude-j", "claude-code", False),
        row("open-b", "opencode", True), row("open-j1", "opencode", False), row("open-j2", "opencode", False),
        row("codex-b", "codex", True), row("codex-j", "codex", False),
        row("copilot-b", "copilot", True), row("copilot-j", "copilot", False)]
PLAT = {r.name: r.platform for r in ROWS}
AUTHOR = "claude-j"  # the guide of the waiting plan: its helper is no judge of it


class Base(unittest.TestCase):
    need = (True, {AUTHOR})

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        roleseats._DRAINING.clear()
        roleseats._STANDBY_SAID.clear()
        roleseats._NEED_MEMO.clear()
        self.rows = list(ROWS)
        for p in (mock.patch.object(agents, "load", lambda root: list(self.rows)), mock.patch.object(clienable, "agent_is_on", lambda *a, **k: True),
                  mock.patch.object(roleseats, "standby_need", lambda root: self.need)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(roleseats._DRAINING.clear)
        self.t = int(time.time())

    def builders(self, environ=None):
        return roleseats.eligible(self.root, "builder", environ=environ, now=self.t + 5)

    def judges(self):
        return [n for n in roleseats.eligible(self.root, "judge", now=self.t + 5) if PLAT[n] != PLAT[AUTHOR]]

    def spend(self, environ=None):
        """Builder draws until no builder is left: each drawn helper has its window used up (an account wide usage limit)."""
        drawn = []
        for _ in range(8):
            names = self.builders(environ)
            if not names:
                break
            pick = roleseats.lru(self.root, "builder", names, PLAT.get)[0]
            drawn.append(pick)
            roleseats.mark_out_shared(self.root, pick, until=self.t + 7200, now=self.t, text=ACCOUNT_LIMIT)
            roleseats.mark(self.root, "builder", PLAT[pick], pick)
        return drawn


class Reproduce(Base):
    def test_builder_draws_that_use_every_helper_leave_no_judge_without_the_hold(self):
        self.spend({roleseats.STANDBY_ENV: "0"})
        self.assertEqual(self.judges(), [])  # e2e56: the judge seats were drawn from the helpers the builders had used up

    def test_the_hold_keeps_the_quorum_of_two_judges_free(self):
        drawn = self.spend()
        self.assertEqual(sorted(self.judges()), ["open-j1", "open-j2"])
        self.assertNotIn("open-b", drawn)
        self.assertEqual(len(drawn), 3)  # the other helpers still build

    def test_the_hold_is_the_helper_with_most_judge_agents(self):
        self.assertEqual(roleseats.standby_helpers(self.root, now=self.t + 5), ["opencode"])


class Release(Base):
    def test_no_plan_and_no_pull_request_releases_the_helper(self):
        self.need = (False, set())
        self.assertIn("open-b", self.builders())

    def test_a_drain_releases_the_helper(self):
        self.assertNotIn("open-b", self.builders())
        roleseats.release_standby()
        self.assertIn("open-b", self.builders())

    def test_the_switch_word_zero_releases_the_helper(self):
        self.assertIn("open-b", self.builders({roleseats.STANDBY_ENV: "0"}))

    def test_with_four_or_more_judge_helpers_nothing_is_held(self):
        self.rows += [row("vibe-b", "vibe", True), row("vibe-j", "vibe", False)]
        self.assertEqual(roleseats.standby_helpers(self.root, now=self.t + 5), [])

    def test_the_authors_helper_is_never_held(self):
        self.assertNotIn("claude-code", roleseats.standby_helpers(self.root, now=self.t + 5))
        self.assertIn("claude-b", self.builders())

    def test_the_hold_wins_when_the_held_helper_holds_the_last_builder(self):
        self.rows = [r for r in ROWS if r.platform in ("opencode", "claude-code")]
        roleseats.mark_out_shared(self.root, "claude-b", until=self.t + 7200, now=self.t, text=ACCOUNT_LIMIT)
        self.assertEqual(self.builders(), [])  # the task waits, as when every helper is at its limit; it goes on when the need ends
        self.need = (False, set())
        self.assertIn("open-b", self.builders())

    def test_a_held_helper_with_one_judge_agent_is_held_with_a_second(self):
        self.rows = [r for r in ROWS if r.name != "open-j2"]
        held = roleseats.standby_helpers(self.root, now=self.t + 5)
        self.assertEqual(len(held), 2)
        self.assertEqual(sum(1 for r in self.rows if r.platform in held and not r.writes), 2)


class OtherSeats(Base):
    def test_the_held_helper_still_takes_the_other_seats(self):
        for kind in ("tester", "guide", "judge"):
            self.assertIn("open-j1", roleseats.eligible(self.root, kind, now=self.t + 5), kind)

    def test_pool_drops_the_held_helper_from_the_builder_list(self):
        got = roleseats.pool(self.root, "builder", ["claude-b", "open-b"], now=self.t + 5)
        self.assertEqual(got, ("claude-b",))


class Lines(Base):
    def test_one_line_per_task_and_helper(self):
        first = roleseats.standby_lines(self.root, "G-1/T-1", now=self.t + 5)
        self.assertEqual(len(first), 1)
        self.assertIn("opencode is held back from the builder draw for task G-1/T-1", first[0])
        self.assertEqual(roleseats.standby_lines(self.root, "G-1/T-1", now=self.t + 5), [])
        self.assertEqual(len(roleseats.standby_lines(self.root, "G-1/T-2", now=self.t + 5)), 1)

    def test_no_line_when_nothing_is_held(self):
        self.need = (False, set())
        self.assertEqual(roleseats.standby_lines(self.root, "G-1/T-1", now=self.t + 5), [])


class NeedFromRecords(unittest.TestCase):
    def setUp(self):
        roleseats._NEED_MEMO.clear()
        self.addCleanup(roleseats._NEED_MEMO.clear)
        self.goal = {"stopped": False, "refused": False, "approved": False, "guide": "u-guide", "plan": {"answer": None}}
        self.tasks = {}
        for p in (mock.patch.object(goalstate, "list_goals", lambda root: ["G-1"]), mock.patch.object(goalstate, "read_goal", lambda root, g: self.goal),
                  mock.patch.object(goalstate, "list_tasks", lambda root, g: list(self.tasks)),
                  mock.patch.object(goalstate, "read_task", lambda root, g, t: {"state": self.tasks[t]}),
                  mock.patch.object(goalstate, "builder_of", lambda root, g, t: "u-builder")):
            p.start()
            self.addCleanup(p.stop)

    def test_a_waiting_plan_needs_judges_and_its_guide_is_the_author(self):
        self.assertEqual(roleseats.standby_need("r"), (True, {"u-guide"}))

    def test_an_approved_plan_with_no_task_in_review_needs_none(self):
        self.goal.update(approved=True)
        self.assertEqual(roleseats.standby_need("r"), (False, set()))

    def test_a_task_in_review_needs_judges_and_its_builder_is_the_author(self):
        self.goal.update(approved=True)
        self.tasks = {"T-1": "in review", "T-2": "running"}
        self.assertEqual(roleseats.standby_need("r"), (True, {"u-builder"}))

    def test_a_stopped_goal_needs_none(self):
        self.goal.update(stopped=True)
        self.assertEqual(roleseats.standby_need("r"), (False, set()))


if __name__ == "__main__":
    unittest.main()
