"""G-0672q: the owner's flow with no person in it (Q-1316, Q-1329, Q-1330, Q-1317, Q-1331, Q-1318, Q-1332).

Made up helpers only: no network, no subprocess, no real code map. What is shown: the stand-in talk agrees a main goal
through the one writer and never rewrites an owner's file; the grow pass may start with no tree; an existing project is
taken in with a code map, a bigger context and a Refactor module first; the prior art of accepted plans is kept as notes
that the research block, the collection check and the orientation know."""
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from deploy import absorb, driver, maingoal
from deploy import projects as pj
from umwayi import goalnotes, orient, research

WHEN = "2026-12-25"
DRAFT = ("# Main goal\n\nA small shop.\n\n## Where this ends\n\nThe shop sells one item.\n\n## Core\n\nThe item list.\n\n"
         "## Current module\n\nCore\n")
BETTER = DRAFT.replace("A small shop.", "A small shop that sells books.\n\n## Orders\n\nOrders rest on the core.")


def panel_run(views, guide_draft=BETTER, calls=None):
    """Made up members: `views` maps a name to a view word or a list of words (one a round). The guide answers a draft line."""
    def run(root, agent, prompt):
        if calls is not None:
            calls.append((agent, prompt))
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        if agent == "guide":
            if guide_draft is None:
                return "no tagged line"
            return f"{maingoal.DRAFT_TAG} {nonce} " + json.dumps({"draft": guide_draft})
        v = views[agent]
        v = v.pop(0) if isinstance(v, list) else v
        return f"{maingoal.VIEW_TAG} {nonce} " + json.dumps({"feasible": v, "why": f"{agent} says {v}",
                                                           "change": ["add the orders module"], "ask": ["who buys?"]})
    return run


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0672q-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        (self.root / ".umwayi").mkdir(parents=True)
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        self.out = []
        self.draft = self.root / maingoal.DRAFT_FILE

    def talk(self, views, guide_draft=BETTER, calls=None):
        return maingoal.standin_talk(self.root, "guide", ["a", "b", "c"], WHEN, run=panel_run(views, guide_draft, calls),
                                     out=self.out.append)


