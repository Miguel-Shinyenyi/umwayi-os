"""G-0596 (owner, 2026-12-24): one command that checks every helper CLI's sign in, signs in the ones that are not, and keeps the sign
ins where a slice reads them.

    modal shell deploy/modal_projects.py::login_shell        (the container with the private login Volume, no Secret)
    python3 -m deploy.signin_assist                          (check, then offer a sign in for each CLI that needs one)
    python3 -m deploy.signin_assist --check                  (check only: nothing is started that signs in)
    python3 -m deploy.signin_assist --only vibe,grok         (a list of CLIs)

What it does, in order:
  1. Finds the login folder: `--home DIR`, else `HOME` when it is `/logins/<16 hex>`, else the folder of the owner of the project `self`
     in `deploy/projects.json` (made when missing), and sets `HOME` to it for every program it starts, so each CLI writes where the
     slice installs from (docs/modal-deploy.md, "The first sign-in, by hand").
  2. Checks each CLI. A CLI with a read only status command (`umwayi/signincheck.py`, plus `codex login status` and `muse usage`) is
     judged by that command: only the word it earns is printed, never its text. A CLI with no status command is judged by its login file
     (names only). Vibe needs a key file: `~/.vibe/.env` with a `MISTRAL_API_KEY=` line (a container has no keyring and no browser; found on
     Modal 2026-12-24). Only the fact that the line exists is read; the value is never read into any output.
  3. For each CLI that is not signed in, in a terminal, asks y, n or q, then starts that CLI's own login with your keyboard and screen
     (no output is captured: this program never sees what you type, a code, a key or a token), then checks again.
  4. Closes the login folder to the group and others (mode 0700 and 0600), runs `sync`, and says what is left.

The next slice reads the sign ins (`deploy/logins.py`), its sign in check marks a CLI that is signed in as ready again
(`signin_marks`), and umwayi goes on. Nothing needs to be started by hand. Standard library only; no network call is made here by this
module (a CLI's own login talks to its vendor, as the owner asks)."""
from __future__ import annotations

import os
import re
import stat
import subprocess
import sys

from deploy import snapshot
from umwayi import signincheck

LOGINS = "/logins"
USER_ID = re.compile(r"[0-9a-f]{16}")
TIMEOUT_S = 60
SIGNED, NOT_SIGNED, UNKNOWN = signincheck.SIGNED, signincheck.NOT_SIGNED, signincheck.UNKNOWN
PROGRAM = {"cursor": "agent", "bedrock": "aws"}  # the program of a CLI when its name is not the program's

# CLI -> argv words after the program for the interactive login (each from the CLI's own help or the docs of docs/modal-deploy.md).
LOGIN = {
    "codex": ("login", "--device-auth"),
    "muse": ("login",),
    "opencode": ("auth", "login"),
    "copilot": ("login", "--device-code"),
    "kimi": ("login",),
    "amp": ("login",),
    "agy": ("login", "--no-browser"),  # `agy login --help` (2026-12-24): prints the URL, you paste the code back
    "cursor": ("login",),
    "grok": ("login", "--device-auth"),
    "vibe": ("--setup",),  # a container has no browser: press `m` and give the key by hand; it is saved as ~/.vibe/.env
    "droid": (),  # its help shows no login word: it asks when it starts
    "bedrock": ("configure",),
}
# CLI -> argv words of a read only status command whose exit code is 0 when signed in (docs/modal-deploy.md step 4).
EXIT_STATUS = {"codex": ("login", "status"), "muse": ("usage",), "agy": ("login", "--status")}  # codex and agy read on the Mac 2026-12-24 (exit 0 signed in)
NO_LOGIN = {"claude": "no login file here: run `claude setup-token` on your own machine and put the token in the Secret "
                      "`umwayi-cli-signin` as CLAUDE_CODE_OAUTH_TOKEN"}
