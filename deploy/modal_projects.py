"""umwayi-os projects on Modal (G-0256): each enabled project of `deploy/projects.json` runs by itself, in slices.

    modal run deploy/modal_projects.py::probe                       what this kind of container allows; no project runs
    modal run deploy/modal_projects.py::once --project self         one slice of one project, now
    modal run deploy/modal_projects.py::probe_routes                which model each signed in route CLI answers with, and whether Claude Code, Muse and OpenCode answer (the owner's logins, read only)
    modal run deploy/modal_projects.py::flag --project self         set the stop flag (--no-stop takes it away)
    modal run deploy/modal_projects.py::flag --project self --kind finish   set the finish flag: no new work, finish and merge what is in hand (--no-stop takes it away)
    modal shell deploy/modal_projects.py::shell_project             a terminal in a container; then, inside it:
        python3 -m deploy.container shell self                      a shell as the project's user in its restored root
    modal deploy deploy/modal_projects.py                           the owner's step: each enabled project then runs on its schedule

One slice is `deploy/container.py`, as root in a container: the project's lease, the newest good snapshot of its home
from the project's own Volume, the project's Linux user, the driver as that user, the next snapshot, a commit. The work
is on the container's disk, so file locks behave as on any Linux; the Volume only holds whole, checked snapshots.

Secrets: this file names four Modal Secrets and never reads what they hold. The owner creates them; each sets the
environment variables listed next to it:
    umwayi-github      GH_TOKEN               a fine grained token: the project's public repo, contents and pull requests
    umwayi-ntfy        NTFY_TOPIC             a long random topic name for notifications
    umwayi-blocklist   UMWAYI_BLOCKLIST       names that must never be pushed, one per line
    umwayi-cli-signin  CLAUDE_CODE_OAUTH_TOKEN  the subscription token `claude setup-token` prints (not an API key)
No API key is passed as an environment variable (the owner 2026-12-17): every AI helper is a signed-in CLI, and the AWS login of Bedrock sits in login files like the others (G-0548). The
Secret umwayi-helper is gone. Modal has no optional Secret, so a deploy needs umwayi-cli-signin to exist. A CLI that keeps
its sign-in in login files has no variable to put there (docs/modal-deploy.md lists each as an owner decision).
Volumes: besides each project's own Volume, one private Volume `umwayi-cli-logins` holds the sign ins of the helper CLIs, a
folder per user id (`deploy/logins.py`). It is never part of a snapshot and never mounted by `modal_web.py`.
Every run is labelled cooperative: nothing here is called enforced or confined. A project runs only when the owner sets
`enabled` in the projects file. The owner set it for the `self` project on 2026-12-18 and turned it off again on
2026-12-23 until the faults of the Modal runs are fixed, so a deploy now schedules nothing. A slice that finds no signed in
helper starts nothing and says so.

Only this file and `modal_app.py` import `modal`. `tests/test_modal_projects.py` reads this file as source.
"""
from __future__ import annotations

import pathlib
import subprocess

import modal

from deploy import imagecmds, projects as pj

