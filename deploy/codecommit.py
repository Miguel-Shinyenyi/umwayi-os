"""n55 (N4), moved out of `deploy/modal_projects.py` in n58: the two fixed `git` reads that name the commit of the checkout.

`local_commit(repo)` returns `SHORTSHA yes` or `SHORTSHA no` (dirty: any tracked file changed), or "" when git is missing, fails or is slow.
It never raises and waits at most 20 seconds a read. The argument lists are fixed, no shell. Only the owner's Mac runs it
(`modal run` and `modal deploy`); the slice prints the answer as the `Code:` line (`deploy/container.py` `code_line`). umwayi/ never reads it.
"""
from __future__ import annotations

import subprocess


def local_commit(repo) -> str:
    try:
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True, timeout=20, check=False)
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, timeout=20, check=False)
        word = sha.stdout.strip()
        if sha.returncode != 0 or not word or dirty.returncode != 0:
            return ""
        return f"{word} {'yes' if dirty.stdout.strip() else 'no'}"
    except (OSError, subprocess.SubprocessError):
        return ""
