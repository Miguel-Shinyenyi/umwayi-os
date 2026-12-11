"""What one container does for one project (G-0256 T-03): the steps around the driver, as root. No `modal` here, so it
is tested as it is; `modal_projects.py` only gives it the Volume's folder and the Volume's commit and reload.

In order: take the project's lease (a second container for the same project does nothing); unpack the newest good
snapshot when the container is fresh; make the project's Linux user and give it its home (mode 0700: no other project
reads it); copy the owner's stop flag from the Volume into the home; run the driver as that user with a short list of
environment variables; keep the stop flag in step while it runs; write the next snapshot, commit, give the lease back.

The environment of the driver is built from nothing: a path, the home, and the variables of PASSED_ON that are set.
Their names are fixed here and their values are never printed.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

from deploy import driver, snapshot

TOOL = driver.TOOL
LABEL = "cooperative"
PASSED_ON = ("GH_TOKEN", "NTFY_TOPIC", "NTFY_SERVER", "UMWAYI_BLOCKLIST", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN",
             "MUSE_API_KEY", "OPENCODE_API_KEY")
HELPER_VARS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "MUSE_API_KEY", "OPENCODE_API_KEY")  # a sign-in, by name
HELPER_COMMANDS = ("claude", "muse", "opencode", "kiro-cli")
HELPER_MISSING, NO_SIGN_IN = "helper_missing", "no_sign_in_variable"
MARGIN_S = 600  # after the slice: the driver's own end, then the snapshot
FLAG_EVERY_S = 60
GIT_IDENTITY = (("user.name", "umwayi-os"), ("user.email", "umwayi-os@users.noreply.github.com"), ("init.defaultBranch", "main"))


def _run(argv, **kw):
    return subprocess.run(argv, check=False, **kw).returncode


def user_exists(name: str) -> bool:
    import pwd
    try:
        pwd.getpwnam(name)
        return True
    except KeyError:
        return False


def ensure_user(project, run=_run, exists=user_exists) -> bool:
    """The project's user, its home owned by it and closed to others."""
    if not exists(project.user):
        if run(["useradd", "--create-home", "--home-dir", project.home, "--shell", "/bin/sh", project.user]) != 0:
            return False
    try:
        os.makedirs(project.home, exist_ok=True)
        os.chmod(project.home, 0o700)
    except OSError:
        return False
    return run(["chown", "-R", f"{project.user}:{project.user}", project.home]) == 0


def child_environ(project, environ) -> dict:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": project.home, "LANG": "C.UTF-8", "PYTHONPATH": TOOL,
           "USER": project.user, "LOGNAME": project.user}
    env.update({name: environ[name] for name in PASSED_ON if environ.get(name)})
    return env


def helper_problem(environ, which=None) -> str | None:
    """The start check of T-04: None, or the fixed word of why no AI helper can work here. It looks for a helper's
    command on the path and for one sign-in variable that is set. It reads no value: only whether a name is set. It does
    not prove the sign-in works; umwayi's own gate does that when the helper starts."""
    import shutil
    which = which or shutil.which
    if not any(which(name) for name in HELPER_COMMANDS):
        return HELPER_MISSING
    if not any(environ.get(name) for name in HELPER_VARS):
        return NO_SIGN_IN
    return None


HELPER_TEXT = {
    HELPER_MISSING: "no AI helper is installed in this container (none of: " + ", ".join(HELPER_COMMANDS) + ")",
    NO_SIGN_IN: "no sign-in variable of an AI helper is set (the Secret umwayi-helper sets one of: " + ", ".join(HELPER_VARS) + ")",
}


def as_user(project, argv) -> list:
    return ["runuser", "-u", project.user, "--", *argv]


def mirror_flag(project, store) -> None:
    """The owner's stop flag on the Volume, copied into the project's home where the driver looks."""
    flag = os.path.join(project.home, driver.STOP_FLAG)
    try:
        if snapshot.stop_asked(store):
            open(flag, "a").close()
        elif os.path.exists(flag):
            os.unlink(flag)
    except OSError:
        pass


def run_slice(project, slice_s: int, store, *, run=_run, exists=user_exists, environ=None, commit=lambda: None,
              reload=None, now=time.time, out=print, which=None) -> dict:
    environ = os.environ if environ is None else environ
    result = {"project": project.id, "label": LABEL, "exit": None, "restored": None, "saved": None, "why": None}
    if not project.enabled:
        return dict(result, exit=3, why="not_enabled")
    problem = helper_problem(environ, which)
    if problem:  # said plainly, before anything is restored or started
        out(f"Ask me first: project {project.id} cannot start: {HELPER_TEXT[problem]}. Nothing was started.")
        return dict(result, exit=3, why=problem)
    if not snapshot.take_lease(store, int(now()), slice_s + 2 * MARGIN_S):
        out(f"project {project.id}: another container holds the lease. Nothing was done.")
        return dict(result, exit=0, why="lease_held")
    commit()
    done = threading.Event()
    try:
        if not os.path.isdir(os.path.join(project.home, "root")):
            result["restored"] = snapshot.restore(store, project.home)
        if not ensure_user(project, run, exists):
            return dict(result, exit=2, why="user_not_made")
        mirror_flag(project, store)
        env = child_environ(project, environ)
        for key, value in GIT_IDENTITY:
            run(as_user(project, ["git", "config", "--global", key, value]), env=env)

        def keep_flag():
            while not done.wait(FLAG_EVERY_S):
                try:
                    if reload is not None:
                        reload()
                    mirror_flag(project, store)
                except Exception:  # noqa: BLE001  a Volume that cannot be read again leaves the flag as it was
                    pass

        threading.Thread(target=keep_flag, daemon=True).start()
        argv = as_user(project, ["python3", "-B", "-m", "deploy.driver", "run", project.id, "--slice-seconds", str(slice_s)])
        try:
            result["exit"] = run(argv, cwd=TOOL, env=env, timeout=slice_s + MARGIN_S)
        except subprocess.TimeoutExpired:
            result["exit"], result["why"] = 2, "driver_timeout"
        done.set()
        result["saved"] = snapshot.save(project.home, store)
        if result["saved"] is None:
            result["why"] = result["why"] or "snapshot_not_saved"
            result["exit"] = result["exit"] or 2
        return result
    finally:
        done.set()
        snapshot.release(store)
        commit()
        out(f"project {result['project']} ({LABEL}): exit {result['exit']}, snapshot restored {result['restored']}, "
            f"saved {result['saved']}")


def probe(volume_dir: str, run=_run) -> dict:
    """T-01: what this container allows. Facts only; no project runs and nothing is kept."""
    import fcntl
    out = {"kernel": os.uname().release, "uid": os.getuid()}
    out["useradd"] = run(["useradd", "--create-home", "umwayi-probe"]) == 0
    out["runuser"] = run(["runuser", "-u", "umwayi-probe", "--", "true"]) == 0
    for name, folder in (("flock_disk", "/tmp"), ("flock_volume", volume_dir)):
        path = os.path.join(folder, ".probe.lock")
        try:
            with open(path, "w") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.unlink(path)
            out[name] = True
        except OSError:
            out[name] = False
    path = os.path.join(volume_dir, ".probe.owner")
    try:
        open(path, "w").close()
        os.chown(path, 12345, 12345)
        os.chmod(path, 0o600)
        st = os.stat(path)
        out["volume_keeps_owner"] = (st.st_uid, st.st_mode & 0o777) == (12345, 0o600)
        os.unlink(path)
    except OSError:
        out["volume_keeps_owner"] = False
    return out
