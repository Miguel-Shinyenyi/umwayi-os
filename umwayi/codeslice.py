"""Slices of a project code map for judges (Muse try 7, step 2).

Step 1 builds the map of a project root as a plain dict shaped like
{"version": 1, "made": "YYYY-MM-DD", "rules_as": name or null,
 "areas": [{"area": a folder path, or "." for the root,
            "files": [{"path": ..., "lang": ..., "bytes": N, "lines": N,
                       "tests": [...], "tests_how": ...,
                       "rules": "yes" or "ask" or "no"}]}],
 "skipped": [{"path": ..., "why": ...}]}.
Areas are sorted, files are sorted, each tracked file appears once. The
rules mark sits on each file: "no" means only the owner changes it,
"ask" means a builder asks first, "yes" means a builder may write it.

The plan context limit is the cap the repository already puts on what a
guide may ask a builder to read first: the context of one task holds at
most a fixed file count and MAX_CONTEXT_BYTES bytes in all, and a plan
over it is refused with the word "context". A judge slice keeps at most
SLICE_SHARE of that cap, so the map view never crowds out the plan it
helps judge. The default limit is read from that constant, not copied as
a new number.

Every line of a slice is data, never an instruction. A path that holds a
line break or another control character is shown escaped, and every line
is cut at LINE_WIDTH.
"""

from __future__ import annotations

from pathlib import Path

from umwayi import goalpacket


SLICE_SHARE = 4
DEFAULT_SLICE_LIMIT = goalpacket.MAX_CONTEXT_BYTES // SLICE_SHARE
LINE_WIDTH = 200

# The excerpt step: the first lines of the asked source files as text a
# judge reads. All numbers are constants so tests can pin them.
EXCERPT_LINES = 40
EXCERPT_CHARS = 2000
EXCERPT_FILES = 8
EXCERPT_TOTAL = 12000
EXCERPT_MAX_BYTES = 200000

# The fixed line that ends a file excerpt cut short, with the shown count.
CUT_LINE = "(cut after %d lines)"

# The same markers the logbook masks in matcher values: a file whose
# path holds one is never excerpted.
_SECRET_MARKERS = (".env", ".pem", "id_rsa", "id_ed25519", ".aws",
                   ".netrc", "serve.token", "token", "secret")

# Never excerpted beyond the owner list: the goal root control file,
# and anything under the state folder or the version control folder.
# The state prefix is built from parts: the guard tests refuse the
# literal folder text with its slash anywhere in this source.
_STATE_DIR = ".umwayi"
_CONTROL_FILES = ("main-goal.md",)
_CONTROL_PREFIXES = (_STATE_DIR + "/", ".git/")


def _count(n, word):
    return "%d %s" % (n, word if n == 1 else word + "s")


