"""Muse try 7, step 1 (2026-12-15): the code map that leads the planning of a goal.

`umwayi/codemap.py` walks the files git tracks and returns one record: one
area per folder, each file with its language, size, test files and the rules
answer for a builder writing it.
Standard library and umwayi only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import planted_tmp, add_rules_file, commit_all, make_planted_project  # noqa: E402
from umwayi import codemap  # noqa: E402

FORBIDDEN = ("umwayi/", "deploy/", "tools/", "tests/goal")


def tracked(root: Path) -> set:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True)
    return {e for e in out.stdout.decode("utf-8").split("\0") if e}


def record_paths(record: dict) -> list:
    return [e["path"] for a in record["areas"] for e in a["files"]]


def by_path(record: dict) -> dict:
    return {e["path"]: e for a in record["areas"] for e in a["files"]}


class Step01PlantedProjectTests(unittest.TestCase):
    """A planted web front and database, no test map and no rules file."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_tracked_file_is_listed_exactly_once(self):
        record = codemap.build(self.root)
        listed = record_paths(record) + [e["path"] for e in record["skipped"]]
        self.assertEqual(sorted(listed), sorted(tracked(self.root)))
        self.assertEqual(len(set(listed)), len(listed))
        self.assertEqual(record["skipped"], [])

    def test_name_match_finds_the_test_and_schema_gets_none(self):
        files = by_path(codemap.build(self.root))
        self.assertEqual(files["src/cart.ts"]["tests"], ["src/cart.test.ts"])
        self.assertEqual(files["src/cart.ts"]["tests_how"], "names")
        self.assertEqual(files["db/schema.sql"]["tests"], [])
        self.assertEqual(files["db/schema.sql"]["tests_how"], "none")

    def test_full_path_names_the_file(self):
        files = by_path(codemap.build(self.root))
        self.assertEqual(files["public/index.html"]["tests"], ["public/page.test.ts"])
        self.assertEqual(files["public/index.html"]["tests_how"], "names")

    def test_dotted_import_names_the_python_file(self):
        files = by_path(codemap.build(self.root))
        self.assertEqual(files["py/cart.py"]["tests"], ["py/shopper_test.py", "py/test_cart.py"])
        self.assertEqual(files["py/cart.py"]["tests_how"], "names")

    def test_name_marks_match_in_any_folder(self):
        files = by_path(codemap.build(self.root))
        self.assertEqual(files["go/shop.go"]["tests"], ["go/shop_test.go"])
        self.assertEqual(files["go/shop.go"]["tests_how"], "names")
        self.assertEqual(files["js/shop.js"]["tests"], ["js/shop.spec.js"])
        self.assertEqual(files["js/shop.js"]["tests_how"], "names")

    def test_bare_base_name_is_no_match(self):
        files = by_path(codemap.build(self.root))
        # src/mention.test.ts only mentions the cart in prose: cart.ts keeps
        # the one test that really covers it.
        self.assertEqual(files["src/cart.ts"]["tests"], ["src/cart.test.ts"])
        # db/migrate.sql only mentions the schema stem: nothing covers it.
        self.assertEqual(files["db/schema.sql"]["tests"], [])
        self.assertEqual(files["db/schema.sql"]["tests_how"], "none")

    def test_every_entry_carries_its_real_total(self):
        files = by_path(codemap.build(self.root))
        for path, entry in files.items():
            self.assertEqual(entry["tests_total"], len(entry["tests"]), path)
            self.assertEqual(entry["tests"], sorted(entry["tests"]), path)
            self.assertLessEqual(len(entry["tests"]), 12, path)

    def test_a_helper_is_no_test(self):
        files = by_path(codemap.build(self.root))
        # tests/data/fake_loop.py holds the full path of pipe.py, but it is a
        # helper by name, so its text is never searched and it covers nothing.
        self.assertEqual(files["tests/data/pipe.py"]["tests"], [])
        self.assertEqual(files["tests/data/pipe.py"]["tests_how"], "none")
        self.assertEqual(files["tests/data/fake_loop.py"]["tests"], [])
        self.assertEqual(files["tests/data/fake_loop.py"]["tests_how"], "none")
        listed = [t for e in files.values() for t in e["tests"]]
        self.assertNotIn("tests/data/fake_loop.py", listed)

    def test_same_folder_finds_the_tests_and_a_test_file_gets_none(self):
        files = by_path(codemap.build(self.root))
        self.assertEqual(files["src/app.ts"]["tests"], ["src/cart.test.ts", "src/mention.test.ts"])
        self.assertEqual(files["src/app.ts"]["tests_how"], "folder")
        self.assertEqual(files["src/cart.test.ts"]["tests"], [])
        self.assertEqual(files["src/cart.test.ts"]["tests_how"], "none")

    def test_no_rules_file_gives_yes_everywhere(self):
        record = codemap.build(self.root)
        self.assertIs(record["rules_file"], False)
        self.assertIsNone(record["rules_as"])
        for path in record_paths(record):
            self.assertEqual(by_path(record)[path]["rules"], "yes", path)


