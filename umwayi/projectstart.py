"""Muse try 7, step 20: start a project from nothing.

One command starts a project: the driver does every part itself. The
module creates only after an agree recorded in the talk, and only once
per agreement id: a second run with the same agreement creates nothing.
A start that stops halfway goes on from where it stopped and never
creates a second repository: each of the six parts writes one
logbook-style record line to a state file before the next part runs.

The six parts, in order:

1. create the repository, public only with an open source licence
   (the default is MIT), and a first commit with the name and the aim.
2. clone the new repository to the folder, through the injected gh
   runner (`gh repo clone OWNER/NAME FOLDER`). The root files of the
   next part are written into that clone.
3. make the goal root: the main goal file with the talk text, the
   empty rules, the empty queue, the autonomy settings and the units
   file. The shapes are the ones the driver itself uses for a new
   root. No secret and no key is written.
4. add the first check workflow to the new repository. A Python
   project runs the test suite; any other project only runs the
   stated command from the project's own file.
5. add the project to the driver list in OFF state, through
   registry_with_project, which returns the new text while the
   caller writes it. OFF until the owner turns it on.
6. a final record line ``done``.

It never creates a private repository or takes a paid plan (one fixed
line refuses either), never deletes or renames a repository, never
writes a secret or a token into a file or a line, and never submits
anything to an event. A name that is not letters, digits and dash is
refused.

Everything outside the module is INJECTED. ``gh(args)`` runs the
command line of the hosting service and returns ``(code, text)``.
``fs`` is a small object with ``read(path)``, ``write(path, text)``
and ``exists(path)``, or a plain base folder path for direct use.
No real call and no network happens in the tests.

Standard library and umwayi only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date

from umwayi import taskqueue

STATE_PREFIX = "start-"
MAIN_GOAL = "main-goal.md"
RULES = "rules.yaml"
QUEUE = "queue.md"
AUTONOMY = "autonomy.yaml"
UNITS = "units.yaml"
WORKFLOW = ".github/workflows/check.yml"

RULES_TEXT = "rules:\n"
UNITS_TEXT = "version: 1\n"
AUTONOMY_TEXT = (
    "version: 1\n"
    "enabled: false\n"
    "window_days: 90\n"
    "min_decisions: 30\n"
    "min_lower_bound: 850\n"
    "confidence_z: 258\n"
    "revert_weight: 3\n"
    "max_cost_uu: 10\n"
    "cooldown_days: 30\n"
    "max_moves_per_day: 5\n"
)

OPEN_LICENCES = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause",
                 "ISC", "MPL-2.0", "GPL-2.0", "GPL-3.0", "LGPL-3.0",
                 "AGPL-3.0", "Unlicense", "0BSD")

_NAME = re.compile(r"[A-Za-z0-9-]+$")
_ID = re.compile(r"[a-z][a-z0-9-]{1,23}$")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}$")
_AGREE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,200}$")
_SECRET_KEY = re.compile(r"(?i)\b(secret|token|api[_-]?key|password|passwd|auth|credentials?)\b(\s*[:=]\s*)(\S+)")
_SECRET_TOKEN = re.compile(r"\b(ghp_[A-Za-z0-9]+|gho_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9]+|xox[bpas]-[A-Za-z0-9-]{6,})\b")

USAGE = ("usage: project start --owner OWNER --name NAME --folder DIR --registry FILE "
         "--record JSON --aim TEXT [--title TEXT] [--licence LIC] [--language python|other] "
         "[--check-command CMD] [--daily-cap N] [--schedule CRON] [--day YYYY-MM-DD]")

PRIVATE = "refused: a start creates only a public repository with an open source licence."
BAD_NAME = "refused: the name holds only letters, digits and a dash."
BAD_LICENCE = "refused: the licence is not an open source licence of the list."
BAD_ENTRY = "refused: the name cannot be an entry of the project list."
NO_AGREE = "no agree recorded: nothing was started."
MISMATCH = "refused: the folder holds a start for another agreement."
FOREIGN = "refused: the repository already exists and this agreement did not create it."
ALREADY = "already started for this agreement: nothing was started."
STOPPED = "stopped at {part}: run the start again to go on."

MAX_AIM = 5000
MAX_COMMAND = 500


class StartError(Exception):
    """A start that cannot be built or added. The message is the fixed line."""


def _scrub(text) -> str:
    """The text with secret-looking values redacted, bounded in length."""
    redacted = _SECRET_KEY.sub(lambda m: m.group(1) + m.group(2) + "REDACTED", str(text))
    return _SECRET_TOKEN.sub("REDACTED", redacted)


def _one_line(text, limit=MAX_COMMAND) -> str:
    return " ".join(str(text).split())[:limit]


def _real_day(value) -> bool:
    if not isinstance(value, str) or not _DAY.match(value):
        return False
    try:
        date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        return False
    return True


def main_goal_text(title, aim) -> str:
    """The main goal file text for a new root: a heading, the end part,
    and the scrubbed talk text. It passes the driver main goal read."""
    head = _one_line(title, 120) or "Project"
    body = " ".join(str(aim).split())
    if not body:
        raise StartError(USAGE)
    return "# %s\n\n## Where this ends\n\n%s\n" % (head, _scrub(body)[:MAX_AIM])


def workflow_text(command) -> str:
    """A small generic check workflow running one stated command."""
    run = _one_line(command)
    if not run:
        raise StartError(USAGE)
    return (
        "name: check\n"
        "on:\n"
        "  push: {}\n"
        "  pull_request: {}\n"
        "jobs:\n"
        "  check:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - name: run the project check\n"
        "        run: %s\n" % _scrub(run)
    )


def registry_entry(owner, name, licence, cap, schedule) -> dict:
    """The driver list entry for a new project: OFF until the owner
    turns it on. The id is the lowercased name, which must itself be
    a valid entry id."""
    rid = str(name).lower()
    if not _ID.match(rid):
        raise StartError(BAD_ENTRY)
    return {"id": rid,
            "kind": "hackathon",
            "repo": "https://github.com/%s/%s" % (owner, name),
            "branch_prefix": rid[:20] + "/",
            "volume": rid + "-data",
            "queue_file": QUEUE,
            "daily_cap_uu": cap,
            "schedule": schedule,
            "enabled": False,
            "licence": licence}


def registry_with_project(old_text, entry) -> str:
    """The driver list text with the entry added, or unchanged when the
    same entry is already there. The caller writes the returned text.
    Refuses a text out of shape and an entry that clashes with another
    project. Pure: it reads and writes nothing."""
    if not isinstance(old_text, str):
        raise StartError(STOPPED.format(part="project list"))
    try:
        data = json.loads(old_text)
    except ValueError:
        raise StartError(STOPPED.format(part="project list")) from None
    if not isinstance(data, dict) or set(data) != {"version", "projects"} or data["version"] != 1:
        raise StartError(STOPPED.format(part="project list"))
    if not isinstance(data.get("projects"), list) or not data["projects"]:
        raise StartError(STOPPED.format(part="project list"))
    if not isinstance(entry, dict) or not _ID.match(str(entry.get("id", ""))):
        raise StartError(BAD_ENTRY)
    for raw in data["projects"]:
        if not isinstance(raw, dict):
            raise StartError(STOPPED.format(part="project list"))
        if raw.get("id") == entry["id"]:
            if raw.get("repo") == entry.get("repo"):
                return old_text
            raise StartError(STOPPED.format(part="project list"))
        for key in ("volume", "repo"):
            mine, theirs = entry.get(key), raw.get(key)
            if isinstance(mine, str) and isinstance(theirs, str) and mine.lower() == theirs.lower():
                raise StartError(STOPPED.format(part="project list"))
    data["projects"].append(entry)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _disk_fs(base):
    """A small read/write/exists object over a plain base folder path."""
    import os
    from pathlib import Path

    root = Path(os.fspath(base))

    class _Disk:
        def read(self, path):
            with open(str(path), "r", encoding="utf-8") as handle:
                return handle.read()

        def write(self, path, text):
            target = Path(str(path))
            target.parent.mkdir(parents=True, exist_ok=True)
            data = str(text).encode("utf-8")
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)

        def exists(self, path):
            return Path(str(path)).exists()

    void = _Disk()
    void.root = root
    return void


import os as _os


def _as_fs(fs):
    if isinstance(fs, (str, bytes, _os.PathLike)):
        return _disk_fs(fs)
    return fs


def _join(*parts) -> str:
    text = parts[0]
    for part in parts[1:]:
        text = text.rstrip("/") + "/" + str(part).lstrip("/")
    return text


def _request(argv) -> dict:
    """The start request from argv, or raises StartError with USAGE."""
    args = list(argv or [])
    want = {"--owner": None, "--name": None, "--folder": None, "--registry": None,
            "--record": None, "--aim": None, "--title": None, "--licence": "MIT",
            "--language": "python", "--check-command": None, "--daily-cap": "50",
            "--schedule": "30 */6 * * *", "--day": date.today().isoformat()}
    flags = {"--private": False}
    i = 0
    try:
        while i < len(args):
            word = args[i]
            if word == "--private":
                flags["--private"] = True
                i += 1
            elif word == "--plan":
                flags["--plan"] = args[i + 1]
                i += 2
            elif word in want:
                want[word] = args[i + 1]
                i += 2
            else:
                raise StartError(USAGE)
    except IndexError:
        raise StartError(USAGE) from None
    for key in ("--folder", "--registry", "--record", "--aim"):
        if not want[key]:
            raise StartError(USAGE)
    for key in ("--owner", "--name"):
        if want[key] is None:  # an empty owner or name reaches _checked, which refuses it with BAD_NAME
            raise StartError(USAGE)
    return {"owner": want["--owner"], "name": want["--name"], "folder": want["--folder"],
            "registry": want["--registry"], "record": want["--record"], "aim": want["--aim"],
            "title": want["--title"] or want["--name"], "licence": want["--licence"],
            "language": want["--language"], "check": want["--check-command"],
            "cap": want["--daily-cap"], "schedule": want["--schedule"], "day": want["--day"],
            "private": flags["--private"], "plan": flags.get("--plan")}


def _record_of(raw) -> dict:
    """The talk record: a dict whose outcome is agreed and which names
    the agreement id. Anything else reads as no agree."""
    try:
        record = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(record, dict):
        return {}
    return record


def _checked(request) -> tuple:
    """(owner, name, licence, agreement id, day, cap, schedule, check command).
    Raises StartError with the fixed line of the first problem."""
    record = _record_of(request["record"])
    if record.get("outcome") != "agreed":
        raise StartError(NO_AGREE)
    aid = record.get("agreement_id")
    if not isinstance(aid, str) or not _AGREE_ID.match(aid):
        raise StartError(NO_AGREE)
    if request["private"] or request.get("plan"):
        raise StartError(PRIVATE)
    owner, name = request["owner"], request["name"]
    if not _NAME.fullmatch(owner) or not _NAME.fullmatch(name):
        raise StartError(BAD_NAME)
    licence = request["licence"]
    if licence not in OPEN_LICENCES:
        raise StartError(BAD_LICENCE)
    day = request["day"]
    if not _real_day(day):
        raise StartError(USAGE)
    try:
        cap = int(str(request["cap"]), 10)
    except ValueError:
        raise StartError(USAGE) from None
    if isinstance(request["cap"], bool) or not 1 <= cap <= 100000:
        raise StartError(USAGE)
    schedule = " ".join(str(request["schedule"]).split())
    if not schedule or len(schedule) > 100 or len(schedule.split()) != 5:
        raise StartError(USAGE)
    language = request["language"]
    if language not in ("python", "other"):
        raise StartError(USAGE)
    check = request["check"] or ("python3 -m unittest" if language == "python" else "")
    if not _one_line(check):
        raise StartError(USAGE)
    return owner, name, licence, aid, day, cap, schedule, _scrub(_one_line(check))


def _state_of(fs, state_path):
    try:
        if not fs.exists(state_path):
            return None
        raw = fs.read(state_path)
    except Exception:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        return None
    return data


def _save(fs, state_path, state) -> None:
    fs.write(state_path, json.dumps(state, indent=2, ensure_ascii=False) + "\n")


def main(argv, out, gh, fs):
    """Start a project: the six parts in order, resumable by state.

    Returns 0 when the project is started or was already started for
    this agreement, 1 when the start is refused or stops halfway, and
    64 for a usage error. Every line goes through ``out``.
    """
    store = _as_fs(fs)
    try:
        request = _request(argv)
    except StartError as error:
        out(str(error))
        return 64
    try:
        owner, name, licence, aid, day, cap, schedule, check = _checked(request)
    except StartError as error:
        out(str(error))
        return 0 if str(error) == NO_AGREE else 1
    entry = None
    try:
        entry = registry_entry(owner, name, licence, cap, schedule)
    except StartError as error:
        out(str(error))
        return 1
    folder = _join(request["folder"], name)
    state_path = _join(folder, STATE_PREFIX + name + ".json")
    aim = _scrub(" ".join(str(request["aim"]).split())[:MAX_AIM])
    if not aim:
        out(USAGE)
        return 64
    title = _one_line(request["title"], 120)
    goal = main_goal_text(title, aim)
    flow = workflow_text(check)
    fingerprint = {"owner": owner, "name": name, "licence": licence, "title": title,
                   "aim": hashlib.sha256(aim.encode("utf-8")).hexdigest(),
                   "check": check, "cap": cap, "schedule": schedule}
    created = "created %s/%s public %s" % (owner, name, licence)
    cloned = "cloned %s/%s" % (owner, name)
    rooted = "root %s main-goal rules queue autonomy units" % name
    flowed = "workflow %s check" % name
    listed = "registry %s off" % name
    try:
        state = _state_of(store, state_path)
    except Exception:
        out(STOPPED.format(part="state"))
        return 1
    if state is None:
        state = {"agreement": aid, "day": day, "ask": fingerprint, "records": []}
    if state.get("agreement") != aid or state.get("ask") != fingerprint:
        out(MISMATCH)
        return 1
    if "done" in state.get("records", []):
        out(ALREADY)
        return 0
    if created not in state["records"]:
        code, _text = gh(["repo", "create", "%s/%s" % (owner, name), "--public", "--license", licence])
        if code != 0:
            if "already exists" in str(_text).lower():
                out(FOREIGN)
                return 1
            out(STOPPED.format(part="repo create") + " (gh said %d)." % code)
            return 1
        readme = "# %s\n\n%s\n" % (_one_line(title, 120), aim)
        content = base64.b64encode(readme.encode("utf-8")).decode("ascii")
        code, _text = gh(["api", "repos/%s/%s/contents/README.md" % (owner, name), "--method", "PUT",
                          "--field", "message=Start %s" % name, "--field", "content=%s" % content])
        if code != 0:
            out(STOPPED.format(part="first commit") + " (gh said %d)." % code)
            return 1
        state["records"].append(created)
        try:
            _save(store, state_path, state)
        except Exception:
            out(STOPPED.format(part="state"))
            return 1
    if cloned not in state["records"]:
        code, _text = gh(["repo", "clone", "%s/%s" % (owner, name), folder])
        if code != 0:
            out(STOPPED.format(part="clone") + " (gh said %d)." % code)
            return 1
        state["records"].append(cloned)
        try:
            _save(store, state_path, state)
        except Exception:
            out(STOPPED.format(part="state"))
            return 1
    if rooted not in state["records"]:
        try:
            store.write(_join(folder, MAIN_GOAL), goal)
            store.write(_join(folder, RULES), RULES_TEXT)
            store.write(_join(folder, QUEUE), taskqueue.TEMPLATE)
            store.write(_join(folder, AUTONOMY), AUTONOMY_TEXT)
            store.write(_join(folder, UNITS), UNITS_TEXT)
        except Exception:
            out(STOPPED.format(part="goal root"))
            return 1
        state["records"].append(rooted)
        try:
            _save(store, state_path, state)
        except Exception:
            out(STOPPED.format(part="state"))
            return 1
    if flowed not in state["records"]:
        content = base64.b64encode(flow.encode("utf-8")).decode("ascii")
        code, _text = gh(["api", "repos/%s/%s/contents/%s" % (owner, name, WORKFLOW), "--method", "PUT",
                          "--field", "message=Start %s" % name, "--field", "content=%s" % content])
        if code != 0:
            out(STOPPED.format(part="workflow") + " (gh said %d)." % code)
            return 1
        try:
            store.write(_join(folder, WORKFLOW), flow)
        except Exception:
            out(STOPPED.format(part="workflow"))
            return 1
        state["records"].append(flowed)
        try:
            _save(store, state_path, state)
        except Exception:
            out(STOPPED.format(part="state"))
            return 1
    if listed not in state["records"]:
        try:
            old = store.read(request["registry"])
        except Exception:
            out(STOPPED.format(part="project list"))
            return 1
        try:
            new = registry_with_project(old, entry)
        except StartError as error:
            out(str(error))
            return 1
        try:
            store.write(request["registry"], new)
        except Exception:
            out(STOPPED.format(part="project list"))
            return 1
        state["records"].append(listed)
        try:
            _save(store, state_path, state)
        except Exception:
            out(STOPPED.format(part="state"))
            return 1
    state["records"].append("done")
    try:
        _save(store, state_path, state)
    except Exception:
        out(STOPPED.format(part="state"))
        return 1
    out("started %s/%s." % (owner, name))
    return 0
