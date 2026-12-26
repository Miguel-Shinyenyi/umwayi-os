"""Support for the supervisor tests (W9.7): a root that is a real git repo, a test port to git, a spawn that starts the
fake agent as a real child process, and the scripts of a clean task.

Standard library only. The port to git here starts the system `git`; the supervisor itself starts none (it goes through
`env.git`). The spawn double replaces the one `Popen` of `umwayi/goalrun.py`: it receives the argument list the
supervisor built (and the tests read it), writes the ledger entries that `agent run` would write, and starts
`tests/goal/fake_agent.py` in the working folder the argument list names.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tests.goal import goalsupport
from tests.goal.fakeroot import GIT_ENV, REPO, needs_git
from umwayi import agents, budget, logbook, units
from umwayi import goalgit as gg
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi.errors import UmwayiError

FAKE_AGENT = REPO / "tests" / "goal" / "fake_agent.py"
U = units.MICROS_PER_UU
# G-0688b: a helper-written status part must carry a story of 100 words or more with one analogy (else the build is refused), so the
# shared fake part carries one
STORY = ("Before this change a stopped task said nothing about why it stopped, so the owner had to read the whole log to find out. "
         "Now each stopped task carries one plain reason that names the cause in a few words. It is like a smoke alarm that says which room has the smoke. "
         "The owner reads the line, knows where to look, and does not search every room. The change touches one small piece, adds no new setting, "
         "and leaves every other rule as it was, so a reader of the diff has little to check beyond that single line of reasoning.")
STATUS_PART = "date: 2026-11-13\npr: none\nwhat: Did the piece.\ntests: none\n\n" + STORY + "\n"
RULES = """rules:
  - id: goal-yes
    title: goals may start helpers
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_start
  - id: agent-yes
    title: agents may start
    text: Allowed.
    verdict: yes
    matchers:
      type: agent_run
"""
AGENTS = """agents:
  - name: claude-build
    platform: claude-code
    command: claude
    workdir: {work}
  - name: kiro-test
    platform: kiro
    command: kiro-cli
    workdir: {work}
    trust_tools: [read_file]
  - name: claude-guide
    platform: claude-code
    command: claude
    workdir: {work}
