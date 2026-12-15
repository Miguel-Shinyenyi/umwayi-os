"""Muse try 7, step 8 (2026-12-15): what went wrong since the last ask.

`umwayi/goalevidence.py` gathers, per area of the code map, what went
wrong since the last ask: refused records and why, waits for the owner,
fix tries, conflicts, tasks the run gave up on, and findings of a scan.
The list keys one ask so the same state is never asked twice, with a
bound on asks per day. These tests run on the planted web front and
database of tests/planted.py, never on Python files and never on this
repository own tree, except one test that runs gather on this repository
real map with events invented for three real areas.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goalevidence, goaltree  # noqa: E402

TODAY = "2026-12-15"
SINCE = "2026-12-08"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def task(files, state="merged", reason="observed", day=TODAY, events=(), dropped=False):
    """One task record in the shape the goal state files use."""
    return {"id": "T-01", "state": state, "reason": reason, "dropped": dropped,
            "packet": {"files": list(files)}, "day": day, "events": list(events)}


def goal(refused="", created=0, day=TODAY):
    """One goal record in the shape the goal state files use."""
    return {"goal": "G-0007", "refused": refused, "created": created, "day": day}


def fix_try(result, n=1):
    return {"kind": "fix_try", "data": {"try_n": n, "result": result}}


def planted_week():
    """A week of records on the planted web front and database: the src
    area carries three refusals, the db area one, and the page one scan
    finding. No Python file is named anywhere."""
    return [
        (goal("builder", day="2026-12-08"), [task(["src/cart.ts"], day="2026-12-08")]),
        (goal("builder", day="2026-12-10"), [task(["src/cart.ts"], day="2026-12-10")]),
        (goal("builder", day="2026-12-12"),
         [task(["src/cart.ts"], state="failed", reason="tests", day="2026-12-12",
               events=[fix_try("failed"), fix_try("failed", 2)])]),
        (goal("", day="2026-12-09"), [task(["db/schema.sql"], day="2026-12-09")]),
        (goal("context", day="2026-12-11"), [task(["db/schema.sql"], day="2026-12-11")]),
        (goal("", day="2026-12-13"),
         [task(["db/schema.sql"], state="needs owner", reason="ask", day="2026-12-13")]),
    ]


def planted_map(root):
    return codemap.build(root)


class Step08WeekTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        self.code_map = planted_map(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_python_file_is_named_in_the_week(self):
        for _, tasks in planted_week():
            for one in tasks:
                for path in one["packet"]["files"]:
                    self.assertFalse(path.endswith(".py"), path)

    def test_the_area_with_the_most_refusals_comes_first(self):
        events = goalevidence.events_from_goal_records(planted_week())
        events.append({"kind": "scan", "area": ["public/index.html"],
                       "day": "2026-12-14", "word": "missing"})
        gathered = goalevidence.gather(events, self.code_map, SINCE)
        self.assertEqual(gathered[0]["area"], "src")
        self.assertEqual(gathered[0]["kinds"]["refused"], 3)
        names = [rec["area"] for rec in gathered]
        self.assertEqual(names, sorted(names, key=lambda n: (
            -next(r["total"] for r in gathered if r["area"] == n), n)))

    def test_events_before_since_do_not_count(self):
        events = goalevidence.events_from_goal_records(planted_week())
        full = {r["area"]: r["total"] for r in goalevidence.gather(events, self.code_map, SINCE)}
        late = {r["area"]: r["total"] for r in goalevidence.gather(events, self.code_map, "2026-12-12")}
        self.assertLess(sum(late.values()), sum(full.values()))
        self.assertEqual(late.get("src"), 4)
        self.assertEqual(late.get("db"), 1)

    def test_an_event_with_no_area_counts_as_outside(self):
        events = [{"kind": "refused", "area": [], "day": TODAY, "word": "builder"}]
        gathered = goalevidence.gather(events, self.code_map, SINCE)
        self.assertEqual([(r["area"], r["total"]) for r in gathered], [("outside", 1)])

    def test_a_bad_event_is_left_out(self):
        good = {"kind": "refused", "area": ["src/cart.ts"], "day": TODAY, "word": "builder"}
        bad = [{"kind": "nope", "area": ["src/cart.ts"], "day": TODAY, "word": "builder"},
               {"kind": "refused", "area": ["src/cart.ts"], "day": "not a day", "word": "builder"},
               {"kind": "refused", "area": ["src/cart.ts"], "day": TODAY, "word": ""},
               "a string is not an event"]
        gathered = goalevidence.gather([good] + bad, self.code_map, SINCE)
        self.assertEqual(sum(r["total"] for r in gathered), 1)


class Step08RecordsTests(unittest.TestCase):
    def test_a_refused_goal_gives_a_refused_event_with_its_word(self):
        events = goalevidence.events_from_goal_records(
            [(goal("builder", day="2026-12-10"), [task(["src/cart.ts"], day="2026-12-10")])])
        self.assertEqual(events, [{"kind": "refused", "area": ["src/cart.ts"],
                                   "day": "2026-12-10", "word": "builder"}])

    def test_stopped_failed_and_owner_tasks_each_give_one_event(self):
        tasks = [task(["src/cart.ts"], state="failed", reason="tests", day="2026-12-09"),
                 task(["db/schema.sql"], state="stopped", reason="owner", day="2026-12-10"),
                 task(["db/schema.sql"], state="needs owner", reason="ask", day="2026-12-11")]
        events = goalevidence.events_from_goal_records([(goal(day="2026-12-11"), tasks)])
        self.assertEqual([(e["kind"], e["word"]) for e in events],
                         [("failed", "tests"), ("stopped", "owner"), ("owner", "ask")])
        self.assertEqual([e["area"] for e in events],
                         [["src/cart.ts"], ["db/schema.sql"], ["db/schema.sql"]])

    def test_fix_tries_give_fix_events_and_nothing_else(self):
        tasks = [task(["src/cart.ts"], state="failed", reason="tests", day="2026-12-12",
                      events=[fix_try("failed"), fix_try("passed", 2),
                              {"kind": "fix_try", "data": {"try_n": 3, "result": "bogus"}},
                              {"kind": "started", "data": {}}])]
        events = goalevidence.events_from_goal_records([(goal(day="2026-12-12"), tasks)])
        self.assertEqual([(e["kind"], e["word"]) for e in events],
                         [("failed", "tests"), ("fix", "failed"), ("fix", "passed")])

    def test_a_dropped_task_and_a_merged_task_give_nothing(self):
        tasks = [task(["src/cart.ts"], dropped=True),
                 task(["db/schema.sql"], state="merged", reason="observed")]
        self.assertEqual(goalevidence.events_from_goal_records([(goal(), tasks)]), [])

    def test_a_goal_with_no_usable_day_falls_back_to_the_given_day(self):
        events = goalevidence.events_from_goal_records(
            [({"goal": "G-0007", "refused": "builder", "created": -1}, [])], day="2026-12-14")
        self.assertEqual(events[0]["day"], "2026-12-14")


class Step08LinesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        self.code_map = planted_map(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lines_hold_fixed_words_and_counts_only(self):
        events = goalevidence.events_from_goal_records(planted_week())
        gathered = goalevidence.gather(events, self.code_map, SINCE)
        lines = goalevidence.evidence_lines(gathered, 10)
        text = "\n".join(lines)
        self.assertIn("src", text)
        for path in ("src/cart.ts", "db/schema.sql"):
            self.assertNotIn(path, text)
        self.assertNotIn("Sell goods", text)
        src = next(line for line in lines if line.startswith("src:"))
        self.assertIn("refused 3", src)

    def test_lines_are_cut_to_the_limit(self):
        events = goalevidence.events_from_goal_records(planted_week())
        gathered = goalevidence.gather(events, self.code_map, SINCE)
        self.assertGreater(len(gathered), 1)
        lines = goalevidence.evidence_lines(gathered, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("src:"))


class Step08AskTests(unittest.TestCase):
    def tree(self):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.", ["src/"], TODAY)
        return goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                                  ["src/cart.ts"], checks=["true"])

    def test_the_same_state_asks_nothing_new(self):
        gathered = [{"area": "src", "total": 3, "kinds": {"refused": 3}, "words": {"builder": 3}}]
        key = goalevidence.ask_key("Sell goods", self.tree(), gathered)
        self.assertEqual(key, goalevidence.ask_key("Sell goods", self.tree(), gathered))
        self.assertEqual(goalevidence.should_ask(key, [key], TODAY, 0, 3), (False, "same"))

    def test_the_day_bound_gives_limit(self):
        self.assertEqual(goalevidence.should_ask("a new key", [], TODAY, 3, 3), (False, "limit"))
        self.assertEqual(goalevidence.should_ask("a new key", ["old"], TODAY, 1, 3), (True, "new"))

    def test_a_changed_tree_gives_new(self):
        gathered = [{"area": "src", "total": 3, "kinds": {"refused": 3}, "words": {"builder": 3}}]
        first = goalevidence.ask_key("Sell goods", self.tree(), gathered)
        changed = goaltree.add_child(self.tree(), "1", "Page work", "Do the page work.",
                                     ["src/page.ts"], checks=["true"])
        second = goalevidence.ask_key("Sell goods", changed, gathered)
        self.assertNotEqual(first, second)
        self.assertEqual(goalevidence.should_ask(second, [first], TODAY, 0, 3), (True, "new"))

    def test_the_key_is_stable_hex(self):
        import re
        gathered = [{"area": "src", "total": 1, "kinds": {"fix": 1}, "words": {"failed": 1}}]
        key = goalevidence.ask_key("Sell goods", self.tree(), gathered)
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", key))


class Step08RealMapTests(unittest.TestCase):
    def test_events_for_three_real_areas_gather_and_render(self):
        code_map = codemap.build(REPO)
        areas = [a["area"] for a in code_map["areas"] if a["area"] != "."]
        chosen = sorted(areas)[:3]
        self.assertEqual(len(chosen), 3)
        by_area = {a["area"]: a for a in code_map["areas"]}
        events = []
        for name in chosen:
            paths = sorted(e["path"] for e in by_area[name]["files"])[:2]
            self.assertTrue(paths, name)
            events.append({"kind": "refused", "area": [paths[0]], "day": TODAY, "word": "builder"})
            events.append({"kind": "scan", "area": paths, "day": TODAY, "word": "missing"})
        start = time.monotonic()
        gathered = goalevidence.gather(events, code_map, "2026-01-01")
        lines = goalevidence.evidence_lines(gathered, 10)
        elapsed = time.monotonic() - start
        self.assertEqual({r["area"] for r in gathered}, set(chosen))
        for rec in gathered:
            self.assertEqual(rec["total"], 2)
            self.assertEqual(rec["kinds"], {"refused": 1, "scan": 1})
        text = "\n".join(lines)
        for name in chosen:
            self.assertIn(name, text)
        for event in events:
            for path in event["area"]:
                self.assertNotIn(path, text)
        self.assertLess(elapsed, 10)


class Step08SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalevidence.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalevidence.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library(self):
        source = (REPO / "umwayi" / "goalevidence.py").read_text(encoding="utf-8")
        std = set(sys.stdlib_module_names)
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top == "umwayi", name)


if __name__ == "__main__":
    unittest.main()
