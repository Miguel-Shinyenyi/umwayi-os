"""G-0446 (the owner, 2026-12-22: silent judges are the major issue, "if a session is maintained and resumed it answers just as
before"): what a judge run is given before its vote, and what is kept when it says nothing.

1. THE PRIMER. A judge seat holder resumes its helper's one session (`umwayi/helpersession.py`), so a vote prompt lands in a session
   that may have answered a long line of other work. Before a judge's FIRST vote of a session (a new session, a session not primed
   today, or another helper in the seat), one short turn in the same session teaches the answer shape: its role, the verdict line
   with one worked example in the real form of the nonce, and `Always end with one verdict line, even when unsure.` The reply is
   thrown away and is no vote. A primer that fails never fails the vote. The record of the session (`.umwayi/sessions/NAME.json`)
   keeps `judge_primed` with the day, so one primer goes out per session and day, not per vote. A helper whose platform has no
   resumable session of this kind gets the same shape lines in front of the vote prompt itself, on every vote.
2. THE PRIVATE LOG. A judge run that exits badly or whose output holds no verdict tag leaves one note in `.umwayi/panel-judge-why.log`
   (0600, the last 200 lines, scrubbed, never in git, never in the slice log): the day, the judge, the exit code, the seconds, the
   exit class and the last six lines of the run, each cut to 200 characters.

This module starts no program: the caller hands it `turn(text)`, which runs one turn of the helper and returns its exit code."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from umwayi import helpersession, panel, scribe, sessionfacts

OFF = "UMWAYI_JUDGE_PRIMER"  # `0` turns the primer off
PRIMER_ASK = "This is a primer for your role, not a vote. Reply with the single word ready."
EXAMPLE_NONCE = "0123456789abcdef"  # the form of a real nonce: 16 hex digits (`secrets.token_hex(8)`)
SHAPE = (
    "Your role: you are a judge on a panel. You only read. You never write a file and never run a command that writes.\n"
    f"Each vote ends with exactly one verdict line, and nothing after it: {panel.TAG} NONCE "
    '{"verdict": "accept" or "reject", "codes": [...], "line": "one short sentence"}\n'
    "NONCE is the 16 digit word the vote gives on its last line. An accept has the one code ok. A reject uses codes of the vote's list.\n"
    f'Example with a made up nonce: {panel.TAG} {EXAMPLE_NONCE} {{"verdict": "accept", "codes": ["ok"], "line": "The change does what it says."}}\n'
    "Always end with one verdict line, even when unsure."
)
LINE_NEW = "Panel: judge %s session primed (new session)."
LINE_NEW_DAY = "Panel: judge %s session primed (resumed, first vote of the day)."  # G-0681d: one meaning, a primer that ran
LINE_HELD = "Panel: judge %s session primed (resumed, already primed)."  # G-0681d: kept for tests of old text; no longer said (a line only when priming did work, as a CI log folds a step that did nothing)
LINE_FAILED = "Panel: judge %s session primer failed, the vote goes on."
LINE_OUT = "Panel: judge %s primer ended in %s, the vote is not asked."  # G-0476: a fixed class word, never the run's text
OUT_CLASSES = ("usage_limit", "refused", "no_login")  # G-0476: a primer that ends so makes the ask fail at once too: it is not sent


PRIMER_SLOW_S = 45  # G-0507 (e2e twelve: droid spent 60.6 s on a primer that ended in a 402): a primer slower than this that ends in a refusal ends the judge for the slice
HOLD_S = 6 * 3600  # G-0507: an agent that refused with `used up` words and no return time, asked again after its first mark, is held out this long
REFUSED_FILE = ".umwayi/judges-refused.json"  # G-0507: per agent, the epoch until which a refusal with no return time counts (24 hours)
REFUSED_WINDOW_S = 24 * 3600
LINE_HOLD = "Panel judge %s: held out for 6 hours after a refusal without a return time"  # G-0681d: the time and the tag come from the said line (`shadow.SAY`), not from the text
LINE_AGAIN = "Panel judge %s: asked again after its mark ended (refusal note kept, a second refusal holds it 6 hours)"
LINE_SKIP = "Panel judge %s: primer skipped, it is out until %s."


class Out(str):
    """G-0476: the vote prompt of a judge whose primer turn ended in one of OUT_CLASSES. The caller does not send it: the primer's own run
    stands for the ask, so the judge is marked out at once and the 62 s of the primer are not spent twice. `klass` is the class word."""
    klass = None
    skipped = False  # G-0507: True when no primer ran at all (the agent's mark said it is out)
    back = None  # G-0507: the return epoch of a skipped agent


WHY_FILE = ".umwayi/panel-judge-why.log"
WHY_LINES = 200
WHY_TAIL = 6
VOTE_START = "You are a judge"
# G-0455: helpers whose prompt is one argv word (`copilot -p TEXT`, `codex exec TEXT`, `vibe -p`, `kimi -p`, `hermes chat -q`, `droid exec`):
# no prompt on stdin (copilot reads piped stdin as context only). A long vote prompt may lose its tail there, so these get the verdict line
# instruction at the top as well and a smaller data block.
ARGV_PROMPT_PLATFORMS = ("copilot", "vibe", "kimi", "hermes", "codex", "droid")
ARGV_DATA_CAP = 6 * 1024  # bytes of the context blocks (main goal, context, code map) in a vote prompt for such a helper
TOP_LINE = "Your reply must end with one verdict line that starts with %s. Its exact shape is given at the end of this prompt." % panel.TAG


def is_argv_platform(platform) -> bool:
    return platform in ARGV_PROMPT_PLATFORMS


def cap_data(text: str, platform) -> str:
    """The context blocks cut to ARGV_DATA_CAP bytes for a helper that takes its prompt as one argv word; any other helper gets them whole."""
    if not is_argv_platform(platform) or len(text.encode("utf-8")) <= ARGV_DATA_CAP:
        return text
    return text.encode("utf-8")[:ARGV_DATA_CAP].decode("utf-8", "ignore").rstrip() + "\n(cut: this helper takes a short prompt)"


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def is_vote(prompt) -> bool:
    return isinstance(prompt, str) and prompt.startswith(VOTE_START)


def primer_text() -> str:
    return "Primer, no vote yet.\n" + SHAPE + "\n" + PRIMER_ASK


def with_shape(prompt: str) -> str:
    """The vote prompt with the shape lines in front (for a helper that cannot hold a separate primer turn)."""
    return "Answer shape of a judge:\n" + SHAPE + "\n\n" + prompt


def _session(root, helper):
    """(record key, platform, takes part) of the helper's session, or None when agents.yaml cannot be read."""
    try:
        from umwayi import agents
        a = agents.find(agents.load(root), helper)
        platform = a.platform
        if not helpersession.applies(platform, getattr(a, "session", None)):
            return platform, None
        return platform, helpersession.session_name(helper, platform)
    except Exception:  # noqa: BLE001  closed: the vote is asked as before
        return None


