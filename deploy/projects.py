"""The projects that run by themselves (G-0256 T-02): `deploy/projects.json`, its loader and its checks.

One project is one Linux user with its own home, its own clone and its own umwayi root, as a multi-user system keeps
people apart: no project reads another's home, and each runs under its own locks. The admin (the `self` project, the
build of umwayi-os by itself) may read every home. Spend is not kept apart by the user: each project has a daily cap in
UU that its own budget governor counts.

    python3 -m deploy.projects check [FILE]      0 the file is well formed, 2 a problem (one line each), 64 usage
    python3 -m deploy.projects list [FILE]       one line per project: id, kind, user, enabled

Standard library only. Nothing here reads a secret, starts a process or uses the network; `public_problems` is given the
function that fetches.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

FILE = Path(__file__).resolve().parent / "projects.json"
VERSION = 1
MAX_PROJECTS = 32
MAX_BYTES = 64 * 1024
KINDS = ("self", "hackathon")
USER_PREFIX = "umwayi-"
HOME_BASE = "/home"
KEYS = {"id", "kind", "repo", "branch_prefix", "volume", "queue_file", "daily_cap_uu", "schedule", "enabled", "licence",
        "deadline", "loops", "panel", "panel_merges", "panel_approves", "panel_after", "builders", "testers", "guides", "lanes",
        "owner"}
REQUIRED = KEYS - {"licence", "deadline", "loops", "panel", "panel_merges", "panel_approves", "panel_after", "builders", "testers", "guides",
                   "lanes", "owner"}
_AGENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
MAX_LOOPS = 4
MAX_CAP_UU = 100_000
# SPDX ids of licences the Open Source Initiative approves, the ones a hackathon project may use here.
OPEN_LICENCES = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0", "GPL-2.0", "GPL-3.0", "LGPL-3.0",
                 "AGPL-3.0", "Unlicense", "0BSD")

_ID = re.compile(r"[a-z][a-z0-9-]{1,23}")
_REPO = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})")
_PREFIX = re.compile(r"[a-z][a-z0-9-]{0,20}/")
_VOLUME = re.compile(r"[a-z][a-z0-9-]{2,62}")
_QUEUE = re.compile(r"(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._/-]{0,100}\.md")
_CRON_FIELD = r"(?:\*|[0-9]{1,2}(?:-[0-9]{1,2})?)(?:/[0-9]{1,2})?(?:,(?:\*|[0-9]{1,2}(?:-[0-9]{1,2})?)(?:/[0-9]{1,2})?){0,11}"
_DATE = re.compile(r"20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")
_CRON = re.compile(rf"{_CRON_FIELD}(?: {_CRON_FIELD}){{4}}")


class ProjectsError(Exception):
    """The file is not well formed. The message is one line that names the project and the field, never a value."""


@dataclass(frozen=True)
class Project:
    id: str
    kind: str
    repo: str
    branch_prefix: str
    volume: str
    queue_file: str
    daily_cap_uu: int
    schedule: str
    enabled: bool
    licence: str | None = None
    deadline: str | None = None  # YYYY-MM-DD (UTC): the last day the project may start work, for example a hackathon's end
    loops: int = 1  # how many goal loops the driver runs side by side: each builds a task of another goal
    panel: tuple = ()  # three agent names, or none: with them, each new pull request is judged in shadow mode
    panel_merges: bool = False  # the driver also asks the merge step; it still needs the rows and the owner's Yes rule
    panel_approves: bool = False  # the panel may approve a plan and answer a retry; same rows, and its own Yes rules
    panel_after: int = 20  # how many matching shadow rows of a class the panel needs before it acts: 0 to 20, the owner's number
    builders: tuple = ()  # agent names that take turns as builder when the panel approves a plan; none: the last builder stays
    testers: tuple = ()  # the same for the tester (the owner, 2026-12-12: all three helpers hold every role)
    guides: tuple = ()  # agent names that take turns as guide when the loop plans the next goal; none: the last guide stays
    # The owner, 2026-12-13: planning, building and review go side by side. One more loop only plans, the `loops` loops
    # only build, and the panel acts during the slice, not after it. False: one loop does both in turn, as before.
    lanes: bool = False
    # G-0304 PR 4: the id of the user who owns the project (the id of umwayi/accounts.py: 16 hex characters). It names the
    # folder of the private sign in Volume a slice may copy from (`deploy/logins.py`). None: no sign in file is copied.
    owner: str | None = None

    def past_deadline(self, day: str) -> bool:
        """True when `day` (YYYY-MM-DD) is after the deadline. No deadline is never past."""
        return self.deadline is not None and day > self.deadline

    @property
    def user(self) -> str:
        """The Linux user of the project."""
        return USER_PREFIX + self.id

    @property
    def home(self) -> str:
        return f"{HOME_BASE}/{self.user}"

    @property
    def root(self) -> str:
        """The project's clone and umwayi root: inside its home, so no repo sits inside another repo."""
        return f"{self.home}/root"

    @property
    def owner_and_name(self) -> tuple:
        m = _REPO.fullmatch(self.repo)
        return m.group(1), m.group(2)


