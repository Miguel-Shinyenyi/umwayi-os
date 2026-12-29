"""G-0715l (owner, 2026-12-27): the elastic agent pool. A floor of 6 drawable agents per role (a judge by voice: helper plus model), spin up from
usable helpers when a role with demand is short, prime, discard when the load falls or a limited helper is back. Scratch roots and fake agents
only: no helper, no network, no real turn. Each test fails on the code of the base (there is no umwayi/pool.py)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver
from umwayi import agents, pool, roleseats


def ag(name, platform, model="m1", models=(), workdir="/tmp"):
    return agents.Agent(name=name, platform=platform, command="x", transport="cli", workdir=workdir, model=model, models=models)


FILE = [ag("u-c1", "claude-code", "c-1"), ag("u-c2", "claude-code", "c-2"), ag("u-o1", "opencode", "o-1"),
        ag("u-m1", "muse", "mu-1"), ag("u-x1", "opencode", "x-1", models=("x-2", "x-3"))]
ALL = {"builder": True, "tester": True, "guide": True, "judge": True}
NONE = {r: False for r in pool.ROLES}


class Case(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.limited, self.lines = set(), []
        self.env = {"UMWAYI_POOL_SIZE": "6"}

    def eligible(self, root, role):
        every = list(FILE) + pool.agents(root, FILE, self.env)
        return [a.name for a in every if a.name not in self.limited and roleseats.fits(a, "guide" if role == "judge" else role)]

    def run_pass(self, slice_id, demand=ALL, free=None, named=None, primer=None, loaded=None, ruled=None):
        return pool.scale(self.root, slice_id, demand, eligible=self.eligible, named=named or (lambda r, n: set()), free=free or (lambda r, n: True),
                          primer=primer or (lambda r, names, out: set(names)), loaded=FILE if loaded is None else loaded, environ=self.env, out=self.lines.append, ruled=ruled or (lambda r, n: True))  # Q-1932: a primed agent holds its Yes rule here


class SpinUp(Case):
    def test_two_spin_ups_a_slice_until_the_floor_is_met(self):
        first = self.run_pass("s1")
        self.assertEqual(len(first["up"]), 2)
        self.assertEqual(len(pool.read(self.root)["agents"]), 2)
        self.run_pass("s2")
        self.run_pass("s3")
        self.assertGreaterEqual(len(self.eligible(self.root, "builder")), 6)
        self.assertIn(pool.LINE_MET, self.lines)

    def test_no_demand_no_spin_up(self):
        self.assertEqual(self.run_pass("s1", demand=NONE)["up"], [])
        self.assertEqual(pool.read(self.root)["agents"], {})

    def test_a_helper_at_its_limit_is_not_chosen(self):
        self.limited = {"u-o1", "u-x1"}
        got = self.run_pass("s1")["up"]
        rows = pool.read(self.root)["agents"]
        self.assertTrue(got)
        self.assertTrue(all(rows[n]["helper"] in ("claude-code", "muse") for n in got), rows)

    def test_the_helper_with_fewest_holders_goes_first(self):
        got = self.run_pass("s1", demand={**NONE, "guide": True})["up"]  # guide holders: claude-code 2, opencode 2, muse 1
        self.assertEqual(len(got), 1)
        self.assertEqual(pool.read(self.root)["agents"][got[0]]["helper"], "muse")

    def test_no_usable_helper_says_why(self):
        self.limited = {a.name for a in FILE}
        self.run_pass("s1")
        self.assertTrue(any(l.startswith("Pool: floor not met for builder") and "no usable helper" in l for l in self.lines), self.lines)

    def test_one_slice_twice_is_one_pass(self):
        self.run_pass("s1")
        again = self.run_pass("s1")
        self.assertEqual(again["up"], [])
        self.assertEqual(len(pool.read(self.root)["agents"]), 2)

    def test_the_lines_of_every_slice(self):
        self.run_pass("s1")
        roles = [l for l in self.lines if l.startswith("Pool: ") and " drawable (" in l]
        self.assertEqual(len(roles), 4)
        self.assertTrue(any(l.startswith("Pool: spun up u-") and ", primed, role " in l for l in self.lines), self.lines)
        self.lines.clear()
        self.run_pass("s2", demand=NONE)
        self.assertEqual(len([l for l in self.lines if " drawable (" in l]), 4)

    def test_the_ceiling_holds(self):
        self.env["UMWAYI_POOL_MAX"] = "3"
        self.env["UMWAYI_POOL_SIZE"] = "12"
        for i in range(6):
            self.run_pass("s%d" % i)
        self.assertLessEqual(len(pool.read(self.root)["agents"]), 3)

    def test_a_primer_fault_never_stops_the_pass(self):
        def boom(root, names, out):
            raise RuntimeError("no")
        self.run_pass("s1", primer=boom)
        self.assertTrue(any("not primed yet" in l for l in self.lines), self.lines)
        self.assertEqual(len(pool.read(self.root)["agents"]), 2)

    def test_a_judge_counts_by_voice_so_a_copy_adds_no_vote(self):
        self.env["UMWAYI_POOL_SIZE_JUDGE"] = "7"  # five voices today
        got = self.run_pass("s1", demand={**NONE, "judge": True})
        rows = pool.read(self.root)["agents"]
        for n in got["up"]:
            self.assertEqual(rows[n]["template"], "u-x1", rows)  # only the template that lists other models is a new voice
        self.assertEqual(sorted(rows[n]["model"] for n in got["up"]), ["x-2", "x-3"])

    def test_a_pool_agent_primed_through_orient(self):
        seen = []
        with mock.patch("umwayi.orient.on_main_goal", side_effect=lambda root, out=print, helpers=None: seen.append([h.name for h in helpers]) or ["ran"] * len(helpers)):
            with mock.patch("umwayi.agents.load", side_effect=lambda *a, **k: FILE + pool.agents(self.root, FILE, self.env)):
                self.run_pass("s1", primer=pool.prime)
        self.assertEqual(len(seen), 1)
        self.assertEqual(len(seen[0]), 2)


class Discard(Case):
    def grow(self):
        for i in range(3):
            self.run_pass("g%d" % i)

    def test_a_restored_helper_discards_one_a_slice(self):
        self.grow()
        before = len(pool.read(self.root)["agents"])
        self.assertGreater(before, 0)
        self.env["UMWAYI_POOL_SIZE"] = "3"  # the base alone now meets the floor, as when a limited helper is back
        got = self.run_pass("d1")
        self.assertEqual(len(got["down"]), 1)
        self.assertTrue(any(l.startswith("Pool: discarded ") and "limit restored" in l for l in self.lines), self.lines)
        self.assertEqual(len(pool.read(self.root)["agents"]), before - 1)

    def test_a_held_session_drains_first(self):
        self.grow()
        self.env["UMWAYI_POOL_SIZE"] = "3"
        got = self.run_pass("d1", free=lambda r, n: False)
        self.assertEqual(got["down"], [])
        self.assertTrue(any(l.startswith("Pool: draining ") for l in self.lines), self.lines)
        self.assertTrue(pool.read(self.root)["agents"])

    def test_a_name_in_a_task_blocks_the_discard(self):
        self.grow()
        self.env["UMWAYI_POOL_SIZE"] = "3"
        got = self.run_pass("d1", named=lambda r, names: set(names))
        self.assertEqual(got["down"], [])

    def test_idle_for_three_slices_then_one_is_discarded(self):
        self.grow()
        n = len(pool.read(self.root)["agents"])
        for i in (1, 2):
            self.assertEqual(self.run_pass("i%d" % i, demand=NONE)["down"], [])
        got = self.run_pass("i3", demand=NONE)
        self.assertEqual(len(got["down"]), 1)
        self.assertTrue(any("idle 3 slices" in l for l in self.lines), self.lines)
        self.assertEqual(len(pool.read(self.root)["agents"]), n - 1)

    def test_demand_resets_the_idle_count(self):
        self.grow()
        self.run_pass("i1", demand=NONE)
        self.run_pass("i2", demand=NONE)
        self.run_pass("i3")
        self.assertEqual(self.run_pass("i4", demand=NONE)["down"], [])

    def test_discard_deletes_only_the_records_of_the_agent(self):
        self.grow()
        name = sorted(pool.read(self.root)["agents"])[0]
        d = self.root / ".umwayi" / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        for tail in (".json", ".ledger.json"):
            (d / (name + tail)).write_text("{}")
        (d / "u-c1.json").write_text("{}")
        self.env["UMWAYI_POOL_SIZE"] = "3"
        self.run_pass("d1")
        gone = [n for n in (name,) if n not in pool.read(self.root)["agents"]]
        if gone:
            self.assertFalse((d / (name + ".json")).exists())
        self.assertTrue((d / "u-c1.json").exists())

    def test_a_lock_that_is_held_is_not_free(self):
        import fcntl
        d = self.root / ".umwayi" / "sessions"
        d.mkdir(parents=True)
        fd = os.open(str(d / "u-z.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertFalse(pool.lock_free(self.root, "u-z"))
        finally:
            os.close(fd)
        self.assertTrue(pool.lock_free(self.root, "u-z"))
        self.assertTrue(pool.lock_free(self.root, "u-none"))


class Seam(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.root = Path(self._t.name) / "root"
        self.work = Path(self._t.name) / "work"
        self.root.mkdir()
        self.work.mkdir()
        (self.root / "agents.yaml").write_text("agents:\n  - name: u-a\n    platform: opencode\n    command: opencode\n    provider: opencode\n"
                                               f"    model: opencode/big\n    workdir: {self.work}\n", encoding="utf-8")

    def put(self):
        pool.write(self.root, {"agents": {"u-a-guide1": {"template": "u-a", "helper": "opencode", "roles": ["guide"]}}, "seq": {"guide": 1},
                               "slice": "s", "ups": 1, "downs": 0})

    def test_the_old_call_is_unchanged_without_a_pool_file(self):
        self.assertEqual([a.name for a in agents.load(self.root)], ["u-a"])

    def test_a_pool_agent_is_found_by_name(self):
        self.put()
        found = agents.find(agents.load(self.root), "u-a-guide1")
        self.assertEqual((found.platform, found.model, found.workdir), ("opencode", "opencode/big", str(self.work)))
        self.assertEqual(found.line, 0)

    def test_the_word_zero_turns_the_pool_off(self):
        self.put()
        with mock.patch.dict(os.environ, {"UMWAYI_POOL": "0"}):
            self.assertEqual([a.name for a in agents.load(self.root)], ["u-a"])

    def test_a_given_file_is_never_extended(self):
        self.put()
        self.assertEqual([a.name for a in agents.load(self.root, str(self.root / "agents.yaml"))], ["u-a"])

    def test_agents_yaml_is_never_written(self):
        before = (self.root / "agents.yaml").read_bytes()
        self.put()
        agents.load(self.root)
        self.assertEqual((self.root / "agents.yaml").read_bytes(), before)

    def test_a_torn_pool_file_leaves_the_file_agents(self):
        (self.root / ".umwayi").mkdir()
        (self.root / ".umwayi" / "pool.json").write_text("{not json")
        self.assertEqual([a.name for a in agents.load(self.root)], ["u-a"])


class DriverHook(unittest.TestCase):
    def make(self, env):
        d = driver.Driver.__new__(driver.Driver)
        d.environ, d.root, d.out = env, "/nowhere", lambda line="": None
        d.queued_tasks, d.unplanned_goals = lambda: frozenset({("G", "T-01")}), lambda: []
        return d

    def test_one_pass_a_slice_when_the_container_set_the_word(self):
        with mock.patch("umwayi.pool.slice_pass") as sp:
            self.make({"UMWAYI_POOL": "1"}).pool_pass()
        self.assertEqual(sp.call_count, 1)

    def test_nothing_without_the_word(self):
        with mock.patch("umwayi.pool.slice_pass") as sp:
            self.make({}).pool_pass()
            self.make({"UMWAYI_POOL": "0"}).pool_pass()
        self.assertEqual(sp.call_count, 0)

    def test_a_fault_never_stops_the_slice(self):
        with mock.patch("umwayi.pool.slice_pass", side_effect=RuntimeError("x")):
            self.make({"UMWAYI_POOL": "1"}).pool_pass()

    def test_the_run_calls_the_hook_after_the_role_candidates(self):
        import inspect
        src = inspect.getsource(driver.Driver.run)
        self.assertLess(src.index("self.print_role_candidates()"), src.index("self.pool_pass()"))

    def test_the_container_passes_the_word_on(self):
        from deploy import container
        self.assertIn("UMWAYI_POOL", inspect_source(container.child_environ))


def inspect_source(fn):
    import inspect
    return inspect.getsource(fn)


class Env(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(pool.size("judge", {}), 6)
        self.assertEqual(pool.size("judge", {"UMWAYI_POOL_SIZE": "4", "UMWAYI_POOL_SIZE_JUDGE": "8"}), 8)
        self.assertEqual(pool.size("builder", {"UMWAYI_POOL_SIZE": "4", "UMWAYI_POOL_SIZE_JUDGE": "8"}), 4)
        self.assertEqual(pool.size("builder", {"UMWAYI_POOL_SIZE": "99"}), 12)
        self.assertFalse(pool.enabled({"UMWAYI_POOL": "0"}))
        self.assertTrue(pool.enabled({}))


if __name__ == "__main__":
    unittest.main()
