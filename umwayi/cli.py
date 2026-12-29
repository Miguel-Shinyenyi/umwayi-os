"""Command line entry point: `umwayi`.

Exit codes:
  umwayi check:  0 Yes, 2 No, 3 Ask me first
  umwayi rules due: 0 or 3, 64 for usage, 2 for a crash, never 1 (layer 13)
  usage errors:  64 (never 0, 2 or 3)
  other errors:  1
  umwayi agent:  0, 2, 3 or 64 only, never 1 (layer 10)
  umwayi budget: 0, 2, 3 or 64 only, never 1 (budget governor)
  umwayi stories: 0, or 64 for a story file that is not well formed (U1, read only)
  umwayi pr queue: 0, or 64 for a pr-queue.md that is not well formed; `next --check` also 3 when the queue is low (G7, read only)
  umwayi view:   0, 1 (the tamper check failed), 2 or 64 only, never 3 (layer 12)
  umwayi decision reopen: 0 done, 1 refused (nothing changed), 2 a crash, 64 usage (layer 13)
  umwayi petition: 0 added or already open, 1 refused (nothing written), 2 a crash, 64 usage (layer 13)
  umwayi autonomy: record 0, 1 (refused), 2 or 64; status 0, 2 or 64; validate 0 (valid), 2 or 64 (layer 13)
  umwayi concerns check: 0 well formed, 2 any failure or error, 64 for usage; never 1 or 3 (W19)
  umwayi routing check: 0 well formed, 2 any failure or error, 64 for usage; never 1 or 3 (W19 part 3b)
  umwayi stalls check EVENTS.json: 0 nothing found, 3 a finding (Ask me first), 2 unreadable or malformed, 64 usage; never 1 (W19 part 5)
  umwayi goal docs: build and check 0 or 2, 64 for usage; never 1 or 3 (W9.9)
  umwayi guidance list|verify: 0, 2, 3 or 64, never 1 (W19.1)
  umwayi goal guard [TASKFILE]: 0 Yes, 3 Ask me first, 64 a bad guidance.yaml, 2 a crash; never 1 (W19.1)
  umwayi goal publish G T --repo OWNER/NAME: 0 pushed (no pull request), 2 No or a refused or failed push, 3 Ask me
    first or the kill switch, 64 usage; never 1
  umwayi goal loop G [--wait-seconds N]: 0 the goal was stopped or is done, 2 a task failed or was stopped or an error, 3 Ask me
    first (the kill switch, the guard, a rule or a budget), 64 usage; never 1 (G-0052 T-03)
  umwayi goal loop all [--wait-seconds N]: the same over every approved goal that is not stopped; 0 every task is merged, 2 only
    goals with a failed or stopped task remain or an error, 3 and 64 as above (G-0076)
  umwayi goal next --guide NAME --plan-budget-uu N: as goal start, from the oldest open task row of queue.md; 2 when none is open
  umwayi goal sync --repo OWNER/NAME: 0 done or nothing to do, 2 refused, 3 Ask me first, 64 usage; never 1, never merges
  umwayi goal fix G T --read: 0 printed, 2 a task in another state or an unreadable record, 64 usage; writes nothing
  umwayi goal fix G T --run: 0 one fix try ran (passed or failed), 2 a task that is not failed (no try starts), 3 the
    third failed try (fix_cap) or Ask me first, 64 usage (both --read and --run too); never 1
  umwayi serve token: create and rotate 0 or 1 (refused) or 2 or 64; revoke 0, 1, 2 or 64; status 0, 2 or 64; never 3 (W6)
"""

from __future__ import annotations

import argparse
import errno
import json
import re
import os
import sys
import traceback
from datetime import date
from pathlib import Path

from umwayi import (__version__, agents, archive, autonomy, budget, channel, concerns, decisions, elections, feedback, goaldocs, guidance, jobs, kill, logbook,
                    loginwizard, petition, prqueue, publish, report, routing, rules, rulesvalidate, schedule, servegate, servetoken, stalls, stories, taskqueue, units, view, workflow)
from umwayi.config import load_config
from umwayi.errors import ConfigError, UmwayiError, UsageError
from umwayi.helpers import social, steward
from umwayi.memory import load_bundle

EXIT_USAGE = 64  # usage and config errors
EXIT_ERROR = 1  # a refusal: something was checked and nothing was changed
EXIT_CRASH = 2  # an unexpected error: same code as No, so a hook treats it as blocking, never as Yes


def _today() -> str:
    """The system clock. Dates are never inferred from the queue itself."""
    return date.today().isoformat()


def _date_arg(value: str) -> str:
    if not taskqueue.is_valid_date(value):
        raise argparse.ArgumentTypeError("must be a real date in the form YYYY-MM-DD")
    return value


def _waiting_days_arg(value: str) -> int:
    if not re.fullmatch(r"\d{1,3}", value) or not 1 <= int(value) <= steward.MAX_WAITING_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number from 1 to {steward.MAX_WAITING_DAYS}")
    return int(value)


def _within_arg(value: str) -> int:
    if not re.fullmatch(r"\d{1,4}", value) or not 0 <= int(value) <= elections.MAX_WITHIN:
        raise argparse.ArgumentTypeError(f"must be a whole number from 0 to {elections.MAX_WITHIN}")
    return int(value)


def _days_arg(value: str) -> int:
    if not re.fullmatch(r"\d{1,3}", value) or not 1 <= int(value) <= servetoken.MAX_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number from 1 to {servetoken.MAX_DAYS}")
    return int(value)


def _port_arg(value: str) -> int:
    ok = re.fullmatch(r"\d{1,5}", value) and (int(value) == 0 or servegate.MIN_PORT <= int(value) <= servegate.MAX_PORT)
    if not ok:
        raise argparse.ArgumentTypeError(f"must be 0 (a free one) or a whole number from {servegate.MIN_PORT} to "
                                         f"{servegate.MAX_PORT}")
    return int(value)


def _lines_arg(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+)-(\d+)", value)
    if not m:
        raise argparse.ArgumentTypeError("must look like 10-20 (first and last line, counting from 1)")
    return int(m.group(1)), int(m.group(2))


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse would exit 2, which means "No"
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def _whole(text: str) -> int:
    """A whole number argument (a usage error, 64, otherwise)."""
    if not re.fullmatch(r"[0-9]{1,9}", text or ""):
        raise argparse.ArgumentTypeError("must be a whole number")
    return int(text)


