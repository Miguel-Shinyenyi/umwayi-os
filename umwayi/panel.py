"""The panel (G-0256, plan part B): one helper builds, two others judge, and only a split reaches the owner.

Nothing here merges, approves or answers anything. This module is the rules of the panel as pure functions, plus the one
question to the rules gate (`ask_merge`). Whoever uses them acts only on a Yes of that gate, and the gate answers Ask me
first until the owner writes a Yes rule for the action type `goal_merge` and a class.

  * the draw (`draw`): from a seed and three different agent names, one builder and two judges. The same seed gives the
    same roles. The builder is never a judge. The seed, the names and the roles go into one logbook entry before the
    task starts (`role_entry`).
  * a verdict (`parse_verdict`): one line `UMWAYI-VERDICT NONCE {"verdict": "accept"|"reject", "codes": [...], "line": "..."}`
    with reasons as fixed codes and one short line. A judge writes it before it sees the other's.
  * the vote (`decide`): both accept is `merge`; both reject is `fix` (a fix try for the builder, with the codes); a
    split is `again` once (each judge sees the other's codes), then `owner`.
  * what no vote can waive (`merge_problem`): CI green, no conflict, the task's checks passed, the logbook chain whole,
    three different agents.
  * what is never delegated (`never_delegated`): a change to a file the owner alone decides, by its path. Such a pull
    request always goes to the owner, whatever the judges say.
  * shadow mode (`shadow_row`, `may_turn_on`): the panel's result next to the owner's real decision. A class may be
    turned on only after 20 pull requests of that class where both agree and none needed a fix afterwards.

Standard library only. No helper output is kept: a verdict's line is cut, checked and never used as an instruction.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from umwayi import kill, logbook, openq, routeplatform, rules, shadowresolve, watched
from umwayi.rolerotation import take

SOURCE = "umwayi panel"
TAG = "UMWAYI-VERDICT"
ACCEPT, REJECT = "accept", "reject"
MERGE, FIX, AGAIN, OWNER = "merge", "fix", "again", "owner"
MAX_LINE = 200
MAX_VERDICT_BYTES = 2048
CODES = ("tests_missing", "tests_fail", "scope", "wrong_behaviour", "unsafe", "docs_missing", "unclear", "style",
         "not_the_goal", "ok")
CLASSES = ("docs", "tests", "code")
VOTE_CLASSES = CLASSES + ("plan", "answer")  # shadow rows are also kept for the votes on a plan and on an answer
ANSWER_REASONS = ("busy", "stale")  # the reasons of a task that needs the owner which the panel may answer: a retry
# Q-0317 (the owner's yes, 2026-12-13): the panel may also answer a task that waits with the reason `ask` because a rule
# said No to a command that only reads. The answer starts the task again and nothing else: the rule still says No, and
# rules.yaml stays the owner's. It is given once for a task; a second such wait goes to the owner. Only the fixed words
# of the block are read (`goalstate.block_words`): the action type, and for a shell call the first word of its command.
READ_TYPES = ("tool_read_file", "tool_grep_search", "tool_read", "tool_glob", "tool_grep")
SHELL_TYPES = ("tool_bash", "tool_powershell", "tool_execute_bash", "tool_execute_pwsh", "tool_shell")
READ_COMMANDS = ("ls", "cat", "head", "tail", "grep", "rg", "wc", "pwd", "stat", "file", "which", "tree", "diff", "cmp")


def read_only_block(blocked) -> bool:
    """True for the fixed words of a block where a rule said No to a read: a read tool, or a shell call whose command
    word is one of READ_COMMANDS. Anything else, and anything that is not those words, is False."""
    if not isinstance(blocked, dict) or blocked.get("answer") != "No":
        return False
    kind = blocked.get("type")
    return kind in READ_TYPES or (kind in SHELL_TYPES and blocked.get("command") in READ_COMMANDS)


NO_RULE_WRITE_TYPES = ("tool_write", "tool_edit", "tool_multiedit")


def no_rule_write(blocked) -> bool:
    """G-0620 (the owner in chat, 2026-12-25): True for the fixed words of a block where NO rule matched (`rule` is `none`) and the
    answer was Ask me first, on a write or edit. A guard file, a secret file and an owner command each have a No rule, so a block with
    a rule id never reaches here: `none` means no guard rule matched either. Anything else is False."""
    return (isinstance(blocked, dict) and blocked.get("rule") == "none" and blocked.get("answer") == "Ask me first"
            and blocked.get("type") in NO_RULE_WRITE_TYPES)


def owner_why(reason, blocked=None, earlier=0, tester_passed=False) -> str:
    """G-0610: one fixed plain phrase of why `may_answer` left a wait to the owner, from the same fields it reads. Names only."""
    if reason == "ask":
        if earlier:
            return "a second wait of this kind"
        if isinstance(blocked, dict) and blocked.get("answer") == "No":
            return "a rule blocks a tool that is not a read"
        if owner_path_block(blocked):
            return "a write of an owner file waits for the owner's Yes row"  # G-0715h (Q-1638)
        return "a rule asks the owner"
    if reason == "unclear":
        return "a second wait of this kind" if earlier else ("the tester did not pass" if not tester_passed else "the owner decides")
    if reason == "fix_cap":
        return "the fix cap is reached"
    if reason == "leftover":
        return "work is left over"
    return "the owner decides"


PLAIN_REASON = "leftover"  # the owner, 2026-12-14 (fewer asks): a leftover wait with nothing in the way is a retry too


def owner_path_block(blocked) -> bool:
    """G-0631: the fixed words of a block where no rule matched but the write named a path of the never list (`rules.names_owner_path`)."""
    return (isinstance(blocked, dict) and blocked.get("rule") == "owner-path" and blocked.get("answer") == "Ask me first"
            and blocked.get("type") in NO_RULE_WRITE_TYPES)


def may_answer(reason, blocked=None, earlier=0, plain=False, tester_passed=False, swap=False, unanimous=False, shadow=False, retest=False,
               owner_ok=False) -> bool:
    """May the panel answer a task that needs the owner? A retry (busy, stale) as before; once for a task, an
    `ask` whose block is `read_only_block`; and, once for a task, a `leftover` wait that is `plain`: the caller looked
    and nothing is left over but the task's own branch (`panelstep.plain_leftover`), so a yes only starts the task again
    where its work is; and, once for a task, an `unclear` wait whose recorded tester verdicts all passed
    (`panelstep.tester_all_passed`), so a yes only answers a result the tester already passed. `earlier`: how many
    votes on an answer this task already had. A second such wait goes to the owner: a task that stops the same way
    twice needs a person. G-0437: and, once for a task, a `fix_cap` wait when `swap` is True: the caller found that the last tries
    ended in a helper fault and that another builder can go on (`needsyou.infra_failure`, `needsyou.next_builder`).
    G-0620 (the owner in chat, 2026-12-25): an `unclear` wait with a passed tester is also answered on a later wait when
    `unanimous` (both judges said accept), and, once for a task, an `ask` wait is answered when `no_rule_write(blocked)`.
    G-0631 (the owner in chat, 2026-12-25): in shadow mode (`shadow` True) an owner path block is answered too, after a backup
    (`panelbackup`). A block with the answer No (a rule) is never answered here, in shadow mode or not.
    G-0653: in shadow mode an `unclear` wait is also answered once (`earlier` 0) when `retest`: the caller found every recorded check unclear and
    another tester on another route (`needsyou.next_tester`); the yes starts the task again with that tester.
    G-0715h (Q-1638, the owner 2026-12-27: an owner file changes only when the panel and the owner both allow it): an owner path block is answered in
    shadow mode only with `owner_ok` True, which the caller sets when every owner file the task's plan names holds an owner approval row
    (`openq.approved_files`) or the plan names none (`panelstep.owner_write_ok`). Without it the wait stays until the owner's Yes row.
    This is a guard file."""
    if reason == "fix_cap":
        return swap is True and earlier == 0
    if reason == PLAIN_REASON:
        return plain is True and earlier == 0
    if reason == "unclear":
        return ((tester_passed is True and (earlier == 0 or unanimous is True)) or (shadow is True and shadowresolve.unclear_ok(earlier, unanimous))  # G-0646
                or (shadow is True and retest is True and earlier == 0))  # G-0653
    return reason in ANSWER_REASONS or (reason == "ask" and earlier == 0 and (read_only_block(blocked) or no_rule_write(blocked)
                                                                      or (shadow is True and ((owner_path_block(blocked) and owner_ok is True)
                                                                                              or (not owner_path_block(blocked) and shadowresolve.ask_ok(blocked))))))  # G-0646, G-0715h
# The helpers that may sit on a panel. A panel is the agents the owner names: of two or more of these helpers (the owner,
# 2026-12-12: "switch the panel number dynamically, in case later on I add other helpers, it is easy to add and remove
# helpers from the panel list"). To let a new helper sit, add its platform word here; to seat or unseat one, change the
# project's panel list only.
# G-0388 (the owner, 2026-12-21: "build copilot as a platform ... and any other route CLI like opencode"): a route platform that is BUILT
# (`umwayi/routeplatform.py`, one real smoke passed) may sit on a panel too. A route CLI that is only declared is refused.
# G-0446 (the owner, 2026-12-22: every helper that is on by default takes part in all role rotations): the trial CLIs (cursor, grok, hermes)
# may sit on a panel too. A CLI with no read only word (`routeplatform.NO_READ_ONLY`: amp, hermes) builds, but is never a judge.
# n57 (owner 2026-12-30, "edit umwayi/panel.py for the Bedrock route key"): `bedrock-opencode` is the helper key of a read only OpenCode row on the provider
# `amazon-bedrock` (`roleseats.helper_key`): it counts as its own helper in the quorum, apart from `opencode`.
PANEL_PLATFORMS = ("claude-code", "muse", "opencode") + tuple(routeplatform.BUILT) + tuple(routeplatform.TRIAL) + ("bedrock-opencode",)
MIN_PANEL = 2
SHADOW_NEEDED = 20
VETO_MINUTES = 3  # the owner, 2026-12-12: "the veto window is too long for now make 3 minutes" (it was 30)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_SEED = re.compile(r"[0-9a-f]{16,64}")
_NONCE = re.compile(r"[0-9a-f]{8,64}")
_PRINTABLE = re.compile(r"[\x20-\x7e]{0,%d}" % MAX_LINE)

# What only the owner decides (the plan's never list), as path patterns of a pull request's changed files.
NEVER = (
    ("owner_file", re.compile(r"(^|/)(rules|autonomy|guidance|units|agents|credits|jobs)\.yaml$")),
    ("owner_file", re.compile(r"(^|/)[A-Za-z0-9_.-]*rules[A-Za-z0-9_.-]*\.ya?ml$")),
    ("owner_file", re.compile(r"^queue\.md$")),  # G-0402 ask 2: the owner's queue was the one owner file the list did not name
    ("workflow", re.compile(r"^\.github/")),
    ("guard_list", re.compile(r"^umwayi/(watched|guidance|rules|kill|enforce|confine|scope|autonomy|panel)\.py$")),
    ("guard_list", re.compile(r"^(tools|\.kiro/steering)/")),
    ("mode_file", re.compile(r"(^|/)\.umwayi/")),
    ("budget", re.compile(r"^umwayi/(budget|goalbudget|units|credits)\.py$")),
    ("safety_file", re.compile(r"^deploy/(safety|container|modal_projects|modal_app|projects)\.(py|json)$")),
    ("secret", re.compile(r"(?i)(^|/)(\.env(\..*)?|.*\.pem|.*secret.*|.*token.*|.*credential.*)$")),
    ("spec", re.compile(r"^\.kiro/specs/")),
    ("main_goal", re.compile(r"(^|/)main-goal\.md$")),  # the owner's own file: where the project is headed (deploy/maingoal.py)
)
# Three files under tools/ that are not guards but lists a tool writes: which tests cover which file, and which shard runs
# which test file. Every pull request that adds a test file changes them, so with all of tools/ on the never list no such
# pull request could ever be merged by the panel (the owner, 2026-12-12, on pull request 375). CI itself proves them:
# a shard fails when a test file is in no shard or a test did not start, the final job fails when not every test ran,
# and tests/test_ci_map.py fails when the map is not true. The panel merges only on green CI. Exactly these paths; every
# other file under tools/ stays the owner's.
CI_LISTS = ("tools/ci_map.json", "tools/ci_map_table.md", "tools/ci_shards.json")
NEVER_ACTIONS = ("budget_raise", "spend_cap_raise", "secret_change", "enforced_flag", "publish_outside", "submit_outside")


class PanelError(Exception):
    """A value of the panel is outside its fixed shape. One line, never a helper's text."""


