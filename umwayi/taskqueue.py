"""Layer 3: the queue (queue.md).

queue.md is plain Markdown with exactly one table. A person can read and
edit it by hand. The parser is strict: anything unexpected is an error with
a line number (never the text of the line), and nothing is changed.

Only the row a command touches is rewritten. Every other byte of the file
stays as it was. Every change is written to the logbook; if that fails, the
queue.md change is rolled back.

Columns: id, kind, title, status, recommendation, answer, answered.
The old six column layout (no answer column) is refused everywhere except
`migrate`, which converts it once.

(The module is not called queue.py on purpose: that would shadow the
standard library `queue` when a file inside the package is run directly.)
"""

from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from umwayi import logbook
from umwayi.fsutil import atomic_write
from umwayi import trouble
from umwayi.errors import UmwayiError, UsageError

QUEUE_NAME = "queue.md"
COLUMNS = ("id", "kind", "title", "status", "recommendation", "answer", "answered")
LEGACY_COLUMNS = ("id", "kind", "title", "status", "recommendation", "answered")
KINDS = ("task", "decision")
STATUSES = ("open", "answered", "closed")
MAX_TITLE = 200
MAX_RECOMMENDATION = 500
MAX_ANSWER = MAX_RECOMMENDATION  # same limits as a recommendation
MAX_REVISIT = 200  # layer 13 (13.R5): what would change my mind, kept in the logbook entry of the answer
REVISIT_NONE = "none"
# Old answered rows have no answer text, but a new answered row must have one.
MIGRATED_ANSWER = "not recorded before migration"

LEGACY_MESSAGE = (
    "queue.md uses the old six column layout (no answer column). "
    "Run 'umwayi queue migrate' once to convert it. Nothing was changed."
)

_ID = re.compile(r"^Q-([A-Z]?)(\d{4,})$")
# G-0351: a queue that lives in two places (the owner's Mac and the Modal container) numbers its rows on each side. The Modal
# side sets this word to one capital letter (`M`): its rows read Q-M0969 and can never collide with the Mac's Q-0969.
SIDE_ENV = "UMWAYI_QUEUE_SIDE"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SEP = re.compile(r"^:?-{3,}:?$")

try:
    import fcntl
except ImportError:  # for example on Windows
    fcntl = None

HEADER_LINE = "| " + " | ".join(COLUMNS) + " |"
SEPARATOR_LINE = "| " + " | ".join("---" for _ in COLUMNS) + " |"

TEMPLATE = (
    "# Queue\n"
    "\n"
    "Tasks and decisions that wait for the owner. You can edit this file by hand.\n"
    "Kinds: task, decision. Statuses: open, answered, closed. Dates are YYYY-MM-DD.\n"
    "An open row has no answer. An answered row has an answer and the date answered.\n"
    "\n" + HEADER_LINE + "\n" + SEPARATOR_LINE + "\n"
)


@dataclass(frozen=True)
class Row:
    id: str
    kind: str
    title: str
    status: str
    recommendation: str
    answer: str  # "" while open
    answered: str  # "" or YYYY-MM-DD

    def cells(self) -> tuple[str, ...]:
        return (
            self.id, self.kind, self.title, self.status,
            self.recommendation, self.answer, self.answered,
        )


@dataclass
class Doc:
    lines: list[str]  # file lines, without "\n"
    trailing_newline: bool
    rows: list[Row]
    row_lines: list[int]  # index into lines for each row
    table_start: int  # index of the header line
    table_end: int  # index just after the last table line

    def text(self) -> str:
        return "\n".join(self.lines) + ("\n" if self.trailing_newline else "")


# ------------------------------------------------------------- validation


def is_valid_date(value: str) -> bool:
    if not isinstance(value, str) or not _DATE.match(value):
        return False
    try:
        date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        return False
    return True


def _check_text(value: str, what: str, limit: int, required: bool) -> str:
    v = value.strip() if isinstance(value, str) else ""
    if required and not v:
        raise UsageError(f"{what} must not be empty")
    if len(v) > limit:
        raise UsageError(f"{what} is longer than {limit} characters")
    if not v.isprintable():
        raise UsageError(f"{what} must be one line of plain text")
    if "|" in v:
        raise UsageError(f"{what} must not contain the | character")
    return v


# ---------------------------------------------------------------- parsing


def _cells(line: str, n: int) -> list[str]:
    s = line.rstrip()
    if len(s) < 2 or not s.startswith("|") or not s.endswith("|"):
        raise UmwayiError(f"queue.md line {n}: table lines must start and end with |")
    return [c.strip() for c in s[1:-1].split("|")]


def _parse_row(cells: list[str], n: int, legacy: bool) -> Row:
    width = len(LEGACY_COLUMNS) if legacy else len(COLUMNS)
    if len(cells) != width:
        raise UmwayiError(f"queue.md line {n}: expected {width} columns, found {len(cells)}")
    if legacy:
        rid, kind, title, status, rec, answered = cells
        answer = ""
    else:
        rid, kind, title, status, rec, answer, answered = cells
    if not _ID.match(rid):
        raise UmwayiError(f"queue.md line {n}: id must look like Q-0001 or Q-M0001")
    if kind not in KINDS:
        raise UmwayiError(f"queue.md line {n}: kind must be one of: {', '.join(KINDS)}")
    if status not in STATUSES:
        raise UmwayiError(f"queue.md line {n}: status must be one of: {', '.join(STATUSES)}")
    if not title:
        raise UmwayiError(f"queue.md line {n}: title must not be empty")
    if answered and not is_valid_date(answered):
        raise UmwayiError(f"queue.md line {n}: answered must be empty or a real date YYYY-MM-DD")
    if status == "answered" and not answered:
        raise UmwayiError(f"queue.md line {n}: an answered row needs the date answered")
    if status == "open" and answered:
        raise UmwayiError(f"queue.md line {n}: an open row must not have a date answered")
    if not legacy:
        if status == "open" and answer:
            raise UmwayiError(f"queue.md line {n}: an open row must have an empty answer")
        if status == "answered" and not answer:
            raise UmwayiError(f"queue.md line {n}: an answered row needs an answer")
    return Row(rid, kind, title, status, rec, answer, answered)


