"""G-0453: a judge that gives no answer twice in a row is out for the rest of the slice.

`.umwayi/judges-out-slice.json` (0600) holds the slice stamp, a count of bad runs in a row per judge name and the names that are
out for this slice. A bad run is a judge run that ended with a non-zero exit and no verdict. A judge that answered resets its
count. A new slice stamp (`begin`) starts the file again. The draw of the judges leaves an out judge out and a reserve sits in
(`deploy/shadow.py`); `deploy/judgelog.py` asks it no more. Names, counts and the stamp only, never any text. Nothing here
starts a program."""
from __future__ import annotations

import json
import re
from pathlib import Path

from umwayi import fsutil
from umwayi.errors import UmwayiError

FILE = ".umwayi/judges-out-slice.json"
LINE = "Panel: judge %s gave no answer twice in a row, it is out for this slice."
LINE_NOW = "Panel: judge %s is out for this slice after one run (cause %s)."  # G-0716q (E42-12): a run that asking again cannot mend is not `twice in a row`
LIMIT = 2  # bad runs in a row that put a judge out for the slice
MAX_NAMES = 32
# G-0618 (e2e 28: `Judge runs: 5` after ten answered votes, `4 votes` and `2 votes` for one slice): the review lane is a program of its own, so a
# counter in memory counts one program. These counts live in the slice file, the one place every program of the slice reads and writes.
TALLY_KEYS = ("runs", "slow_start", "timeout", "votes", "turns", "lock_retry", "seated", "twice", "helper_pair", "helper_yes", "rule_refused")  # G-0714e: seated, the votes whose seats were drawn; twice, those that seated one agent in two seats. G-0715g: helper_pair, the votes whose two judges were agents of one helper; helper_yes, those that ended with both yes. G-0681d: lock_retry, asks lost to the run lock and queued for the next vote
MAX_SAID = 400  # G-0666b: keys of lines said once in the slice
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _read(root) -> dict:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        count = {n: c for n, c in (data.get("count") or {}).items()
                 if isinstance(n, str) and _NAME.fullmatch(n) and isinstance(c, int) and not isinstance(c, bool) and 0 < c < 1000}
        names = [n for n in (data.get("out") or []) if isinstance(n, str) and _NAME.fullmatch(n)]
        tally = {k: v for k, v in (data.get("tally") or {}).items()
                 if k in TALLY_KEYS and isinstance(v, int) and not isinstance(v, bool) and 0 < v < 10 ** 6}
        said = [k for k in (data.get("said") or []) if isinstance(k, str) and len(k) <= 120][:MAX_SAID]
        refused = [n for n in (data.get("refused") or []) if isinstance(n, str) and _NAME.fullmatch(n)]
        return {"slice": str(data.get("slice") or ""), "count": count, "out": sorted(set(names))[:MAX_NAMES], "tally": tally, "said": said,
                "refused": sorted(set(refused))[:MAX_NAMES]}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"slice": "", "count": {}, "out": [], "tally": {}, "said": [], "refused": []}


def _write(root, record: dict) -> bool:
    try:
        path = Path(root) / FILE
        record = {k: v for k, v in record.items() if not (k in ("tally", "said", "refused") and not v)}  # G-0618: the file keeps its old shape until a count or a said key is in it
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def begin(root, stamp) -> bool:
    """A new slice: with another stamp than the file holds, the counts and the out names start again. The same stamp changes nothing."""
    if _read(root)["slice"] == str(stamp):
        return False
    return _write(root, {"slice": str(stamp), "count": {}, "out": [], "tally": {}, "said": [], "refused": []})


def said_once(root, key) -> bool:
    """G-0666b (e2e 31: one line said five times in 12 minutes because the review lane is a program of its own, and a set in memory is
    one program's; emulates journald's rate limit, one state per unit): True the first time `key` is asked in this slice, False after.
    The keys live in the slice file, so every program of the slice shares them. A file that cannot be written says True."""
    if not isinstance(key, str) or not key:
        return True
    record = _read(root)
    key = key[:120]
    if key in record["said"]:
        return False
    if len(record["said"]) < MAX_SAID:
        record["said"].append(key)
        _write(root, record)
    return True


def was_said(root, key) -> bool:
    """G-0711d: True when `key` was taken by `said_once` in this slice. Reads only; a fault says False."""
    try:
        return isinstance(key, str) and key[:120] in _read(root)["said"]
    except Exception:  # noqa: BLE001
        return False


