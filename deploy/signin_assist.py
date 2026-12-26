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
  2. Checks each CLI by a REAL probe, never by a file (owner, 2026-12-24: a login file is not proof that the sign in works). The probe is one
     tiny headless call of the CLI itself (`Reply with the single word ok`, the argument words of `umwayi/routetable.py`) or, for Muse, its
     `usage` command that asks the vendor. A CLI is signed in only when the probe exits 0 and its answer holds the word ok; a non-zero exit
     is not signed in; anything else is not known. Only the word is printed, never the text. A CLI with no probe here (Claude Code, which
     takes a token from the Secret, and Bedrock) is not known: this program never says signed in for it.
  3. For each CLI that is not signed in, in a terminal, asks y, n or q (and, when login files of that CLI exist, deletes them first on a
     yes: they did not work, so they are stale), then starts that CLI's own login with your keyboard and screen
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
from umwayi import failcause

LOGINS = "/logins"
USER_ID = re.compile(r"[0-9a-f]{16}")
TIMEOUT_S = 60
PROBE_TIMEOUT_S = 150
USAGE_RETRIES = 2  # G-0681e (e2e33 A2): extra asks of a failed `muse usage` refresh
USAGE_RETRY_S = 3
SIGNED, NOT_SIGNED, UNKNOWN = "signed in", "not signed in", "not known"
OUT_OF_USAGE = "out of free usage"  # G-0655: the probe's answer is a 402: the sign in is fine, the free usage is spent
USAGE_402 = re.compile(r"(?i)\b402\b|free usage|payment required|usage limit reached|model unavailable on free|out of credits|spending-limit|quota reached|individual quota|resource_exhausted|\b429\b")  # G-0661: cursor "Weekly usage limit reached", "Model unavailable on Free" and grok "run out of credits" are signed in and out of usage
SIGNIN_WORDS = re.compile(r"(?i)not\s+(?:logged|signed)\s*in|log ?in (?:again|required)|unauthori[sz]ed|\b401\b")
RESETS_IN = re.compile(r"(?i)resets? in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h(?:ours?)?)?\s*(?:(\d+)\s*m(?:in\w*)?)?")  # E37-25: "Resets in 123h33m30s"
MAX_TEXT = 16 * 1024
# G-0706g: the state of each cause of `failcause.classify`. Only not_signed_in gives NOT_SIGNED, so only it may mark a CLI `sign_in` or delete login files.
STATE_OF_CAUSE = {failcause.SIGNED_IN_OK: SIGNED, failcause.NOT_SIGNED_IN: NOT_SIGNED, failcause.OUT_OF_USAGE: OUT_OF_USAGE,
                  failcause.MODEL_UNAVAILABLE: OUT_OF_USAGE}  # G-0661 pin: "Model unavailable on Free" is a plan limit: a usage mark, never a sign in mark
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
    "vibe": ("--setup",),  # the wizard offers "Sign in with a device code" for a machine with no browser (docs.mistral.ai/vibe/code/cli/install-setup)
    "droid": (),  # no login word in its help: open it and use /login inside (Factory CLI reference); it shows a device link and a code
    "bedrock": ("configure",),
}
PROMPT = "Reply with the single word ok"
# CLI -> argv words (after the program) of ONE tiny headless call. Each is the CLI's own words in `umwayi/routetable.py` and
# `umwayi/routeplatform.py` (read only where the CLI has a read only word); exit 0 and the word ok in the answer is the proof.
PROBE = {
    "codex": ("exec", "--skip-git-repo-check", "--color", "never", PROMPT),
    "copilot": ("--no-auto-update", "--no-color", "--silent", "-p", PROMPT),
    "vibe": ("--trust", "-p", PROMPT),
    "kimi": ("-p", PROMPT),
    "amp": ("-x", PROMPT),
    "droid": ("exec", PROMPT),
    "cursor": ("--trust", "--output-format", "text", "--mode", "ask", "-p", PROMPT),
    "grok": ("--output-format", "json", "--permission-mode", "plan", "-p", PROMPT),
    "agy": ("--mode", "plan", "--output-format", "json", "-p", PROMPT),
    "opencode": ("run", "-m", "opencode/big-pickle", PROMPT),  # pinned to the free model: a probe can never pick a Bedrock model
}
# A status command that asks the vendor itself (exit 0 only when the account answers): used instead of a call where the CLI has one.
EXIT_STATUS = {"muse": ("usage",)}
NO_LOGIN = {"claude": "no login file here: run `claude setup-token` on your own machine and put the token in the Secret "
                      "`umwayi-cli-signin` as CLAUDE_CODE_OAUTH_TOKEN"}