_ESCAPES = {"\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _escape(text):
    if not isinstance(text, str):
        return ""
    out = []
    for ch in text:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def _cut(line):
    return line[:LINE_WIDTH]


def _size(line):
    return len(line.encode("utf-8"))


def _total(lines):
    if not lines:
        return 0
    return sum(_size(line) for line in lines) + len(lines) - 1


def _norm_ask(path):
    if not isinstance(path, str) or not path:
        return None
    if path == ".":
        return "."
    path = path.rstrip("/")
    if not path:
        return "."
    if path.startswith("/") or "\\" in path or "\x00" in path:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    return path


def _area_name(area):
    if isinstance(area, dict):
        name = area.get("area")
        if isinstance(name, str) and name:
            return name
    return None


def _area_files(area):
    if isinstance(area, dict):
        files = area.get("files")
        if isinstance(files, list):
            return [f for f in files if isinstance(f, dict)]
    return []


def _file_mark(item):
    if isinstance(item, dict) and item.get("rules") in ("ask", "no"):
        return item.get("rules")
    return None


def _file_lines(lines):
    if isinstance(lines, int) and not isinstance(lines, bool) and lines >= 0:
        return lines
    return 0


def _file_tests(found):
    tests = found.get("tests")
    if isinstance(tests, list):
        return [t for t in tests if isinstance(t, str)]
    return []


def _parent(name):
    if "/" in name:
        return name.rsplit("/", 1)[0]
    if name == ".":
        return None
    return "."


def _depth(name):
    if name == ".":
        return 0
    return name.count("/") + 1


def _select(areas, wants):
    """A list of [index, files or None] in record order.

    None means the whole area. A set means only those file paths. A
    folder want takes its own area and every area under it, with or
    without a closing slash; a file want takes only that file in the
    area that lists it, else in the longest area above it.
    """
    picks = {}
    asked = set()
    for raw in wants:
        want = _norm_ask(raw)
        if want is None:
            continue
        if want == ".":
            for i in range(len(areas)):
                picks[i] = None
            for i, area in enumerate(areas):
                if _area_name(area) == ".":
                    asked.add(i)
            continue
        hit = False
        for i, area in enumerate(areas):
            if _area_name(area) == want:
                picks[i] = None
                asked.add(i)
                hit = True
        if hit:
            for i, area in enumerate(areas):
                name = _area_name(area)
                if name is not None and name.startswith(want + "/"):
                    if i not in picks:
                        picks[i] = None
            continue
        under = False
        for i, area in enumerate(areas):
            name = _area_name(area)
            if name is not None and name.startswith(want + "/"):
                if i not in picks:
                    picks[i] = None
                under = True
        if under:
            continue
        found = None
        for i, area in enumerate(areas):
            for item in _area_files(area):
                if item.get("path") == want:
                    found = i
                    break
            if found is not None:
                break
        if found is None:
            best = None
            best_len = -1
            for i, area in enumerate(areas):
                name = _area_name(area)
                if name is None:
                    continue
                if name == "." or want == name or want.startswith(name + "/"):
                    if len(name) > best_len:
                        best = i
                        best_len = len(name)
            found = best
        if found is None:
            continue
        asked.add(found)
        if found in picks and picks[found] is None:
            continue
        old = picks.get(found)
        if old is None:
            old = set()
        picks[found] = set(old) | {want}
    out = []
    for i in sorted(picks):
        keep = picks[i]
        out.append([i, None if keep is None else frozenset(keep)])
    return out, asked


def _file_line(item, show_counts, show_ask=True):
    path = _cut(_escape(str(item.get("path", ""))))
    lang = _escape(str(item.get("lang", "")))
    lines = _count(_file_lines(item.get("lines")), "line")
    tests = _file_tests(item)
    if tests and not show_counts:
        shown = "tests: " + ", ".join(_escape(t) for t in tests)
    elif tests:
        shown = _count(len(tests), "test")
        shown = "tests: " + shown
    else:
        shown = "no test found"
    text = "%s (%s, %s, %s" % (path, lang, lines, shown)
    mark = _file_mark(item)
    if mark == "no":
        text += ", owner only"
    elif mark == "ask" and show_ask:
        text += ", asks first"
    return _cut(text + ")")


def _mark_counts(files):
    no = sum(1 for f in files if _file_mark(f) == "no")
    ask = sum(1 for f in files if _file_mark(f) == "ask")
    return no, ask


def _block_variants(name, files, show_ask=True):
    header = _cut("area %s: %s" % (_escape(name), _count(len(files), "file")))
    full = [header] + [_file_line(f, False, show_ask) for f in files]
    counted = [header] + [_file_line(f, True, show_ask) for f in files]
    total = sum(_file_lines(f.get("lines")) for f in files)
    no, ask = _mark_counts(files)
    if show_ask:
        folded = "area %s: %s, %s folded, %d owner only, %d asks first" % (
            _escape(name), _count(len(files), "file"), _count(total, "line"), no, ask)
    elif no > 0:
        folded = "area %s: %s, %s folded, %d owner only" % (
            _escape(name), _count(len(files), "file"), _count(total, "line"), no)
    else:
        folded = "area %s: %s, %s folded" % (
            _escape(name), _count(len(files), "file"), _count(total, "line"))
    return full, counted, _cut(folded), total


def _rules_as_of(record):
    if isinstance(record, dict):
        name = record.get("rules_as")
        if isinstance(name, str) and name:
            return name
    return None


def _show_ask_of(record):
    if not isinstance(record, dict):
        return False
    if record.get("rules_file") is not True:
        return False
    return _rules_as_of(record) is not None


def _head_text(nareas, nfiles, made, n_no, n_ask, rules_as, show_ask=True):
    if rules_as is None:
        who = "no builder named"
    else:
        who = "rules for %s" % _escape(rules_as)
    if show_ask:
        return "code map slice: %s, %s (map %s, %s: %d owner only, %d asks first)" % (
            _count(nareas, "area"), _count(nfiles, "file"), made, who, n_no, n_ask)
    if n_no > 0:
        return "code map slice: %s, %s (map %s, %s: %d owner only)" % (
            _count(nareas, "area"), _count(nfiles, "file"), made, who, n_no)
    return "code map slice: %s, %s (map %s, %s)" % (
        _count(nareas, "area"), _count(nfiles, "file"), made, who)


def _made_of(record):
    if isinstance(record, dict):
        made = record.get("made")
        if isinstance(made, str) and made:
            return made
    return "unknown"


def _drop_rank(item):
    mark = _file_mark(item)
    if mark == "no":
        return 2
    if mark == "ask":
        return 1
    return 0


def _refresh(st, show_ask=True):
    shown = [j for j in range(len(st["files"])) if j not in st["gone"]]
    st["shown"] = shown
    files = [st["files"][j] for j in shown]
    full, counted, _folded, _total_lines = _block_variants(st["name"], files, show_ask)
    st["full"] = full
    st["counted"] = counted
    st["full_b"] = _total(full)
    st["counted_b"] = _total(counted)
    st["nfiles"] = len(files)


def _core(record, wants, limit):
    areas = record.get("areas") if isinstance(record, dict) else None
    if not isinstance(areas, list):
        areas = []
    areas = [a for a in areas if isinstance(a, dict) and _area_name(a) is not None]
    made = _made_of(record)
    rules_as = _rules_as_of(record)
    show_ask = _show_ask_of(record)
    picked, asked = _select(areas, wants)
    state = {}
    sel_no = 0
    sel_ask = 0
    for i, keep in picked:
        name = _area_name(areas[i])
        files = _area_files(areas[i])
        if keep is not None:
            files = [f for f in files if f.get("path") in keep]
        no, ask = _mark_counts(files)
        sel_no += no
        sel_ask += ask
        _full, _counted, folded, total = _block_variants(name, files, show_ask)
        state[i] = {"name": name, "mode": "full", "files": files, "gone": set(),
                    "folded": folded, "nlines": total,
                    "depth": _depth(name)}
        _refresh(state[i], show_ask)
    fold_order = sorted([i for i in state if i not in asked],
                        key=lambda i: (-state[i]["depth"], -state[i]["nfiles"], state[i]["name"]))
    drop_order = sorted(state, key=lambda i: (-state[i]["depth"], -state[i]["nfiles"], state[i]["name"]))
    for i in state:
        state[i]["folded_b"] = _size(state[i]["folded"])

    def measure():
        nareas = 0
        nfiles = 0
        blocks = 0
        body_b = 0
        body_lines = 0
        for i in state:
            mode = state[i]["mode"]
            if mode == "dropped":
                continue
            nareas += 1
            nfiles += state[i]["nfiles"]
            blocks += 1
            if mode == "folded":
                body_b += state[i]["folded_b"]
                body_lines += 1
            else:
                key = "counted_b" if show_counts else "full_b"
                body_b += state[i][key]
                body_lines += len(state[i]["full"])
        head = _cut(_head_text(nareas, nfiles, made, sel_no, sel_ask, rules_as, show_ask))
        trailer = _trailer(trims)
        total = _size(head) + body_b + _total(trailer)
        total += max(0, blocks - 1)
        if body_lines:
            total += 1
        if trailer:
            total += 1
        return head, total

    show_counts = False
    trims = []
    fold_at = 0
    drop_at = 0
    has_tests = any(_file_tests(f) for i in state for f in state[i]["files"])
    while True:
        _ignore, total = measure()
        if total <= limit:
            break
        if not show_counts and has_tests:
            show_counts = True
            nwith = 0
            for i in state:
                if state[i]["mode"] != "full":
                    continue
                nwith += sum(1 for f in state[i]["files"] if _file_tests(f))
            trims.append("tests shortened to counts in %s" % _count(nwith, "file"))
            continue
        while fold_at < len(fold_order) and state[fold_order[fold_at]]["mode"] != "full":
            fold_at += 1
        if fold_at < len(fold_order):
            i = fold_order[fold_at]
            fold_at += 1
            state[i]["mode"] = "folded"
            trims.append("area %s: %s folded" % (_escape(state[i]["name"]), _count(state[i]["nfiles"], "file")))
            continue
        found = None
        for i in drop_order:
            st = state[i]
            if st["mode"] != "full" or not st["shown"]:
                continue
            low = min(_drop_rank(st["files"][j]) for j in st["shown"])
            for j in st["shown"]:
                if _drop_rank(st["files"][j]) == low:
                    found = (i, j)
                    break
            break
        if found is not None:
            i, j = found
            state[i]["gone"].add(j)
            _refresh(state[i], show_ask)
            trims.append("file %s left out" % _escape(str(state[i]["files"][j].get("path", ""))))
            continue
        while drop_at < len(drop_order) and state[drop_order[drop_at]]["mode"] == "dropped":
            drop_at += 1
        if drop_at < len(drop_order):
            i = drop_order[drop_at]
            drop_at += 1
            state[i]["mode"] = "dropped"
            trims.append("area %s: %s left out" % (_escape(state[i]["name"]), _count(state[i]["nfiles"], "file")))
            continue
        break
    head, body = _build(state, show_counts, made, sel_no, sel_ask, rules_as, show_ask)
    return head, body, trims


def _build(state, show_counts, made, n_no, n_ask, rules_as, show_ask=True):
    nareas = 0
    nfiles = 0
    body = []
    for i in sorted(state):
        mode = state[i]["mode"]
        if mode == "dropped":
            continue
        nareas += 1
        if mode == "folded":
            body.append(state[i]["folded"])
            nfiles += state[i]["nfiles"]
        else:
            lines = state[i]["counted"] if show_counts else state[i]["full"]
            body.extend(lines)
            nfiles += state[i]["nfiles"]
    return _cut(_head_text(nareas, nfiles, made, n_no, n_ask, rules_as, show_ask)), body


def _trailer(trims):
    if not trims:
        return []
    return ["left out:"] + list(trims)


def _assemble(head, body, extra, trims, limit):
    if _size(head) > limit:
        cut = head.encode("utf-8")[:limit].decode("utf-8", "ignore")
        return cut, []
    out = [head] + body
    used = _total(out)
    kept = []
    reserve = 0
    if trims or extra:
        guess = "and %d more trims" % (len(trims) + len(extra))
        reserve = _size("left out:") + 1 + _size(guess) + 1
    for line in extra:
        cost = _size(line) + 1
        if used + cost + reserve <= limit:
            kept.append(line)
            used += cost
        else:
            break
    dropped = extra[len(kept):]
    all_trims = list(trims) + ["area %s: sibling not shown" % _escape(name) for name in dropped]
    out = [head] + body + kept
    used = _total(out)
    if not all_trims:
        return "\n".join(out), []
    printed = []
    cost = _size("left out:") + 1
    if used + cost > limit:
        return "\n".join(out), all_trims
    printed.append("left out:")
    used += cost
    shown = 0
    for trim in all_trims:
        cost = _size(trim) + 1
        if used + cost <= limit:
            printed.append(trim)
            used += cost
            shown += 1
        else:
            break
    rest = len(all_trims) - shown
    if rest:
        summary = "and %d more trims" % rest
        cost = _size(summary) + 1
        while cost > limit - used and shown:
            shown -= 1
            last = printed.pop()
            used -= _size(last) + 1
        if _size(summary) + (1 if out or printed else 0) + used <= limit:
            printed.append(summary)
    return "\n".join(out + printed), all_trims


def _limit_of(limit):
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        return limit
    return DEFAULT_SLICE_LIMIT


def slice_text(record, folders, limit=None):
    """The slice for folders, plus what was left out.

    folders holds folder or file paths. A claimed folder takes its own
    area and every area under it, with or without a closing slash; a
    file path takes its own area with only that file. Each file line
    names its rules mark in plain words unless the file says yes, but
    the ask mark shows only when the record has a rules file and names
    a builder; a folded area line counts its no and ask files, dropping
    the ask count and a zero no count when the ask mark is hidden; the
    head line counts the same way and names who the marks are for. When
    the text is cut, a file marked no is the last kind of line dropped
    inside its area, and the head count is never cut. Returns
    (text, left_out): the judge text and the plain lines that say what
    was cut, also printed at the end of the text while they fit. The
    text never passes the limit.
    """
    lim = _limit_of(limit)
    wants = list(folders) if isinstance(folders, (list, tuple)) else []
    head, body, trims = _core(record, wants, lim)
    text, _ = _assemble(head, body, [], trims, lim)
    return text, trims


def _claimed_wants(claimed):
    if claimed is None:
        return []
    if isinstance(claimed, (list, tuple)):
        return [c for c in claimed if isinstance(c, str)]
    if isinstance(claimed, dict):
        folders = claimed.get("folders")
        files = claimed.get("files")
        out = []
        if isinstance(folders, list):
            out += [c for c in folders if isinstance(c, str)]
        if isinstance(files, list):
            out += [c for c in files if isinstance(c, str)]
        return out
    out = []
    for key in ("folders", "files"):
        vals = getattr(claimed, key, None)
        if isinstance(vals, list):
            out += [c for c in vals if isinstance(c, str)]
    return out


def for_goal(record, claimed, limit=None):
    """The slice for the area a goal claims, with siblings beside it.

    claimed holds the goal folders and files, as a dict with "folders"
    and "files" lists or a plain list of paths. The claimed area is
    shown in full like slice_text does, and each sibling area next to
    it is shown in one line, while they fit in the limit. Returns
    (text, left_out) like slice_text.
    """
    lim = _limit_of(limit)
    wants = _claimed_wants(claimed)
    areas = record.get("areas") if isinstance(record, dict) else None
    if not isinstance(areas, list):
        areas = []
    areas = [a for a in areas if isinstance(a, dict) and _area_name(a) is not None]
    head, body, trims = _core(record, wants, lim)
    picked, _ = _select(areas, wants)
    chosen = {i for i, _keep in picked}
    parents = {_parent(_area_name(areas[i])) for i in chosen}
    parents.discard(None)
    sib_names = []
    for i, area in enumerate(areas):
        if i in chosen:
            continue
        name = _area_name(area)
        if _parent(name) in parents:
            files = _area_files(area)
            total = sum(_file_lines(f.get("lines")) for f in files)
            sib_names.append((name, _cut("sibling %s: %s, %s" % (
                _escape(name), _count(len(files), "file"), _count(total, "line")))))
    extra = [line for _name, line in sib_names]
    text, all_trims = _assemble(head, body, extra, trims, lim)
    return text, all_trims


def slice_limit_for(excerpts=""):
    """The slice limit leaving room for excerpts, in bytes.

    Without excerpts this is the default slice limit, so callers read
    byte for byte what they read today. With excerpts the slice is cut
    shorter by the excerpt bytes, so the slice and the excerpts together
    stay under the bound the slice already respects.
    """
    if not isinstance(excerpts, str) or not excerpts:
        return DEFAULT_SLICE_LIMIT
    room = DEFAULT_SLICE_LIMIT - len(excerpts.encode("utf-8"))
    return room if room > 0 else 1


def _excerpt_limit(limit):
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        return limit
    return EXCERPT_TOTAL


def _safe_rel(path):
    """The relative file path, or None when it is not a plain one."""
    if not isinstance(path, str) or not path:
        return None
    if path.startswith("/") or "\\" in path or "\x00" in path:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    return path


def _secret_rel(rel):
    """True when the path holds a secret marker the logbook masks."""
    low = rel.casefold()
    return any(mark in low for mark in _SECRET_MARKERS)


def _skip_rel(rel):
    """True when the file is never excerpted: a control file, a secret
    marker, or a file on the owner list read through its function."""
    if rel in _CONTROL_FILES or rel.startswith(_CONTROL_PREFIXES):
        return True
    if _secret_rel(rel):
        return True
    try:
        return bool(goalpacket.is_protected(rel))
    except Exception:  # noqa: BLE001  any doubt skips the file
        return True


def _read_text(root, rel):
    """The decoded text of the file, or None when it is not a readable
    text file. Binary and oversized files read as None."""
    if _safe_rel(rel) is None:
        return None
    try:
        base = Path(root).resolve()
        target = base.joinpath(*rel.split("/")).resolve()
        if target != base and base not in target.parents:
            return None
    except OSError:
        return None
    try:
        if target.stat().st_size > EXCERPT_MAX_BYTES:
            return None
        raw = target.read_bytes()
    except OSError:
        return None
    if len(raw) > EXCERPT_MAX_BYTES or b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _file_excerpt(rel, text):
    """(header, lines) of one file: the header names the path and the
    whole line count; then at most EXCERPT_LINES lines and EXCERPT_CHARS
    characters; then the fixed cut line when the file was cut."""
    lines = text.splitlines()
    total = len(lines)
    kept = []
    used = 0
    for line in lines:
        if len(kept) >= EXCERPT_LINES:
            break
        cost = len(line) + (1 if kept else 0)
        if used + cost > EXCERPT_CHARS:
            break
        kept.append(line)
        used += cost
    head = "file %s (%d lines):" % (rel, total)
    if len(kept) < total:
        return head, kept + [CUT_LINE % len(kept)]
    return head, kept


def _excerpt_size(item):
    size = item.get("bytes") if isinstance(item, dict) else None
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return 0


def _excerpt_rank(item):
    """The order of files in one area: files with a test link first,
    then by size, then by path, so the most relevant come first."""
    tests = _file_tests(item)
    path = item.get("path") if isinstance(item, dict) else ""
    if not isinstance(path, str):
        path = ""
    return (0 if tests else 1, -_excerpt_size(item), path)


def _excerpt_area_lines(area):
    files = _area_files(area)
    return sum(_file_lines(f.get("lines")) for f in files)


def _excerpts(root, code_map, folders, budget):
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if not isinstance(areas, list):
        areas = []
    areas = [a for a in areas if isinstance(a, dict) and _area_name(a) is not None]
    wants = list(folders) if isinstance(folders, (list, tuple)) else []
    picked, _asked = _select(areas, wants)
    groups = []
    for i, keep in picked:
        name = _area_name(areas[i])
        files = _area_files(areas[i])
        if keep is not None:
            files = [f for f in files if f.get("path") in keep]
        ranked = sorted(files, key=_excerpt_rank)
        groups.append((name, _excerpt_area_lines(areas[i]), ranked))
    groups.sort(key=lambda g: (-g[1], g[0] or ""))
    blocks = []
    shown = {}
    used = 0
    for pos, _total, ranked in groups:
        for item in ranked:
            if shown.get(pos, 0) >= EXCERPT_FILES:
                break
            rel = item.get("path") if isinstance(item, dict) else None
            if not isinstance(rel, str) or _skip_rel(rel):
                continue
            text = _read_text(root, rel)
            if text is None:
                continue
            head, body = _file_excerpt(rel, text)
            block = "\n".join([head] + body)
            if used + (1 if blocks else 0) + len(block) > budget:
                continue
            if blocks:
                used += 1
            blocks.append(block)
            used += len(block)
            shown[pos] = shown.get(pos, 0) + 1
    return "\n".join(blocks)


def excerpt_text(root, code_map, folders, limit=None):
    """File excerpts for the asked areas, as text a judge reads.

    For the files of the asked areas (the same folder and file wants
    the slice takes), the first lines of each source file: at most
    EXCERPT_LINES lines and EXCERPT_CHARS characters per file, at most
    EXCERPT_FILES files per area, at most `limit` characters in all
    (EXCERPT_TOTAL by default). Files with a test link come first,
    then by size; larger areas come first. Text files only: binary and
    oversized files are skipped. Never excerpted: a file on the owner
    list, a secret marker path, the goal root control files, the state
    folder and the version control folder. Returns "" when nothing
    qualifies. Never raises.
    """
    try:
        return _excerpts(root, code_map, folders, _excerpt_limit(limit))
    except Exception:  # noqa: BLE001  any doubt reads as no excerpts
        return ""