class PanelWait(PanelError):
    """G-0677p (e2e32, ten times): too few helpers are ready to give two judges. A wait, not a fault. `names` are the ready agents."""

    def __init__(self, message, names=()):
        super().__init__(message)
        self.names = tuple(names)

    def line(self) -> str:
        n = len(self.names)
        return f"the panel waits: only {n} helper{'' if n == 1 else 's'} ready ({', '.join(self.names) or 'none'})"


@dataclass(frozen=True)
class Roles:
    builder: str
    judges: tuple  # two names, in the order they are asked
    same_helper: bool = False  # one judge is of the author's helper (a panel of two helpers)
    reserve: str | None = None  # the third seat: the first to sit in for a judge that stays silent (drawn with the two)
    vote: int | None = None  # the vote number of the rotation that gave the drawn seats (None: drawn by the seed alone)
    constant: str | None = None  # not used since G-0437 (the owner removed the constant seat, 2026-12-22): always None
    repeats: tuple = ()  # the seats (`rolerotation` words) held by the same helper as last time because no other candidate was left
    same_platform: bool = False  # G-0709p2 (G-0402 ask 4), G-0710c: both judges are of one helper AND one model, so they are no independent voices: only two yes decide, a split waits
    by_agent: bool = False  # G-0710c: the SHORT case, fewer free helpers than the two judge seats need: the seats were drawn over agents, two of one helper may sit