# G-0715j (E41-02, E41-03, Q-1646, Q-1647; a node that failed a task is not offered the same task again, as a Kubernetes Job backoff and a Zuul
# reviewer list do): a judge that was silent on a subject (a timeout, a slow start, no usable answer) in this slice is not seated on that subject
# again in this slice, neither as a judge nor as the seat that takes over from another silent judge. The keys live in the said list of the slice
# file, so the next slice starts clean and every program of the slice shares them.
_SUBJECTS = (
    (re.compile(r"\bplan (?:of goal )?(G-[A-Za-z0-9]{2,12})"), "plan %s"),
    (re.compile(r"\bgoal (G-[A-Za-z0-9]{2,12}) task T-\d+"), "answer %s"),
    (re.compile(r"\banswer (G-[A-Za-z0-9]{2,12})"), "answer %s"),
    (re.compile(r"\bqueue (?:decision )?(Q-[A-Za-z0-9]{2,12})"), "queue %s"),
    (re.compile(r"\b(?:pull request #|pr )(\d{1,7})\b"), "pr %s"),
    (re.compile(r"\bamend (A-[A-Za-z0-9]{2,12})"), "amend %s"),
)
SILENT_ON = "silent|"


def subject_key(text) -> str:
    """The one key of what a vote is on, from the fixed subject of its prompt (`the plan of goal G-M0155`, `queue decision Q-M0402`, `goal G T-01, which waits
    for an answer`, `pull request #5`) or from the key of a draw (`plan G-M0155`, `answer G T-01`, `queue Q-M0402`, `pr 5`). "" when it names none."""
    if not isinstance(text, str):
        return ""
    for rx, form in _SUBJECTS:
        m = rx.search(text)
        if m:
            return form % m.group(1)
    return ""


def note_silent(root, name, subject) -> bool:
    """`name` gave no usable answer on `subject` in this slice. True when it is newly noted. Never raises."""
    try:
        key = subject_key(subject)
        if not key or not isinstance(name, str) or not _NAME.fullmatch(name):
            return False
        return said_once(root, f"{SILENT_ON}{name}|{key}")
    except Exception:  # noqa: BLE001
        return False


def silent_on(root, subject) -> set:
    """The names that were silent on `subject` in this slice (not to be seated on it again). Reads only; never raises."""
    try:
        key = subject_key(subject)
        if not key:
            return set()
        tail = "|" + key
        return {k[len(SILENT_ON):-len(tail)] for k in _read(root)["said"] if k.startswith(SILENT_ON) and k.endswith(tail)}
    except Exception:  # noqa: BLE001
        return set()


CAUSE = "cause|"
CAUSE_WORDS = ("usage_limit", "rule_refused", "session_corrupt", "session_busy", "interrupted", "exit_2", "refused", "approval_policy", "slow_start")  # G-0716s: a refusal of agent run that is no rule; G-0716q: the real cause words of a refused run; N47: slow_start twice in a slice
SLOW_TWICE = 2  # N47 (Q-1961): the slow starts of one judge in one slice that put it out for the slice whatever the count of free judges


def note_slow_start(root, name) -> int:
    """N47 (Q-1961, e2e58: u-vibe was cut for slow_start, kept for want of a second judge, drawn again and failed at once): how many times `name` was
    cut for no output in this slice, counted with the said keys, so every program of the slice shares it. 0 for a bad name or a file that cannot be written."""
    try:
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            return 0
        for n in range(1, 9):
            if said_once(root, f"slow|{name}|{n}"):  # True the first time a key is asked: the first free number is this cut
                return n
        return 9
    except Exception:  # noqa: BLE001
        return 0


def note_cause(root, name, word) -> bool:
    """G-0715j (E41-16, Q-1666: the refusal line of u-copilot said usage_limit and the seat line said exit_2 for the same run): the cause of the bad runs that put `name`
    out for this slice, kept once per slice with the said keys. The seat line reads it (`cause_of`), so the two lines tell one cause. No usage mark is written here:
    a helper is out of usage only when its own limit mark says so. Never raises."""
    try:
        if word not in CAUSE_WORDS or not isinstance(name, str) or not _NAME.fullmatch(name):
            return False
        return said_once(root, f"{CAUSE}{name}|{word}")
    except Exception:  # noqa: BLE001
        return False


def cause_of(root, name) -> str:
    """The cause word noted for `name` in this slice (`usage_limit` wins over `exit_2`), or "". Reads only; never raises."""
    try:
        said = _read(root)["said"]
        for word in CAUSE_WORDS:
            if f"{CAUSE}{name}|{word}" in said:
                return word
    except Exception:  # noqa: BLE001
        pass
    return ""


RULE_REFUSED_ID = "bedrock-agents-run"  # G-0717z: the id of the Yes rule for `agent_run` of the Bedrock agents in docs/bedrock.md (e); the owner's to give, no helper writes it


def refused_rule_words(root) -> str:
    """G-0717z (E44-13): the end of the `Refused judge starts` line: the agents a rule refused in this slice, the id of the rule that would start them
    and the fact that only the owner's Yes gives it (rules.yaml is the owner's file). "" when no agent was refused. Never raises."""
    try:
        from umwayi import agentresults
        names = agentresults.rule_refused_now(root)
        if not names:
            return ""
        shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        return (f" Refused: {shown}. The rule `{RULE_REFUSED_ID}` (docs/bedrock.md, e) gives them their start: it is the owner's Yes to give, no helper writes it; "
                "until then they are not drawn first.")
    except Exception:  # noqa: BLE001
        return ""


