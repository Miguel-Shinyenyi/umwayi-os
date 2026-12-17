"""Muse try 7, G-0299 (2026-12-16): the guide fixes for pull request 475.

Hard daily cap on helper calls, the stale requeue logbook entry with
never-requeue guards, and the empty-reply guard logbook entry. These
tests run on the planted project and on the loop harness, with fakes
for the helpers and the clock.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal.test_goal_loop import LoopCase
from tests.planted import make_planted_project
from umwayi import goalgrow, goalloop, goalpacket as gp, goalrun as gr, goalstate as gs, goaltree, logbook

TODAY = "2026-12-15"
NEXT_DAY = "2026-12-16"
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
AREA_RE = re.compile(r"The slice of the one area (.+)\. Lines")

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The front lists goods for sale.\n"
    "- The till counts the goods bought.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    return tmp, root


def gap_line(title, area):
    return "goal|Shop front|%s|Do %s.|%s|true|clear yes|" % (title, title.lower(), area)


class EmptyProvenPanel:
    def __init__(self):
        self.calls = []

    def __call__(self, role, prompt):
        self.calls.append(role)
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + gap_line("Front lists goods", "src/")
        if role == "proven":
            return "   \n "
        if role == "split":
            return head + "no split here"
        if role == "judge":
            return head + "no verdict here"
        raise AssertionError(role)


class ManyGapsPanel:
    def __init__(self, count=7):
        from umwayi import panel as _panel
        self.panel = _panel
        areas = ["src/", "db/", "public/", "py/", "go/", "js/", "tests/data/"]
        self.gaps = [gap_line("Work %02d" % n, areas[n % len(areas)]) for n in range(count)]

    def __call__(self, role, prompt):
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + "\n".join(self.gaps)
        if role == "proven":
            found = AREA_RE.search(prompt)
            area = found.group(1) if found else "src"
            return head + ("row|networking|lost notes|a ledger|acknowledge|kept local|"
                           "Open the %s till log.|true" % area)
        if role == "split":
            return head + "no split here"
        if role == "judge":
            return ("read it\n%s %s %s" % (self.panel.TAG, nonce,
                                           json.dumps({"verdict": "accept", "codes": ["ok"],
                                                       "line": "fits"})))
        raise AssertionError(role)


class CrashAfterTwo:
    """Two good replies, then a crash on the third call: KeyboardInterrupt escapes the panel wrapper."""

    def __init__(self):
        self.calls = []

    def __call__(self, role, prompt):
        self.calls.append(role)
        if len(self.calls) >= 3:
            raise KeyboardInterrupt("simulated crash")
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + gap_line("Front lists goods", "src/")
        raise AssertionError(role)


class CallsCapTests(unittest.TestCase):
    def test_unreadable_replies_still_count_toward_calls(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, EmptyProvenPanel(), TODAY)
            self.assertEqual(found["stopped"], "empty")
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["asked_today"], 2)
            self.assertEqual(state["calls_today"], 5)
            self.assertEqual(found["asks"], 5)
        finally:
            tmp.cleanup()

    def test_the_cap_holds_across_two_passes_in_one_day(self):
        tmp, root = planted_root()
        try:
            first = goalgrow.grow(root, ManyGapsPanel(3), TODAY, max_per_day=100)
            self.assertEqual(first["stopped"], "")
            self.assertEqual(first["asks"], 32)
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["calls_today"], 32)
            (root / ".umwayi" / "goal-tree.json").unlink()
            state["proven"] = {}
            (root / ".umwayi" / "goal-grow.json").write_text(json.dumps(state), encoding="utf-8")
            second = goalgrow.grow(root, ManyGapsPanel(3), TODAY, max_per_day=100)
            self.assertEqual(second["stopped"], "calls")
            self.assertEqual(second["asks"], 28)
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["calls_today"], 60)
        finally:
            tmp.cleanup()

    def test_a_new_day_resets_the_calls_count(self):
        tmp, root = planted_root()
        try:
            first = goalgrow.grow(root, EmptyProvenPanel(), TODAY)
            self.assertEqual(first["stopped"], "empty")
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["calls_today"], 5)
            text = (root / "main-goal.md").read_text(encoding="utf-8")
            (root / "main-goal.md").write_text(text + "\nOne more sentence.\n", encoding="utf-8")
            second = goalgrow.grow(root, EmptyProvenPanel(), NEXT_DAY)
            self.assertEqual(second["stopped"], "empty")
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["day"], NEXT_DAY)
            self.assertEqual(state["calls_today"], 5)
            self.assertEqual(state["asked_today"], 2)
        finally:
            tmp.cleanup()

    def test_grow_due_refuses_with_calls_and_states_the_numbers(self):
        from deploy import maingoal
        tmp, root = planted_root()
        try:
            (root / "main-goal.md").write_text(
                "# Shop\n\nA shop.\n\n## Where this ends\n\n- The front lists goods.\n\n"
                "## Current module\n\nShop\n\n## Shop\n\nThe front.\n", encoding="utf-8")
            goaltree.write(root, goaltree.new_tree("Shop", "Shop work", "Aims.", ["src/"], TODAY))
            (root / ".umwayi").mkdir(exist_ok=True)
            (root / ".umwayi" / "goal-grow.json").write_text(
                json.dumps({"day": TODAY, "asked_today": 0, "calls_today": 60}), encoding="utf-8")
            out = []
            result = maingoal.grow_due(root, when=TODAY, out=out.append)
            self.assertEqual((result["ran"], result["word"]), (False, "calls"))
            self.assertEqual(out, ["Main goal: grow --auto asked 60 of 60 helper calls today."])
        finally:
            tmp.cleanup()


class CrashCountTests(unittest.TestCase):
    def test_a_crash_on_the_third_call_leaves_three_on_disk(self):
        tmp, root = planted_root()
        try:
            panel = CrashAfterTwo()
            with self.assertRaises(KeyboardInterrupt):
                goalgrow.grow(root, panel, TODAY)
            self.assertEqual(panel.calls, ["there", "gaps", "proven"])
            state = json.loads((root / ".umwayi" / "goal-grow.json").read_text(encoding="utf-8"))
            self.assertEqual(state["day"], TODAY)
            self.assertEqual(state["calls_today"], 3)
            self.assertEqual(state["asked_today"], 2)
        finally:
            tmp.cleanup()


class RequeueLogTests(LoopCase):
    def test_a_requeue_writes_one_logbook_entry_with_goal_task_and_reason(self):
        goal = self.g_ready(1)
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "needs owner", "stale", when=self.when, now=self.clock())
        st = goalloop._State()
        with mock.patch.object(gr.gg, "stale", return_value=False):
            goalloop._requeue_stale(self.ctx(), st)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("queued", "root_current"))
        added = [p.added for p in self.entries()]
        self.assertIn("requeued %s T-01 root_current" % goal, added)


class NeverRequeueTests(LoopCase):
    def move_and_try(self, new_state, reason):
        goal = self.g_ready(1)
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", new_state, reason, when=self.when, now=self.clock())
        st = goalloop._State()
        with mock.patch.object(gr.gg, "stale", return_value=False):
            goalloop._requeue_stale(self.ctx(), st)
        return goal

    def test_a_stopped_owner_task_is_never_requeued(self):
        self.assertEqual(gp.reason_for("owner_stop"), ("stopped", "owner"))
        goal = self.g_ready(1)
        gs.change_state(self.root, goal, "T-01", "stopped", "owner", when=self.when, now=self.clock())
        st = goalloop._State()
        with mock.patch.object(gr.gg, "stale", return_value=False):
            goalloop._requeue_stale(self.ctx(), st)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "owner"))

    def test_a_fix_cap_task_is_never_requeued(self):
        self.assertEqual(gp.reason_for("fix_cap"), ("needs owner", "fix_cap"))
        goal = self.move_and_try("needs owner", "fix_cap")
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "fix_cap"))

    def test_a_pr_closed_task_is_never_requeued(self):
        self.assertEqual(gp.reason_for("pull_request_closed"), ("needs owner", "pr_closed"))
        goal = self.move_and_try("needs owner", "pr_closed")
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "pr_closed"))

    def test_a_budget_task_is_never_requeued(self):
        self.assertEqual(gp.reason_for("task_budget_spent"), ("failed", "budget"))
        goal = self.move_and_try("failed", "budget")
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("failed", "budget"))


class EmptyLogTests(unittest.TestCase):
    def test_a_dead_guide_writes_the_agent_role_and_count(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, EmptyProvenPanel(), TODAY, guide="my-guide")
            self.assertEqual(found["stopped"], "empty")
            self.assertIn("my-guide", found["line"])
            self.assertIn("(guide)", found["line"])
            self.assertIn("3 times", found["line"])
            text = (root / "LOGBOOK.md").read_text(encoding="utf-8")
            self.assertIn("my-guide", text)
            self.assertIn("(guide)", text)
            self.assertIn("3 times", text)
        finally:
            tmp.cleanup()

    def test_a_dead_judge_writes_the_agent_role_and_count(self):
        tmp, root = planted_root()
        try:
            def _ask(role, prompt):
                match = NONCE_RE.search(prompt)
                nonce = match.group(1) if match else "00"
                head = "thinking.\nNonce: %s\n" % nonce
                if role == "there":
                    return head + "row 1|no|||not yet\nrow 2|no|||not yet"
                if role == "gaps":
                    return head + gap_line("Front lists goods", "src/") + "\n" + gap_line("Till counts", "db/")
                if role == "proven":
                    return head
                if role == "split":
                    return head + "no split here"
                if role == "judge":
                    return ""
                raise AssertionError(role)
            found = goalgrow.grow(root, _ask, TODAY, guide="my-guide", judges=("j-one", "j-two"))
            self.assertEqual(found["stopped"], "empty")
            self.assertIn("(judge)", found["line"])
            self.assertIn("3 times", found["line"])
            text = (root / "LOGBOOK.md").read_text(encoding="utf-8")
            self.assertIn("(judge)", text)
            self.assertIn("3 times", text)
            self.assertTrue("j-one" in text or "j-two" in text)
        finally:
            tmp.cleanup()


class G299SourceTests(unittest.TestCase):
    def test_the_changed_sources_parse_on_python_3_10(self):
        import ast as _ast
        repo = Path(__file__).resolve().parents[1]
        for rel in ("umwayi/goalgrow.py", "umwayi/goalloop.py", "deploy/maingoal.py"):
            _ast.parse((repo / rel).read_text(encoding="utf-8"), feature_version=(3, 10))


if __name__ == "__main__":
    unittest.main()
