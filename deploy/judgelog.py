"""G-0385 (Q-1129, owner 2026-12-20): what each judge of a panel vote did, said in the driver's log.

In full run 4 the vote on the plan of goal G-M0006 ended `judge_silent` and the log held no reason and nothing about the other
judge. This wraps the judge run callable the caller hands to `deploy/panelstep.py` and prints one fixed line per judge call and one
line per vote. It prints facts and fixed words only: never the reply, never a key, token or account. It changes no verdict:
the wrapper returns what the inner call returned and re-raises what it raised, unchanged.

Per judge: `Panel judge NAME: answered with a verdict (accept, ok).` or
`Panel judge NAME: no verdict line (reply N chars, took S s, exit E, run WHY, limit words: yes|no, error class CLASS), why WORD.`
(G-0425: a bad exit adds `exit class WORD` of `verdictwhy.EXIT_CLASSES`; exit 2 of a passable class is asked once more.)
(G-0415: WORD is the first check of the verdict format that the reply failed, from `umwayi/verdictwhy.py`; never any reply text.)
G-0415: a judge that ran to the end with exit 0, hit no usage limit and still gave no verdict line is asked ONE more time, in the
same vote, with the exact line shape appended to the prompt (`Panel judge NAME: asking once more ...`). Every ask is counted.
Per vote: `Panel vote of goal G: A accept (ok), B silent; 2 asks.`
"""
from __future__ import annotations

import re
import time

from deploy import judgecache, judgelimit, judgeprime, judgeslice, shadow
from umwayi import failurectx, limitwindows, logwrite, panel, verdictwhy

NO_ANSWER_PLATFORMS = ("copilot", "codex")  # G-0672: platforms whose bad exit with no reply is labelled `no answer`
LINE_SILENT_ASK = "Panel judge %s: silent ask, cause %s, %s s."  # G-0706b (E37-12): one line per silent ask, with the cause word of the results table and the seconds
LINE_UNCLEAR = "gave no verdict line, counted as an abstention (unclear), another helper is asked in its place"  # G-0681d (e2e33: u-codex counted as reject four times): a silent judge is an abstention, never a reject
LINE_FIRST_UNCLEAR = "gave no verdict line on this ask, it is asked again before its vote counts"  # G-0618: counted only after the last ask
LINE_SLOW_START = "Panel judge %s: no output at all in %s s (slow_start), the run is cut."  # G-0486
LINE_SLOW_OUT = "Panel judge %s: slow_start, marked out for one hour."  # G-0499
LINE_SLOW_KEPT = "Panel judge %s: slow_start, not marked out (%s)"  # G-0499: the reason is one of the two fixed words below
LINE_SLOW_TWICE = "Panel judge %s: slow_start %s times in this slice, the judge is out for this slice."  # N47 (Q-1961)
KEPT_FEW = "fewer than two judges would be left"
KEPT_MAX = "two helpers are out for slow_start already"
SLOW_START_OUT_S = 3600  # G-0486: a judge cut for no output is out for the time of a limit, one hour, then the next ask is the probe
# G-0499 (guide review G-0369 point 5): timing alone never drops the panel below two judges. Before a slow_start mark is written the
# helpers that are out now and the helpers still free for the judge seat are counted; at most MAX_SLOW_OUT helpers are out for
# slow_start at one time. The slow_start marks are kept in a file of their own so that they can be counted apart from usage limits.
MAX_SLOW_OUT = 2
MIN_JUDGES = 2
SLOW_FILE = ".umwayi/judges-slow-start.json"
COUNTS = {"runs": 0, "slow_start": 0, "timeout": 0}  # G-0499: judge runs of this slice, for the slice end line


def reset_counts() -> None:
    for k in COUNTS:
        COUNTS[k] = 0


def _bump(root, key) -> None:
    """G-0618: one more of `key` in this program's count and in the slice file (every program of the slice adds to it)."""
    COUNTS[key] += 1
    try:
        if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__"):
            judgeslice.tally(root, key)
    except Exception:  # noqa: BLE001  a count never breaks a vote
        pass


def counts_line(root=None) -> str:
    """The slice line. With `root` the counts are the slice file's (all programs of the slice: the build loop, the review lane and the
    panel step), never fewer than this program's own (G-0618: e2e 28 said 5 runs after ten answered votes)."""
    got = dict(COUNTS)
    if root is not None:
        try:
            got = {k: max(v, judgeslice.tallies(root).get(k, 0)) for k, v in COUNTS.items()}
        except Exception:  # noqa: BLE001
            pass
    return f"Judge runs: {got['runs']}, slow_start: {got['slow_start']}, timeout: {got['timeout']}"


def slow_marked(root, now=None) -> set:
    """The agents that are out now because of a slow_start mark (names only; a mark of a usage limit is not counted here)."""
    from umwayi import roleseats
    t = time.time() if now is None else now
    return roleseats.live(roleseats.read_until(root, SLOW_FILE, "names", t), t) & roleseats.out_today(root, now=t)


def slow_refusal(root, agent, now=None):
    """None when `agent` may be marked out for slow_start now, else the fixed reason word why it may not."""
    try:
        from umwayi import roleseats
        t = time.time() if now is None else now
        slow = slow_marked(root, t)
        if agent not in slow and len(slow) >= MAX_SLOW_OUT:
            return KEPT_MAX
        free = [n for n in roleseats.eligible(root, "judge") if n != agent]  # N47: the seat that is counted is the judge seat, not the tester seat
        return None if len(free) >= MIN_JUDGES else KEPT_FEW
    except Exception:  # noqa: BLE001  closed: what cannot be counted is not marked
        return KEPT_FEW
LINE_SLICE_OVER_CUT = "Panel judge %s: cut off by slice_over after %s s. It is no silence of the judge and it does not count."  # G-0717y (E44-12)
LINE_SLICE_OVER = "Panel judge %s: no ask was run, the slice time is used up (this is not a timeout of the judge)."  # G-0481
LINE_SLOW_PRIMER = "Panel judge %s: its primer took %s s and ended in a refusal, the judge is out for this slice."  # G-0507
LINE_SLOW_PRIMER_LIMIT = "Panel judge %s: its primer took %s s and ended in a usage limit, the judge is out for this slice."  # G-0647 (e2e29)
LINE_RESET_CUT = "Panel judge %s: its limit text names a reset in %s h, longer than the cap, so it is out for %s h and then probed again."  # G-0686d (R1-22)
LINE_BUSY_AGAIN = "Panel judge %s: logbook_busy, the run ended but its end record met the logbook lock after %s s; it is asked once more after %s s (no fault of the judge, nobody is benched)."  # G-0716s (E42-61)
LINE_LOGBOOK_BUSY = "Panel judge %s: logbook_busy, the run ended but its end record met the logbook lock after %s s (no fault of the judge, nobody is benched)."  # G-0686d (R2-14)
LINE_LOGBOOK_HOLDER = "Panel judge %s: logbook_busy, the run ended but its end record met the logbook lock after %s s, held by %s (no fault of the judge, nobody is benched)."  # E37-11 (E36-34)
LINE_SESSION_BUSY = "Panel judge %s: its session was open elsewhere (session_busy), so it is no limit and no bad run; the next ask starts a fresh session and the judge is not out for the slice."  # N52 (e2e58 G3)
LINE_INTERRUPTED = "Panel judge %s: its run was interrupted (an owner stop or a signal), so it is not counted as a bad run and the judge is not benched."  # G-0716q (E42-56)
LINE_APPROVAL = "Panel judge %s: its run is set to ask a person for approval and nobody can answer (cause approval_policy). It is not a usage limit: no mark is written and the judge is not benched for the slice."  # Q-1875
LINE_REFUSED = "Panel judge %s: its run was refused by agent run (%s)."  # G-0472: a fixed word of `verdictwhy.REFUSAL_WORDS`, never the sentence


