"""B5 of the self-build blockers (G-0149): the rules action `goal_merge` and the refusal (umwayi/goalmerge.py). umwayi-os asks the rules and logs
the answer, then refuses, whatever the answer was: the merge word stays with the owner. A pull request that builds a real merge must change
these tests on purpose."""
import ast
import tempfile
import unittest
from pathlib import Path

from umwayi import goalmerge as gm, logbook, rules

WHEN = "2026-12-08"
GOOD = ("G-0012", "T-01", "Miguel-Shinyenyi/umwayi-os", 284)


def rules_text(verdict=None, repo=GOOD[2]):
    if verdict is None:
        return "rules: []\n"
    return (f"rules:\n  - id: merge-test\n    title: test\n    text: test\n    cause: test\n    verdict: {verdict}\n"
            f"    matchers:\n      type: goal_merge\n      repo: [{repo}]\n")


class ActionTests(unittest.TestCase):
    def test_the_action_has_the_fixed_fields(self):
        self.assertEqual(gm.action(*GOOD), {"type": "goal_merge", "goal": "G-0012", "task": "T-01", "repo": GOOD[2], "pr": 284})

    def test_bad_shapes_are_refused_and_the_message_never_carries_them(self):
        for args in (("G-12", "T-01", GOOD[2], 1), ("G-0012", "T1", GOOD[2], 1), ("G-0012", "T-01", "SECRET repo", 1),
                     ("G-0012", "T-01", "o/n.git", 1), ("G-0012", "T-01", GOOD[2], 0), ("G-0012", "T-01", GOOD[2], True),
                     ("G-0012", "T-01", GOOD[2], "5")):
            with self.subTest(args=args), self.assertRaises(gm.MergeRefused) as cm:
                gm.action(*args)
            self.assertNotIn("SECRET", str(cm.exception))

    def test_autonomy_can_never_move_goal_merge(self):
        self.assertIn("goal_merge", rules.NEVER_AUTONOMY)


class RefuseTests(unittest.TestCase):
    def refuse(self, text):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "rules.yaml").write_text(text, encoding="utf-8")
            result = gm.refuse(root, gm.action(*GOOD), WHEN)
            entries = [e for e in logbook.read_checked(root) if e.source == "umwayi check"]
            return result, entries

    def test_every_answer_is_refused_and_logged_once(self):
        for verdict, word in ((None, "ask"), ("yes", "yes"), ("no", "no"), ("ask", "ask")):
            with self.subTest(verdict=verdict):
                result, entries = self.refuse(rules_text(verdict))
                self.assertEqual(result, ("refused", word))
                self.assertEqual(len(entries), 1)
                self.assertIn("goal_merge", entries[0].added)

    def test_the_refusal_names_the_owner(self):
        self.assertIn("merge is the owner's word", gm.REFUSAL)


class NoMergeCodeTests(unittest.TestCase):
    def test_the_module_starts_nothing_and_has_no_network(self):
        src = Path(gm.__file__).read_text(encoding="utf-8")
        names = {n.names[0].name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Import)} | \
                {n.module for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)}
        for bad in ("subprocess", "socket", "urllib", "http", "umwayi.goalgit"):
            self.assertNotIn(bad, names)
        self.assertNotIn("gh", src.split('"""', 2)[2].replace("github", ""))  # no gh call in the code, only in the docstring


if __name__ == "__main__":
    unittest.main()