def _whole(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _one(n: int, raw) -> Project:
    where = f"project {n}"
    if not isinstance(raw, dict):
        raise ProjectsError(f"{where} is not an object")
    if isinstance(raw.get("id"), str) and _ID.fullmatch(raw["id"]):
        where = f"project {raw['id']}"
    unknown, missing = sorted(set(raw) - KEYS), sorted(REQUIRED - set(raw))
    if unknown:
        raise ProjectsError(f"{where} has a key that is not known")
    if missing:
        raise ProjectsError(f"{where} has no {missing[0]}")
    checks = (("id", isinstance(raw["id"], str) and _ID.fullmatch(raw["id"])),
              ("kind", raw["kind"] in KINDS),
              ("repo", isinstance(raw["repo"], str) and _REPO.fullmatch(raw["repo"])),
              ("branch_prefix", isinstance(raw["branch_prefix"], str) and _PREFIX.fullmatch(raw["branch_prefix"])),
              ("volume", isinstance(raw["volume"], str) and _VOLUME.fullmatch(raw["volume"])),
              ("queue_file", isinstance(raw["queue_file"], str) and _QUEUE.fullmatch(raw["queue_file"])),
              ("daily_cap_uu", _whole(raw["daily_cap_uu"]) and 1 <= raw["daily_cap_uu"] <= MAX_CAP_UU),
              ("schedule", isinstance(raw["schedule"], str) and _CRON.fullmatch(raw["schedule"])),
              ("enabled", isinstance(raw["enabled"], bool)))
    for field, ok in checks:
        if not ok:
            raise ProjectsError(f"{where} has a {field} that is not allowed")
    licence = raw.get("licence")
    if raw["kind"] == "hackathon" and licence not in OPEN_LICENCES:
        raise ProjectsError(f"{where} is a hackathon project and needs an open source licence (an SPDX id of the list)")
    if licence is not None and licence not in OPEN_LICENCES:
        raise ProjectsError(f"{where} has a licence that is not allowed")
    deadline = raw.get("deadline")
    if "deadline" in raw and not (isinstance(deadline, str) and _DATE.fullmatch(deadline)):
        raise ProjectsError(f"{where} has a deadline that is not allowed")
    loops = raw.get("loops", 1)
    if not (_whole(loops) and 1 <= loops <= MAX_LOOPS):
        raise ProjectsError(f"{where} has a loops that is not allowed")
    names = raw.get("panel", [])
    if not (isinstance(names, list) and (len(names) == 0 or 2 <= len(names) <= 10) and len(set(map(str, names))) == len(names)
            and all(isinstance(n, str) and _AGENT.fullmatch(n) for n in names)):
        raise ProjectsError(f"{where} has a panel that is not two to ten different agent names")
    return Project(raw["id"], raw["kind"], raw["repo"], raw["branch_prefix"], raw["volume"], raw["queue_file"],
                   raw["daily_cap_uu"], raw["schedule"], raw["enabled"], licence, deadline, loops, tuple(names),
                   _panel_merges(raw, names, where), _panel_flag(raw, "panel_approves", names, where),
                   _panel_after(raw, names, where), _builders(raw, names, where),
                   _builders(raw, names, where, "testers"), _builders(raw, names, where, "guides"), _lanes(raw, where),
                   _owner(raw, where))


MAX_BUILDERS = 26  # G-0424 (owner, 2026-12-21): the CLI agents join the lists (was six, then 12). G-0559 (owner, 2026-12-24): 26, the 10 CLI builders and the 16 Bedrock harness builders
_OWNER = re.compile(r"[0-9a-f]{16}")  # the user id format of umwayi/accounts.py (_ID_RE)


def _owner(raw, where):
    """`owner`: the id of the user who owns the project, or not given. Anything else is refused."""
    if "owner" not in raw or raw["owner"] is None:  # a file written from the dataclass has `"owner": null`
        return None
    value = raw["owner"]
    if not (isinstance(value, str) and _OWNER.fullmatch(value)):
        raise ProjectsError(f"{where} has an owner that is not allowed (a user id of 16 hex characters)")
    return value



def _builders(raw, names, where, key="builders") -> tuple:
    """`builders`: one to 26 different agent names that take turns as builder when the panel approves a plan. Only a
    project with a panel may name them. Not given: the builder of the last approved goal stays, as before.
    `testers` and `guides` (the owner, 2026-12-12) are the same lists for the tester of an approval and for the guide
    of the next goal the loop plans."""
    if key not in raw or raw[key] == []:
        return ()
    value = raw[key]
    if not (isinstance(value, list) and 1 <= len(value) <= MAX_BUILDERS and len(set(map(str, value))) == len(value)
            and all(isinstance(n, str) and _AGENT.fullmatch(n) for n in value)) or not names:
        raise ProjectsError(f"{where} has a {key} that is not one to 26 different agent names of a project with a panel")
    return tuple(value)


def _panel_after(raw, names, where) -> int:
    """`panel_after`: the owner's number of matching shadow rows a class needs before the panel acts on it, 0 to 20.
    20 when not given. 0 means the panel acts from its first vote. Only a project with a panel may name it."""
    if "panel_after" not in raw:
        return 20
    value = raw["panel_after"]
    if not (_whole(value) and 0 <= value <= 20) or (value != 20 and not names):
        raise ProjectsError(f"{where} has a panel_after that is not allowed")
    return value


def _panel_flag(raw, key, names, where) -> bool:
    flag = raw.get(key, False)
    if not isinstance(flag, bool) or (flag and len(names) < 2):
        raise ProjectsError(f"{where} has a {key} that is not allowed (it needs a panel)")
    return flag


def _lanes(raw, where) -> bool:
    flag = raw.get("lanes", False)
    if not isinstance(flag, bool):
        raise ProjectsError(f"{where} has a lanes that is not allowed (true or false)")
    return flag


def _panel_merges(raw, names, where) -> bool:
    flag = raw.get("panel_merges", False)
    if not isinstance(flag, bool) or (flag and len(names) < 2):
        raise ProjectsError(f"{where} has a panel_merges that is not allowed (it needs a panel)")
    return flag


def parse(text: str) -> tuple:
    """The projects of the file's text, in order. A ProjectsError names the first problem."""
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise ProjectsError("the projects file is too large or not text")
    try:
        data = json.loads(text)
    except ValueError:
        raise ProjectsError("the projects file is not JSON") from None
    if not isinstance(data, dict) or set(data) != {"version", "projects"} or data["version"] != VERSION:
        raise ProjectsError(f"the projects file needs exactly version {VERSION} and projects")
    raw = data["projects"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_PROJECTS:
        raise ProjectsError(f"projects is a list of 1 to {MAX_PROJECTS}")
    found = tuple(_one(n, r) for n, r in enumerate(raw, 1))
    for field in ("id", "volume", "repo"):
        values = [getattr(p, field).lower() for p in found]
        if len(set(values)) != len(values):
            raise ProjectsError(f"two projects have the same {field}")
    if sum(p.kind == "self" for p in found) != 1:
        raise ProjectsError("exactly one project is of kind self")
    return found


def load(path=FILE) -> tuple:
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
        return parse(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        raise ProjectsError("the projects file cannot be read") from None


def find(projects, project_id: str) -> Project:
    for p in projects:
        if p.id == project_id:
            return p
    raise ProjectsError("no project has that id")


def public_problems(project: Project, fetch) -> list:
    """Why the project's repo may not be worked on in the open, or []. `fetch(url)` returns (status, JSON object) of a GET
    with no token: a 200 without one is itself the proof that the repo is public. Any failure is a problem: closed."""
    owner, name = project.owner_and_name
    try:
        status, body = fetch(f"https://api.github.com/repos/{owner}/{name}")
    except Exception:  # noqa: BLE001  whatever the fetch raised, the repo was not shown to be public
        return [f"project {project.id}: the repo could not be asked about"]
    if status != 200 or not isinstance(body, dict):
        return [f"project {project.id}: the repo is not public, or does not exist"]
    problems = []
    if body.get("private") is not False or body.get("visibility", "public") != "public":
        problems.append(f"project {project.id}: the repo is not public")
    if body.get("archived") is True:
        problems.append(f"project {project.id}: the repo is archived")
    if project.kind == "hackathon":
        lic = body.get("license")
        spdx = lic.get("spdx_id") if isinstance(lic, dict) else None
        if spdx not in OPEN_LICENCES:
            problems.append(f"project {project.id}: the repo has no open source licence that is allowed here")
        elif spdx != project.licence:
            problems.append(f"project {project.id}: the repo's licence is not the one the projects file names")
    return problems


LINE_MANY_OWNERS = ("No: %d different owners are configured. set_flag and shell_project in deploy/modal_projects.py mount the "
                    "Volume of every project, so with more than one owner one owner's terminal could reach another owner's "
                    "Volume. Scope those two functions per owner first (G-0330 point 4).")


def single_owner(projects) -> tuple:
    """G-0330 point 4: `(True, "")` when the projects name at most one distinct owner id, else `(False, line)`. The line gives
    the number of owners, never an id. A project with no owner counts as none. The unsafe condition, exactly: more than one
    distinct `owner` id among the projects of `deploy/projects.json`, while `set_flag` and `shell_project` mount every
    project's Volume."""
    ids = {getattr(p, "owner", None) for p in projects}
    ids.discard(None)
    return (True, "") if len(ids) <= 1 else (False, LINE_MANY_OWNERS % len(ids))


def main(argv=None, out=print) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] not in ("check", "list") or len(argv) > 2:
        out("usage: python3 -m deploy.projects check|list [FILE]")
        return 64
    try:
        found = load(argv[1] if len(argv) == 2 else FILE)
    except ProjectsError as e:
        out(f"No: {e}.")
        return 2
    if argv[0] == "list":
        for p in found:
            out(f"{p.id}  {p.kind}  user {p.user}  {'enabled' if p.enabled else 'not enabled'}  cap {p.daily_cap_uu} UU a day")
    else:
        ok, line = single_owner(found)
        if not ok:
            out(line)
            return 2
        out(f"Yes: {len(found)} project(s), well formed.")
    return 0


def exit_code(result) -> int:
    """G-0668 (B43, e2e 31): the exit code the manual run ends with: the slice's own `exit` when it is a non-zero whole number, else 0.
    Before this, `modal run` said exit 0 for a slice that ended with exit 2. Pure."""
    code = result.get("exit") if isinstance(result, dict) else None
    return code if isinstance(code, int) and not isinstance(code, bool) and 0 < code < 256 else 0


def result_text(result, now=None) -> str:
    """G-0655: the end of a manual slice as lines with a time, not the raw dict of the project function. A result that is no dict
    is shown as it is, after the time. Words, ids and numbers only (the dict holds nothing else)."""
    import time as _time
    stamp = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(now))
    if not isinstance(result, dict):
        return f"{stamp} Slice ended: {result}"
    why = f", why {result['why']}" if result.get("why") else ""
    lines = [f"{stamp} Project {result.get('project')} ({result.get('label')}): slice ended, exit {result.get('exit')}{why}; "
             f"snapshot restored {result.get('restored')}, saved {result.get('saved')}"]
    if result.get("helpers"):
        lines.append(f"{stamp} Helpers: {result['helpers']}")
    rest = {k: v for k, v in result.items() if k not in ("project", "label", "exit", "restored", "saved", "why", "helpers") and v not in (None, "")}
    for key in sorted(rest):
        lines.append(f"{stamp} {key}: {rest[key]}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