def _goal_commands(glsub) -> None:
    """W9.8: the goal commands, each in umwayi/goal.py; the owner commands (approve, answer, merged) need a terminal."""
    gs_ = glsub.add_parser("start", help="split a goal into packets: the guide runs once and the plan waits for your "
                                         "approval; 0, 2, 3 or 64")
    gs_.add_argument("text", help="the goal, 10 to 1000 printable characters (it reaches only the guide's prompts)")
    gs_.add_argument("--guide", required=True, help="the guide: an agent name from agents.yaml")
    gs_.add_argument("--plan-budget-uu", type=_whole, required=True, help="the planning run's budget, 1 to limits.per_run")
    gs_.add_argument("--guide-model", help="the guide's model word (optional)")
    gs_.add_argument("--guide-effort", help="the guide's effort: low, medium, high, xhigh or max (optional)")
    gnx = glsub.add_parser("next", help="like start, but the goal is the oldest open task row of queue.md (the lowest Q id); "
                                        "the plan waits for your approval; 2 when no task row is open; 0, 2, 3 or 64")
    gnx.add_argument("--guide", required=True, help="the guide: an agent name from agents.yaml")
    gnx.add_argument("--plan-budget-uu", type=_whole, required=True, help="the planning run's budget, 1 to limits.per_run")
    gnx.add_argument("--guide-model", help="the guide's model word (optional)")
    gnx.add_argument("--guide-effort", help="the guide's effort: low, medium, high, xhigh or max (optional)")
    gsh = glsub.add_parser("show", help="print the packets of a goal; with --builder, --tester, --model and --effort also "
                                        "the proposed budget of each task and its proposal id (changes nothing)")
    gsh.add_argument("goal", help="the goal id, for example G-0007")
    gsh.add_argument("--builder", help="the builder you plan to approve (for the proposal)")
    gsh.add_argument("--tester", help="the tester you plan to approve (for the proposal)")
    gsh.add_argument("--model", help="the builder's model word (for the proposal)")
    gsh.add_argument("--effort", help="the builder's effort (for the proposal)")
    gsh.add_argument("--tester-model", help="the tester's model word (optional, for the proposal)")
    gsh.add_argument("--tester-effort", help="the tester's effort (optional, for the proposal)")
    for name, text in (("run", "run the next task whose turn has come, in the foreground, then the report; 0, 2, 3 or 64"),
                       ("stop", "stop this goal now (open to everyone: it only makes things safer)"),
                       ("report", "write .umwayi/goals/G/report.md (a draft) and print it")):
        sp = glsub.add_parser(name, help=text)
        sp.add_argument("goal", help="the goal id, for example G-0007")
    # G-0052 T-03: hidden from `--help` and from the command map (ui/src/data/cli-map.json) until ui/dist is rebuilt with it
    glo = glsub.add_parser("loop", help=argparse.SUPPRESS)
    glo.add_argument("goal", help="the goal id, for example G-0007, or all for every approved goal that is not stopped")
    glo.add_argument("--wait-seconds", type=_whole, default=60,
                     help="how long one wait lasts, 1 to 3600 (default 60); the loop waits only at owner gates")
    gst = glsub.add_parser("status", help="what waits for you, the last real event and its age (changes nothing)")
    gst.add_argument("goal", nargs="?", help="one goal id (default: every goal)")
    glsub.add_parser("map", help="the goal map of the newest goal as JSON, the same document GET /v1/goal-map of "
                                 "umwayi serve sends; no path or file text (changes nothing)")
    ga = glsub.add_parser("approve", help="your approval of a plan: roles, model, effort and budgets (needs a "
                                          "terminal); starts nothing")
    ga.add_argument("goal", help="the goal id")
    ga.add_argument("--builder", required=True, help="the builder: an agent name")
    ga.add_argument("--tester", required=True, help="the tester: an agent name that is not the builder")
    ga.add_argument("--model", help="the builder's model word (needed for Claude Code and Kiro; an OpenCode builder runs "
                                    "the model of agents.yaml)")
    ga.add_argument("--effort", help="the builder's effort: low, medium, high, xhigh or max (needed for Claude Code "
                                     "and Kiro; an OpenCode builder takes none)")
    ga.add_argument("--task-budget-uu", type=_whole,
                    help="the budget of every task, in UU (needed unless --accept-proposed)")
    ga.add_argument("--goal-budget-uu", type=_whole,
                    help="the goal's budget, at least the task budgets and the planning budget (needed unless "
                         "--accept-proposed)")
    ga.add_argument("--accept-proposed", metavar="ID",
                    help="take the proposed budgets that goal show printed with this id, for every number you do not "
                         "give; refused if the proposal changed or a task has no history")
    ga.add_argument("--budget", action="append", default=[], help="T-02=N: another budget for one task")
    ga.add_argument("--keep", action="append", help="keep this task (repeat); the others are dropped")
    ga.add_argument("--tester-model", help="the tester's model word (optional)")
    ga.add_argument("--tester-effort", help="the tester's effort (optional)")
    ga.add_argument("--plan-hours", type=_whole, help="1 to 168, kept in the goal file")
    ga.add_argument("--wait-hours", type=_whole, help="1 to 168: the deadline of a task that needs you (default 24)")
    gap = glsub.add_parser("accept-plan", help="take the kept over-budget plan of a goal at its cost so it waits for your "
                                              "approval (needs a terminal); starts nothing")
    gap.add_argument("goal", help="the goal id, for example G-0007")
    gn = glsub.add_parser("answer", help="your answer to a task that needs you (needs a terminal); starts nothing")
    gn.add_argument("goal", help="the goal id")
    gn.add_argument("task", help="the task id, for example T-02")
    gn.add_argument("answer", choices=["yes", "no"], help="yes queues it again, no stops it")
    gm = glsub.add_parser("merged", help="you say a task is merged (needs a terminal), for a squash merge the check "
                                         "cannot see")
    gm.add_argument("goal", help="the goal id")
    gm.add_argument("task", help="the task id")
    gm.add_argument("--commit", help="the merge commit on your local main (default: the task's tip)")
    gm.add_argument("--by", help="who gave the merge authority in the chat: owner or panel (goes with --words)")
    gm.add_argument("--words", help="the owner's words of that chat yes, one printable line of up to 200 characters")
    gp_ = glsub.add_parser("publish", help="push the branch of a task in review to origin, after the rules say Yes for "
                                           "goal_publish on this repo; opens no pull request; 0, 2, 3 or 64")
    gp_.add_argument("goal", help="the goal id, for example G-0007")
    gp_.add_argument("task", help="the task id, for example T-02")
    gp_.add_argument("--repo", required=True, help="the repo, OWNER/NAME; origin must be this repo")
    gy_ = glsub.add_parser("sync", help="record the task pull requests merged on GitHub, then publish the oldest task in "
                                        "review when no pull request is open (needs a terminal); never merges; 0, 2, 3 or 64")
    gy_.add_argument("--repo", required=True, help="the repo, OWNER/NAME; origin must be this repo")
    gf_ = glsub.add_parser("fix", help="--read prints the try 1 fix packet of a failed or needs-owner task (G-0017, "
                                       "writes nothing; 0, 2 or 64); --run runs one fix try of a failed task "
                                       "(G-0047; 0, 2, 3 or 64)")
    gf_.add_argument("goal", help="the goal id, for example G-0007")
    gf_.add_argument("task", help="the task id, for example T-02")
    gfx = gf_.add_mutually_exclusive_group(required=True)
    gfx.add_argument("--read", action="store_true", help="read only: print the fix packet")
    gfx.add_argument("--run", action="store_true",
                     help="run one fix try of a failed task: builder, tester and the guide's check on the task branch; "
                          "at most 3 failed tries, then the task needs you (fix_cap)")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="umwayi", description="umwayi-os: an AI operating system for one person and their AI helpers.")
    p.add_argument("--version", action="version", version=f"umwayi {__version__}")
    p.add_argument("--root", default=".", help="folder that holds umwayi.json and rules.yaml (default: current folder)")
    sub = p.add_subparsers(dest="command", parser_class=_Parser)

    mem = sub.add_parser("memory", help="memory commands")
    msub = mem.add_subparsers(dest="memory_command", parser_class=_Parser)
    b = msub.add_parser("bundle", help="print the context bundle for an AI helper")
    b.add_argument("--format", choices=["text", "json"], default="text")

    q = sub.add_parser("queue", help="queue commands (queue.md)")
    qsub = q.add_subparsers(dest="queue_command", parser_class=_Parser)
    ql = qsub.add_parser("list", help="list rows of the queue")
    ql.add_argument("--status", choices=taskqueue.STATUSES, help="only rows with this status")
    ql.add_argument("--kind", choices=taskqueue.KINDS, help="only rows of this kind")
    qa = qsub.add_parser("add", help="add an open task or decision")
    qa.add_argument("--kind", required=True, choices=taskqueue.KINDS)
    qa.add_argument("title", help="short title, one line, no | character")
    qa.add_argument("--recommendation", default="", help="recommendation for the owner (optional)")
    qa.add_argument("--if-not-open", action="store_true",
                    help="add nothing if an open item of the same kind with the same title is already there")
    qn = qsub.add_parser("answer", help="mark an open row as answered")
    qn.add_argument("id", help="row id, for example Q-0001")
    qn.add_argument("--answer", required=True, help="the answer text (one line, no | character, up to 500 characters)")
    qn.add_argument("--revisit-if", dest="revisit_if",
                    help="what would change your mind (one line, no | character, up to 200 characters) or none; "
                         "required for a decision, refused for a task; kept in the logbook entry, not in queue.md")
    qc = qsub.add_parser("close", help="close a row")
    qc.add_argument("id", help="row id, for example Q-0001")
    qm = qsub.add_parser("migrate", help="convert an old six column queue.md to the current layout (once)")
    qf = qsub.add_parser("first", help="put an open task row first, so it is planned before the older rows")
    qf.add_argument("id", help="row id, for example Q-0001")
    qf.add_argument("--undo", action="store_true", help="take the row out of the rows put first")
    for sp in (qa, qn, qc, qm, qf):
        sp.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    pr = sub.add_parser("pr", help="pull request commands (G7): the queue of built branches, read only")
    prsub = pr.add_subparsers(dest="pr_command", parser_class=_Parser)
    pq = prsub.add_parser("queue", help="the PR queue in pr-queue.md: list it, or say what to do next (never pushes or merges)")
    pqsub = pq.add_subparsers(dest="pr_queue_command", parser_class=_Parser)
    pqsub.add_parser("list", help="list the rows of pr-queue.md")
    pqn = pqsub.add_parser("next", help="say what to push now, or to wait for the open pull request, and when the queue is low")
    pqn.add_argument("--check", action="store_true",
                     help="also exit 3 (Ask me first) when fewer than keep_ready branches are ready and a free task is pending, "
                          "so a hook can tell that the session has not finished; still read only")

    st = sub.add_parser("stories", help="U1: the story files of docs/stories, read only")
    stsub = st.add_subparsers(dest="stories_command", parser_class=_Parser)
    stsub.add_parser("list", help="list the stories and whether each is built, partly built or planned")
    stsub.add_parser("export", help="print all the stories as one JSON document for a page in the GUI; writes nothing")

    dc = sub.add_parser("decision", help="decision commands (layer 13): reopen a closed decision as a new question")
    dcsub = dc.add_subparsers(dest="decision_command", parser_class=_Parser)
    dcr = dcsub.add_parser("reopen", help="reopen an answered or closed decision: one new logbook entry that links "
                                          "the old entry by its hash, and one new open decision in the queue; the "
                                          "old entry and the old row are not changed")
    dcr.add_argument("target", help="the queue id (Q-0007) or the hash of its closing entry (64 lowercase hex "
                                    "characters, the Chain value)")
    dcr.add_argument("--reason", required=True, help="why it is reopened (one line, no | character, up to 300 "
                                                     "characters)")
    dcr.add_argument("--by", required=True, help="who reopens it (one line, no | or ; character, up to 40 "
                                                 "characters)")
    dcr.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    pt = sub.add_parser("petition", help="an AI helper objects to a No rule (layer 13): one open queue item for the "
                                         "owner; it never changes the rule or any answer")
    pt.add_argument("rule_id", help="the id of a rule in rules.yaml whose verdict is no")
    pt.add_argument("--helper", required=True, help="the AI helper's name: a lowercase letter, then up to 39 "
                                                    "lowercase letters, digits, _ or -")
    pt.add_argument("--reason", required=True, help="why, one line of plain text without | (up to 200 characters); "
                                                    "kept in queue.md only, marked as untrusted, never in the logbook")
    pt.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    an = sub.add_parser("amend", help="amendments (muse try 6, step 1): propose a rule or guard change with evidence, "
                                     "veto, apply or repeal it (the vote is panel work: python3 -m deploy.amendvote)")
    ansub = an.add_subparsers(dest="amend_command", parser_class=_Parser)
    ap = ansub.add_parser("propose", help="file a proposal: one rule id of rules.yaml or one guard name, the exact "
                                         "old text and the exact new text (refused below the evidence threshold)")
    ap.add_argument("--target", required=True, help="the rule id or the guard name to change")
    ap.add_argument("--kind", choices=["rule", "guard"], help="rule or guard (default: guessed from the name)")
    ap.add_argument("--old", help="the exact old text (default for a rule: its current text; required for a guard)")
    ap.add_argument("--new", required=True, help="the exact new text")
    ap.add_argument("--by", required=True, help="who proposes it: an agent name or owner")
    ap.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    ansub.add_parser("list", help="list every proposal with its target and status (changes nothing)")
    ash = ansub.add_parser("show", help="print the whole record of one proposal (changes nothing)")
    ash.add_argument("id", help="the amendment id, for example A-0001")
    avt = ansub.add_parser("veto", help="the owner's veto inside the waiting period (needs a terminal)")
    avt.add_argument("id", help="the amendment id, for example A-0001")
    avt.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    apl = ansub.add_parser("apply", help="the owner's apply after the waiting period (needs a terminal)")
    apl.add_argument("id", help="the amendment id, for example A-0001")
    apl.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    arp = ansub.add_parser("repeal", help="the owner puts the old text back (needs a terminal)")
    arp.add_argument("id", help="the amendment id, for example A-0001")
    arp.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    sn = sub.add_parser("scan", help="a periodic scan for deprecated code and harmful rules or guards (muse try 6, "
                                    "step 15): report, queue rows and amendment proposals; code only, no helper")
    snsub = sn.add_subparsers(dest="scan_command", parser_class=_Parser)
    snr = snsub.add_parser("run", help="scan the root and write one report .umwayi/scans/S-NNNN.json plus a logbook "
                                      "entry, queue rows and amendment proposals (code only)")
    snr.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    snh = snsub.add_parser("show", help="print the newest or the named report for a reader who is not an engineer "
                                      "(changes nothing)")
    snh.add_argument("id", nargs="?", help="the scan id, for example S-0001 (default: the newest)")
    snk = snsub.add_parser("keep", help="the owner marks a key as kept: never reported or queued again "
                                       "(needs a terminal)")
    snk.add_argument("key", help="the finding key, for example unused-module:umwayi/foo.py")
    snk.add_argument("--why", required=True, help="why it is kept on purpose (one line, no | character, up to 200 "
                                                 "characters)")
    snk.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    mp = sub.add_parser("map", help="the code map of the project (muse try 7, step 1): the file map that leads "
                                    "planning; code only, no helper")
    mpsub = mp.add_subparsers(dest="map_command", parser_class=_Parser)
    mpb = mpsub.add_parser("build", help="walk the tracked files and write .umwayi/code-map.json (code only)")
    mpb.add_argument("--test-map", help="a JSON file inside the project that maps source files to test files")
    mps = mpsub.add_parser("show", help="print the areas of .umwayi/code-map.json, one area, or one file with its purpose, defs and imports (changes nothing)")
    mps.add_argument("folder", nargs="?", help="one area, for example src, or one file (default: every area)")
    mpd = mpsub.add_parser("deps", help="print what one file imports and what imports it, from .umwayi/code-map.json (changes nothing)")
    mpd.add_argument("file", help="one tracked Python file, for example umwayi/goalloop.py")
    mpd.add_argument("--depth", type=int, default=1, help="how many levels out, 1 to 3 (default 1)")
    mpw = mpsub.add_parser("where", help="print the file and line of fixed log lines that hold the text, from .umwayi/code-map.json (changes nothing)")
    mpw.add_argument("text", help="text to find in the fixed start of a log line (any case)")

    tr = sub.add_parser("tree", help="the goal tree of the project (muse try 7, step 3): the tree of goals of the current module; code only, no helper")
    trsub = tr.add_subparsers(dest="tree_command", parser_class=_Parser)
    trsub.add_parser("show", help="print the tree of .umwayi/goal-tree.json, indented, one line per node (changes nothing)")
    trsub.add_parser("status", help="print the tree with states and claimed areas, then the leaf counts (changes nothing)")
    trsub.add_parser("vet", help="vet every draft or back leaf against the code map of the root, one line per leaf (changes nothing)")
    tkp = trsub.add_parser("keep", help="print the keep, add and frozen counts and the prompt lines of one leaf (changes nothing)")
    tkp.add_argument("node_id", help="the leaf id, for example 1.1")
    tkp.add_argument("--always", action="append", default=[], help="a test file that runs on every change (repeat)")
    trsub.add_parser("order", help="order the draft, vetted and back leaves by claims and depends lines: waves, pairs and blocked leaves (changes nothing)")
    tgr = trsub.add_parser("grow", help="run one grow pass from the main goal to a vetted tree (integration B; --dry-run asks nobody and writes nothing)")
    tgr.add_argument("--dry-run", action="store_true", help="ask nobody, write nothing, print what the pass would ask")
    tgr.add_argument("--guide", help="the guide: an agent name from agents.yaml")
    tgr.add_argument("--judges", help="the two judges: two agent names from agents.yaml, as A,B")
    tgr.add_argument("--max-asks", type=_whole, default=32, help="the bound on asks of one pass (default 32)")
    tdr = trsub.add_parser("draw", help="queue the vetted leaves of the current module, in forecast order, with the node tail (integration B)")
    tdr.add_argument("--max", type=_whole, default=5, help="at most this many rows at a time (default 5)")
    tdr.add_argument("--dry-run", action="store_true", help="write nothing, print what would queue")
    tsy = trsub.add_parser("sync", help="send the recorded goals and tasks back to the tree (integration B)")
    tsy.add_argument("--dry-run", action="store_true", help="write nothing, print what would change")

    pj = sub.add_parser("project", help="project commands (muse try 7, integration C): start a project, read its lessons")
    pjs = pj.add_subparsers(dest="project_command", parser_class=_Parser)
    pst = pjs.add_parser("start", help="start a project from the recorded agree (needs a terminal); 0, 1, 2 or 64")
    pst.add_argument("name", help="the repository name, letters, digits and dash")
    pst.add_argument("--owner", required=True, help="the owner of the new repository")
    pst.add_argument("--licence", default="MIT", help="an open source licence (default MIT)")
    pst.add_argument("--dry-run", action="store_true", help="print what would be created, call nothing, write nothing")
    pst.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    pls = pjs.add_parser("lessons", help="print the lesson rows of a project, file them with --file")
    pls.add_argument("path", help="the project root to read lessons from")
    pls.add_argument("--id", required=True, help="the project id, up to 40 letters, digits and dash")
    pls.add_argument("--file", action="store_true", help="also file the rows into the queue of this root")
    pbr = pjs.add_parser("brief", help="copy a project brief and its spec files into this root; 0, 1 or 64")
    pbr.add_argument("file", help="the brief file to copy in as project-brief.md")
    pbr.add_argument("--spec", help="a local spec folder of text files to copy in")
    pbr.add_argument("--dry-run", action="store_true", help="print what would be copied, write nothing")

    au = sub.add_parser("autonomy", help="graded autonomy (layer 13): the owner's record, the score per class and "
                                         "autonomy.yaml; off by default")
    ausub = au.add_subparsers(dest="autonomy_command", parser_class=_Parser)
    aus = ausub.add_parser("status", help="per class: the counts, the score, the thresholds and the first gate that "
                                          "holds it (changes nothing)")
    aus.add_argument("--class", dest="cls", help="only this class")
    aus.add_argument("--date", type=_date_arg, help="the day YYYY-MM-DD (default: today, from the system clock)")
    ausub.add_parser("validate", help="check autonomy.yaml and the opt-in rules, every problem with a line number "
                                      "(changes nothing)")
    aur = ausub.add_parser("record", help="record one outcome of the owner for a class: one chained logbook entry")
    aur.add_argument("--class", dest="cls", required=True, help="the class, as a rule's autonomy field names it")
    aur.add_argument("--outcome", required=True, help="approved, edited, rejected or reverted")
    aur.add_argument("--by", required=True, help="who records it (one line, no ; or | character, up to 40 "
                                                 "characters)")
    aur.add_argument("--ref", help="the queue id the outcome is about, for example Q-0007 (optional)")
    aur.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    ar = sub.add_parser("archive", help="archive commands")
    arsub = ar.add_subparsers(dest="archive_command", parser_class=_Parser)
    am = arsub.add_parser("move", help="move a block of text out of a file into the archive")
    am.add_argument("source", help="the file to cut the block from, relative to the root")
    am.add_argument("--reason", required=True, help="why the block is moved (one line, no | character)")
    am.add_argument("--lines", type=_lines_arg, help="first and last line to move, for example 10-20")
    am.add_argument("--start", help="a line that starts the block (the whole line must match, the line is included)")
    am.add_argument("--end", help="a line that ends the block (the whole line must match, the line is included)")
    am.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    arsub.add_parser("verify", help="recompute every SHA-256 fingerprint and compare with archive/INDEX.md")

    c = sub.add_parser(
        "check",
        help="check an action (JSON) against the rules: Yes (0), No (2), Ask me first (3)",
    )
    c.add_argument("action", nargs="?", help="action as JSON, or '-' to read it from standard input")
    c.add_argument("--rules", help="path to rules.yaml (default: <root>/rules.yaml)")
    c.add_argument("--json", action="store_true", help="print the answer as JSON")
    c.add_argument("--no-log", action="store_true", help="dry run: do not write the logbook entry")
    c.add_argument("--scope", help="W9.16: a scope file of a goal task; a file write outside it is No (an overlay: it never allows)")
    c.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD for the logbook entry (default: today)")
    c.add_argument("--kill-switch", action="store_true",
                   help="answer No while the kill switch is on or its state cannot be read (the layer 9 adapters use this)")

    ru = sub.add_parser("rules", help="rules commands")
    rusub = ru.add_subparsers(dest="rules_command", parser_class=_Parser)
    rud = rusub.add_parser("due", help="list the rules that have lapsed or are due for review (changes nothing); "
                                       "0, or 3 when a rule has lapsed")
    rud.add_argument("--within", type=_within_arg, default=elections.DEFAULT_WITHIN,
                     help=f"also list rules due within this many days (default {elections.DEFAULT_WITHIN}, 0 to "
                          f"{elections.MAX_WITHIN})")
    rud.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD; a date earlier than today changes nothing")
    ruv = rusub.add_parser("validate", help="check that rules.yaml loads and every rule is well formed, with the line and the "
                                            "rule id of the first problem (changes nothing); 0, or 64; never 1 or 3")
    ruv.add_argument("--rules", help="path to rules.yaml (default: <root>/rules.yaml)")

    rn = sub.add_parser("run", help="run one job from a jobs file (asks the rules first)")
    rn.add_argument("jobfile", help="the jobs file, for example jobs.yaml")
    rn.add_argument("--job", help="the job name (needed when the file has more than one job)")
    rn.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    rp = sub.add_parser("report", help="write a progress report draft from git history")
    rp.add_argument("--since", type=_date_arg, required=True, help="first day, YYYY-MM-DD")
    rp.add_argument("--date", type=_date_arg, help="today, YYYY-MM-DD (default: the system clock)")

    pd = sub.add_parser("publish-draft", help="copy a draft to outbox/ for the owner to post by hand")
    pd.add_argument("draft", help="a file directly inside drafts/")
    pd.add_argument("--approved-by", help="the owner's name, needed when the rules say Ask me first")
    pd.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    sw = sub.add_parser("steward", help="AI helper Steward: read the queue and write a proposal draft")
    sw.add_argument("--waiting-days", type=_waiting_days_arg, default=steward.DEFAULT_WAITING_DAYS,
                    help=f"open items older than this many days count as late (default {steward.DEFAULT_WAITING_DAYS})")
    sw.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    so = sub.add_parser("social", help="AI helper social: turn an article into post drafts")
    sosub = so.add_subparsers(dest="social_command", parser_class=_Parser)
    sd = sosub.add_parser("draft", help="write one post draft per channel in umwayi.json")
    sd.add_argument("article", help="a local article file with front matter (title, link, summary)")
    sd.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    wf = sub.add_parser("workflow", help="workflow commands (workflows/NAME.yaml)")
    wfsub = wf.add_subparsers(dest="workflow_command", parser_class=_Parser)
    wv = wfsub.add_parser("validate", help="check a workflow file, report every problem with a line number")
    wv.add_argument("name", help="the workflow name, for example content-loop")
    wr = wfsub.add_parser("run", help="run the steps of a workflow in order (asks the rules for every step)")
    wr.add_argument("name", help="the workflow name, for example content-loop")
    wr.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")

    kl = sub.add_parser("kill", help="the kill switch: stops every AI helper, job and workflow")
    klsub = kl.add_subparsers(dest="kill_command", parser_class=_Parser)
    kon = klsub.add_parser("on", help="turn the kill switch on (creates .umwayi/KILL)")
    kon.add_argument("--reason", help="why, one line of plain text (goes into the logbook)")
    kon.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    koff = klsub.add_parser("off", help="turn the kill switch off (removes .umwayi/KILL)")
    koff.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    klsub.add_parser("status", help="show the kill switch: off (exit 0), on or unknown (exit 3)")

    ag = sub.add_parser("agent", help="the front door for AI agents (agents.yaml); exit 0, 2, 3 or 64, never 1")
    agsub = ag.add_subparsers(dest="agent_command", parser_class=_Parser)
    agv = agsub.add_parser("validate", help="check agents.yaml, report every problem with a line number")
    agl = agsub.add_parser("list", help="list the agents in agents.yaml (starts nothing)")
    agc = agsub.add_parser("check", help="can this agent be gated? runs every gate check, starts no agent")
    agc.add_argument("name", help="the agent name from agents.yaml")
    agc.add_argument("--workdir", help="check for this worktree, which umwayi made for a goal task, in place of the "
                                       "workdir of agents.yaml; any other path is refused (64)")
    agr = agsub.add_parser("run", help="start an agent once with a prompt (Claude Code or Kiro); 0, 2, 3 or 64")
    agr.add_argument("name", help="the agent name from agents.yaml")
    agr.add_argument("source", nargs="?", help="- to read the prompt from stdin")
    agr.add_argument("--prompt", help="the prompt text (at most 100 KB; never written to the logbook)")
    agr.add_argument("--prompt-file", help="a file that holds the prompt (at most 100 KB)")
    agr.add_argument("--cap-uu", help="spend at most N UU on this run (1 to limits.per_run); lowers the reservation "
                                      "and the per-run watch of this run only")
    agr.add_argument("--workdir", help="run in this worktree, which umwayi made for a goal task, in place of the "
                                       "workdir of agents.yaml; any other path is refused (64)")
    agr.add_argument("--scope-file", help="W9.16: the scope file of a goal task (with --workdir, Claude Code only); a file write "
                                          "outside it is No")
    agr.add_argument("--run-id", help="16 hex digits that the goal supervisor gives one run: the budget reservation and this "
                                      "run's logbook entries name it")
    agr.add_argument("--model", help="the model word to hand to the agent (Claude Code or Kiro)")
    agr.add_argument("--effort", help="the effort level to hand to the agent: low, medium, high, xhigh or max "
                                      "(Claude Code or Kiro); for Muse the words of its --reasoning-effort")
    agch = agsub.add_parser("chat", help="a chat with an agent on your terminal (transport cli); 0, 2, 3 or 64")
    agch.add_argument("name", help="the agent name from agents.yaml")
    aglog = agsub.add_parser("login", help="sign in on your terminal (Claude Code ACP: claude.ai; Kiro: kiro-cli "
                                           "login), then the login check; 0, 2, 3 or 64")
    aglog.add_argument("name", help="the agent name from agents.yaml")
    agp = agsub.add_parser("probe", help="try one free CLI route once with a tiny read-only prompt and record the result; "
                                         "0, 3 or 64. A probe never enables a route")
    agp.add_argument("name", help="the route name (gemini, codex, copilot, ...)")
    agcaps = agsub.add_parser("caps", help="read only: the working helpers and the helpers with a signed in design tool; "
                                           "with --probe-design NAME, record that helper's design tools first; 0, 3 or 64")
    agcaps.add_argument("--probe-design", metavar="NAME", help="run `NAME mcp list` and record which design tools are signed in")
    agp.add_argument("--sweep", action="store_true",
                     help="try the route's candidate models in order, cheapest first, at medium effort, and record the first that answers")
    for sp in (agv, agl, agc, agr, agch, aglog):
        sp.add_argument("--agents", help="the agents file (default: agents.yaml in the root)")

    en = sub.add_parser("enforce", help="the enforcement mode (W78): check what this machine can enforce, or switch the mode; "
                                        "exit 0, 2, 3 or 64, never 1")
    ensub = en.add_subparsers(dest="enforce_command", parser_class=_Parser)
    ensub.add_parser("check", help="what this machine can enforce, per agent, and the mode in force (writes nothing)")
    ens = ensub.add_parser("set", help="switch the mode; cooperative is the owner's, at a terminal, with a typed word")
    ens.add_argument("mode", choices=["enforced", "cooperative"])
    eng = ens.add_mutually_exclusive_group()
    eng.add_argument("--agent", help="only this agent of agents.yaml")
    eng.add_argument("--goal", help="only this goal, for example G-0007")
    ens.add_argument("--until", help="the last day of cooperative, YYYY-MM-DD, at most 30 days ahead (default 7 days)")
    sc = sub.add_parser("schedule", help="scheduled runs through systemd user timers (layer 11); 0, 2, 3 or 64, never 1")
    scsub = sc.add_subparsers(dest="schedule_command", parser_class=_Parser)
    scv = scsub.add_parser("validate", help="check schedule.yaml, every problem with a line number (writes nothing)")
    scs = scsub.add_parser("show", help="print the unit files (or --cron lines) install would write (writes nothing)")
    scs.add_argument("name", nargs="?", help="one entry from schedule.yaml (default: every entry)")
    scs.add_argument("--cron", action="store_true", help="print the equivalent crontab lines instead (never installed)")
    scc = scsub.add_parser("check", help="compare the installed unit files with what umwayi would write (writes nothing)")
    scc.add_argument("name", nargs="?", help="one entry from schedule.yaml (default: every entry)")
    sci = scsub.add_parser("install", help="write the two unit files of one entry (asks the rules); starts nothing")
    sci.add_argument("name", help="the entry name from schedule.yaml")
    sci.add_argument("--approved-by", help="the owner's name, when the rules say Ask me first")
    scr = scsub.add_parser("remove", help="remove the two unit files umwayi wrote for one entry (asks the rules)")
    scr.add_argument("name", help="the entry name from schedule.yaml")
    for sp in (scv, scs, scc, sci, scr):
        sp.add_argument("--file", help="the schedule file inside the root (default: schedule.yaml in the root)")
    for sp in (sci, scr):
        sp.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD for the logbook entry (default: today)")

    pnl = sub.add_parser("panel", help="the panel's backups (owner commands): list them, or put one back")
    pnlsub = pnl.add_subparsers(dest="panel_command", parser_class=_Parser)
    pnlsub.add_parser("backups", help="list the panel's backups (kept 30 days)")
    pnr = pnlsub.add_parser("revert", help="put the old bytes of a backup back, when the files were not changed again")
    pnr.add_argument("backup_id", help="the backup id, as `panel backups` prints it")

    bg = sub.add_parser("budget", help="the budget governor (units.yaml, the ledger in the logbook); 0, 2, 3 or 64, "
                                       "never 1")
    bgsub = bg.add_subparsers(dest="budget_command", parser_class=_Parser)
    bgsub.add_parser("validate", help="check units.yaml, every problem with a line number (writes nothing)")
    bgs = bgsub.add_parser("status", help="used, reserved and left per limit, and the measured, declared and unknown "
                                          "shares (writes nothing)")
    bgs.add_argument("--date", type=_date_arg, help="the day YYYY-MM-DD to show (default: today)")
    bgsub.add_parser("calibrate", help="propose per_run and per_day from 20 measured runs over 7 days (changes "
                                       "nothing)")
    bgl = bgsub.add_parser("settle-lost", help="settle every reservation that has no settle (after a SIGKILL or a "
                                               "crash), as unknown at the worst case")
    bgl.add_argument("--by", required=True, help="who settles them (your name)")
    bgl.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD for the logbook entries (default: today)")

    vw = sub.add_parser("view", help="the web interface (layer 12); 0, 1, 2 or 64, never 3")
    vwsub = vw.add_subparsers(dest="view_command", parser_class=_Parser)
    vws = vwsub.add_parser("snapshot", help="write one JSON file of counts for the page, and one logbook entry "
                                            "(no text, path or secret of any file)")
    vws.add_argument("--out", help="the file to write, inside the root, ending in .json "
                                   "(default: .umwayi/snapshot.json)")
    vws.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD, the last of the seven budget days "
                                                    "(default: today, from the system clock)")

    lg = sub.add_parser("login", help="the login wizard: one line per agent (ok, needs a sign-in, not offered), then on a "
                                      "terminal the agent's own sign-in for each yes; 0, 2, 3 or 64, never 1")
    lg.add_argument("--agents", help="the agents file (default: agents.yaml in the root)")
    up = sub.add_parser("up", help="the front door (W44): the read-only checks of the root, logbook, kill switch, agents, "
                                   "guidance, git and goals, one line each, then what to do next; with --goal, --guide "
                                   "and --plan-budget-uu it runs goal start when every check is ok; 0, 2, 3 or 64")
    up.add_argument("--agents", help="the agents file (default: agents.yaml in the root)")
    up.add_argument("--goal", help="the goal text for goal start (10 to 1000 printable characters)")
    up.add_argument("--guide", help="the guide for goal start: an agent name from agents.yaml")
    up.add_argument("--plan-budget-uu", type=_whole, help="the planning run's budget for goal start, 1 to limits.per_run")
    up.add_argument("--guide-model", help="the guide's model word for goal start (optional)")
    up.add_argument("--guide-effort", help="the guide's effort for goal start (optional)")
    fb = sub.add_parser("feedback", help="feedback for the owner; exit 0, 2 or 64, never 1 or 3")
    fbsub = fb.add_subparsers(dest="feedback_command", parser_class=_Parser)
    fbsub.add_parser("export", help="print a summary of the logbook for a feedback issue: counts per kind and per verdict, "
                                    "the date range, the chain status and the budget spent in UU; no paths, commands, "
                                    "rules or file contents; writes nothing")
    fbi = fbsub.add_parser("inbox", help="M1g: the open entries of the feedback channel addressed to you; reads only")
    fba = fbsub.add_parser("ack", help="M1g: mark an entry of the feedback channel as read: one logbook line, no text")
    for sp in (fbi, fba):
        sp.add_argument("--folder", required=True, help="the feedback channel folder (it holds CHANNEL.md); outside the repository")
        sp.add_argument("--me", choices=channel.PEOPLE, default="builder", help="who is reading (default: builder)")
    fba.add_argument("id", help="the entry id, for example B-0001")
    fba.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    fbs = fbsub.add_parser("send", help="opt in: build the export and your note, hide secrets, emails and home paths, show "
                                         "every line, and after a typed yes in a terminal write it to a file you send by "
                                         "hand; sends nothing over a network; exit 0, 2 or 64, never 1 or 3")
    fbn = fbs.add_mutually_exclusive_group()
    fbn.add_argument("--note", help="your own note, one argument (it goes through the filter too)")
    fbn.add_argument("--note-file", help="a UTF-8 text file with your note, at most 16 KB")
    fbs.add_argument("--out", help="the new .txt file to write (default: .umwayi/feedback/feedback-DATE-TIME.txt); never "
                                   "overwritten")

    sv = sub.add_parser("serve", help="the local backend for the web page (W6); exit 0, 1, 2 or 64, never 3")
    sv.add_argument("--port", type=_port_arg, default=servegate.DEFAULT_PORT,
                    help=f"the port on 127.0.0.1, 0 for a free one (default {servegate.DEFAULT_PORT}); there is no "
                         "option for any other address")
    sv.add_argument("--page", help="the built page to serve (default: ui/dist/index.html beside the package), served "
                                   "only if its SHA-256 equals the one in build.json beside it")
    svsub = sv.add_subparsers(dest="serve_command", parser_class=_Parser)
    svt = svsub.add_parser("token", help="the token of the local backend: shown once, kept only as a SHA-256")
    svtsub = svt.add_subparsers(dest="token_command", parser_class=_Parser)
    for name, text in (("create", "make the first token and show it once (on a terminal only)"),
                       ("rotate", "make a new token, show it once; the old one stops working at the next request")):
        sp = svtsub.add_parser(name, help=text)
        sp.add_argument("--days", type=_days_arg, default=servetoken.DEFAULT_DAYS,
                        help=f"how long it lives, 1 to {servetoken.MAX_DAYS} (default {servetoken.DEFAULT_DAYS})")
    svtsub.add_parser("revoke", help="remove the token: every request is refused until a new one is created")
    svtsub.add_parser("status", help="the id, the dates and the days left; no digest, no token (changes nothing)")

    gl = sub.add_parser("goal", help="goal orchestration (W9): start, show, approve, run, status, answer, merged, stop, "
                                     "report, publish, fix, docs, guard; exit 0, 2, 3 or 64, never 1")
    glsub = gl.add_subparsers(dest="goal_command", parser_class=_Parser)
    gld = glsub.add_parser("docs", help="build or check docs/status-log.md and docs/KNOWN-LIMITS.md from docs-parts/ "
                                        "(W9.R14); exit 0 or 2, 64 for usage, never 1 or 3")
    gldsub = gld.add_subparsers(dest="docs_command", parser_class=_Parser)
    gldsub.add_parser("build", help="write the two files from the frozen base and the part files, and write the number "
                                    "of each new limit into its part (nothing is written if any part is bad)")
    gldsub.add_parser("check", help="exit 0 if the two files equal the build, 2 if not (writes nothing)")
    _goal_commands(glsub)
    glg = glsub.add_parser("guard", help="load guidance.yaml and, given a task record (a JSON file), refuse a task that "
                                         "breaks an enforce rule (W19.1); exit 0, 2, 3 or 64, never 1")
    glg.add_argument("task_file", nargs="?", help="the task record: goal, consequences, undo, acceptance_checks, "
                                                  "open_prs (without it, only guidance.yaml is checked)")

    gd = sub.add_parser("guidance", help="guidance.yaml: list the entries, verify the hub hashes (W19.1); "
                                         "exit 0, 2, 3 or 64, never 1")
    gdsub = gd.add_subparsers(dest="guidance_command", parser_class=_Parser)
    gdl = gdsub.add_parser("list", help="one line per entry: kind, tier, source repo and whether it is verified "
                                        "(a hub entry is unverified unless --hub is given and its file matches)")
    gdl.add_argument("--hub", help="a checkout of the owner's hub repo, to verify the hub entries in this run")
    gdv = gdsub.add_parser("verify", help="compare the stored hub hashes with the real hub files; exit 3 (Ask me "
                                          "first) on a mismatch")
    gdv.add_argument("--hub", required=True, help="the folder of a hub checkout")

    cn = sub.add_parser("concerns", help="the project concerns record (W19)")
    cnsub = cn.add_subparsers(dest="concerns_command", parser_class=_Parser)
    cnc = cnsub.add_parser("check", help="check that a concerns record has one well formed row for each of the 111 "
                                         "engineering concepts; one line per failure; exit 0, or 2 on any failure; "
                                         "run by the owner, never on a schedule (changes nothing)")
    cnc.add_argument("path", help="the record, a markdown table (a relative path is read from the current folder; evidence paths are checked against --root)")

    rt = sub.add_parser("routing", help="the model routing table and the task log (W19 part 3b)")
    rtsub = rt.add_subparsers(dest="routing_command", parser_class=_Parser)
    rtc = rtsub.add_parser("check", help="check that a model routing table or a task log is well formed; one line per "
                                         "failure; exit 0, or 2 on any failure; it never picks a model; run by the "
                                         "owner, never on a schedule (changes nothing)")
    rtc.add_argument("path", help="the table, a markdown file (a relative path is read from the current folder)")
    rtc.add_argument("--date", type=_date_arg, help="today, YYYY-MM-DD (default: the system clock); a review_by "
                                                    "date before it, or a record dated after it, fails")

    sl = sub.add_parser("stalls", help="the Kiro Crew lessons as checks (W19 part 5)")
    slsub = sl.add_subparsers(dest="stalls_command", parser_class=_Parser)
    slc = slsub.add_parser("check", help="read a JSON list of builder events and report, one line per finding: a stall "
                                         "(30 minutes with no push or event), the same error twice in a row, an owner "
                                         "approval past its deadline (counts as No), a status with no last event time; "
                                         "exit 0 nothing found, 3 a finding, 2 unreadable or malformed; run by the "
                                         "owner, never on a schedule (changes nothing)")
    slc.add_argument("path", help="the events file, one JSON list (a relative path is read from the current folder)")

    lg = sub.add_parser("logbook", help="logbook commands")
    lgsub = lg.add_subparsers(dest="logbook_command", parser_class=_Parser)
    lgv = lgsub.add_parser("verify", help="check the format, the hash record and the hash chain of LOGBOOK.md "
                                          "(changes nothing)")
    lgv.add_argument("--anchor", help="also compare the chain with an anchor COUNT:HEX kept elsewhere")
    lgsub.add_parser("anchor", help="print COUNT:HEX of the hash chain, to keep outside this machine (changes nothing)")
    ls = lgsub.add_parser("seal", help="record the hash of LOGBOOK.md as it is now (explicit, never automatic)")
    ls.add_argument("--by", required=True, help="who seals it, one short line of plain text")
    ls.add_argument("--chain", action="store_true",
                    help="start the hash chain on a logbook that is already sealed and intact (allowed once)")
    ls.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    lr = lgsub.add_parser("recover", help="cut back the torn tail an interrupted write left (explicit, never automatic)")
    lr.add_argument("--torn-tail", action="store_true", required=True,
                    help="cut LOGBOOK.md back to the last recorded entry, only if the extra bytes are exactly the "
                         "start of the entry the interrupted write intended")
    lr.add_argument("--by", required=True, help="who cuts it, one short line of plain text")
    lr.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    pv = sub.add_parser("provenance", help="the provenance record of a goal task (W49); 0, 2, 3 or 64")
    pvsub = pv.add_subparsers(dest="provenance_command")
    pvs = pvsub.add_parser("sign", help="sign the record of a task with your SSH key, at your terminal (the key stays in ssh-agent)")
    pvs.add_argument("goal")
    pvs.add_argument("task")
    pvs.add_argument("--date", type=_date_arg, help="date YYYY-MM-DD (default: today, from the system clock)")
    vf = sub.add_parser("verify", help="W50: was this file made by a umwayi task and is it unchanged? 0 unchanged, 3 changed since, "
                                       "2 no record or a refusal, 64 usage")
    vf.add_argument("path", help="a regular file inside the root")
    vf.add_argument("--key", help="a public key file to check with, in place of provenance.public_key of umwayi.json")
    vf.add_argument("--anchor", help="also compare the logbook chain with an anchor COUNT:HEX kept elsewhere")
    return p


