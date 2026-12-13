"""Q-0222: list the tests that start a child process of umwayi and hand it a fixed day the child compares with today.

Why: tests/serve/support.py held a token record whose last day was 2026-12-12, and a test that starts the real server
read the real date. On that day every pull request broke (fixed in pull request 367). A fixed day is harmless inside one
process with a fake clock. It is a time bomb when a real child of umwayi reads the real clock.

    python3 -m tools.fixed_date_tests [--root DIR]

Exit 0: nothing found. Exit 1: one line for each finding, `tests/FILE.py:LINE: KEY DATE`. Exit 2: a file under tests/
could not be read or parsed (named on stderr).

What it looks for, in every .py file under tests/ that starts a child of umwayi:

  - a dict with a key that names a last day (`expires`, `until` and the other words of DATE_KEYS) and a fixed day as
    its value: `{"expires": "2026-12-12"}`;
  - text with such a key and a fixed day: `"until: 2026-12-12"`, or `f"until: {LAST}"` where LAST is a fixed day;
  - an option with a fixed day: `["--until", LAST]`;
  - a call of a helper from another file under tests/ whose parameter of such a name has a fixed day as its default and
    is not given in the call. The line is the call, and the text says where the day comes from.

A file starts a child of umwayi when it holds an argument list with `"-m", "umwayi"`, or uses a function or class from
another file under tests/ that does. A fixed day is a text constant in the shape 2026-12-12 (a time may follow), or a
name that is given such a constant once and nothing else.

What it cannot see. It reads the source and runs nothing, so it misses:

  - a day built at run time from parts, read from a file, or kept in a fixture file that is not Python;
  - a day under a key that is not in DATE_KEYS (`created`, `date` and the like are left alone on purpose: a child does
    not refuse a record for a day in the past that is not a last day);
  - a child started in another way (a shell string, `os.system`, a helper outside tests/, a console script);
  - a helper reached through more than one file, a name given a value twice, or a day passed through a function;
  - whether the child really compares the day with today. A finding is a place to look, not a proven fault.
"""
import ast
import re
import sys
from pathlib import Path

DATE_KEYS = ("expires", "until", "last_day", "valid_until", "not_after", "deadline", "expiry", "expires_on")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?")
_KEYS = "|".join(sorted(DATE_KEYS, key=len, reverse=True))
_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_])(" + _KEYS + r")[\"']?\s*[:=]\s*[\"']?(" + _DATE.pattern + r")")
_KEY_AT_END = re.compile(r"(?<![A-Za-z0-9_])(" + _KEYS + r")[\"']?\s*[:=]\s*[\"']?$")


class Unreadable(Exception):
    """A file under tests/ that could not be read or parsed. `rel` names it."""

    def __init__(self, rel: str):
        super().__init__(rel)
        self.rel = rel


def _is_date(value) -> bool:
    return isinstance(value, str) and _DATE.fullmatch(value) is not None


def _starts_child(node) -> bool:
    """True when `node` holds an argument list with "-m" and then "umwayi"."""
    for sub in ast.walk(node):
        if isinstance(sub, (ast.List, ast.Tuple)):
            words = [e.value if isinstance(e, ast.Constant) else None for e in sub.elts]
            if any(a == "-m" and b == "umwayi" for a, b in zip(words, words[1:])):
                return True
    return False


