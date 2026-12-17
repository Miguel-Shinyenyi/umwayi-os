"""Muse try 7, step 11 (2026-12-15): the deterministic vet of a leaf.

`umwayi/goalvet.py` vets one leaf of a goal tree against the code map of the
same project and returns every finding in table order. `umwayi tree vet`
prints one line per leaf. These tests run on the planted web front and
database of tests/planted.py with a real map from `codemap.build`, never on
Python files and never on this repository own tree, except one timing test
that runs vet_tree over this repository real map.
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

from tests.planted import add_rules_file, commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, goaltree, goalvet  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")

MIXED_RULES = (
    "rules:\n"
    "  - id: locked-note-needs-owner\n"
    "    title: The locked note needs the owner\n"
    "    text: A builder writing the locked note needs the owner.\n"
    "    verdict: no\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [locked/notes.md]\n"
    "  - id: secluded-needs-owner\n"
    "    title: Secluded files need the owner\n"
    "    text: A builder writing under secluded/ needs the owner.\n"
    "    verdict: no\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [secluded/]\n"
    "  - id: db-asks-first\n"
    "    title: Database changes ask first\n"
    "    text: A builder writing under db/ asks first.\n"
    "    verdict: ask\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [db/]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: write_file\n"
)

def FOUND(word):
    return "/bin/" + word


def MISSING_BIN(word):
    return None


def words_of(findings):
    return [word for word, _detail in findings]


def make_tree(child_area, new=(), checks=("true",), depends=(),
             parent_area=("src/", "db/", "locked/", "secluded/")):
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               list(parent_area), TODAY)
    return goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                              list(child_area), new=list(new),
                              checks=list(checks), depends=list(depends))


def planted_root(extra=(), rules=None):
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    if not extra and rules is None:
        return tmp, root
    for rel, text in extra:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if rules is not None:
        (root / "rules.yaml").write_text(rules, encoding="utf-8")
    commit_all(root, "add the vet fixtures")
    return tmp, root


class Step11WordTests(unittest.TestCase):
    def test_a_clean_leaf_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()

    def test_notleaf_for_a_parent_and_for_an_unknown_node(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            self.assertEqual(words_of(goalvet.vet_leaf(tree, "1", code_map, which=FOUND)),
                             ["notleaf"])
            self.assertEqual(words_of(goalvet.vet_leaf(tree, "1.9", code_map, which=FOUND)),
                             ["notleaf"])
        finally:
            tmp.cleanup()

    def test_missing_for_a_gone_file_and_for_new_already_mapped(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/", "src/gone.ts"], new=["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["missing"])
            self.assertEqual(findings[0][1], ("src/cart.ts", "src/gone.ts"))
        finally:
            tmp.cleanup()

    def test_owner_for_a_locked_file(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n"),
                                        ("locked/open.md", "open\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["locked/notes.md"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["owner"])
            self.assertEqual(findings[0][1], ("locked/notes.md",))
            self.assertNotEqual(goalvet.refusals(findings), [])
        finally:
            tmp.cleanup()

    def test_owner_for_a_folder_where_every_file_is_locked(self):
        tmp, root = planted_root(extra=[("secluded/hard.md", "hard\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["secluded/"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["owner"])
        finally:
            tmp.cleanup()

    def test_ask_for_a_file_that_asks_first(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["db/schema.sql"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["ask"])
            self.assertEqual(findings[0][1], ("db/schema.sql",))
            self.assertEqual(goalvet.refusals(findings), [])
            self.assertEqual(goalvet.flags(findings), findings)
        finally:
            tmp.cleanup()

    def test_guarded_for_a_file_with_guard_tests(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            guards = {"src/cart.ts": ["src/cart.test.ts"]}
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        guards=guards)
            self.assertEqual(words_of(findings), ["guarded"])
            self.assertEqual(findings[0][1], (("src/cart.ts", ("src/cart.test.ts",)),))
            self.assertEqual(goalvet.refusals(findings), [])
        finally:
            tmp.cleanup()

    def test_open_for_a_claim_on_an_open_goal(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        open_claims=[("G-0007", ["src/cart.ts"])])
            self.assertEqual(words_of(findings), ["open"])
            self.assertEqual(findings[0][1], ("G-0007",))
        finally:
            tmp.cleanup()

    def test_recent_for_a_file_under_a_merged_goal_folder(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        recent_claims=[("G-0003", ["src/"])])
            self.assertEqual(words_of(findings), ["recent"])
            self.assertEqual(findings[0][1], ("G-0003",))
        finally:
            tmp.cleanup()

    def test_nocheck_for_no_checks_and_for_a_bad_command(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            bare = make_tree(["src/cart.ts"], checks=[])
            self.assertEqual(words_of(goalvet.vet_leaf(bare, "1.1", code_map,
                                                       which=FOUND)),
                             ["nocheck"])
            bad = make_tree(["src/cart.ts"], checks=["no-such-cmd-zzz run"])
            findings = goalvet.vet_leaf(bad, "1.1", code_map, which=MISSING_BIN)
            self.assertEqual(words_of(findings), ["nocheck"])
        finally:
            tmp.cleanup()

    def test_a_check_named_like_a_map_file_can_run(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"], checks=["src/cart.test.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=MISSING_BIN)
            self.assertEqual(findings, [])
        finally:
            tmp.cleanup()

    def test_a_check_found_by_the_default_which_can_run(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"], checks=["python3 --version"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map)
            self.assertEqual(findings, [])
        finally:
            tmp.cleanup()


class Step11TwiceTests(unittest.TestCase):
    def two_leaves(self, second_depends=()):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                   ["src/"], TODAY)
        record = goaltree.add_child(record, "1", "Cart work", "Do the cart.",
                                    ["src/cart.ts"], checks=["true"])
        return goaltree.add_child(record, "1", "Cart again", "Do the cart again.",
                                  ["src/cart.ts"], checks=["true"],
                                  depends=list(second_depends))

    def test_two_leaves_on_one_file_without_depends_give_twice_on_both(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = self.two_leaves()
            first = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            second = goalvet.vet_leaf(tree, "1.2", code_map, which=FOUND)
            self.assertEqual(words_of(first), ["twice"])
            self.assertEqual(words_of(second), ["twice"])
            self.assertEqual(first[0][1], ("1.2",))
            self.assertEqual(second[0][1], ("1.1",))
        finally:
            tmp.cleanup()

    def test_two_leaves_on_one_file_with_depends_pass(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = self.two_leaves(second_depends=["1.1"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND), [])
            self.assertEqual(goalvet.vet_leaf(tree, "1.2", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()

    def test_a_depends_chain_excuses_the_far_leaf(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                       ["src/"], TODAY)
            record = goaltree.add_child(record, "1", "First", "Do the cart.",
                                        ["src/cart.ts"], checks=["true"])
            record = goaltree.add_child(record, "1", "Second", "Do the cart.",
                                        ["src/cart.ts"], checks=["true"],
                                        depends=["1.1"])
            record = goaltree.add_child(record, "1", "Third", "Do the cart.",
                                        ["src/cart.ts"], checks=["true"],
                                        depends=["1.2"])
            self.assertEqual(goalvet.vet_leaf(record, "1.3", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()


class Step11OwnTests(unittest.TestCase):
    def test_own_is_never_owner_and_never_missing(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["locked/notes.md", "locked/future.md"],
                             parent_area=["src/", "db/", "locked/"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        own=["locked/notes.md", "locked/future.md"])
            self.assertEqual(findings, [])
            plain = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertIn("owner", words_of(plain))
            self.assertIn("missing", words_of(plain))
        finally:
            tmp.cleanup()


class Step11FolderTests(unittest.TestCase):
    def test_a_folder_claim_over_a_mixed_folder_is_not_owner(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n"),
                                        ("locked/open.md", "open\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["locked/"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertNotIn("owner", words_of(findings))
            self.assertEqual(findings, [])
        finally:
            tmp.cleanup()


class Step11BigTests(unittest.TestCase):
    def test_big_for_too_many_context_bytes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        limits={"context_bytes": 10})
            self.assertEqual(words_of(findings), ["big"])
            self.assertEqual(findings[0][1], ("context_bytes",))
        finally:
            tmp.cleanup()

    def test_big_for_too_many_files(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        limits={"files": 0})
            self.assertEqual(words_of(findings), ["big"])
            self.assertEqual(findings[0][1], ("files",))
        finally:
            tmp.cleanup()

    def test_big_for_too_many_plan_bytes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        limits={"plan_bytes": 5})
            self.assertEqual(words_of(findings), ["big"])
            self.assertEqual(findings[0][1], ("plan_bytes",))
        finally:
            tmp.cleanup()

    def test_no_check_when_the_key_is_absent(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        limits={"files": 99})
            self.assertEqual(words_of(findings), [])
        finally:
            tmp.cleanup()


class Step11OrderTests(unittest.TestCase):
    def test_several_faults_come_back_in_table_order(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/gone.ts", "locked/notes.md", "db/schema.sql"],
                             checks=[],
                             parent_area=["src/", "db/", "locked/"])
            findings = goalvet.vet_leaf(
                tree, "1.1", code_map, which=FOUND,
                open_claims=[("G-0007", ["db/schema.sql"])],
                recent_claims=[("G-0003", ["locked/notes.md"])],
                limits={"files": 0})
            self.assertEqual(words_of(findings),
                             ["missing", "owner", "ask", "open", "recent",
                              "nocheck", "big"])
        finally:
            tmp.cleanup()


class Step11HelperTests(unittest.TestCase):
    def test_fixed_line_has_one_sentence_per_word(self):
        for word in goalvet.WORDS:
            line = goalvet.fixed_line(word)
            self.assertIsInstance(line, str)
            self.assertTrue(line)
            self.assertEqual(line, goalvet.LINES[word])

    def test_refusals_and_flags_split_the_findings(self):
        findings = [("owner", ("a",)), ("ask", ("b",)),
                    ("guarded", (("c", ("t",)),))]
        self.assertEqual(goalvet.refusals(findings), [("owner", ("a",))])
        self.assertEqual(goalvet.flags(findings), findings[1:])

    def test_overlap_meets_on_files_and_folders(self):
        self.assertTrue(goalvet.overlap("src/cart.ts", "src/cart.ts"))
        self.assertTrue(goalvet.overlap("src/cart.ts", "src/"))
        self.assertTrue(goalvet.overlap("src/", "src/cart.ts"))
        self.assertTrue(goalvet.overlap("src/", "src/deep/"))
        self.assertFalse(goalvet.overlap("src/cart.ts", "db/schema.sql"))
        self.assertFalse(goalvet.overlap("src/", "db/"))


class Step11SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(encoding="utf-8")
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


class Step11CommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        import subprocess
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root),
                               *argv], cwd=REPO, capture_output=True, text=True)

    def test_vet_with_no_tree_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            shown = self.run_umwayi(tmp, "tree", "vet")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "No tree yet.\n")

    def test_vet_prints_one_line_per_leaf_and_reads_only(self):
        tmp, root = planted_root()
        try:
            record = make_tree(["src/cart.ts"], checks=["python3"],
                               parent_area=["src/", "db/"])
            goaltree.write(root, record)
            before = goaltree.record_path(root).read_bytes()
            shown = self.run_umwayi(root, "tree", "vet")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "1.1: ok\n")
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)
            self.assertFalse((root / ".umwayi" / "code-map.json").exists())
        finally:
            tmp.cleanup()

    def test_vet_refuses_a_bad_leaf_with_exit_two(self):
        tmp, root = planted_root()
        try:
            record = make_tree(["src/gone.ts"], checks=["python3"],
                               parent_area=["src/", "db/"])
            goaltree.write(root, record)
            shown = self.run_umwayi(root, "tree", "vet")
            self.assertEqual(shown.returncode, 2, shown.stderr)
            self.assertEqual(shown.stdout, "1.1: missing\n")
        finally:
            tmp.cleanup()


class Step11LargeMapTests(unittest.TestCase):
    def test_vet_tree_runs_fast_on_this_repository_map(self):
        code_map = codemap.build(REPO)
        record = goaltree.new_tree("vet", "Vet the leaf",
                                   "Vet one leaf of this tree.",
                                   ["docs/", "umwayi/goalvet.py"], TODAY)
        record = goaltree.add_child(record, "1", "Read the page",
                                    "Read the page of limits.", ["docs/"],
                                    checks=["python3"])
        start = time.monotonic()
        found = goalvet.vet_tree(record, code_map)
        elapsed = time.monotonic() - start
        self.assertEqual(set(found), {"1.1"})
        self.assertLess(elapsed, 10)


def new_file_debug(root, code_map, findings, claims):
    """What the next Loop-7 failure needs: the findings, the code map marks of the leaf's area, the rules text."""
    entries = {}
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    for area in areas if isinstance(areas, list) else []:
        if not isinstance(area, dict):
            continue
        for entry in area.get("files") if isinstance(area.get("files"), list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                entries[entry["path"]] = entry.get("rules")
    marks = []
    for claim in claims:
        if isinstance(claim, str) and claim.endswith("/"):
            for path in sorted(p for p in entries if p.startswith(claim)):
                marks.append((path, entries[path]))
        elif claim in entries:
            marks.append((claim, entries[claim]))
        else:
            marks.append((claim, "not in the map"))
    try:
        rules_text = (Path(root) / "rules.yaml").read_text(encoding="utf-8")
    except OSError:
        rules_text = "<the rules file could not be read>"
    return f"findings={findings!r} marks={marks!r} rules file:\n{rules_text}"


class Step11NewFileOwnerTests(unittest.TestCase):
    def test_a_new_file_in_an_owner_only_folder_is_owner(self):
        tmp, root = planted_root(extra=[("secluded/hard.md", "hard\n")],
                                 rules=MIXED_RULES)
        claims = ["src/cart.ts", "secluded/future.md"]
        try:
            code_map = codemap.build(root)
            tree = make_tree(claims, new=["secluded/future.md"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["owner"],
                             new_file_debug(root, code_map, findings, claims))
            self.assertEqual(findings[0][1], ("secluded/future.md",))
        finally:
            tmp.cleanup()

    def test_a_new_file_in_an_owner_only_folder_listed_in_own_is_not(self):
        tmp, root = planted_root(extra=[("secluded/hard.md", "hard\n")],
                                 rules=MIXED_RULES)
        claims = ["src/cart.ts", "secluded/future.md"]
        try:
            code_map = codemap.build(root)
            tree = make_tree(claims, new=["secluded/future.md"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND,
                                        own=["secluded/future.md"])
            self.assertEqual(findings, [],
                             new_file_debug(root, code_map, findings, claims))
        finally:
            tmp.cleanup()

    def test_a_new_file_in_a_mixed_folder_is_not_owner(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n"),
                                        ("locked/open.md", "open\n")],
                                 rules=MIXED_RULES)
        claims = ["src/cart.ts", "locked/future.md"]
        try:
            code_map = codemap.build(root)
            tree = make_tree(claims, new=["locked/future.md"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(findings, [],
                             new_file_debug(root, code_map, findings, claims))
        finally:
            tmp.cleanup()

    def test_a_new_file_with_no_mapped_file_above_it_is_not_owner(self):
        tmp, root = planted_root(rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts", "fresh/future.md"],
                             new=["fresh/future.md"],
                             parent_area=("src/", "fresh/"))
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND)
            self.assertEqual(findings, [])
        finally:
            tmp.cleanup()


def npm_only(name):
    """A fake PATH with only npm on it, for the sentence check tests."""
    return "/bin/" + name if name == "npm" else None


class Step11SentenceCheckTests(unittest.TestCase):
    def test_sentences_only_are_refused_with_nocheck(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["A test adds two books and sees a count of 2",
                                     "A test with an empty cart sees a count of 0"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map, which=npm_only)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1], (2,))
        finally:
            tmp.cleanup()

    def test_one_command_plus_sentences_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["npm test",
                                     "A test adds two books and sees a count of 2"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=npm_only), [])
        finally:
            tmp.cleanup()

    def test_commands_only_pass(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["npm test", "npm run lint"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=npm_only), [])
        finally:
            tmp.cleanup()


class Step11RealShopGoalsTests(unittest.TestCase):
    def test_the_four_shop_goals_from_the_fixture(self):
        from umwayi import goalgaps
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = (REPO / "tests" / "data"
                     / "grow_real_shop_gaps_reply.txt").read_text(encoding="utf-8")
            goals, opened, _dropped = goalgaps.parse_gaps(
                reply, "zzz", "Storefront", code_map)
            self.assertEqual(len(goals), 4)
            self.assertEqual(len(opened), 1)
            for goal in goals:
                area = goal["area"]
                claim = area if area.endswith("/") or "/" in area \
                    else area + "/"
                tree = make_tree([claim], checks=list(goal["checks"]))
                as_written = goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=npm_only)
                self.assertEqual(words_of(as_written), ["nocheck"],
                                 goal["title"])
                with_command = make_tree(
                    [claim], checks=["npm test"] + list(goal["checks"]))
                self.assertEqual(goalvet.vet_leaf(with_command, "1.1",
                                                  code_map, which=npm_only),
                                 [], goal["title"])
        finally:
            tmp.cleanup()