ORDER = ("claude", "codex", "opencode", "copilot", "droid", "vibe", "agy", "cursor", "grok", "kimi", "amp", "muse", "bedrock")
PROBE_ENV = {"NO_OPEN_BROWSER": "1", "VIBE_TOKEN_STORE": "file", "FACTORY_DISABLE_KEYRING": "1"}  # the words main() adds to every program's environment
OK_WORD = re.compile(r"(?i)\bok\b")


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


def login_paths(cli) -> tuple:
    """The names (relative to the login folder) that hold the sign in of `cli`: its credential files, else its folder rule."""
    files = snapshot.LOGIN_FILES.get(cli)
    return tuple(files) if files else tuple(snapshot.LOGIN_PATHS.get(cli, ()))


def has_login_files(cli, home) -> bool:
    """True when any login path of `cli` exists (only to decide whether stale files are to be offered for deletion, never as a sign in proof)."""
    return any(_exists(home, p) for p in login_paths(cli))


def remove_login(cli, home) -> int:
    """Delete the login paths of `cli` under `home`: a symlink is unlinked and never followed. Returns how many paths were removed."""
    import shutil
    n = 0
    for rel in login_paths(cli):
        path = os.path.join(home, rel)
        try:
            if os.path.islink(path) or os.path.isfile(path):
                os.unlink(path)
                n += 1
            elif os.path.isdir(path):
                shutil.rmtree(path)
                n += 1
        except OSError:
            pass
    return n