def _provenance_key(root: Path, given: str | None) -> str:
    from umwayi import config as cfgmod
    if given:
        return given
    key = cfgmod.load_config(root).provenance_key
    if not key:
        raise UsageError('provenance: no public key: set "provenance": {"public_key": "/path/to/key.pub"} in umwayi.json, or give --key')
    return key


def _cmd_provenance_sign(args, out) -> int:
    """`umwayi provenance sign GOAL TASK` (W49.R4): the owner's act, at a terminal, with the key held by ssh-agent. 0 signed, 2 a refusal,
    3 the kill switch, 64 usage."""
    from umwayi import provsign
    root = Path(args.root)
    key = _provenance_key(root, None)
    if not _owner_terminal():
        out.write("refused: signing is the owner's, at the owner's terminal. Allowed next: run umwayi provenance sign again at your terminal.\n")
        return EXIT_CRASH

    def confirm(lines):
        for line in lines:
            out.write(line + "\n")
        out.write("Type yes to sign: ")
        out.flush()
        return sys.stdin.readline().strip() == "yes"
    try:
        got = provsign.sign_task(root, args.goal, args.task, args.date or _today(), key, confirm)
    except provsign.SignError as e:
        out.write(f"refused: {provsign.REFUSALS[e.reason]}. Nothing was signed.\n")
        return 3 if e.reason == "kill_switch" else EXIT_CRASH
    out.write(f"Signed the record of {got['goal']} {got['task']} with key {got['key']}.\n")
    return 0