def _split(split) -> str:
    """G-0472: where the seconds of a run went, as ` (primer 55.0 s, ask 3.2 s)`; nothing when no primer turn was run."""
    try:
        if isinstance(split, dict) and isinstance(split.get("primer"), (int, float)):
            return f" (primer {round(split['primer'], 1)} s, ask {round(split.get('run') or 0, 1)} s)"
    except Exception:  # noqa: BLE001
        pass
    return ""


LINE_READ = "gave no verdict line, read as %s from its words"
# G-0446 (the owner, 2026-12-22: "no silent judges unless it is the usage limit, which triggers a revote after rotation"). A judge that cannot
# answer at all (these exit classes, or a run that timed out) is OUT FOR THIS VOTE: its seat is silent, so `panelstep._revote` seats the next
# helper of the rotation and asks again; it never counts as a reject. Every other bad turn is repaired in order: the session primer
# (`deploy/judgeprime.py`), one more ask with the line shape, one more ask for one word, and then a real reject with the reason `unclear`.
LINE_SILENT_OUT = "Panel: judge %s gave no usable answer %s times in a row, it is out for one hour."  # G-0681d: the bench of a judge that keeps answering nothing
SILENT_OUT_S = 3600
LINE_TIMEOUT_OUT = "Panel: judge %s ran into its time limit, it is out for 30 minutes."  # G-0681d (N7-C4): a timeout benches the judge, as a limit does
TIMEOUT_OUT_S = 1800
LINE_LOCK_QUEUED = "Panel judge %s: its ask is queued for the next vote (the run lock refused it, %s time(s) this slice)."  # G-0681d (RC-07); G-0684d: it is kept in the slice file and re-asked
LINE_LOCK_REASKED = "Panel judge %s: asked again, the run lock refused its ask at an earlier vote of this slice."  # G-0684d (RC-07)
LINE_LOCK_NOT_REASKED = "Panel judge %s: its ask refused by the run lock was not re-asked in this slice (no later vote drew it)."  # G-0684d (RC-07)


def unasked_lines(root) -> list:
    """G-0684d (RC-07): at the slice end, one line per judge whose refused ask got no later vote. Never raises."""
    try:
        return [LINE_LOCK_NOT_REASKED % n for n in judgeslice.not_reasked(root)]
    except Exception:  # noqa: BLE001
        return []
LINE_LOCK_BUSY = "Panel judge %s: the run lock was busy twice (%s s), so it was not asked. This is no verdict and no fault, and no mark is written."  # G-0677p
WORD_CAUSE = {"rules": "rule_refused", "session_corrupt": "session_corrupt", "session_busy": "session_busy", "interrupted": "interrupted", "gate": "refused", "kill_switch": "refused",
              "run_lock": "refused", "stopped": "refused", "not_started": "refused",
              "approval_policy": "approval_policy"}  # Q-1875: a run set to ask a person for approval is its own cause, not a usage limit  # G-0716s (E42-60): a refusal of agent run that is no sign in is told as `refused`, never `sign_in`;  # G-0716q: refusal word of `verdictwhy.refusal` -> cause word of the results table
UNAVAILABLE = ("usage_limit", "refused", "catalog_not_ready", "no_login", "no_model", "bad_args", "timed_out")
# G-0702d (E36-02: u-codex rejected queue decisions with `unsafe` and no reason, one split vote after another): a reject with one of these codes needs a reason.
REASON_CODES = ("unsafe", "not_the_goal", "unclear")  # G-0715j (E41-11, E41-37): a reject that says only `unclear` and gives no reason is no decision either
REASON_REMINDER = ("Your last reply rejected with no reason. Reply again with the same verdict line as before, and as the last line "
                   "`reason: why`, one sentence of at most 200 characters, naming the fact or file that decides it.")
LINE_REASON_ASK = "Panel judge %s: reject (%s) without a reason, asking once more for the reason."
LINE_NEVER_ACCEPT = "Panel judge %s: no verdict line, its words are never read as an accept."  # G-0715j (E41-13)
LINE_NO_REASON = "Panel judge %s: reject without a reason, counted as unclear, another helper is asked in its place"
_NO_REASON_WORDS = ("other", "no_reason")


def carried_reason(v) -> str:
    """Q-1881: the reason of a verdict: its `reason` text, else its short `line` when that sentence names one of the fixed reason words
    (`verdictwhy.REASON_WORDS`, not `other`). "" when it gives none. The first reason is kept; no second ask replaces it."""
    if v is None:
        return ""
    if v.reason:
        return v.reason
    line = v.line if isinstance(v.line, str) else ""
    return line if verdictwhy.reason_word(line) not in _NO_REASON_WORDS else ""


ONE_WORD = "Answer with exactly one word: accept or reject, then a reason word."
GAVE_NOTHING = "Judge gave nothing usable."  # `panel.parse_lenient` reads it as a reject with the code unclear
_NONCE = re.compile(r"^Nonce: ([0-9a-f]+)\s*$", re.MULTILINE)
# G-0477: the repair of a judge that keeps its vote in a resumed session is SHORT. The vote (8 to 11 KB) is in the session already;
# the first repair sent it a second time with the shape lines after it, and the one word repair put `Answer with exactly one word` under a
# prompt that asks for a verdict line (two asks that disagree). A real copilot run on the Mac (2026-12-22) answered a 562 byte repair of
# a vote held in its session with a well formed verdict line. It names no vote text, so it never starts the primer turn (`is_vote`).
SAME_VOTE = ("This is a repair of the vote you were asked in your last turn of this session, not a new vote. Judge it from what you "
             "were given there. ")


def sources_reminder(prompt) -> str:
    """G-0694c (e2e35 S1-05): the short repair prompt kept no `Sources:` line instruction, so a resumed judge answered an accept with no
    research and the panel dropped the verdict ("not accepted: no research"). When the full prompt carried stored research, the repair
    names the same ids and asks for the line. "" when it carried none. Pure."""
    text = prompt if isinstance(prompt, str) else ""
    ids = list(dict.fromkeys(re.findall(r"\bR-\d{4}\b", text)))[:5]
    if not ids or "Sources:" not in text:
        return ""
    return " An accept ends with one line `Sources: " + ", ".join(ids[:3]) + "` naming the stored research ids you used, as in the vote."


