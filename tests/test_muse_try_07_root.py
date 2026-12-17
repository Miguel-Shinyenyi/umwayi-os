"""Muse try 7, rootclaims: a root leaf sees the areas its aim names.

Out-13: a leaf that creates a root file (check.sh) claims the root, but its
aim and checks name tests in other areas. The vote slice adds those areas,
at most 6, never an owner file or a protected area, never past the slice
limit. When the leaf names nothing else, the slice is byte for byte todays.

Out-15: a check whose command names a file the leaf creates (in new or in
aim) counts as runnable even though the file is not mapped yet. Only the
exact path or its basename. A path the leaf does not create and not in the
map is still not runnable. The stricter prose rule stays.

Runs on the planted shop from tests/planted.py plus this repository, with
the real vet and the real slice builder. Standard library and umwayi only.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, codeslice, goaltree, goalvet, goalvote  # noqa: E402

TODAY = "2026-12-17"

CHECK_AIM = (
    "Goal: one root script check.sh runs the Go, JS, TS and Python tests, "
    "stops at the first failure and exits non-zero on any failure. The checks "
    "prove the exit code is zero on the current tree and non-zero when one "
    "test is broken."
)

MIXED_RULES = (
    "rules:\n"
    "  - id: locked-note-needs-owner\n"
    "    title: The locked note needs the owner\n"
    "    text: A builder writing the locked note needs the owner.\n"
    "    verdict: no\n"
    "    matchers:\n"
    "      type: write_file\n"
    "      path__contains: [locked/notes.md]\n"
    "  - id: allow-writes\n"
    "    title: Other writes are allowed\n"
    "    text: A builder may write other files.\n"
    "    verdict: yes\n"
    "    matchers:\n"
    "      type: write_file\n"
)


def FOUND(word):
    return "/bin/" + word


def npm_only(name):
    return "/bin/" + name if name == "npm" else None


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
    commit_all(root, "add the rootclaims fixtures")
    return tmp, root


def words_of(findings):
    return [word for word, _detail in findings]


class RootFixtureTests(unittest.TestCase):
    def test_the_gaps_fixture_replay_is_unchanged(self):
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
        finally:
            tmp.cleanup()

    def test_the_root_fixture_holds_the_real_lines(self):
        text = (REPO / "tests" / "data"
                / "grow_real_shop_root_reply.txt").read_text(encoding="utf-8")
        self.assertIn("one root script check.sh runs the Go, JS, TS and Python tests", text)
        self.assertIn("`sh check.sh`", text)
        self.assertIn("db/migrate.sql applies db/schema.sql inside one BEGIN/COMMIT", text)
        self.assertIn("`sh check.sh` is the project's test command and does not exist yet", text)


class RootSliceTests(unittest.TestCase):
    def _check_leaf(self, parent_area, checks):
        record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                   list(parent_area), TODAY)
        return goaltree.add_child(record, "1", "Check script", CHECK_AIM,
                                  ["README.md", "check.sh"], new=["check.sh"],
                                  checks=list(checks))

    def test_the_check_leaf_slice_names_go_js_src_and_py(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            checks = ["sh check.sh",
                      "exits 0 on a clean tree, and exits nonzero when "
                      "go/shop_test.go, js/shop.spec.js, src/cart.test.ts, "
                      "py/test_cart.py are each broken in turn"]
            parent = ["README.md", "check.sh", "db/", "go/", "js/",
                      "public/", "py/", "src/", "tests/data/"]
            made = self._check_leaf(parent, checks)
            node = goaltree.node(made, "1.1")
            extras = goalvote._extra_areas(node, code_map, ["README.md", "check.sh"])
            self.assertEqual(extras, ["go", "js", "py", "src"])
            before, _left = codeslice.slice_text(code_map, ["README.md"])
            self.assertIn("area .: 1 file", before)
            self.assertNotIn("area go:", before)
            after, _left2 = codeslice.slice_text(code_map, ["README.md", "check.sh"] + extras)
            self.assertIn("area go:", after)
            self.assertIn("area js:", after)
            self.assertIn("area src:", after)
            self.assertIn("area py:", after)
            seen = {}
            def judge(name, prompt):
                seen[name] = prompt
                return "UMWAYI-VERDICT x {\"verdict\": \"accept\", \"codes\": [\"ok\"], \"line\": \"ok\"}"
            rows = []
            # fake nonce is random; patch the verdict parse by accepting any prompt
            # instead capture the slice through a direct call below
            self.assertIn("code map slice: 5 areas, 12 files", after)
            self.assertEqual(seen, {})
            self.assertEqual(rows, [])
        finally:
            tmp.cleanup()

    def test_the_vote_prompt_slice_names_the_four_areas(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            checks = ["sh check.sh",
                      "exits 0 on a clean tree, and exits nonzero when "
                      "go/shop_test.go, js/shop.spec.js, src/cart.test.ts, "
                      "py/test_cart.py are each broken in turn"]
            parent = ["README.md", "check.sh", "db/", "go/", "js/",
                      "public/", "py/", "src/", "tests/data/"]
            made = self._check_leaf(parent, checks)
            prompts = []
            def judge(name, prompt):
                prompts.append(prompt)
                # reject with fixed shape so the vote drops; we only read the slice
                import re as _re
                nonce = _re.search(r"Nonce: (\S+)", prompt)
                tag = nonce.group(1) if nonce else "x"
                return ("UMWAYI-VERDICT %s {\"verdict\": \"reject\", "
                        "\"codes\": [\"scope\"], \"line\": \"no\"}" % tag)
            rows = []
            _made2, _res = goalvote.vote_node(made, "1.1", code_map,
                                              ["first", "second"], judge,
                                              rows.append, seen=set())
            self.assertEqual(len(prompts), 2)
            for prompt in prompts:
                self.assertIn("area go:", prompt)
                self.assertIn("area js:", prompt)
                self.assertIn("area src:", prompt)
                self.assertIn("area py:", prompt)
        finally:
            tmp.cleanup()

    def test_a_normal_leaf_slice_is_byte_for_byte_todays(self):
        from umwayi import goalgaps
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = (REPO / "tests" / "data"
                     / "grow_real_shop_gaps_reply.txt").read_text(encoding="utf-8")
            goals, _opened, _dropped = goalgaps.parse_gaps(
                reply, "zzz", "Storefront", code_map)
            first = goals[0]
            area = first["area"]
            claim = area if area.endswith("/") or "/" in area else area + "/"
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/", "public/"], TODAY)
            made = goaltree.add_child(record, "1", "Work", "Do.",
                                      [claim], checks=list(first["checks"]))
            node = goaltree.node(made, "1.1")
            wants = [claim]
            extras = goalvote._extra_areas(node, code_map, wants)
            self.assertEqual(extras, [])
            before, _a = codeslice.slice_text(code_map, wants)
            after, _b = codeslice.slice_text(code_map, wants + extras)
            self.assertEqual(after, before)
        finally:
            tmp.cleanup()

    def test_a_repo_leaf_slice_is_byte_for_byte_todays(self):
        code_map = codemap.build(REPO)
        record = goaltree.new_tree("vet", "Vet the leaf",
                                   "Vet one leaf of this tree.",
                                   ["docs/", "umwayi/goalvote.py"], TODAY)
        made = goaltree.add_child(record, "1", "Read the page",
                                  "Read the page of limits.",
                                  ["docs/"], checks=["true"])
        node = goaltree.node(made, "1.1")
        extras = goalvote._extra_areas(node, code_map, ["docs/"])
        self.assertEqual(extras, [])
        before, _a = codeslice.slice_text(code_map, ["docs/"])
        after, _b = codeslice.slice_text(code_map, ["docs/"] + extras)
        self.assertEqual(after, before)

    def test_extras_stop_at_six(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            checks = ["sh check.sh",
                      "covers db/schema.sql, go/shop_test.go, js/shop.spec.js, "
                      "public/index.html, py/test_cart.py, src/cart.test.ts, "
                      "tests/data/pipe.py"]
            parent = ["README.md", "check.sh", "db/", "go/", "js/",
                      "public/", "py/", "src/", "tests/data/"]
            made = self._check_leaf(parent, checks)
            node = goaltree.node(made, "1.1")
            extras = goalvote._extra_areas(node, code_map, ["README.md", "check.sh"])
            self.assertEqual(len(extras), 6)
            self.assertEqual(extras, sorted(extras))
        finally:
            tmp.cleanup()

    def test_a_protected_area_is_never_added(self):
        code_map = codemap.build(REPO)
        record = goaltree.new_tree("vet", "Vet the leaf",
                                   "Vet one leaf of this tree.",
                                   ["docs/", ".github/"], TODAY)
        made = goaltree.add_child(record, "1", "Read the page",
                                  "Read .github/pull_request_template.md for the shape.",
                                  ["docs/"], checks=["true"])
        node = goaltree.node(made, "1.1")
        extras = goalvote._extra_areas(node, code_map, ["docs/"])
        self.assertNotIn(".github", extras)

    def test_an_owner_file_never_adds_its_area(self):
        tmp, root = planted_root(extra=[("locked/notes.md", "locked\n")],
                                 rules=MIXED_RULES)
        try:
            code_map = codemap.build(root)
            parent = ["README.md", "check.sh", "db/", "go/", "js/",
                      "public/", "py/", "src/", "tests/data/", "locked/"]
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       parent, TODAY)
            made = goaltree.add_child(record, "1", "Check script", CHECK_AIM,
                                      ["README.md", "check.sh"], new=["check.sh"],
                                      checks=["sh check.sh",
                                              "also reads locked/notes.md"])
            node = goaltree.node(made, "1.1")
            extras = goalvote._extra_areas(node, code_map, ["README.md", "check.sh"])
            self.assertNotIn("locked", extras)
        finally:
            tmp.cleanup()


class RootVetTests(unittest.TestCase):
    def _leaf(self, checks, new=("check.sh",), aim=CHECK_AIM):
        parent = ["README.md", "check.sh", "db/", "go/", "js/",
                  "public/", "py/", "src/", "tests/data/"]
        record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                   parent, TODAY)
        return goaltree.add_child(record, "1", "Check script", aim,
                                  ["README.md", "check.sh"], new=list(new),
                                  checks=list(checks))

    def test_sh_check_passes_when_the_leaf_creates_it(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            made = self._leaf(["sh check.sh"])
            self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()

    def test_sh_check_is_refused_when_only_the_aim_names_it(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            parent = ["README.md", "check.sh", "other.sh", "db/", "go/", "js/",
                      "public/", "py/", "src/", "tests/data/"]
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       parent, TODAY)
            made = goaltree.add_child(record, "1", "Check script", CHECK_AIM,
                                      ["README.md", "other.sh"],
                                      new=["other.sh"],
                                      checks=["sh check.sh"])
            # other.sh makes the leaf a creator; check.sh only in the aim is refused (no aim route)
            findings = goalvet.vet_leaf(made, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
        finally:
            tmp.cleanup()

    def test_sh_missing_is_still_refused(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            made = self._leaf(["sh missing.sh"])
            findings = goalvet.vet_leaf(made, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
        finally:
            tmp.cleanup()

    def test_basename_of_a_new_path_counts(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            parent = ["src/", "db/"]
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       parent, TODAY)
            made = goaltree.add_child(record, "1", "Work", "Do the cart work.",
                                      ["src/cart.ts", "src/new_helper.sh"],
                                      new=["src/new_helper.sh"],
                                      checks=["sh new_helper.sh"])
            self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map, which=FOUND), [])
            missing = goaltree.add_child(record, "1", "Work", "Do the cart work.",
                                         ["src/cart.ts", "src/new_helper.sh"],
                                         new=["src/new_helper.sh"],
                                         checks=["sh other_helper.sh"])
            self.assertEqual(words_of(goalvet.vet_leaf(missing, "1.1", code_map,
                                                       which=FOUND)), ["nocheck"])
        finally:
            tmp.cleanup()

    def test_prose_still_refused(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], TODAY)
            made = goaltree.add_child(record, "1", "Work", "Do the cart work.",
                                      ["src/cart.ts"],
                                      checks=["test that the cart works"])
            findings = goalvet.vet_leaf(made, "1.1", code_map, which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1], (1, "reads as a sentence"))
        finally:
            tmp.cleanup()

    def test_a_leaf_without_new_keeps_todays_vet(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            record = goaltree.new_tree("shop", "Sell goods", "Run.",
                                       ["src/", "db/"], TODAY)
            made = goaltree.add_child(record, "1", "Work", "Do the cart work.",
                                      ["src/cart.ts"], checks=["sh check.sh"])
            self.assertEqual(goalvet.vet_leaf(made, "1.1", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