def _cmd_verify(args, out) -> int:
    from umwayi import provsign
    root = Path(args.root)
    rel = args.path
    abs_path = (root / rel) if not os.path.isabs(rel) else Path(rel)
    try:
        rel = os.path.relpath(abs_path.resolve(strict=False), root.resolve())
    except ValueError:
        raise UsageError("verify: the path must be a file inside the root") from None
    if rel.startswith("..") or os.path.islink(abs_path) or not os.path.isfile(abs_path):
        raise UsageError("verify: the path must be a regular file inside the root (no link)")
    anchor = logbook.parse_anchor(args.anchor) if args.anchor is not None else None
    code, lines = provsign.verify_path(root, rel, _provenance_key(root, args.key), anchor)
    out.write("\n".join(lines) + "\n")
    return code


def _scope_stop(scope_file: str, action_text) -> str | None:
    """None, or the reason of a No by the scope of the task (W9.16): the action writes a file that the scope does not allow, or the
    scope file cannot be read and the action writes a file. Anything that is not a file write is left to the rules."""
    from umwayi import scope
    try:
        action = rules.parse_action(action_text) if action_text is not None else {}
    except UmwayiError:
        return None  # the rules answer Ask me first for an action they cannot read
    if not scope.writes_a_file(action):
        return None
    try:
        sc = scope.load(scope_file)
    except scope.ScopeError:
        return scope.UNREADABLE
    return scope.REASON if scope.violates(sc, action) else None


