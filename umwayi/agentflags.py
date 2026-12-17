"""Muse try 7, the rest of the agent options (Opt-1, Opt-5 to Opt-8, 2026-12-17).

Each key is optional on an agent entry; absent means today's argv byte for byte.
The validators and argv pieces here are pure functions of their arguments so
that umwayi/agents.py and umwayi/muse.py only call them, with the smallest
lines, at the places that must pass the new flags.

Flag names and value words are taken from the installed binaries
(`muse exec --help`, `claude --help`), never from memory. A flag the
installed binary does not list is not built.

Opt-1 (structured replies): Muse `--output-schema FILE`, Claude Code
`--json-schema SCHEMA` with `--output-format json`. Key `schema: true|false`
on an agent (default false). When true AND the caller passes a JSON schema (a
dict) for the ask, the argv carries the schema flag the way the helper's flag
wants it: a temp file path for Muse, inline JSON for Claude Code.
Opt-5 (cost cap): Claude Code `--max-budget-usd`. Key `max_budget_usd: N`.
Opt-6 (rules as system text): Claude Code `--append-system-prompt` and
`--exclude-dynamic-system-prompt-sections`. Keys `system_text: FILE` and
`exclude_dynamic: true|false`.
Opt-7 (images and other folders): Muse `--image PATH` (repeatable), Claude
Code `--add-dir DIR`. Keys `images: [paths]` and `add_dirs: [dirs]`.
Opt-8 (permissions): Claude Code `--allowedTools`/`--disallowedTools`, Muse
`--permission-profile`. Keys `allowed_tools`, `disallowed_tools` and
`permission_profile`.

The validators raise ValueError with a fixed field message, never the value;
agents.py renders it as `agent N: <message>`, as it does for the model words.
"""

from __future__ import annotations

import json
import os
import re
import atexit
import tempfile
from pathlib import Path

# Opt-1: the schemas for the three asks umwayi sends today, as pure data.
# The vote verdict object, the grow gaps rows and the grow proposal rows.
SCHEMA_VOTE = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["accept", "reject"]},
        "codes": {"type": "array", "items": {"type": "string"},
                  "minItems": 1, "maxItems": 5},
        "line": {"type": "string"},
    },
    "required": ["verdict", "codes", "line"],
    "additionalProperties": False,
}
SCHEMA_GAPS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "module": {"type": "string"},
            "title": {"type": "string"},
            "aim": {"type": "string"},
            "area": {"type": "string"},
            "checks": {"type": "array", "items": {"type": "string"}},
            "clear": {"type": "string",
                      "enum": ["clear yes", "clear no", "yes", "no"]},
            "question": {"type": "string"},
        },
        "required": ["module", "title", "aim", "area", "checks",
                     "clear", "question"],
        "additionalProperties": False,
    },
}
SCHEMA_PROPOSALS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "family": {"type": "string"},
            "problem": {"type": "string"},
            "system": {"type": "string"},
            "mechanism": {"type": "string"},
            "today": {"type": "string"},
            "gap": {"type": "string"},
            "note": {"type": "string"},
        },
        "required": ["family", "problem", "system", "mechanism",
                     "today", "gap", "note"],
        "additionalProperties": False,
    },
}
SCHEMAS = {"vote": SCHEMA_VOTE, "gaps": SCHEMA_GAPS,
           "proposals": SCHEMA_PROPOSALS}

_VOTE, _GAPS, _PROPOSALS = "vote", "gaps", "proposals"

_MISS = object()

_BUDGET_MIN = 0.01
_BUDGET_MAX = 100.0
BUDGET_MESSAGE = "max_budget_usd must be a number from 0.01 to 100"
MUSE_NO_BUDGET = ("agent: Muse has no --max-budget-usd flag; "
                  "the UU count after the run stays the cap. Nothing was started.")
SYSTEM_TEXT_MAX = 8 * 1024
SYSTEM_TEXT_MESSAGE = ("system_text must be a path inside the project, "
                       "at most 8192 bytes, that can be read")