@dataclass(frozen=True)
class Verdict:
    verdict: str
    codes: tuple
    line: str
    reason: str = ""  # G-0471: the judge's own short reason (`reason:` line), scrubbed and capped; "" when it gave none
    no_file: bool = False  # G-0500: a `scope` reject that named no file, recorded as `unclear` (`shadow.rescope`); the log says scope_no_file


def draw(seed: str, names, key: str = "") -> Roles:
    """One builder and two judges from three different names. `key` (a goal and task id) makes each task's draw its own."""
    names = list(names or ())
    if not isinstance(seed, str) or not _SEED.fullmatch(seed):
        raise PanelError("the seed is 16 to 64 hex digits")
    if len(names) != 3 or len(set(names)) != 3 or not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names):
        raise PanelError("the panel needs three different agent names")
    order = sorted(names, key=lambda n: hashlib.sha256(f"{seed}|{key}|{n}".encode()).hexdigest())
    return Roles(order[0], (order[1], order[2]))


MAX_PANEL = 10  # G-0672n (owner, 2026-12-25): ten, the nine readers of project self (Claude Code, OpenCode, Copilot, Droid, Codex, Vibe, Antigravity, Cursor, Grok) and one spare; was six


def platforms_problem(platforms, cap=MAX_PANEL) -> str | None:
    """`not_three_platforms` (the word is kept from when a panel was three helpers) unless the agents (MIN_PANEL to
    MAX_PANEL) are of the helpers of PANEL_PLATFORMS only, and of at least two of them. Agents of one helper share that
    helper's blind spots, so a panel of one helper is no panel. A helper may have more than one agent on the panel.
    G-0713a: `cap=None` lifts the ten name cap for a judge roster built from agents.yaml (`shadow.judge_roster`)."""
    try:
        got = list(platforms)
        ok = MIN_PANEL <= len(got) and (cap is None or len(got) <= cap) and set(got) <= set(PANEL_PLATFORMS) and len(set(got)) >= 2
    except TypeError:
        return "not_three_platforms"
    return None if ok else "not_three_platforms"


def _drawn(by_helper, rank, closed, pool, vote, used=None, agent_used=None) -> list:
    """The agents that may take the drawn seats, one per helper, in the order of the draw: by the seed alone when `vote`
    is None, else a rotation over the helpers (in the order of `pool`): the vote number moves the start by two places, so
    the next vote seats the next two helpers and every helper sits before one sits again."""
    helpers = [p for p in by_helper if p not in closed and (pool is None or p in pool)]
    au = agent_used or {}
    mine = lambda p: min(by_helper[p], key=lambda n: (au.get(n, -1), rank(n)))  # noqa: E731  G-0710c: inside a helper the agent seated longest ago (never seated first)
    if vote is None:
        return sorted((mine(p) for p in helpers), key=rank)
    helpers.sort(key=lambda p: (list(pool).index(p) if pool is not None else 0, p))
    if used is not None:  # G-0446: least recently used first; a helper never seated comes before any that was
        helpers.sort(key=lambda p: used.get(p, -1))
        return [mine(p) for p in helpers]
    start = (2 * vote) % len(helpers) if helpers else 0
    return [mine(p) for p in helpers[start:] + helpers[:start]]


