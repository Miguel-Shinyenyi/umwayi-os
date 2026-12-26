"""G-0689c (Q-1375): the module talk for a person at the terminal (owner flow, step 2).

The owner flow: a person and the panel agree a main goal; the panel then breaks it into modules the same way (research, suggest,
agree with the person); the modules are arranged core up and become goals. Before this file only the shadow mode stand-in
(`deploy/maingoal.py` `_Standin`) wrote the module list, and it types `agree` itself. For a person the web chat
(`deploy/chatwire.py`) and `--talk` (a verdict on a whole draft) existed, but nothing walked the person through the modules.

    python3 -m deploy.maingoal modules ROOT --guide NAME [--replace]

The guide proposes ONE module at a time with a `Sources:` line that names stored research (`umwayi/research.py`, the same
check as the main goal talk: no sources, no suggestion). The person types, per suggestion:

    agree                       take it as it is
    edit NAME | line | line     take it with this name and these lines (an empty NAME keeps the name)
    no [reason]                 refuse it; the guide proposes another with the reason as data
    any other line              a remark; the guide revises its suggestion
    done                        no more modules (needs one)
    stop                        end; nothing is written

When the list is done the person sees it in build order (core first, `module_order` of the main goal: the same order that
`advance_module` follows) and types `agree` once more. The file is then written like `advance_module` writes it: the old file is
copied to `.umwayi/backup/<stamp>-main-goal.md` and read back first, a copy that differs refuses, then `atomic_write`.

The person's answers come only from `read_line`, and only with a terminal (`tty`). Nothing here answers for a person. Shadow mode
has no person: its stand-in (`_Standin`) writes the modules as before and is not changed. Standard library and `umwayi` only."""

from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import sys
from pathlib import Path

from deploy import maingoal

SUGGEST_TAG = "UMWAYI-MODULE-SUGGEST"
MAX_MODULES = 12
MAX_ASKS = 30          # guide runs of one talk, refusals and remarks included
MAX_BODY = 6           # lines under one module heading
MAX_LINE = 300
MAX_NAME = 60
LINE_NOT_TTY = "Ask me first: the modules are agreed with a person at a terminal. Nothing was started."
LINE_WRITTEN = "Modules: %d module(s) are written to %s, core first. The backup is %s."
_AGREED = re.compile(r"agreed\s+\d{4}-\d{2}-\d{2}", re.I)


def _one(text, limit=MAX_LINE) -> str:
    return " ".join(str(text).split())[:limit]


def parse_suggestion(text: str, nonce: str, taken=()):
    """One suggestion from the last tagged line with this nonce: ('module', name, body, depends) or ('done', why), else None.
    Closed: a name that is empty, long, a heading mark, a fixed part, a date part or already taken is no suggestion."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith(f"{SUGGEST_TAG} {nonce} "):
            found = line[len(SUGGEST_TAG) + len(nonce) + 2:]
    if found is None:
        return None
    try:
        d = json.loads(found)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    if set(d) == {"done", "why"} and d["done"] is True and isinstance(d["why"], str):
        return ("done", _one(d["why"]))
    if set(d) != {"name", "body", "depends_on"} or not isinstance(d["name"], str):
        return None
    name = _one(d["name"], MAX_NAME + 1)
    if not valid_name(name, taken):
        return None
    body, deps = d["body"], d["depends_on"]
    if not isinstance(body, list) or not 1 <= len(body) <= MAX_BODY or not all(isinstance(x, str) and x.strip() for x in body):
        return None
    if not isinstance(deps, list) or not all(isinstance(x, str) for x in deps):
        return None
    low = {t.lower() for t in taken}
    return ("module", name, tuple(_one(x) for x in body), tuple(_one(x, MAX_NAME) for x in deps if _one(x, MAX_NAME).lower() in low))


def valid_name(name, taken=()) -> bool:
    n = str(name)
    return (bool(n.strip()) and len(n) <= MAX_NAME and "\n" not in n and not n.lstrip().startswith("#") and "`" not in n
            and n.strip().lower() not in maingoal._MODULE_RESERVED and not _AGREED.match(n.strip())
            and n.strip().lower() not in {t.lower() for t in taken} and "," not in n)


def suggest_prompt(text, agreed, refused, remark, nonce, research_text="") -> str:
    """The panel prompt for one suggestion. Same shape rules as the stand-in's rewrite: core first, each later module rests on
    the ones before it. All the person's words and the main goal are data between marker lines."""
    from deploy import shadow
    from umwayi import diligence
    lines = ["You are the guide of a project. A person and the panel have agreed its main goal. Now you break it into modules with "
             "the person, one module at a time. You only read: change no file. You may use your own read tools to look at the "
             "repository.",
             "Suggest the next ONE module. Build the core first: a module may rest only on modules already agreed. Each module is a "
             "part that can become goals and be built and checked on its own. Give it a short name and one to "
             f"{MAX_BODY} lines on what it holds and how its end is checked. Name the agreed modules it depends on. When the agreed "
             "modules already cover the main goal, answer that you are done.",
             "Look at how current efficient systems break down this kind of work, and say what you copy. Take no company name and "
             "no secret.", diligence.block("talk").rstrip("\n")]
    if research_text:
        lines.append(research_text.rstrip("\n"))
    lines += shadow.data_block(nonce, "The main goal", text)
    lines += shadow.data_block(nonce, "The modules agreed so far", "\n".join(
        f"- {n}: {' '.join(b)}" + (f" (depends on {', '.join(d)})" if d else "") for n, b, d in agreed) or "(none yet)")
    lines += shadow.data_block(nonce, "Modules the person refused", "\n".join(refused) or "(none)")
    lines += shadow.data_block(nonce, "What the person said about your last suggestion", remark or "(nothing)")
    lines += ["End with one `Sources: R-0001` line naming the stored research you used, then exactly one line: "
              f'{SUGGEST_TAG} {nonce} {{"name": "NAME", "body": ["line", "line"], "depends_on": ["agreed module"]}} '
              f'or {SUGGEST_TAG} {nonce} {{"done": true, "why": "one sentence"}}', f"Nonce: {nonce}"]
    return "\n".join(lines)


