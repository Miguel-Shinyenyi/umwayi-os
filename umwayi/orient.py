"""The orientation of a helper (the owner, 2026-12-18, queue G-0338): the overall context and the code map, given once to the
one session of each helper in use, so that when it starts work it knows what it is doing.

What this file does, with no subprocess, no network and no model call of its own:

  * `compose(root, agent, model, may_see_user_text)`: the text for ONE helper. A fixed header (agent, model, project), the
    overall context of the project (its CLAUDE.md and README first lines, the titles of docs/, the headings of
    MASTER_CONTEXT.md when there is one), the code map as a compact table, and, only when the data rule allows the helper,
    the main goal and the titles of the open queue rows. Returned only, never stored. Every line of a file passes the
    scribe's line filter, so a key shaped run, a Bearer word, an email or a foreign path drops the whole line.
  * `plan(...)`: whether this start of a helper gets the text. Every helper is assumed to resume (the owner, 2026-12-18), so
    the full text goes ahead of the first prompt of a new session, once, and nothing is added after. Two cases repeat a SHORT
    text (header and code map) at every start: a platform listed in `helpersession.NO_RESUME` (empty; an entry needs a real
    run that shows it cannot resume), and a start with no session held by umwayi (`session: false`, or a platform with no
    session flag, such as OpenCode over ACP), where nothing remembers.
  * `wrap(prompt, text)`: the fenced block `<orientation>` before the task prompt.
  * `warm`: the owner's own command (`python3 -m umwayi.orient warm`), a dry run unless `--go`.

The code map comes from the record the map build wrote (`.umwayi/code-map.json`) or from `build_map(root)`, which the caller
passes in (this file never starts a process). A fault anywhere gives the prompt unchanged and one fixed line, never a stop.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from umwayi import codemap, helpersession, scribe
from umwayi.datarule import reads_user_text

CAP = 48 * 1024  # the full text
SHORT_CAP = 12 * 1024  # header and code map
ENV_OFF = "UMWAYI_ORIENT"  # set to 0: nothing is added to any prompt
LINE_FAILED = "Orientation: failed, the helper starts without it."
LINE_CUT = "[cut]"
LINE_NO_PERSONAL = "Personal files were not given to this helper."
LINE_NO_MAP = "No code map was built here yet."
OPEN, CLOSE = "<orientation>", "</orientation>"
MAX_PROMPT = 100 * 1024  # the prompt limit of agents.MAX_PROMPT_BYTES; with the text added the prompt must still fit
CONTEXT_CAP = 14 * 1024
MAP_CAP = 24 * 1024
GOAL_CAP = 8 * 1024
MAX_QUEUE_ROWS = 40
MAX_DOCS = 80
MAX_AREAS = 40
TOP_FILES = 5
INSTRUCTION = "Read this, then reply with the single word ready."
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _clean(lines, root):
    out = []
    for line in lines:
        got = scribe.clean_line(line, root)
        if got is not None:
            out.append(got)
    return out


def _fit(lines, limit):
    """The lines joined, cut at a line boundary under `limit` bytes, with the fixed [cut] line when something was left out."""
    out, size = [], 0
    for line in lines:
        need = len(line.encode("utf-8")) + 1
        if size + need > limit - (len(LINE_CUT) + 1):
            out.append(LINE_CUT)
            break
        out.append(line)
        size += need
    return "\n".join(out)


def _text_lines(path, cap=64 * 1024):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(cap).splitlines()
    except OSError:
        return []


def _heading(path):
    for line in _text_lines(path, 8 * 1024):
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return ""


def _context(root):
    base = Path(root)
    lines = ["## The project"]
    for name, first in (("CLAUDE.md", 60), ("README.md", 30)):
        got = [x for x in _text_lines(base / name, 16 * 1024)[:first] if x.strip()]
        if got:
            lines.append("### " + name + " (first lines)")
            lines.extend(got)
    heads = [x for x in _text_lines(base / "MASTER_CONTEXT.md") if x.startswith("#")]
    if heads:
        lines.append("### MASTER_CONTEXT.md (headings only)")
        lines.extend(heads[:80])
    try:
        docs = sorted(p for p in (base / "docs").iterdir() if p.is_file() and p.suffix == ".md")
    except OSError:
        docs = []
    if docs:
        lines.append("### docs/ (file and first heading)")
        for path in docs[:MAX_DOCS]:
            lines.append("docs/%s: %s" % (path.name, _heading(path) or "no heading"))
        if len(docs) > MAX_DOCS:
            lines.append("and %d more" % (len(docs) - MAX_DOCS))
    return _fit(_clean(lines, root), CONTEXT_CAP)


def _record(root, build_map):
    try:
        data = json.loads(codemap.record_path(root).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("areas"), list):
            return data
    except (OSError, ValueError):
        pass
    if build_map is not None:
        try:
            data = build_map(root)
            if isinstance(data, dict) and isinstance(data.get("areas"), list):
                return data
        except Exception:
            return None
    return None


def _num(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _map_text(root, build_map, limit):
    data = _record(root, build_map)
    if data is None:
        return LINE_NO_MAP
    areas = [a for a in data["areas"] if isinstance(a, dict) and isinstance(a.get("files"), list)]
    lines = ["## The code map",
             "rules file: %s. Each area: files and lines. Under it the biggest files, with how many tests were found."
             % ("yes" if data.get("rules_file") else "no")]
    for area in areas[:MAX_AREAS]:
        files = [f for f in area["files"] if isinstance(f, dict)]
        lines.append("%s | %d files | %d lines" % (area.get("area"), len(files), sum(_num(f.get("lines")) for f in files)))
        for f in sorted(files, key=lambda f: -_num(f.get("bytes")))[:TOP_FILES]:
            tests = f.get("tests") if isinstance(f.get("tests"), list) else []
            lines.append("  %s %s %d lines, %d tests" % (f.get("path"), f.get("lang"), _num(f.get("lines")),
                                                          _num(f.get("tests_total")) or len(tests)))
    if len(areas) > MAX_AREAS:
        lines.append("and %d more areas" % (len(areas) - MAX_AREAS))
    skipped = data.get("skipped")
    if isinstance(skipped, list):
        lines.append("skipped files: %d" % len(skipped))
    return _fit(_clean(lines, root), limit)


def _personal(root):
    lines = []
    goal = _text_lines(Path(root) / "main-goal.md", GOAL_CAP)
    if goal:
        lines.append("## The main goal")
        lines.extend(goal)
    try:
        from umwayi import taskqueue
        rows = taskqueue.list_rows(Path(root), "open")
    except Exception:
        rows = []
    if rows:
        lines.append("## Open queue rows (titles only)")
        for row in rows[:MAX_QUEUE_ROWS]:
            lines.append("%s %s" % (row.id, row.title))
        if len(rows) > MAX_QUEUE_ROWS:
            lines.append("and %d more" % (len(rows) - MAX_QUEUE_ROWS))
    return _fit(_clean(lines, root), GOAL_CAP + 6 * 1024) if lines else ""


def _header(root, agent, model, environ):
    name = agent if isinstance(agent, str) and _NAME.fullmatch(agent) else "unknown"
    said = scribe.clean_line(model, None) if isinstance(model, str) and model else None
    word = said if said and len(said) <= 80 else "its own default model"
    project = helpersession.project_key(root, environ)
    return ["# Orientation", "You are agent %s running model %s in project %s." % (name, word, project),
            "This is your one session for this project. It holds every role you take. Keep what you learn.",
            "Swaps to another helper happen only when a model reaches its usage limit."]


def compose(root, agent, model, may_see_user_text, cap=CAP, build_map=None, short=False, environ=None) -> str:
    """The orientation text for one helper. `short` gives the header and the code map only, under SHORT_CAP."""
    limit = min(int(cap), SHORT_CAP) if short else int(cap)
    parts = ["\n".join(_header(root, agent, model, environ))]
    if not short:
        parts.append(_context(root))
    parts.append(_map_text(root, build_map, MAP_CAP))
    if not short:
        parts.append(_personal(root) or "" if may_see_user_text else LINE_NO_PERSONAL)
    return _fit(("\n\n".join(p for p in parts if p)).splitlines(), limit)


def wrap(prompt, text) -> str:
    return OPEN + "\n" + text + "\n" + CLOSE + "\n\n" + prompt


def plan(platform, session):
    """'full' for a session that does not hold the orientation yet, 'short' for a start that repeats it, None when the session
    already holds it. `session` is the `helpersession.Session` of this start, or None when umwayi holds no session for it."""
    if session is not None and getattr(session, "busy", False):
        return None
    if session is None or platform in helpersession.NO_RESUME:
        return "short"
    return None if session.oriented() else "full"


def for_start(root, agent, session, prompt, build_map=None, environ=None):
    """(new prompt, line or None, size, mode). Never raises. Off with UMWAYI_ORIENT=0. Nothing is added when the prompt would
    pass the prompt limit."""
    env = os.environ if environ is None else environ
    if env.get(ENV_OFF) == "0":
        return prompt, None, 0, None
    try:
        mode = plan(agent.platform, session)
        if mode is None:
            return prompt, None, 0, None
        text = compose(root, agent.name, agent.model, reads_user_text(root, agent.name),
                       build_map=None if mode == "short" else build_map,  # a short text repeats at every start: the recorded map only
                       short=(mode == "short"), environ=env)
        out = wrap(prompt, text)
        if len(out.encode("utf-8")) > MAX_PROMPT:
            return prompt, None, 0, None
        return out, None, len(text.encode("utf-8")), mode
    except Exception:
        return prompt, LINE_FAILED, 0, None


def warm(root, helpers, run, go=False, build_map=None, environ=None, out=print):
    """The owner's warm up. Each helper in use once. A helper whose session does not hold the orientation yet gets one short turn
    through `run(agent_name, INSTRUCTION)` (the same `agents.run_agent` path, which adds the orientation ahead of the
    instruction and writes it in the record). A dry run prints names and sizes only. Returns how many it ran or would run."""
    count, seen = 0, set()
    for agent in helpers:
        if agent.name in seen:
            continue
        seen.add(agent.name)
        try:
            with helpersession.use(root, agent.name, agent.platform, session=getattr(agent, "session", None), wait_s=0,
                                   environ=environ) as sess:
                mode = plan(agent.platform, sess)
        except Exception:
            mode = None
        if mode != "full":
            out("orient %s: skipped, %s" % (agent.name, "its session holds it" if mode is None else "it repeats at every start"))
            continue
        size = len(compose(root, agent.name, agent.model, reads_user_text(root, agent.name), build_map=build_map,
                           environ=environ).encode("utf-8"))
        count += 1
        if not go:
            out("orient %s: dry run, would send %d bytes" % (agent.name, size))
            continue
        try:
            ok = getattr(run(agent.name, INSTRUCTION), "code", 1) == 0
        except Exception:
            ok = False
        out("orient %s: %s, %d bytes sent" % (agent.name, "ok" if ok else "failed", size))
    return count


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "warm":
        print("usage: python3 -m umwayi.orient warm [--root PATH] [--go]   (a dry run unless --go)", file=sys.stderr)
        return 2
    where = None
    if "--root" in args and args.index("--root") + 1 < len(args):
        where = args[args.index("--root") + 1]
    where = Path(where or os.getcwd())
    from umwayi import agents
    try:
        helpers = agents.load(where)
    except Exception:
        print("orient: agents.yaml could not be read. Nothing was started.", file=sys.stderr)
        return 2
    go = "--go" in args

    def clock():
        return time.strftime("%Y-%m-%d", time.gmtime())

    warm(where, helpers, lambda name, prompt: agents.run_agent(where, name, prompt, clock), go=go, build_map=codemap.build)
    if not go:
        print("orient: that was a dry run. Add --go to run it. It uses a little of each helper's allowance.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
