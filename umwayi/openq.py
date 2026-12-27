"""G-0712b (owner order 2026-12-26): open questions for the owner files.

Some stuck tasks and gaps can only be fixed by a change to a file the owner keeps: queue.md, rules.yaml, agents.yaml, units.yaml,
autonomy.yaml, guidance.yaml, credits.yaml, jobs.yaml, main-goal.md, .github/* and deploy/projects.json. The panel may not write them
and no vote may change them (`umwayi/amend.py` never shapes them, `umwayi/panel.py` never gives them an owner file class). Until now such a need
was a plan wait or a loose note. This module files ONE open question for each proposed change and lets everything run with the file as it is.

It reuses what exists, it builds no new queue kind and no new command:
  * the row is a queue row of kind `decision` whose title ends in `?` (`taskqueue.is_ask_title`), added with `taskqueue.add_once`, so an open
    row of the same title is not added twice and a No that stands (`taskqueue.kept_no`) keeps the same question from coming back;
  * the title carries a key made of the file and the exact change, so the same file and change is one question for ever;
  * the recommendation carries the word `owner-file-change`, which `queuedecide.NEVER` keeps with the owner, in shadow mode too (it is not
    in `shadowresolve.SOFT_QUEUE_WORDS`): the panel may log a recommendation and never answers the row;
  * the owner answers with the existing `umwayi queue answer ID Yes` (agree) or `umwayi queue answer ID No --revisit-if ...` (disagree);
  * the detail (what, why, options, the research ids, the risk, the recommended option, the old and new text) is written to
    `.umwayi/open-questions/KEY.md`; research is mandatory: the ids must exist in the research store (`umwayi/research.py`).
G-0714b (owner 2026-12-27): an owner file may change only when the panel AND the owner both allow it. The panel judges the write necessary, files this
question (`file_question`), and writes only after the owner's Yes (`approval`, `approved_files`); the write then closes the row (`consume`). Until
the Yes nothing is written and everything keeps running. Without a panel write the owner applies an agreed change the way the owner always did.
Pure: no network, no subprocess, no clock (callers pass `today`)."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from umwayi import fsutil, research, taskqueue
from umwayi.errors import UsageError

WORD = "owner-file-change"
DIR = ".umwayi/open-questions"
OWNER_FILES = ("queue.md", "rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
               "main-goal.md", "deploy/projects.json")
OWNER_PREFIX = ".github/"
NEVER_FILES = ("umwayi/panel.py", "umwayi/amend.py")  # code, never an owner file here: a proposal naming them is refused
HEADING = "Open questions for you (owner files)"
KEEPS_RUNNING = "Everything keeps running with the file as it is until you decide."
MAX_FIELD = 600
MAX_CHANGE = 4000  # G-0714b: the old and the new text of a change (a rule block is longer than a field)
MAX_WHAT = 160
_ISSUE = re.compile(r"(?:Q-[A-Z]?\d{4,}|E\d{1,3}-\d{1,3}|A-\d{4,}|G-[A-Z]?\d{4,}(?: task T-\d{2})?)")
_KEY = re.compile(r"[0-9a-f]{8}")
_TITLE = re.compile(r"Change (\S{1,80}) \(([0-9a-f]{8})\), do you agree\?")
_YES = re.compile(r"(?i)(?:yes|agree|accept)\b.*")


def is_owner_file(path) -> bool:
    """True for a path that is an owner file by name (a plain, relative, forward slash path)."""
    p = path.strip() if isinstance(path, str) else ""
    if not p or p.startswith("/") or ".." in p.split("/") or "\\" in p or p in NEVER_FILES:
        return False
    return p in OWNER_FILES or (p.startswith(OWNER_PREFIX) and len(p) > len(OWNER_PREFIX))


def key(path: str, old: str, new: str) -> str:
    """The same file and the same exact change always give the same 8 hex characters."""
    return hashlib.sha256(f"{path}\n{old}\n{new}".encode("utf-8")).hexdigest()[:8]


def title(path: str, k: str) -> str:
    return f"Change {path} ({k}), do you agree?"


def detail_path(root, k: str) -> Path:
    return Path(root) / DIR / f"{k}.md"


def _field(value, what: str, limit: int = MAX_FIELD, required: bool = True) -> str:
    v = value.strip() if isinstance(value, str) else ""
    if (required and not v) or len(v) > limit or "\x00" in v or research._secret(v):
        raise UsageError(f"open question: {what} must be plain text of 1 to {limit} characters and hold no secret. Nothing was filed.")
    return v


def research_topic(path: str, issue: str) -> str:
    """The topic a research pass uses for the proposal (the words are fixed, so the topic match is stable)."""
    return f"owner file change {path} {issue}"


def file_question(root, path: str, old: str, new: str, issue: str, evidence: str, why: str, options: str, risk: str, recommended: str,
                  sources, today: str, environ=None):
    """File ONE open question and return (row, added). Refused with UsageError: a file that is not an owner file, an issue that is no
    queue row, E-number or goal, a missing field, and (research is mandatory) a source id the research store does not hold.
    `old` and `new` are the exact text (or, for a key and value, the key and the value); `new` may be empty for a removal."""
    if not is_owner_file(path):
        raise UsageError("open question: the file is not an owner file, so nothing is filed. Nothing was filed.")
    if not isinstance(issue, str) or not _ISSUE.fullmatch(issue.strip()):
        raise UsageError("open question: the issue is a queue row (Q-0001), an E-number (E36-19) or a goal (G-0001 task T-01). Nothing was filed.")
    issue = issue.strip()
    ids = [s.strip() for s in (sources or ()) if isinstance(s, str) and s.strip()]
    if research.enabled(os.environ if environ is None else environ):
        if not ids or any(not research.ID_RE.fullmatch(i) for i in ids) or research.missing_ids(root, ids):
            raise UsageError("open question: research is mandatory. Name the ids of stored research (R-0001) that the recommendation rests on. "
                             "Nothing was filed.")
    old_t = _field(old, "the old text", MAX_CHANGE, required=False)
    new_t = _field(new, "the new text", MAX_CHANGE, required=False)
    if not old_t and not new_t:
        raise UsageError("open question: name the old text or the new text of the change. Nothing was filed.")
    fields = {"Issue that needs it": issue, "Evidence": _field(evidence, "the evidence"), "Why": _field(why, "the why"),
              "Options": _field(options, "the options"), "Risk": _field(risk, "the risk"),
              "Recommended option": _field(recommended, "the recommended option")}
    k = key(path, old_t, new_t)
    body = [f"# Open question {k}: change {path}", "", f"{KEEPS_RUNNING}", "", f"File: {path}", f"Old text or key: {old_t or '(none)'}",
            f"New text or value: {new_t or '(removed)'}"]
    body += [f"{name}: {text}" for name, text in fields.items()]
    body += [f"Research ids: {', '.join(ids) if ids else 'none possible (research is switched off)'}", "",
             "Agree: `umwayi queue answer ID Yes`, then apply the change in the file yourself. The panel and the builders never write it.",
             "Disagree: `umwayi queue answer ID No --revisit-if none`. The reason is kept and the panel does not file this change again.", ""]
    folder = Path(root) / DIR
    folder.mkdir(parents=True, exist_ok=True)
    fsutil.atomic_write(detail_path(root, k), ("\n".join(body)).encode("utf-8"), mode=0o600)
    short = fields["Recommended option"][:MAX_WHAT]
    rec = f"{WORD}: {short} Detail: {DIR}/{k}.md. {KEEPS_RUNNING} Answer Yes to agree or No to disagree."
    return taskqueue.add_once(root, "decision", title(path, k), rec[:taskqueue.MAX_RECOMMENDATION], today)


def open_rows(root) -> list:
    """The open decision rows of this kind, oldest first. Reads only; a queue that cannot be read gives none."""
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if WORD in r.recommendation and _TITLE.fullmatch(r.title)]


def count(root) -> int:
    return len(open_rows(root))


def agreed_rows(root) -> list:
    """The answered rows of this kind that the owner agreed to. The owner applies them; the panel never does."""
    try:
        rows = taskqueue.list_rows(Path(root), status="answered", kind="decision")
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if WORD in r.recommendation and _TITLE.fullmatch(r.title) and _YES.fullmatch(r.answer.strip())]


def lines(root) -> list:
    """Fixed lines for the owner flow: the heading with the count, then one line for each open question. Empty when none is open."""
    rows = open_rows(root)
    if not rows:
        return []
    out = [f"{HEADING}: {len(rows)}. {KEEPS_RUNNING}"]
    for r in rows:
        m = _TITLE.fullmatch(r.title)
        out.append(f"  {r.id} {m.group(1)}: read {DIR}/{m.group(2)}.md, answer with `umwayi queue answer {r.id} Yes` or `... No`.")
    return out


def end_line(root) -> str:
    """`Open questions: N` for the slice end, only when N is above 0."""
    n = count(root)
    return f"Open questions: {n}" if n > 0 else ""


def approval(root, path: str, k: str = ""):
    """G-0714b (owner 2026-12-27): the answered Yes row of this kind for the file (and, with `k`, the exact change key), or None. This is the
    owner approval row that a panel write of an owner file needs. A closed row (already used) is not one. Never raises."""
    for r in agreed_rows(root):
        m = _TITLE.fullmatch(r.title)
        if m and m.group(1) == path and (not k or m.group(2) == k):
            return r
    return None


def approved_files(root) -> tuple:
    """The owner files that have an unused Yes row. Reads only."""
    out = []
    for r in agreed_rows(root):
        m = _TITLE.fullmatch(r.title)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return tuple(out)


def consume(root, row, today: str, reason: str) -> None:
    """Close an approval row after the panel wrote the file, so one Yes covers one write. Never raises."""
    try:
        taskqueue.close(Path(root), row.id, today, reason[:200])
    except Exception:  # noqa: BLE001
        pass


def consume_files(root, paths, today: str, reason: str) -> list:
    """Close the approval rows of the owner files in `paths` after a panel merge. The ids closed."""
    done = []
    for p in dict.fromkeys(x for x in (paths or ()) if isinstance(x, str)):
        row = approval(root, p)
        if row is not None:
            consume(root, row, today, reason)
            done.append(row.id)
    return done


ASK_SOURCE = "https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/"
# G-0715f (guide G-0408 point 2): the sentence below is a verbatim quote, fetched from ASK_SOURCE on 2026-12-27 (section "Admission control phases").
# The umwayi gloss that used to follow it was ours, not the page's, and is no longer stored as part of the excerpt.
ASK_EXCERPT = ("If any of the controllers in either phase reject the request, the entire request is rejected immediately and an error is returned "
               "to the end-user.")


def file_ask_ended(root, goal: str, task: str, reason, today: str, environ=None):
    """G-0714b (Q-1625, owner 2026-12-27): an ask ended on `deadline_passed`. ONE open question for the owner (cause, recommendation: keep the
    denial) is filed. It never approves anything and never writes an owner file. Returns the row or None; never raises."""
    try:
        issue = f"{goal} task {task}"
        topic = research_topic("rules.yaml", issue)
        env = os.environ if environ is None else environ
        if research.enabled(env) and not research.matching(root, topic, today):
            research.append(root, topic, ASK_SOURCE, ASK_EXCERPT, "umwayi", today)
        ids = [i["id"] for i in research.matching(root, topic, today)[-3:]]
        row, _added = file_question(
            root, "rules.yaml", f"(no rule answers the ask of {goal} task {task})", f"(a Yes rule for the action of the ask of {goal} task {task})",
            issue, f"The ask of {goal} task {task} (reason {reason}) got no answer in its time, was renewed at most once, and ended on deadline_passed.",
            "An ask that nobody answers is a denial; the task stopped and goal creation replans it from the gap row.",
            "Keep the denial (the task stays stopped), or add a Yes rule for the action so it would not ask again.",
            "A Yes rule that nobody read could let an unreviewed action through.",
            "Keep the denial. Answer No. Never approve on a timeout.", ids, today, environ=env)
        return row
    except Exception:  # noqa: BLE001  a question never changes the denial
        return None


WRITE_SOURCE = ASK_SOURCE


def file_write_ask(root, goal: str, task: str, path: str, today: str, environ=None, need=None):
    """G-0715h (Q-1638, owner 2026-12-27: an owner file changes only when the panel and the owner both allow it): a builder's `Ask me first` write of
    the owner file `path` (the plan of `goal` task `task` names it) is not answered by the panel on its own. ONE open question for the owner is
    filed, recommended Yes only after the owner reads it; the panel then writes after a backup and the write closes the row (`consume`). The same
    task and file is one question for ever (`file_question` keys it). Returns the row or None; never raises, a question never changes the wait.
    G-0716o (E42-02): `need` (one line, fixed words) names a call that no rule answers and that a builder was refused; the question then asks for that
    Yes rule and says no builder wrote the file."""
    try:
        if not is_owner_file(path):
            return None
        issue = f"{goal} task {task}"
        if isinstance(need, str) and need.strip():
            need = " ".join(need.split())[:200]
            topic = research_topic(path, issue)
            env = os.environ if environ is None else environ
            if research.enabled(env) and not research.matching(root, topic, today):
                research.append(root, topic, ASK_SOURCE, ASK_EXCERPT, "umwayi", today)
            ids = [i["id"] for i in research.matching(root, topic, today)[-3:]]
            row, _added = file_question(
                root, path, f"(the file as it is, before the Yes rule for {goal} task {task})", f"(the change: {need})", issue,
                f"A builder of {goal} task {task} was refused a call that no rule of its platform matches, so the default Ask me first applied and nobody answers it in shadow mode: {need}.",
                "A call with no rule asks every time; nobody answers in shadow mode, so each builder that makes it ends its try. The run swaps builders and goes on without it.",
                "Answer Yes and add the rule to the Mac copy of rules.yaml yourself. Answer No and the builders keep being told the allowed alternative (read, search and edit tools, one plain shell command per call).",
                "A Yes rule for a call that runs commands can let an unreviewed action through; a read only call is safe.",
                "Read what the call can do, then answer Yes only for a read only call. Nothing is added to rules.yaml in code.", ids, today, environ=env)
            return row
        topic = research_topic(path, issue)
        env = os.environ if environ is None else environ
        if research.enabled(env) and not research.matching(root, topic, today):
            research.append(root, topic, ASK_SOURCE, ASK_EXCERPT, "umwayi", today)
        ids = [i["id"] for i in research.matching(root, topic, today)[-3:]]
        row, _added = file_question(
            root, path, f"(the file as it is, before the write of {goal} task {task})", f"(the change that the plan of {goal} task {task} makes to {path})",
            issue, f"A builder of {goal} task {task} asked to write {path}. The rules answer Ask me first for an owner file; the task waits.",
            "An owner file changes only when the panel and the owner both allow it, never one alone.",
            "Answer Yes and the panel lets the write happen once, after a backup of the file. Answer No and the task stays as it is.",
            "A wrong change to an owner file steers the whole run; the backup (`umwayi panel revert`) puts the old file back.",
            "Read the change in the task plan, then answer Yes only when you agree with it.", ids, today, environ=env)
        return row
    except Exception:  # noqa: BLE001
        return None