class Step01PlantedRulesTests(unittest.TestCase):
    """The same planted project with a rules file that lets a builder write
    src/ and asks for db/ and for the rules file itself."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        add_rules_file(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_asks_and_other_files_say_yes(self):
        record = codemap.build(self.root)
        self.assertIs(record["rules_file"], True)
        self.assertIsNone(record["rules_as"])
        files = by_path(record)
        self.assertEqual(files["db/schema.sql"]["rules"], "ask")
        self.assertEqual(files["src/cart.ts"]["rules"], "yes")

    def test_builder_write_src_yes_and_db_ask_picked_by_asking(self):
        record = codemap.build(self.root)
        files = by_path(record)
        # The yes file under the source tree is picked by asking the rules,
        # not by a name written here or in the module.
        src_yes = sorted(p for p in record_paths(record)
                         if p.startswith("src/") and not codemap._is_test(p)
                         and files[p]["rules"] == "yes")
        self.assertTrue(src_yes, "no source file says yes for a builder write")
        self.assertEqual(files["src/cart.ts"]["rules"], "yes")
        self.assertEqual(files["db/schema.sql"]["rules"], "ask")
        self.assertIn(files["rules.yaml"]["rules"], ("ask", "no"))


class PlantedPathIsNotARuleInputTests(unittest.TestCase):
    """G-0521: the rules match on the absolute path, so a temp folder whose
    random name ends in "db" made every file ask (a flake on main)."""

    def test_a_folder_name_ending_db_makes_every_file_ask(self):
        with tempfile.TemporaryDirectory(suffix="db") as tmp:
            root = make_planted_project(Path(tmp) / "planted")
            add_rules_file(root)
            files = by_path(codemap.build(root))
        self.assertEqual(files["src/cart.ts"]["rules"], "ask")

    def test_the_planted_folder_name_never_ends_in_a_rule_word(self):
        for _ in range(50):
            with planted_tmp() as tmp:
                self.assertTrue(tmp.endswith("-x"), tmp)
                root = make_planted_project(Path(tmp) / "planted")
                add_rules_file(root)
                files = by_path(codemap.build(root))
                self.assertEqual(files["src/cart.ts"]["rules"], "yes")

    def test_a_random_name_ending_db_still_gives_yes(self):
        real = tempfile._RandomNameSequence.__next__
        with mock.patch.object(tempfile._RandomNameSequence, "__next__",
                               lambda self: "abcdefdb"):
            with planted_tmp() as tmp:
                root = make_planted_project(Path(tmp) / "planted")
                add_rules_file(root)
                files = by_path(codemap.build(root))
        self.assertEqual(files["src/cart.ts"]["rules"], "yes")
        self.assertIsNotNone(real)


class PlantedTmpScanTests(unittest.TestCase):
    """Q-1236: a test that plants a path matcher rule must build its root with
    planted_tmp(), or a random temp name that ends in a rule word flakes."""

    TESTS = Path(__file__).resolve().parent

    def offenders(self):
        found = []
        for path in sorted(self.TESTS.rglob("*.py")):
            if path.name == "planted.py" or path.resolve() == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8")
            imports = re.search(r"^from tests\.planted import (.*)$", text, re.M)
            if imports is None:
                continue
            names = imports.group(1)
            plants = "path__" in text or "add_rules_file" in names or "RULES" in names
            if not plants:
                continue
            for line in text.splitlines():
                if re.search(r"\b(TemporaryDirectory|mkdtemp)\(", line) and "suffix=" not in line:
                    found.append(path.relative_to(self.TESTS.parent).as_posix())
                    break
        return found

    def test_no_test_that_plants_a_path_rule_makes_its_own_temp_folder(self):
        found = self.offenders()
        self.assertEqual(
            found, [],
            "These test files plant a path matcher rule but build their root with "
            "TemporaryDirectory or mkdtemp. Use planted_tmp() from tests/planted.py: "
            + ", ".join(found),
        )


RUN_RULES = (
    "rules:\n"
    "  - id: db-needs-owner\n"
    "    title: Database changes need the owner\n"
    "    text: A builder writing under db/ needs the owner.\n"
    "    verdict: ask\n"
    "    matchers:\n"
    "      type: [tool_write, tool_fs_write]\n"
    "      path__contains: [db/]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: [tool_write, tool_fs_write]\n"
)

RUN_RULES_KIRO = (
    "rules:\n"
    "  - id: db-needs-owner\n"
    "    title: Database changes need the owner\n"
    "    text: A builder writing under db/ needs the owner.\n"
    "    verdict: ask\n"
    "    matchers:\n"
    "      type: [tool_fs_write]\n"
    "      input_path__contains: [db/]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: [tool_fs_write]\n"
)


class Step01FromImportTests(unittest.TestCase):
    """A Python file is also covered by a test that brings it in with a
    from import of its own package: with or without as, in a list, at any
    indent, in parentheses over several lines. A bare mention is no cover."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        extra = {
            "py/purse.py": "class Purse:\n    def __init__(self):\n        self.coins = []\n",
            "py/purse_alias_test.py": "from py import purse as p\n\nheld = p.Purse()\n",
            "py/purse_multi_test.py": "from py import (\n    purse,\n    shopper,\n)\n\nheld = purse.Purse()\n",
            "py/purse_indent_test.py": "def make():\n    from py import purse\n\n    return purse.Purse()\n",
            "py/purse_prose_test.py": "# the purse holds coins for the shop\nfrom shop import purse\n\nNOTE = \"purse\"\n",
        }
        for rel, text in extra.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        commit_all(self.root, "a module with from import tests")

    def tearDown(self):
        self.tmp.cleanup()

    def test_from_forms_cover_the_module(self):
        files = by_path(codemap.build(self.root))
        entry = files["py/purse.py"]
        self.assertEqual(entry["tests_how"], "names")
        self.assertEqual(entry["tests_total"], 3)
        self.assertEqual(entry["tests"], ["py/purse_alias_test.py", "py/purse_indent_test.py",
                                          "py/purse_multi_test.py"])

    def test_bare_mention_and_other_package_are_no_cover(self):
        files = by_path(codemap.build(self.root))
        self.assertNotIn("py/purse_prose_test.py", files["py/purse.py"]["tests"])
        # The older dotted import cover of the cart module is unchanged.
        self.assertEqual(files["py/cart.py"]["tests"], ["py/shopper_test.py", "py/test_cart.py"])