def run_status(argv, env, runner=subprocess.run, timeout=TIMEOUT_S):
    """(exit code or None, text, timed_out) of one read only command, the text capped, never shown."""
    try:
        p = runner(argv, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None, "", True
    except OSError:
        return None, "", False
    return p.returncode, (p.stdout + b"\n" + p.stderr)[:MAX_TEXT].decode("utf-8", "replace"), False


def judge(code, text, timed_out=False) -> str:
    """G-0706g: by `umwayi/failcause.py`. SIGNED for exit 0 with the word ok; NOT_SIGNED only when the text holds a real sign in word (a bare
    non-zero exit, a timeout, a crash or a usage limit is never NOT_SIGNED); OUT_OF_USAGE for a usage limit; else UNKNOWN. Pure."""
    return STATE_OF_CAUSE.get(failcause.classify("", code, text, timed_out)[0], UNKNOWN)


def reset_hours(text):
    """E37-25: whole hours from a `Resets in 123h33m30s` phrase of a usage limit text, or None. Pure."""
    return failcause.reset_hours(text)


def _say(cli, code, text, timed, notes, causes, seconds):
    """G-0706g: classify one finished call, keep the cause for the printed line, return the state of the cause."""
    cause, detail = failcause.classify(cli, code, text, timed)
    if causes is not None:
        causes[cli] = (cause, detail, seconds)
    if cause == failcause.OUT_OF_USAGE and notes is not None:
        notes[cli] = reset_hours(text)  # E37-25: the hours to the reset, for the printed line
    return STATE_OF_CAUSE.get(cause, UNKNOWN)


def state_of(cli, home, env, runner=subprocess.run, which=None, wait=None, notes=None, causes=None) -> str:
    """SIGNED, NOT_SIGNED, OUT_OF_USAGE or UNKNOWN for one CLI, by a real probe. A file is never read as proof. Prints nothing. `wait(seconds)` is the
    pause between the asks of a failed usage refresh (G-0681e). G-0706g: the state comes from `failcause.classify`; `causes[cli]` receives
    `(cause, detail, seconds)` so a caller can print the exact issue. Only the cause not_signed_in gives NOT_SIGNED."""
    program = PROGRAM.get(cli, cli)
    path = (which or _which)(program)
    if path is None:
        if causes is not None:
            causes[cli] = (failcause.NOT_INSTALLED, "program not found", None)
        return UNKNOWN  # not installed in this image: nothing to sign in
    if cli in EXIT_STATUS:
        for attempt in range(1 + USAGE_RETRIES):  # G-0681e (e2e33 A2): a failed usage refresh is asked again by itself, then it stays not known
            code, _text, timed = run_status([path, *EXIT_STATUS[cli]], env, runner)
            if timed or code is None:
                return _say(cli, code, _text, timed, notes, causes, TIMEOUT_S)
            if code != 0 and "usage refresh failed" in (_text or "").lower() and not re.search(r"(?i)not\s+(?:logged|signed)\s*in|login", _text or ""):
                if attempt < USAGE_RETRIES:
                    if wait is not None:
                        wait(USAGE_RETRY_S)  # the caller of a real probe passes `time.sleep`; a test passes nothing
                    continue
                if causes is not None:
                    causes[cli] = (failcause.UNKNOWN, "usage refresh failed (the vendor did not answer)", None)
                return UNKNOWN  # G-0647: a failed usage call is not proof of a missing sign in
            break
        if code == 0:
            if causes is not None:
                causes[cli] = (failcause.SIGNED_IN_OK, "", None)
            return SIGNED
        return _say(cli, code, _text, False, notes, causes, None)  # G-0706g: a non-zero `muse usage` is not signed in only when its text says so
    if cli in PROBE:
        from umwayi import agents  # G-0668 (Q-1357): the probe runs with the environment of a real run: no GH_TOKEN, GITHUB_TOKEN or other credential name
        code, text, timed = run_status([path, *PROBE[cli]], agents.route_env(env), runner, timeout=PROBE_TIMEOUT_S)
        return _say(cli, code, text, timed, notes, causes, PROBE_TIMEOUT_S)
    return UNKNOWN  # no probe for this CLI here: never signed in by a file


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
    env = dict(env0, HOME=home, NO_OPEN_BROWSER="1", VIBE_TOKEN_STORE="file", FACTORY_DISABLE_KEYRING="1")  # `agent login --help`: Cursor opens no browser with it
    interactive = (sys.stdin.isatty() if tty is None else tty) and not check_only
    names = [c for c in ORDER if only is None or c in only]
    notes, causes = {}, {}
    rows = [(c, state_of(c, home, env, runner, which, notes=notes, causes=causes)) for c in names]
    for line in report(rows):
        out(line)
    for cli, state in rows:
        if state == OUT_OF_USAGE and causes.get(cli, (None,))[0] == failcause.OUT_OF_USAGE:  # E37-25: a usage limit is not a sign in problem: say so, with the reset time when the text has it
            hours = notes.get(cli)
            out(f"{cli}: out of usage" + (f", resets in about {hours} h" if hours is not None else "") + ". Signed in: no sign in and no login file change is needed.")
        elif cli in causes and causes[cli][0] not in (failcause.SIGNED_IN_OK, failcause.NOT_SIGNED_IN):  # G-0706g: every other cause says its own exact issue
            cause, detail, seconds = causes[cli]
            out(failcause.line(cli, cause, detail, seconds))
    for cli, why in NO_LOGIN.items():
        if cli in names:
            out(f"{cli}: {why}.")
    states = dict(rows)
    for cli in todo(rows):
        if states.get(cli) == OUT_OF_USAGE:  # E37-25: never offer a sign in, and never delete login files, of a CLI that is out of usage
            continue
        if not interactive:
            continue
        program = PROGRAM.get(cli, cli)
        words = LOGIN[cli]
        out(f"{cli} is not signed in. Its own login is: {' '.join((program,) + words)}")
        if cli == "vibe":
            out("Vibe: in the wizard choose \"Sign in with a device code\", open the link on any device and enter the code. The sign in is kept in "
                "~/.vibe (VIBE_TOKEN_STORE=file), because a container has no keyring.")
        if cli == "copilot":
            out("Copilot: a container has no credential store. When it asks to keep the token in a plain text file under ~/.copilot/, answer yes: "
                "it exits with status 1 and saves nothing if it cannot ask.")
        stale = has_login_files(cli, home)
        if stale:
            out(f"{cli}: its login files exist but the probe failed, so they are stale. They are deleted first (only {cli}'s own login paths).")
        answer = ask(f"{'Delete the stale files and sign' if stale else 'Sign'} in {cli} now? [y = yes, n = skip, q = stop] ").strip().lower()
        if answer == "q":
            break
        if answer != "y":
            continue
        if stale:
            out(f"{cli}: {remove_login(cli, home)} login path(s) deleted.")
        path = (which or _which)(program)
        if path is None:
            out(f"{cli}: the program {program} is not installed in this image. Nothing was started.")
            continue
        call([path, *words], env=env)  # your keyboard and screen: nothing is captured here
        after = state_of(cli, home, env, runner, which)  # the same real probe, again
        states[cli] = after
        out(f"Sign-in check: {cli} {after}")
    lock_down(home)
    try:
        os.sync()
    except OSError:
        pass
    left = todo(list(states.items()))
    if left:
        out("Still not signed in: " + ", ".join(left) + ". Run `python3 -m deploy.signin_assist` again, or leave them: their agents are not drawn.")
    else:
        unproven = [c for c, st in states.items() if st == UNKNOWN]
        out("Every CLI with a probe passed it." + (f" Not proven here: {', '.join(unproven)}." if unproven else "")
            + " Type exit now: the next slice reads these sign ins and umwayi goes on.")
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main())