APP_NAME = "umwayi-os-projects"
TOOL = "/opt/umwayi-os"
VOLUMES = "/vol"
# G-0304 PR 4: the sign ins of the helper CLIs live on one private Volume, mounted here and in `modal_projects.py` only
# (never in `modal_web.py`, never in a project's snapshot). A slice mounts it read only; refreshed tokens are kept by
# `save_logins`, the one function that mounts it writable. `login_shell` is the owner's container for the first sign in.
LOGINS_VOLUME = "umwayi-cli-logins"
LOGINS = "/logins"
SLICE_S = 18000  # 5 hours: shorter than the shortest schedule a project should have (6 hours), so two slices do not meet
TIMEOUT_S = SLICE_S + 1800
SECRET_NAMES = ("umwayi-github", "umwayi-ntfy", "umwayi-blocklist", "umwayi-cli-signin")
# T-04: the AI helper in the image, at one exact version. Empty means none is installed, and every slice then says
# `helper_missing` and starts nothing. The owner sets the version (three numbers, no range, never `latest`).
HELPER_PACKAGE = "@anthropic-ai/claude-code"
HELPER_VERSION = "2.1.346"  # G-0263: what `claude --version` said on the owner's Mac on 2026-12-12, where the gate was tested
# G-0304 PR 4: more helper CLIs, each at one exact version (checked 2026-12-17). `EXTRA_NPM` are exact npm versions,
# `EXTRA_PIP` an exact PyPI version, and Node, OpenCode, Droid and Antigravity are the checksum verified release files of
# `deploy/imagecmds.py`. Muse Code is the one named unpinned installer (the owner's decision of 2026-12-17, also in
# `imagecmds.py`). Every line that installs a program is one of those kinds (`tests/test_g0304_logins.py` reads them).
# G-0403 (owner's yes 2026-12-21): Cursor Agent (a checked download) and Grok (`@xai-official/grok`, an exact npm version, read
# 2026-12-21) are added, and Hermes Agent is the second named exception (a checked installer script at one git commit); the
# Cursor and Hermes lines are guarded so a failure leaves the program absent and cannot fail the build. Not used at all: Kiro CLI.
# G-0689d (e2e34: "gemini is not installed in this image"): Gemini CLI (`@google/gemini-cli`, exact npm version, the `latest` tag read on
# registry.npmjs.org 2026-12-26, node >=20) is added LAST, so the layers of the other helpers keep their order. No key is set; it signs in later.
EXTRA_HELPERS = (("@openai/codex", "0.178.0"), ("@github/copilot", "1.0.128"), ("@moonshot-ai/kimi-code", "2.10.1"),
                 ("@sourcegraph/amp", "0.0.1797508834-gd564a8"), ("@xai-official/grok", "1.0.116"),
                 ("@google/gemini-cli", "0.74.1"))
EXTRA_PIP = (("mistral-vibe", "3.2.4"),)
# G-0665 (owner yes 2026-12-25): the free web search of the research step and of every agent with a shell: `ddgs` (a metasearch library, no key),
# exact version read on PyPI 2026-12-25. `deploy/websearch.py` is the one wrapper that calls it.
SEARCH_PIP = (("ddgs", "9.16.1"),)
REPO = pathlib.Path(__file__).resolve().parent.parent
PROJECTS = pj.load()


def _local_commit() -> str:
    """n55 (N4): `SHORTSHA yes` or `SHORTSHA no` (dirty: any tracked file changed) of the checkout this file is in, read here on the machine that runs
    `modal run` or `modal deploy`, else "". The slice prints it as the `Code:` line (`deploy/container.py` `code_line`). umwayi/ never reads it."""
    try:
        sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True, timeout=20, check=False)
        dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, timeout=20, check=False)
        word = sha.stdout.strip()
        if sha.returncode != 0 or not word or dirty.returncode != 0:
            return ""
        return f"{word} {'yes' if dirty.stdout.strip() else 'no'}"
    except (OSError, subprocess.SubprocessError):
        return ""


# Read once, when this file is loaded on the owner's machine (`modal run` and `modal deploy` both load it there). It is the default of the `run_commit`
# argument of each project function, so a deployed schedule carries the commit of its deploy, and `once` passes it again. In the container the file
# is loaded without a checkout (no `.git` is uploaded), so this is "" there and the argument keeps the value that was pickled.
RUN_COMMIT = _local_commit() if modal.is_local() else ""

_base = modal.Image.debian_slim(python_version="3.12").apt_install("git", "gh", "util-linux", "passwd", "curl",
                                                                   "ca-certificates", "xz-utils", "libsecret-1-0",
                                                                   "unzip", "less", "groff-base")
for _command in imagecmds.NODE_COMMANDS:
    _base = _base.run_commands(_command)
