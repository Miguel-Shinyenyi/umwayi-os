"""Muse try 7, step 6 (2026-12-15): goals that close the lines not met.

`umwayi/goalgaps.py` asks the panel for goals of the current module
that close each line not met of the step 5 record, with the evidence
lines and the map slice as nonce-tagged data. An answer with clear no
adds no node and lands in the open questions file; an answer for
another module adds nothing. Children are added through the tree
module with no disk write.

These tests run on a planted web project (a shop front and a store
base, no Python and no umwayi-os names) with a real map from
`codemap.build`, and on this repository own map with a fixture copy of
an end text, never on Python files of this repository except through
the map. Standard library and umwayi only.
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
from umwayi import codemap, goalevidence, goalgaps, goaltree  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
GIT_WORDS = ("checkout", "rebase")
MODULE = "Shop front"

ROWS = ["The till counts the goods bought.",
        "The store keeps the goods dry."]


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def small_map():
    def entry(path):
        return {"path": path, "lang": "ts", "bytes": 100, "lines": 10,
                "tests": [], "tests_how": "none", "rules": "yes"}
    return {
        "version": 1,
        "made": TODAY,
        "rules_as": None,
        "rules_file": False,
        "areas": [
            {"area": "db", "files": [entry("db/schema.sql")]},
            {"area": "public", "files": [entry("public/index.html")]},
            {"area": "src", "files": [entry("src/app.ts"), entry("src/cart.ts")]},
        ],
        "skipped": [],
    }


def root_of(claims):
    return goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             list(claims), TODAY)


def evidence():
    events = [{"kind": "refused", "area": ["src/cart.ts"],
               "day": TODAY, "word": "shape"}]
    return goalevidence.evidence_lines(
        goalevidence.gather(events, small_map(), "2026-12-01"), 20)


class Step06PromptTests(unittest.TestCase):
    def test_the_prompt_carries_rows_module_evidence_and_slice_as_nonce_data(self):
        prompt = goalgaps.gap_prompt(ROWS, MODULE, evidence(), small_map(), "n0nce")
        self.assertIn("goal|module|title|aim|area|checks|clear yes or clear no|open question", prompt)
        self.assertIn("Nonce: n0nce", prompt)
        self.assertIn("The till counts the goods bought.", prompt)
        self.assertIn("The store keeps the goods dry.", prompt)
        self.assertIn(MODULE, prompt)
        self.assertIn("src/cart.ts", prompt)
        self.assertIn("data n0nce", prompt)
        self.assertIn("end n0nce", prompt)
        self.assertLessEqual(len(prompt.encode("utf-8")), 60000)

    def test_an_echoed_prompt_never_parses_as_an_answer(self):
        prompt = goalgaps.gap_prompt(ROWS, MODULE, evidence(), small_map(), "n0nce")
        echo = prompt + "\ngoal|%s|Front work|Do the front work.|src/|true|clear yes|\n" % MODULE
        reply = echo + "Nonce: n0nce\ngoal|%s|Front work|Do the front work.|src/|true|clear yes|\n" % MODULE
        goals, _open, dropped = goalgaps.parse_gaps(reply, "n0nce", MODULE, small_map())
        self.assertEqual(len(goals), 1)
        self.assertEqual(dropped, 0)


class Step06ModuleTests(unittest.TestCase):
    def test_a_goal_for_another_module_adds_nothing_and_is_counted(self):
        reply = "goal|Store base|Base work|Do the base work.|db/|true|clear yes|"
        goals, open_questions, dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(goals, [])
        self.assertEqual(open_questions, [])
        self.assertEqual(dropped, 1)

    def test_a_goal_for_the_module_with_a_new_file_adds_nothing(self):
        reply = "goal|Shop front|Front work|Do the front work.|other/|true|clear yes|"
        goals, _open, dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(goals, [])
        self.assertEqual(dropped, 1)


class Step06ClearTests(unittest.TestCase):
    def test_clear_no_adds_no_node_and_lands_in_open_questions(self):
        reply = ("goal|Shop front|Till work|Count the goods at the till.|db/|psql|clear no|"
                 "Which till table holds the count?")
        goals, open_questions, dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(goals, [])
        self.assertEqual(dropped, 0)
        self.assertEqual(len(open_questions), 1)
        self.assertEqual(len(open_questions[0].splitlines()), 1)
        self.assertLessEqual(len(open_questions[0]), goalgaps.OPEN_MAX)
        self.assertIn("Which till table holds the count?", open_questions[0])

    def test_the_open_question_line_holds_no_path(self):
        reply = ("goal|Shop front|Till work|Count the goods at the till.|db/schema.sql|psql --db till|clear no|"
                 "Which till table holds the count?")
        goals, open_questions, _dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(goals, [])
        self.assertEqual(len(open_questions), 1)
        self.assertNotIn("db/schema.sql", open_questions[0])
        self.assertNotIn("psql", open_questions[0])

    def test_clear_yes_gives_a_goal_with_area_and_checks(self):
        reply = "goal|Shop front|Front work|Do the front work.|src/|npm test; npm run lint|clear yes|"
        goals, open_questions, dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(open_questions, [])
        self.assertEqual(dropped, 0)
        self.assertEqual(len(goals), 1)
        self.assertEqual(goals[0]["area"], "src/")
        self.assertEqual(goals[0]["checks"], ["npm test", "npm run lint"])

    def test_checks_must_hold_at_least_one_line(self):
        reply = "goal|Shop front|Front work|Do the front work.|src/||clear yes|"
        goals, open_questions, dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        self.assertEqual(goals, [])
        self.assertEqual(open_questions, [])
        self.assertEqual(dropped, 1)

    def test_at_most_the_width_cap_of_goals_is_kept(self):
        lines = ["goal|Shop front|Kid %d|Do kid %d.|src/|true|clear yes|" % (n, n) for n in range(9)]
        goals, _open, dropped = goalgaps.parse_gaps("\n".join(lines), "zzz", MODULE, small_map())
        self.assertEqual(len(goals), 7)
        self.assertEqual(dropped, 2)


class Step06AddTests(unittest.TestCase):
    def test_clear_no_means_no_child_is_added(self):
        record = root_of(["src/", "db/"])
        reply = ("goal|Shop front|Till work|Count the goods at the till.|db/|psql|clear no|"
                 "Which till table holds the count?")
        goals, open_questions, _dropped = goalgaps.parse_gaps(reply, "zzz", MODULE, small_map())
        made, ids, note = goalgaps.add_goals(record, "1", goals)
        self.assertEqual(ids, [])
        self.assertEqual(note, "")
        self.assertEqual(made, record)
        self.assertEqual(len(open_questions), 1)

    def test_each_goal_becomes_a_child_with_an_id(self):
        record = root_of(["src/", "db/"])
        goals = [{"title": "Front work", "aim": "Do the front work.",
                  "area": "src/", "checks": ["npm test"]},
                 {"title": "Base work", "aim": "Do the base work.",
                  "area": "db/", "checks": ["psql"]}]
        made, ids, note = goalgaps.add_goals(record, "1", goals)
        self.assertEqual(note, "")
        self.assertEqual(ids, ["1.1", "1.2"])
        self.assertEqual(len(record["nodes"]), 1)
        kids = goaltree.children(made, "1")
        self.assertEqual([kid["area"] for kid in kids], [["src/"], ["db/"]])
        self.assertEqual([kid["checks"] for kid in kids], [["npm test"], ["psql"]])

    def test_a_parent_at_the_depth_cap_adds_nothing_with_the_depth_word(self):
        record = root_of(["src/", "db/"])
        for parent in ("1", "1.1", "1.1.1"):
            record = goaltree.add_child(record, parent, "Kid", "Aim.", ["src/"])
        goals = [{"title": "Deep work", "aim": "Do the deep work.",
                  "area": "src/", "checks": ["true"]}]
        made, ids, note = goalgaps.add_goals(record, "1.1.1.1", goals)
        self.assertEqual(ids, [])
        self.assertEqual(note, "depth")
        self.assertEqual(made, record)
        self.assertEqual(goalgaps.fixed_note(note),
                         "refused: the parent is already at the depth cap.")

    def test_a_parent_at_the_width_cap_adds_nothing_with_the_width_word(self):
        record = root_of(["src/", "db/"])
        for n in range(7):
            record = goaltree.add_child(record, "1", "Kid %d" % n, "Aim.", ["src/"])
        goals = [{"title": "Extra work", "aim": "Do the extra work.",
                  "area": "src/", "checks": ["true"]}]
        made, ids, note = goalgaps.add_goals(record, "1", goals)
        self.assertEqual(ids, [])
        self.assertEqual(note, "width")
        self.assertEqual(made, record)


class Step06PlantedTests(unittest.TestCase):
    def test_a_real_map_run_with_a_fake_panel(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            events = [{"kind": "refused", "area": ["src/cart.ts"],
                       "day": TODAY, "word": "shape"}]
            gathered = goalevidence.gather(events, code_map, "2026-12-01")
            lines = goalevidence.evidence_lines(gathered, 20)
            self.assertTrue(lines)
            prompt = goalgaps.gap_prompt(ROWS, MODULE, lines, code_map, "n0nce")
            self.assertIn("data n0nce", prompt)

            def ask(text):
                ask.prompts.append(text)
                return ("\n".join([
                    "some thinking first.",
                    "Nonce: n0nce",
                    "goal|Shop front|Front lists goods|Show the goods on the front.|src/|npm test|clear yes|",
                    "goal|Shop front|Till counts goods|Count the goods at the till.|db/|psql|clear no|"
                    "Which till table holds the count?",
                    "goal|Store base|Store keeps goods dry|Keep the store dry.|db/|psql|clear yes|",
                ]))

            ask.prompts = []
            record = root_of(["src/", "db/"])
            goals, open_questions, dropped = goalgaps.parse_gaps(
                ask(prompt), "n0nce", MODULE, code_map)
            self.assertEqual(len(goals), 1)
            self.assertEqual(len(open_questions), 1)
            self.assertEqual(dropped, 1)
            self.assertEqual(len(ask.prompts), 1)
            made, ids, note = goalgaps.add_goals(record, "1", goals)
            self.assertEqual(note, "")
            self.assertEqual(ids, ["1.1"])
            kids = goaltree.children(made, "1")
            self.assertEqual(kids[0]["title"], "Front lists goods")
            self.assertEqual(kids[0]["area"], ["src/"])
        finally:
            tmp.cleanup()


class Step06CommandTests(unittest.TestCase):
    def test_the_prompt_names_a_runnable_check_and_the_project_command(self):
        prompt = goalgaps.gap_prompt(ROWS, MODULE, evidence(), small_map(), "n0nce")
        self.assertIn("at least one command that runs from the project root", prompt)
        self.assertIn("python3 -m unittest", prompt)
        self.assertIn("may also hold sentences", prompt)

    def test_a_project_file_with_its_own_test_command_shows_that_one(self):
        import json
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(json.dumps({"test_command": "npm test"}),
                                              encoding="utf-8")
            from umwayi import anyproject
            shown = anyproject.test_command(root)
            self.assertEqual(shown, "npm test")
            prompt = goalgaps.gap_prompt(ROWS, MODULE, evidence(), small_map(),
                                         "n0nce", test_command=shown)
            self.assertIn("npm test", prompt)
            self.assertIn("at least one command that runs from the project root", prompt)
        finally:
            tmp.cleanup()


class Step06RepoTests(unittest.TestCase):
    def test_this_repository_map_with_a_fake_panel(self):
        code_map = codemap.build(REPO)
        names = {area["area"] for area in code_map.get("areas", [])}
        for wanted in ("umwayi", "tests", "docs"):
            self.assertIn(wanted, names)
        rows = ["The short README stays short and linked."]
        lines = ["docs: 1 events (refused 1; words: shape 1)"]
        prompt = goalgaps.gap_prompt(rows, "Docs", lines, code_map, "n0nce")
        self.assertIn("data n0nce", prompt)
        start = time.monotonic()
        reply = "\n".join(["some thinking.",
                           "Nonce: n0nce",
                           "goal|Docs|Paper work|Do the paper work.|docs/|true|clear yes|"])
        goals, open_questions, dropped = goalgaps.parse_gaps(reply, "n0nce", "Docs", code_map)
        elapsed = time.monotonic() - start
        self.assertEqual(open_questions, [])
        self.assertEqual(dropped, 0)
        self.assertEqual(len(goals), 1)
        record = goaltree.new_tree("Docs", "Paper goal", "Do the paper work.", ["docs/"], TODAY)
        made, ids, note = goalgaps.add_goals(record, "1", goals)
        self.assertEqual(note, "")
        self.assertEqual(ids, ["1.1"])
        self.assertLess(elapsed, 20)


class Step06SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalgaps.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_names_no_git_command_word_as_a_string(self):
        source = (REPO / "umwayi" / "goalgaps.py").read_text(encoding="utf-8")
        for word in GIT_WORDS + ("branch", "merge"):
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalgaps.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalgaps.py").read_text(encoding="utf-8")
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


# The gaps answer joins checks with a semicolon, so a backticked command
# holding a semicolon (the grep example) cannot pass through this path
# unchanged. The vet and proven suites cover all four examples; here the
# three without a semicolon are used.
GAPS_BACKTICK_EXAMPLES = (
    ("`python3 -m unittest tests.test_schema` passes, with tests/test_schema.py loading db/schema.sql into in-memory sqlite3 and asserting both rejections and one accepted insert",
     "python3 -m unittest tests.test_schema",
     "passes, with tests/test_schema.py loading db/schema.sql into in-memory sqlite3 and asserting both rejections and one accepted insert"),
    ("`sh check.sh` exits 0 on a clean tree, and exits nonzero when the count assertion in src/cart.ts is removed",
     "sh check.sh",
     "exits 0 on a clean tree, and exits nonzero when the count assertion in src/cart.ts is removed"),
    ("`npm test` passes with assertions that add(\"\") and add(\"   \") are refused",
     "npm test",
     "passes with assertions that add(\"\") and add(\" \") are refused"),
)


def gaps_backtick_which(name):
    if name in ("python3", "sh", "npm", "grep", "node", "make",
                "test", "echo"):
        return "/bin/" + name
    return None


class Step06BacktickTests(unittest.TestCase):
    def gaps_reply(self, area, checks):
        return ("goal|%s|Backtick work|Do the backtick work.|%s|%s|clear yes|"
                % (MODULE, area, checks))

    def test_the_examples_store_command_first_sentence_second(self):
        from umwayi import goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line, command, sentence in GAPS_BACKTICK_EXAMPLES:
                with self.subTest(line=line[:30]):
                    reply = self.gaps_reply("src/", line)
                    goals, _open, dropped = goalgaps.parse_gaps(
                        reply, "zzz654321", MODULE, code_map)
                    self.assertEqual(dropped, 0)
                    self.assertEqual(len(goals), 1)
                    self.assertEqual(goals[0]["checks"], [command, sentence])
                    for part in goals[0]["checks"]:
                        self.assertNotIn("`", part)
                    record = goaltree.new_tree("shop", "Sell goods",
                                               "Run the shop.", ["src/", "db/"],
                                               TODAY)
                    made = goaltree.add_child(record, "1", "Cart work",
                                              "Do the cart.", ["src/cart.ts"],
                                              checks=list(goals[0]["checks"]))
                    findings = goalvet.vet_leaf(made, "1.1", code_map,
                                                which=gaps_backtick_which)
                    self.assertEqual(findings, [], line[:30])
        finally:
            tmp.cleanup()

    def test_the_examples_pass_on_this_repo(self):
        from umwayi import goalvet
        code_map = codemap.build(REPO)
        for line, command, sentence in GAPS_BACKTICK_EXAMPLES:
            with self.subTest(line=line[:30]):
                reply = self.gaps_reply("docs/", line)
                goals, _open, dropped = goalgaps.parse_gaps(
                    reply, "zzz654321", MODULE, code_map)
                self.assertEqual(dropped, 0)
                self.assertEqual(goals[0]["checks"], [command, sentence])
                record = goaltree.new_tree("vet", "Vet", "Vet.", ["docs/"],
                                           TODAY)
                made = goaltree.add_child(record, "1", "Read", "Read.",
                                          ["docs/"],
                                          checks=list(goals[0]["checks"]))
                self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map,
                                                  which=gaps_backtick_which),
                                 [], line[:30])

    def test_a_line_with_only_a_backticked_command_passes(self):
        from umwayi import goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = self.gaps_reply(
                "src/", "`python3 -m unittest tests.test_schema`")
            goals, _open, _dropped = goalgaps.parse_gaps(
                reply, "zzz654321", MODULE, code_map)
            self.assertEqual(goals[0]["checks"],
                             ["python3 -m unittest tests.test_schema"])
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], TODAY)
            made = goaltree.add_child(record, "1", "Cart", "Do.",
                                      ["src/cart.ts"],
                                      checks=list(goals[0]["checks"]))
            self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map,
                                              which=gaps_backtick_which), [])
        finally:
            tmp.cleanup()

    def test_unmatched_and_empty_spans_stay_single_and_refused(self):
        from umwayi import goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in ("`python3 -m unittest tests.test_schema passes",
                         "`` passes with something"):
                with self.subTest(line=line[:20]):
                    reply = self.gaps_reply("src/", line)
                    goals, _open, dropped = goalgaps.parse_gaps(
                        reply, "zzz654321", MODULE, code_map)
                    self.assertEqual(dropped, 0)
                    self.assertEqual(goals[0]["checks"], [line])
                    record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                               ["src/", "db/"], TODAY)
                    made = goaltree.add_child(record, "1", "Cart", "Do.",
                                              ["src/cart.ts"],
                                              checks=list(goals[0]["checks"]))
                    findings = goalvet.vet_leaf(made, "1.1", code_map,
                                                which=gaps_backtick_which)
                    self.assertEqual([w for w, _d in findings], ["nocheck"])
        finally:
            tmp.cleanup()

    def test_a_400_char_span_is_dropped_by_the_length_cap(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            line = "`" + "a" * 400 + "` passes with something"
            reply = self.gaps_reply("src/", line)
            goals, _open, dropped = goalgaps.parse_gaps(
                reply, "zzz654321", MODULE, code_map)
            self.assertEqual(goals, [])
            self.assertEqual(dropped, 1)
        finally:
            tmp.cleanup()

    def test_a_backticked_prose_span_stays_refused(self):
        from umwayi import goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = self.gaps_reply("src/", "`make sure it works`")
            goals, _open, _dropped = goalgaps.parse_gaps(
                reply, "zzz654321", MODULE, code_map)
            self.assertEqual(goals[0]["checks"], ["make sure it works"])
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], TODAY)
            made = goaltree.add_child(record, "1", "Cart", "Do.",
                                      ["src/cart.ts"],
                                      checks=list(goals[0]["checks"]))
            findings = goalvet.vet_leaf(made, "1.1", code_map,
                                        which=gaps_backtick_which)
            self.assertEqual([w for w, _d in findings], ["nocheck"])
            self.assertEqual(findings[0][1], (1, "reads as a sentence"))
        finally:
            tmp.cleanup()

    def test_replay_of_the_shop_gaps_fixture_is_unchanged(self):
        from umwayi import goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = (REPO / "tests" / "data"
                     / "grow_real_shop_gaps_reply.txt").read_text(
                         encoding="utf-8")
            goals, opened, _dropped = goalgaps.parse_gaps(
                reply, "zzz", "Storefront", code_map)
            self.assertEqual(len(goals), 4)
            self.assertEqual(len(opened), 1)

            def npm_only(name):
                return "/bin/" + name if name == "npm" else None

            for goal in goals:
                area = goal["area"]
                claim = area if area.endswith("/") or "/" in area \
                    else area + "/"
                record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                           ["src/", "db/", "public/"], TODAY)
                made = goaltree.add_child(record, "1", "Work", "Do.",
                                          [claim],
                                          checks=list(goal["checks"]))
                findings = goalvet.vet_leaf(made, "1.1", code_map,
                                            which=npm_only)
                self.assertEqual([w for w, _d in findings], ["nocheck"],
                                 goal["title"])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