def parse(text: str, legacy: bool = False) -> Doc:
    """Parse queue.md. With legacy=True, read the old six column layout instead."""
    if "\r" in text:
        raise UmwayiError("queue.md: Windows line endings are not supported, use plain newlines")
    if "\x00" in text:
        raise UmwayiError("queue.md: file contains a NUL character")
    trailing = text.endswith("\n")
    lines = text.split("\n")
    if trailing:
        lines.pop()

    # find table blocks: runs of lines that start with |
    blocks: list[tuple[int, int]] = []
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            blocks.append((i, j))
            i = j
        else:
            i += 1
    if not blocks:
        raise UmwayiError("queue.md: no table found")
    if len(blocks) > 1:
        raise UmwayiError(f"queue.md line {blocks[1][0] + 1}: only one table is allowed")
    start, end = blocks[0]
    if end - start < 2:
        raise UmwayiError(f"queue.md line {start + 1}: the table needs a header and a separator line")

    header = [c.casefold() for c in _cells(lines[start], start + 1)]
    expected = LEGACY_COLUMNS if legacy else COLUMNS
    if header == list(LEGACY_COLUMNS) and not legacy:
        raise UmwayiError(LEGACY_MESSAGE)
    if header != list(expected):
        raise UmwayiError(f"queue.md line {start + 1}: columns must be: {' | '.join(expected)}")
    sep = _cells(lines[start + 1], start + 2)
    if len(sep) != len(expected) or not all(_SEP.match(c) for c in sep):
        raise UmwayiError(f"queue.md line {start + 2}: the separator line must look like | --- | --- |")

    rows: list[Row] = []
    row_lines: list[int] = []
    seen: set[str] = set()
    for k in range(start + 2, end):
        row = _parse_row(_cells(lines[k], k + 1), k + 1, legacy)
        if row.id in seen:
            raise UmwayiError(f"queue.md line {k + 1}: duplicate id")
        seen.add(row.id)
        rows.append(row)
        row_lines.append(k)
    return Doc(lines, trailing, rows, row_lines, start, end)


def format_row(row: Row) -> str:
    return "| " + " | ".join(row.cells()) + " |"


def _id_number(row_id: str) -> int:
    return int(_ID.match(row_id).group(2))


def _id_side(row_id: str) -> str:
    return _ID.match(row_id).group(1)


def _id_key(row_id: str) -> tuple:
    """Sort key: the number first, then the side, so Q-0969 and Q-M0969 keep a fixed order."""
    return (_id_number(row_id), _id_side(row_id))


def side_letter(environ=None) -> str:
    """The side word of this process: one capital letter, or "" (the owner's own queue). Anything else is "" too."""
    word = (os.environ if environ is None else environ).get(SIDE_ENV, "")
    return word if re.fullmatch(r"[A-Z]", word or "") else ""


def next_id(doc: Doc, logged: set[int] = frozenset(), side: str = "") -> str:
    """One more than the highest id of this side found in queue.md or in the logbook. A side counts only its own rows:
    the Mac sees no Q-M rows and Modal sees no Q-NNNN rows in its counter."""
    highest = max([_id_number(r.id) for r in doc.rows if _id_side(r.id) == side] + list(logged), default=0)
    return f"Q-{side}{highest + 1:04d}"


# ---------------------------------------------------------------- file io


def _queue_path(root: Path) -> Path:
    return Path(root) / QUEUE_NAME


def _read(path: Path) -> str:
    if path.is_symlink():
        raise UmwayiError("queue.md must not be a symbolic link")
    if not path.is_file():
        raise UmwayiError("queue.md was not found in the root (umwayi queue add creates it)")
    try:
        return path.read_bytes().decode("utf-8")
    except OSError:
        raise UmwayiError("queue.md cannot be read") from None
    except UnicodeDecodeError:
        raise UmwayiError("queue.md is not valid UTF-8") from None


def _atomic_write(path: Path, data: bytes) -> None:
    """The shared atomic writer: an existing queue.md keeps its mode, a new one gets the umask's (S-Q9)."""
    atomic_write(path, data)


INTENT_REL = ".umwayi/queue.intent"


def _intent_path(root: Path):
    """Where the intent of a queue change is kept, or None for a root with no `.umwayi` folder (nothing is journaled)."""
    folder = Path(root) / ".umwayi"
    return folder / "queue.intent" if folder.is_dir() and not folder.is_symlink() else None