def _opencode_state(root, helper, platform) -> str:
    """G-0674a (F11, Q-1334, Q-1339; e2e 31 said `u-opencode none (judge run)` after every verdict): an OpenCode agent has no session record of
    `helpersession` (its CLI is started only as `opencode acp`, never as `opencode run --session`, `agents.py:1826`), but a run over ACP loads
    the id of its last session from its own database (`agents._acp_run` calls `opencodesession.saved_id`, G-0450). So a judge of that platform
    is `resumed` when that id is kept for its folder, `new` when the agent has its own database and no id yet, `none` otherwise. Never raises."""
    try:
        if platform != "opencode" or os.environ.get("UMWAYI_OPENCODE_OWN_DB") == "0":
            return "none"
        from umwayi import agents, opencodesession
        a = agents.find(agents.load(root), helper)
        return "resumed" if opencodesession.saved_id(root, helper, a.workdir) else "new"
    except Exception:  # noqa: BLE001
        return "none"


def session_state(root, helper):
    """G-0449: `new`, `resumed` or `none` for the session a judge run of `helper` uses, read from the session record (counts and keys,
    never text), or None when agents.yaml cannot say. Never raises."""
    try:
        found = _session(root, helper)
        if found is None:
            return None
        key = found[1]
        if key is None:
            return _opencode_state(root, helper, found[0])  # G-0674a (F11, Q-1334, Q-1339)
        record = helpersession.read_record(root, key)
        return "resumed" if record and record.get("count", 0) > 0 else "new"
    except Exception:  # noqa: BLE001
        return None


LINE_SESSION = "Session: %s %s (judge run)"