def _cmd_check(args, out) -> int:
    root = Path(args.root)
    rules_path = Path(args.rules) if args.rules else root / "rules.yaml"
    action_text = args.action
    if action_text == "-":
        try:
            action_text = sys.stdin.read(rules.MAX_ACTION_BYTES + 1)
        except Exception:
            action_text = None
    kill_state = kill.state(root)
    stop = kill.reason(kill_state) if args.kill_switch and kill.stopped(kill_state) else None
    stopped_by = "the kill switch"
    if stop is None and args.scope:  # W9.16: the scope of the task, an overlay that can only add a No
        stop = _scope_stop(args.scope, action_text)
        stopped_by = "the scope of the task"
    decision, logged = rules.check_and_log(
        action_text, rules_path, root, args.date or _today(), log=not args.no_log,
        kill_state=kill_state if args.kill_switch else None, stop_reason=stop, stopped_by=stopped_by,
    )
    if not args.no_log and action_text:  # muse try 6, step 1: an amended rule goes back by
        try:  # itself when a floor had to lower a call the new text allowed; never the answer, never a raise
            from umwayi import amend as _amend
            _amend.floor_check(root, rules.parse_action(action_text), decision, args.date or _today())
        except Exception:
            pass
    if args.json:
        data = decision.to_dict()
        if isinstance(data.get("reason"), str):  # N20 (Q-1623, Q-1492): the hook's deny text reaches the model through the OpenCode plugin; scrub it first
            from umwayi import scribe
            data["reason"] = scribe.scrub_message(data["reason"], limit=2000)
        data["logged"] = logged
        data["kill_switch"] = kill_state  # always there: off, on or unknown
        out.write(json.dumps(data, indent=2) + "\n")
    else:
        out.write(decision.render())
        if args.no_log:
            out.write("Nothing was logged (--no-log, dry run).\n")
    return decision.exit_code


def _owner_only(out, cmd: str) -> bool:
    """True at the owner's terminal; otherwise one fixed refusal line. Muse try 6, step 1 keeps this gate out of
    the 8-space `if not _owner_terminal():` shape the owner-stop oracle mutates, so that oracle still neuters the
    queue answer check first."""

    if not _owner_terminal():
        out.write(f"refused: umwayi amend {cmd} is the owner's, at the owner's terminal. Nothing was changed.\n")
        return False
    return True