def recover(root: Path, path: Path) -> str | None:
    """Scan 13 (Q-0379): finish or undo a queue change that was cut between its two writes. `_commit` writes queue.md
    and then the logbook; a kill between them left a row that no logbook entry knows. As a write ahead log: the intent
    is written first (the text before, the entry to come and how many entries the logbook had), and taken away last.
    An intent that is still there means the change was cut. If the logbook holds the entry after that count, the
    change is whole and only the intent goes. If not, queue.md is put back to the text before. Returns `kept`,
    `undone`, or None when there was nothing to do or the logbook cannot be read (then nothing is touched)."""
    intent = _intent_path(root)
    if intent is None or not intent.is_file():
        return None
    try:
        data = json.loads(intent.read_text(encoding="utf-8"))
        added, count, old = data["added"], data["count"], data["old"]
        if not isinstance(added, str) or not isinstance(count, int) or not (old is None or isinstance(old, str)):
            raise ValueError
        entries = logbook.read_checked(root)
    except (OSError, ValueError, KeyError, TypeError, UmwayiError):
        return None
    whole = any(e.added == added for e in entries[count:])
    try:
        if not whole:
            if old is None:
                if path.exists():
                    os.unlink(path)
            else:
                _atomic_write(path, old.encode("utf-8"))
        os.unlink(intent)
    except OSError:
        return None
    return "kept" if whole else "undone"


def _write_intent(root: Path, old_text: str | None, entry: logbook.Entry):
    intent = _intent_path(root)
    if intent is None or intent.exists():  # an intent that could not be settled is never written over
        return None
    try:
        count = len(logbook.read_checked(root))
        atomic_write(intent, json.dumps({"added": entry.added, "count": count, "old": old_text}).encode("utf-8"), mode=0o600)
    except (OSError, UmwayiError):
        return None
    return intent


def _commit(root: Path, path: Path, old_text: str | None, new_text: str, entry: logbook.Entry) -> None:
    """Write queue.md, then the logbook. If the logbook fails, undo the queue change. A change that is cut between the
    two is settled by the next one (`recover`)."""
    recover(root, path)
    intent = _write_intent(root, old_text, entry)
    try:
        _commit_two(root, path, old_text, new_text, entry)
    finally:
        if intent is not None:  # whole, or undone by the lines below: either way nothing is left to settle
            try:
                os.unlink(intent)
            except OSError:
                pass


def _commit_two(root: Path, path: Path, old_text: str | None, new_text: str, entry: logbook.Entry) -> None:
    try:
        _atomic_write(path, new_text.encode("utf-8"))
    except OSError:
        raise UmwayiError("queue.md cannot be written, nothing was changed") from None
    try:
        logbook.append(root, entry)
    except Exception as e:
        reason = f": {e}" if isinstance(e, UmwayiError) else ""
        try:
            if old_text is None:
                os.unlink(path)
            else:
                _atomic_write(path, old_text.encode("utf-8"))
        except Exception:
            raise UmwayiError(
                "the logbook write failed AND queue.md could not be restored: check queue.md by hand"
            ) from None
        if not isinstance(e, UmwayiError):
            raise  # undone above; an unexpected error exits 2
        raise UmwayiError("the logbook write failed, so the queue change was undone" + reason) from None


def _require_date(when: str) -> str:
    if not is_valid_date(when):
        raise UsageError("date must be a real date in the form YYYY-MM-DD")
    return when


def _check_id(row_id: str) -> str:
    if not isinstance(row_id, str) or not _ID.match(row_id):
        raise UsageError("id must look like Q-0001 or Q-M0001")
    return row_id


# --------------------------------------------------------------- commands


LOCK_WAIT_SECONDS = 15.0  # each change is a few milliseconds; a wait this long means a holder is stuck
_holding = threading.local()


@contextmanager
def locked(root):
    """One writer of queue.md at a time, so a read, the write and its logbook entry are one step: two processes can no
    longer take the same id or write over each other's row. Re-entrant in one thread. The kernel lets go when the holder
    dies. A wait past LOCK_WAIT_SECONDS changes nothing and is reported (umwayi/trouble.py)."""
    key = os.path.realpath(root)
    held = getattr(_holding, "roots", None)
    if held is None:
        held = _holding.roots = set()
    if key in held:
        yield
        return
    if fcntl is None:
        raise UmwayiError("queue: file locking is not available on this platform, so queue.md cannot be changed")
    try:
        fd = os.open(root, os.O_RDONLY)  # the root folder itself: no lock file to create, so nothing new appears in it
    except FileNotFoundError:
        yield  # no root: the change gives its own error and writes nothing
        return
    except OSError:
        raise UmwayiError("queue: the root folder cannot be opened to lock queue.md. Nothing was changed.") from None
    try:
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    trouble.report(root, "queue_busy", time.strftime("%Y-%m-%d"), queue=False)
                    raise UmwayiError("queue: another umwayi process held queue.md too long. Nothing was changed.") from None
                time.sleep(0.02)
        held.add(key)
        try:
            try:  # scan 13: a change that was cut is settled before this one reads queue.md
                recover(Path(root), Path(root) / "queue.md")
            except Exception:  # noqa: BLE001  settling is a repair: it never keeps a change from being tried
                pass
            yield
        finally:
            held.discard(key)
    finally:
        os.close(fd)


def _one_writer(change):
    @functools.wraps(change)
    def run(root, *args, **kwargs):
        with locked(root):
            return change(root, *args, **kwargs)
    return run


def list_rows(root: Path, status: str | None = None, kind: str | None = None) -> list[Row]:
    doc = parse(_read(_queue_path(root)))
    return [r for r in doc.rows if (status is None or r.status == status) and (kind is None or r.kind == kind)]