_SUBJECT = re.compile(r"Subject: ([^\n]{1,120}?)\.\s*(?:\n|$)")
_PR_SUBJECT = re.compile(r"You are a judge of (pull request #\d{1,7})")


def _subject_of(prompt) -> str:
    """G-0640 (c): what a verdict is a verdict on, from the fixed first lines of the prompt (`the plan of goal G-M0114`, `pull request #563`).
    Empty when the prompt names none (a repair prompt, a probe)."""
    try:
        m = _SUBJECT.search(prompt) or _PR_SUBJECT.search(prompt)
        return m.group(1) if m else ""
    except Exception:  # noqa: BLE001
        return ""


def _codes(v) -> str:
    return ", ".join(c for c in getattr(v, "codes", ()) if c in panel.CODES)


class JudgeLog:
    """One instance per vote: `run` is the callable for `panelstep`, `summary` the line after the vote."""

    def __init__(self, out, inner=None, clock=time.monotonic, retry=True):
        self.out, self.inner, self.clock = out, inner, clock
        self.asks, self.last, self.root = 0, {}, None
        self.order = []  # G-0654: the order the judges of a round are named in, so two judges that run at once are still said in that order
        self.per, self.mark = {}, judgecache.reused()  # G-0640 (f): asks per judge in this vote; the cache reuses at its start
        self.retry, self.retried, self._again = retry, set(), None  # G-0415: one more ask per silent judge per vote
        self.reasoned = set()  # G-0702d: judges asked once for the reason of a reject in this vote
        self.noreason = set()  # G-0705k: judges whose reject stayed without a reason after the second ask (unclear, but they did answer)
        self.unavailable, self.one_word = set(), set()  # G-0446: judges out for this vote; judges asked for one word
        self.subject = ""  # G-0681d (N7-C6): what the vote is on, from the first fixed lines of the prompt, said at the end of the lines that name no verdict
        self.silent = set()  # G-0681d: judges that gave no usable answer in this vote: an abstention, re-asked on another helper
        self.slow = set()  # G-0681d: judges whose run ended with the exit class slow_start (the results table says so, never usage_limit)
        self.busy_tried, self._busy_again = set(), False  # G-0716s (E42-61): judges asked once more after a busy end record; the flag of the ask just ended
        self.busy = set()  # E39-44: judges whose run ended well but met the logbook lock (the results table says `busy`, not `unclear`)
        self.noted = set()  # G-0449: one failure row per silent judge and vote, whatever the number of asks
        self.limited = set()  # E38-48: judges whose last refused run named usage limit words (the silent ask line says usage_limit, not sign_in)
        self.hard = set()  # G-0471: judges whose last bad run was a sign in or plan fault (exit class no_login): out for the slice after one run
        self.why_word = {}  # G-0716q (E42-11, E42-12, E42-56): judge -> the refusal word of its last run (`rules`, `session_corrupt`, `interrupted`), read by the cause word
        self.cause = {}  # G-0716q: judge -> the cause word of its last recorded run, the one the silent ask line and the out line both print
        self.bad = {}  # G-0453: judge -> True when its last call ended with a non-zero exit and no verdict, False when it answered
        self.timed = set()  # G-0666b: judges whose last run ended in a timeout (the error class or the exit class), the only runs the results table calls `timeout`

    def _repair_session(self, root, agent) -> None:
        """G-0717z (E44-17): a judge whose run ended on `session_corrupt` gets a new session: its record moves to the next generation and the damaged session folder
        is renamed aside (`helpersession.repair_corrupt`). One line. Never raises, never deletes."""
        try:
            if self.why_word.get(agent) not in ("session_corrupt", "session_busy") or not (isinstance(root, (str, bytes)) or hasattr(root, "__fspath__")):
                return
            from umwayi import helpersession
            plat = shadow.cli_platforms_of(root, [agent])[0]
            said = helpersession.repair_corrupt(root, agent, plat, busy=self.why_word.get(agent) == "session_busy")
            if said:
                self.out(said)
        except Exception:  # noqa: BLE001
            pass

    def run(self, root, agent, prompt, *args, **kw):
        """G-0453: one judge run. A judge whose runs end with no verdict and a non-zero exit twice in a row is out for the slice
        (`deploy/judgeslice.py`); one that answered starts its count again."""
        self.bad.pop(agent, None)
        self.hard.discard(agent)
        self.timed.discard(agent)
        self.why_word.pop(agent, None)
        asks_before, began = self.per.get(agent, 0), time.monotonic()  # G-0659: not self.clock(): a test clock is a fixed list that a second read would run out
        text = self._run(root, agent, prompt, *args, **kw)
        self._record_result(root, agent, asks_before, began)
        self._repair_session(root, agent)
        try:
            if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__"):
                if self.bad.get(agent) is True:
                    if judgeslice.fail(root, agent, immediate=agent in self.hard):
                        cause = self.cause.get(agent)
                        judgeslice.note_cause(root, agent, cause if cause in judgeslice.CAUSE_WORDS else ("usage_limit" if agent in self.limited else "exit_2"))  # G-0715j (E41-16): one cause for the refusal line and the seat line
                        self.out(judgeslice.LINE_NOW % (agent, cause or "refused") if agent in self.hard else judgeslice.LINE % agent)  # G-0716q (E42-12): one bad run is not `twice in a row`
                        if agent in self.timed and judgelimit.mark(root, agent, until=int(time.time()) + TIMEOUT_OUT_S, now=time.time()):
                            self.out(LINE_TIMEOUT_OUT % agent)  # G-0681d (N7-C4): out for the slice by the old rule (two in a row); the next slice keeps it out 30 minutes
                elif self.bad.get(agent) is False:
                    judgeslice.ok(root, agent)
                self._streak(root, agent)
        except Exception:  # noqa: BLE001  the count never breaks a vote
            pass
        return text

    def _on(self) -> str:
        return f" Subject: {self.subject}." if self.subject else ""

    def _with_shape(self, root, agent, prompt):
        """G-0681d (N7-C3): a judge that needed the shape reminder to answer last time gets it with its first ask now."""
        try:
            found = _NONCE.findall(prompt) if isinstance(prompt, str) else []
            if found and agent not in self.per and judgeslice.shape_of(root, agent) == "reminder":
                return prompt + "\n\n" + verdictwhy.reminder(found[-1])
        except Exception:  # noqa: BLE001
            pass
        return prompt

    def _streak(self, root, agent) -> None:
        """G-0681d (e2e33: u-codex silent seven times and drawn again each time): a judge that gave no usable answer three votes in a row
        is out for one hour (a circuit breaker with a cool down); a real verdict starts the count again. Never raises."""
        try:
            if self.last.get(agent) is not None and agent not in self.silent and (agent in self.retried or agent in self.one_word):
                judgeslice.remember_shape(root, agent, "reminder")  # G-0681d (N7-C3): it answered only after a repair
            if self.last.get(agent) is None and (agent in self.silent or agent in self.timed or agent in self.slow
                                                                              or agent in self.unavailable):
                judgeslice.note_silent(root, agent, self.subject)  # G-0715j (E41-02, E41-03): not seated on this subject again in this slice
            if agent in self.noreason:  # G-0705k (E37-16, e2e37: u-codex benched for an hour after three reasonless rejects): an answer, so the silent count starts again
                judgeslice.answered(root, agent)
            elif agent in self.silent:
                n = judgeslice.silent(root, agent)
                if n >= judgeslice.SILENT_LIMIT and judgelimit.mark(root, agent, until=int(time.time()) + SILENT_OUT_S, now=time.time()):
                    self.out(LINE_SILENT_OUT % (agent, n))
                    judgeslice.answered(root, agent)
            elif self.last.get(agent) is not None:
                judgeslice.answered(root, agent)
        except Exception:  # noqa: BLE001  a count never breaks a vote
            pass

    def _abstain(self, agent) -> str:
        """G-0681d: no usable answer is an abstention: no verdict is kept, the judge is out for this vote and the reserve sits in."""
        self.last[agent] = None
        self.bad.pop(agent, None)
        self.unavailable.add(agent)
        self.silent.add(agent)
        self._again = None
        return ""

    def _record_result(self, root, agent, asks_before, began) -> None:
        """G-0659: one record line of this judge run for the slice's agent results table. A seat that was not asked leaves none."""
        try:
            if self.per.get(agent, 0) <= asks_before or not (isinstance(root, (str, bytes)) or hasattr(root, "__fspath__")):
                return
            from umwayi import agentresults
            if self.why_word.get(agent) == "slice_over" and agent not in self.silent:  # G-0717y (E44-12, e2e44: told as `silent ask, cause unclear`): the slice time cut the ask; no silent mark, no results row
                self.cause[agent] = "slice_over"
                self.out(LINE_SLICE_OVER_CUT % (agent, round(time.monotonic() - began, 1)))
                return
            if self.last.get(agent) is not None and self.bad.get(agent) is not True:
                word = agentresults.OK
            elif agent in self.busy:
                word = "busy"  # E39-44: the run ended well, its end record met the logbook lock: no fault of the judge
            elif agent in self.slow:
                word = "slow_start"  # G-0681d (e2e33 said usage_limit for a slow start): the run's own exit class, before the mark file is read
            elif agent in self.silent:
                word = "unclear"
            elif self.why_word.get(agent) in WORD_CAUSE:
                word = WORD_CAUSE[self.why_word[agent]]  # G-0716q (E42-11, E42-12, E42-56): the real text of the refusal names the cause, never sign_in or usage_limit by default
            elif agent in judgelimit.out_today(root):
                word = "usage_limit"
            elif agent in self.limited:
                word = "usage_limit"  # E38-48 (e2e38: u-vibe exit 2 with limit words yes was told as sign_in): the cause of `umwayi/failcause.py` read the same words
            elif agent in self.hard:
                word = "sign_in"
            elif self.bad.get(agent) is True:
                word = "timeout" if agent in self.timed else "exit_nonzero"  # G-0666b: e2e 31 said `timeout` for an empty reply that left no verdict (exit 3): one cause word per run, from the exit class
            else:
                word = "unclear"
            took = time.monotonic() - began
            self.cause[agent] = word
            agentresults.record(root, agent, "judge", word, took)
            if word != agentresults.OK:
                self.out(LINE_SILENT_ASK % (agent, word, round(took, 1)))  # G-0706b (E37-12): e2e37 said five judges silent and nothing of why
        except Exception:  # noqa: BLE001  a record never breaks a vote
            pass

    def _run(self, root, agent, prompt, *args, **kw):
        self._again = None
        if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__"):
            try:
                gone = agent in judgelimit.out_today(root)
            except Exception:  # noqa: BLE001
                gone = False
            try:
                sliced = agent in judgeslice.out_slice(root)
            except Exception:  # noqa: BLE001
                sliced = False
            if sliced:  # G-0453: out for the slice (said once, when it went out): no ask, the seat is silent and the reserve sits in
                self.last[agent] = None
                return ""
            if gone:  # G-0446: out until its return time (G-0456), so no ask and no second ask: the seat is silent and the reserve sits in
                self.out(judgelimit.line(root, agent))
                self.last[agent] = None
                return ""
        if agent in self.unavailable:  # G-0446: out for this vote: not asked again
            self.last[agent] = None
            return ""
        try:
            if (isinstance(root, (str, bytes)) or hasattr(root, "__fspath__")) and judgeslice.take_refused(root, agent):
                self.out(LINE_LOCK_REASKED % agent)  # G-0684d (RC-07): the ask the lock refused is asked now, once
        except Exception:  # noqa: BLE001
            pass
        try:
            text = self._call(root, agent, self._with_shape(root, agent, prompt) if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__") else prompt, *args, **kw)
        except Exception as exc:  # noqa: BLE001
            if type(exc).__name__ != "TimeoutExpired":
                raise
            self.bad[agent] = True  # G-0453: a run that timed out gave no answer
            self.unavailable.add(agent)  # G-0446: a run that timed out is out for this vote, not an error of the whole vote
            return ""
        if agent in self.silent:
            return ""  # G-0681d: an abstention carries no text for the vote to read as a reject
        if agent in self.unavailable:
            self.last[agent] = None
            return text if isinstance(text, str) else ""
        if self._busy_again:  # G-0716s (E42-61): the end record met the logbook lock; the lock clears by itself, so one more ask after the wait of `umwayi/logwrite.py`
            self._busy_again = False
            logwrite.pause()
            try:
                text = self._call(root, agent, self._with_shape(root, agent, prompt) if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__") else prompt, *args, **kw)
            except Exception:  # noqa: BLE001  the extra ask never ends the vote: the judge counts as busy, as before
                self.unavailable.add(agent)
                self.busy.add(agent)
                self.last[agent] = None
                return ""
            if agent in self.silent:
                return ""
            if agent in self.unavailable:
                self.last[agent] = None
                return text if isinstance(text, str) else ""
        again, self._again = self._again, None
        if self.retry and again and agent not in self.retried and isinstance(prompt, str):
            self.retried.add(agent)
            try:
                found = _NONCE.findall(prompt)
                self.out(f"Panel judge {agent}: asking once more with the verdict line shape (why {again}).")
                tail = verdictwhy.reminder(found[-1])
                text = self._call(root, agent, self._short(root, agent, found[-1], tail + sources_reminder(prompt)) or prompt + "\n\n" + tail, *args, **kw)
            except Exception:  # noqa: BLE001  the extra ask never loses the first answer: it was a silent one, kept as it was
                pass
        if agent in self.silent:
            return ""
        if agent in self.unavailable:
            self.last[agent] = None
            return text if isinstance(text, str) else ""
        text = self._reason_gate(root, agent, prompt, text, args, kw)
        if agent in self.silent:
            return ""
        if agent in self.unavailable:
            self.last[agent] = None
            return text if isinstance(text, str) else ""
        return self._repair(root, agent, prompt, text, args, kw)

    def _no_reason(self, text, nonce) -> bool:
        """G-0702d: the reply holds a well formed reject with a code of REASON_CODES and no reason. Q-1881 (e2e51 lines 264, 266: a reply whose own verdict
        line already named a reason word was asked again, and the second reply had none): the short sentence of the verdict line counts as the reason
        when it names a fixed reason word (`carried_reason`), so a judge is never asked for what it said."""
        v = panel.parse_verdict(text, nonce) if isinstance(text, str) else None
        return v is not None and v.verdict == panel.REJECT and not carried_reason(v) and any(c in REASON_CODES for c in v.codes)

    def _reason_gate(self, root, agent, prompt, text, args, kw):
        """G-0702d (E36-02, Q-1412): a reject that gives no reason is asked once more for it. Still none: an abstention (unclear), so one
        judge that always says `unsafe` cannot split a vote. A reject with a reason, an accept and a reply with no verdict pass unchanged."""
        found = _NONCE.findall(prompt) if isinstance(prompt, str) else []
        if not found or not self.retry or not self._no_reason(text, found[-1]):
            return text
        if agent not in self.reasoned:
            self.reasoned.add(agent)
            self.out(LINE_REASON_ASK % (agent, ", ".join(c for c in (panel.parse_verdict(text, found[-1]).codes) if c in REASON_CODES)) + self._on())
            try:
                tail = REASON_REMINDER
                text = self._call(root, agent, self._short(root, agent, found[-1], tail) or prompt + "\n\n" + tail, *args, **kw)
            except Exception:  # noqa: BLE001  the extra ask never loses the first answer
                return text
            if not self._no_reason(text, found[-1]):
                return text
        self.out(LINE_NO_REASON % agent + self._on())
        self.noreason.add(agent)  # G-0705k (E37-16): it answered; the unclear count stands (G-0702d) but the judge is not benched for it
        return self._abstain(agent)

    def _short(self, root, agent, nonce, tail) -> str | None:
        """G-0477: the short repair prompt (`SAME_VOTE`, the tail, the nonce line) when the judge's last run left the vote in a resumed
        session of a platform that resumes (`shadow.JUDGE_RESUME_PLATFORMS`), else None (the full prompt goes again, as before)."""
        try:
            if not (isinstance(root, (str, bytes)) or hasattr(root, "__fspath__")):
                return None
            if shadow.cli_platforms_of(root, [agent])[0] not in shadow.JUDGE_RESUME_PLATFORMS:
                return None
            if judgeprime.session_state(root, agent) != "resumed":
                return None
        except Exception:  # noqa: BLE001  closed: the full prompt goes again
            return None
        return SAME_VOTE + tail + "\nNonce: " + nonce

    def _repair(self, root, agent, prompt, text, args, kw):
        """G-0446: a reply with no verdict word at all is asked for one word, once; if that gives nothing, the judge's vote is a real
        reject with the reason `unclear` (`GAVE_NOTHING`), never a silent one."""
        found = _NONCE.findall(prompt) if isinstance(prompt, str) else []
        if not found or not self.retry:
            return text
        if self._usable(text, found[-1]):
            return text
        if self.bad.get(agent) is True and agent in self.retried:  # G-0453: a run with a non-zero exit was asked once more already (the shape ask): no one word ask, the seat stays silent
            return text
        if agent in self.one_word:  # G-0681d: asked for one word already in this vote: no third ask, an abstention
            return self._abstain(agent)
        self.one_word.add(agent)
        try:
            self.out(f"Panel judge {agent}: asking once more for one word (accept or reject).")
        except Exception:  # noqa: BLE001  a line never breaks a vote
            pass
        try:
            said = self._call(root, agent, self._short(root, agent, found[-1], ONE_WORD) or prompt + "\n\n" + ONE_WORD, *args, **kw)
        except Exception:  # noqa: BLE001
            said = ""
        if agent in self.silent:
            return ""  # G-0681d: the one word ask gave nothing usable either: an abstention
        if agent in self.unavailable:
            self.last[agent] = None
            return said if isinstance(said, str) else ""
        if self._usable(said, found[-1]):
            return said
        return self._abstain(agent)

    @staticmethod
    def _usable(text, nonce) -> bool:
        """G-0715j (E41-13): a well formed line, or a verdict word read from the reply that is a reject. A word read as an ACCEPT is not usable."""
        v, how = panel.parse_lenient(text, nonce)
        return how == "strict" or (how == "read" and not panel.read_accept(v, how))

    def _not_ready(self, agent, why, reply="", code=None) -> bool:
        """G-0575: the readiness record (`roleseats.mark_not_ready`) of a judge whose run showed a fact the same ask will meet again. A fault here never changes the vote."""
        try:
            from umwayi import roleseats
            return roleseats.mark_not_ready(self.root, agent, why, reply, now=time.time(), cli=shadow.cli_platforms_of(self.root, [agent])[0], code=code, role="judge")
        except Exception:  # noqa: BLE001
            return False

    def _mark_limit(self, agent, reply, until=None, share=True) -> bool:
        """G-0456: the agent is out until the time its limit message names, else its helper's window, else one hour (a probe that failed again: one hour)."""
        try:
            plat = shadow.cli_platforms_of(self.root, [agent])[0]
        except Exception:  # noqa: BLE001
            plat = None
        now = time.time()
        if not judgelimit.mark(self.root, agent, until=until or limitwindows.parse_reset(reply, now), now=now, window=limitwindows.window_s(plat, now), share=share, text=reply if isinstance(reply, str) else ""):
            return False
        try:  # G-0465: a helper with no other agent free, or every model out, is out for the roles too, with the same return time
            from umwayi import modelturn, roleseats
            modelturn.mark_helper_after_judge_limit(self.root, agent, roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names").get(agent),
                                                    judgelimit.today(), now=now)
        except Exception:  # noqa: BLE001  the judge mark stands
            pass
        return True

    def _call(self, root, agent, prompt, *args, **kw):
        inner = self.inner or shadow._agent_run
        self.asks += 1
        self.per[agent] = self.per.get(agent, 0) + 1
        _bump(root, "runs")  # G-0499
        self.root = root
        self.subject = _subject_of(prompt) or self.subject  # G-0681d (N7-C6)
        shadow.forget_outcome()  # a fixed fact of an earlier run is never read for this one
        start, text, fault = self.clock(), None, None
        state = judgeprime.session_state(root, agent) if isinstance(root, (str, bytes)) or hasattr(root, "__fspath__") else None  # G-0449: before the run
        try:
            text = inner(root, agent, prompt, *args, **kw)
            return text
        except BaseException as exc:  # noqa: BLE001  said for the line only, then raised unchanged
            fault = type(exc).__name__
            raise
        finally:
            self._say(agent, prompt, text, round(self.clock() - start, 1), fault)
            if state is not None and not self._not_started():  # G-0716p (E42-20): no session line for an agent that was refused before it started
                try:
                    self.out(judgeprime.LINE_SESSION % (agent, state))  # G-0449: one fixed line per judge run, from the session record
                except Exception:  # noqa: BLE001  a line never breaks a vote
                    pass

    def _not_started(self) -> bool:
        """G-0716p (E42-20, e2e42 lines 85, 172, 195: `Session: u-bedrock-read-... new (judge run)` after `Agent was not started`): True when the run that
        just ended was refused before the agent began (exit class `refused`, or its last lines say it was not started). Never raises."""
        try:
            note = shadow.last_outcome()
            tail = [x for x in (note.get("tail") or ()) if isinstance(x, str)] if isinstance(note.get("tail"), (list, tuple)) else []
            return note.get("klass") == "refused" or any("was not started" in x for x in tail)
        except Exception:  # noqa: BLE001
            return False

    def _say(self, agent, prompt, text, took, fault) -> None:
        try:
            found = _NONCE.findall(prompt) if isinstance(prompt, str) else []
            v, how = panel.parse_lenient(text, found[-1]) if (found and isinstance(text, str)) else (None, "silent")
            if panel.read_accept(v, how):  # G-0715j (E41-13): no verdict line and an accept only read from the words: it is no accept; the same asks as for no verdict word
                self.out(LINE_NEVER_ACCEPT % agent + self._on())
                v, how = panel.Verdict(panel.REJECT, ("unclear",), panel.UNCLEAR_LINE), "unclear"
            if v is not None and v.verdict in ("accept", "reject") and how == "strict":
                self.last[agent] = v
                self.bad[agent] = False  # G-0453
                if isinstance(root_for_ledger := self.root, (str, bytes)) or hasattr(root_for_ledger, "__fspath__"):
                    from umwayi import sessionledger  # G-0450: the verdict word stays in the agent's ledger
                    sessionledger.note(root_for_ledger, agent, "judge", "verdict " + v.verdict)
                codes = _codes(v)
                if v.reason and self.root is not None:
                    judgeprime.keep_reason(self.root, agent, v)  # G-0471: the judge's own reason, in the private note only
                on = _subject_of(prompt)  # G-0640 (c): what the verdict is on
                said_why = ""
                if v.verdict == "reject":  # G-0686d (R3-12, e2e 34: rejects with `unsafe` and no reason in the log): the reject says whether the judge gave a reason (the text stays in the private note)
                    said_why = (" It gave no reason." if not carried_reason(v) else f" Reason word: {verdictwhy.reason_word(carried_reason(v))} (the text is kept in the private note).")  # G-0687e (R3-12): one fixed word, never the text
                self.out(f"Panel judge {agent}: answered with a verdict ({v.verdict}{', ' + codes if codes else ''})" + (f" on {on}." if on else ".") + said_why)
                return
            limit_text = shadow.limit_in(text)
            if how == "unclear" and v is not None and not limit_text and not (self.retry and bool(found) and agent not in self.one_word and agent not in self.unavailable):
                self.out(f"Panel judge {agent}: " + LINE_UNCLEAR + self._on())  # G-0681d: the last ask gave no verdict line: an abstention, not a reject
                self._abstain(agent)
                return
            if v is not None and v.verdict in ("accept", "reject") and not (how == "unclear" and limit_text):
                # G-0441: text with no verdict line is a verdict, not a silent judge; limit words with no verdict stay a LIMIT (below)
                self.last[agent] = v
                self.bad[agent] = False  # G-0453: text with a reading is an answer of the model
                more = how == "unclear" and self.retry and bool(found) and agent not in self.one_word and agent not in self.unavailable
                self.out(f"Panel judge {agent}: " + ((LINE_FIRST_UNCLEAR if more else LINE_UNCLEAR) if how == "unclear" else LINE_READ % v.verdict))  # G-0618: no count before the asks that follow
                if how == "unclear" and self.retry and agent not in self.retried and (note := shadow.last_outcome()) \
                        and note.get("why") == "ran" and note.get("exit") in (0, None) and not fault:
                    self._again = verdictwhy.why_not(text, found[-1]) or "unclear"  # the fixed word of why, as G-0415
                return
            if (shadow.last_outcome() or {}).get("klass") == "lock_busy" and not fault:
                # G-0677p: the run lock refused the ask twice. Nothing was asked of the model: no verdict is lost (an earlier real
                # verdict of this judge stays in `last`), no bad run is counted and no readiness mark is written.
                self.bad.pop(agent, None)
                self.unavailable.add(agent)
                self._again = None
                self.out((LINE_LOCK_BUSY % (agent, took)) + self._on())
                try:  # G-0681d (RC-07): the lost ask is queued for the next vote, with one fixed line and a count of the slice
                    n = judgeslice.tally(self.root, "lock_retry") if isinstance(self.root, (str, bytes)) or hasattr(self.root, "__fspath__") else 0
                    if n:
                        judgeslice.refuse(self.root, agent)  # G-0684d: recorded in the slice state, not only counted
                    self.out(LINE_LOCK_QUEUED % (agent, n or 1))
                except Exception:  # noqa: BLE001
                    pass
                return
            if (shadow.last_outcome() or {}).get("words") == "logbook_busy" and not fault:
                # G-0686d (R2-14, e2e 34): the run ended well but its end record met the logbook lock. No fault of the judge: no bad run, no readiness
                # mark, no hard stop; it sits out this vote only, like a busy run lock, and the next vote asks it again.
                self.bad.pop(agent, None)
                if agent not in self.busy_tried and self.last.get(agent) is None:  # G-0716s (E42-61): the first time, the end record is tried again after one wait
                    self.busy_tried.add(agent)
                    self._busy_again = True
                    self._again = None
                    self.out(LINE_BUSY_AGAIN % (agent, took, logwrite.RETRY_WAIT_S) + self._on())
                    return
                self.unavailable.add(agent)
                self.busy.add(agent)  # E39-44
                self._again = None
                holder = (shadow.last_outcome() or {}).get("holder")
                self.out((LINE_LOGBOOK_HOLDER % (agent, took, holder) if holder else LINE_LOGBOOK_BUSY % (agent, took)) + self._on())
                return
            self.last[agent] = None
            note = shadow.last_outcome()
            reply = text if isinstance(text, str) else ""
            limit = bool(note.get("limit")) or shadow.limit_in(reply)
            code = note.get("exit")
            why = note.get("why") or "none"
            word = verdictwhy.why_not(reply, found[-1], fault) if found else None  # G-0415: a fixed word, never reply text
            klass = note.get("klass")
            if (isinstance(code, int) and code != 0 and klass != "usage_limit" and not limit) or fault == "TimeoutExpired":
                self.bad[agent] = True  # G-0453
                if klass == "no_login" and isinstance(code, int):
                    self.hard.add(agent)  # G-0471
                    if note.get("ready") == "sign_in":  # G-0580: a sign in line of the error stream, not a word in the reply
                        self._not_ready(agent, "sign_in", reply)  # G-0575: no role draw takes it until it signs in again
            else:
                self.bad.pop(agent, None)  # no answer, but not a failed run either: it neither counts nor resets
            if fault == verdictwhy.TIMEOUT_FAULT or klass == "timed_out":
                self.timed.add(agent)  # G-0666b
            refused_limit = klass == "usage_limit" or (klass == "refused" and note.get("words") == "limit")  # G-0618: a limit class or a refusal for the limit: the line says limit words yes
            seen = [x for x in (note.get("tail") or ()) if isinstance(x, str)] if isinstance(note.get("tail"), (list, tuple)) else []
            try:  # E38-48: the one classifier reads the reply and the helper's last lines; usage words in a failed run make the cause usage_limit
                from umwayi import failcause
                if isinstance(code, int) and code != 0 and failcause.classify("", code, "\n".join([reply[-2000:]] + seen))[0] == failcause.OUT_OF_USAGE:
                    self.limited.add(agent)
                elif klass == "refused" and note.get("words") == "limit":
                    self.limited.add(agent)
            except Exception:  # noqa: BLE001  a cause word never breaks a vote
                pass
            plat = ""
            try:  # G-0672: a Copilot or Codex run that exits with a code and printed no reply is told as `no answer (exit N)`
                plat = (shadow.cli_platforms_of(self.root, [agent])[0] or "") if self.root is not None else ""
            except Exception:  # noqa: BLE001
                plat = ""
            no_answer = (plat in NO_ANSWER_PLATFORMS and isinstance(code, int) and not isinstance(code, bool) and code != 0 and not reply.strip()
                         and klass != "usage_limit" and not limit and not fault and why == "ran" and not note.get("words") and not note.get("ready") and klass != "no_login")
            self.out(f"Panel judge {agent}: no verdict line (reply {len(reply)} chars, took {took} s{_split(note.get('split'))}, "
                     f"exit {code if isinstance(code, int) else 'none'}, run {why}, limit words: {'yes' if limit or refused_limit else 'no'}, "
                     f"error class {fault or 'none'}" + (f", exit class {klass}" if klass else "") + ")"
                     + (f", no answer (exit {code})" if no_answer else "")
                     + (f", why {word}." if word else ".")
                     + (f" Helper's last lines: {' | '.join(seen)}" if seen else "") + self._on())  # G-0672 (Q-1353): redacted in shadow, so the cause shows
            if no_answer:
                self.bad[agent] = True
                self.unavailable.add(agent)  # out for this vote: asking again meets the same exit
                self._again = None
                self._not_ready(agent, "exit_2", code=code if isinstance(code, int) else None)  # G-0677u: the real exit code is kept for the seat line; G-0672: the readiness mark draws it out of the roles for the cool time, as a builder that exits 2
            if fault == verdictwhy.TIMEOUT_FAULT:  # G-0481: a timeout, said once with where the seconds went; the judge is not asked again in this vote
                _bump(self.root, "timeout")  # G-0499
                sp = note.get("split") if isinstance(note.get("split"), dict) else {}
                self.out(verdictwhy.LINE_TIMEOUT % (agent, took, f" (primer {round(float(sp.get('primer') or 0), 1)} s, ask {round(float(sp.get('run') or 0), 1)} s)"))
            if klass == "refused" and code in (2, 3) and note.get("words") in WORD_CAUSE and not fault:
                self.why_word[agent] = note["words"]  # G-0716q
                if note["words"] == "rules" and (isinstance(self.root, (str, bytes)) or hasattr(self.root, "__fspath__")):
                    judgeslice.tally(self.root, "rule_refused")  # G-0716u (guide G-0410 note 7): counted for the slice end line
            if self.why_word.get(agent) == "interrupted":  # G-0716q (E42-56): a run cut by an interrupt is no fault of the judge: no bad run, no hard stop, out for this vote only
                self.bad.pop(agent, None)
                self.unavailable.add(agent)
                self._again = None
                self.out(LINE_INTERRUPTED % agent)
            elif self.why_word.get(agent) == "session_busy":  # N52 (e2e58 G3: vibe `Session is already open` was told as a usage limit and the judge was out for the slice): no bad run, no hard stop; out for this vote only, the next ask uses a fresh session
                self.bad.pop(agent, None)
                self.unavailable.add(agent)
                self._again = None
                self.out(LINE_SESSION_BUSY % agent)
            elif self.why_word.get(agent) == "approval_policy":  # Q-1875: the run is set to ask a person for approval: not a usage limit, no bad run, no mark; out for this vote only
                self.bad.pop(agent, None)
                self.unavailable.add(agent)
                self._again = None
                self.out(LINE_APPROVAL % agent)
            elif klass == "refused" and code in (2, 3) and note.get("words") and not fault:
                self.bad[agent] = True  # G-0472: `agent run` itself refused the run, and the same ask is refused again: the first one ends the judge for the slice
                self.hard.add(agent)
                self.out(LINE_REFUSED % (agent, note["words"]))
                if note["words"] == "gate" and any("not signed in" in x.lower() for x in seen):
                    self._not_ready(agent, "sign_in", reply)  # N47 (Q-1963: u-guide, `login: not signed in`, was drawn again): the gate said it, so no draw seats it until it signs in again
                if note.get("words") == "limit" and note.get("until") and self.root is not None:
                    # G-0686d (R1-22): the refusal for a limit names its return time (`Resets in 135h42m22s` read as one hour before): the judge is out until then
                    self._mark_limit(agent, reply, note.get("until"))
                    if note.get("cut_h"):
                        self.out(LINE_RESET_CUT % (agent, note["cut_h"], limitwindows.MAX_WAIT_S // 3600))
            if why == "slice_over":  # G-0481: no ask started, or the slice deadline cut it: not a failure of the judge, it does not count
                self.why_word[agent] = "slice_over"  # G-0717y (E44-12): the result line names it; it is not a silent ask
                self.bad.pop(agent, None)
                self.unavailable.add(agent)
                self._again = None
                self.out(LINE_SLICE_OVER % agent)
                return
            if klass in UNAVAILABLE or fault == "TimeoutExpired" or why in ("seat_fault", "not_seated", "no_finish") \
                    or (limit and not fault):  # limit words and no verdict at all: a limit (G-0442), out for this vote
                if limit and klass in (None, "other") and why == "ran" and isinstance(code, int) and code != 0:
                    klass = "usage_limit"  # limit words and a bad exit: the usage limit, named as one (G-0455: also when the exit class said `other`, as for Droid's 402)
                self.unavailable.add(agent)  # G-0446: out for this vote; the rotation seats another helper and the vote is asked again
                self._again = None
            sp0 = note.get("split") if isinstance(note.get("split"), dict) else {}
            if klass in ("usage_limit", "refused") and not fault and float(sp0.get("primer") or 0) > judgeprime.PRIMER_SLOW_S:
                # G-0507 (e2e twelve: 60.6 s of primer for a 402): a slow primer that ends in a refusal ends the judge for the slice at once
                if klass == "refused" and self.root is not None:
                    self._mark_limit(agent, reply, note.get("until"))
                self.bad[agent] = True
                self.hard.add(agent)
                self.unavailable.add(agent)
                self._again = None
                self.out((LINE_SLOW_PRIMER_LIMIT if klass == "usage_limit" else LINE_SLOW_PRIMER) % (agent, round(float(sp0.get("primer") or 0), 1)))  # G-0647: a usage limit is not told as a refusal
            if klass == "slow_start":
                self.slow.add(agent)
            if klass == "slow_start" and not fault:  # G-0486: unavailable at once; it never counted as a timeout above (no exit code, no fault)
                self.unavailable.add(agent)
                self._again = None
                _bump(self.root, "slow_start")  # G-0499: counted for this vote even when no mark is written
                self.out(LINE_SLOW_START % (agent, took))
                if self.root is not None and (agent in self.limited or agent in judgelimit.out_today(self.root)):
                    pass  # N47: a run that shows usage words is a limit, not a slow start: it is not counted against the account
                elif self.root is not None:
                    n_slow = judgeslice.note_slow_start(self.root, agent) if isinstance(self.root, (str, bytes)) or hasattr(self.root, "__fspath__") else 0
                    why_not = slow_refusal(self.root, agent)  # G-0499: timing alone never leaves fewer than two judges
                    if n_slow >= judgeslice.SLOW_TWICE:
                        # N47 (Q-1961, e2e58): the second cut in this slice is no timing accident: the judge is out for the slice at once, whatever the count of free judges
                        judgeslice.note_cause(self.root, agent, "slow_start")
                        judgeslice.fail(self.root, agent, immediate=True)
                        self.out(LINE_SLOW_TWICE % (agent, n_slow))
                    elif why_not:
                        self.out(LINE_SLOW_KEPT % (agent, why_not))
                    else:
                        until = int(time.time()) + SLOW_START_OUT_S
                        if self._mark_limit(agent, "", until, share=False):  # out for one hour in the same file as a limit (G-0686d: a slow start is not a shared quota)
                            from umwayi import roleseats
                            roleseats.set_mark(self.root, SLOW_FILE, "names", agent, until)
                            self.out(LINE_SLOW_OUT % agent)
            elif klass == "usage_limit" and not fault and self.root is not None and self._mark_limit(agent, reply, note.get("until")):
                if not note.get("until") and not limitwindows.parse_reset(reply, time.time()):
                    judgeprime.note_refusal(self.root, agent, out=self.out)  # G-0507, N42: no return time was read: a second refusal inside 24 hours holds the agent out for 6 hours
                self.out(judgelimit.line(self.root, agent))  # G-0446, G-0456: out until its return time; after it the next ask is the probe
            elif agent in self.unavailable:
                pass
            elif word and not fault and not limit and why == "ran" and code in (0, None):
                self._again = word  # G-0415: the run ended well and said nothing usable: one more ask is worth it
            elif not fault and not limit and why == "ran" and code == 2 and klass and klass not in verdictwhy.NO_RETRY:
                self._again = klass  # G-0425 (Q-1188): a bad exit of a kind that can pass (not a sign in, a model or an argument): one more ask
            if self.root is not None and agent not in self.noted:  # G-0400 (Q-1154): the same facts, kept for the next plan and vote
                self.noted.add(agent)
                failurectx.note(self.root, "silent_judge", agent=agent, cls="usage_limit" if limit else "no_answer",
                                code=code if isinstance(code, int) else None, seconds=took, limit=limit)
        except Exception:  # noqa: BLE001  a line about a judge never breaks a vote
            pass

    def next_vote(self) -> None:
        """G-0706b (E37-12, e2e37 10:48:25: five judges silent in 16 asks): one JudgeLog serves every row of a queue pass, so a judge that was out for the
        first row stayed out for all later ones, and each later call still counted as one more silent vote (`_streak`) with no ask at all. A new row is a new
        vote: the per vote sets start again. The files (`judgeslice`, `judgelimit`) keep what is out for the slice or the hour. Never raises."""
        for name in ("unavailable", "silent", "slow", "hard", "timed", "retried", "one_word", "reasoned", "noreason", "noted", "busy_tried", "busy"):
            try:
                getattr(self, name).clear()
            except Exception:  # noqa: BLE001
                pass
        self.bad.clear()
        self.why_word.clear()
        self._again = None

    def expect(self, *agents) -> None:
        """G-0654: name the judges of a round before they run, in the order the vote says them. Never raises."""
        for a in agents:
            if a not in self.order:
                self.order.append(a)

    def counts_none(self, agent) -> None:
        """G-0677p: the verdict of `agent` was refused after the ask (an accept with no research): it counts as none, and the vote line says so
        instead of the accept that was read first."""
        self.last[agent] = None
        self.__dict__.setdefault("none_for", set()).add(agent)

    def note_helper_pair(self) -> None:
        """G-0715g (guide G-0404 ask 5, Q-1576): a vote of exactly two judges that are agents of ONE helper counts as `helper_pair` in the slice file, and as
        `helper_yes` when both said accept. A split, a reject or a silent judge is no yes: the pair waits. The slice end line prints both counts. Never raises."""
        try:
            if self.root is None or len(self.last) != 2:
                return
            names = list(self.last)
            plats = shadow.platforms_of(self.root, names)
            if plats[0] is None or plats[0] != plats[1]:
                return
            judgeslice.tally(self.root, "helper_pair")
            if all(getattr(v, "verdict", None) == "accept" for v in self.last.values()):
                judgeslice.tally(self.root, "helper_yes")
        except Exception:  # noqa: BLE001
            pass

    def summary(self, subject: str) -> None:
        """One line with every judge asked and what each said; nothing when no judge was asked through this wrapper."""
        try:
            if not self.asks:
                return
            self.note_helper_pair()
            parts = []
            rank = {a: i for i, a in enumerate(self.order)}
            for agent, v in sorted(self.last.items(), key=lambda kv: rank.get(kv[0], len(rank))):
                parts.append((f"{agent} none (no research, counted as none)" if agent in self.__dict__.get("none_for", ()) else f"{agent} silent") if v is None else f"{agent} {v.verdict} ({_codes(v) or 'no code'})")
            more = []  # G-0640 (f): why the number is what it is
            if self.asks > 3 and len(self.per) > 1:
                more.append("asks by judge: " + ", ".join(f"{a} {n}" for a, n in sorted(self.per.items(), key=lambda kv: rank.get(kv[0], len(rank)))))  # G-0670: the same judge order as the vote line, whichever judge ran first
            total = judgecache.add_runs(self.root, subject, self.asks) if self.root is not None else self.asks
            if total > self.asks:
                more.append(f"{total} judge runs on it in this slice, over all its votes and rechecks")
            if (reused := judgecache.take_reused(self.mark)) > 0:
                more.append(f"{reused} answer{'s' if reused != 1 else ''} reused from this slice, not asked again")
            self.out(f"Panel vote of {subject}: {', '.join(parts)}; {self.asks} ask{'s' if self.asks != 1 else ''}"
                     + (f" ({'; '.join(more)})." if more else "."))
        except Exception:  # noqa: BLE001
            pass
