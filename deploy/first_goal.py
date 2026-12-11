"""The first small real goal of a project (G-0256 T-04): started by the owner, never by a schedule or a test.

    python3 -m deploy.first_goal ROOT --guide NAME            print what would run and the caps; start nothing
    python3 -m deploy.first_goal ROOT --guide NAME --start    run `umwayi goal start` with the fixed text below

It spends real credits, so it is the owner's command. The caps are fixed here and add up to at most 300 UU: the plan
20, the one task 120, the goal 280. After the plan is there, a person reads it and approves it with the line this
prints: approval stays with a person at a terminal. Standard library only.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

TOOL = str(Path(__file__).resolve().parent.parent)
TEXT = ("Add one line to docs/modal-deploy.md under Decisions log that says the first goal of this project ran away from "
        "the laptop, with today's date. Change no other file.")
PLAN_UU, TASK_UU, GOAL_UU = 20, 120, 280
TOTAL_UU = PLAN_UU + GOAL_UU
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def start_argv(root: str, guide: str) -> list:
    return [sys.executable, "-m", "umwayi", "--root", root, "goal", "start", TEXT, "--guide", guide,
            "--plan-budget-uu", str(PLAN_UU)]


def approve_line(goal: str = "G-NNNN") -> str:
    return (f"umwayi goal approve {goal} --builder NAME --tester NAME --model M --effort E "
            f"--task-budget-uu {TASK_UU} --goal-budget-uu {GOAL_UU}")


def main(argv=None, out=print, run=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    start = "--start" in argv
    rest = [a for a in argv if a != "--start"]
    if len(rest) != 3 or rest[1] != "--guide" or not _NAME.fullmatch(rest[2]) or not Path(rest[0]).is_dir():
        out("usage: python3 -m deploy.first_goal ROOT --guide NAME [--start]")
        return 64
    root, guide = str(Path(rest[0]).resolve()), rest[2]
    out(f"The first goal: at most {TOTAL_UU} UU in all (plan {PLAN_UU}, one task {TASK_UU}, goal {GOAL_UU}). Real credits.")
    out(f"Then read the plan and approve it yourself: {approve_line()}")
    if not start:
        out("Nothing was started. Add --start to run: umwayi goal start (the fixed text) --guide " + guide)
        return 0
    run = run or (lambda a: subprocess.run(a, cwd=TOOL, check=False, env={**__import__("os").environ, "PYTHONPATH": TOOL}).returncode)
    return run(start_argv(root, guide))


if __name__ == "__main__":
    sys.exit(main())
