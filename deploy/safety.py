"""Unattended safety (G-0256 T-06): the blocklist scan that runs before any push of a project.

    python3 -m deploy.safety prepush KIND       the body of the git pre-push hook the driver installs in a project's clone

git gives a pre-push hook one line per ref on standard input: `LOCAL_REF LOCAL_SHA REMOTE_REF REMOTE_SHA`. For each, the
lines the push would add are read (`git diff` or, for a new branch, the commits that `origin/main` does not have) and
looked through for the words of the blocklist. One hit refuses the whole push (exit 1, as git expects), and the message
gives a count: never the word, the line or the file, because the message goes into logs.

The blocklist is the owner's: names that must never appear in public work (an employer, a client, a person). It is read
from the environment variable UMWAYI_BLOCKLIST, one entry per line, set from a Modal Secret; it is never written to the
repo, printed or logged. A hackathon project with no blocklist is refused: closed. The self project is scanned when a
blocklist is there.

Nothing in `deploy/` submits or publishes to any site. The only network calls are the owner's ntfy topic
(`notify.py`) and one public question to GitHub about a repo (`driver.py`); pushes and pull requests stay with umwayi's
own `goal_publish` rule.

Standard library only.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

BLOCKLIST_ENV = "UMWAYI_BLOCKLIST"  # the name only
MAX_WORDS = 500
MAX_DIFF_BYTES = 20 * 1024 * 1024
ZERO = re.compile(r"0{40}(0{24})?")
_SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
HOOK = """#!/bin/sh
# Installed by umwayi-os deploy/driver.py (G-0256). Refuses a push that holds a word of the owner's blocklist.
PYTHONPATH="{tool}" exec "{python}" -m deploy.safety prepush {kind}
"""


def words(environ=None) -> list:
    """The entries of the blocklist: trimmed, lower case, at least 3 characters, no doubles."""
    raw = (os.environ if environ is None else environ).get(BLOCKLIST_ENV, "")
    out = []
    for line in raw.replace(",", "\n").split("\n"):
        w = line.strip().lower()
        if len(w) >= 3 and w not in out:
            out.append(w)
    return out[:MAX_WORDS]


def hits(text: str, blocklist) -> int:
    """How many entries of the blocklist appear in the text, whatever the case."""
    low = text.lower()
    return sum(1 for w in blocklist if w in low)


def _git(args, cwd=None):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=120, check=False)
    return p.returncode, p.stdout[:MAX_DIFF_BYTES].decode("utf-8", "replace")


def added_text(local: str, remote: str, git=_git) -> str | None:
    """The lines and commit messages the push of `local` over `remote` adds, or None when git cannot say."""
    if not _SHA.fullmatch(local) or not _SHA.fullmatch(remote):
        return None
    if ZERO.fullmatch(remote):  # a new branch: everything origin/main does not have
        code, base = git(["merge-base", local, "refs/remotes/origin/main"])
        rng = f"{base.strip()}..{local}" if code == 0 and _SHA.fullmatch(base.strip()) else local
    else:
        rng = f"{remote}..{local}"
    code, log = git(["log", "--no-color", "--format=%B", "-p", "--unified=0", rng])
    if code != 0:
        return None
    # removed lines add nothing; an added line, a file name and a commit message are all scanned
    return "\n".join(ln.lstrip("+") for ln in log.split("\n") if not ln.startswith("-"))


def prepush(kind: str, lines, environ=None, git=_git, out=print) -> int:
    """0 the push may go, 1 it may not. `lines` are the hook's input lines."""
    blocklist = words(environ)
    if not blocklist:
        if kind == "hackathon":
            out("umwayi: push refused. A hackathon project needs the owner's blocklist, and none is set.")
            return 1
        return 0
    found = 0
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        local, remote = parts[1], parts[3]
        if ZERO.fullmatch(local):
            continue  # a deleted branch adds nothing
        text = added_text(local, remote, git)
        if text is None:
            out("umwayi: push refused. What the push adds could not be read, so it was not scanned.")
            return 1
        found += hits(text, blocklist)
    if found:
        out(f"umwayi: push refused. The push holds {found} entr{'y' if found == 1 else 'ies'} of the blocklist. "
            "Nothing was pushed.")
        return 1
    return 0


def install_hook(root, kind: str, tool: str, python: str = sys.executable) -> bool:
    """Write the pre-push hook of the clone at `root` (a new file, then a rename). False when it cannot be written."""
    hooks = os.path.join(str(root), ".git", "hooks")
    path = os.path.join(hooks, "pre-push")
    if kind not in ("self", "hackathon") or any(c in tool + python for c in '"$`\\\n'):
        return False
    try:
        os.makedirs(hooks, exist_ok=True)
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o755)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(HOOK.format(tool=tool, python=python, kind=kind))
        os.chmod(tmp, 0o755)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) != 2 or argv[0] != "prepush" or argv[1] not in ("self", "hackathon"):
        print("usage: python3 -m deploy.safety prepush self|hackathon", file=sys.stderr)
        return 1  # a hook that is called wrongly refuses the push
    return prepush(argv[1], sys.stdin.read(1 << 20).split("\n"), out=lambda s: print(s, file=sys.stderr))


if __name__ == "__main__":
    sys.exit(main())
