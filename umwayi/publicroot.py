"""Which roots may keep the `public: true` mark of units.yaml (G-0691a, the guide's ask 2 of G-0397).

The mark lifts the data rule (`umwayi/datarule.py`) and opens the free routes (`agents.py`, `muse.py`). It is written by the
owner's hand in the root's own units.yaml. But units.yaml is a file that travels: the seed step copies the owner's live one into
a project's root (`deploy/seed.py` REPLACE_TRACKED), so a copy of the public units.yaml could carry `public: true` into an
absorbed private project. This module closes that gap. `units.load` asks it, and a root it refuses loads as NOT public, whatever
the file says. Pure: it reads the root's git config and path, nothing else; no process, no network.

The rule, in order:
  1. a path that names private material (Global Link+ in any spelling, or `confidential`) is never public;
  2. a root that is a git work tree is public only when its `origin` is one of PUBLIC_REPOS (the hub and umwayi-os, the only
     public roots by the guide's reading); no origin, an unreadable config or any other origin is not public;
  3. a root with no `.git` at all keeps the owner's mark. Limit: nothing can be proven for it. An absorbed project is always a git
     work tree (`deploy/absorb.py` refuses any other), so only a hand made folder reaches this case."""
from __future__ import annotations

import re
from pathlib import Path

# The only repositories that are public roots, as `host/owner/name`, lower case, no `.git`. A new public root is a code change.
PUBLIC_REPOS = ("github.com/miguel-shinyenyi/umwayi-os", "github.com/miguel-shinyenyi/umwayi")

# Private material named in a path part (docs/muse-route-design.md: Global Link+ or any confidential repository).
PRIVATE_PATH = re.compile(r"global[\s_+-]*link|confidential", re.IGNORECASE)

_URL = re.compile(r"^\s*url\s*=\s*(\S+)\s*$")


def normal_repo(url: str) -> str:
    """`https://tok@github.com/Owner/Name.git`, `git@github.com:Owner/Name` and `ssh://git@github.com/Owner/Name` all give
    `github.com/owner/name`. Anything else gives its own lower case form with no scheme, so it matches nothing."""
    u = url.strip()
    m = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", u)  # scp style
    if m:
        u = m.group(1) + "/" + m.group(2)
    else:
        u = re.sub(r"^[a-z+]+://", "", u, flags=re.IGNORECASE)
        u = re.sub(r"^[^/@]*@", "", u)  # user or token before the host
    u = re.sub(r"\.git/?$", "", u.rstrip("/"))
    return u.lower()


def _config_path(root: Path):
    git = root / ".git"
    if git.is_dir():
        return git / "config"
    if git.is_file():  # a linked work tree: `gitdir: X`, and X/commondir names the folder with the config
        first = git.read_text(encoding="utf-8", errors="replace").strip()
        if not first.startswith("gitdir:"):
            return None
        gitdir = Path(first[len("gitdir:"):].strip())
        if not gitdir.is_absolute():
            gitdir = root / gitdir
        common = gitdir / "commondir"
        if common.is_file():
            gitdir = gitdir / common.read_text(encoding="utf-8").strip()
        return gitdir / "config"
    return None


def origin_url(root: Path):
    """The `origin` url of the root's git config, or None (no `.git` returns 'nogit' through `may_be_public`; here None is no url)."""
    config = _config_path(root)
    if config is None:
        return None
    inside = False
    for line in config.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("["):
            inside = s.replace(" ", "").lower() == '[remote"origin"]'
            continue
        m = _URL.match(line) if inside else None
        if m:
            return m.group(1)
    return None


def may_be_public(root) -> bool:
    """True when the root may keep its `public: true` mark. Never raises: a fault is False (fails closed)."""
    try:
        base = Path(root)
        if any(PRIVATE_PATH.search(part) for part in base.resolve().parts):
            return False
        if not (base / ".git").exists():
            return True  # the limit named above: no git work tree, nothing to prove
        url = origin_url(base)
        return url is not None and normal_repo(url) in PUBLIC_REPOS
    except Exception:  # noqa: BLE001
        return False