def _plan_add(root: Path, kind: str, title: str, recommendation: str, when: str) -> tuple:
    """Everything `add` checks and builds before it writes: (path, old text, new text, row, the parsed doc, created)."""
    when = _require_date(when)
    if kind not in KINDS:
        raise UsageError(f"kind must be one of: {', '.join(KINDS)}")
    title = _check_text(title, "title", MAX_TITLE, required=True)
    recommendation = _check_text(recommendation or "", "recommendation", MAX_RECOMMENDATION, required=False)

    path = _queue_path(root)
    if path.exists() or path.is_symlink():
        old_text: str | None = _read(path)
        doc = parse(old_text)
        created = False
    else:
        old_text = None
        doc = parse(TEMPLATE)
        created = True

    # Ids are never reused: look at the logbook too. If it cannot be read, refuse.
    try:
        side = side_letter()
        logged = logbook.logged_ids(root, side=side)
    except UmwayiError as e:
        raise UmwayiError(
            f"cannot add: {e}. The logbook is needed to make sure an id is never reused. Nothing was changed."
        ) from None

    row = Row(next_id(doc, logged, side), kind, title, "open", recommendation, "", "")
    insert_at = doc.table_end
    new_lines = doc.lines[:insert_at] + [format_row(row)] + doc.lines[insert_at:]
    new_doc = Doc(new_lines, True if created else doc.trailing_newline or insert_at == len(doc.lines), [], [], 0, 0)
    new_text = new_doc.text()

    # safety net: the result must parse, hold the new row last, and keep every old line
    check = parse(new_text)
    if check.rows[-1] != row or check.rows[:-1] != doc.rows:
        raise UmwayiError("internal check failed, nothing was changed")
    if check.lines[:insert_at] + check.lines[insert_at + 1 :] != doc.lines:
        raise UmwayiError("internal check failed, nothing was changed")
    return path, old_text, new_text, row, doc, created


@_one_writer
def add(root: Path, kind: str, title: str, recommendation: str, when: str) -> Row:
    path, old_text, new_text, row, doc, created = _plan_add(root, kind, title, recommendation, when)
    before = "queue.md did not exist, so it was created from the template" if created else (
        f"queue.md parsed with no errors ({len(doc.rows)} rows before)"
    )
    entry = logbook.Entry(
        date=when,
        source="umwayi queue add",
        added=f"{row.id} ({row.kind}) as open: {row.title}",
        checked=(
            f"{before}; {row.id} is one more than the highest id in queue.md and the logbook; "
            "text has no | character or line break"
        ),
        not_done="No other row was changed. Nothing was sent or published.",
    )
    _commit(root, path, old_text, new_text, entry)
    return row


@_one_writer
def add_with_entry(root: Path, kind: str, title: str, recommendation: str, when: str, entry_for) -> Row:
    """Add one open row and write the entry `entry_for(row)` in the same queue commit: both, or neither.

    The row is checked and numbered exactly as `add` does it. The caller's entry replaces the `queue add` entry
    (layer 13: the reopen entry is the record of the new row). The entry's date must be `when`.
    """
    path, old_text, new_text, row, _doc, _created = _plan_add(root, kind, title, recommendation, when)
    entry = entry_for(row)
    if not isinstance(entry, logbook.Entry) or entry.date != when:
        raise UmwayiError("internal check failed, nothing was changed")
    _commit(root, path, old_text, new_text, entry)
    return row


def find_open(root: Path, kind: str, title: str) -> Row | None:
    """The open row with this kind and exactly this title, if there is one. A missing queue.md has none."""
    path = _queue_path(root)
    if not path.exists() and not path.is_symlink():
        return None
    title = title.strip() if isinstance(title, str) else title
    for r in parse(_read(path)).rows:
        if r.status == "open" and r.kind == kind and r.title == title:
            return r
    return None


def oldest_open_task(root: Path) -> Row | None:
    """The open task row with the lowest Q id (the oldest, because ids are never reused), or None. A missing queue.md has none."""
    path = _queue_path(root)
    if not path.exists() and not path.is_symlink():
        return None
    rows = [r for r in parse(_read(path)).rows if r.status == "open" and r.kind == "task"]
    return min(rows, key=_order(root), default=None)


FIRST_FILE = ".umwayi/queue-first.json"  # row ids the owner put first, the newest choice first
MAX_FIRST = 20