def note_refusal(root, name, now=None, out=None) -> bool:
    """G-0507: `name` refused with `used up` words and no return time could be read. Kept for 24 hours as the epoch at which the note ends.
    N42 (E57-10): when a live note exists already, this is the SECOND such refusal inside 24 hours: the agent is held out for HOLD_S (a mark in
    `judges-at-limit.json`), the note is used up and `out` (optional) says LINE_HOLD. The first refusal only writes the note; the first mark that
    ends returns the agent to the rotation and its next ask is the probe. Names and times only. False when it cannot be written; never raises."""
    try:
        from umwayi import roleseats
        t = time.time() if now is None else now
        notes = roleseats.read_until(root, REFUSED_FILE, "names", t)
        if notes.get(name, 0) > t:
            roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", name, until=int(t) + HOLD_S, now=t)
            notes[name] = int(t) - 1  # used up: the hold is given once per second refusal
            ok = roleseats._write_until(root, REFUSED_FILE, notes, t)
            if out is not None:
                out(LINE_HOLD % name)
            return ok
        return roleseats.set_mark(root, REFUSED_FILE, "names", name, until=int(t) + REFUSED_WINDOW_S, now=t)
    except Exception:  # noqa: BLE001
        return False


def asked_again(root, names, out=print, now=None) -> bool:
    """N42 (E57-10): says LINE_AGAIN for the first of `names` that has a live refusal note and no live mark (its first mark ended: it is asked
    again, and a second refusal holds it). Reads only. Never raises."""
    try:
        from umwayi import roleseats
        t = time.time() if now is None else now
        marks = roleseats.read_until(root, roleseats.LIMIT_FILE, "names", t)
        notes = roleseats.read_until(root, REFUSED_FILE, "names", t)
        for n in names:
            if isinstance(n, str) and notes.get(n, 0) > t and marks.get(n, 0) <= t:
                out(LINE_AGAIN % n)
                return True
        return False
    except Exception:  # noqa: BLE001
        return False


def precheck(root, names, out=print, now=None):
    """G-0507: before a primer runs. Returns the return epoch when one of `names` is out now (its mark in `.umwayi/judges-at-limit.json`
    is in the future), so the primer and the ask are both skipped. None when the agent may go on.
    N42 (E57-10; it held u-codex out 6 hours in e2e57 with no ask): a refusal note alone holds nobody. The hold is written by `note_refusal`
    when a second refusal arrives. Never raises."""
    try:
        from umwayi import roleseats
        t = time.time() if now is None else now
        marks = roleseats.read_until(root, roleseats.LIMIT_FILE, "names", t)
        for n in names:
            if isinstance(n, str) and marks.get(n, 0) > t:
                return marks[n]
        return None
    except Exception:  # noqa: BLE001  closed: the primer runs as before
        return None


def hold_due(root, names, out=print, now=None) -> set:
    """G-0618 (e2e 28: u-droid was drawn, then held out at its own primer, and its empty reply took a seat): the names among `names` that
    `precheck` holds out now. The draw leaves them out before any primer or ask, so a held judge is never primed and the next one is drawn.
    Reads only: it writes nothing (`note_refusal` writes the hold at a second refusal). Never raises."""
    found = set()
    try:
        for n in names or ():
            if isinstance(n, str) and precheck(root, [n], out, now) is not None:
                found.add(n)
    except Exception:  # noqa: BLE001  closed: nobody is left out
        return set()
    return found


def before_vote(root, name: str, helper: str, prompt: str, turn, resume_platforms, out=print, ended=None, now=None) -> str:
    """The prompt to send for this vote. May run the primer turn first through `turn(text)` (exit code, or an exception). Never raises.
    G-0476: `ended()` (optional) names the class word of the primer run after a bad exit; one of OUT_CLASSES returns an `Out` prompt."""
    try:
        if os.environ.get(OFF) == "0" or not is_vote(prompt):
            return prompt
        found = _session(root, helper)
        if found is None:
            return prompt
        platform, key = found
        back = precheck(root, [n for n in dict.fromkeys((helper, name))], out, now)  # G-0507: an agent that is out is not primed: no 60 s spent
        if back is not None:
            from umwayi import limitwindows
            out(LINE_SKIP % (helper, limitwindows.back_text(back)))
            gone = Out(prompt)
            gone.klass, gone.skipped, gone.back = "usage_limit", True, back
            return gone
        asked_again(root, [n for n in dict.fromkeys((helper, name))], out, now)  # N42 (E57-10)
        if key is None or platform not in resume_platforms:
            return with_shape(prompt)
        record = helpersession.read_record(root, key)
        day = today()
        resumed = bool(record and record.get("count", 0) > 0)
        if resumed and record.get(helpersession.PRIMED_KEY) == day:
            return prompt  # G-0681d: priming did no work, so no line (the two lines "not primed today" and "already primed" disagreed in e2e33)
        try:
            ok = turn(primer_text()) == 0
        except Exception:  # noqa: BLE001  a primer that fails never fails the vote
            ok = False
        try:
            klass = None if ok or ended is None else ended()
        except Exception:  # noqa: BLE001
            klass = None
        if klass in OUT_CLASSES:
            out(LINE_OUT % (name, klass))
            gone = Out(prompt)
            gone.klass = klass
            return gone
        if ok and helpersession.set_judge_primed(root, key, day):
            out((LINE_NEW_DAY if resumed else LINE_NEW) % name)
        else:
            out(LINE_FAILED % name)
        return prompt
    except Exception:  # noqa: BLE001
        return prompt