class Step01BuilderRunRulesTests(unittest.TestCase):
    """With a rules file and a named builder, the map asks the rules the
    question a run asks: the platform's own write in a task worktree, with
    no worktree made and nothing written. An ordinary file says yes, a
    protected path says no, and a file the rules really ask about says ask."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def run_named(self, rules_text, platform):
        add_rules_file(self.root, rules_text)
        with mock.patch.object(codemap, "_first_builder", return_value="planted-builder"), \
                mock.patch.object(codemap, "_builder_platform", return_value=platform):
            return codemap.build(self.root)

    def test_claude_builder_write_yes_protected_no_db_ask(self):
        record = self.run_named(RUN_RULES, "claude-code")
        self.assertIs(record["rules_file"], True)
        self.assertEqual(record["rules_as"], "planted-builder")
        files = by_path(record)
        self.assertEqual(files["src/cart.ts"]["rules"], "yes")
        self.assertEqual(files["rules.yaml"]["rules"], "no")
        self.assertEqual(files["db/schema.sql"]["rules"], "ask")
        marks = [files[p]["rules"] for p in record_paths(record)]
        self.assertIn("yes", marks)
        self.assertIn("no", marks)

    def test_kiro_builder_write_asks_its_own_field(self):
        record = self.run_named(RUN_RULES_KIRO, "kiro")
        files = by_path(record)
        self.assertEqual(files["src/cart.ts"]["rules"], "yes")
        self.assertEqual(files["rules.yaml"]["rules"], "no")
        self.assertEqual(files["db/schema.sql"]["rules"], "ask")
        marks = [files[p]["rules"] for p in record_paths(record)]
        self.assertIn("yes", marks)
        self.assertIn("no", marks)

    def test_no_worktree_is_made_and_nothing_is_written(self):
        add_rules_file(self.root, RUN_RULES)
        before = tracked(self.root)
        with mock.patch.object(codemap, "_first_builder", return_value="planted-builder"), \
                mock.patch.object(codemap, "_builder_platform", return_value="claude-code"):
            codemap.build(self.root)
        self.assertFalse(Path(codemap._task_worktree(self.root)).exists())
        self.assertEqual(tracked(self.root), before)


class Step01CapTests(unittest.TestCase):
    """A file many tests touch lists at most twelve, with the real total."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def test_at_most_twelve_tests_with_the_real_total(self):
        for n in range(1, 14):
            path = self.root / f"cap/t{n:02d}_test.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# see cap/mod.py ({n})\n", encoding="utf-8")
        (self.root / "cap" / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
        commit_all(self.root, "a source many tests touch")
        files = by_path(codemap.build(self.root))
        entry = files["cap/mod.py"]
        self.assertEqual(entry["tests_how"], "names")
        self.assertEqual(entry["tests_total"], 13)
        self.assertEqual(entry["tests"], [f"cap/t{n:02d}_test.py" for n in range(1, 13)])


class Step01PlantedTestMapTests(unittest.TestCase):
    """With a test map file, the map says how map."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def write_map(self, data: dict) -> str:
        path = self.root / "test-map.json"
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        commit_all(self.root, "add a test map")
        return "test-map.json"

    def test_plain_shape_is_how_map(self):
        name = self.write_map({"src/app.ts": ["public/index.html"]})
        files = by_path(codemap.build(self.root, test_map=name))
        self.assertEqual(files["src/app.ts"]["tests"], ["public/index.html"])
        self.assertEqual(files["src/app.ts"]["tests_how"], "map")

    def test_files_shape_is_how_map(self):
        name = self.write_map({"files": {"src/cart.ts": ["src/cart.test.ts"]}})
        files = by_path(codemap.build(self.root, test_map=name))
        self.assertEqual(files["src/cart.ts"]["tests"], ["src/cart.test.ts"])
        self.assertEqual(files["src/cart.ts"]["tests_how"], "map")


class Step01RepoTests(unittest.TestCase):
    """The same behaviour on this repository."""

    def test_every_tracked_file_appears_exactly_once(self):
        record = codemap.build(REPO)
        listed = record_paths(record) + [e["path"] for e in record["skipped"]]
        self.assertEqual(set(listed), tracked(REPO))
        self.assertEqual(len(set(listed)), len(listed))

    def test_no_named_builder_gives_null_and_bare_marks(self):
        record = codemap.build(REPO)
        self.assertIsNone(record["rules_as"])
        files = by_path(record)
        for rel in record_paths(record):
            self.assertEqual(files[rel]["rules"], "ask", rel)

    def test_builder_write_marks_source_yes_and_rules_file(self):
        with mock.patch.object(codemap, "_first_builder", return_value="repo-builder"), \
                mock.patch.object(codemap, "_builder_platform", return_value="claude-code"):
            record = codemap.build(REPO)
        self.assertEqual(record["rules_as"], "repo-builder")
        files = by_path(record)
        # The yes file under the source tree is picked by asking the rules,
        # not by a name written here or in the module.
        src_yes = sorted(p for p in record_paths(record)
                         if "/" in p and not codemap._is_test(p)
                         and files[p]["rules"] == "yes")
        self.assertTrue(src_yes, "no source file says yes for a builder write")
        self.assertIn(files["rules.yaml"]["rules"], ("ask", "no"))

    def test_the_whole_build_takes_under_twenty_seconds(self):
        start = time.monotonic()
        codemap.build(REPO)
        self.assertLess(time.monotonic() - start, 20)


class Step01DeterminismTests(unittest.TestCase):
    """Two builds of the same tree give the same record apart from made."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_builds_agree_apart_from_made(self):
        first = codemap.build(self.root)
        second = codemap.build(self.root)
        self.assertTrue(re.fullmatch(r"\d{4}-\d{2}-\d{2}", first["made"]))
        first["made"] = second["made"] = "X"
        self.assertEqual(json.dumps(first, indent=2, sort_keys=True),
                         json.dumps(second, indent=2, sort_keys=True))


class Step01SkippedTests(unittest.TestCase):
    """A binary file and a too large file land in skipped."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        blob = self.root / "assets" / "logo.png"
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01binary\xff\xfe")
        big = self.root / "data" / "big.bin"
        big.parent.mkdir(parents=True, exist_ok=True)
        big.write_bytes(b"\0" * (codemap.MAX_BYTES + 1))
        commit_all(self.root, "add a binary and a big file")

    def tearDown(self):
        self.tmp.cleanup()

    def test_binary_and_too_large_land_in_skipped(self):
        record = codemap.build(self.root)
        skipped = {e["path"]: e["why"] for e in record["skipped"]}
        self.assertEqual(skipped.get("assets/logo.png"), "binary")
        self.assertEqual(skipped.get("data/big.bin"), "too_large")
        listed = record_paths(record) + list(skipped)
        self.assertEqual(sorted(listed), sorted(tracked(self.root)))
        self.assertEqual(len(set(listed)), len(listed))


class Step01NoOwnerPathsTests(unittest.TestCase):
    """The module names no path of this project: it takes every root as given."""

    def test_source_holds_no_owner_path(self):
        text = (REPO / "umwayi" / "codemap.py").read_text(encoding="utf-8")
        for word in FORBIDDEN:
            self.assertNotIn(word, text)


class Step01CommandTests(unittest.TestCase):
    """`umwayi map build` writes the record; `umwayi map show` prints it."""

    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")

    def tearDown(self):
        self.tmp.cleanup()

    def run_umwayi(self, *argv: str):
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(self.root), *argv],
                              cwd=REPO, capture_output=True, text=True)

    def test_build_writes_and_show_prints(self):
        built = self.run_umwayi("map", "build")
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertRegex(built.stdout.strip(), r"^Wrote .umwayi/code-map.json: \d+ areas, \d+ files, \d+ skipped\.$")
        record = json.loads((self.root / ".umwayi" / "code-map.json").read_text(encoding="utf-8"))
        self.assertEqual(record["version"], 2)  # G-0722b: version 2 adds the code graph fields
        shown = self.run_umwayi("map", "show")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("src/cart.ts", shown.stdout)
        one = self.run_umwayi("map", "show", "src")
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertIn("src/cart.ts", one.stdout)
        self.assertNotIn("db/schema.sql", one.stdout)


if __name__ == "__main__":
    unittest.main()
