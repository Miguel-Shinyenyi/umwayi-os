"""Muse try 7, step 7 (2026-12-15): what would make it flawless, copied from proven systems.

`umwayi/goalproven.py` keeps one row per area of the code map: the
problem, the proven system that solves it, its mechanism, what the
project does today, and the gap as a goal. The panel is asked only for
areas whose code changed since the kept rows. These tests run on the
planted web front and database of tests/planted.py with a real map
from `codemap.build`, and on this repository own map with a fake
panel, never on Python files of this repository except through the
map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, codeslice, goalproven  # noqa: E402

HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
FAMILIES = (
    "networking",
    "operating systems",
    "databases",
    "version control and merge queues",
    "build systems and package managers",
)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def answer_lines(nonce, families, gap="Open the till log to every buyer."):
    """One valid answer line per family with the first fixed mechanism."""
    out = []
    for family in families:
        mech = dict(goalproven.FIELDS)[family][0]
        out.append("row|%s|the till drops notes|a ledger|%s|notes stay local|%s|true"
                   % (family, mech, gap))
    return "read it\nNonce: %s\n%s" % (nonce, "\n".join(out))


class FakePanel:
    """A made up panel: it answers every asked family with a fixed gap."""

    def __init__(self, gap="Open the till log to every buyer.", refused=()):
        self.gap = gap
        self.refused = set(refused)
        self.calls = []

    def __call__(self, prompt):
        self.calls.append(prompt)
        match = NONCE_RE.search(prompt)
        nonce = match.group(1)
        if "the one area" in prompt:
            area = prompt.split("The slice of the one area ")[1].split(". Lines")[0]
        else:
            area = "?"
        if area in self.refused:
            return "read it\nNonce: %s\nnothing usable here\n" % nonce
        return answer_lines(nonce, goalproven.fields_for("web"), self.gap)


class Step07FieldsTests(unittest.TestCase):
    def test_five_families_with_their_named_mechanisms(self):
        self.assertEqual(tuple(name for name, _ in goalproven.FIELDS), FAMILIES)
        mechs = dict(goalproven.FIELDS)
        self.assertEqual(tuple(mechs["networking"]),
                         ("acknowledge", "retry with backoff", "timeouts", "flow control"))
        self.assertEqual(tuple(mechs["operating systems"]),
                         ("scheduling", "process supervision", "isolation", "signals"))
        self.assertEqual(tuple(mechs["databases"]),
                         ("write ahead log", "transactions", "recovery after a crash",
                          "constraints"))
        self.assertTrue(mechs["version control and merge queues"])
        self.assertTrue(mechs["build systems and package managers"])

    def test_fields_for_each_kind_stays_inside_the_fixed_families(self):
        for kind in ("web", "service", "library", "cli", "other", "unknown-kind", None):
            with self.subTest(kind=kind):
                found = goalproven.fields_for(kind)
                self.assertTrue(found)
                for name in found:
                    self.assertIn(name, FAMILIES)

    def test_web_faces_every_family(self):
        self.assertEqual(tuple(goalproven.fields_for("web")), FAMILIES)


class Step07PromptTests(unittest.TestCase):
    def test_the_prompt_carries_one_area_slice_and_every_family(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            prompt = goalproven.proven_prompt("src", sliced, "n0nce")
            for name in FAMILIES:
                self.assertIn(name, prompt)
            self.assertIn("retry with backoff", prompt)
            self.assertIn("write ahead log", prompt)
            self.assertIn("cart.ts", prompt)
            self.assertNotIn("schema.sql", prompt)
            self.assertIn("Nonce: n0nce", prompt)
            self.assertIn("row|family|problem|system|mechanism|today|gap|note", prompt)
        finally:
            tmp.cleanup()


class Step07ParseTests(unittest.TestCase):
    def test_a_good_reply_parses_to_entries_and_gap_goals(self):
        fields = ("networking", "databases")
        nonce = "abc123"
        reply = ("thought\nNonce: abc123\n"
                 "row|networking|lost notes|a ledger|acknowledge|kept local|"
                 "Open the log to buyers.|true\n"
                 "row|databases|lost rows|a ledger|write ahead log|kept local|"
                 "Keep every row on disk.|true\n")
        found = goalproven.parse_row(reply, nonce, "src", fields)
        self.assertNotIn("refused", found)
        self.assertEqual([e["family"] for e in found["entries"]],
                         ["networking", "databases"])
        self.assertEqual(len(found["goals"]), 2)
        for goal in found["goals"]:
            self.assertEqual(set(goal), {"title", "aim", "area", "checks"})
            self.assertEqual(goal["area"], "src")
        self.assertEqual(found["goals"][0]["aim"], "Open the log to buyers.")
        self.assertEqual(found["goals"][0]["checks"], ["true"])

    def test_a_free_word_mechanism_is_kept_and_a_missing_one_is_dropped(self):
        fields = ("networking", "databases")
        nonce = "abc123"
        reply = ("Nonce: abc123\n"
                 "row|networking|lost notes|a ledger|carrier pigeon|kept local|"
                 "Send notes by bird.|true\n"
                 "row|databases|lost rows|a ledger||kept local|Keep rows.|true\n")
        found = goalproven.parse_row(reply, nonce, "src", fields)
        self.assertEqual([e["family"] for e in found["entries"]], ["networking"])
        self.assertEqual(found["entries"][0]["mechanism"], "carrier pigeon")

    def test_a_row_without_a_named_mechanism_is_refused(self):
        found = goalproven.parse_row("Nonce: n\nrow|networking|p|s||t|g|n\n",
                                     "n", "src", ("networking",))
        self.assertEqual(found.get("refused"), "nomech")
        found = goalproven.parse_row("nothing usable here", "n", "src",
                                     ("networking",))
        self.assertEqual(found.get("refused"), "nomech")

    def test_a_row_with_no_gap_states_none_and_a_reason(self):
        nonce = "abc123"
        reply = ("Nonce: abc123\n"
                 "row|networking|lost notes|a ledger|acknowledge|kept local|"
                 "none|the log already opens\n")
        found = goalproven.parse_row(reply, nonce, "src", ("networking",))
        self.assertNotIn("refused", found)
        self.assertEqual(found["goals"], [])
        self.assertEqual(found["entries"][0]["gap"], "none")
        self.assertEqual(found["entries"][0]["reason"], "the log already opens")

    def test_an_echoed_prompt_never_parses_as_an_answer(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            prompt = goalproven.proven_prompt("src", sliced, "n0nce")
            echo = prompt + "\nrow|networking|p|s||t|g|n\n"
            reply = (echo + "Nonce: n0nce\n"
                     "row|networking|lost notes|a ledger|acknowledge|kept local|"
                     "Open the log.|true\n")
            found = goalproven.parse_row(reply, "n0nce", "src",
                                         goalproven.fields_for("web"))
            self.assertEqual(len(found["entries"]), 1)
            self.assertEqual(found["entries"][0]["mechanism"], "acknowledge")
        finally:
            tmp.cleanup()


class Step07CommandTests(unittest.TestCase):
    def test_the_prompt_names_a_runnable_check_and_the_project_command(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            prompt = goalproven.proven_prompt("src", sliced, "n0nce")
            self.assertIn("at least one command that runs from the project root", prompt)
            self.assertIn("python3 -m unittest", prompt)
            self.assertIn("may also hold sentences", prompt)
            self.assertIn("owner control records", prompt)
        finally:
            tmp.cleanup()

    def test_a_project_file_with_its_own_test_command_shows_that_one(self):
        import json
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(json.dumps({"test_command": "go test ./..."}),
                                              encoding="utf-8")
            from umwayi import anyproject
            shown = anyproject.test_command(root)
            self.assertEqual(shown, "go test ./...")
            code_map = codemap.build(root)
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            prompt = goalproven.proven_prompt("src", sliced, "n0nce",
                                              test_command=shown)
            self.assertIn("go test ./...", prompt)
            self.assertIn("at least one command that runs from the project root", prompt)
        finally:
            tmp.cleanup()


class Step07RegisterTests(unittest.TestCase):
    def test_every_map_area_gets_a_row_and_gaps_become_goals(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            fake = FakePanel()
            start = time.monotonic()
            rows, goals, asked = goalproven.register_rows(code_map, fake, "web", {})
            elapsed = time.monotonic() - start
            names = [a["area"] for a in code_map["areas"]]
            self.assertEqual([r["area"] for r in rows], names)
            for row in rows:
                self.assertIn("area_hash", row)
                self.assertTrue("entries" in row or "reason" in row)
            self.assertEqual(asked, len(names))
            self.assertEqual(len(fake.calls), len(names))
            self.assertTrue(goals)
            for goal in goals:
                self.assertEqual(set(goal), {"title", "aim", "area", "checks"})
            self.assertLess(elapsed, 20)
        finally:
            tmp.cleanup()

    def test_an_unchanged_area_is_not_asked_again(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            fake = FakePanel()
            rows, _goals, asked = goalproven.register_rows(code_map, fake, "web", {})
            kept = {row["area"]: row for row in rows}
            fake2 = FakePanel()
            rows2, _goals2, asked2 = goalproven.register_rows(code_map, fake2,
                                                              "web", kept)
            self.assertEqual(asked2, 0)
            self.assertEqual(fake2.calls, [])
            self.assertEqual(rows2, rows)
            self.assertEqual(asked, len(rows))
        finally:
            tmp.cleanup()

    def test_only_the_changed_area_is_asked_again(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            fake = FakePanel()
            rows, _goals, _asked = goalproven.register_rows(code_map, fake, "web",
                                                            {})
            kept = {row["area"]: row for row in rows}
            (root / "src" / "till.ts").write_text("export const till = 1;\n",
                                                  encoding="utf-8")
            commit_all(root, "add a till file")
            code_map = codemap.build(root)
            fake2 = FakePanel()
            rows2, _goals2, asked2 = goalproven.register_rows(code_map, fake2,
                                                              "web", kept)
            self.assertEqual(asked2, 1)
            self.assertEqual(len(fake2.calls), 1)
            self.assertIn("till.ts", fake2.calls[0])
            by_area = {row["area"]: row for row in rows2}
            self.assertNotEqual(by_area["src"]["area_hash"], kept["src"]["area_hash"])
            self.assertEqual(by_area["db"], kept["db"])
        finally:
            tmp.cleanup()

    def test_a_refused_area_gets_a_stated_reason(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            names = [a["area"] for a in code_map["areas"]]
            fake = FakePanel(refused={names[0]})
            rows, goals, asked = goalproven.register_rows(code_map, fake, "web", {})
            by_area = {row["area"]: row for row in rows}
            self.assertEqual(by_area[names[0]]["reason"], "refused:nomech")
            for name in names[1:]:
                self.assertNotIn("reason", by_area[name])
            self.assertEqual(asked, len(names))
            self.assertTrue(all(g["area"] != names[0] for g in goals))
        finally:
            tmp.cleanup()

    def test_an_area_with_no_code_gets_a_stated_reason(self):
        code_map = {"areas": [{"area": "empty", "files": []}]}
        rows, goals, asked = goalproven.register_rows(code_map, FakePanel(),
                                                      "web", {})
        self.assertEqual(rows[0]["reason"], "no code")
        self.assertEqual(goals, [])
        self.assertEqual(asked, 0)


class Step07RealMapTests(unittest.TestCase):
    def test_this_repository_map_with_a_fake_panel(self):
        code_map = codemap.build(REPO)
        files = {e["path"] for a in code_map["areas"] for e in a["files"]}
        self.assertIn("README.md", files)
        fake = FakePanel()
        start = time.monotonic()
        rows, goals, asked = goalproven.register_rows(code_map, fake, "web", {})
        elapsed = time.monotonic() - start
        self.assertEqual(asked, len(code_map["areas"]))
        self.assertEqual(len(rows), len(code_map["areas"]))
        for row in rows:
            self.assertIn("area_hash", row)
        self.assertTrue(goals)
        self.assertLess(elapsed, 60)


class Step07SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalproven.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_names_no_git_command_word_as_a_string(self):
        source = (REPO / "umwayi" / "goalproven.py").read_text(encoding="utf-8")
        for word in ("branch", "checkout", "rebase"):
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalproven.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalproven.py").read_text(encoding="utf-8")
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


PROVEN_BACKTICK_EXAMPLES = (
    ("`python3 -m unittest tests.test_schema` passes, with tests/test_schema.py loading db/schema.sql into in-memory sqlite3 and asserting both rejections and one accepted insert",
     "python3 -m unittest tests.test_schema",
     "passes, with tests/test_schema.py loading db/schema.sql into in-memory sqlite3 and asserting both rejections and one accepted insert"),
    ("`sh check.sh` exits 0 on a clean tree, and exits nonzero when the count assertion in src/cart.ts is removed",
     "sh check.sh",
     "exits 0 on a clean tree, and exits nonzero when the count assertion in src/cart.ts is removed"),
    ("`npm test` passes with assertions that add(\"\") and add(\"   \") are refused",
     "npm test",
     "passes with assertions that add(\"\") and add(\" \") are refused"),
    ("`grep -q '^BEGIN;' db/migrate.sql && grep -q '^COMMIT;' db/migrate.sql` passes, and a forced failure rolls back",
     "grep -q '^BEGIN;' db/migrate.sql && grep -q '^COMMIT;' db/migrate.sql",
     "passes, and a forced failure rolls back"),
)


def proven_backtick_which(name):
    if name in ("python3", "sh", "npm", "grep", "node", "make",
                "test", "echo"):
        return "/bin/" + name
    return None


class Step07BacktickTests(unittest.TestCase):
    def proven_reply(self, nonce, note):
        return ("read it\nNonce: %s\n"
                "row|databases|lost rows|a ledger|constraints|"
                "kept local|Close the rows gap.|%s\n" % (nonce, note))

    def test_the_four_examples_store_command_first_sentence_second(self):
        from umwayi import goaltree, goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line, command, sentence in PROVEN_BACKTICK_EXAMPLES:
                with self.subTest(line=line[:30]):
                    reply = self.proven_reply("abc987654321", line)
                    found = goalproven.parse_row(
                        reply, "abc987654321", "src", ("databases",))
                    self.assertEqual(len(found["goals"]), 1)
                    self.assertEqual(found["goals"][0]["checks"],
                                     [command, sentence])
                    for part in found["goals"][0]["checks"]:
                        self.assertNotIn("`", part)
                    record = goaltree.new_tree("shop", "Sell goods",
                                               "Run the shop.", ["src/", "db/"],
                                               "2026-12-15")
                    made = goaltree.add_child(record, "1", "Cart work",
                                              "Do the cart.", ["src/cart.ts"],
                                              checks=list(
                                                  found["goals"][0]["checks"]))
                    self.assertEqual(goalvet.vet_leaf(
                        made, "1.1", code_map,
                        which=proven_backtick_which), [], line[:30])
        finally:
            tmp.cleanup()

    def test_the_four_examples_pass_on_this_repo(self):
        from umwayi import goaltree, goalvet
        code_map = codemap.build(REPO)
        for line, command, sentence in PROVEN_BACKTICK_EXAMPLES:
            with self.subTest(line=line[:30]):
                reply = self.proven_reply("abc987654321", line)
                found = goalproven.parse_row(
                    reply, "abc987654321", "docs", ("databases",))
                self.assertEqual(found["goals"][0]["checks"],
                                 [command, sentence])
                record = goaltree.new_tree("vet", "Vet", "Vet.", ["docs/"],
                                           "2026-12-15")
                made = goaltree.add_child(record, "1", "Read", "Read.",
                                          ["docs/"],
                                          checks=list(
                                              found["goals"][0]["checks"]))
                self.assertEqual(goalvet.vet_leaf(
                    made, "1.1", code_map,
                    which=proven_backtick_which), [], line[:30])

    def test_a_line_with_only_a_backticked_command_passes(self):
        from umwayi import goaltree, goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = self.proven_reply(
                "abc987654321", "`python3 -m unittest tests.test_schema`")
            found = goalproven.parse_row(
                reply, "abc987654321", "src", ("databases",))
            self.assertEqual(found["goals"][0]["checks"],
                             ["python3 -m unittest tests.test_schema"])
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], "2026-12-15")
            made = goaltree.add_child(record, "1", "Cart", "Do.",
                                      ["src/cart.ts"],
                                      checks=list(found["goals"][0]["checks"]))
            self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map,
                                              which=proven_backtick_which),
                             [])
        finally:
            tmp.cleanup()

    def test_unmatched_and_empty_spans_stay_single_and_refused(self):
        from umwayi import goaltree, goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in ("`python3 -m unittest tests.test_schema passes",
                         "`` passes with something"):
                with self.subTest(line=line[:20]):
                    reply = self.proven_reply("abc987654321", line)
                    found = goalproven.parse_row(
                        reply, "abc987654321", "src", ("databases",))
                    self.assertEqual(found["goals"][0]["checks"], [line])
                    record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                               ["src/", "db/"], "2026-12-15")
                    made = goaltree.add_child(record, "1", "Cart", "Do.",
                                              ["src/cart.ts"],
                                              checks=list(
                                                  found["goals"][0]["checks"]))
                    findings = goalvet.vet_leaf(made, "1.1", code_map,
                                                which=proven_backtick_which)
                    self.assertEqual([w for w, _d in findings], ["nocheck"])
        finally:
            tmp.cleanup()

    def test_a_400_char_note_is_left_without_checks(self):
        long_note = "`" + "a" * 400 + "` passes with something"
        reply = self.proven_reply("abc987654321", long_note)
        found = goalproven.parse_row(
            reply, "abc987654321", "src", ("databases",))
        self.assertEqual(len(found["goals"]), 1)
        self.assertEqual(found["goals"][0]["checks"], [])
        from umwayi import goaltree, goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], "2026-12-15")
            made = goaltree.add_child(record, "1", "Cart", "Do.",
                                      ["src/cart.ts"], checks=[])
            findings = goalvet.vet_leaf(made, "1.1", code_map,
                                        which=proven_backtick_which)
            self.assertEqual([w for w, _d in findings], ["nocheck"])
        finally:
            tmp.cleanup()

    def test_a_backticked_prose_span_stays_refused(self):
        from umwayi import goaltree, goalvet
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = self.proven_reply("abc987654321", "`make sure it works`")
            found = goalproven.parse_row(
                reply, "abc987654321", "src", ("databases",))
            self.assertEqual(found["goals"][0]["checks"],
                             ["make sure it works"])
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], "2026-12-15")
            made = goaltree.add_child(record, "1", "Cart", "Do.",
                                      ["src/cart.ts"],
                                      checks=list(found["goals"][0]["checks"]))
            findings = goalvet.vet_leaf(made, "1.1", code_map,
                                        which=proven_backtick_which)
            self.assertEqual([w for w, _d in findings], ["nocheck"])
            self.assertEqual(findings[0][1], (1, "reads as a sentence"))
        finally:
            tmp.cleanup()

    def test_the_real_shop_proven_fixture_builds_leaves_that_pass(self):
        from umwayi import goaltree, goalvet
        reply = (REPO / "tests" / "data"
                 / "grow_real_shop_proven_reply.txt").read_text(
                     encoding="utf-8")
        found = goalproven.parse_row(
            reply, "zzz", "src", goalproven.fields_for("web"))
        self.assertEqual(len(found["goals"]), 2)
        first, second = found["goals"]
        self.assertEqual(first["checks"], [
            "python3 -m unittest tests.test_schema",
            "passes, with tests/test_schema.py loading db/schema.sql "
            "into in-memory sqlite3 and asserting both rejections "
            "and one accepted insert"])
        self.assertEqual(second["checks"], [
            "sh check.sh",
            "exits 0 on a clean tree, and exits nonzero when the count "
            "assertion in src/cart.test.ts is made false"])
        for goal in found["goals"]:
            for part in goal["checks"]:
                self.assertNotIn("`", part)
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for goal in found["goals"]:
                record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                           ["src/", "db/"], "2026-12-15")
                made = goaltree.add_child(record, "1", "Work", "Do.",
                                          ["src/cart.ts"],
                                          checks=list(goal["checks"]))
                self.assertEqual(goalvet.vet_leaf(
                    made, "1.1", code_map,
                    which=proven_backtick_which), [], goal["title"][:30])
        finally:
            tmp.cleanup()
        repo_map = codemap.build(REPO)
        for goal in found["goals"]:
            record = goaltree.new_tree("vet", "Vet", "Vet.", ["docs/"],
                                       "2026-12-15")
            made = goaltree.add_child(record, "1", "Read", "Read.", ["docs/"],
                                      checks=list(goal["checks"]))
            self.assertEqual(goalvet.vet_leaf(made, "1.1", repo_map,
                                              which=proven_backtick_which),
                             [], goal["title"][:30])


if __name__ == "__main__":
    unittest.main()