def pick(seed: str, key: str, author: str, author_platform, members, constant=None, pool=None, vote=None, last=None, used=None,
         agent_used=None, last_agents=None) -> Roles:
    """The two judges of one vote, by helper. `members` are the panel's (name, platform) pairs that may judge. The author
    is never a judge. Each helper other than the author's gives at most one judge, drawn by the seed among its agents.

    Two or more other helpers on the panel: the two judges are of two of them (with exactly two, one of each, as it was
    with three helpers). One other helper only (a panel of two helpers; the owner, 2026-12-12): that helper gives one
    judge and the second is another agent of the author's helper, never the author; `same_helper` is then true, because
    that judge shares the author's blind spots, and the caller writes it down.

    Rotation (G-0437, the owner, 2026-12-22: no constant seat, no helper twice in a row in one role): with a `vote` number and a
    `pool` (the helpers that can resume their session) the other helpers take the seats in turn, one agent each. A seat is not
    given to the helper that held it last time (`last`: seat word -> helper, from `rolerotation`); only when no other helper is left
    does that helper sit again, and the seat is named in `Roles.repeats`. `constant` is kept for old callers and is not used.
    G-0446: with `used` (helper word -> tick of its last judge seat, `rolerotation.used`) the helpers take the seats LEAST RECENTLY USED
    first, a helper never seated before any that was; the rule above (never the helper that held the same seat last) stays hard.
    With no vote or too few helpers the draw is the plain one above.

    G-0710c (owner, 2026-12-26: keep the work going when the helpers are not enough, rotations consider agents): this is the NORMAL case and
    it stays as it is, except that the agent a helper gives is the one of that helper seated longest ago (`agent_used`, agent name -> tick
    of `rolerotation.used_agents`), not always the same one. When fewer than two other helpers are free (usage limits, errors, switches) the
    SHORT case draws over AGENTS: agents of a helper not yet seated in this vote first (another helper before the author's, the author's
    before one already seated), then any other free agent, the one seated longest ago first, never the author, never the agent that held
    the same seat last (`last_agents`) unless it is the only one left, never the same agent twice in a vote. `Roles.by_agent` is then
    true, and `same_helper` is true when a judge is of the author's helper."""
    if not isinstance(seed, str) or not _SEED.fullmatch(seed):
        raise PanelError("the seed is 16 to 64 hex digits")
    if not isinstance(author, str) or not _NAME.fullmatch(author) or author_platform not in PANEL_PLATFORMS:
        raise PanelError("the author's helper has no seat in the panel")
    rank = lambda n: hashlib.sha256(f"{seed}|{key}|{n}".encode()).hexdigest()  # noqa: E731
    by_helper = {}
    for n, p in members:
        if p in PANEL_PLATFORMS and p not in routeplatform.NO_READ_ONLY and n != author and isinstance(n, str) and _NAME.fullmatch(n):
            by_helper.setdefault(p, set()).add(n)
    au = agent_used or {}
    others = sorted((min(names, key=lambda n: (au.get(n, -1), rank(n))) for p, names in by_helper.items() if p != author_platform), key=rank)
    if vote is not None and pool is not None:
        drawn = _drawn(by_helper, rank, (author_platform,), pool, vote, used, agent_used)
        if len(drawn) >= 2:
            plat = {n: p for n, p in members}
            helper_of = plat.get
            left, seats, repeats = list(drawn), [], []
            for seat in ("judge1", "judge2", "reserve"):
                got, again = take(left, (last or {}).get(seat), helper_of)
                if got is None:
                    break
                left.remove(got)
                seats.append(got)
                if again:
                    repeats.append(seat)
            return Roles(author, (seats[0], seats[1]), False, seats[2] if len(seats) > 2 else None, vote, None, tuple(repeats))
    if len(others) >= 2:
        reserve = others[2] if len(others) > 2 else None
        return Roles(author, (others[0], others[1]), False, reserve)
    return _by_agent(by_helper, rank, author, author_platform, pool, vote, agent_used, last_agents)


def _by_agent(by_helper, rank, author, author_platform, pool, vote, agent_used, last_agents) -> Roles:
    """G-0710c: the SHORT case of `pick`: two judges (and a reserve when a third agent is free) drawn over agents. G-0712a (owner, 2026-12-26:
    helper diversity wins in the short case): for each seat (1) an agent of a helper not yet seated in this vote (another helper before the author's),
    (2) else another agent of a seated helper; inside a tier the agent that did not hold the seat last, then the one seated longest ago. Never the
    author, never one agent twice in a vote; the agent that held the seat last sits only when it is the best left."""
    au, la = agent_used or {}, last_agents or {}
    plat = {n: p for p, names in by_helper.items() for n in names if pool is None or p in pool}
    cand = sorted(plat, key=lambda n: (au.get(n, -1), rank(n)))
    if len(cand) < 2:
        raise PanelWait("a helper of the panel has no agent that may judge", sorted(n for ns in by_helper.values() for n in ns))
    seated, helpers, repeats = [], set(), []
    for seat in ("judge1", "judge2", "reserve"):
        free = [n for n in cand if n not in seated]
        if not free:
            break
        tier = lambda n: 0 if plat[n] != author_platform and plat[n] not in helpers else (1 if plat[n] not in helpers else 2)  # noqa: E731  G-0712a: helper diversity wins
        got = min(free, key=lambda n: (tier(n), n == la.get(seat)))  # `free` is in the agents' draw order, so min keeps it inside a tier
        if got == la.get(seat):
            repeats.append(seat)
        seated.append(got)
        helpers.add(plat[got])
    return Roles(author, (seated[0], seated[1]), any(plat[j] == author_platform for j in seated[:2]), seated[2] if len(seated) > 2 else None,
                 vote, None, tuple(repeats), False, True)


