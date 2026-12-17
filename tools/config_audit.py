"""Opt-12: keys against use. What each example config declares, and what reads it.

For each KEY of each example config and of the project key list in
umwayi/anyproject.py, this tool finds the code that READS it: a search of
umwayi/, deploy/ and tools/ for the key string as a dict key or attribute
read. Tests, docs and the files being audited are not searched. A key with
no reader is unread, which is a finding.

Read only: it never writes. Standard library only. Exit 0 with the table,
exit 2 when a config file it should read is missing.

    python3 -m tools.config_audit           the table on standard output
    python3 -m tools.config_audit --json    the same result as JSON
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# units.example.yaml does not exist in this repository, so the audit reads
# the real units.yaml at the root in its place. Everything else is an
# example file. Keys are the active (non comment) mapping keys, so a key
# that is only suggested in a comment is out of scope and said so in
# docs/config-audit.md.
CONFIGS = (
    {"config": "units.yaml", "file": "units.yaml"},
    {"config": "autonomy.example.yaml", "file": "autonomy.example.yaml"},
    {"config": "agents.example.yaml", "file": "agents.example.yaml"},
    {"config": "goal.rules.example.yaml", "file": "goal.rules.example.yaml"},
    {"config": "serve.rules.example.yaml", "file": "serve.rules.example.yaml"},
    {"config": "schedule.example.yaml", "file": "schedule.example.yaml"},
)

# The project key list of umwayi/anyproject.py (its module docstring and its
# reads of umwayi.json): brand, own files, test command, tools, commit
# author and excerpts. The tools and commit_author subkeys are listed too.
ANYPROJECT_KEYS = (
    "project_name", "pr_header", "own_files", "test_command", "tools",
    "merge_main", "pr_number", "generated_files", "commit_author", "name",
    "email", "excerpts",
)

SEARCH_DIRS = ("umwayi", "deploy", "tools")
MAX_READERS = 3
SELF = Path(__file__).resolve()

_KEY_LINE = re.compile(r"\s*(?:-\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:")


def config_keys(root: Path, filename: str) -> list:
    """The active mapping keys of one YAML file, in file order. Never raises
    for a missing file: the caller reports it."""
    keys, seen = [], set()
    for line in (root / filename).read_text(encoding="utf-8").splitlines():
        if re.match(r"\s*#", line):
            continue
        m = _KEY_LINE.match(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            keys.append(m.group(1))
    return keys


def search_files(root: Path) -> list:
    """Every .py file under umwayi/, deploy/ and tools/, except tests and
    caches. Read only."""
    out = []
    for dirname in SEARCH_DIRS:
        for path in sorted((root / dirname).rglob("*.py")):
            if path.resolve() == SELF:
                continue  # the audit instrument is not product code, so it cannot read a key into use
            rel = path.relative_to(root).as_posix()
            if "/tests/" in rel or "/test" in rel.split("/")[-1][:5]:
                continue
            if "__pycache__" in rel:
                continue
            if "/data/" in rel:
                continue
            out.append(path)
    return out


def readers_for(key: str, files: list, root: Path) -> list:
    """Repo relative file:line hits where key is a dict key or attribute
    read: "key", 'key' or .key. At most MAX_READERS are kept, in a fixed
    order; the count is reported separately."""
    pat = re.compile(r"\"%s\"|'%s'|\.%s\b" % (re.escape(key), re.escape(key), re.escape(key)))
    hits, total = [], 0
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if pat.search(line):
                total += 1
                if len(hits) < MAX_READERS:
                    hits.append("%s:%d" % (path.relative_to(root).as_posix(), n))
    return hits, total


def audit(root: Path) -> dict:
    """The whole audit: rows of config, key, readers and status, plus the
    unread list. Pure apart from reading the repository. Never raises for
    bad input; a missing config file is reported in errors."""
    rows, unread, errors = [], [], []
    files = search_files(root)
    for entry in CONFIGS:
        try:
            keys = config_keys(root, entry["file"])
        except OSError:
            errors.append("missing: %s" % entry["file"])
            continue
        for key in keys:
            hits, total = readers_for(key, files, root)
            status = "used" if hits else "not found"
            rows.append({"config": entry["config"], "key": key, "readers": hits,
                         "hits": total, "status": status})
            if status == "not found":
                unread.append("%s:%s" % (entry["config"], key))
    for key in ANYPROJECT_KEYS:
        hits, total = readers_for(key, files, root)
        status = "used" if hits else "not found"
        rows.append({"config": "anyproject", "key": key, "readers": hits,
                     "hits": total, "status": status})
        if status == "not found":
            unread.append("anyproject:%s" % key)
    return {"rows": rows, "unread": unread, "errors": errors}


def table(result: dict) -> str:
    lines = ["key | config | readers | status"]
    for row in result["rows"]:
        readers = ", ".join(row["readers"]) if row["readers"] else "-"
        lines.append("%s | %s | %s | %s" % (row["key"], row["config"], readers, row["status"]))
    lines.append("keys not found in code: %d (a string match: not proof that a key is unused)" % len(result["unread"]))
    for name in result["unread"]:
        lines.append("not found in code: %s" % name)
    for error in result["errors"]:
        lines.append(error)
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit example config keys against use.")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--root", default=str(REPO), help="the repository root to audit")
    args = parser.parse_args(argv)
    result = audit(Path(args.root))
    if result["errors"]:
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(table(result), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