EXCLUDE_DYNAMIC_MESSAGE = "exclude_dynamic must be true or false"
SCHEMA_MESSAGE = "schema must be true or false"
IMAGES_MAX = 4
IMAGE_EACH_MAX = 5 * 1024 * 1024
IMAGES_MESSAGE = ("images must be a list of 1 to 4 .png or .jpg paths "
                  "inside the project or the temp dir, each at most 5 MiB")
ADD_DIRS_MAX = 4
ADD_DIRS_MESSAGE = ("add_dirs must be a list of 1 to 4 existing folders, "
                    "never the home folder or /")
TOOL_NAME = re.compile(r"[A-Za-z0-9_():* .-]{1,60}")
TOOLS_MAX = 30
TOOLS_MESSAGE = ("allowed_tools and disallowed_tools must be lists of 1 to 30 "
                 "tool names from letters, digits and _():* .- (up to 60)")
TOOLS_OVERLAP_MESSAGE = ("a tool in disallowed_tools is never "
                         "also in allowed_tools")
TOOLS_LOOSE_MESSAGE = ("allowed_tools cannot hold '*' alone or 'Bash' "
                       "without a pattern; name what the run may do")
PROFILE_MESSAGE = ("permission_profile must be 1 to 64 letters, "
                   "digits, '-' or '_'")
_PROFILE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_IMAGE_SUFFIX = (".png", ".jpg", ".jpeg")