def assemble(text: str, mods, replace_existing=True) -> str:
    """The main goal with its module sections replaced by `mods` ([(name, body, depends)]) and the current module heading (`maingoal.MODULE_HEADING`) set to the
    first module in build order (`maingoal.module_order`, the order `advance_module` follows). Keeps the preamble, `Where this ends`,
    `Context`, the dated parts and `What the panel said`. The shape: end, modules, current module, the rest. Pure."""
    lines = text.rstrip("\n").split("\n")
    heads = [i for i, l in enumerate(lines) if re.match(r"##\s", l)]
    pre = lines[:heads[0]] if heads else lines
    secs = []
    for n, i in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        secs.append((re.match(r"##\s+(.*?)\s*$", lines[i]).group(1), lines[i:end]))
    reserved = maingoal._MODULE_RESERVED
    kept = [(n, s) for n, s in secs if (n.lower() in reserved or _AGREED.match(n)) and n.lower() != "current module"]
    first = [s for n, s in kept if n.lower() == "where this ends"]
    rest = [s for n, s in kept if n.lower() != "where this ends"]
    body = []
    for name, lns, deps in mods:
        body += [f"## {name}", ""] + list(lns) + ([""] + [f"Depends on: {', '.join(deps)}"] if deps else []) + [""]
    probe = "\n".join(["\n".join(pre)] + ["\n".join(s) for s in first] + ["\n".join(body)])
    order = maingoal.module_order(probe)
    out = list(pre)
    for s in first:
        out += s if out and out[-1] == "" else [""] + s
    out += [""] + body + [maingoal.MODULE_HEADING, "", order[0] if order else mods[0][0], ""]
    for s in rest:
        out += s if out[-1] == "" else [""] + s
    return "\n".join(out).rstrip("\n") + "\n"


def _write(root, new: str, when: str, out) -> str | None:
    """The backup of `advance_module` first (written, read back, equal), then the file. Returns the backup name or None after one refusal line."""
    from umwayi.fsutil import atomic_write
    base = Path(root)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = base / ".umwayi" / "backup"
    keep = folder / f"{stamp}-{maingoal.FILE}"
    try:
        original = (base / maingoal.FILE).read_bytes()
        folder.mkdir(parents=True, exist_ok=True)
        keep.write_bytes(original)
        copied = keep.read_bytes()
    except OSError:
        out("Modules: refused, the backup could not be written. Nothing was changed.")
        return None
    if copied != original:
        out("Modules: refused, the backup does not match. Nothing was changed.")
        return None
    if len(new) > maingoal.MAX_FILE:
        out(f"Modules: refused, the file would be longer than {maingoal.MAX_FILE} characters. Nothing was changed.")
        return None
    atomic_write(base / maingoal.FILE, new.encode("utf-8"))
    maingoal._prune_module_backups(folder, keep)
    return keep.name