SILENT_FILE = ".umwayi/judges-silent.json"  # G-0681d: per judge, the votes in a row with no usable answer; it outlives a slice (the bench is an hour)
SILENT_LIMIT = 3


def _silent_read(root) -> dict:
    try:
        data = json.loads((Path(root) / SILENT_FILE).read_text(encoding="utf-8"))
        return {n: c for n, c in data.items() if isinstance(n, str) and _NAME.fullmatch(n) and isinstance(c, int) and not isinstance(c, bool) and 0 < c < 1000}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _silent_write(root, counts: dict) -> bool:
    try:
        path = Path(root) / SILENT_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(counts, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def silent(root, name) -> int:
    """G-0681d: `name` gave no usable answer in a vote (an abstention). Returns its count in a row. Names and counts only."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return 0
    counts = _silent_read(root)
    counts[name] = counts.get(name, 0) + 1
    _silent_write(root, dict(list(counts.items())[-MAX_NAMES:]))
    return counts[name]


def answered(root, name) -> None:
    """G-0681d: `name` gave a real verdict (or was benched): its count in a row starts again."""
    counts = _silent_read(root)
    if name in counts:
        del counts[name]
        _silent_write(root, counts)


SHAPE_FILE = ".umwayi/judge-shape.json"  # G-0681d (N7-C3): per judge, the repair it needed to answer in the verdict shape: `reminder`


def shape_of(root, name) -> str:
    """The repair `name` needed last time to give a verdict line (`reminder`), or "" for none. Names and one word only."""
    try:
        got = json.loads((Path(root) / SHAPE_FILE).read_text(encoding="utf-8")).get(name)
        return got if got == "reminder" else ""
    except (OSError, ValueError, AttributeError, TypeError):
        return ""


def remember_shape(root, name, word) -> bool:
    """`name` needed `word` to answer: the next ask of it carries the reminder at once (a client remembers the working protocol of a peer)."""
    if not isinstance(name, str) or not _NAME.fullmatch(name) or word != "reminder":
        return False
    try:
        path = Path(root) / SHAPE_FILE
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        known = {n: w for n, w in known.items() if isinstance(n, str) and _NAME.fullmatch(n) and w == "reminder"}
        if known.get(name) == word:
            return True
        known[name] = word
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(dict(list(known.items())[-MAX_NAMES:]), sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError, AttributeError):
        return False


def out_slice(root) -> set:
    """The names that are out for this slice. Unreadable: none."""
    return set(_read(root)["out"])


def fail(root, name, immediate=False) -> bool:
    """One bad run of `name`. True when this run put it out for the slice (the second in a row, or the first with `immediate`:
    G-0471, a run that ended on a sign in or plan fault, which asking again cannot mend)."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return False
    record = _read(root)
    if name in record["out"]:
        return False
    n = record["count"].get(name, 0) + 1
    record["count"][name] = n
    newly = n >= LIMIT or bool(immediate)
    if newly:
        record["out"] = sorted(set(record["out"]) | {name})[:MAX_NAMES]
    _write(root, record)
    return newly


def ok(root, name) -> None:
    """`name` answered: its count in a row starts again."""
    record = _read(root)
    if name in record["count"]:
        del record["count"][name]
        _write(root, record)


def tally(root, key, n=1) -> int:
    """G-0618: add `n` to the slice count `key` (one of TALLY_KEYS) and return the total of the slice. 0 when the file cannot be written."""
    if key not in TALLY_KEYS or not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return 0
    record = _read(root)
    total = record["tally"].get(key, 0) + n
    if total:
        record["tally"][key] = total
    return total if _write(root, record) else 0


def refuse(root, name) -> bool:
    """G-0684d (RC-07): the run lock refused the ask of `name`. It is kept in the slice file; `take_refused` hands it back at the next vote of that judge."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return False
    record = _read(root)
    record["refused"] = sorted(set(record["refused"]) | {name})[:MAX_NAMES]
    return _write(root, record)


def take_refused(root, name) -> bool:
    """True once when `name` has a refused ask kept in this slice; the mark is then gone (one re-ask, never a loop)."""
    record = _read(root)
    if name not in record["refused"]:
        return False
    record["refused"] = [n for n in record["refused"] if n != name]
    _write(root, record)
    return True


def not_reasked(root) -> list:
    """The names whose refused ask was never re-asked in this slice. They are cleared, so the slice end says it once."""
    record = _read(root)
    names = list(record["refused"])
    if names:
        record["refused"] = []
        _write(root, record)
    return names


def tallies(root) -> dict:
    """G-0618: the counts of the slice, by key. Unreadable: no counts."""
    return dict(_read(root)["tally"])
