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
LIMIT = 2  # bad runs in a row that put a judge out for the slice
MAX_NAMES = 32
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _read(root) -> dict:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        count = {n: c for n, c in (data.get("count") or {}).items()
                 if isinstance(n, str) and _NAME.fullmatch(n) and isinstance(c, int) and not isinstance(c, bool) and 0 < c < 1000}
        names = [n for n in (data.get("out") or []) if isinstance(n, str) and _NAME.fullmatch(n)]
        return {"slice": str(data.get("slice") or ""), "count": count, "out": sorted(set(names))[:MAX_NAMES]}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"slice": "", "count": {}, "out": []}


def _write(root, record: dict) -> bool:
    try:
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, UmwayiError, ValueError):
        return False


def begin(root, stamp) -> bool:
    """A new slice: with another stamp than the file holds, the counts and the out names start again. The same stamp changes nothing."""
    if _read(root)["slice"] == str(stamp):
        return False
    return _write(root, {"slice": str(stamp), "count": {}, "out": []})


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