"""


def git(cwd, *args, check=True):
    env = dict(os.environ)
    env.update(GIT_ENV)
    p = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(cwd), *args], capture_output=True, text=True,
                       env=env, timeout=60)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip()


class GitPort:
    """What the tests need to set a scene up (a path, a stray worktree). The supervisor itself uses `umwayi/goalgit.py`."""

    def worktree_path(self, root, goal, task):
        return gg.worktree_path(gg.real_root(root), goal, None if task == "plan" else task)

    def worktree_add(self, root, branch, path, base):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        git(root, "worktree", "add", "-b", branch, path, base)


def builder_steps(goal="G-0001", task="T-01", n=1, files=None, status=STATUS_PART, extra=()):
    """What a good fake builder does: write the packet's files and its status part, commit, exit 0."""
    files = files if files is not None else {f"umwayi/piece{n}.py": "x = 1\n"}
    steps = [{"write": p, "text": t} for p, t in files.items()]
    if status is not None:
        steps.append({"write": f"docs-parts/status-log/{goal}-{task}.md", "text": status})
    steps += list(extra)
    return steps + [{"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "work"]}, {"exit": 0}]


def tester_steps(verdicts=("pass",), nonce=None):
    checks = [{"n": i, "verdict": v, "evidence": f"Looked at check {i} closely."} for i, v in enumerate(verdicts, 1)]
    return [{"result": "UMWAYI-RESULT", "body": {"checks": checks}}]


def check_steps(verdict="accept"):
    return [{"result": "UMWAYI-CHECK", "body": {"verdict": verdict, "reason": "Looks right to me."}}]


class ChildDouble:
    """The spawn of a test: one script per start, in order. Records each argument list. Writes the ledger entries of
    the run (a reservation and a settle of `spend` UU) before the process starts, as `agent run` would."""

    def __init__(self, case, scripts):
        self.case = case
        self.scripts = list(scripts)
        self.final_scripts = []  # the answers of a final look, in order; empty: the guide's first answer again
        self.last = {}  # agent -> its last script
        self.calls = []  # (argv, cwd)
        self.procs = []
        self.use_run_id = False  # G-0577: name the run in the ledger by the `--run-id` of the argument list, as `agent run` does

    def spawn(self, argv, cwd, environ):
        self.calls.append((list(argv), str(cwd)))
        agent = argv[5]
        final = environ.get("UMWAYI_FINAL_LOOK") == "1"
        if final and self.final_scripts:
            spec = self.final_scripts.pop(0)
        elif final:
            # 2026-12-13: the guide's final look at the tester's evidence, after an accept beside the tester. A test
            # that scripts no answer for it gets the guide's first answer again, so its three scripts mean what they did.
            spec = self.last.get(agent, {"steps": []})
        else:
            spec = self.scripts.pop(0) if self.scripts else {"steps": []}
        if isinstance(spec, list):
            spec = {"steps": spec}
        if not final:
            self.last[agent] = spec
        run = argv[argv.index("--run-id") + 1] if self.use_run_id and "--run-id" in argv else secrets.token_hex(8)
        if spec.get("ledger", True):
            platform = agents.find(agents.load(self.case.root), agent).platform
            when = self.case.env.when()
            reserved = int(argv[argv.index("--cap-uu") + 1])
            logbook.append(self.case.root, budget.entry(when, budget.reserve_text(run, agent, platform, reserved * U),
                                                        "test double", "nothing"))
            if spec.get("spend", 1) is not None:  # a run that was reserved and never settled counts its whole cap
                spend = spec.get("spend", 1) * U
                reading = units.Reading("measured", spend, "test")
                logbook.append(self.case.root, budget.entry(
                    when, budget.settle_text(run, agent, platform, reserved * U, reading, None), "test double", "nothing"))
        steps = list(spec["steps"])
        if spec.get("exit") is not None and not any("exit" in s for s in steps):
            steps.append({"exit": spec["exit"]})
        workdir = argv[argv.index("--workdir") + 1] if "--workdir" in argv else str(cwd)
        env = dict(os.environ, FAKE_GOAL_SCRIPT=json.dumps(steps), PYTHONPATH=str(REPO), FAKE_UMWAYI_ROOT=str(self.case.root))
        proc = subprocess.Popen([sys.executable, str(FAKE_AGENT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, cwd=workdir, env=env, start_new_session=True)
        self.procs.append(proc)
        return proc

    def started(self):
        return len(self.calls)


class RunCase(goalsupport.GoalCase):
    """A goal root that is a git repo with a local `main`, rules that allow `goal_start`, three agents and the supervisor's
    environment with a fake clock. `self.run_task(...)` runs one task through the supervisor."""

    def setUp(self):
        super().setUp()
        needs_git()
        self.work = self.root.parent / "work"
        self.work.mkdir()
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        (self.root / "agents.yaml").write_text(AGENTS.replace("{work}", str(self.work)), encoding="utf-8")
        (self.root / "README.md").write_text("root\n", encoding="utf-8")
        for rel in ("docs/status-log.md", "docs/KNOWN-LIMITS.md"):
            (self.root / rel).parent.mkdir(exist_ok=True)
            (self.root / rel).write_text("shared\n", encoding="utf-8")
        (self.root / ".gitignore").write_text(".umwayi/\nLOGBOOK.md\nLOGBOOK.record\nqueue.md\nmemory/\n", encoding="utf-8")
        # the code folder the made up plans add their files to, and one file that is already there (PLAN_CONTEXT): a
        # plan is refused when a new file is in no existing folder, names nothing to read, or nothing existing uses it
        (self.root / "umwayi").mkdir(exist_ok=True)
        (self.root / "umwayi" / "notes.md").write_text("notes\n", encoding="utf-8")  # no __init__.py: it would hide the real package from a helper
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", ".gitignore", "README.md", "rules.yaml", "agents.yaml", "docs", "umwayi")
        git(self.root, "commit", "-q", "-m", "first")
        self.port = GitPort()
        self.out = []
        self.addCleanup(self.reap)
        self.children = None
        self.env = None
        self.ticks = 0
        self.hooks = []

    def reap(self):
        for p in (self.children.procs if self.children else []):
            if p.poll() is None:
                p.kill()
                p.wait()
        worktrees = Path(str(self.root) + "-worktrees")
        if worktrees.exists():
            shutil.rmtree(worktrees, ignore_errors=True)

    def sleep(self, seconds):
        """The watch's sleep: fake time moves by `seconds`, real time by a few milliseconds. A test can run a function at
        the Nth call with `self.at_tick(N, fn)`."""
        self.ticks += 1
        for n, fn in list(self.hooks):
            if self.ticks == n:
                fn()
        self.clock.advance(seconds)
        time.sleep(0.003)

    def at_tick(self, n, fn):
        self.hooks.append((n, fn))

    def make_env(self, scripts=(), gate=None, **kw):
        self.children = ChildDouble(self, scripts)
        args = dict(root=self.root, clock=self.clock, mono=self.clock, sleep=self.sleep,
                    spawn=self.children.spawn, gate=gate or (lambda root, name, workdir=None: agents.Result(0, [])),
                    out=self.out.append, busy_wait=1.0)
        args.update(kw)
        self.env = gr.Env(**args)
        return self.env

    def run_task(self, goal, task, scripts=(), **kw):
        self.make_env(scripts, **kw)
        return gr.run_task(self.env, goal, task)

    def task_state(self, goal="G-0001", task="T-01"):
        return gs.read_task(self.root, goal, task)["state"], gs.read_task(self.root, goal, task)["reason"]

    def good_scripts(self):
        return [{"steps": builder_steps(), "spend": 10}, {"steps": tester_steps(), "spend": 4},
                {"steps": check_steps(), "spend": 3}]

    def logbook_kinds(self):
        return [e.added for e in logbook.read_checked_chain(self.root)[0] if e.source == gs.SOURCE]
