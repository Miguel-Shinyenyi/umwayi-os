"""A seeded main goal goes through main goal creation (the owner, 2026-12-20, G-0367).

The seed copies `main-goal.md` into the project's root. That file was written on the owner's machine by the talk with the
panel, so it is the product of main goal creation, but nothing on the project's side had read it: the helpers had not been
given the project's context and code map, and no grow pass had turned the file into a vetted tree. This module closes that.

Two small steps, one marker:

  * `mark(root)` is called by the seed after it wrote `main-goal.md`. When the text differs from the text last pushed, it writes
    `.umwayi/main-goal-pending` with the sha256 of the text. The marker never holds the text. An unchanged file writes no marker.
  * `step(root, ...)` runs in the driver before Boot starts the first goal. With a marker it (1) warms every helper in use with the
    context and the code map in its one session (`umwayi/orient.py`, `on_main_goal`: a busy or limited helper is skipped and gets
    the text at its next start, never a swap), then (2) runs ONE grow pass from the main goal to a vetted tree through the
    existing `deploy.maingoal.grow` with the guide and two judges the project seats (`maingoal._resolve_auto`), then (3) records
    the pushed sha and removes the marker. A fault, or a project that seats no guide and two judges, prints ONE line, keeps the
    marker and the slice goes on; the next slice tries again. The same sha is never pushed twice.

The main goal text is the owner's file: this module only reads it. It starts no process and writes only the two small files
named above. The open task rows of the seeded queue are a later step (see the limits part).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

MARK = ".umwayi/main-goal-pending"
PUSHED = ".umwayi/main-goal-pushed"
FILE = "main-goal.md"
LINE_PUSHED = "Main goal: pushed through main goal creation from the seed (sha %s)."
LINE_NO_PANEL = ("Main goal: the seeded main goal was not pushed, no guide and two judges are seated for this project "
                 "(source: %s). It is tried again at the next slice.")
LINE_FAILED = "Main goal: the seeded main goal was not pushed (%s). It is tried again at the next slice."
LINE_WARMED = "Orientation: warmed %d, skipped %d, failed %d (of %d helpers), before the grow pass; their context holds the text of main-goal.md."  # G-0426 (Q-1186): the order is right, the helpers need the context to answer the grow asks; the old words said the goal was not pushed


def sha_of(path) -> str | None:
    """The sha256 (hex) of a regular file, None when it cannot be read."""
    try:
        path = Path(path)
        if path.is_symlink() or not path.is_file():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _read_small(path) -> str | None:
    try:
        text = Path(path).read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return None
    return text if len(text) == 64 and all(c in "0123456789abcdef" for c in text) else None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text + "\n", encoding="ascii")
    temp.chmod(0o600)
    os.replace(temp, path)


def mark(root) -> str | None:
    """Seed side: write the marker when the main goal text is not the one last pushed. The sha, or None when nothing was written."""
    root = Path(root)
    sha = sha_of(root / FILE)
    if sha is None or _read_small(root / PUSHED) == sha:
        return None
    try:
        _write(root / MARK, sha)
    except OSError:
        return None
    return sha


def pending(root) -> str | None:
    return _read_small(Path(root) / MARK)


def _clear(root: Path) -> None:
    try:
        (root / MARK).unlink()
    except OSError:
        pass


def _seat(root, resolve=None):
    """(guide, [judge, judge], source) from the project's own settings, or (None, [], source) when they do not seat three names."""
    if resolve is None:
        from deploy import maingoal
        resolve = maingoal._resolve_auto
    guides, panel, source = resolve(root, None, None, None)
    guides, panel = list(guides or []), list(panel or [])
    for guide in guides:
        judges = [name for name in panel if name != guide][:2]
        if len(judges) == 2:
            return guide, judges, source
    return None, [], source


def step(root, out=print, *, warm=None, grow=None, resolve=None, today=None, environ=None, spent=None) -> str:
    """Push a seeded main goal. Returns a fixed word: `none` (no marker), `same` (the sha was pushed already), `pushed`,
    `no_panel` or `failed`. Never raises: the slice goes on whatever happens here. `spent` (G-0376): a list that gets the requests
    actually made, one number each time: the warm turns that ran, then one for the grow pass."""
    root = Path(root)
    try:
        marked = pending(root)
        if marked is None:
            return "none"
        current = sha_of(root / FILE)
        if current is None:
            return "none"  # the file is gone: nothing to push, the marker stays for a later seed
        if _read_small(root / PUSHED) == current:
            _clear(root)
            return "same"
        if str((environ if environ is not None else os.environ).get("UMWAYI_SEED_GOAL", "")).strip() != "1":  # G-0375: off until the owner turns it on
            return "none"
        guide, judges, source = _seat(root, resolve)
        if guide is None:
            out(LINE_NO_PANEL % (source or "none"))
            return "no_panel"
        if warm is None:
            from umwayi import orient
            warm = orient.on_main_goal
        from umwayi import agents
        with agents.quiet_events():  # G-0425 (Q-1181): a warm turn of Muse prints a count, not its event lines
            words = list(warm(root, out=out) or [])
        out(LINE_WARMED % (words.count("ran"), words.count("skipped"), words.count("failed"), len(words)))
        if spent is not None:
            spent.append(words.count("ran"))
        if grow is None:
            from deploy import maingoal
            grow = maingoal.grow
        import datetime
        day = today or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        if spent is not None:
            spent.append(1)
        found = grow(root, guide, judges, day, out=out)
        stopped = (found or {}).get("stopped", "") if isinstance(found, dict) else "error"
        if stopped not in ("", "same"):
            out(LINE_FAILED % ("the grow pass stopped: %s" % str(stopped)[:40]))
            return "failed"
        _write(root / PUSHED, current)
        _clear(root)
        out(LINE_PUSHED % current[:8])
        return "pushed"
    except Exception as error:  # noqa: BLE001  a fault here never stops the slice
        try:
            out(LINE_FAILED % type(error).__name__)
        except Exception:  # noqa: BLE001
            pass
        return "failed"
