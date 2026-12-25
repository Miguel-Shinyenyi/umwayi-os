"""G-0684a: a test module that is run as a script must run every class. The main call is the last statement of the file (a guard on purpose)."""
import ast
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def main_block_is_last(tree):
    """True when no class is defined after the `if __name__ == "__main__"` block."""
    seen = False
    for node in tree.body:
        if isinstance(node, ast.If) and "__main__" in ast.dump(node.test) and "main" in ast.dump(node):
            seen = True
        elif seen and isinstance(node, ast.ClassDef):
            return False
    return True


class MainBlockTests(unittest.TestCase):
    def test_no_test_module_defines_a_class_after_its_main_block(self):
        bad = [p.name for p in sorted(TESTS.rglob("test_*.py")) if not main_block_is_last(ast.parse(p.read_text(encoding="utf-8")))]
        self.assertEqual(bad, [])

    def test_the_guard_sees_a_class_after_the_block(self):
        tree = ast.parse('import unittest\nif __name__ == "__main__":\n    unittest.main()\nclass A(unittest.TestCase):\n    pass\n')
        self.assertFalse(main_block_is_last(tree))
        self.assertTrue(main_block_is_last(ast.parse('class A:\n    pass\nif __name__ == "__main__":\n    pass\n')))

    def test_every_class_of_the_judges_module_is_loaded_by_the_script_path(self):
        import sys
        sys.path.insert(0, str(TESTS.parent))
        from tests import test_g0681d_judges as m
        n = unittest.defaultTestLoader.loadTestsFromModule(m).countTestCases()
        self.assertGreaterEqual(n, 32)


if __name__ == "__main__":
    unittest.main()