ORDER = ("claude", "codex", "opencode", "copilot", "droid", "vibe", "agy", "cursor", "grok", "kimi", "amp", "muse", "bedrock")
VIBE_KEY = re.compile(rb"(?m)^\s*(?:export\s+)?MISTRAL_API_KEY\s*=\s*\S")


def login_home(environ=None, load=None, makedirs=os.makedirs) -> str | None:
    """The folder to sign in into: `HOME` when it is `/logins/<id>`, else `/logins/<owner of self>` (made). None when neither is known."""
    env = os.environ if environ is None else environ
    home = env.get("HOME", "")
    parts = os.path.normpath(home).split(os.sep)
    if len(parts) == 3 and parts[1] == LOGINS.strip("/") and USER_ID.fullmatch(parts[2]):
        return os.path.normpath(home)
    try:
        project = (load or _load_self)()
    except Exception:  # noqa: BLE001  no readable projects file: the caller says so
        return None
    owner = getattr(project, "owner", None)
    if not (isinstance(owner, str) and USER_ID.fullmatch(owner)):
        return None
    path = os.path.join(LOGINS, owner)
    try:
        makedirs(path, mode=0o700, exist_ok=True)
    except OSError:
        return None
    return path


def _load_self():
    from deploy import projects as pj
    return pj.find(pj.load(), "self")


def _exists(home, rel) -> bool:
    try:
        st = os.lstat(os.path.join(home, rel))
    except OSError:
        return False
    return not stat.S_ISLNK(st.st_mode) and (stat.S_ISREG(st.st_mode) and st.st_size > 0 or stat.S_ISDIR(st.st_mode))


def vibe_state(home) -> str:
    """SIGNED only when `.vibe/.env` has a `MISTRAL_API_KEY=` line with a value. Reads the file for that fact; returns a word only."""
    path = os.path.join(home, ".vibe", ".env")
    try:
        if os.path.islink(path):
            return NOT_SIGNED
        with open(path, "rb") as f:
            return SIGNED if VIBE_KEY.search(f.read(65536)) else NOT_SIGNED
    except OSError:
        return NOT_SIGNED


def files_state(cli, home) -> str:
    """For a CLI with no status command: SIGNED when its login file (or, for a folder rule, the folder) exists, else NOT_SIGNED. A file is
    evidence of a login, not a proof that it still works, so a CLI that has a status command never comes here."""
    if cli == "vibe":
        return vibe_state(home)
    files = snapshot.LOGIN_FILES.get(cli) if hasattr(snapshot, "LOGIN_FILES") else None
    paths = tuple(files) if files else tuple(snapshot.LOGIN_PATHS.get(cli, ()))
    if not paths:
        return UNKNOWN
    need_all = bool(files)  # a credential file set (droid has two) is needed whole; a folder rule needs the folder
    return SIGNED if (all if need_all else any)(_exists(home, p) for p in paths) else NOT_SIGNED


