"""G-0724d (Q-1817, PR 595 rebuilt on main): the pin checker of deploy/imagecmds.py names an unpinned npm or pip install and passes the pinned ones."""
from __future__ import annotations

import ast
import pathlib
import unittest

from deploy import imagecmds as ic

MODAL = pathlib.Path(__file__).resolve().parents[1] / "deploy" / "modal_projects.py"


def modal_install_lines(constants=None) -> list:
    """Q-1817 and Q-1843: the shell lines `deploy/modal_projects.py` builds itself (the npm and pip helper installs), read from its source with
    `ast` (the `modal` package is not needed). `constants` replaces a constant, for the negative case."""
    tree = ast.parse(MODAL.read_text(encoding="utf-8"))
    names = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                names[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    names.update(constants or {})
    lines = []
    for loop in [n for n in tree.body if isinstance(n, (ast.For, ast.If))]:
        if isinstance(loop, ast.For) and isinstance(loop.iter, ast.Name):
            pairs = names.get(loop.iter.id, ())
        else:  # `if HELPER_VERSION:` the one helper
            pairs = ((names["HELPER_PACKAGE"], names["HELPER_VERSION"]),)
        for call in [c for c in ast.walk(loop) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "run_commands"]:
            if not call.args or not isinstance(call.args[0], ast.JoinedStr):
                continue
            expr = ast.Expression(call.args[0])
            ast.fix_missing_locations(expr)
            code = compile(expr, "<fstring>", "eval")
            for package, version in pairs:
                lines.append(eval(code, {}, dict(names, _package=package, _version=version)))  # noqa: S307 a format string of this repo
    return sorted(set(lines))


class UnpinnedInstalls(unittest.TestCase):
    def test_a_bare_or_moving_install_is_named(self):
        self.assertEqual(ic.unpinned_installs("npm install --global left-pad"), ["npm install left-pad"])
        self.assertEqual(ic.unpinned_installs("npm i -g left-pad@latest"), ["npm install left-pad@latest"])
        self.assertEqual(ic.unpinned_installs("a && python3 -m pip install requests>=2"), ["pip install requests>=2"])
        self.assertEqual(ic.unpinned_installs("pip install requests"), ["pip install requests"])
        self.assertTrue(ic.unpinned_installs("/v/bin/pip install -r reqs.txt"))
        self.assertTrue(ic.unpinned_installs("pip install"))

    def test_a_pinned_install_is_clean(self):
        for line in ("npm install --global @xai-official/grok@1.0.116", "npm i left-pad@1.3.0", "pip install requests==2.32.3",
                     "pip install --require-hashes -r reqs.txt", "curl -o x https://h/x && sha256sum -c x.sum", "echo pip installation"):
            self.assertEqual(ic.unpinned_installs(line), [], line)

    def test_every_image_command_of_the_file_is_pinned(self):
        tuples = ic.command_tuples()
        self.assertIn("AIDER_COMMANDS", tuples)
        self.assertIn("NODE_COMMANDS", tuples)
        for name, lines in tuples.items():
            for line in lines:
                self.assertEqual(ic.unpinned_installs(line), [], name)


class ModalProjectsLines(unittest.TestCase):
    def test_the_install_lines_of_modal_projects_are_found_and_pinned(self):
        lines = modal_install_lines()
        self.assertTrue(any("@xai-official/grok@" in l for l in lines), lines)
        self.assertTrue(any(l.startswith("pip install mistral-vibe==") for l in lines), lines)
        for line in lines:
            self.assertEqual(ic.unpinned_installs(line), [], line)

    def test_a_moving_version_in_modal_projects_would_be_named(self):
        lines = modal_install_lines({"EXTRA_HELPERS": (("@xai-official/grok", "latest"),), "EXTRA_PIP": (), "SEARCH_PIP": ()})
        bad = [x for l in lines for x in ic.unpinned_installs(l)]
        self.assertEqual(bad, ["npm install @xai-official/grok@latest"])


if __name__ == "__main__":
    unittest.main()