def talk(root, guide, when: str, run=None, read_line=input, out=print, tty=None, nonce=lambda: secrets.token_hex(8),
         replace=False, environ=None, warm=None) -> bool:
    """The module talk. True when the module list was written to main-goal.md. Never answers for the person: every answer is
    `read_line`, and without a terminal (`tty`) it starts nothing. A guide that gives no usable suggestion twice in a row ends the talk."""
    from deploy import researchstep, shadow
    from umwayi import goaltree, research
    env = os.environ if environ is None else environ
    if not (tty or sys.stdin.isatty)():
        out(LINE_NOT_TTY)
        return False
    try:
        text = maingoal.read(root)
    except maingoal.MainGoalError as e:
        out(f"No: {e}. Nothing was started.")
        return False
    if maingoal.modules(text) and not replace:
        out("Modules: the main goal has modules already. Add --replace to agree new ones (the old file is kept as a backup). Nothing was started.")
        return False
    if goaltree.record_path(root).exists():
        out("Modules: a goal tree of the old modules is there. Move it away first. Nothing was changed.")
        return False
    topic = maingoal._research_topic(text)
    today = str(when)[:10]
    researchstep.ensure(root, topic, today, run=run, out=out, environ=env)
    agreed, refused, remark, asks, bad, done = [], [], "", 0, 0, False
    names = lambda: [n for n, _b, _d in agreed]  # noqa: E731
    out("Modules: the guide suggests one module at a time. Type agree, edit NAME | line, no REASON, a remark, done or stop.")
    while True:
        cur, finishing = None, False
        while cur is None:
            if asks >= MAX_ASKS or len(agreed) >= MAX_MODULES:
                finishing = True
                break
            asks += 1
            n, box = nonce(), {}

            def ask(prompt, box=box):
                box["reply"] = (run or shadow._agent_run)(str(root), guide, prompt)
                return box["reply"]
            prompt = suggest_prompt(text, agreed, refused, remark, n,
                                    research.block(root, topic, today) if research.enabled(env) else "")
            try:
                _r, ok, line = research.ask_checked(ask, prompt, root, topic, today, env)
            except Exception:  # noqa: BLE001  a guide that cannot run gives no suggestion
                ok, line = False, ""
            got = parse_suggestion(box.get("reply", ""), n, names()) if ok else None
            if not ok:
                out(f"  {guide}: {line or 'gave no answer'}")
            if got is None:
                bad += 1
                if bad >= 2:
                    out(f"Modules: the guide gave no suggestion that could be read. Nothing was written.")
                    return False
                out(f"  {guide}: gave no suggestion that could be read, asking again.")
                continue
            bad, remark = 0, ""
            if got[0] == "done":
                if not agreed:
                    out(f"  {guide}: says it is done with no module. Nothing was written.")
                    return False
                out(f"  {guide}: the modules cover the main goal. {got[1]}")
                finishing = True
                break
            cur = got
        if finishing:
            if not agreed:
                out("Modules: no module was agreed. Nothing was written.")
                return False
            break
        _t, name, body, deps = cur
        out(f"Suggestion: {name}")
        for b in body:
            out(f"  {b}")
        if deps:
            out(f"  Depends on: {', '.join(deps)}")
        while True:  # the person's answer to this suggestion; an unusable edit or an early done asks again
            try:
                line = _one(read_line("> "))
            except EOFError:
                line = "stop"
            low = line.lower()
            if low == "stop" or not line:
                out("The talk ended. main-goal.md was not changed.")
                return False
            if low == "agree":
                agreed.append((name, list(body), list(deps)))
            elif low == "edit" or low.startswith("edit "):
                parts = [p.strip() for p in line[4:].split("|")]
                new_name = parts[0] or name
                if not valid_name(new_name, names()) or any(not p for p in parts[1:]) or len(parts) - 1 > MAX_BODY:
                    out("That edit is not usable (a name that is empty, used or reserved, or an empty line). Answer again.")
                    continue
                agreed.append((new_name, parts[1:] or list(body), list(deps)))
            elif low == "done":
                if not agreed:
                    out("No module is agreed yet. Agree one first, or stop.")
                    continue
                done = True
            elif low == "no" or low.startswith("no "):
                why = line[2:].strip() or "no reason given"
                refused.append(f"{name}: {why}")
                remark = f"the person refused {name}: {why}"
            else:
                remark = f"about {name}: {line}"
            break
        if done:
            break
    mods = list(agreed)
    new = assemble(text, mods)
    try:
        maingoal.current_module(new)
    except maingoal.MainGoalError:
        out("Modules: the list is not in the shape of a main goal. Nothing was written.")
        return False
    order = maingoal.module_order(new)
    out("The modules in build order:")
    for i, n in enumerate(order, 1):
        out(f"  {i}. {n}")
    out("Type agree to write them to main-goal.md, or stop.")
    try:
        final = _one(read_line("> ")).lower()
    except EOFError:
        final = "stop"
    if final != "agree":
        out("The talk ended. main-goal.md was not changed.")
        return False
    name = _write(root, new, when, out)
    if name is None:
        return False
    out(LINE_WRITTEN % (len(order), Path(root) / maingoal.FILE, name))
    try:
        from umwayi import logbook
        logbook.append(Path(root), logbook.Entry(
            shadow.log_today(root, when), "umwayi main goal",
            f"{maingoal.FILE} got {len(order)} module(s) after a talk between the person and the guide {guide}: {', '.join(order)}",
            "the person typed agree at a terminal; each module came with a Sources line of stored research",
            "No task row was added and nothing was started by this entry."))
    except Exception:  # noqa: BLE001  the file is written; a logbook that cannot be written does not undo it
        pass
    (warm or maingoal._warm_helpers)(root, out)
    return True


def main(argv, out=print, today=None, **kw) -> int:
    """`modules ROOT --guide NAME [--replace]`: 0 written, 2 not written, 64 usage."""
    usage = "usage: python3 -m deploy.maingoal modules ROOT --guide NAME [--replace]"
    args = list(argv)
    replace = "--replace" in args
    if replace:
        args.remove("--replace")
    if len(args) != 3 or args[1] != "--guide" or not maingoal._NAME.fullmatch(args[2]):
        out(usage)
        return 64
    if today is None:
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    return 0 if talk(args[0], args[2], today, out=out, replace=replace, **kw) else 2
