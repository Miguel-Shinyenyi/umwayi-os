"""G-0716v (owner order 2026-12-27, Q-1724, Q-1725): fewer CI rounds. PR 582 needed four rounds: the fix loop fixed the tests CI named, then CI named the
next sibling (one behaviour change broke tests in five modules that share no file name with it), and the nearby run covered 12 of 380 test modules.

This module is pure: selection and words only. It starts no process, reads no network and reads files only through the `read` function it is given.

- `words(diff)`: the names and old outcome words a diff removes or changes.
- `rank(entries, read, words, bad)`: the nearby candidates, most relevant first (names, then imports, then guard; a module that mentions a word
  of the diff before one that does not; a module known to fail on the base left out). Test impact selection, as Meta and Bazel do it, in the small.
- `groups(failing, tests, read)`: for each failing test module, the other test modules that share its helper module (a `tests/**` file that is not a
  test) or the quoted outcome words of its assertions. A cause group is one helper or one set of words.
- `fix_lines(groups)`: the lines of the fix packet that tell the builder to fix every cause group before the single push.
- `line(pinned, ran, batches)`: the one report line of a nearby run."""

from __future__ import annotations

import re

MAX_WORDS = 40
MAX_GROUPS = 8
MAX_SIBLINGS = 30
KIND_RANK = {"own": 0, "text": 1, "names": 2, "imports": 3, "guard": 4, "plan": 5, "sibling": 1}
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{5,40}")
_DEF = re.compile(r"\bdef\s+([A-Za-z_][A-Za-z0-9_]{2,40})")
_QUOTED = re.compile(r"[\"']([^\"'\n]{10,100})[\"']")
_IMPORT = re.compile(r"^\s*(?:from\s+(tests(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+import\s+([^\n#(]+)|import\s+(tests(?:\.[A-Za-z_][A-Za-z0-9_]*)+))", re.M)
_ASSERT = re.compile(r"assert\w*\(.*|self\.fail\(.*")
_COMMON = frozenset("return import assert False True None self class which would should there their these those about after before string "
                    "number value values result results output because without within during where while print format".split())

LINE_RAN = "Nearby tests: pinned {m}, ran {n}, left out {k}, batches {b}"
LINE_SECONDS = " in {s} s"  # Q-1769: the seconds the batches took, so a time cap that cut the run shows


def words(diff, limit=MAX_WORDS) -> list:
    """The identifiers of the functions the diff changes and the words of the lines it removes, each once, at most `limit`. Pure."""
    out = []
    for raw in str(diff or "").split("\n"):
        if raw.startswith(("---", "+++")):
            continue
        found = []
        if raw.startswith("@@"):
            found += _DEF.findall(raw)
        elif raw[:1] in "-+":
            found += _DEF.findall(raw)
            if raw[:1] == "-":
                found += _WORD.findall(raw[1:])
        for w in found:
            if w not in _COMMON and w not in out:
                out.append(w)
    return out[:max(1, int(limit))]


def hits(text, wanted) -> int:
    """How many of the words `wanted` the text holds."""
    body = str(text or "")
    return sum(1 for w in wanted if w in body)


def rank(entries, read, wanted=(), bad=()) -> list:
    """The modules of `entries` (dicts with `module` and `kind`: own, text, names, imports, guard, plan, sibling), best first, each once.
    A module in `bad` (known to fail on the base) is left out. Order: more words of the diff first, then names before imports before guard.
    `read(module)` gives the module's text ("" when unreadable). Pure."""
    seen, rows = set(), []
    skip = set(bad or ())
    for i, e in enumerate(entries or ()):
        m = e.get("module") if isinstance(e, dict) else None
        if not m or m in seen or m in skip:
            continue
        seen.add(m)
        try:
            n = hits(read(m), wanted)
        except Exception:  # noqa: BLE001
            n = 0
        kind = e.get("kind")
        rows.append((0 if kind == "own" else 1, -min(n, 20), KIND_RANK.get(kind, 6), i, m))
    rows.sort()
    return [r[-1] for r in rows]