def first_ids(root: Path) -> list:
    """The row ids put first (`queue first`), in the order they are taken. Unreadable or missing: none, so the queue is
    oldest first as before."""
    import json
    try:
        ids = json.loads((Path(root) / FIRST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [i for i in ids if isinstance(i, str) and _ID.fullmatch(i)][:MAX_FIRST] if isinstance(ids, list) else []


def _order(root: Path):
    """The sort key of open task rows: the rows put first, in their order, then the rest oldest first."""
    first = {i: n for n, i in enumerate(first_ids(root))}
    return lambda r: (0, first[r.id]) if r.id in first else (1, _id_key(r.id))


@_one_writer
def put_first(root: Path, row_id: str, when: str, undo: bool = False) -> Row:
    """Put an open task row first, so `goal next` plans from it before the older rows (the owner, 2026-12-12: the owner
    says what matters most). The newest choice comes first; at most MAX_FIRST rows are kept. With `undo` the row goes
    back to its place by age. queue.md itself is not changed: the order is a small file of the root, and one logbook
    entry says what was done. A row that is not an open task is refused (64)."""
    import json
    when = _require_date(when)
    row = next((r for r in parse(_read(_queue_path(root))).rows if r.id == row_id), None)
    if row is None:
        raise UsageError(f"{row_id} is not in queue.md")
    if not undo and (row.status != "open" or row.kind != "task"):
        raise UsageError(f"{row_id} is not an open task row, so it cannot be put first")
    ids = [i for i in first_ids(root) if i != row_id]
    if not undo:
        ids.insert(0, row_id)
    path = Path(root) / FIRST_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(ids[:MAX_FIRST]).encode("utf-8"))
    logbook.append(root, logbook.Entry(
        date=when, source="umwayi queue first",
        added=f"{row_id} was {'taken out of the rows put first' if undo else 'put first in the queue'}: {row.title}",
        checked=f"{row_id} is in queue.md" + ("" if undo else " and is an open task row"),
        not_done="queue.md was not changed. Nothing was planned or started."))
    return row


def open_tasks(root: Path) -> list:
    """The open task rows in the order they are planned: the rows the owner put first (`put_first`), then the rest oldest
    first (the lowest Q id first). A missing queue.md has none."""
    path = _queue_path(root)
    if not path.exists() and not path.is_symlink():
        return []
    rows = [r for r in parse(_read(path)).rows if r.status == "open" and r.kind == "task"]
    return sorted(rows, key=_order(root))


_NO_ANSWER_TEXT = re.compile(r"no(?:\s*[.,;:!].*)?", re.IGNORECASE)
_DATE_IN_TEXT = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")


def is_ask_title(title: str) -> bool:
    """True for the title of a row that asks the owner for permission: a question, or the broker's Ask me first row."""
    return title.endswith("?") or title.startswith("Ask me first in run ")


def kept_no(root: Path, title: str, when: str) -> Row | None:
    """The decision row whose No still stands for this ask title on `when`, or None.

    It stands if the newest answered decision row with this title says No, the logbook holds that answer with its
    revisit-if, the row was not reopened, and no date in the revisit-if has come. A revisit-if with no date (`none`,
    or words only) has not come. An answer the logbook does not know (typed into queue.md by hand) keeps nothing.
    """
    path = _queue_path(root)
    if not is_ask_title(title) or not is_valid_date(when) or (not path.exists() and not path.is_symlink()):
        return None
    rows = [r for r in parse(_read(path)).rows if r.kind == "decision" and r.title == title and r.answer]
    if not rows:
        return None
    from umwayi import decisions  # here: decisions imports this module

    entries = logbook.read_checked(root)
    answers: dict = {}  # id -> (index, revisit text)
    reopened: set = set()
    for i, e in enumerate(entries):
        if e.source == decisions.ANSWER_SOURCE:
            m = decisions._REVISIT.fullmatch(e.added)
            if m:
                answers[m.group(1)] = (i, m.group(2))
        elif e.source == decisions.SOURCE:
            m = decisions._REOPEN.fullmatch(e.added)
            if m:
                reopened.add(m.group(2))
    newest = max(rows, key=lambda r: (r.answered, answers.get(r.id, (-1, ""))[0], _id_key(r.id)))
    if not _NO_ANSWER_TEXT.fullmatch(newest.answer) or newest.id in reopened or newest.id not in answers:
        return None
    dates = [d for d in _DATE_IN_TEXT.findall(answers[newest.id][1]) if is_valid_date(d)]
    if dates and min(dates) <= when:
        return None
    return newest


@_one_writer
def add_once(root: Path, kind: str, title: str, recommendation: str, when: str) -> tuple[Row, bool]:
    """Add the row unless an open row of the same kind and title exists, or the owner answered this ask title No and
    that No still stands (`kept_no`). Returns (row, added); a row that was not added is the open row or the No row."""
    if kind not in KINDS:
        raise UsageError(f"kind must be one of: {', '.join(KINDS)}")
    title = _check_text(title, "title", MAX_TITLE, required=True)
    found = find_open(root, kind, title)
    if found is None and kind == "decision":
        found = kept_no(root, title, when)
    if found is not None:
        return found, False
    return add(root, kind, title, recommendation, when), True


GAP_PHRASES = {
    "known_limit": "ended with a known limit",
    "fix_cap": "hit fix_cap, three fix tries failed",
    "failed": "failed and waits for another try",
    "lost": "was lost when its supervisor ended and waits to be planned again",
    "helper_failed": "had a helper CLI fail, so the seat was shuffled and the task waits for another try",  # G-0391 (Q-1144)
    "task_fault": "ended in a way the loop did not expect, so the loop went on without it",  # G-0715i (E41-30)
}
_GAP_GOAL = re.compile(r"^G-[A-Z]?\d{4,}$")
_GAP_TASK = re.compile(r"^T-\d{2}$")


def gap_title(goal: str, task: str, gap: str) -> str:
    """The title of the open task row of one gap: the goal id, the task id and a fixed phrase. Nothing else goes in."""
    if not (isinstance(goal, str) and _GAP_GOAL.match(goal) and isinstance(task, str) and _GAP_TASK.match(task)):
        raise UsageError("a gap names a goal id like G-0007 and a task id like T-02")
    if gap not in GAP_PHRASES:
        raise UsageError(f"a gap is one of: {', '.join(GAP_PHRASES)}")
    return f"Goal {goal} task {task} {GAP_PHRASES[gap]}"


PLANNABLE_GAPS = ("lost",)  # a gap row whose words say: plan the same work again. Every other gap row asks the owner to decide.
_GAP_TITLE = re.compile(r"^Goal G-[A-Z]?\d{4,} task T-\d{2} (.+)$")


def gap_of(title: str) -> str | None:
    """The gap a row title names (`known_limit`, `fix_cap`, `failed`, `lost`), or None for a row that is not a gap row."""
    m = _GAP_TITLE.match(title) if isinstance(title, str) else None
    if m is None:
        return None
    return next((gap for gap, phrase in GAP_PHRASES.items() if m.group(1) == phrase), None)


def asks_the_owner(title: str) -> bool:
    """True for a gap row that is a question for the owner and no work to plan: a known limit and a fix cap say `decide
    whether to plan a task for the gap`, a failed task says `run goal fix on its branch, not a new goal`. Seen
    2026-12-12: the loop planned a fix from such a row twice, and both judges refused the plan as not the goal."""
    gap = gap_of(title)
    return gap is not None and gap not in PLANNABLE_GAPS


def gap_recommendation(goal: str, task: str, gap: str, cause: str = "") -> str:
    if gap == "failed":
        word = cause if re.fullmatch(r"[a-z0-9_]{1,40}", cause or "") else "unknown"
        return (f"Cause: {word}. Read umwayi goal report {goal}, then run umwayi goal fix {goal} {task} --run on its "
                "branch, not a new goal. Answering this queue item starts nothing.")
    if gap == "helper_failed":  # G-0391: the failure is logged to be solved; the platform word is a fixed shape, never run output
        word = cause if re.fullmatch(r"[a-z0-9_-]{1,40}", cause or "") else "unknown"
        return (f"The helper CLI {word} ended a builder run with an error and no limit message. Its seat was shuffled to another "
                f"helper. Read the run log of goal {goal} task {task}, solve the fault, then run agent check on its agent row so it "
                "is tried again. Answering this queue item starts nothing.")
    if gap == "task_fault":  # G-0715i (E41-30): a run ended with no state change (for example a record that was not written); the word is fixed
        word = cause if re.fullmatch(r"[a-z0-9_]{1,40}", cause or "") else "unknown"
        return (f"A run of goal {goal} task {task} ended with the cause {word} and left no end state. The task went back to the queue (or "
                "stopped, after three resumes) and the lane went on. Read the run log of the slice, solve the cause, then decide whether to "
                "plan a task for it. Answering this queue item starts nothing.")
    if gap == "lost":  # G-0256: a killed supervisor (a container that ended, a machine that slept) loses no work silently
        return (f"The supervisor of goal {goal} task {task} ended while the task ran, so the task is stopped. Its branch and "
                "worktree are kept. Plan the same work again as a new goal. Answering this queue item starts nothing.")
    if gap == "known_limit":
        what = f"Read docs-parts/known-limits/{goal}-{task}.md on the task branch"
    else:
        what = f"Read task {task} of goal {goal} and its branch"
    return f"{what}, then decide whether to plan a task for the gap. Answering this queue item starts nothing."


def add_gap(root: Path, goal: str, task: str, gap: str, when: str, cause: str = "") -> tuple[Row, bool]:
    """Add one open task row that names a gap (goal docs: "A gap becomes a queue task"), unless an open row with the same title
    is there. Returns (row, added). The row holds ids and fixed words only: no helper output, diff or log text."""
    return add_once(root, "task", gap_title(goal, task, gap), gap_recommendation(goal, task, gap, cause), when)


def add_lost(root: Path, lost, when: str) -> None:
    """G-0256: one open task row for each (goal, task) that `goalstate.mark_lost` just stopped, so the work returns to the
    queue. A row that cannot be written changes nothing: the task's own record already says `stopped (supervisor)`."""
    for goal, task in lost or ():
        try:
            add_gap(root, goal, task, "lost", when)
        except UmwayiError:
            pass


# G-0081: why the goal loop could not bring a conflicting pull request up to date. A word outside this list asks nothing.
CONFLICT_WHY = {
    "conflict": "A line was changed or deleted, so it cannot keep both sides",
    "conflict_no_check": "The task has no unittest check to prove a merge, so nothing was merged",
    "conflict_check": "The task's own check did not pass after the merge",
    "merge_failed": "The merge tool did not finish",
    "merge_moved": "After the merge tool the branch was not as expected",
    "no_tool": "The repo has no merge tool",
    "worktree": "The worktree of the task could not be used",
    "failed": "The push of the merged branch was refused or failed",
}


def add_conflict(root: Path, goal: str, task: str, number: int, why: str, when: str) -> tuple[Row, bool]:
    """Add one open decision row that asks the owner about a conflicting pull request, unless an open row with the same
    title is there. Returns (row, added). The row holds ids, the number and fixed words only."""
    if not (isinstance(goal, str) and _GAP_GOAL.match(goal) and isinstance(task, str) and _GAP_TASK.match(task)
            and isinstance(number, int) and not isinstance(number, bool) and number > 0 and why in CONFLICT_WHY):
        raise UsageError("a conflict row needs a goal id, a task id, a pull request number and a known word")
    return add_once(root, "decision", f"Goal {goal} task {task}: pull request #{number} conflicts with main",
                    f"{CONFLICT_WHY[why]}. Merge main into umwayi/{goal.lower()}-{task.lower()} by hand, test it and "
                    "publish it. Answering this queue item starts nothing.", when)


def _goal_key(tail: str) -> tuple:
    """(number, side) of the part after `G-`: `0007` or `M0007`. Pure."""
    side = tail[0] if tail[:1].isalpha() else ""
    return (int(tail[len(side):]), side)


_START_ROW = re.compile(r"Goal G-([A-Z]?\d{4,}) could not start its planning run \(([a-z0-9_]+)\)")
PASSING_CAUSES = ("worktree_cap", "main_behind_origin")  # G-0146: a later guide start shows that these no longer hold
_NEEDS_ROW = re.compile(r"Goal (G-[A-Z]?\d{4,}) task (T-\d{2}) needs you \([a-z0-9_]+\)")


def own_start_rows(root: Path, goal: str) -> list[Row]:
    """G-0130: the open decision rows `Goal G-NNNN could not start its planning run (WORD)` that name `goal` itself. A row
    of an earlier or a later goal is not among them. A missing queue.md has none. Reads only."""
    if not (isinstance(goal, str) and _GAP_GOAL.match(goal)):
        raise UsageError("a goal id looks like G-0007")
    path = _queue_path(root)
    if not path.exists() and not path.is_symlink():
        return []
    found = []
    for r in parse(_read(path)).rows:
        m = _START_ROW.fullmatch(r.title)
        if m and r.status == "open" and r.kind == "decision" and f"G-{m.group(1)}" == goal:
            found.append(r)
    return found


def earlier_start_rows(root: Path, goal: str) -> list[tuple[Row, str, str]]:
    """G-0146: the open `could not start` decision rows of goals with a lower number than `goal` whose cause word is in
    PASSING_CAUSES, each as (row, its goal, its word). A missing queue.md has none. Reads only."""
    if not (isinstance(goal, str) and _GAP_GOAL.match(goal)):
        raise UsageError("a goal id looks like G-0007")
    found = []
    for r, m in _open_decisions(root, _START_ROW):
        if _goal_key(m.group(1)) < _goal_key(goal[2:]) and m.group(2) in PASSING_CAUSES:
            found.append((r, f"G-{m.group(1)}", m.group(2)))
    return found


def needs_you_rows(root: Path) -> list[tuple[Row, str, str]]:
    """G-0146: the open decision rows `Goal G-NNNN task T-NN needs you (WORD)`, each as (row, goal, task). Whether the
    task still needs the owner is for the caller to read. A missing queue.md has none. Reads only."""
    return [(r, m.group(1), m.group(2)) for r, m in _open_decisions(root, _NEEDS_ROW)]


_CONFLICT_ROW = re.compile(r"Goal (G-[A-Z]?\d{4,}) task (T-\d{2}): pull request #(\d{1,9}) conflicts with main")


def conflict_rows(root: Path) -> list[tuple[Row, str, str]]:
    """The open decision rows `Goal G-NNNN task T-NN: pull request #N conflicts with main` (`add_conflict`), each as
    (row, goal, task). Seen live on 2026-12-14: such a row stayed open for hours after its pull request was merged, and
    the owner was asked to decide what was already done. Whether the task is settled is for the caller to read. A
    missing queue.md has none. Reads only."""
    return [(r, m.group(1), m.group(2)) for r, m in _open_decisions(root, _CONFLICT_ROW)]


def _open_decisions(root: Path, shape: re.Pattern) -> list:
    """The open decision rows whose whole title has `shape`, each with its match."""
    path = _queue_path(root)
    if not path.exists() and not path.is_symlink():
        return []
    matched = ((r, shape.fullmatch(r.title)) for r in parse(_read(path)).rows if r.status == "open" and r.kind == "decision")
    return [(r, m) for r, m in matched if m]


def add_row(root: Path, kind: str, title: str, recommendation: str, when: str,
            if_not_open: bool = False) -> tuple[Row, bool]:
    """`queue add`, with or without --if-not-open. Returns (row, added). The command line and the local backend (W6)
    both call this, so the choice between `add` and `add_once` is made in one place."""
    if if_not_open:
        return add_once(root, kind, title, recommendation, when)
    return add(root, kind, title, recommendation, when), True


@_one_writer
def _transition(root: Path, row_id: str, new_status: str, when: str, command: str, answer_text: str = "",
                revisit_if: str | None = None, reason: str | None = None) -> Row:
    when = _require_date(when)
    row_id = _check_id(row_id)
    if reason is not None:
        reason = _check_text(reason, "reason", MAX_REVISIT, required=True)
    if new_status == "answered":
        answer_text = _check_text(answer_text, "answer", MAX_ANSWER, required=True)
        if revisit_if is not None:
            revisit_if = _check_text(revisit_if, "--revisit-if", MAX_REVISIT, required=True)
    path = _queue_path(root)
    old_text = _read(path)
    doc = parse(old_text)
    idx = next((i for i, r in enumerate(doc.rows) if r.id == row_id), None)
    if idx is None:
        raise UmwayiError(f"no row with id {row_id} in queue.md, nothing was changed")
    old = doc.rows[idx]
    if new_status == "answered":
        if old.status != "open":
            raise UmwayiError(f"{row_id} is {old.status}, only an open row can be answered")
        # layer 13 (13.R5.1, 13.R5.2): a decision records what would change my mind, a task does not
        if old.kind == "decision" and revisit_if is None:
            raise UsageError(f"{row_id} is a decision: answer it with --revisit-if TEXT (what would change your mind, "
                             f"one line, up to {MAX_REVISIT} characters) or --revisit-if {REVISIT_NONE}. "
                             "Nothing was changed.")
        if old.kind != "decision" and revisit_if is not None:
            raise UsageError(f"--revisit-if is only for a decision, and {row_id} is a {old.kind}. Nothing was changed.")
        new = Row(old.id, old.kind, old.title, "answered", old.recommendation, answer_text, when)
        added = f"{row_id} marked answered on {when} (status open to answered, {len(answer_text)} characters of answer)"
        if revisit_if is not None:
            added += f"; revisit if: {revisit_if}"  # in the logbook only, never in queue.md (L13-Q2)
        not_done = "No other row was changed. The answer text is stored in queue.md and not copied here."
    elif new_status == "open":
        if old.status != "closed" or old.kind != "task" or old.answer or old.answered:
            raise UmwayiError(f"{row_id} is {old.status}, only a closed task row with no answer can be reopened")
        new = Row(old.id, old.kind, old.title, "open", old.recommendation, "", "")
        added = f"{row_id} reopened on {when} (status closed to open)"
        if reason is not None:
            added += f"; reason: {reason}"
        not_done = "No other row was changed."
    else:
        if old.status == "closed":
            raise UmwayiError(f"{row_id} is already closed")
        new = Row(old.id, old.kind, old.title, "closed", old.recommendation, old.answer, old.answered)
        added = f"{row_id} closed on {when} (status {old.status} to closed)"
        if reason is not None:
            added += f"; reason: {reason}"  # in the logbook only, never in queue.md
        not_done = "No other row was changed. The answer and the date answered were left as they were."

    line_no = doc.row_lines[idx]
    new_lines = list(doc.lines)
    new_lines[line_no] = format_row(new)
    new_text = Doc(new_lines, doc.trailing_newline, [], [], 0, 0).text()

    # safety net: only the target row may differ
    check = parse(new_text)
    expected_rows = list(doc.rows)
    expected_rows[idx] = new
    if check.rows != expected_rows:
        raise UmwayiError("internal check failed, nothing was changed")
    if [l for i, l in enumerate(check.lines) if i != line_no] != [
        l for i, l in enumerate(doc.lines) if i != line_no
    ]:
        raise UmwayiError("internal check failed, nothing was changed")

    entry = logbook.Entry(
        date=when,
        source=f"umwayi queue {command}",
        added=added,
        checked=f"queue.md parsed with no errors ({len(doc.rows)} rows); {row_id} exists and was {old.status}",
        not_done=not_done,
    )
    _commit(root, path, old_text, new_text, entry)
    return new


def answer(root: Path, row_id: str, answer_text: str, when: str, revisit_if: str | None = None) -> Row:
    """Answer an open row. A decision needs `revisit_if` (text or "none"); a task refuses it (both exit 64)."""
    return _transition(root, row_id, "answered", when, "answer", answer_text, revisit_if)


def close(root: Path, row_id: str, when: str, reason: str | None = None) -> Row:
    """Close a row. A `reason` (one line) goes into the logbook entry of the close."""
    return _transition(root, row_id, "closed", when, "close", reason=reason)


def reopen(root: Path, row_id: str, when: str, reason: str | None = None) -> Row:
    """Q-1877: give a closed task row back as open (a gap row that was parked while its goal was halted). A row with an answer stays closed."""
    return _transition(root, row_id, "open", when, "reopen", reason=reason)


@_one_writer
def migrate(root: Path, when: str) -> int:
    """Convert the old six column layout to the current one. Returns the row count.

    Old open and closed rows get an empty answer. Old answered rows get the
    fixed text MIGRATED_ANSWER, because a current answered row must have an
    answer and the real text was never stored. Lines outside the table are
    not touched.
    """
    when = _require_date(when)
    path = _queue_path(root)
    old_text = _read(path)
    try:
        parse(old_text)  # the current layout?
    except UmwayiError as e:
        if str(e) != LEGACY_MESSAGE:
            raise
    else:
        raise UmwayiError("queue.md already has the current layout, nothing to migrate and nothing was changed")
    doc = parse(old_text, legacy=True)

    new_rows = [
        Row(r.id, r.kind, r.title, r.status, r.recommendation,
            MIGRATED_ANSWER if r.status == "answered" else "", r.answered)
        for r in doc.rows
    ]
    new_lines = list(doc.lines)
    new_lines[doc.table_start] = HEADER_LINE
    new_lines[doc.table_start + 1] = SEPARATOR_LINE
    for ln, row in zip(doc.row_lines, new_rows):
        new_lines[ln] = format_row(row)
    new_text = Doc(new_lines, doc.trailing_newline, [], [], 0, 0).text()

    # safety net: current layout, same rows plus the answer column, other lines untouched
    check = parse(new_text)
    if check.rows != new_rows:
        raise UmwayiError("internal check failed, nothing was changed")
    if check.lines[: doc.table_start] != doc.lines[: doc.table_start] or (
        check.lines[doc.table_end :] != doc.lines[doc.table_end :]
    ):
        raise UmwayiError("internal check failed, nothing was changed")
    for old_row, new_row in zip(doc.rows, check.rows):
        if (old_row.id, old_row.kind, old_row.title, old_row.status, old_row.recommendation, old_row.answered) != (
            new_row.id, new_row.kind, new_row.title, new_row.status, new_row.recommendation, new_row.answered,
        ):
            raise UmwayiError("internal check failed, nothing was changed")

    placeholders = sum(1 for r in new_rows if r.answer)
    entry = logbook.Entry(
        date=when,
        source="umwayi queue migrate",
        added=(
            f"answer column added to queue.md for {len(new_rows)} rows "
            f"({placeholders} answered rows got the text '{MIGRATED_ANSWER}', the others an empty answer)"
        ),
        checked="the old six column layout parsed with no errors; the result parsed in the current layout; "
        "no other column and no line outside the table changed",
        not_done="The real answers of old answered rows were not recovered. No row was added, answered or closed.",
    )
    _commit(root, path, old_text, new_text, entry)
    return len(new_rows)