def _inside(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def _real(path: str) -> str:
    return os.path.realpath(path)


def check_schema(value) -> bool:
    if value is not True and value is not False:
        raise ValueError(SCHEMA_MESSAGE)
    return value


def check_max_budget_usd(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(BUDGET_MESSAGE)
    number = float(value)
    if not _BUDGET_MIN <= number <= _BUDGET_MAX:
        raise ValueError(BUDGET_MESSAGE)
    return number


def claude_budget_argv(value) -> list:
    """['--max-budget-usd', N] for a checked value."""
    return ["--max-budget-usd", str(check_max_budget_usd(value))]


def _resolve_inside(value, root) -> str | None:
    """The real path of `value` when it sits inside root or tmp, else None."""
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    base = Path(root)
    if not base.is_dir():
        return None
    cand = Path(value) if os.path.isabs(value) else base / value
    real = _real(str(cand))
    if _inside(real, _real(str(base))):
        return real
    if _inside(real, _real(tempfile.gettempdir())):
        return real
    return None


def check_system_text(value, root) -> str:
    """The real path of the system text file: inside the project, readable,
    at most 8 KiB. Never a path outside the root."""
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError(SYSTEM_TEXT_MESSAGE)
    base = Path(root)
    cand = Path(value) if os.path.isabs(value) else base / value
    real = _real(str(cand))
    if not base.is_dir() or not _inside(real, _real(str(base))):
        raise ValueError(SYSTEM_TEXT_MESSAGE)
    try:
        size = os.path.getsize(real)
    except OSError:
        raise ValueError(SYSTEM_TEXT_MESSAGE) from None
    if size > SYSTEM_TEXT_MAX:
        raise ValueError(SYSTEM_TEXT_MESSAGE)
    try:
        with open(real, encoding="utf-8") as f:
            f.read()
    except (OSError, ValueError, UnicodeDecodeError):
        raise ValueError(SYSTEM_TEXT_MESSAGE) from None
    return real


def claude_system_argv(value, root) -> list:
    """['--append-system-prompt', TEXT], read at launch."""
    path = check_system_text(value, root)
    with open(path, encoding="utf-8") as f:
        return ["--append-system-prompt", f.read()]


def check_exclude_dynamic(value) -> bool:
    if value is not True and value is not False:
        raise ValueError(EXCLUDE_DYNAMIC_MESSAGE)
    return value


def claude_exclude_dynamic_argv(value) -> list:
    if check_exclude_dynamic(value) is True:
        return ["--exclude-dynamic-system-prompt-sections"]
    return []


def check_images(value, root) -> tuple:
    """Up to 4 .png or .jpg paths, each at most 5 MiB, inside the project
    or the temp dir."""
    if not isinstance(value, list) or not 1 <= len(value) <= IMAGES_MAX:
        raise ValueError(IMAGES_MESSAGE)
    found = []
    for item in value:
        real = _resolve_inside(item, root)
        if real is None or Path(real).suffix.lower() not in _IMAGE_SUFFIX:
            raise ValueError(IMAGES_MESSAGE)
        try:
            size = os.path.getsize(real)
        except OSError:
            raise ValueError(IMAGES_MESSAGE) from None
        if size > IMAGE_EACH_MAX or not os.path.isfile(real):
            raise ValueError(IMAGES_MESSAGE)
        found.append(real)
    if len(set(found)) != len(found):
        raise ValueError(IMAGES_MESSAGE)
    return tuple(found)


def muse_images_argv(value, root) -> list:
    """['--image', P, ...], repeatable, in file order."""
    argv = []
    for path in check_images(value, root):
        argv += ["--image", path]
    return argv


def check_add_dirs(value) -> tuple:
    """Up to 4 existing folders, never the home folder or /."""
    if not isinstance(value, list) or not 1 <= len(value) <= ADD_DIRS_MAX:
        raise ValueError(ADD_DIRS_MESSAGE)
    home = _real(os.path.expanduser("~"))
    found = []
    for item in value:
        if not isinstance(item, str) or not item or "\x00" in item:
            raise ValueError(ADD_DIRS_MESSAGE)
        real = _real(item if os.path.isabs(item) else os.path.abspath(item))
        if real == "/" or real == home:
            raise ValueError(ADD_DIRS_MESSAGE)
        if not os.path.isdir(real):
            raise ValueError(ADD_DIRS_MESSAGE)
        found.append(real)
    if len(set(found)) != len(found):
        raise ValueError(ADD_DIRS_MESSAGE)
    return tuple(found)


def claude_add_dirs_argv(value) -> list:
    """['--add-dir', D1, D2, ...] in folder order."""
    return ["--add-dir", *check_add_dirs(value)]


def check_tool_names(value) -> tuple:
    if (not isinstance(value, list) or not 1 <= len(value) <= TOOLS_MAX
            or any(not isinstance(n, str) or TOOL_NAME.fullmatch(n) is None
                   for n in value)):
        raise ValueError(TOOLS_MESSAGE)
    if len(set(value)) != len(value):
        raise ValueError(TOOLS_MESSAGE)
    return tuple(value)


def check_allowed_tools(value, other=()) -> tuple:
    """Allowed tools: never '*' alone, never 'Bash' without a pattern, and
    never a tool that is also disallowed. `other` is the disallowed tuple."""
    names = check_tool_names(value)
    for name in names:
        if name.strip() in ("*", "Bash"):
            raise ValueError(TOOLS_LOOSE_MESSAGE)
    if set(names) & set(other or ()):
        raise ValueError(TOOLS_OVERLAP_MESSAGE)
    return names


def claude_tools_argv(allowed=(), disallowed=()) -> list:
    argv = []
    if allowed:
        argv += ["--allowedTools", ",".join(check_tool_names(allowed))]
    if disallowed:
        argv += ["--disallowedTools", ",".join(check_tool_names(disallowed))]
    return argv


def check_permission_profile(value) -> str:
    """A Muse named permission profile id. The help names no fixed words,
    only `--permission-profile <ID>`, so any plain id word is accepted."""
    if not isinstance(value, str) or _PROFILE_RE.fullmatch(value) is None:
        raise ValueError(PROFILE_MESSAGE)
    return value


PROFILE_UNCHECKED_LINE = ("agent: the permission profile {name} is not checked against Muse's own list of profiles "
                          "(its help names none). A wrong name fails when Muse starts.")
_PROFILE_SAID = set()


def muse_profile_argv(value) -> list:
    name = check_permission_profile(value)
    if name not in _PROFILE_SAID:  # said once per profile and process, on stderr, when the run's command is built
        _PROFILE_SAID.add(name)
        import sys as _sys
        print(PROFILE_UNCHECKED_LINE.format(name=name), file=_sys.stderr)
    return ["--permission-profile", name]


def schema_wanted(agent, schema) -> bool:
    """True when the agent opts in AND the caller passes a JSON schema dict."""
    return getattr(agent, "schema", False) is True and isinstance(schema, dict)


def write_schema_temp(schema: dict, root=None) -> str:
    """The file holding the schema JSON for Muse `--output-schema`, mode 600. With a root it sits in the project's
    own ignored `.umwayi/tmp` folder (mode 700), so a file left by a killed process is at least in that folder;
    without a root, or when that folder cannot be made, it is an OS temp file."""
    folder = None
    if root is not None:
        try:
            folder = Path(root) / ".umwayi" / "tmp"
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(str(folder), 0o700)
        except OSError:
            folder = None
    fd, path = tempfile.mkstemp(prefix="umwayi-schema-", suffix=".json", dir=str(folder) if folder else None)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(schema, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    atexit.register(_remove_quietly, path)  # the caller keeps no handle: the file goes when the process ends
    return path


def _remove_quietly(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def claude_schema_argv(agent, schema) -> list:
    """['--json-schema', JSON, '--output-format', 'json'] when wanted."""
    if not schema_wanted(agent, schema):
        return []
    return ["--json-schema", json.dumps(schema, separators=(",", ":"),
                                       sort_keys=True),
            "--output-format", "json"]


def muse_schema_argv(agent, schema, root=None) -> list:
    """['--output-schema', FILE] when wanted; the file is JSON, mode 600, under the root's .umwayi/tmp when a root is given."""
    if not schema_wanted(agent, schema):
        return []
    return ["--output-schema", write_schema_temp(schema, root)]


def claude_extra(agent, root, schema=None) -> list:
    """Every new Claude Code argv piece of this agent, in flag order."""
    argv = []
    if getattr(agent, "max_budget_usd", None) is not None:
        argv += claude_budget_argv(agent.max_budget_usd)
    if getattr(agent, "system_text", None) is not None:
        argv += claude_system_argv(agent.system_text, root)
    if getattr(agent, "exclude_dynamic", False) is True:
        argv += ["--exclude-dynamic-system-prompt-sections"]
    if getattr(agent, "add_dirs", ()):
        argv += claude_add_dirs_argv(list(agent.add_dirs))
    allowed = tuple(getattr(agent, "allowed_tools", ()) or ())
    disallowed = tuple(getattr(agent, "disallowed_tools", ()) or ())
    if allowed or disallowed:
        check_allowed_tools(list(allowed), list(disallowed))
        argv += claude_tools_argv(list(allowed), list(disallowed))
    argv += claude_schema_argv(agent, schema)
    return argv


def muse_extra(agent, root, schema=None) -> list:
    """Every new Muse argv piece of this agent, in flag order."""
    argv = []
    if getattr(agent, "images", ()):
        argv += muse_images_argv(list(agent.images), root)
    if getattr(agent, "permission_profile", None) is not None:
        argv += muse_profile_argv(agent.permission_profile)
    argv += muse_schema_argv(agent, schema, root)
    return argv


# ------------------------------------------------------- Opt-1 structured parse


def _pipe(schema_name: str, text, kw):
    """The pipe parser result for this schema, with the caller's keywords."""
    if schema_name == _VOTE:
        from umwayi import panel
        if "nonce" not in kw:
            raise ValueError("parse_structured vote needs nonce")
        return panel.parse_verdict(text, kw["nonce"])
    if schema_name == _GAPS:
        from umwayi import goalgaps
        for key in ("nonce", "module", "code_map"):
            if key not in kw:
                raise ValueError(f"parse_structured gaps needs {key}")
        return goalgaps.parse_gaps(text, kw["nonce"], kw["module"],
                                   kw["code_map"])
    if schema_name == _PROPOSALS:
        from umwayi import goalproven
        for key in ("nonce", "area", "fields"):
            if key not in kw:
                raise ValueError(f"parse_structured proposals needs {key}")
        return goalproven.parse_row(text, kw["nonce"], kw["area"],
                                    kw["fields"])
    raise ValueError(f"unknown schema: {schema_name}")


def _json_value(text):
    """The decoded JSON of the helper answer, or _MISS when it is not JSON."""
    if not isinstance(text, str):
        return _MISS
    try:
        return json.loads(text)
    except ValueError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start, end = text.find(open_c), text.rfind(close_c)
        if 0 <= start < end:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    return _MISS


def _no_pipes(value) -> bool:
    return isinstance(value, str) and "|" not in value and "\n" not in value \
        and "\r" not in value and "\x00" not in value


def _vote_pipe(nonce, data) -> str:
    from umwayi import panel
    return f"{panel.TAG} {nonce} " + json.dumps(data, separators=(",", ":"))


def _gaps_pipe(rows) -> str:
    lines = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("parse_structured gaps rows must be objects")
        for key in ("module", "title", "aim", "area", "clear", "question"):
            if key not in row or not _no_pipes(row[key]):
                raise ValueError("parse_structured gaps rows must hold "
                                 "pipe-safe text fields")
        checks = row.get("checks")
        if (not isinstance(checks, list) or not checks
                or any(not _no_pipes(c) or ";" in c for c in checks)):
            raise ValueError("parse_structured gaps checks must be a "
                             "non-empty list of ';'-free lines")
        clear = str(row["clear"]).strip().lower()
        if clear == "yes":
            clear = "clear yes"
        elif clear == "no":
            clear = "clear no"
        if clear not in ("clear yes", "clear no"):
            raise ValueError("parse_structured gaps clear must say "
                             "clear yes or clear no")
        lines.append("|".join(["goal", row["module"], row["title"],
                               row["aim"], row["area"], "; ".join(checks),
                               clear, row["question"]]))
    return "\n".join(lines)


def _proposals_pipe(rows) -> str:
    lines = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("parse_structured proposals rows must be objects")
        for key in ("family", "problem", "system", "mechanism", "today",
                    "gap", "note"):
            if key not in row or not _no_pipes(row[key]):
                raise ValueError("parse_structured proposals rows must hold "
                                 "pipe-safe text fields")
        lines.append("|".join(["row", row["family"], row["problem"],
                               row["system"], row["mechanism"], row["today"],
                               row["gap"], row["note"]]))
    return "\n".join(lines)


def parse_structured(text, schema_name, **kw):
    """The pipe parser's structures from a helper's JSON answer.

    `schema_name` is vote, gaps or proposals. A JSON answer is validated
    and rendered to the pipe lines the parser reads, so the result is the
    same structures the pipe parsers return. An answer that is not JSON
    falls back to the pipe parser (nothing breaks when the schema the
    argv carried was ignored). Unknown schema or JSON of the wrong shape
    is a ValueError, never a guessed row.
    """
    if schema_name not in SCHEMAS:
        raise ValueError(f"unknown schema: {schema_name}")
    data = _json_value(text)
    if data is _MISS:
        return _pipe(schema_name, text, kw)
    if schema_name == _VOTE:
        if (not isinstance(data, dict) or set(data) != {"verdict", "codes", "line"}
                or data["verdict"] not in ("accept", "reject")
                or not isinstance(data["codes"], list) or not data["codes"]
                or not all(isinstance(c, str) for c in data["codes"])
                or not isinstance(data["line"], str)):
            raise ValueError("parse_structured vote must hold "
                             "verdict, codes and line")
        if "nonce" not in kw:
            raise ValueError("parse_structured vote needs nonce")
        verdict = _vote_pipe(kw["nonce"], data)
        from umwayi import panel
        found = panel.parse_verdict(verdict, kw["nonce"])
        if found is None:
            raise ValueError("parse_structured vote must hold "
                             "verdict, codes and line")
        return found
    if not isinstance(data, list):
        raise ValueError(f"parse_structured {schema_name} must be a list")
    if schema_name == _GAPS:
        return _pipe(schema_name, _gaps_pipe(data), kw)
    return _pipe(schema_name, _proposals_pipe(data), kw)
