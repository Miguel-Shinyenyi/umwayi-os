"""The story of a pull request as a short video clip (the owner, 2026-12-12). Free and local: no helper runs, no credits.

A pull request that umwayi opened with the owner's switch on (`"story_video": true` in the projects file) carries a
`## Video script` part: a title and up to five scenes, one sentence each, made from the builder's own story
(`umwayi/goalpr.py`, `video_script`). This module turns that script into a clip:

    python3 -m deploy.storyclip NUMBER [--root DIR] [--out DIR]

It reads the pull request's text with `gh` (read only), writes the scenes as plain text files, a small script that
shows them one after another, and a VHS tape that records that script; then, when `vhs` is installed, it runs the tape
and the clip is `pr-NUMBER.mp4` in the out folder. With no `vhs` the tape and the scene files are still written, and one
line says how to render them later. VHS, ttyd and ffmpeg are not dependencies of this repository: they are the owner's
tools, as in the video pack.

What is on screen is fixed: the title, one scene at a time, and a footer on every frame that says "Made with AI" and
names the pull request. The words are the builder's, an AI helper's: they are written to text files that the script only
prints, never runs. A script with the word enforced, sandboxed or confined on screen was already refused when the pull
request text was made. Posting a clip is the owner's act; this module puts nothing anywhere but the out folder.

Exit codes: 0 a clip or a tape was written, 2 the pull request has no video script or could not be read, 64 usage.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

HEAD = "## Video script"
SCENE_S = 4
MAX_SCENES = 5
WIDTH = 46            # characters a line on screen; the font is large so a phone can read it
FOOTER = "Made with AI  .  umwayi-os  .  pull request #{number}"
VHS_TIMEOUT_S = 300
_TITLE = re.compile(r"^Title: (.+)$")
_SCENE = re.compile(r"^Scene (\d): (.+)$")


def scenes_of(body: str):
    """(title, [captions]) of the video script in a pull request's text, or None when it has none. Only the lines of the
    part under HEAD are read, up to the next heading."""
    if not isinstance(body, str) or HEAD not in body:
        return None
    title, captions = None, []
    for line in body.split(HEAD, 1)[1].splitlines()[1:]:
        if line.startswith("## "):
            break
        m = _TITLE.match(line.strip())
        if m and title is None:
            title = m.group(1).strip()
        m = _SCENE.match(line.strip())
        if m and len(captions) < MAX_SCENES:
            captions.append(m.group(2).strip())
    return (title, captions) if title and captions else None


def _screen(title: str, n: int, of: int, caption: str, number: int) -> str:
    """The whole text of one scene as it is shown: fixed layout, wrapped lines, the footer last."""
    lines = ["", *textwrap.wrap(title, WIDTH), "", "-" * WIDTH, "", f"{n} of {of}", "",
             *textwrap.wrap(caption, WIDTH), "", "", "-" * WIDTH, FOOTER.format(number=number), ""]
    return "\n".join("  " + line if line else "" for line in lines) + "\n"


def tape(show: str, mp4: str, seconds: int) -> str:
    """The VHS tape that records the show script. The typed command is hidden; only the scenes are seen."""
    return "\n".join([f'Output "{mp4}"', "Set Shell bash", "Set FontSize 30", "Set Width 1280", "Set Height 720",
                      "Set Padding 40", "Hide", f'Type "bash {show}"', "Enter", "Show", f"Sleep {seconds}s", ""])


def write_files(number: int, title: str, captions, out: Path) -> tuple:
    """Write the scene files, the show script and the tape. Returns (tape path, mp4 path). The show script only prints
    the scene files: the builder's words are never part of a command."""
    work = out / f"pr-{number}"
    work.mkdir(parents=True, exist_ok=True)
    for n, caption in enumerate(captions, 1):
        (work / f"scene-{n}.txt").write_text(_screen(title, n, len(captions), caption, number), encoding="utf-8")
    show = work / "show.sh"
    show.write_text("#!/usr/bin/env bash\n# Shows the scenes of one story, one after another. Made by deploy/storyclip.py.\n"
                    f"cd \"$(dirname \"$0\")\" || exit 1\nfor n in $(seq 1 {len(captions)}); do\n  clear\n"
                    f"  cat \"scene-$n.txt\"\n  sleep {SCENE_S}\ndone\n", encoding="utf-8")
    mp4 = out / f"pr-{number}.mp4"
    path = work / "story.tape"
    path.write_text(tape(str(show), str(mp4), SCENE_S * len(captions) + 1), encoding="utf-8")
    return path, mp4


def make(number: int, body: str, out, run=subprocess.run, which=shutil.which, say=print) -> str | None:
    """Make the clip of one pull request's video script. Returns the path of the clip, or of the tape when `vhs` is not
    installed or did not make a clip, or None when the text has no video script."""
    found = scenes_of(body)
    if found is None:
        say(f"Pull request #{number} has no video script. Nothing was made.")
        return None
    out = Path(out)
    path, mp4 = write_files(number, found[0], found[1], out)
    vhs = which("vhs")
    if not vhs or not os.path.isabs(vhs):
        say(f"vhs is not installed, so no clip was made. The tape is {path}; render it later with: vhs {path}")
        return str(path)
    try:
        done = run([vhs, str(path)], cwd=str(path.parent), capture_output=True, text=True, timeout=VHS_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        done = None
    if done is None or done.returncode != 0 or not mp4.is_file() or mp4.stat().st_size == 0:
        say(f"vhs did not make a clip. The tape is {path}; try: vhs {path}")
        return str(path)
    say(f"The clip of pull request #{number} is {mp4} ({len(found[1])} scenes, {SCENE_S * len(found[1])} seconds). "
        "Look at it before you post it: posting is the owner's act.")
    return str(mp4)


def _body(root: str, number: int) -> str | None:
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        p = subprocess.run([gh, "pr", "view", str(number), "--json", "body"], cwd=root, capture_output=True, text=True,
                           timeout=120, check=False)
        return json.loads(p.stdout)["body"] if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def main(argv=None, out=print, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    opts = {"--root": ".", "--out": "story-videos"}
    if not argv or not argv[0].isdigit() or len(argv[0]) > 7 or len(argv) % 2 != 1:
        out("usage: python3 -m deploy.storyclip NUMBER [--root DIR] [--out DIR]")
        return 64
    for key, value in zip(argv[1::2], argv[2::2]):
        if key not in opts:
            out("usage: python3 -m deploy.storyclip NUMBER [--root DIR] [--out DIR]")
            return 64
        opts[key] = value
    body = kw.pop("body", None) or _body(opts["--root"], int(argv[0]))
    if body is None:
        out(f"No: pull request #{argv[0]} could not be read. Nothing was made.")
        return 2
    return 0 if make(int(argv[0]), body, opts["--out"], say=out, **kw) else 2


if __name__ == "__main__":
    sys.exit(main())
