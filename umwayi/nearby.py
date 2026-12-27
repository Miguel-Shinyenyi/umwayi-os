"""G-0714a (owner order 2026-12-27): a build and a fix try are test aware.

In PR 578 four builders changed log lines and six tests that pinned the old text failed in CI, because each builder ran only the modules it thought
it touched. After the builder step, umwayi runs the tests nearest the change itself, as ONE `python -m unittest` process with a time cap:

- the tests that still contain the old text of what the diff removed (`umwayi.pinning.text_pins`), then
- the tests that import or name a changed file (`umwayi.pinning.pinning_tests`), then
- the modules the CI plan selects for the changed files (the repo's own `tools/ci_plan.py`, the plan CI uses, read by `goalpush.nearby_plan`),

at most CAP modules (G-0716v: ranked by relevance, run in batches of BATCH, one process at a time), never the whole suite: when the plan says FULL SUITE only the first two lists run. A failing test counts only when it passes on
the base (the base is run once per task and cached): a test that fails on main too is not the builder's fault.

This module is pure: it holds the selection, the words and the counting. It starts no process and reads no network; goalrun runs the tests."""

from __future__ import annotations

import json
import os
import re

CAP = 40  # G-0716v: test modules of one nearby run, ranked by relevance (`umwayi.siblings.rank`), never the full suite
BATCH = 12  # modules of one process; batches run one after the other inside the one time cap
DEFAULT_SECONDS = 900  # the time cap of one nearby run (UMWAYI_NEARBY_SECONDS changes it; 30 to 3600)
CAUSE = "nearby_tests"
RUN_KIND = "nearby_run"  # one event per run: {"failed": 0 or 1}
_MODULE = re.compile(r"tests(?:\.[A-Za-z_][A-Za-z0-9_]*){1,6}")


def enabled(environ=None) -> bool:
    """On unless UMWAYI_NEARBY_TESTS is 0, false, off or no."""
    env = os.environ if environ is None else environ
    return str(env.get("UMWAYI_NEARBY_TESTS", "1")).strip().lower() not in ("0", "false", "off", "no")


def seconds(environ=None) -> float:
    """The time cap of one nearby run: UMWAYI_NEARBY_SECONDS between 30 and 3600, else DEFAULT_SECONDS."""
    env = os.environ if environ is None else environ
    try:
        v = float(env.get("UMWAYI_NEARBY_SECONDS", DEFAULT_SECONDS))
    except (TypeError, ValueError):
        return float(DEFAULT_SECONDS)
    return v if 30 <= v <= 3600 else float(DEFAULT_SECONDS)


def cap(environ=None) -> int:
    """G-0716v: the most modules of one nearby run: UMWAYI_NEARBY_MODULES between 12 and 200, else CAP."""
    env = os.environ if environ is None else environ
    try:
        v = int(env.get("UMWAYI_NEARBY_MODULES", CAP))
    except (TypeError, ValueError):
        return CAP
    return v if 12 <= v <= 200 else CAP


def module_of(rel) -> str:
    """`tests/x/test_y.py` -> `tests.x.test_y`, or "" for anything that is not a test file path."""
    if not isinstance(rel, str) or not rel.startswith("tests/") or not rel.endswith(".py") or ".." in rel.split("/"):
        return ""
    name = rel[:-3].replace("/", ".")
    return name if _MODULE.fullmatch(name) and name.rsplit(".", 1)[-1].startswith("test") else ""


def parse_plan(text):
    """The plan (a dict) from the text of a `--github-output` file of `tools/ci_plan.py` (the line `plan=JSON`), or None."""
    try:
        for line in str(text or "").split("\n"):
            if line.startswith("plan="):
                plan = json.loads(line[5:])
                if isinstance(plan, dict) and isinstance(plan.get("python"), dict):
                    return plan
    except ValueError:
        return None
    return None


def full_suite(plan) -> bool:
    """True when the plan runs everything: no plan at all, a plan marked full, or one that runs Python with no file list. Fail closed."""
    if not isinstance(plan, dict) or not isinstance(plan.get("python"), dict):
        return True
    py = plan["python"]
    return bool(plan.get("full")) or (bool(py.get("run")) and py.get("files") is None)


def select(plan, text_tests=(), pin_tests=(), cap=CAP, exists=None) -> tuple:
    """`(modules, full)`: the modules of one nearby run, text pin tests first, then the tests that pin the task files, then the plan's own
    files (only when the plan is not FULL SUITE), each once, at most `cap`. `exists(module)` drops a module that is not a file. Pure."""
    full = full_suite(plan)
    named = [module_of(t) for t in list(text_tests) + list(pin_tests)]
    if not full:
        named += [module_of(f) for f in (plan["python"].get("files") or ())]
    out = []
    for m in named:
        if m and m not in out and (exists is None or exists(m)):
            out.append(m)
    return out[:max(1, int(cap))], full


def only_branch(failed, on_base) -> list:
    """The ids of `failed` (the failing tests of the branch) that do not fail on the base. The base list None means the base run could not be made:
    every failing test then counts (a fix try reads the names; the fix cap bounds it). Pure."""
    if on_base is None:
        return list(failed)
    gone = set(on_base)
    return [n for n in failed if n not in gone]


LINE_NEARBY_RUN = "Goal {goal} task {task}: nearby tests: {n} module(s) start in batches of at most {size}, one process after the other{why}."  # G-0717y (E44-06): PR 583 runs batches, not one process
LINE_NEARBY_FAILED = ("Goal {goal} task {task}: nearby tests failed: {names}. They pass on the base and fail on this branch, so this try fails "
                      "(nearby_tests) and the next try reads the names.")
LINE_NEARBY_BASE = "Goal {goal} task {task}: nearby tests: {n} failing test(s) also fail on the base and are not counted."
LINE_NEARBY_FREE = "Goal {goal} task {task}: the nearby test run ended on {word}, which says nothing about the change, so it is skipped and no try is lost."


def tail(runs, failed) -> str:
    """The slice end sentence: `Nearby tests: N runs, M failed tries from them.` Empty when N is 0."""
    return f"Nearby tests: {runs} runs, {failed} failed tries from them." if runs else ""
