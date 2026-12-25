"""Muse try 7, G-0301: the guide points on pull request 478 and one real fault.

Item 0: the agents.yaml fallback seats at most six agents with two platforms, so
shadow.judges_for accepts the panel. Item 1: the allowance records its grant line
in the printed output and the goal record, never for owner stop or pr_closed, always
for fix_cap and budget stops, with the terminal check first. Item 2: keep prints each
round counts and the last error after 20 fails, with the call cap applying. Item 3:
the tree lock waits then raises one fixed line. Item 4: no Muse guide on a private
root. Item 6: vote extras never hold owner only or protected areas.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

TODAY = "2026-12-17"
MAIN_GOAL = (
    "# Shop\n\nA small shop.\n\n## Where this ends\n\n- The front lists goods.\n\n"
    "## Current module\n\nShop\n\n## Shop\n\nThe web front.\n"
)


def write_agents_9(root, work):
    lines = ["agents:"]
    specs = []
    for i in range(1, 5):
        specs.append((f"claude-{i}", "claude-code", "claude"))
    for i in range(1, 4):
        specs.append((f"muse-{i}", "muse", "muse"))
    for i in range(1, 3):
        specs.append((f"open-{i}", "opencode", "opencode"))
    for name, plat, cmd in specs:
        lines.append(f"  - name: {name}")
        lines.append(f"    platform: {plat}")
        lines.append(f"    command: {cmd}")
        lines.append(f"    workdir: {work}")
        if plat == "opencode":
            lines.append("    provider: ollama")
            lines.append("    model: ollama/qwen3-coder")
    (Path(root) / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [n for n, _, _ in specs]


def write_agents_3(root, work):
    lines = ["agents:"]
    specs = [("c-one", "claude-code", "claude"), ("m-one", "muse", "muse"),
             ("o-one", "opencode", "opencode")]
    for name, plat, cmd in specs:
        lines.append(f"  - name: {name}")
        lines.append(f"    platform: {plat}")
        lines.append(f"    command: {cmd}")
        lines.append(f"    workdir: {work}")
        if plat == "opencode":
            lines.append("    provider: ollama")
            lines.append("    model: ollama/qwen3-coder")
    (Path(root) / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [n for n, _, _ in specs]


class FallbackTests(unittest.TestCase):
    def test_nine_agents_cap_at_six_and_pass_judges_for(self):
        from deploy import maingoal, shadow
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            work = Path(tmp.name) / "w"
            work.mkdir()
            write_agents_9(root, work)
            guides, panel = maingoal._agents_fallback(root)
            self.assertLessEqual(len(panel), 10)  # G-0672n (owner, 2026-12-25): the cap is ten (panel.MAX_PANEL), was six
            self.assertGreaterEqual(len(panel), 2)
            plats = shadow.platforms_of(str(root), list(panel))
            self.assertGreaterEqual(len(set(plats)), 2)
            self.assertIn(guides[0], list(panel))
            roles = shadow.judges_for(guides[0], list(panel), "ab" * 16, "grow", root=str(root))
            self.assertEqual(len(roles.judges), 2)
        finally:
            tmp.cleanup()

    def test_three_agents_pass_judges_for(self):
        from deploy import maingoal, shadow
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            work = Path(tmp.name) / "w"
            work.mkdir()
            write_agents_3(root, work)
            guides, panel = maingoal._agents_fallback(root)
            self.assertLessEqual(len(panel), 10)  # G-0672n (owner, 2026-12-25): the cap is ten (panel.MAX_PANEL), was six
            plats = shadow.platforms_of(str(root), list(panel))
            self.assertGreaterEqual(len(set(plats)), 2)
            roles = shadow.judges_for(guides[0], list(panel), "cd" * 16, "grow", root=str(root))
            self.assertEqual(len(roles.judges), 2)
        finally:
            tmp.cleanup()


class AllowanceStopTests(unittest.TestCase):
    def _case(self):
        from tests.goal import cmdsupport as cs
        return cs

    def test_no_grant_for_pr_closed(self):
        from tests.goal import cmdsupport as cs
        from umwayi import goalstate as gs
        c = cs.CmdCase(methodName="runTest")
        c.setUp()
        try:
            goal = c.g_start()
            c.assertEqual(c.g_approve(goal, goal_budget_uu=200), 0, c.err)
            t = gs.read_task(c.root, goal, "T-01")
            gs.write_task(c.root, goal, "T-01", dict(t, spent_uu=45))
            gs.change_state(c.root, goal, "T-01", "needs owner", "pr_closed",
                            when=c.when, now=c.clock())
            c.out.clear()
            self.assertEqual(c.call("answer", goal, "T-01", "yes"), 0, c.err)
            now = gs.read_task(c.root, goal, "T-01")
            self.assertNotIn("allowance_uu", now)
            self.assertNotIn("Allowance: goal", "\n".join(c.out))
        finally:
            c.tearDown()

    def test_no_grant_when_goal_stopped_by_owner(self):
        from tests.goal import cmdsupport as cs
        from umwayi import goalstate as gs
        c = cs.CmdCase(methodName="runTest")
        c.setUp()
        try:
            goal = c.g_start()
            c.assertEqual(c.g_approve(goal, goal_budget_uu=200), 0, c.err)
            t = gs.read_task(c.root, goal, "T-01")
            gs.write_task(c.root, goal, "T-01", dict(t, spent_uu=45))
            gs.change_state(c.root, goal, "T-01", "needs owner", "unclear",
                            when=c.when, now=c.clock())
            gs.stop_goal(c.root, goal, "owner", when=c.when, now=c.clock())
            c.out.clear()
            self.assertEqual(c.call("answer", goal, "T-01", "yes"), 0, c.err)
            now = gs.read_task(c.root, goal, "T-01")
            self.assertNotIn("allowance_uu", now)
        finally:
            c.tearDown()

    def test_grant_for_fix_cap(self):
        from tests.goal import cmdsupport as cs
        from umwayi import goalstate as gs
        c = cs.CmdCase(methodName="runTest")
        c.setUp()
        try:
            goal = c.g_start()
            c.assertEqual(c.g_approve(goal, goal_budget_uu=200), 0, c.err)
            g = gs.read_goal(c.root, goal)
            gs.write_goal(c.root, goal, dict(g, **{gs.PLAN_SPENT_KEY: 5}))
            t = gs.read_task(c.root, goal, "T-01")
            gs.write_task(c.root, goal, "T-01", dict(t, spent_uu=45))
            gs.change_state(c.root, goal, "T-01", "needs owner", "fix_cap",
                            when=c.when, now=c.clock())
            c.out.clear()
            self.assertEqual(c.call("answer", goal, "T-01", "yes"), 0, c.err)
            now = gs.read_task(c.root, goal, "T-01")
            self.assertEqual(now["allowance_uu"], 30)
            out = "\n".join(c.out)
            self.assertIn(f"Allowance: goal {goal} task T-01: 30 UU added", out)
            self.assertIn("goal budget left", out)
            rec = gs.read_goal(c.root, goal)
            self.assertTrue(any(e.get("task") == "T-01" and e.get("uu") == 30
                                for e in rec.get(gs.ALLOWANCES_KEY, [])))
        finally:
            c.tearDown()

    def test_grant_for_budget_ask(self):
        from tests.goal import cmdsupport as cs
        from umwayi import goalstate as gs
        c = cs.CmdCase(methodName="runTest")
        c.setUp()
        try:
            goal = c.g_start()
            c.assertEqual(c.g_approve(goal, goal_budget_uu=200), 0, c.err)
            g = gs.read_goal(c.root, goal)
            gs.write_goal(c.root, goal, dict(g, **{gs.PLAN_SPENT_KEY: 5}))
            t = gs.read_task(c.root, goal, "T-01")
            gs.write_task(c.root, goal, "T-01", dict(t, spent_uu=45))
            gs.change_state(c.root, goal, "T-01", "needs owner", "ask",
                            when=c.when, now=c.clock())
            c.out.clear()
            self.assertEqual(c.call("answer", goal, "T-01", "yes"), 0, c.err)
            now = gs.read_task(c.root, goal, "T-01")
            self.assertEqual(now["allowance_uu"], 30)
        finally:
            c.tearDown()

    def test_terminal_task_refused_before_allowance(self):
        from tests.goal import cmdsupport as cs
        from umwayi import goalstate as gs
        c = cs.CmdCase(methodName="runTest")
        c.setUp()
        try:
            goal = c.g_start()
            c.assertEqual(c.g_approve(goal, goal_budget_uu=200), 0, c.err)
            t = gs.read_task(c.root, goal, "T-01")
            gs.write_task(c.root, goal, "T-01", dict(t, spent_uu=45))
            gs.change_state(c.root, goal, "T-01", "needs owner", "unclear",
                            when=c.when, now=c.clock())
            gs.change_state(c.root, goal, "T-01", "merged", "observed",
                            when=c.when, now=c.clock(), commit="ab" * 20)
            c.out.clear()
            code = c.call("answer", goal, "T-01", "yes")
            self.assertEqual(code, 2)
            now = gs.read_task(c.root, goal, "T-01")
            self.assertNotIn("allowance_uu", now)
        finally:
            c.tearDown()


class RunnerTests(unittest.TestCase):
    def test_cap_reached_starts_no_helper(self):
        import datetime
        import json
        from deploy import maingoal
        from tests.planted import make_planted_project
        from umwayi import goaltree
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "planted"
            make_planted_project(root)
            (root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
            work = Path(tmp.name) / "work"
            work.mkdir()
            write_agents_3(root, work)
            goaltree.write(root, goaltree.new_tree("Shop", "Shop work", "Aims.", ["src/"], TODAY))
            today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
            state_path = root / ".umwayi" / "goal-grow.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps({"asked_keys": [], "day": today,
                                              "asked_today": 0, "calls_today": 60,
                                              "proven": {}, "backlog": []}), encoding="utf-8")
            ran = []
            out = []

            def fake_run(r, agent, prompt):
                ran.append(agent)
                return ""
            res = maingoal.grow_due(root, when=today, run=fake_run, out=out.append)
            self.assertEqual(res["word"], "calls")
            self.assertEqual(ran, [])
            out2 = []
            code = maingoal.keep(root, every=60, rounds=1, out=out2.append,
                                 sleep=lambda s: None,
                                 due=lambda: maingoal.grow_due(root, when=today, run=fake_run,
                                                               out=out2.append))
            self.assertEqual(code, 0)
            self.assertEqual(ran, [])
        finally:
            tmp.cleanup()

    def test_each_round_prints_used_counts(self):
        from deploy import maingoal
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            out = []
            code = maingoal.keep(root, every=60, rounds=2, out=out.append,
                                 sleep=lambda s: None, due=lambda: None)
            self.assertEqual(code, 0)
            rounds = [l for l in out if "grow runner round" in l]
            self.assertEqual(len(rounds), 2)
            self.assertRegex(rounds[0],
                             r"Main goal: grow runner round 1: calls used \d+ of 60, asks used \d+ of 6\.")
            self.assertRegex(rounds[1],
                             r"Main goal: grow runner round 2: calls used \d+ of 60, asks used \d+ of 6\.")
        finally:
            tmp.cleanup()

    def test_twenty_fails_print_last_error_first_200(self):
        from deploy import maingoal
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            out = []
            long_err = "E" * 300

            def due():
                raise RuntimeError(long_err)
            code = maingoal.keep(root, every=60, rounds=None, out=out.append,
                                 sleep=lambda s: None, due=due)
            self.assertEqual(code, 0)
            self.assertTrue(out[-1].startswith(maingoal.GROW_FAILS_LINE + " Last error: "))
            self.assertIn("E" * 200, out[-1])
            self.assertNotIn("E" * 201, out[-1])
        finally:
            tmp.cleanup()


class TreeLockTests(unittest.TestCase):
    def test_held_lock_times_out_in_one_second(self):
        import time
        from umwayi import fsutil
        tmp = tempfile.TemporaryDirectory()
        try:
            path = Path(tmp.name) / "t.lock"
            with fsutil.file_lock(path):
                start = time.monotonic()
                with self.assertRaises(fsutil.TreeLocked) as cm:
                    with fsutil.file_lock(path, wait_s=1):
                        pass
                elapsed = time.monotonic() - start
            self.assertEqual(str(cm.exception), fsutil.LOCK_BUSY_TEXT)
            self.assertLess(elapsed, 10.0)
            self.assertGreaterEqual(elapsed, 0.9)
            self.assertEqual(fsutil.LOCK_WAIT_S, 120)
        finally:
            tmp.cleanup()


class SeatTests(unittest.TestCase):
    def test_muse_guide_never_on_private_root(self):
        from deploy import maingoal
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            work = Path(tmp.name) / "w"
            work.mkdir()
            lines = ["agents:",
                     "  - name: muse-only", "    platform: muse", "    command: muse",
                     f"    workdir: {work}",
                     "  - name: claude-one", "    platform: claude-code", "    command: claude",
                     f"    workdir: {work}"]
            (root / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "", "UMWAYI_PANEL": "", "UMWAYI_PROJECTS": ""}):
                guides, panel, source = maingoal._resolve_auto(root, "muse-only", None, None)
            self.assertNotIn("muse-only", guides)
            with mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "", "UMWAYI_PANEL": "", "UMWAYI_PROJECTS": ""}):
                guides2, _, _ = maingoal._resolve_auto(root, None, None, None)
            for g in guides2:
                self.assertNotEqual(g, "muse-only")
        finally:
            tmp.cleanup()

    def test_muse_guide_allowed_on_public_root(self):
        from deploy import maingoal
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name) / "r"
            root.mkdir()
            work = Path(tmp.name) / "w"
            work.mkdir()
            lines = ["agents:",
                     "  - name: muse-only", "    platform: muse", "    command: muse",
                     f"    workdir: {work}"]
            (root / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (root / "units.yaml").write_text("version: 1\npublic: true\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "", "UMWAYI_PANEL": "", "UMWAYI_PROJECTS": ""}):
                guides, _, _ = maingoal._resolve_auto(root, "muse-only", "muse-only,c-x", None)
            self.assertIn("muse-only", guides)
        finally:
            tmp.cleanup()


class VoteSliceTests(unittest.TestCase):
    def test_file_token_skips_owner_only_and_protected(self):
        from umwayi import goalvote
        code_map = {"areas": [
            {"area": "src", "files": [{"path": "src/a.txt"}]},
            {"area": "ownarea", "files": [{"path": "ownarea/s.txt", "rules": "no"}]},
            {"area": "rules.yaml", "files": [{"path": "rules.yaml/e.txt"}]},
        ]}
        node = {"aim": "use ownarea/s.txt and rules.yaml/e.txt", "checks": [], "new": []}
        extras = goalvote._extra_areas(node, code_map, ["src"])
        self.assertNotIn("ownarea", extras)
        self.assertNotIn("rules.yaml", extras)

    def test_folder_route_skips_owner_only_and_protected(self):
        from umwayi import goalvote
        code_map = {"areas": [
            {"area": "src", "files": [{"path": "src/a.txt", "rules": "no"},
                                      {"path": "src/b.txt", "rules": "no"}]},
            {"area": "rules.yaml", "files": [{"path": "rules.yaml/a.txt"}]},
        ]}
        node = {"aim": "add newroot", "checks": ["run src/missing.txt", "run rules.yaml/missing.txt"],
                "new": ["newroot.txt"]}
        extras = goalvote._extra_areas(node, code_map, ["."])
        self.assertNotIn("src", extras)
        self.assertNotIn("rules.yaml", extras)


if __name__ == "__main__":
    unittest.main()
