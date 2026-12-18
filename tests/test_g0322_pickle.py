"""G-0322: the project function is pickled by value with its closure. A module level function or Modal object it names is
pickled by reference or must be hydrated, and the container has no module `modal_projects` (2026-12-18)."""
from __future__ import annotations

import ast
import pathlib
import unittest

SOURCE = (pathlib.Path(__file__).resolve().parents[1] / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
# Names the body of a project function may read from the module: plain values and the `modal` package (a module is
# pickled by reference to a package the container has). Nothing defined in this file as a function or a Modal object.
ALLOWED_GLOBALS = {"TOOL", "VOLUMES", "LOGINS", "HELPER_VERSION", "APP_NAME", "SLICE_S", "modal"}


def _run_function():
    for node in ast.walk(TREE):
        if isinstance(node, ast.FunctionDef) and node.name == "_make":
            for inner in ast.walk(node):
                if isinstance(inner, ast.FunctionDef) and inner.name == "run":
                    return node, inner
    raise AssertionError("_make has no run function")


def _body_nodes(fn):
    """Every node of the body of the function. The decorator and the default values are read when the module loads, not
    when the container runs the function, so they are not part of the closure."""
    for stmt in fn.body:
        yield from ast.walk(stmt)


def _body_text(fn):
    return "\n".join(ast.unparse(stmt) for stmt in fn.body)


def _names_read(fn):
    return {n.id for n in _body_nodes(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


class ProjectFunctionClosureTests(unittest.TestCase):
    def test_the_body_reads_no_module_function_and_no_modal_object_of_this_file(self):
        _, run = _run_function()
        module_defs = {n.name for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        module_vars = {t.id for n in TREE.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        nodes = list(_body_nodes(run))
        local = {a.arg for a in run.args.args} | {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        local |= {n.name for n in nodes if isinstance(n, ast.FunctionDef)} | {"project"}
        local |= {a.arg for n in nodes if isinstance(n, ast.FunctionDef) for a in n.args.args}
        local |= {a.asname or a.name for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        for name in _names_read(run) - local:
            if name in module_defs or name in module_vars:
                self.assertIn(name, ALLOWED_GLOBALS, "the project function reads %s of the module: it would be pickled by reference" % name)

    def test_no_function_of_this_file_is_called_from_the_body(self):
        _, run = _run_function()
        module_funcs = {n.name for n in TREE.body if isinstance(n, ast.FunctionDef)}
        called = {c.func.id for c in _body_nodes(run) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        self.assertEqual(called & module_funcs, set())

    def test_the_volume_is_found_by_name_in_the_container(self):
        _, run = _run_function()
        text = _body_text(run)
        self.assertIn("modal.Volume.from_name(project.volume)", text)
        self.assertNotIn("volumes[", text)

    def test_the_path_is_added_before_deploy_is_imported(self):
        _, run = _run_function()
        text = _body_text(run)
        self.assertLess(text.index("sys.path.insert(0, TOOL)"), text.index("from deploy import container"))

    def test_the_old_slice_helpers_are_gone(self):
        names = {n.name for n in TREE.body if isinstance(n, ast.FunctionDef)}
        self.assertNotIn("_slice", names)
        self.assertNotIn("_keep_logins", names)


if __name__ == "__main__":
    unittest.main()