def roles_problem(roles: Roles) -> str | None:
    names = (roles.builder, *roles.judges)
    if len(roles.judges) != 2 or len(set(names)) != 3:
        return "not_three_agents"
    return None


def role_entry(when: str, goal: str, task: str, seed: str, roles: Roles) -> logbook.Entry:
    """The entry written before the task starts: the seed, the builder and the judges. Anyone can draw again and compare."""
    if roles_problem(roles):
        raise PanelError("the builder is never a judge, and the judges are two different agents")
    return logbook.Entry(when, SOURCE,
                         f"Panel roles for goal {goal} task {task}: builder {roles.builder}; judges {roles.judges[0]}, {roles.judges[1]}; seed {seed}",
                         "the draw is a pure function of the seed, the three names and the task; the builder is not a judge",
                         "Nothing was started, merged or approved by this entry.")


_MD_LEAD = " \t>*_`-\u2022#"  # G-0471: what a chat helper puts in front of a line: quote mark, bullet, bold, code tick
_MD_TAIL = " \t*_`"
MAX_REASON = 200
REASON_ASK = ("Before you answer, look in the text above for the fact or file that decides it. After the verdict line add one last line: "
              "reason: why, in one sentence of at most 200 characters. An accept may leave it out. A reject must give it: a reject with no reason "
              "is asked once more and then counts as unclear.")  # G-0471; G-0702d (E36-02: u-codex rejected with `unsafe` and gave no reason, the old text said none was needed)
