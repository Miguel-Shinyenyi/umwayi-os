"""Muse try 7, step 4 (2026-12-15): the current module of main-goal.md.

`deploy/maingoal.py` reads the module the file names under `## Current
module`: `current_module` returns it, or raises ModuleError with `none` (no
line or an empty one) or `unknown` (not a heading of a module in the file).
`ask` and the talk refuse before any helper runs when the module is bad, an
answer that names a row of another module adds no row (dropped and counted
in one line), and `module_root` says whether a tree record root title is
the current module (`same`, `other`, `empty`).

These tests run on a planted web project (a shop front and a store base, no
Python and no umwayi-os names) and on a fixture copy of a goal root
main-goal.md written to a new folder, plus the repo goal root file itself
when it is readable (skipped when absent).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from deploy import maingoal  # noqa: E402
from umwayi import goaltree  # noqa: E402

WHEN = "2026-12-15"
TODAY = "2026-12-15"

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "The front lists goods and the till counts them.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
    "\n"
    "- Show the list of goods.\n"
    "\n"
    "## Store base\n"
    "\n"
    "The stored goods and the till.\n"
    "\n"
    "- Count the goods in the till.\n"
)

REAL_COPY = (
    "# Corner Shop\n"
    "\n"
    "A corner shop site and its store, kept as a fixture copy of a goal root file.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "The site lists goods and the store counts them.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The pages buyers see.\n"
    "\n"
    "## Store base\n"
    "\n"
    "The goods and the till behind the pages.\n"
)


def guide(answer):
    """A made up guide: it answers with `answer` on the tagged line, with the nonce of the question."""
    def run(root, agent, prompt):
        run.prompts.append(prompt)
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return f"Some thinking first.\n{maingoal.TAG} {nonce} {json.dumps(answer)}"
    run.prompts = []
    return run


def member(views):
    """Made up panel members: `views` maps a name to the view it gives."""
    def run(root, agent, prompt):
        run.prompts.append((agent, prompt))
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return f"{maingoal.VIEW_TAG} {nonce} " + json.dumps({"feasible": views[agent],
                                                            "why": f"{agent} thinks yes",
                                                            "change": [], "ask": []})
    run.prompts = []
    return run


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-module-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.root.mkdir()
        self.out = []

    def write(self, text=SHOP_GOAL):
        (self.root / maingoal.FILE).write_text(text, encoding="utf-8")

    def titles(self):
        from umwayi import taskqueue
        return [r.title for r in taskqueue.open_tasks(self.root)]


class Step04CurrentModuleTests(Case):
    def test_the_named_module_is_returned(self):
        self.assertEqual(maingoal.current_module(SHOP_GOAL), "Shop front")
        self.assertEqual(maingoal.modules(SHOP_GOAL), ["Shop front", "Store base"])

    def test_no_line_or_an_empty_one_is_none(self):
        for bad in (SHOP_GOAL.replace("## Current module\n\nShop front\n", ""),
                    SHOP_GOAL.replace("Shop front\n\n## Shop front", "\n\n## Shop front"),
                    SHOP_GOAL.replace("## Current module\n\nShop front\n",
                                      "## Current module\n\n## Shop front\n")):
            with self.assertRaises(maingoal.ModuleError) as cm:
                maingoal.current_module(bad)
            self.assertEqual(cm.exception.word, "none")
            self.assertEqual(str(cm.exception), maingoal.MODULE_LINES["none"])

    def test_a_name_that_is_no_module_heading_is_unknown(self):
        bad = SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front")
        with self.assertRaises(maingoal.ModuleError) as cm:
            maingoal.current_module(bad)
        self.assertEqual(cm.exception.word, "unknown")
        self.assertIn('## Till side', str(cm.exception))
        self.assertNotIn("\n", str(cm.exception))

    def test_the_fixed_lines_are_single_lines_with_no_path(self):
        for word in ("none", "unknown"):
            line = maingoal.MODULE_LINES[word]
            self.assertNotIn("\n", line)
            self.assertNotIn(str(self.root), line)
            self.assertNotIn("Shop front", line.replace("current module", ""))

    def test_fixed_parts_are_not_modules_and_the_heading_case_does_not_matter(self):
        text = SHOP_GOAL.replace("## Current module", "## CURRENT MODULE")
        self.assertEqual(maingoal.current_module(text), "Shop front")
        for fixed in ("Where this ends", "Context", "What the panel said"):
            self.assertNotIn(fixed, maingoal.modules(SHOP_GOAL + f"\n## {fixed}\n"))


class Step04AskRefusalTests(Case):
    def test_ask_with_no_current_module_spends_nothing(self):
        self.write(SHOP_GOAL.replace("## Current module\n\nShop front\n", ""))
        run = guide({"there": False, "left": [{"title": "Show goods", "what": "Show them."}]})
        with self.assertRaises(maingoal.ModuleError) as cm:
            maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertEqual(cm.exception.word, "none")
        self.assertEqual(run.prompts, [])
        self.assertEqual(self.titles(), [])

    def test_ask_with_an_unknown_module_spends_nothing(self):
        self.write(SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front"))
        run = guide({"there": False, "left": [{"title": "Show goods", "what": "Show them."}]})
        with self.assertRaises(maingoal.ModuleError) as cm:
            maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertEqual(cm.exception.word, "unknown")
        self.assertEqual(run.prompts, [])

    def test_the_talk_refuses_before_any_member_reads(self):
        draft = self.root.parent / "draft.md"
        draft.write_text(SHOP_GOAL.replace("## Current module\n\nShop front\n", ""), encoding="utf-8")
        run = member({"a": "yes", "b": "yes", "c": "yes"})
        with self.assertRaises(maingoal.ModuleError) as cm:
            maingoal.talk(self.root, draft, ["a", "b", "c"], WHEN, run=run,
                          read_line=lambda _p: "agree", out=self.out.append, tty=lambda: True)
        self.assertEqual(cm.exception.word, "none")
        self.assertEqual(run.prompts, [])

    def test_the_command_says_the_fixed_line(self):
        self.write(SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front"))
        code = maingoal.main([str(self.root), "--ask", "g"], out=self.out.append,
                             run=guide({"there": True, "left": []}), today=WHEN)
        self.assertEqual(code, 2)
        self.assertTrue(any('## Till side' in line and "not a module of the main goal" in line for line in self.out), self.out)

    def test_the_unknown_line_names_the_heading_and_the_none_line_is_unchanged(self):
        self.assertEqual(maingoal.MODULE_LINES["none"], "refused: the main goal names no current module")
        bad = SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front")
        with self.assertRaises(maingoal.ModuleError) as cm:
            maingoal.current_module(bad)
        line = str(cm.exception)
        self.assertEqual(cm.exception.word, "unknown")
        self.assertTrue(line.startswith("refused: the current module is not a module of the main goal. "), line)
        self.assertIn('## Till side', line)
        self.assertNotIn("\n", line)
        self.assertLessEqual(len(line), 300)
        self.assertEqual(maingoal.unknown_line("  Till   side\nnext"), maingoal.unknown_line("Till side next"))
        self.assertNotIn("\n", maingoal.unknown_line("a\nb"))
        self.assertIn('## Till side', maingoal.unknown_line("Till side"))
        long_line = maingoal.unknown_line("x" * 200)
        self.assertNotIn("\n", long_line)
        self.assertLessEqual(len(long_line), len(maingoal.MODULE_LINES["unknown"]) + 60)

    def test_the_unknown_dry_run_line_names_the_heading(self):
        import tempfile
        from tests.planted import make_planted_project
        from umwayi import goalgrow
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-dry-")
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            (root / "main-goal.md").write_text(
                SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front"), encoding="utf-8")
            lines = goalgrow.dry_run(root)
            self.assertEqual(len(lines), 1)
            self.assertIn("unknown", lines[0])
            self.assertIn('## Till side', lines[0])
            self.assertNotIn("\n", lines[0])
            (root / "main-goal.md").write_text(
                SHOP_GOAL.replace("## Current module\n\nShop front\n", ""), encoding="utf-8")
            lines = goalgrow.dry_run(root)
            self.assertEqual(lines, ["tree grow: the main goal names no current module (none)."])
        finally:
            tmp.cleanup()

    def test_tree_grow_dry_run_through_the_command_names_the_heading(self):
        import io
        import tempfile
        from tests.planted import make_planted_project
        from umwayi import cli
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-dry-")
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            (root / "main-goal.md").write_text(
                SHOP_GOAL.replace("Shop front\n\n## Shop front", "Till side\n\n## Shop front"), encoding="utf-8")
            out = io.StringIO()
            code = cli.main(["--root", str(root), "tree", "grow", "--dry-run"], out=out)
            self.assertEqual(code, 0)
            self.assertIn("unknown", out.getvalue())
            self.assertIn('## Till side', out.getvalue())
        finally:
            tmp.cleanup()


class Step04OutsideDropTests(Case):
    def test_a_planted_answer_for_another_module_adds_no_row(self):
        self.write()
        run = guide({"there": False, "left": [
            {"title": "Store: count the till", "what": "Count the goods in the till."},
            {"title": "Show the sale board", "what": "Add the board to the shop front."}]})
        answer = maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertFalse(answer.there)
        self.assertEqual(self.titles(), ["Main goal: Show the sale board"])
        dropped = [line for line in self.out if "outside the current module" in line]
        self.assertEqual(len(dropped), 1, self.out)
        self.assertIn("1", dropped[0])

    def test_a_goal_named_in_its_text_is_dropped_and_rows_in_place_stay(self):
        self.write()
        first = guide({"there": False, "left": [{"title": "Show the list", "what": "List goods in the shop front."}]})
        maingoal.ask(self.root, "g", WHEN, run=first, out=self.out.append)
        self.assertEqual(self.titles(), ["Main goal: Show the list"])
        run = guide({"there": False, "left": [
            {"title": "Count goods", "what": "Count them for the store base till."},
            {"title": "Show the list", "what": "List goods in the shop front again."}]})
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertEqual(self.titles(), ["Main goal: Show the list"])
        self.assertTrue(any("outside the current module" in line for line in self.out), self.out)

    def test_one_ask_writes_one_entry_naming_the_dropped_rows(self):
        self.write()
        run = guide({"there": False, "left": [
            {"title": "Store: count the till", "what": "Count the goods in the till."},
            {"title": "Show the sale board", "what": "Add the board to the shop front."}]})
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertEqual(self.titles(), ["Main goal: Show the sale board"])
        text = (self.root / "LOGBOOK.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("- Source: umwayi main goal"), 1)
        blocks = text.split("- Source: umwayi main goal")
        self.assertEqual(len(blocks), 2)
        self.assertIn("#1 Store: count the till", blocks[1])
        self.assertIn("task rows added", blocks[1])
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)  # asked again: one more entry, same note
        text = (self.root / "LOGBOOK.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("- Source: umwayi main goal"), 2)

    def test_the_dropped_note_is_bounded_with_a_count(self):
        self.assertEqual(maingoal._dropped_note([]), "none")
        self.assertEqual(maingoal._dropped_note([(1, "Store: count the till")]), "#1 Store: count the till")
        many = [(n, "Store row %d" % n) for n in range(1, 46)]
        note = maingoal._dropped_note(many)
        self.assertNotIn("\n", note)
        self.assertTrue(note.endswith("(+5 more)"), note)
        self.assertEqual(note.count("#"), 40)
        self.assertLessEqual(len(note), 40 * 50)


class Step04ModuleRootTests(Case):
    def tree(self, title):
        return goaltree.new_tree(title, title, "Do the work of the module.",
                                 ["src/", "public/"], TODAY)

    def test_same_when_the_root_title_is_the_current_module(self):
        self.assertEqual(maingoal.module_root(self.tree("Shop front"), SHOP_GOAL), "same")

    def test_other_when_the_root_title_is_another_module(self):
        self.assertEqual(maingoal.module_root(self.tree("Store base"), SHOP_GOAL), "other")

    def test_empty_when_the_file_names_no_current_module(self):
        self.assertEqual(maingoal.module_root(self.tree("Shop front"),
                                              SHOP_GOAL.replace("## Current module\n\nShop front\n", "")),
                         "empty")

    def test_it_reads_no_file_and_writes_none(self):
        before = {p for p in self.root.rglob("*")}
        self.assertEqual(maingoal.module_root(self.tree("Shop front"), SHOP_GOAL), "same")
        self.assertEqual({p for p in self.root.rglob("*")}, before)


class Step04RealFileTests(Case):
    def test_the_fixture_copy_of_a_goal_root_file(self):
        path = self.root / maingoal.FILE
        path.write_text(REAL_COPY, encoding="utf-8")
        text = path.read_text(encoding="utf-8")
        self.assertEqual(maingoal.read(self.root), REAL_COPY)
        self.assertEqual(maingoal.current_module(text), "Shop front")
        record = goaltree.new_tree("Shop front", "Shop front", "Do the work of the module.",
                                   ["src/", "public/"], TODAY)
        self.assertEqual(maingoal.module_root(record, text), "same")
        run = guide({"there": False, "left": [
            {"title": "Store: count the till", "what": "Count the goods in the till."},
            {"title": "Show the list", "what": "List goods in the shop front."}]})
        maingoal.ask(self.root, "g", WHEN, run=run, out=self.out.append)
        self.assertEqual(self.titles(), ["Main goal: Show the list"])

    def test_the_repo_goal_root_file_when_readable(self):
        path = REPO / "main-goal.md"
        if not path.is_file():
            self.skipTest("no main-goal.md in the goal root")
        text = path.read_text(encoding="utf-8")
        self.assertEqual(maingoal.current_module(text), maingoal.current_module(text))


if __name__ == "__main__":
    unittest.main()