class StandinTalkTests(Case):
    def test_a_yes_from_the_panel_writes_the_file_through_the_talk_with_the_stand_in_note(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        calls = []
        self.assertTrue(self.talk({"a": "yes", "b": "yes", "c": "partly"}, calls=calls))
        text = (self.root / maingoal.FILE).read_text(encoding="utf-8")
        self.assertIn(maingoal.STANDIN_NOTE, text)
        self.assertIn("The panel's verdict: yes", text)
        self.assertNotIn("guide", [c[0] for c in calls])  # a yes needs no rewrite

    def test_a_partly_is_rewritten_once_by_the_guide_with_the_panel_changes_and_then_agreed(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        calls = []
        self.assertTrue(self.talk({"a": "partly", "b": "partly", "c": "partly"}, calls=calls))
        text = (self.root / maingoal.FILE).read_text(encoding="utf-8")
        self.assertIn("## Orders", text)  # the module the guide added is in the agreed file
        prompt = next(p for a, p in calls if a == "guide")
        self.assertIn("add the orders module", prompt)  # what the panel said is data for the guide
        self.assertIn("modules", prompt)
        self.assertEqual(self.draft.read_text(encoding="utf-8"), BETTER)

    def test_a_guide_draft_out_of_shape_keeps_the_old_draft_and_writes_nothing(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        bad = "# Main goal\n\nno end part\n"
        self.assertFalse(self.talk({"a": "partly", "b": "partly", "c": "partly"}, guide_draft=bad))
        self.assertFalse((self.root / maingoal.FILE).exists())
        self.assertEqual(self.draft.read_text(encoding="utf-8"), DRAFT)
        self.assertTrue(any("not in the shape" in line for line in self.out))

    def test_a_silent_guide_or_no_verdict_writes_nothing(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        self.assertFalse(self.talk({"a": "no", "b": "no", "c": "yes"}, guide_draft=None))
        self.assertFalse((self.root / maingoal.FILE).exists())

    def test_a_main_goal_that_is_there_is_never_rewritten(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        (self.root / maingoal.FILE).write_text("the owner's own text\n", encoding="utf-8")
        self.assertFalse(self.talk({"a": "yes", "b": "yes", "c": "yes"}))
        self.assertEqual((self.root / maingoal.FILE).read_text(encoding="utf-8"), "the owner's own text\n")

    def test_no_draft_or_bad_names_start_nothing(self):
        self.assertFalse(self.talk({"a": "yes", "b": "yes", "c": "yes"}))
        self.draft.write_text(DRAFT, encoding="utf-8")
        self.assertFalse(maingoal.standin_talk(self.root, "guide", ["a", "a", "c"], WHEN, run=panel_run({}), out=self.out.append))

    def test_the_owner_path_still_needs_a_terminal(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        ok = maingoal.talk(self.root, self.draft, ["a", "b", "c"], WHEN, run=panel_run({"a": "yes", "b": "yes", "c": "yes"}),
                           read_line=lambda _p: "agree", out=self.out.append, tty=lambda: False)
        self.assertFalse(ok)
        self.assertFalse((self.root / maingoal.FILE).exists())

    def test_parse_draft_is_closed(self):
        good = f'{maingoal.DRAFT_TAG} n1 {json.dumps({"draft": "# Main goal"})}'
        self.assertEqual(maingoal.parse_draft(good, "n1"), "# Main goal\n")
        self.assertIsNone(maingoal.parse_draft(good, "n2"))
        self.assertIsNone(maingoal.parse_draft(f'{maingoal.DRAFT_TAG} n1 {{"draft": 3}}', "n1"))
        self.assertIsNone(maingoal.parse_draft(f'{maingoal.DRAFT_TAG} n1 {{"draft": "x", "more": 1}}', "n1"))


class GrowDueTests(Case):
    def run_due(self, **kw):
        (self.root / maingoal.FILE).write_text(DRAFT, encoding="utf-8")
        with mock.patch.object(maingoal, "grow", return_value={"line": "grew", "stopped": ""}) as grown, \
                mock.patch.object(maingoal, "_resolve_auto", return_value=(["guide"], ["a", "b", "c"], "flags")), \
                mock.patch("deploy.shadow.judges_for") as judges:
            judges.return_value.judges = ("a", "b")
            result = maingoal.grow_due(self.root, when=WHEN, out=self.out.append, **kw)
        return result, grown

    def test_no_tree_stops_as_before(self):
        result, grown = self.run_due()
        self.assertEqual(result["word"], "no_tree")
        grown.assert_not_called()

    def test_make_tree_lets_the_pass_start_with_no_tree(self):
        result, grown = self.run_due(make_tree=True)
        self.assertTrue(result["ran"])
        grown.assert_called_once()


class DriverTests(Case):
    def driver(self):
        p = replace(pj.Project("toy", "self", "o/r", "umwayi/", "v", "queue.md", 1000, "0 3 * * *", True),
                    panel=("a", "b", "c"), guides=("guide",))
        d = driver.Driver(p, self.home, out=self.out.append, today=lambda: WHEN)
        d.root = self.root
        return d

    def test_a_project_without_a_panel_does_nothing(self):
        d = self.driver()
        d.p = replace(d.p, panel=())
        self.draft.write_text(DRAFT, encoding="utf-8")
        self.assertFalse(d.shadow_flow())

    def test_a_draft_is_talked_over_and_a_day_allows_two_talks(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        d = self.driver()
        self.assertTrue(d.shadow_flow(run=panel_run({"a": "no", "b": "no", "c": "no"}, guide_draft=None)))
        self.assertTrue(d.shadow_flow(run=panel_run({"a": "no", "b": "no", "c": "no"}, guide_draft=None)))
        self.assertFalse(d.shadow_flow(run=panel_run({"a": "yes", "b": "yes", "c": "yes"})))  # the third try of the day
        self.assertFalse((self.root / maingoal.FILE).exists())

    def test_a_good_talk_writes_the_main_goal_and_the_next_slice_starts_the_grow_thread(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        d = self.driver()
        self.assertTrue(d.shadow_flow(run=panel_run({"a": "yes", "b": "yes", "c": "yes"})))
        self.assertTrue((self.root / maingoal.FILE).exists())
        seen = []
        with mock.patch.object(maingoal, "grow_due", side_effect=lambda *a, **k: seen.append(k) or {}):
            self.assertTrue(d.shadow_flow())
            d._grow_thread.join(5)
        self.assertTrue(seen and seen[0]["make_tree"] is True and seen[0]["guides"] == ["guide"])

    def test_the_switch_turns_it_off(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        d = self.driver()
        d.environ = dict(d.environ, UMWAYI_STANDIN_FLOW="0")
        self.assertFalse(d.shadow_flow(run=panel_run({"a": "yes", "b": "yes", "c": "yes"})))


RECORD = {"areas": [{"area": "src", "files": [
    {"path": "src/big.py", "lang": "py", "lines": 900, "bytes": 30000, "tests_total": 2, "tests": ["tests/test_big.py"]},
    {"path": "src/bare.py", "lang": "py", "lines": 120, "bytes": 4000},
    {"path": "tests/test_big.py", "lang": "py", "lines": 50, "bytes": 1000}]}], "skipped": [], "rules_file": False}


class AbsorbTests(Case):
    def test_it_writes_the_map_the_marker_and_a_draft_with_the_refactor_module_first(self):
        (self.root / "README.md").write_text("# Shop\n\nA shop of books.\n", encoding="utf-8")
        result = absorb.absorb(self.root, today=WHEN, out=self.out.append, build=lambda root: RECORD)
        self.assertTrue(result["ok"] and result["draft"])
        self.assertTrue((self.root / ".umwayi" / "code-map.json").is_file())
        self.assertTrue(orient.absorbed(self.root))
        text = self.draft.read_text(encoding="utf-8")
        self.assertIn("## Refactor", text)
        self.assertIn("big: src/big.py (900 lines)", text)
        self.assertIn("no test found: src/bare.py", text)
        self.assertNotIn("test_big.py (50", text)  # a test file is no candidate
        self.assertEqual(maingoal._current_name(text), "Refactor")
        self.assertEqual(maingoal.current_module(text), "Refactor")  # the draft is in the shape the talk needs

    def test_a_draft_or_main_goal_that_is_there_is_not_replaced(self):
        self.draft.write_text(DRAFT, encoding="utf-8")
        result = absorb.absorb(self.root, today=WHEN, out=self.out.append, build=lambda root: RECORD)
        self.assertTrue(result["ok"] and not result["draft"])
        self.assertEqual(self.draft.read_text(encoding="utf-8"), DRAFT)

    def test_a_map_that_cannot_be_built_writes_nothing(self):
        def boom(root):
            raise RuntimeError("no git")
        result = absorb.absorb(self.root, today=WHEN, out=self.out.append, build=boom)
        self.assertFalse(result["ok"])
        self.assertFalse(orient.absorbed(self.root))

    def test_the_command_runs_the_stand_in_talk_with_a_guide_and_a_panel(self):
        (self.root / "README.md").write_text("# Shop\n\nA shop of books.\n", encoding="utf-8")
        run = panel_run({"a": "yes", "b": "yes", "c": "yes"})
        code = absorb.main([str(self.root), "--guide", "guide", "--panel", "a,b,c"], out=self.out.append, build=lambda r: RECORD,
                           today=WHEN, run=run)
        self.assertEqual(code, 0)
        self.assertIn("Refactor", (self.root / maingoal.FILE).read_text(encoding="utf-8"))
        self.assertEqual(absorb.main(["x"], out=self.out.append), 64)

    def test_an_absorbed_project_gets_a_bigger_context(self):
        (self.root / "README.md").write_text("# Shop\n" + "".join(f"line {i}\n" for i in range(90)), encoding="utf-8")
        plain = orient._context(self.root)
        self.assertNotIn("line 80", plain)
        absorb.absorb(self.root, today=WHEN, out=self.out.append, build=lambda root: RECORD)
        self.assertIn("line 80", orient._context(self.root))


class NotesTests(Case):
    PLAN = json.dumps({"tasks": [
        {"prior_art": "make -- docs/build.md -- rebuild only what changed since the last run"},
        {"prior_art": "none"}]})
    TOPIC = "build a fast cache for the shop pages"

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_accepted_plan_keeps_its_prior_art_once_and_only_good_lines(self):
        self.assertEqual(goalnotes.keep_plan(self.root, self.TOPIC, self.PLAN, WHEN), 1)
        self.assertEqual(goalnotes.keep_plan(self.root, self.TOPIC, self.PLAN, WHEN), 0)  # not twice
        note = goalnotes.notes(self.root)[0]
        self.assertEqual((note["who"], note["source"]), (goalnotes.WHO, "docs/build.md"))
        self.assertIn("rebuild only what changed", note["excerpt"])

    def test_the_next_prompts_carry_the_note_through_the_one_research_block(self):
        goalnotes.keep_plan(self.root, self.TOPIC, self.PLAN, WHEN)
        self.assertIn("rebuild only what changed", research.block(self.root, "a cache for the shop", WHEN))

    def test_a_note_is_no_collection(self):
        goalnotes.keep_plan(self.root, self.TOPIC, self.PLAN, WHEN)
        self.assertTrue(research.needs_collect(self.root, self.TOPIC, WHEN))

    def test_the_cap_keeps_room_for_collected_research(self):
        with mock.patch.object(goalnotes, "MAX_NOTES", 1):
            plan = json.dumps({"tasks": [{"prior_art": "make -- docs/build.md -- rebuild only what changed since then"},
                                         {"prior_art": "git -- docs/git.md -- store content by hash and share it"}]})
            self.assertEqual(goalnotes.keep_plan(self.root, self.TOPIC, plan, WHEN), 1)

    def test_with_research_off_nothing_is_kept(self):
        with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "0"}):
            self.assertEqual(goalnotes.keep_plan(self.root, self.TOPIC, self.PLAN, WHEN), 0)

    def test_a_helper_starts_with_the_stored_research_of_the_main_goal(self):
        (self.root / maingoal.FILE).write_text(DRAFT.replace("A small shop.", "A fast cache for the shop pages."), encoding="utf-8")
        research.append(self.root, "fast cache shop pages", "https://example.org/cache", "Varnish caches whole pages by key.",
                        "research step", WHEN)
        text = orient._research(self.root)
        self.assertIn("Stored research", text)
        self.assertIn("Varnish caches whole pages", text)
        self.assertEqual(orient._research(self.root / "nowhere"), "")


if __name__ == "__main__":
    unittest.main()