BACKTICK_EXAMPLES = (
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


def backtick_which(name):
    """A fake PATH with the shop programs on it, and nothing else."""
    if name in ("python3", "sh", "npm", "grep", "node", "make",
                "test", "echo"):
        return "/bin/" + name
    return None


def make_backtick_repo_tree(checks):
    record = goaltree.new_tree("vet", "Vet the leaf",
                               "Vet one leaf of this tree.",
                               ["docs/", "umwayi/goalvet.py"], TODAY)
    return goaltree.add_child(record, "1", "Read the page",
                              "Read the page of limits.", ["docs/"],
                              checks=list(checks))


class Step11BacktickSplitTests(unittest.TestCase):
    def test_the_four_examples_split_to_command_first_sentence_second(self):
        for line, command, sentence in BACKTICK_EXAMPLES:
            with self.subTest(line=line[:30]):
                found = goalvet.split_backticked(line)
                self.assertEqual(found, [command, sentence])
                for part in found:
                    self.assertNotIn("`", part)

    def test_a_line_with_only_a_backticked_command_gives_one_check(self):
        line = "`python3 -m unittest tests.test_schema`"
        self.assertEqual(goalvet.split_backticked(line),
                         ["python3 -m unittest tests.test_schema"])

    def test_a_line_with_no_leading_backtick_is_unchanged(self):
        self.assertEqual(goalvet.split_backticked("npm test"), ["npm test"])
        self.assertEqual(goalvet.split_backticked("A test sees a count"),
                         ["A test sees a count"])

    def test_an_unmatched_backtick_is_left_as_is(self):
        line = "`python3 -m unittest tests.test_schema passes with no close"
        self.assertEqual(goalvet.split_backticked(line), [line])

    def test_an_empty_span_is_left_as_is(self):
        for line in ("`` passes with something", "``"):
            with self.subTest(line=line):
                self.assertEqual(goalvet.split_backticked(line), [line])

    def test_a_400_char_span_is_left_as_is(self):
        line = "`" + "a" * 400 + "` passes with something"
        self.assertEqual(goalvet.split_backticked(line), [line])

    def test_a_span_holding_a_newline_is_left_as_is(self):
        line = "`python3\n-m unittest` passes with something"
        self.assertEqual(goalvet.split_backticked(line), [line])

    def test_a_backticked_prose_span_splits_but_reads_as_prose(self):
        self.assertEqual(goalvet.split_backticked("`make sure it works`"),
                         ["make sure it works"])


class Step11BacktickVetTests(unittest.TestCase):
    def test_the_four_examples_pass_on_planted_but_refuse_as_written(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line, _command, _sentence in BACKTICK_EXAMPLES:
                with self.subTest(line=line[:30]):
                    split = goalvet.split_backticked(line)
                    tree = make_tree(["src/cart.ts"], checks=list(split))
                    self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                                      which=backtick_which),
                                     [], line[:30])
                    raw = make_tree(["src/cart.ts"], checks=[line])
                    findings = goalvet.vet_leaf(raw, "1.1", code_map,
                                                which=backtick_which)
                    self.assertEqual(words_of(findings), ["nocheck"], line[:30])
        finally:
            tmp.cleanup()

    def test_the_four_examples_pass_on_this_repo_but_refuse_as_written(self):
        code_map = codemap.build(REPO)
        for line, _command, _sentence in BACKTICK_EXAMPLES:
            with self.subTest(line=line[:30]):
                split = goalvet.split_backticked(line)
                tree = make_backtick_repo_tree(list(split))
                self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                                  which=backtick_which),
                                 [], line[:30])
                raw = make_backtick_repo_tree([line])
                findings = goalvet.vet_leaf(raw, "1.1", code_map,
                                            which=backtick_which)
                self.assertEqual(words_of(findings), ["nocheck"], line[:30])

    def test_a_line_with_only_a_backticked_command_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            line = "`python3 -m unittest tests.test_schema`"
            split = goalvet.split_backticked(line)
            tree = make_tree(["src/cart.ts"], checks=list(split))
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=backtick_which), [])
            raw = make_tree(["src/cart.ts"], checks=[line])
            self.assertEqual(words_of(goalvet.vet_leaf(
                raw, "1.1", code_map, which=backtick_which)), ["nocheck"])
        finally:
            tmp.cleanup()
        repo_map = codemap.build(REPO)
        split = goalvet.split_backticked(line)
        tree = make_backtick_repo_tree(list(split))
        self.assertEqual(goalvet.vet_leaf(tree, "1.1", repo_map,
                                          which=backtick_which), [])

    def test_unmatched_empty_and_long_spans_stay_refused(self):
        short = ("`python3 -m unittest tests.test_schema passes",
                 "`` passes with something")
        long_line = "`" + "a" * 400 + "` passes with something"
        self.assertEqual(goalvet.split_backticked(long_line), [long_line])
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in short:
                with self.subTest(line=line[:20]):
                    split = goalvet.split_backticked(line)
                    self.assertEqual(split, [line])
                    tree = make_tree(["src/cart.ts"], checks=list(split))
                    findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                                which=backtick_which)
                    self.assertEqual(words_of(findings), ["nocheck"])
        finally:
            tmp.cleanup()
        repo_map = codemap.build(REPO)
        for line in short:
            tree = make_backtick_repo_tree(list(
                goalvet.split_backticked(line)))
            findings = goalvet.vet_leaf(tree, "1.1", repo_map,
                                        which=backtick_which)
            self.assertEqual(words_of(findings), ["nocheck"], line[:20])

    def test_a_backticked_prose_span_stays_refused(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            split = goalvet.split_backticked("`make sure it works`")
            self.assertEqual(split, ["make sure it works"])
            tree = make_tree(["src/cart.ts"], checks=list(split))
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=backtick_which)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1], (1, "reads as a sentence"))
        finally:
            tmp.cleanup()
        repo_map = codemap.build(REPO)
        tree = make_backtick_repo_tree(["make sure it works"])
        findings = goalvet.vet_leaf(tree, "1.1", repo_map,
                                    which=backtick_which)
        self.assertEqual(words_of(findings), ["nocheck"])
        self.assertEqual(findings[0][1], (1, "reads as a sentence"))

    def test_real_path_refuses_as_written_and_passes_split(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in (BACKTICK_EXAMPLES[0][0], BACKTICK_EXAMPLES[1][0]):
                with self.subTest(line=line[:30]):
                    raw = make_tree(["src/cart.ts"], checks=[line])
                    self.assertEqual(words_of(goalvet.vet_leaf(
                        raw, "1.1", code_map)), ["nocheck"])
                    split = goalvet.split_backticked(line)
                    tree = make_tree(["src/cart.ts"], checks=list(split))
                    self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map),
                                     [])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