# G-0696b (e2e35 S3-21: the image builds took about 380 s, Hermes alone 224 s): Modal keeps one cached layer for each command, and a changed
# layer rebuilds every layer after it (the same rule as a Dockerfile, https://docs.docker.com/build/cache/optimize/). So the layers that
# almost never change come first (the checked downloads, each pinned by a sha or a commit, Hermes among them), and the layers that change with
# a version bump (npm and pip helpers) or with a file (the Aider requirements) come after them. A bump of one helper or of the requirements
# file now rebuilds only the layers behind it, and the 224 s Hermes layer stays cached.
for _command in (imagecmds.OPENCODE_COMMANDS + imagecmds.DROID_COMMANDS + imagecmds.AGY_COMMANDS + imagecmds.MUSE_COMMANDS
                 + imagecmds.CURSOR_COMMANDS + imagecmds.HERMES_COMMANDS):
    _base = _base.run_commands(_command)
for _command in imagecmds.AWSCLI_COMMANDS:  # G-0548: the AWS CLI v2
    _base = _base.run_commands(_command)
if HELPER_VERSION:
    _base = _base.run_commands(f"npm install --global {HELPER_PACKAGE}@{HELPER_VERSION}")
for _package, _version in EXTRA_HELPERS:
    _base = _base.run_commands(f"npm install --global {_package}@{_version}")
for _package, _version in EXTRA_PIP:
    _base = _base.run_commands(f"pip install {_package}=={_version}")
for _package, _version in SEARCH_PIP:  # G-0665
    _base = _base.run_commands(f"pip install {_package}=={_version}")
# G-0380: the hashed install set of Aider is copied into the image (copy=True, so a later command may read it); its line is in imagecmds.AIDER_COMMANDS.
# G-0696b: last of all the layers, so a changed requirements file rebuilds only the Aider layer.
_base = _base.add_local_file(str(pathlib.Path(__file__).resolve().parent / "bedrock-aider-requirements.txt"), imagecmds.AIDER_REQUIREMENTS, copy=True)
for _command in imagecmds.AIDER_COMMANDS:  # G-0380: Aider 0.86.2 in its own venv
    _base = _base.run_commands(_command)
# G-0319: `project_*` is a serialized function. Its body names `_slice` of this module, which is pickled by reference
# (`deploy.modal_projects._slice`), so the container must be able to import `deploy` while it loads the function, before
# any `sys.path.insert` inside a function body can run. The first slice by hand failed on 2026-12-18 with "No module named
# 'deploy'". The folder with the repo is on the path from the start (`env` goes before `add_local_dir`, which must be last).
_base = _base.env({"PYTHONPATH": TOOL})
image = _base.add_local_dir(REPO, remote_path=TOOL,
                            ignore=[".git", "**/.git", "**/node_modules", "**/__pycache__", ".umwayi", "memory/private"])
app = modal.App(APP_NAME, image=image)
volumes = {p.id: modal.Volume.from_name(p.volume, create_if_missing=True) for p in PROJECTS}
secrets = [modal.Secret.from_name(name) for name in SECRET_NAMES]
logins_volume = modal.Volume.from_name(LOGINS_VOLUME, create_if_missing=True)
# G-0328: the platform probe needs the Claude Code token. Only this one Secret reaches the probe function, taken from the list
# above (no second `Secret.from_name`). The same Secret holds UMWAYI_ADMIN_OWNER; `deploy/container.py` passes the one
# token variable to Claude Code alone and nothing else of the environment to any CLI.
signin_secret = [secrets[SECRET_NAMES.index("umwayi-cli-signin")]]


# G-0322: the body of a `project_*` function is pickled BY VALUE with its closure, but a function of this module that it
# names (the old `_slice`, `_keep_logins`) is pickled BY REFERENCE as `modal_projects._slice`, and the container has no
# module of that name ("No module named modal_projects", 2026-12-18). So the body below names only values (strings,
# Volumes, the project) and the importable package `deploy`. `tests/test_g0322_pickle.py` lists what the pickle names.