class _Module:
    """What one file under tests/ says, read once."""

    def __init__(self, root: Path, path: Path):
        self.rel = path.relative_to(root).as_posix()
        try:
            self.tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError):
            raise Unreadable(self.rel) from None
        self.path = path
        self.package = path.parent.relative_to(root).parts  # ("tests", "serve")
        self.constants = self._constants()
        self.defs = {n.name: n for n in self.tree.body
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        self.child_defs = self._child_defs()
        self.direct_child = _starts_child(self.tree)

    def _constants(self) -> dict:
        """name -> (date, line) for each name that is given one fixed day and nothing else in this file."""
        seen = {}
        for node in ast.walk(self.tree):
            targets, value = [], None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                targets, value = [node.target], node.value
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        seen.setdefault(name.id, []).append((value, node.lineno))
        out = {}
        for name, gives in seen.items():
            value, line = gives[0]
            if len(gives) == 1 and isinstance(value, ast.Constant) and _is_date(value.value):
                out[name] = (value.value, line)
        return out

    def _child_defs(self) -> set:
        """The top level functions and classes that start a child, by themselves or through another one of this file."""
        found = {name for name, node in self.defs.items() if _starts_child(node)}
        changed = True
        while changed:
            changed = False
            for name, node in self.defs.items():
                if name in found:
                    continue
                used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
                used |= {b.id for b in getattr(node, "bases", ()) if isinstance(b, ast.Name)}
                if used & found:
                    found.add(name)
                    changed = True
        return found

    def date_params(self) -> dict:
        """function name -> [(parameter, position or None, date, line)] for parameters whose default is a fixed day."""
        out = {}
        for name, node in self.defs.items():
            if isinstance(node, ast.ClassDef):
                continue
            a = node.args
            positional = a.posonlyargs + a.args
            pairs = list(zip(positional[len(positional) - len(a.defaults):], a.defaults))
            pairs += [(arg, d) for arg, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
            for arg, default in pairs:
                if arg.arg in DATE_KEYS and isinstance(default, ast.Constant) and _is_date(default.value):
                    where = positional.index(arg) if arg in positional else None
                    out.setdefault(name, []).append((arg.arg, where, default.value, node.lineno))
        return out


class _Finder:
    def __init__(self, root: Path):
        self.root = root
        self.modules = {}

    def module(self, path: Path):
        key = str(path)
        if key not in self.modules:
            self.modules[key] = _Module(self.root, path)
        return self.modules[key]

    def resolve(self, parts) -> Path | None:
        """The file under tests/ of a dotted module name, or None."""
        if not parts or parts[0] != "tests":
            return None
        base = self.root.joinpath(*parts)
        for path in (base.with_suffix(".py"), base / "__init__.py"):
            if path.is_file():
                return path
        return None

    def imports(self, mod: _Module):
        """(aliases, names): alias -> helper module, and name -> (helper module, its name there)."""
        aliases, names = {}, {}
        for node in ast.walk(mod.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    path = self.resolve(alias.name.split("."))
                    if path is not None and alias.asname:
                        aliases[alias.asname] = self.module(path)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(mod.package) - (node.level - 1)
                    if keep < 1:
                        continue
                    base = list(mod.package[:keep])
                else:
                    base = []
                base += node.module.split(".") if node.module else []
                for alias in node.names:
                    shown = alias.asname or alias.name
                    as_module = self.resolve(base + [alias.name])
                    if as_module is not None:
                        aliases[shown] = self.module(as_module)
                        continue
                    holder = self.resolve(base)
                    if holder is not None:
                        names[shown] = (self.module(holder), alias.name)
        return aliases, names

    def look(self, mod: _Module) -> list:
        aliases, names = self.imports(mod)

        def target(node):
            """(helper module, name there) of a Name or `alias.name` that comes from another file under tests/."""
            if isinstance(node, ast.Name) and node.id in names:
                return names[node.id]
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
                return aliases[node.value.id], node.attr
            return None

        child = mod.direct_child
        if not child:
            for node in ast.walk(mod.tree):
                got = target(node)
                if got is not None and got[1] in got[0].child_defs:
                    child = True
                    break
        if not child:
            return []

        def fixed(node):
            """(date, source or None) when `node` is a fixed day; the source is `rel:line` in another file."""
            if isinstance(node, ast.Constant) and _is_date(node.value):
                return node.value, None
            if isinstance(node, ast.Name) and node.id in mod.constants:
                return mod.constants[node.id][0], None
            got = target(node)
            if got is not None and got[1] in got[0].constants:
                date, line = got[0].constants[got[1]]
                return date, f"{got[0].rel}:{line}"
            return None

        def text(key, date, source=None):
            return f"{key} {date}" + (f" from {source}" if source else "")

        found = set()
        for node in ast.walk(mod.tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    got = fixed(value) if isinstance(key, ast.Constant) and key.value in DATE_KEYS else None
                    if got:
                        found.add((mod.rel, value.lineno, text(key.value, *got)))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                for m in _IN_TEXT.finditer(node.value):
                    found.add((mod.rel, node.lineno, text(m.group(1), m.group(2))))
            elif isinstance(node, ast.JoinedStr):
                for before, part in zip(node.values, node.values[1:]):
                    if isinstance(before, ast.Constant) and isinstance(before.value, str) \
                            and isinstance(part, ast.FormattedValue):
                        m, got = _KEY_AT_END.search(before.value), fixed(part.value)
                        if m and got:
                            found.add((mod.rel, node.lineno, text(m.group(1), *got)))
            elif isinstance(node, (ast.List, ast.Tuple)):
                for option, value in zip(node.elts, node.elts[1:]):
                    if isinstance(option, ast.Constant) and isinstance(option.value, str) \
                            and option.value.startswith("--") and option.value[2:].replace("-", "_") in DATE_KEYS:
                        got = fixed(value)
                        if got:
                            found.add((mod.rel, value.lineno, text(option.value[2:], *got)))
            elif isinstance(node, ast.Call):
                got = target(node.func)
                if got is None:
                    continue
                helper, name = got
                given = {k.arg for k in node.keywords}
                open_ended = None in given or any(isinstance(a, ast.Starred) for a in node.args)
                for param, where, date, line in helper.date_params().get(name, ()):
                    by_position = where is not None and where < len(node.args)
                    if param not in given and not by_position and not open_ended:
                        found.add((mod.rel, node.lineno, text(param, date, f"{helper.rel}:{line}")))
        return sorted(found)


def find(root) -> list:
    """[(file, line, text)] sorted, for every .py file under `root`/tests. Raises Unreadable for a file it cannot parse."""
    root = Path(root).resolve()
    finder = _Finder(root)
    out = []
    tests = root / "tests"
    for path in sorted(tests.rglob("*.py")) if tests.is_dir() else ():
        if "__pycache__" in path.parts:
            continue
        out.extend(finder.look(finder.module(path)))
    return sorted(out)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    root = Path(__file__).resolve().parents[1]
    if argv[:1] == ["--root"] and len(argv) == 2:
        root = Path(argv[1])
    elif argv:
        print("usage: python3 -m tools.fixed_date_tests [--root DIR]", file=sys.stderr)
        return 2
    try:
        found = find(root)
    except Unreadable as e:
        print(f"fixed_date_tests: {e.rel} could not be read or parsed", file=sys.stderr)
        return 2
    for rel, line, text in found:
        print(f"{rel}:{line}: {text}")
    if found:
        print(f"fixed_date_tests: {len(found)} place(s) give a child of umwayi a fixed last day")
        return 1
    print("fixed_date_tests: no test gives a child of umwayi a fixed last day")
    return 0


if __name__ == "__main__":
    sys.exit(main())