def _append_note(root, new) -> bool:
    """Append lines to the private note (0600, last WHY_LINES lines). Raises on a fault: callers catch."""
    path = Path(root) / WHY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        old = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        old = []
    keep = (old + list(new))[-WHY_LINES:]
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.write(fd, ("\n".join(keep) + "\n").encode("utf-8", "replace"))
    finally:
        os.close(fd)
    os.replace(tmp, path)
    return True


def keep_reason(root, name, verdict, now=None) -> bool:
    """G-0471: the judge's own reason (scrubbed and capped by `panel.scrub_reason`) as one line of the private note `WHY_FILE`
    (0600, same file and cap as `keep_why`). True when written. Nothing when the verdict has no reason. A fault here is never an error."""
    try:
        reason = panel.scrub_reason(getattr(verdict, "reason", ""))
        if not reason:
            return False
        home, user = os.path.expanduser("~"), os.environ.get("USER", "")
        reason = sessionfacts._scrub(reason, home, user)[:panel.MAX_REASON]
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))
        return _append_note(root, ["%s judge %s: %s, reason: %s" % (day, name, verdict.verdict, reason)])
    except Exception:  # noqa: BLE001
        return False


SHAPE_HEAD = 200  # G-0480: characters of the reply kept in the shape line of the private note
_MODEL_KEY = re.compile(r'"model"\s*:\s*"([A-Za-z0-9._:/-]{1,64})"')


def reply_shape(reply, stdout=None, code=None) -> str:
    """G-0480 (e2e eleven: Copilot judged in prose with no tag line 14 times and the real shape on Modal was unknown): ONE line, for the
    private note only, that shows the shape of a reply with no verdict tag: its first 200 characters (scrubbed by `scribe.scrub_message`),
    its length, its number of lines, whether any line starts with a verdict word, the model name when the JSONL output names one, and the
    helper's exit code. Total: never raises."""
    try:
        text = reply if isinstance(reply, str) else ""
        words = ("accept", "reject", "approve", "refuse", "yes", "no")
        starts = any((ln.strip().lstrip("*>`#- ").lower().split(None, 1) or [""])[0].strip(".,:;!*`") in words for ln in text.splitlines())
        found = _MODEL_KEY.search(stdout if isinstance(stdout, str) else text)
        head = scribe.scrub_message(" ".join(text[:SHAPE_HEAD * 3].split()), SHAPE_HEAD)
        return "  shape: %d chars, %d lines, verdict word at a line start: %s, model %s, exit %s, head: %s" % (
            len(text), len(text.splitlines()), "yes" if starts else "no", found.group(1) if found else "none",
            code if isinstance(code, int) and not isinstance(code, bool) else "none", head[:SHAPE_HEAD])
    except Exception:  # noqa: BLE001
        return "  shape: unreadable"


def keep_why(root, name, code, seconds, klass, text, now=None, words=None, reply=None, stdout=None) -> bool:
    """Private note of a judge run that was silent or had no verdict tag. True when written. A fault here is never an error.
    G-0480: with `reply` (the answer the vote reads) the note also has one `shape:` line (see `reply_shape`); a reply with no text adds none."""
    try:
        home, user = os.path.expanduser("~"), os.environ.get("USER", "")
        tail = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()][-WHY_TAIL:]
        head = "%s judge %s: exit %s, %.1f s, class %s" % (
            time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now)), name,
            code if isinstance(code, int) and not isinstance(code, bool) else "none", seconds, klass or "none")
        if isinstance(words, str) and words:  # G-0472: the fixed words of a refusal by `agent run`
            head += ", refused by agent run (%s)" % words
        new = [head] + ["  line, data: " + sessionfacts._scrub(ln, home, user)[:200] for ln in tail]
        if isinstance(reply, str) and reply.strip():
            new.append(reply_shape(reply, stdout, code))
        return _append_note(root, new)
    except Exception:  # noqa: BLE001
        return False