def _cmd_amend(args, out) -> int:
    """Muse try 6, step 1: `umwayi amend propose|list|show|veto|apply|repeal`. Refusals exit 2 with one fixed
    sentence; veto, apply and repeal need the owner's terminal. The vote is panel work and lives under
    deploy/ (`python3 -m deploy.amendvote`), since the core never reaches deploy/."""
    from umwayi import amend as _amend
    try:
        root = Path(args.root)
        cmd = args.amend_command
        if cmd == "propose":
            kind = args.kind or ("guard" if args.target in _amend.GUARDS or args.target in _amend.NEVER_GUARDS
                                 else "rule")
            r = _amend.propose(root, kind, args.target, args.old, args.new, args.by, args.date or _today())
            out.write(f"Amendment {r['id']} to change {r['target_kind']} {r['target']}: {r['status']}.\n")
            for line in _amend.evidence_lines(r["evidence"]):
                out.write(line + "\n")
            if r["status"] == _amend.REFUSED:
                out.write(f"Reason: {r['refuse_reason']}. Nothing was changed.\n")
            return 0
        if cmd == "list":
            for aid, kind, target, status in _amend.list_all(root):
                out.write(f"{aid} {kind} {target}: {status}\n")
            return 0
        if cmd == "show":
            import json as _json
            out.write(_json.dumps(_amend.show(root, args.id), indent=2, sort_keys=True) + "\n")
            return 0
        if not _owner_only(out, cmd):
            return 2
        if cmd == "veto":
            r = _amend.veto(root, args.id, "owner", args.date or _today())
            out.write(f"Amendment {r['id']} vetoed. Nothing was changed.\n")
            return 0
        if cmd == "apply":
            r = _amend.apply(root, args.id, "owner", args.date or _today())
            if r["target_kind"] == "guard":
                out.write(f"Amendment {r['id']} became queue task {r.get('queue_row')}: no code was changed in "
                          "place.\n")
            else:
                out.write(f"Amendment {r['id']} applied to rule {r['target']}. "
                          f"Apply line kept in the record: umwayi amend apply {r['id']}\n")
            return 0
        r = _amend.repeal(root, args.id, "owner", args.date or _today())
        out.write(f"Amendment {r['id']} repealed: the old text of {r['target']} is back.\n")
        return 0
    except _amend.AmendError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: amend {getattr(args, 'amend_command', '?')}: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_scan(args, out) -> int:
    """Muse try 6, step 15: `umwayi scan run|show|keep`. Run scans with code only; keep needs the owner's terminal."""
    from umwayi import scan as _scan
    try:
        root = Path(args.root)
        cmd = args.scan_command
        if cmd == "run":
            report = _scan.run(root, today=args.date or _today(), out=out)
            if report.get("fixes"):
                out.write(f"Scan {report['id']} found {len(report.get('findings', []))} findings and queued "
                          f"{len(report.get('rows_added', []))} rows.\n")
            else:
                out.write(f"Scan {report['id']} found {len(report.get('findings', []))} findings; it only "
                          "reports, so it queued and filed nothing. It would queue "
                          f"{len(report.get('would_queue', []))} rows and file "
                          f"{len(report.get('would_propose', []))} proposals once the owner turns scan_fixes "
                          "on.\n")
            out.write(_scan.ineff_line(report) + "\n")
            for miss in report.get("missed", []):
                out.write(f"The scan did not reach {miss}; the next scan tries again.\n")
            return 0
        if cmd == "show":
            out.write("\n".join(_scan.show_lines(root, args.id)) + "\n")
            return 0
        terminal = _owner_terminal()
        if not terminal:  # not the 8-space shape the owner-stop oracle mutates: it must neuter queue answer first
            out.write("refused: umwayi scan keep is the owner's, at the owner's terminal. Nothing was changed.\n")
            return 2
        _scan.keep(root, args.key, args.why, "owner", args.date or _today())
        out.write(f"Scan keeps {args.key} on purpose. It is never reported or queued again.\n")
        return 0
    except _scan.ScanError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: scan {getattr(args, 'scan_command', '?')}: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_map(args, out) -> int:
    """Muse try 7, step 1: `umwayi map build|show`. Build walks the tracked files with code only; show reads."""
    from umwayi import codemap as _codemap
    try:
        root = Path(args.root)
        if args.map_command == "build":
            record = _codemap.build(root, test_map=args.test_map)
            path = _codemap.record_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            from umwayi.fsutil import atomic_write
            atomic_write(path, _codemap.dumps(record).encode("utf-8"))
            files = sum(len(a.get("files", [])) for a in record["areas"])
            out.write(f"Wrote .umwayi/code-map.json: {len(record['areas'])} areas, {files} files, "
                      f"{len(record['skipped'])} skipped.\n")
            return 0
        if args.map_command == "deps":
            if not 1 <= args.depth <= 3:
                raise UsageError("--depth is a whole number from 1 to 3")
            out.write("\n".join(_codemap.deps_lines(root, args.file, args.depth)) + "\n")
            return 0
        if args.map_command == "where":
            if not args.text.strip():
                raise UsageError("where needs some text to look for")
            found = _codemap.where_lines(root, args.text)
            out.write("\n".join(found or ["no log line holds that text"]) + "\n")
            return 0
        out.write("\n".join(_codemap.show_lines(root, args.folder)) + "\n")
        return 0
    except _codemap.CodemapError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: map {getattr(args, 'map_command', '?')}: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree(args, out) -> int:
    """Muse try 7, steps 3 and 11: `umwayi tree show|vet`. Reads only; nothing is written in either step."""
    from umwayi import goaltree as _goaltree
    try:
        if getattr(args, "tree_command", None) == "vet":
            return _cmd_tree_vet(args, out)
        if getattr(args, "tree_command", None) == "keep":
            return _cmd_tree_keep(args, out)
        if getattr(args, "tree_command", None) == "order":
            return _cmd_tree_order(args, out)
        if getattr(args, "tree_command", None) == "status":
            return _cmd_tree_status(args, out)
        if getattr(args, "tree_command", None) == "grow":
            return _cmd_tree_grow(args, out)
        if getattr(args, "tree_command", None) == "draw":
            return _cmd_tree_draw(args, out)
        if getattr(args, "tree_command", None) == "sync":
            return _cmd_tree_sync(args, out)
        record = _goaltree.read(Path(args.root))
        if record is None:
            out.write("No tree yet.\n")
            return 0
        out.write("\n".join(_goaltree.show_lines(record)) + "\n")
        return 0
    except _goaltree.TreeError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree show: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_vet(args, out) -> int:
    """Muse try 7, step 11: `umwayi tree vet`. Reads the tree and builds the map of the root, prints one line
    per draft or back leaf, and exits 0 when no leaf is refused, 2 otherwise. Reads only; changes no state."""
    from umwayi import codemap as _codemap
    from umwayi import goaltree as _goaltree
    from umwayi import goalvet as _goalvet
    try:
        record = _goaltree.read(Path(args.root))
        if record is None:
            out.write("No tree yet.\n")
            return 0
        code_map = _codemap.build(Path(args.root))
        found = _goalvet.vet_tree(record, code_map)
        refused = False
        for leaf_id, findings in found.items():
            words = [word for word, _detail in findings]
            if words:
                out.write(f"{leaf_id}: {', '.join(words)}\n")
            else:
                out.write(f"{leaf_id}: ok\n")
            if _goalvet.refusals(findings):
                refused = True
        return 2 if refused else 0
    except (_goaltree.TreeError, _codemap.CodemapError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree vet: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_keep(args, out) -> int:
    """Muse try 7, step 12: `umwayi tree keep ID [--always PATH]`. Reads the tree and builds the map of the root
    with no cap, prints the keep, add and frozen counts and the prompt lines of one leaf. Reads only; changes
    no state."""
    from umwayi import codemap as _codemap
    from umwayi import goalintegrity as _goalkeep
    from umwayi import goaltree as _goaltree
    try:
        record = _goaltree.read(Path(args.root))
        if record is None:
            out.write("No tree yet.\n")
            return 0
        code_map = _codemap.build(Path(args.root), max_tests=None)
        found = _goalkeep.integrity(record, args.node_id, code_map, always=getattr(args, "always", None) or [])
        lines = _goalkeep.checks_line(found)
        out.write(f"keep: {len(found['keep'])}\n")
        out.write(f"add: {len(found['add'])}\n")
        out.write(f"frozen: {len(found['frozen'])}\n")
        out.write("\n".join(lines) + "\n")
        return 0
    except (_goaltree.TreeError, _codemap.CodemapError, _goalkeep.IntegrityError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree keep: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_order(args, out) -> int:
    """Muse try 7, step 13: `umwayi tree order`. Reads the tree, prints the waves, the pairs and the
    blocked leaves, and exits 0, or 2 when the order has a cycle. Reads only; changes no state."""
    from umwayi import goaltree as _goaltree
    from umwayi import goalorder as _goalorder
    try:
        record = _goaltree.read(Path(args.root))
        if record is None:
            out.write("No tree yet.\n")
            return 0
        plan = _goalorder.plan_order(record)
        out.write("waves:\n")
        if plan["waves"]:
            for pos, wave in enumerate(plan["waves"], 1):
                out.write(f"{pos}: " + ", ".join(wave) + "\n")
        else:
            out.write("none\n")
        out.write("pairs:\n")
        if plan["pairs"]:
            for first, second in plan["pairs"]:
                out.write(f"{first} before {second}\n")
        else:
            out.write("none\n")
        out.write("blocked:\n")
        if plan["blocked"]:
            for leaf_id in sorted(plan["blocked"], key=lambda lid: tuple(int(p) for p in lid.split("."))):
                out.write(f"{leaf_id} waits for " + ", ".join(plan["blocked"][leaf_id]) + "\n")
        else:
            out.write("none\n")
        if plan["free"]:
            out.write("free: " + ", ".join(plan["free"]) + "\n")
        else:
            out.write("free: none\n")
        return 0
    except _goalorder.OrderError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except _goaltree.TreeError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree order: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_status(args, out) -> int:
    """Muse try 7, step 19: `umwayi tree status`. Reads the tree and builds the map of the root, prints the
    view lines with states and claimed areas, then the one status line. Reads only; changes no state."""
    from umwayi import codemap as _codemap
    from umwayi import goaltree as _goaltree
    from umwayi import goalview as _goalview
    try:
        record = _goaltree.read(Path(args.root))
        if record is None:
            out.write("No tree yet.\n")
            return 0
        code_map = _codemap.build(Path(args.root))
        out.write("\n".join(_goalview.view_lines(record, code_map)) + "\n")
        out.write(_goalview.status_line(record) + "\n")
        return 0
    except (_goaltree.TreeError, _codemap.CodemapError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree status: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_grow(args, out) -> int:
    """Muse try 7, integration B: `umwayi tree grow --guide NAME --judges A,B [--max-asks N] [--dry-run]`.

    With --dry-run, prints what one pass would ask. Asks nobody and
    writes nothing. Without the guide and judges flags, refuses as
    before. With them, refuses with the one line that names the real
    pass outside the core. The core starts no helper program: the real
    pass is `python3 -m deploy.maingoal grow`, which reaches the helper
    through the same path the main goal talk uses."""
    from umwayi import goalgrow as _goalgrow
    from umwayi import treegrow as _treegrow
    try:
        if getattr(args, "dry_run", False):
            out.write("\n".join(_goalgrow.dry_run(Path(args.root))) + "\n")
            return 0
        guide = getattr(args, "guide", None)
        judges_arg = getattr(args, "judges", None)
        if not guide or not judges_arg:
            sys.stderr.write(_treegrow.MISSING + "\n")
            return 2
        judges = _treegrow.parse_judges(judges_arg)
        if not _treegrow.distinct(guide, judges):
            sys.stderr.write(_treegrow.REFUSAL + "\n")
            return 2
        sys.stderr.write(_treegrow.MOVED + "\n")
        return 2
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree grow: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_draw(args, out) -> int:
    """Muse try 7, integration B: `umwayi tree draw [--max N] [--dry-run]`.

    Vetted leaves of the current module, in forecast order, become task
    rows in the queue with the [node ID] tail, if not open; their nodes
    go to queued. A dry run writes nothing."""
    from umwayi import treedraw as _treedraw
    try:
        limit = getattr(args, "max", 5)
        if getattr(args, "dry_run", False):
            out.write("\n".join(_treedraw.dry_lines(Path(args.root), limit)) + "\n")
            return 0
        found = _treedraw.run(Path(args.root), limit=limit,
                              dry_run=False, now=_today())
        if isinstance(found, dict) and found.get("locked"):
            from umwayi import fsutil as _fsutil
            out.write(_fsutil.LOCK_BUSY_TEXT + "\n")
            return 0
        if found.get("module") is None:
            out.write("No tree yet.\n")
            return 0
        added = found.get("added", [])
        rows = found.get("rows", [])
        out.write("tree draw: %d row(s) added (%s); %d vetted leave(s) drawn.\n"
                  % (len(added), ", ".join(added) or "none", len(rows)))
        return 0
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree draw: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_tree_sync(args, out) -> int:
    """Muse try 7, integration B: `umwayi tree sync [--dry-run]`.

    Reads the root recorded goals and tasks, maps each to its node
    through the [node ID] tail of the queue row it was planned from,
    calls goalback.apply_event and saves the tree. Idempotent. Says
    are_we_there when the last leaf is done."""
    from umwayi import treesync as _treesync
    try:
        if getattr(args, "dry_run", False):
            found = _treesync.run(Path(args.root), dry_run=True)
            if not found.get("words") and not found.get("unmapped"):
                out.write("tree sync: no tree yet or nothing recorded.\n")
                return 0
            for line in found.get("words", []):
                out.write("tree sync: would apply %s.\n" % line)
            for item in found.get("unmapped", []):
                out.write("tree sync: no link for goal %s.\n" % item.get("goal"))
            out.write("tree sync: dry run: nothing was written.\n")
            return 0
        found = _treesync.run(Path(args.root), dry_run=False)
        if isinstance(found, dict) and found.get("locked"):
            from umwayi import fsutil as _fsutil
            out.write(_fsutil.LOCK_BUSY_TEXT + "\n")
            return 0
        for line in found.get("words", []):
            out.write("tree sync: %s.\n" % line)
        if found.get("next") == "are_we_there":
            out.write("tree sync: are_we_there.\n")
        else:
            out.write("tree sync: %s.\n" % found.get("next", "more"))
        return 0
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: tree sync: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_project(args, out) -> int:
    """Muse try 7, integration C: `umwayi project start|lessons|brief`."""
    if getattr(args, "project_command", None) == "start":
        return _cmd_project_start(args, out)
    if getattr(args, "project_command", None) == "lessons":
        return _cmd_project_lessons(args, out)
    if getattr(args, "project_command", None) == "brief":
        return _cmd_project_brief(args, out)
    sys.stderr.write("umwayi: error: give project start, project lessons or project brief\n")
    return EXIT_USAGE


def _cmd_project_start(args, out) -> int:
    """`umwayi project start NAME --owner OWNER [--licence MIT] [--dry-run]`."""
    from umwayi import project as _project
    try:
        emit = lambda line: out.write(line + "\n")
        return _project.start(Path(args.root), args.name, args.owner,
                              licence=getattr(args, "licence", "MIT") or "MIT",
                              dry_run=bool(getattr(args, "dry_run", False)),
                              gh=_project.run_gh, read_line=input, out=emit,
                              tty=_owner_terminal, day=getattr(args, "date", None))
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: project start: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_project_lessons(args, out) -> int:
    """`umwayi project lessons PATH --id ID [--file]`."""
    from umwayi import project as _project
    try:
        emit = lambda line: out.write(line + "\n")
        rows = _project.lesson_lines(args.path, args.id)
        if not rows:
            out.write("No lessons.\n")
        else:
            for line in rows:
                out.write(line + "\n")
        if bool(getattr(args, "file", False)):
            from umwayi import goallessons as _lessons
            found = _lessons.lessons(args.path, args.id)
            result = _lessons.file_lessons(Path(args.root), found)
            try:
                added, existing = list(result[0]), list(result[1])
            except Exception:
                added, existing = [], []
            out.write(f"filed {len(added)} row(s), {len(existing)} already open.\n")
        return 0
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: project lessons: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_project_brief(args, out) -> int:
    """`umwayi project brief FILE [--spec DIR] [--dry-run]`."""
    from umwayi import goalbrief as _brief
    try:
        emit = lambda line: out.write(line + "\n")
        return _brief.install(Path(args.root), args.file, getattr(args, "spec", None),
                              bool(getattr(args, "dry_run", False)), emit)
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write("umwayi: project brief: stopped by an unexpected error "
                             f"({type(e).__name__}). Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_rules(args, out) -> int:
    """Layer 13, `umwayi rules due`, and W58a, `umwayi rules validate`. Their own error handling: 64 for usage, 2 for
    anything else, never 1 (13.R3.3)."""
    try:
        if args.rules_command == "validate":  # W58a: read only, 0 or 64 (2 for a crash), never 1 or 3
            path = Path(args.rules) if args.rules else Path(args.root) / "rules.yaml"
            r = rulesvalidate.validate(path)
            out.write("\n".join(r.lines) + "\n")
            return r.code
        code, lines = elections.due(Path(args.root), args.within, args.date)
        out.write("\n".join(lines) + "\n")
        return code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: rules {args.rules_command}: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_run(args, out) -> int:
    r = jobs.run(Path(args.root), Path(args.jobfile), args.job, args.date or _today())
    out.write("\n".join(r.lines) + "\n")
    return r.code


def _cmd_report(args, out) -> int:
    rep, rel = report.make(Path(args.root), args.since, args.date or _today())
    out.write(f"Wrote {rel}: {len(rep.commits)} commits from {rep.since} to {rep.until}.\n")
    out.write("It is a draft. Nothing was published or pushed.\n")
    return 0


def _cmd_publish(args, out) -> int:
    r = publish.publish(Path(args.root), args.draft, args.date or _today(), args.approved_by)
    out.write("\n".join(r.lines) + "\n")
    return r.code


def _cmd_enforce(args, out) -> int:
    """W78 (umwayi/enforce.py). Its own error handling: 64 for usage and config, 2 for anything else, never 1."""
    try:
        from umwayi import enforce
        root = Path(args.root)
        if args.enforce_command == "check":
            return _cmd_helper(enforce.check(root), out)
        return _cmd_helper(enforce.set_mode(root, args.mode, agent=args.agent, goal=args.goal, until=args.until), out)
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: enforce: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}. Nothing was changed.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_helper(result, out) -> int:
    out.write("\n".join(result.lines) + "\n")
    return result.code


def _cmd_logbook(args, out) -> int:
    root = Path(args.root)
    if args.logbook_command == "seal":
        r = logbook.seal(root, args.date or _today(), args.by, start_chain=args.chain)
        out.write(f"Sealed LOGBOOK.md: {r.entries_before} earlier entries, hash recorded.\n")
        out.write(f"SHA-256: {r.sha256}\n")
        return 0
    if args.logbook_command == "recover":
        r = logbook.recover_torn_tail(root, args.date or _today(), args.by)
        out.write(f"Cut back a torn tail of {r.cut} bytes from LOGBOOK.md.\n")
        if r.logged:
            out.write("The logbook is intact again, and the cut is in the logbook.\n")
        else:
            out.write("The interrupted write was a seal, so nothing could be logged: "
                      "run 'umwayi logbook seal --by NAME' again.\n")
        return 0
    if args.logbook_command == "anchor":
        try:
            count, value = logbook.anchor(root)
        except UsageError:
            raise
        except UmwayiError as e:
            sys.stderr.write(f"umwayi: {e}\n")
            return EXIT_CRASH  # a logbook that does not verify is never anchored: exit 2, like a refused agent start
        out.write(f"{count}:{value}\n")
        out.write("Keep this anchor outside this machine: in the hub repository's sync log and on the Kiro Notion "
                  "page, weekly and before each submission. Check it later with "
                  f"umwayi logbook verify --anchor {count}:{value}\n")
        return 0
    report = logbook.verify(root, logbook.parse_anchor(args.anchor) if args.anchor is not None else None)
    if not report.problems:
        out.write(f"ok: {report.entries} entries, the format is valid and the hash matches the record\n")
        for note in report.notes + ([report.chain_note] if report.chain_note else []):
            out.write(f"info: {note}\n")
        return 0
    for note in report.notes:
        out.write(f"info: {note}\n")
    for p in report.problems:
        out.write(f"problem: {p.render()}\n")
    out.write(f"{len(report.problems)} problem(s) found\n")
    return 1


def _cmd_memory_bundle(args, out) -> int:
    config = load_config(Path(args.root))
    bundle = load_bundle(config)
    out.write(bundle.to_json() + "\n" if args.format == "json" else bundle.render())
    return 0


# W78c (W78.R18): `umwayi queue answer` is the owner's, at the owner's terminal. The check is the one of the goal owner
# commands and `umwayi enforce set cooperative` (umwayi.goal._is_terminal: standard input and output are both terminals),
# unchanged. It runs before anything is read, so a refused answer changes nothing and tells nothing about the queue.
QUEUE_ANSWER_ASK = "Ask me first: answering a queue row is the owner's, at the owner's terminal."
QUEUE_ANSWER_REFUSED = ("refused: not the owner's terminal (standard input and output are not both a terminal). "
                        "Allowed next: run umwayi queue answer again at your terminal.")


QUEUE_ANSWER_RULE = ("Or, to let a caller with no terminal answer: add a Yes rule for action type queue_answer to rules.yaml "
                     "(the owner's file). A helper is still refused by the No rules of its own gate.")


def _owner_terminal() -> bool:
    from umwayi import goal  # late: the queue commands load nothing of the goal code unless they need it
    return goal._is_terminal()


def _queue_answer_rule(root: Path, row_id: str, when: str) -> bool:
    """Owner, 2026-12-12: a caller with no terminal (the outside builder the owner works with) may answer a queue row
    when, and only when, the owner's rules say Yes to the action type `queue_answer`. True only for an exact Yes with no
    autonomy on it (the type is in rules.NEVER_AUTONOMY) and its logbook entry written; the kill switch, a missing or
    malformed rules file, an Ask and a No all leave the refusal as it was. The action holds the row id, never the answer
    text. A helper that umwayi starts never gets here: the W78 No rules of its gate refuse the command itself."""
    if not isinstance(row_id, str) or not re.fullmatch(r"Q-[A-Z]?\d{4,}", row_id):
        return False
    if kill.state(root) != kill.OFF:  # on, or unreadable: nothing is answered without the owner's terminal
        return False
    try:
        decision, logged = rules.check_and_log(json.dumps({"type": "queue_answer", "row": row_id}), root / "rules.yaml", root,
                                               when, kill_state=kill.state(root))
    except (UmwayiError, OSError):
        return False
    return decision.answer == rules.YES and decision.autonomy is None and logged is True


def _cmd_stories(args, out) -> int:
    """U1 step 3, read only: `umwayi stories list` and `export`. Exit 0, or 64 for a story file that is not well formed."""
    found = stories.story_files(Path(args.root))
    if args.stories_command == "list":
        out.write("\n".join(stories.list_lines(found)) + "\n")
    else:
        out.write(stories.export_document(found))
    return 0


def _cmd_pr_queue(args, out) -> int:
    """G7, read only: `umwayi pr queue list` and `next`. Exit 0, or 64 for a pr-queue.md that is not well formed. With `next --check`
    also 3 (Ask me first) when the queue is low and a free task is pending: the session has not finished (B-0012)."""
    root = Path(args.root)
    doc = prqueue.read(root)
    pending = prqueue.pending_titles(root) if args.pr_queue_command == "next" else []
    lines = prqueue.list_lines(doc) if args.pr_queue_command == "list" else prqueue.next_lines(doc, pending)
    out.write("\n".join(lines) + "\n")
    if args.pr_queue_command == "next" and getattr(args, "check", False) and prqueue.needs_build(doc, pending):
        return 3
    return 0


def _cmd_queue(args, out) -> int:
    root = Path(args.root)
    cmd = args.queue_command
    if cmd == "list":
        rows = taskqueue.list_rows(root, status=args.status, kind=args.kind)
        if not rows:
            out.write("No rows.\n")
            return 0
        for r in rows:
            line = f"{r.id}  {r.kind:<8}  {r.status:<8}  {r.answered or '-':<10}  {r.title}"
            if r.recommendation:
                line += f"  [recommendation: {r.recommendation}]"
            if r.answer:
                line += f"  [answer: {r.answer}]"
            out.write(line + "\n")
        return 0
    when = args.date or _today()
    if cmd == "add":
        row, added = taskqueue.add_row(root, args.kind, args.title, args.recommendation, when, args.if_not_open)
        said = "Added" if added else ("Already open, nothing added:" if row.status == "open"
                                      else "The owner answered No, nothing added:")
        out.write(f"{said} {row.id} ({row.kind}): {row.title}\n")
    elif cmd == "answer":
        if not _owner_terminal():
            if not _queue_answer_rule(root, args.id, when):
                out.write(f"{QUEUE_ANSWER_ASK}\n{QUEUE_ANSWER_REFUSED}\n{QUEUE_ANSWER_RULE}\nNothing was changed.\n")
                return 3
        row = taskqueue.answer(root, args.id, args.answer, when, revisit_if=args.revisit_if)
        out.write(f"Answered {row.id} on {row.answered}\n")
    elif cmd == "close":
        row = taskqueue.close(root, args.id, when)
        out.write(f"Closed {row.id}\n")
    elif cmd == "first":
        row = taskqueue.put_first(root, args.id, when, undo=args.undo)
        out.write(f"{row.id} is {'back in its place by age' if args.undo else 'first in the queue'}: {row.title}\n")
    else:
        count = taskqueue.migrate(root, when)
        out.write(f"Migrated queue.md: {count} rows now have an answer column\n")
    return 0


def _cmd_archive(args, out) -> int:
    root = Path(args.root)
    if args.archive_command == "move":
        has_markers = args.start is not None or args.end is not None
        if (args.lines is None) == (not has_markers) or (has_markers and (args.start is None or args.end is None)):
            sys.stderr.write("umwayi archive move: error: give either --lines, or both --start and --end\n")
            return EXIT_USAGE
        r = archive.move(
            root, args.source, args.reason, args.date or _today(),
            lines=args.lines, start=args.start, end=args.end,
        )
        out.write(f"Moved lines {r.first_line}-{r.last_line} of {r.source} to {r.archive_path}\n")
        out.write(f"Id: {r.id}\n")
        out.write(f"Words: {r.words}\n")
        out.write(f"SHA-256: {r.sha256}\n")
        out.write(f"Pointer line left in {r.source}: {r.pointer}\n")
        out.write(f"To put it back later: umwayi archive restore {r.id} (this command is not built yet)\n")
        return 0
    results = archive.verify(root)
    counts = {s: 0 for s in (archive.OK, archive.CHANGED, archive.MISSING, archive.NOT_IN_INDEX)}
    for r in results:
        counts[r.status] += 1
        out.write(f"{r.id}  {r.status}  {r.path}\n")
    out.write(
        f"Checked {len(results)} archive files: {counts[archive.OK]} ok, {counts[archive.CHANGED]} changed, "
        f"{counts[archive.MISSING]} missing, {counts[archive.NOT_IN_INDEX]} not in the index\n"
    )
    return 0 if counts[archive.OK] == len(results) else 1


def _cmd_up(args, out) -> int:
    """W44. `umwayi up`. Its own error handling: 0, 2, 3 or 64, never 1. A crash is 2 and prints no exception text."""
    try:
        from umwayi import up
        return up.run(Path(args.root), args, say=lambda s: (out.write(s + "\n"), out.flush()),
                      warn=lambda s: sys.stderr.write(s + "\n"))
    except (UsageError, guidance.GuidanceError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_login(args, out) -> int:
    """W28, the login wizard. The same error handling as `umwayi agent`: 64 for usage and config, 2 for anything else,
    never 1."""
    try:
        return loginwizard.run(Path(args.root), _today, args.agents, out=out, stdin=sys.stdin)
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: login: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_agent(args, out) -> int:
    """Layer 10. Its own error handling: 64 for usage and config, 2 for anything else, never 1."""
    try:
        if args.agent_command == "validate":
            return _cmd_helper(agents.validate_file(Path(args.root), args.agents), out)
        if args.agent_command == "list":
            return _cmd_helper(agents.list_agents(Path(args.root), args.agents), out)
        if args.agent_command == "run":
            if args.source not in (None, "-"):
                raise UsageError("agent run: the only word allowed after the name is - (read the prompt from stdin)")
            prompt = agents.read_prompt(args.prompt, args.prompt_file, args.source == "-", sys.stdin.buffer)
            if args.run_id is not None:
                if not re.fullmatch(r"[0-9a-f]{16}", args.run_id):
                    raise UsageError("agent run: --run-id must be 16 hex digits. Nothing was started.")
                # this process and the hooks it starts name the id in their entries
                os.environ[logbook.SUPERVISED_RUN] = logbook.supervised_value(args.root, args.run_id)
            return _cmd_helper(agents.run_agent(Path(args.root), args.name, prompt, _today, args.agents,
                                                cap_uu=args.cap_uu, model=args.model, effort=args.effort,
                                                workdir=args.workdir, scope_file=args.scope_file), out)
        if args.agent_command == "chat":
            return _cmd_helper(agents.chat_agent(Path(args.root), args.name, _today, args.agents, out), out)
        if args.agent_command == "probe":
            from umwayi import routeprobe
            if getattr(args, "sweep", False):
                return _cmd_helper(routeprobe.sweep(Path(args.root), args.name, _today()), out)
            return _cmd_helper(routeprobe.probe(Path(args.root), args.name, _today()), out)
        if args.agent_command == "caps":
            from umwayi import helpercaps, routeprobe
            lines = []
            if getattr(args, "probe_design", None):
                got = routeprobe.design_probe(Path(args.root), args.probe_design, _today())
                lines += got.lines
                if got.code != 0:
                    return _cmd_helper(got, out)
            return _cmd_helper(routeprobe.Out(0, lines + helpercaps.report(Path(args.root))), out)
        if args.agent_command == "login":
            return _cmd_helper(agents.login_agent(Path(args.root), args.name, _today, args.agents), out)
        return _cmd_helper(agents.check_agent(Path(args.root), args.name, args.agents,
                                                 workdir=args.workdir), out)
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: agent: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}. Nothing was started.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_panel(args, out) -> int:
    """G-0631: `panel backups` lists, `panel revert ID` puts a backup back. Owner commands; 0, or 2 when a revert is refused."""
    from umwayi import panelbackup
    root = Path(args.root)
    if args.panel_command == "backups":
        rows = panelbackup.listing(root)
        out.write("\n".join(f"{r['id']}  {r['time']}  {r['kind']}  {r['ref']}  files {r['files']}  {r['why']}" for r in rows)
                  + ("\n" if rows else "No panel backups.\n"))
        return 0
    try:
        done = panelbackup.revert(root, args.backup_id)
    except panelbackup.BackupError as e:
        sys.stderr.write(f"umwayi: panel revert: {e}\n")
        return EXIT_CRASH
    out.write(f"Put back {len(done)} file(s): {', '.join(done) if done else 'none'}.\n")
    return 0


def _cmd_budget(args, out) -> int:
    """The budget governor. Its own error handling: 64 for usage and config, 2 for anything else, never 1."""
    root = Path(args.root)
    try:
        cmd = args.budget_command
        if cmd == "validate":
            code, lines = units.validate(root, _today())
        elif cmd == "status":
            code, lines = budget.status(root, args.date or _today(), _today())
        elif cmd == "calibrate":
            code, lines = budget.calibrate(root, _today())
        else:
            code, lines = budget.settle_lost(root, args.date or _today(), args.by)
        out.write("\n".join(lines) + "\n")
        return code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: budget: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}. Nothing was started.\n")
        except Exception:
            pass
        return EXIT_CRASH


def _cmd_view(args, out) -> int:
    """Layer 12. Its own error handling: 0, 1 (the tamper check, from view.snapshot), 2 or 64, never 3."""
    try:
        code, lines = view.snapshot(Path(args.root), args.out, args.date or _today())
        out.write("\n".join(lines) + "\n")
        return code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except OSError as e:
        if e.errno == errno.ENAMETOOLONG:
            sys.stderr.write("umwayi: error: a path is longer than this system allows. Nothing was changed.\n")
            return EXIT_USAGE
        return _crashed(e)
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_feedback_send(args, out) -> int:
    """W29. `umwayi feedback send`. Its own error handling: 0, 2 or 64, never 1 or 3."""
    try:
        import time
        from umwayi import feedbacksend
        return feedbacksend.send(Path(args.root), args.note, args.note_file, args.out, today=_today(), now=int(time.time()),
                             say=lambda s: (out.write(s + "\n"), out.flush()), warn=lambda s: sys.stderr.write(s + "\n"))
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError:
        sys.stderr.write(feedback.REFUSED + "\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_feedback_channel(args, out) -> int:
    """M1g. `umwayi feedback inbox` and `ack`. Exit 0, 2 (the logbook did not pass its check) or 64, never 1 or 3."""
    try:
        if args.feedback_command == "inbox":
            lines = channel.inbox_lines(channel.read(args.folder), args.me, channel.acked(args.root, args.me))
        else:
            lines = channel.ack(args.root, args.folder, args.id, args.me, args.date or _today())
        out.write("\n".join(lines) + "\n")
        return 0
    except (UsageError, ConfigError) as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError:
        sys.stderr.write(feedback.REFUSED + "\n")
        return EXIT_CRASH


def _cmd_feedback(args, out) -> int:
    """W33. `umwayi feedback export`. Its own error handling: 0, 2 or 64, never 1 or 3. A logbook that does not pass its
    check is 2 and no summary."""
    try:
        r = feedback.export(Path(args.root))
        (out if r.code == 0 else sys.stderr).write("\n".join(r.lines) + "\n")
        return r.code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError:
        sys.stderr.write(feedback.REFUSED + "\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_serve(args, out) -> int:
    """W6. `umwayi serve`: 0 stopped, 1 the logbook failed its tamper check (nothing started), 2, 64; never 3."""
    try:
        from umwayi import serve  # here, not at the top: the network modules are loaded only when a server starts
        return serve.run(Path(args.root), args.port, args.page, out, sys.stderr)
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_goal_docs(args, out) -> int:
    """W9.9. `umwayi goal docs build|check`. Its own error handling: 0, 2 or 64, never 1 or 3. A refusal is 2."""
    try:
        run = goaldocs.build if args.docs_command == "build" else goaldocs.check
        r = run(Path(args.root))
        (out if r.code == 0 else sys.stderr).write("\n".join(r.lines) + "\n")
        return r.code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


GOAL_COMMANDS = (
    "start",
    "next",
    "show",
    "approve",
    "accept-plan",
    "run",
    "loop",
    "status",
    "answer",
    "merged",
    "stop",
    "report",
    "map",
    "publish",
    "fix",
    "sync",
)


def _cmd_goal(args, out) -> int:
    """W9.8. The goal commands, in umwayi/goal.py (imported here, so the other commands load nothing of it). Its own
    error handling: 0, 2, 3 or 64, never 1; a crash is 2 and prints no exception text."""
    try:
        from umwayi import goal
        ctx = goal.make_ctx(args.root, out=lambda s: out.write(s + "\n"))
        return goal.dispatch(ctx, args)
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_goal_guard(args, out) -> int:
    """W19.1. `umwayi goal guard [TASKFILE]`. Its own error handling: 0 Yes, 3 Ask me first, 64 a bad guidance.yaml,
    2 any unexpected error; never 1."""
    try:
        r = guidance.guard(Path(args.root), args.task_file)
        (out if r.code == 0 else sys.stderr).write("\n".join(r.lines) + "\n")
        return r.code
    except guidance.AskFirst as e:
        sys.stderr.write(f"Ask me first: {e}\n")
        return 3
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_guidance(args, out) -> int:
    """W19.1. `umwayi guidance list|verify`. 0 done, 3 Ask me first (a hub mismatch, a missing file or a changed
    source), 64 a bad guidance.yaml or wrong use, 2 any unexpected error; never 1."""
    try:
        if args.guidance_command == "verify":
            r = guidance.verify_hub(Path(args.root), args.hub)
        else:
            r = guidance.listing(Path(args.root), args.hub)
        (out if r.code == 0 else sys.stderr).write("\n".join(r.lines) + "\n")
        return r.code
    except guidance.AskFirst as e:
        sys.stderr.write(f"Ask me first: {e}\n")
        return 3
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_concerns(args, out) -> int:
    """W19. `umwayi concerns check PATH`. Its own error handling: 0, 2 or 64, never 1 or 3. A failure is 2."""
    try:
        failures = concerns.check_file(Path(args.path), Path(args.root))
        if failures:
            sys.stderr.write("\n".join(failures) + "\n")
            return EXIT_CRASH
        out.write(f"Yes: the concerns record has one well formed row for each of the {len(concerns.CONCEPTS)} "
                  "concepts. This checks the form only, not whether the answers are true.\n")
        return 0
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_routing(args, out) -> int:
    """W19 part 3b. `umwayi routing check PATH`. Its own error handling: 0, 2 or 64, never 1 or 3."""
    try:
        today = date.fromisoformat(args.date or _today())
        failures = routing.check_file(Path(args.path), today)
        if failures:
            sys.stderr.write("\n".join(failures) + "\n")
            return EXIT_CRASH
        out.write("Yes: the file is a well formed routing table or task log. This checks the form only, not whether "
                  "it is true. The owner chooses the model.\n")
        return 0
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_stalls(args, out) -> int:
    """W19 part 5. `umwayi stalls check EVENTS.json`. Its own error handling: 0, 2, 3 or 64, never 1. It reads one
    file and writes nothing but the report; it never prints text from the file."""
    try:
        findings = stalls.check_file(Path(args.path), stalls.utc_now())
        if findings:
            out.write("".join(f.line + "\n" for f in findings))
            return 3
        out.write("Nothing found.\n")
        return 0
    except stalls.Malformed as e:
        sys.stderr.write(f"umwayi: the events file was not accepted: {e}. Exit {EXIT_CRASH}.\n")
        return EXIT_CRASH
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _is_terminal(out) -> bool:
    try:
        return bool(out.isatty())
    except Exception:
        return False


def _cmd_serve_token(args, out) -> int:
    """W6.R4. Its own error handling: 0, 1 (refused), 2 or 64, never 3. The token is written only to a terminal."""
    root = Path(args.root)
    try:
        cmd = args.token_command
        if cmd == "create":
            r = servetoken.create(root, args.days, _today(), _is_terminal(out))
        elif cmd == "rotate":
            r = servetoken.rotate(root, args.days, _today(), _is_terminal(out))
        elif cmd == "revoke":
            r = servetoken.revoke(root, _today())
        else:
            r = servetoken.status(root, _today())
        (out if r.code == 0 else sys.stderr).write("\n".join(r.lines) + "\n")
        return r.code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_ERROR
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_autonomy(args, out) -> int:
    """Layer 13. status and validate change nothing: 0, 2 or 64, never 1."""
    try:
        if args.autonomy_command == "status":
            code, lines = autonomy.status(Path(args.root), args.cls, args.date or _today())
        else:
            code, lines = autonomy.validate(Path(args.root))
        out.write("\n".join(lines) + "\n")
        return code
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e)


def _cmd_schedule(args, out) -> int:
    """Layer 11. Its own error handling: 64 for usage and config, 2 for anything else, never 1 (11.R6)."""
    root = Path(args.root)
    try:
        cmd = args.schedule_command
        if cmd == "validate":
            return _cmd_helper(schedule.validate_file(root, args.file), out)
        if cmd == "show":
            return _cmd_helper(schedule.show(root, args.name, args.cron, args.file), out)
        if cmd == "check":
            return _cmd_helper(schedule.check(root, args.name, args.file), out)
        if cmd == "install":
            return _cmd_helper(schedule.install(root, args.name, args.date or _today(), args.approved_by, args.file),
                               out)
        return _cmd_helper(schedule.remove(root, args.name, args.date or _today(), args.file), out)
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_CRASH
    except (Exception, KeyboardInterrupt) as e:
        try:
            sys.stderr.write(f"umwayi: schedule: stopped by an unexpected error ({type(e).__name__}). "
                             f"Exit {EXIT_CRASH}. Nothing was started.\n")
        except Exception:
            pass
        return EXIT_CRASH


def main(argv: list[str] | None = None, out=None) -> int:
    out = out or sys.stdout
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else EXIT_USAGE
    _RUN_NOW["argv"], _RUN_NOW["root"] = (list(argv) if argv is not None else None), args.root
    try:
        if args.command == "check":
            return _cmd_check(args, out)
        if args.command == "rules" and getattr(args, "rules_command", None):
            return _cmd_rules(args, out)
        if args.command == "agent" and getattr(args, "agent_command", None):
            return _cmd_agent(args, out)
        if args.command == "enforce" and getattr(args, "enforce_command", None):
            return _cmd_enforce(args, out)
        if args.command == "login":
            return _cmd_login(args, out)
        if args.command == "up":
            return _cmd_up(args, out)
        if args.command == "schedule" and getattr(args, "schedule_command", None):
            return _cmd_schedule(args, out)
        if args.command == "panel" and getattr(args, "panel_command", None):
            return _cmd_panel(args, out)
        if args.command == "budget" and getattr(args, "budget_command", None):
            return _cmd_budget(args, out)
        if args.command == "view" and getattr(args, "view_command", None) == "snapshot":
            return _cmd_view(args, out)
        if args.command == "feedback" and getattr(args, "feedback_command", None) in ("inbox", "ack"):
            return _cmd_feedback_channel(args, out)
        if args.command == "feedback" and getattr(args, "feedback_command", None) == "export":
            return _cmd_feedback(args, out)
        if args.command == "feedback" and getattr(args, "feedback_command", None) == "send":
            return _cmd_feedback_send(args, out)
        if args.command == "queue" and getattr(args, "queue_command", None):
            return _cmd_queue(args, out)
        if args.command == "stories" and getattr(args, "stories_command", None):
            return _cmd_stories(args, out)
        if args.command == "pr" and getattr(args, "pr_command", None) == "queue" and getattr(args, "pr_queue_command", None):
            return _cmd_pr_queue(args, out)
        if args.command == "provenance" and getattr(args, "provenance_command", None) == "sign":
            return _cmd_provenance_sign(args, out)
        if args.command == "verify":
            return _cmd_verify(args, out)
        if args.command == "autonomy" and getattr(args, "autonomy_command", None) == "record":
            e = autonomy.record(Path(args.root), args.cls, args.outcome, args.by, args.ref, args.date or _today())
            out.write(f"Recorded {e.added.split(' recorded by ')[0]}.\n"
                      "Nothing was moved. The score is computed when a check runs.\n")
            return 0
        if args.command == "autonomy" and getattr(args, "autonomy_command", None) in ("status", "validate"):
            return _cmd_autonomy(args, out)
        if args.command == "serve" and getattr(args, "serve_command", None) == "token":
            if getattr(args, "token_command", None):
                return _cmd_serve_token(args, out)
        elif args.command == "serve" and not getattr(args, "serve_command", None):
            return _cmd_serve(args, out)
        if args.command == "goal" and getattr(args, "goal_command", None) == "docs" \
                and getattr(args, "docs_command", None):
            return _cmd_goal_docs(args, out)
        if args.command == "concerns" and getattr(args, "concerns_command", None) == "check":
            return _cmd_concerns(args, out)
        if args.command == "routing" and getattr(args, "routing_command", None) == "check":
            return _cmd_routing(args, out)
        if args.command == "stalls" and getattr(args, "stalls_command", None) == "check":
            return _cmd_stalls(args, out)
        if args.command == "guidance" and getattr(args, "guidance_command", None):
            return _cmd_guidance(args, out)
        if args.command == "goal" and getattr(args, "goal_command", None) == "guard":
            return _cmd_goal_guard(args, out)
        if args.command == "goal" and getattr(args, "goal_command", None) in GOAL_COMMANDS:
            return _cmd_goal(args, out)
        if args.command == "petition":
            r = petition.petition(Path(args.root), args.rule_id, args.helper, args.reason, args.date or _today())
            out.write("\n".join(petition.render(r)) + "\n")
            return 0
        if args.command == "amend" and getattr(args, "amend_command", None):
            return _cmd_amend(args, out)
        if args.command == "scan" and getattr(args, "scan_command", None):
            return _cmd_scan(args, out)
        if args.command == "map" and getattr(args, "map_command", None):
            return _cmd_map(args, out)
        if args.command == "tree" and getattr(args, "tree_command", None):
            return _cmd_tree(args, out)
        if args.command == "project" and getattr(args, "project_command", None):
            return _cmd_project(args, out)
        if args.command == "decision" and getattr(args, "decision_command", None) == "reopen":
            r = decisions.reopen(Path(args.root), args.target, args.reason, args.by, args.date or _today())
            out.write("\n".join(decisions.render(r)) + "\n")
            return 0
        if args.command == "workflow" and getattr(args, "workflow_command", None) == "validate":
            return _cmd_helper(workflow.validate_file(Path(args.root), args.name), out)
        if args.command == "workflow" and getattr(args, "workflow_command", None) == "run":
            return _cmd_helper(workflow.run(Path(args.root), args.name, args.date or _today()), out)
        if args.command == "kill" and getattr(args, "kill_command", None) == "on":
            return _cmd_helper(kill.turn_on(Path(args.root), args.date or _today(), args.reason), out)
        if args.command == "kill" and getattr(args, "kill_command", None) == "off":
            return _cmd_helper(kill.turn_off(Path(args.root), args.date or _today()), out)
        if args.command == "kill" and getattr(args, "kill_command", None) == "status":
            return _cmd_helper(kill.status(Path(args.root)), out)
        if args.command == "steward":
            return _cmd_helper(steward.run(Path(args.root), args.date or _today(), args.waiting_days), out)
        if args.command == "social" and getattr(args, "social_command", None) == "draft":
            return _cmd_helper(social.draft(Path(args.root), args.article, args.date or _today()), out)
        if args.command == "run":
            return _cmd_run(args, out)
        if args.command == "report":
            return _cmd_report(args, out)
        if args.command == "publish-draft":
            return _cmd_publish(args, out)
        if args.command == "logbook" and getattr(args, "logbook_command", None):
            return _cmd_logbook(args, out)
        if args.command == "archive" and getattr(args, "archive_command", None):
            return _cmd_archive(args, out)
        if args.command == "memory" and getattr(args, "memory_command", None) == "bundle":
            return _cmd_memory_bundle(args, out)
    except UsageError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return EXIT_USAGE
    except UmwayiError as e:
        sys.stderr.write(f"umwayi: {e}\n")
        return EXIT_ERROR
    except OSError as e:
        if e.errno != errno.ENAMETOOLONG:
            return _crashed(e, argv, args.root)
        # S.2: a path argument longer than the system allows is a usage error, not a crash; the path is not printed
        sys.stderr.write("umwayi: error: a path is longer than this system allows. Nothing was changed.\n")
        return EXIT_USAGE
    except (Exception, KeyboardInterrupt) as e:
        return _crashed(e, argv, args.root)
    parser.print_usage(sys.stderr)
    return EXIT_USAGE


_RUN_NOW: dict = {"argv": None, "root": None}  # Q-1784: what main() was called with, for a crash raised inside a command handler
_CRASH_WORD = re.compile(r"^[a-z][a-z-]{0,20}$")


def _crash_words(argv) -> str:
    """Q-1784: the first two command words, for the crash line. Only plain lower case words; `--root` and its value are skipped;
    a path, an id, a note or any other value is never printed."""
    items = list(sys.argv[1:] if argv is None else argv)
    words, skip = [], False
    for a in items:
        if skip:
            skip = False
            continue
        if a == "--root":
            skip = True
            continue
        if isinstance(a, str) and a.startswith("-"):
            continue
        words.append(a)
    return " ".join(w for w in words[:2] if isinstance(w, str) and _CRASH_WORD.match(w))


def _crash_frames(e: BaseException):
    """(basename, line, function, inside) for each frame of the traceback; `inside` is true for a file of the umwayi or deploy package."""
    here = Path(__file__).resolve().parent
    pkgs = (here, here.parent / "deploy")
    out = []
    for fs in traceback.extract_tb(e.__traceback__):
        try:
            inside = any(Path(fs.filename).resolve().is_relative_to(p) for p in pkgs)
        except (OSError, ValueError):
            inside = False
        out.append((os.path.basename(fs.filename), fs.lineno, fs.name, inside))
    return out


def _crash_file(e: BaseException, frames, root) -> str:
    """Q-1784: the traceback of a crash, frames only (no message, no source line, no local), each line through the secret filter of
    scribe.clean_line, in `.umwayi/crashes/<UTC>-<pid>.txt` (mode 0600). Returns the relative name, or "" when nothing was written."""
    from datetime import datetime, timezone

    from umwayi import scribe
    base = Path(root)
    if not base.is_dir():
        return ""
    now = datetime.now(timezone.utc)
    rel = f".umwayi/crashes/{now.strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}.txt"
    lines = [f"crash {now.strftime('%Y-%m-%dT%H:%M:%SZ')} pid {os.getpid()} {type(e).__name__}"]
    for name, no, func, _inside in frames:
        lines.append(scribe.clean_line(f"{name}:{no} {func}") or "(frame hidden by the secret filter)")
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    return rel


def _crashed(e: BaseException, argv=None, root=None) -> int:
    """An unexpected error: exit 2, like No. Never print the message: it may hold file content or a secret. Q-1784: the line names
    the type, the innermost frame in the umwayi or deploy package (file name, line, function) and the command words, so the crash
    can be found; the full frames go to a private file under the root."""
    try:
        argv = _RUN_NOW["argv"] if argv is None else argv
        root = _RUN_NOW["root"] if root is None else root
        frames = _crash_frames(e)
        inner = [f for f in frames if f[3]]
        where = f" in {inner[-1][0]}:{inner[-1][1]} {inner[-1][2]}" if inner else ""
        words = _crash_words(argv)
        cmd = f" while running {words}" if words else ""
        note = ""
        if root is not None:
            try:
                rel = _crash_file(e, frames, root)
                note = f" Frames saved in {rel}." if rel else ""
            except Exception:
                note = ""
        sys.stderr.write(
            f"umwayi: stopped by an unexpected error ({type(e).__name__}){where}{cmd}. Exit {EXIT_CRASH}.{note} "
            "Check 'umwayi logbook verify' and the files this command works on.\n"
        )
    except Exception:
        try:
            sys.stderr.write(f"umwayi: stopped by an unexpected error ({type(e).__name__}). Exit {EXIT_CRASH}.\n")
        except Exception:
            pass
    return EXIT_CRASH


if __name__ == "__main__":
    sys.exit(main())