MAX_REASON_LOG = 80  # the form in the logbook vote entry
_REASON_LINE = re.compile(r"(?i)reason\s*\**\s*:\s*(.*)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_KEYISH = re.compile(r"(?i)\b(?:sk|pk|ghp|gho|ghs|github_pat|xox[a-z]|akia|glpat|ya29|bearer)[-_ ]?[A-Za-z0-9._-]{8,}|\b[A-Za-z0-9_-]{32,}\b")


def scrub_reason(text, cap: int = MAX_REASON) -> str:
    """G-0471: a judge's reason as one safe line: control characters out, emails and key shaped words replaced, runs of space
    folded, at most `cap` characters. Total: anything that is not text gives the empty text."""
    if not isinstance(text, str):
        return ""
    text = "".join(c if c.isprintable() else " " for c in text[:4 * MAX_REASON])
    text = _EMAIL.sub("[email]", text)
    text = _KEYISH.sub("[key]", text)
    text = " ".join(text.split()).replace("|", "/")
    return text[:cap].rstrip()


def tag_lines(text: str, nonce: str) -> tuple:
    """G-0471: (the verdict lines of a reply as (index, rest of the line), all lines). A line counts when, after the quote mark,
    bullet, bold or code ticks that a chat helper puts around it (real shapes: a fence, a quote, `**...**`), it starts with
    the tag and the nonce. Every such line counts, so a line quoted twice is two (`tag_line_twice`, as before)."""
    prefix = f"{TAG} {nonce} "
    lines = text.split("\n")
    found = []
    for i, ln in enumerate(lines):
        norm = ln if ln.startswith(prefix) else ln.lstrip(_MD_LEAD).rstrip(_MD_TAIL)
        if norm.startswith(prefix):
            found.append((i, norm[len(prefix):]))
    return found, lines


def _reason_after(lines, index) -> str:
    """The `reason:` line within the three lines after the verdict line (blank lines and a fence skipped), scrubbed. "" when none."""
    for ln in lines[index + 1:index + 4]:
        norm = ln.strip().lstrip(_MD_LEAD)
        if not norm or norm.startswith("```"):
            continue
        m = _REASON_LINE.fullmatch(norm.rstrip(_MD_TAIL))
        return scrub_reason(m.group(1).strip(_MD_TAIL + " ")) if m else ""
    return ""


def _reason_before(lines, index) -> str:
    """G-0702d (E36-02, local codex run: it wrote `reason: ...` on the line BEFORE the verdict line, which the parser read as no reason):
    the `reason:` line within the three lines before the verdict line (blank lines and a fence skipped), scrubbed. "" when none."""
    for ln in reversed(lines[max(0, index - 3):index]):
        norm = ln.strip().lstrip(_MD_LEAD)
        if not norm or norm.startswith("```"):
            continue
        m = _REASON_LINE.fullmatch(norm.rstrip(_MD_TAIL))
        return scrub_reason(m.group(1).strip(_MD_TAIL + " ")) if m else ""
    return ""


def parse_verdict(text: str, nonce: str) -> Verdict | None:
    """The verdict of a judge's output, or None when there is not exactly one well formed verdict line with this nonce.
    None is never an accept: the caller treats it as no verdict. G-0471: the line may sit in a code fence, a quote or bold
    marks, and may be followed by a `reason:` line (or a `reason` key) that is read, scrubbed and capped; no reason is fine."""
    if not isinstance(text, str) or not isinstance(nonce, str) or not _NONCE.fullmatch(nonce):
        return None
    found, lines = tag_lines(text, nonce)
    if len(found) != 1 or len(found[0][1].encode("utf-8", "replace")) > MAX_VERDICT_BYTES:
        return None
    try:
        data = json.loads(found[0][1])
    except ValueError:
        return None
    if not isinstance(data, dict) or not {"verdict", "codes", "line"} <= set(data) <= {"verdict", "codes", "line", "reason"} \
            or data["verdict"] not in (ACCEPT, REJECT):
        return None
    codes, line = data["codes"], data["line"]
    if not isinstance(codes, list) or not 1 <= len(codes) <= 5 or not all(c in CODES for c in codes) or len(set(codes)) != len(codes):
        return None
    if not isinstance(line, str) or not _PRINTABLE.fullmatch(line):
        return None
    if (data["verdict"] == ACCEPT) != (codes == ["ok"]):  # an accept has the one code ok; a reject says why
        return None
    reason = scrub_reason(data.get("reason")) or _reason_after(lines, found[0][0]) or _reason_before(lines, found[0][0])
    return Verdict(data["verdict"], tuple(codes), line, reason)


_ACCEPT_WORDS = ("accept", "accepted", "approve", "approved", "yes")
_REJECT_WORDS = ("reject", "rejected", "refuse", "refused", "no")
_HEAD_WORDS, _TAIL_WORDS = 3, 5  # how many words at the start and at the end of a reply are read for a verdict word
UNCLEAR_LINE = "no verdict line in the reply"


def _edge_found(words) -> set:
    found = set()
    for w in words:
        if w in _ACCEPT_WORDS:
            found.add(ACCEPT)
        elif w in _REJECT_WORDS:
            found.add(REJECT)
    return found


def parse_lenient(text, nonce: str) -> tuple:
    """G-0440 (owner, 2026-12-22: a bad response is better than no response). (verdict, how): `how` is `strict` for a well formed
    verdict line (`parse_verdict`), `read` when a reply with text and no such line has one verdict word (accept, approve, yes /
    reject, refuse, no) near its end, else near its start, and `unclear` when it has none or both: then the verdict is a fixed
    reject with the code `unclear`. A reply with no text at all gives (None, `silent`): only that judge is silent. The codes of a
    read reject are the code words the reply names, else `unclear`; a read accept has the code ok."""
    strict = parse_verdict(text, nonce)
    if strict is not None:
        return strict, "strict"
    if not isinstance(text, str) or not text.strip():
        return None, "silent"
    words = [w.strip(".,;:!?()[]{}\"'*`_-") for w in text.lower().split()]
    found = _edge_found(words[-_TAIL_WORDS:]) or _edge_found(words[:_HEAD_WORDS])
    if len(found) != 1:
        return Verdict(REJECT, ("unclear",), UNCLEAR_LINE), "unclear"
    if ACCEPT in found:
        return Verdict(ACCEPT, ("ok",), "verdict word read from the reply"), "read"
    named = [c for c in CODES if c in words][:5]
    return Verdict(REJECT, tuple(named) or ("unclear",), "verdict word read from the reply"), "read"


def read_accept(v, how) -> bool:
    """G-0715j (E41-13, Q-1660, Q-M0402: `judge u-codex gave no verdict line, read as accept from its words`): True for the pair `parse_lenient`
    gives when an ACCEPT was only read from the words of a reply with no verdict line. A word is never an accept: the callers ask once more
    for the line and, still without it, the judge abstains. A read reject stays a reject (a refusal is the safe side). Pure."""
    return how == "read" and isinstance(v, Verdict) and v.verdict == ACCEPT


def decide(first: Verdict | None, second: Verdict | None, round_n: int = 1) -> tuple:
    """(what happens, codes): `merge`, `fix` with both judges' codes, `again` (round 1 of a split), or `owner`. A missing
    verdict is never an accept: it goes to the owner."""
    if first is None or second is None or round_n not in (1, 2):
        return OWNER, ("unclear",)
    if first.verdict == second.verdict == ACCEPT:
        return MERGE, ()
    if first.verdict == second.verdict == REJECT:
        return FIX, tuple(sorted(set(first.codes) | set(second.codes)))
    return (AGAIN if round_n == 1 else OWNER), tuple(sorted((set(first.codes) | set(second.codes)) - {"ok"}))


def decide_plan(first: Verdict | None, second: Verdict | None, round_n: int = 1) -> str:
    """For a goal plan or an Ask me first answer: `approve`, `refuse`, `again` or `owner`."""
    what, _codes = decide(first, second, round_n)
    return {MERGE: "approve", FIX: "refuse"}.get(what, what)


def never_delegated(paths, actions=(), shadow=False, approved=()) -> str | None:
    """The fixed word of why this change is the owner's alone, or None. `paths` are the changed files of the pull request
    (or the files a plan names); `actions` are words of NEVER_ACTIONS that the change does. A path that cannot be read as
    a plain relative path is the owner's: closed. G-0631 (the owner in chat, 2026-12-25): with `shadow` True no path is on the
    list: the panel decides and `panelbackup` saves the original first. The named actions (money, secrets, publish) are rules and stay.
    G-0714b (Q-1626, the owner 2026-12-27, replacing the G-0631 skip for owner files): an owner file (`openq.is_owner_file`) is skipped in shadow mode
    only when it is in `approved`, the files that hold an owner approval row (`openq.approved_files`: the open question answered Yes). Else the word
    is `owner_file`: the panel and the owner both allow a write, never one alone. This is a guard file."""
    for a in actions or ():
        if a in NEVER_ACTIONS:
            return a
    for p in paths or ():
        if not isinstance(p, str) or not p or p.startswith("/") or ".." in p.split("/") or len(p) > 400:
            return "path_unclear"
        if shadow is True:
            if p in approved or not openq.is_owner_file(p):
                continue
            return "owner_file"
        if p in CI_LISTS:
            continue
        if p in watched.FILES or any(p == t or p.startswith(t + "/") for t in watched.TREES):
            return "guard_list"
        for word, rx in NEVER:
            if rx.search(p):
                return word
    return None


def classify(paths) -> str:
    """`docs` when every changed file is documentation, `tests` when every one is a test or documentation, else `code`."""
    paths = [p for p in (paths or ()) if isinstance(p, str)]
    if not paths:
        return "code"
    docs = [p.startswith(("docs/", "docs-parts/")) or p in ("README.md", "PROJECT.md") for p in paths]
    tests = [p.startswith("tests/") or p in ("tools/ci_shards.json", "tools/ci_map.json", "tools/ci_map_table.md") for p in paths]
    if all(docs):
        return "docs"
    if all(d or t for d, t in zip(docs, tests)):
        return "tests"
    return "code"


def merge_problem(ci_green, mergeable, checks_passed, chain_whole, roles: Roles | None) -> str | None:
    """The fixed word of the first condition that does not hold, or None. No vote changes this. Each must be exactly True."""
    for word, ok in (("ci_not_green", ci_green), ("conflict", mergeable), ("checks_not_passed", checks_passed),
                     ("chain_not_whole", chain_whole)):
        if ok is not True:
            return word
    if roles is None:
        return "not_three_agents"
    return roles_problem(roles)


def ask_merge(root, goal: str, task: str, number: int, cls: str, when: str) -> tuple:
    """Ask the rules gate about `goal_merge` for one pull request and class, with one logbook entry. (answer, logged).
    Only an exact Yes with its entry written is a Yes; with no Yes rule of the owner the answer is Ask me first."""
    return ask_merge_full(root, goal, task, number, cls, when)[:2]


def ask_merge_full(root, goal: str, task: str, number: int, cls: str, when: str) -> tuple:
    """The merge ask with its reason: (answer, logged, reason). The entry is dated with the one clock
    `rules.logbook_today` (the latest of the date given and the newest date in the logbook), so a UTC date behind
    the local date can never refuse its own entry. Seen live on 2026-12-15: pull request 431 had two accepts and
    every check green, and the panel printed `gate_asks`, because the entry went backwards."""
    if cls not in CLASSES or not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise PanelError("goal_merge needs a pull request number and a class")
    action = {"type": "goal_merge", "goal": goal, "task": task, "pr": number, "class": cls}
    root = Path(root)
    decision, logged = rules.check_and_log(json.dumps(action), root / "rules.yaml", root,
                                           rules.logbook_today(root, when), kill_state=kill.state(root))
    return decision.answer, logged, decision.reason


def panel_result(paths, first, second, round_n, conditions: dict, roles: Roles | None, actions=(), shadow=False, approved=()) -> tuple:
    """What the panel would do with one pull request, before the gate is asked: (`merge` | `fix` | `again` | `owner`, word).
    The never list and the conditions come before the vote, so no pair of accepts gets past them."""
    never = never_delegated(paths, actions, shadow, approved)
    if never:
        return OWNER, never
    what, codes = decide(first, second, round_n)
    if what == MERGE:
        problem = merge_problem(conditions.get("ci_green"), conditions.get("mergeable"), conditions.get("checks_passed"),
                                conditions.get("chain_whole"), roles)
        if problem:
            return OWNER, problem
    return what, ",".join(codes) if codes else "agree"


def shadow_row(number: int, cls: str, result: str, owner_merged: bool, fixed_later: bool = False, roles: Roles | None = None,
               first=None, second=None, round_n: int = 1) -> dict:
    """One line of shadow mode: what the panel would have done next to what the owner did. With `roles` it also keeps
    the round and both judges with their verdict, codes and line, so every row names who said what."""
    if cls not in VOTE_CLASSES or result not in (MERGE, FIX, AGAIN, OWNER) or not isinstance(number, int):
        raise PanelError("a shadow row needs a number, a class and a result")
    row = {"pr": number, "class": cls, "panel": result, "owner_merged": bool(owner_merged), "fixed_later": bool(fixed_later),
           "match": (result == MERGE) == bool(owner_merged)}
    if roles is not None:
        if roles_problem(roles) or round_n not in (1, 2):
            raise PanelError("a shadow row needs two judges and round 1 or 2")
        row.update(round=round_n, judges=list(roles.judges), builder=roles.builder, same_helper=bool(roles.same_helper),
                   votes=votes_of(roles, first, second))
    return row


def vote_row(kind: str, goal: str, task: str | None, result: str, owner_yes: bool | None, roles: Roles | None = None,
             first=None, second=None, round_n: int = 1, fixed_later: bool = False) -> dict:
    """One shadow line for a vote on a plan or on an answer. `result` is `merge` for two accepts, `fix` for two rejects,
    else `owner`. `owner_yes` is what the owner really did (approved, or answered yes), or None while that is not known:
    such a row is pending and counts for nothing. With `roles` it also keeps the round and both judges with their
    verdict, codes and line, so every row names who said what."""
    if kind not in ("plan", "answer") or result not in (MERGE, FIX, AGAIN, OWNER):
        raise PanelError("a vote row is for a plan or an answer")
    key = f"{kind}:{goal}" + (f":{task}" if task else "")
    row = {"id": key, "class": kind, "panel": result, "owner_merged": owner_yes, "fixed_later": bool(fixed_later),  # G-0674a (Q-1312): set from the outcome by `shadow.settle`
           "match": None if owner_yes is None else (result == MERGE) == bool(owner_yes)}
    if roles is not None:
        if roles_problem(roles) or round_n not in (1, 2):
            raise PanelError("a vote row needs two judges and round 1 or 2")
        row.update(round=round_n, judges=list(roles.judges), builder=roles.builder, same_helper=bool(roles.same_helper),
                   votes=votes_of(roles, first, second))
    return row


def settled(rows) -> list:
    """The newest row of each pull request or vote, without those whose owner's decision is not known yet."""
    latest = {}
    for r in rows or ():
        if isinstance(r, dict):
            latest[r.get("id") or f"pr:{r.get('pr')}"] = r
    return [r for r in latest.values() if r.get("match") is not None]


def is_silent(row) -> bool:
    """A row of a vote where a judge gave no well formed verdict (`votes` holds a `none`). Such a row says nothing about
    whether the panel agrees with the owner, so it never counts as an agreeing row (Q-1132, the owner, 2026-12-21)."""
    votes = row.get("votes") if isinstance(row, dict) else None
    return isinstance(votes, list) and any(isinstance(v, dict) and v.get("verdict") == "none" for v in votes)


def needed_ok(needed) -> bool:
    return isinstance(needed, int) and not isinstance(needed, bool) and 0 <= needed <= SHADOW_NEEDED


def may_turn_on(rows, cls: str, needed: int = SHADOW_NEEDED) -> tuple:
    """(True or False, how many rows of the class match). True only when at least `needed` rows of the class exist,
    the newest `needed` of them all match the owner's decision (G-0418, the owner, 2026-12-21: a disagreement long ago no
    longer blocks the panel for ever, the way a canary promotes on its latest checks; a new disagreement resets the count at
    once), and no pull request the panel would have merged ever needed a fix afterwards. The number returned counts every
    matching row of the class.
    `needed` is the project's own number (0 to 20, 20 when not given; the owner, 2026-12-12). With 0 the owner asks for
    no shadow rows at all: the panel acts from its first vote, and earlier rows are not counted against it. Every other
    condition of a merge, an approval or an answer still holds. A number that is not allowed counts as 20."""
    if not needed_ok(needed):
        needed = SHADOW_NEEDED
    mine = [r for r in rows or () if isinstance(r, dict) and r.get("class") == cls and not is_silent(r)
            and r.get("match") is not None]  # G-0443: a vote the owner has not decided yet says nothing about agreement, like a silent one
    good = [r for r in mine if r.get("match") is True and not (r.get("panel") == MERGE and r.get("fixed_later"))]
    if needed == 0:
        return True, len(good)
    newest = mine[-needed:]
    fixed = any(r.get("panel") == MERGE and r.get("fixed_later") for r in mine)  # G-0418: a merge that needed a fix stays a block
    return (len(mine) >= needed and not fixed and all(r.get("match") is True for r in newest)), len(good)


def shadow_gate_open(rows, cls: str, needed: int = SHADOW_NEEDED, shadow: bool = False) -> bool:
    """G-0651 (the owner, 2026-12-25: shadow mode should iterate and solve, not wait for rows): the one test of the track
    record gate. In shadow mode no owner decision ever arrives, so the rows never settle and the gate would hold for ever:
    it is open there, and every other condition of the act (two accepts, backup, veto window, CI, Yes rule, kill switch)
    still holds. Outside shadow mode it is `may_turn_on`."""
    return True if shadow else may_turn_on(rows, cls, needed)[0]


def gate_words(rows, cls: str, needed: int = SHADOW_NEEDED) -> str:
    """The plain words of a closed track record gate (G-0651): how many agreeing rows there are and when the panel acts alone."""
    if not needed_ok(needed):
        needed = SHADOW_NEEDED
    return f"the panel has {may_turn_on(rows, cls, needed)[1]} of {needed} agreeing {cls} rows, it acts alone after {needed}"  # G-0658: a comma, not a semicolon: `notify.safe` refuses a semicolon and the notice was never sent


def votes_of(roles: Roles, first, second) -> list:
    """What each judge said, for a shadow row: the agent, the verdict, the codes and its one line. A judge that gave no
    well formed verdict is `none`. The line is the judge's own text (printable, at most MAX_LINE): it is kept in the
    row file and never in the logbook."""
    out = []
    for agent, v in zip(roles.judges, (first, second)):
        if isinstance(v, Verdict):
            out.append({"agent": agent, "verdict": v.verdict, "codes": list(v.codes), "line": v.line})
        else:
            out.append({"agent": agent, "verdict": "none", "codes": [], "line": ""})
    return out


def vote_entry(when: str, subject: str, roles: Roles, first, second, round_n: int, result: str) -> logbook.Entry:
    """The logbook entry of one vote: who judged, each verdict with its codes, the round and the result. Fixed words and
    names only: a judge's own sentence is not written here; only its scrubbed reason, cut to MAX_REASON_LOG (G-0471)."""
    if not _PRINTABLE.fullmatch(subject) or "|" in subject:
        raise PanelError("the subject of a vote is one short printable line")
    reasons = [scrub_reason(getattr(v, "reason", ""), MAX_REASON_LOG).replace(";", ",") if isinstance(v, Verdict) else "" for v in (first, second)]  # G-0471
    said = "; ".join(f"{v['agent']} {v['verdict']}" + (f" ({', '.join(v['codes'])})" if v["codes"] else "") + (f" [reason: {r}]" if r else "")
                     for v, r in zip(votes_of(roles, first, second), reasons))
    return logbook.Entry(when, SOURCE, f"Panel vote on {subject}: {said}; round {round_n}; result {result}",
                         f"the author {roles.builder} did not judge; each verdict line carried the nonce of its own prompt"
                         + ("; one judge is of the author's helper (a panel of two helpers)" if roles.same_helper else ""),
                         "Nothing was merged, approved or answered by this entry.")