def run_status(argv, env, runner=subprocess.run):
    """(exit code or None, text, timed_out) of one read only command, the text capped, never shown."""
    try:
        p = runner(argv, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return None, "", True
    except OSError:
        return None, "", False
    return p.returncode, (p.stdout + b"\n" + p.stderr)[:signincheck.MAX_TEXT].decode("utf-8", "replace"), False


def state_of(cli, home, env, runner=subprocess.run, which=None) -> str:
    """SIGNED, NOT_SIGNED or UNKNOWN for one CLI. Prints nothing."""
    if cli in NO_LOGIN:
        return UNKNOWN
    program = PROGRAM.get(cli, cli)
    path = (which or _which)(program)
    if path is None:
        return UNKNOWN  # not installed in this image: nothing to sign in
    if cli in EXIT_STATUS:
        code, _text, timed = run_status([path, *EXIT_STATUS[cli]], env, runner)
        return UNKNOWN if timed or code is None else (SIGNED if code == 0 else NOT_SIGNED)
    if cli in signincheck.COMMANDS:
        code, text, timed = run_status([path, *signincheck.COMMANDS[cli]], env, runner)
        return signincheck.judge(cli, code, text, timed)
    return files_state(cli, home)


def _which(program):
    import shutil
    return shutil.which(program)


def lock_down(home) -> int:
    """Mode 0700 for every folder and 0600 for every regular file under `home`; a symlink is not followed and not changed. Returns the count."""
    n = 0
    for base, dirs, files in os.walk(home, followlinks=False):
        for name, mode in [(d, 0o700) for d in dirs] + [(f, 0o600) for f in files]:
            path = os.path.join(base, name)
            try:
                if not os.path.islink(path):
                    os.chmod(path, mode)
                    n += 1
            except OSError:
                pass
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass
    return n


def report(rows) -> list:
    """One fixed line per CLI: `NAME signed in|not signed in|not known`. Names and words only."""
    return [f"Sign-in check: {cli} {state}" for cli, state in rows]


def todo(rows) -> list:
    return [cli for cli, state in rows if state == NOT_SIGNED and cli in LOGIN]


def main(argv=None, environ=None, out=print, ask=input, tty=None, runner=subprocess.run, which=None, call=subprocess.call) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check_only = "--check" in args
    home = args[args.index("--home") + 1] if "--home" in args and args.index("--home") + 1 < len(args) else None
    only = args[args.index("--only") + 1].split(",") if "--only" in args and args.index("--only") + 1 < len(args) else None
    env0 = dict(os.environ if environ is None else environ)
    home = home or login_home(env0)
    if home is None:
        out("Sign in assist: no login folder. Run it in `modal shell deploy/modal_projects.py::login_shell`, or set the owner of project "
            "`self` in deploy/projects.json.")
        return 3
    env = dict(env0, HOME=home, NO_OPEN_BROWSER="1")  # `agent login --help`: Cursor opens no browser with it
    interactive = (sys.stdin.isatty() if tty is None else tty) and not check_only
    names = [c for c in ORDER if only is None or c in only]
    rows = [(c, state_of(c, home, env, runner, which)) for c in names]
    for line in report(rows):
        out(line)
    for cli, why in NO_LOGIN.items():
        if cli in names:
            out(f"{cli}: {why}.")
    for cli in todo(rows):
        if not interactive:
            continue
        program = PROGRAM.get(cli, cli)
        words = LOGIN[cli]
        out(f"{cli} is not signed in. Its own login is: {' '.join((program,) + words)}")
        if cli == "vibe":
            out("Vibe: a container has no browser. Press m, then give your Mistral key by hand (a free key from the Mistral console works). "
                "It is saved in ~/.vibe/.env on the login Volume. Never paste the key to anyone.")
        if cli == "copilot":
            out("Copilot: a container has no credential store. When it asks to keep the token in a plain text file under ~/.copilot/, answer yes: "
                "it exits with status 1 and saves nothing if it cannot ask.")
        answer = ask(f"Sign in {cli} now? [y = yes, n = skip, q = stop] ").strip().lower()
        if answer == "q":
            break
        if answer != "y":
            continue
        path = (which or _which)(program)
        if path is None:
            out(f"{cli}: the program {program} is not installed in this image. Nothing was started.")
            continue
        call([path, *words], env=env)  # your keyboard and screen: nothing is captured here
        after = state_of(cli, home, env, runner, which)
        out(f"Sign-in check: {cli} {after}")
    lock_down(home)
    try:
        os.sync()
    except OSError:
        pass
    left = todo([(c, state_of(c, home, env, runner, which)) for c in names]) if interactive else todo(rows)
    if left:
        out("Still not signed in: " + ", ".join(left) + ". Run `python3 -m deploy.signin_assist` again, or leave them: their agents are not drawn.")
    else:
        out("Every CLI that can be checked is signed in. Type exit now: the next slice reads these sign ins and umwayi goes on.")
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main())