def _make(project):
    """One Modal function per project: its own Volume and its own schedule. A project that is not enabled gets none."""
    schedule = modal.Cron(project.schedule) if project.enabled else None

    @app.function(name=f"project_{project.id.replace('-', '_')}", volumes={f"{VOLUMES}/{project.id}": volumes[project.id],
                           LOGINS: logins_volume.with_mount_options(read_only=True)},
                  secrets=secrets, timeout=TIMEOUT_S, cpu=2.0, memory=4096, schedule=schedule, serialized=True)
    def run(slice_s: int = SLICE_S, test_mode: bool = False, run_commit: str = RUN_COMMIT) -> dict:  # G-0534: the schedule gives no argument, so test_mode is False there
        import sys

        sys.path.insert(0, TOOL)
        from deploy import container

        # The Volume is found by name here, in the container, where it is mounted: a Volume object captured in the closure
        # would have to be hydrated when the function is pickled.
        volume = modal.Volume.from_name(project.volume)

        def keep_logins(payload: dict):
            """Hand refreshed sign in files to `save_logins`, the one function that has the Volume writable. Only the
            files that already exist on the Volume are kept, and the answer is two counts."""
            result = modal.Function.from_name(APP_NAME, "save_logins").remote(project.id, payload)
            return result["written"], result["refused"], result.get("reasons", [])  # G-0412: fixed words per CLI

        return container.run_slice(project, slice_s, f"{VOLUMES}/{project.id}", commit=volume.commit,
                                   reload=volume.reload, pin=HELPER_VERSION, logins=LOGINS, save_logins=keep_logins,
                                   test_mode=test_mode is True, run_commit=run_commit if isinstance(run_commit, str) else "")  # n55 (N4)

    return run


FUNCTIONS = {p.id: _make(p) for p in PROJECTS}


@app.function(timeout=600, cpu=1.0, memory=1024, volumes={f"{VOLUMES}/probe": volumes[PROJECTS[0].id]})
def probe_container() -> dict:
    import sys

    sys.path.insert(0, TOOL)
    from deploy import container

    return container.probe(f"{VOLUMES}/probe")


@app.function(timeout=300, volumes={f"{VOLUMES}/{p.id}": volumes[p.id] for p in PROJECTS})
def set_flag(project_id: str, stop: bool, kind: str = "stop") -> str:
    """The owner's stop flag, next to the project's snapshots. A slice copies it into the project's home before it starts
    the driver and once a minute while it runs. G-0723a: `kind` `finish` sets or clears the FINISH flag instead: no new work is
    taken in and the pipeline is finished and merged (a flag made inside the container is deleted again by the mirror, so it
    is made here, on the Volume). `stop` is whether the flag is set or taken away."""
    import os

    if kind not in ("stop", "finish"):
        return f"No: the kind of flag is stop or finish, not {kind[:20]!r}."
    project = pj.find(PROJECTS, project_id)
    path = f"{VOLUMES}/{project.id}/{kind.upper()}"
    if stop:
        open(path, "a").close()
    elif os.path.exists(path):
        os.unlink(path)
    volumes[project.id].commit()
    return f"project {project.id}: {kind} flag {'set' if stop else 'gone'}"


@app.function(timeout=4 * 3600, cpu=1.0, memory=2048, secrets=secrets,
              volumes={f"{VOLUMES}/{p.id}": volumes[p.id] for p in PROJECTS})
def shell_project() -> str:
    """Q-m5: the container for a person's terminal session. Open it with `modal shell deploy/modal_projects.py::shell_project`
    and run `python3 -m deploy.container shell PROJECT` inside: that restores the project's snapshot, opens a shell as the
    project's user, and writes the next snapshot when the shell ends. Called as a function it does nothing."""
    return "open this with: modal shell deploy/modal_projects.py::shell_project"


