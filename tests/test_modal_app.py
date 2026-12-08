"""deploy/modal_app.py (G-0170), read as source: CI has no `modal` package and no Modal account, so nothing here imports or runs it."""
import ast
import pathlib
import unittest

SRC = pathlib.Path(__file__).resolve().parent.parent / "deploy" / "modal_app.py"
TEXT = SRC.read_text(encoding="utf-8")
TREE = ast.parse(TEXT)


def constant(name):
    for node in TREE.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


class ModalAppTests(unittest.TestCase):
    def test_suites_are_a_fixed_list_and_their_modules_exist(self):
        suites = constant("SUITES")
        self.assertEqual(sorted(suites), ["goal", "landlock", "smoke"])
        root = SRC.parent.parent
        for name in suites["smoke"] + suites["landlock"]:
            self.assertTrue((root / (name.replace(".", "/") + ".py")).is_file(), name)
        self.assertTrue((root / "tests" / "goal").is_dir())

    def test_a_run_is_bounded_and_carries_no_secret(self):
        self.assertLessEqual(constant("TIMEOUT_S"), 30 * 60)
        self.assertNotIn("Secret", TEXT)
        self.assertNotIn("shell=True", TEXT)
        for word in ("TOKEN", "API_KEY", "ANTHROPIC", "OPENAI"):
            self.assertNotIn(word, TEXT)

    def test_it_is_run_not_deployed(self):
        self.assertNotIn(".deploy(", TEXT)
        self.assertNotIn("modal deploy", TEXT)
        self.assertNotIn("schedule=", TEXT)
        self.assertIn("@app.local_entrypoint()", TEXT)

    def test_private_and_state_folders_are_not_shipped(self):
        call = TEXT[TEXT.index("add_local_dir("):]
        call = call[:call.index(")\n")]
        for skipped in (".git", ".umwayi", "memory/private", "node_modules"):
            self.assertIn(skipped, call)

    def test_the_summary_keeps_only_the_count_and_the_verdict(self):
        fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "summary")
        scope = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(SRC), "exec"), scope)
        out = "test_a ... ok\nsecret text\n----\nRan 12 tests in 0.5s\n\nOK\n"
        self.assertEqual(scope["summary"](out), "Ran 12 tests in 0.5s OK")
        self.assertEqual(scope["summary"]("nothing"), "Ran ? no verdict")


if __name__ == "__main__":
    unittest.main()