def _helpers(text, read=None) -> list:
    """The `tests.*` modules a test file imports that are not test files themselves. `from tests.x import y` names `tests.x.y` when that is a module
    (`read` gives text for it) and `tests.x` otherwise."""
    out = []
    for m in _IMPORT.finditer(str(text or "")):
        if m.group(3):
            names = [m.group(3)]
        else:
            base = m.group(1)
            subs = [base + "." + p.strip().split(" as ")[0].strip() for p in m.group(2).split(",") if p.strip()]
            mods = [x for x in subs if read is not None and read(x)]
            names = mods or [base]
        for n in names:
            if n != "tests" and not n.rsplit(".", 1)[-1].startswith("test") and n not in out:
                out.append(n)
    return out


def _phrases(text) -> list:
    """The quoted strings of the assertion lines of a test file: its pinned outcome words."""
    out = []
    for line in str(text or "").split("\n"):
        if _ASSERT.search(line):
            for q in _QUOTED.findall(line):
                if q not in out and " " in q:
                    out.append(q)
    return out[:20]


def groups(failing, tests, read, max_groups=MAX_GROUPS, max_each=MAX_SIBLINGS) -> list:
    """The cause groups of a CI failure. `failing`: the test modules (`tests.a.test_b`) of the failing tests. `tests`: every test module. A group is
    `{"cause": "helper tests.x.y" or "words", "failing": [...], "modules": [...]}`: the other test modules that import the same helper module,
    or hold a quoted assertion phrase of a failing module. A module is never in two groups. Pure."""
    texts = {}

    def get(m):
        if m not in texts:
            try:
                texts[m] = str(read(m) or "")
            except Exception:  # noqa: BLE001
                texts[m] = ""
        return texts[m]

    fail = [m for m in dict.fromkeys(failing or ()) if isinstance(m, str) and m]
    others = [m for m in (tests or ()) if m not in fail]
    out, used = [], set()
    helpers = {}
    for f in fail:
        for h in _helpers(get(f), get):
            helpers.setdefault(h, []).append(f)
    for h, who in helpers.items():
        mods = [m for m in others if m not in used and h in _helpers(get(m), get)][:max_each]
        if mods:
            used.update(mods)
            out.append({"cause": "helper " + h, "failing": who[:5], "modules": mods})
    phrases = {}
    for f in fail:
        for p in _phrases(get(f)):
            phrases.setdefault(p, []).append(f)
    if phrases:
        mods, who = [], []
        for m in others:
            if m in used:
                continue
            body = get(m)
            got = [p for p in phrases if p in body]
            if got:
                mods.append(m)
                who += [f for p in got for f in phrases[p] if f not in who]
        if mods:
            out.append({"cause": "words", "failing": who[:5], "modules": mods[:max_each]})
    return out[:max(1, int(max_groups))]


def sibling_modules(grouped) -> list:
    """All modules of the groups, each once."""
    return list(dict.fromkeys(m for g in grouped or () for m in g.get("modules", ())))


def fix_lines(grouped) -> list:
    """The lines of a CI fix packet: every cause group named, and the rule of one push after all of them. [] when there is no group."""
    if not grouped:
        return []
    lines = ["CI named failing tests. Tests that share their helper or their asserted words are siblings, and CI would name them next. "
             "Find every cause group below and fix all of them before your single push; do not stop at the tests named."]
    for g in grouped:
        mods = g["modules"]
        more = f" (and {len(mods) - 6} more)" if len(mods) > 6 else ""
        lines.append(f"Cause group {g['cause']}: failing {', '.join(g['failing'])}; siblings to run and fix: {', '.join(mods[:6])}{more}.")
    return lines


def line(pinned, ran, batches, seconds=None) -> str:
    """G-0717y (E44-06, E44-08): `Nearby tests: pinned M, ran N, left out K, batches B`. M is the modules the run selected, N the modules of the
    batches that finished, K is M minus N (left out by the cap or by the time), B the batches that finished. The numbers add up: M = N + K.
    Q-1769: with `seconds` the line ends `in S s` (whole seconds the batches took), so a run cut by the time cap shows."""
    pinned, ran = max(0, int(pinned)), max(0, int(ran))
    out = LINE_RAN.format(m=pinned, n=min(ran, pinned), k=max(0, pinned - ran), b=max(0, int(batches)))
    return out + (LINE_SECONDS.format(s=max(0, int(round(float(seconds))))) if seconds is not None else "")


def batches(modules, size) -> list:
    """The modules cut into lists of at most `size`, order kept."""
    size = max(1, int(size))
    mods = list(modules or ())
    return [mods[i:i + size] for i in range(0, len(mods), size)]