@app.function(timeout=300, volumes={LOGINS: logins_volume})
def save_logins(project_id: str, payload: dict) -> dict:
    """Keep refreshed sign in files in the folder of the owner of project `project_id` on the private Volume. The owner is
    never an argument: it is looked up here from projects.json (G-0310 point 2), so a slice cannot name another user's
    folder. A slice could still name another project's id (docs-parts/known-limits/G-0309-10-fixes.md). Each file is
    checked again: a safe path under a login path, already in that folder as a regular file, at most 8 MiB, no
    symlink. The answer is two counts, never a name."""
    import sys

    sys.path.insert(0, TOOL)
    from deploy import logins

    base = logins.bound_base(LOGINS, PROJECTS, project_id)
    written, refused, reasons = logins.write_back_reasons(base, payload) if base is not None else (0, len(payload or ()), [])
    logins_volume.commit()
    return {"written": written, "refused": refused, "reasons": reasons}  # G-0412: reasons are `cli (word)` entries, no names


@app.function(timeout=4 * 3600, cpu=1.0, memory=1024, volumes={LOGINS: logins_volume})
def login_shell() -> str:
    """The owner's container for the first sign in of each CLI. Open it with `modal shell
    deploy/modal_projects.py::login_shell`, run `export HOME=/logins`, then each CLI's own login (docs/modal-deploy.md).
    It has no Secret and no project Volume. Called as a function it does nothing."""
    return "open this with: modal shell deploy/modal_projects.py::login_shell"


@app.function(timeout=3600, cpu=1.0, memory=2048, volumes={LOGINS: logins_volume.with_mount_options(read_only=True)},
              secrets=signin_secret)
def probe_routes_container(owner) -> dict:
    """Q-0816: the route sweep for each signed in route CLI of one user, inside this image. The login Volume is mounted read
    only, there is no Secret and no project Volume, the copies of the logins are deleted before it returns, and the answer
    is names and ok or failed only (`deploy/container.py`, `probe_routes`). G-0328: it also probes Claude Code, Muse and OpenCode,
    and for that it has the one Secret `umwayi-cli-signin`, whose token variable goes to Claude Code alone."""
    import sys

    sys.path.insert(0, TOOL)
    from deploy import container

    return container.probe_routes(owner, LOGINS, "/tmp")


@app.local_entrypoint()
def probe_routes(project: str = "self"):
    print(probe_routes_container.remote(pj.find(PROJECTS, project).owner))


@app.function(timeout=900, cpu=1.0, memory=1024)
def route_help_container() -> None:
    """G-0327: print, from inside this image, the lines of each route CLI's `--help` that show the options a route passes, so a
    flag that drifted shows at once. No login Volume, no Secret and no project Volume: the help of a CLI needs none
    (`deploy/container.py`, `route_help`). Names and flag lines only."""
    import sys

    sys.path.insert(0, TOOL)
    from deploy import container

    container.route_help()


@app.local_entrypoint()
def route_help():
    route_help_container.remote()


@app.local_entrypoint()
def probe():
    print(probe_container.remote())


@app.local_entrypoint()
def once(project: str, slice_seconds: int = 1800, test_mode: bool = False):
    """One manual slice. G-0534: `--test-mode` lifts the daily rate counters for this slice only (deploy/testmode.py); the argument
    goes to the project function like slice_seconds, and the container turns test mode on in the driver's environment."""
    result = FUNCTIONS[pj.find(PROJECTS, project).id].remote(slice_seconds, test_mode, RUN_COMMIT)  # n55 (N4): the commit of this checkout
    print(pj.result_text(result))  # G-0655: lines with a time, not the raw dict
    code = pj.exit_code(result)  # G-0668 (B43): a slice that failed ends the command with its own exit code, not 0
    if code:
        raise SystemExit(code)


@app.local_entrypoint()
def flag(project: str, stop: bool = True, kind: str = "stop"):
    print(set_flag.remote(pj.find(PROJECTS, project).id, stop, kind))
