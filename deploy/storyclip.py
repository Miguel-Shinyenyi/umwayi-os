"""The story of a pull request as a short vertical video (the owner, 2026-12-12). Free and local: no helper runs.

A pull request that umwayi opened with videos on (a `video` line with `mode: on` in the root's units.yaml) carries a
`## Video script` part: a title and up to five scenes made from the builder's own story (`umwayi/goalpr.py`,
`video_script`). This module turns that script into a clip that follows the owner's video parameters for a short
video (VP-1 to VP-9 of 2026-12-12), and measures the clip before it is handed over:

    python3 -m deploy.storyclip NUMBER [--root DIR] [--out DIR]     make the clip of one pull request
    python3 -m deploy.storyclip --audit FILE.mp4                    only measure a file

How a clip is made. The scenes are cut into cards of a few words (at most CARD_WORDS, so under six words a second).
Each card is a text file. A fixed show script paints one card after another in a terminal: a new colour for every
card, the words large in a panel, a bar that moves while the card is up, and "Made with AI" on every frame. `vhs`
records that terminal at 1080 by 1920. `ffmpeg` then writes the file at 30 frames a second, with every frame a key
frame at 3500 kbps, and adds a generated tone track (a soft chord and one ping a card; no voice, no music of anyone).

The gate. `audit` measures the file as the owner's `tools/video_audit.py` of the video pack does, with the same
limits: length, frame rate, changes a minute, still share, motion in the first 3 seconds, mean volume, size and
bitrate. A clip that fails any of them is not handed over: it stays in the work folder as `refused.mp4` and one line
names the failed checks. Before anything is rendered the words on screen are scanned (`problem`): the words enforced,
sandboxed and confined, a home path, an email address, the name of this computer's user and a name on the owner's
blocklist all refuse the clip.

What it needs: `vhs` (with `ttyd`), `ffmpeg` and `ffprobe`. They are the owner's tools, as in the video pack, not
dependencies of this repository. Without them the cards, the show script and the tape are still written, and one line
says how to render later.

Limits, said plainly. The recorder captures about 25 pictures a second at this size; the file is 30 a second because
frames are repeated. The bitrate floor is met by making every frame a key frame; text on a flat colour needs far
less. The clip is text cards only: no terminal output of the change, no voice. The words are an AI helper's and are
not checked against the code. The audit proves the numbers, not that the video is good: a person looks at the first
frame and listens before posting. Only the short vertical kind is made. Posting is the owner's act; this module
puts nothing anywhere but the out folder.

Exit codes: 0 a clip was handed over (or, for --audit, the file passes), 2 nothing was handed over (no script, a
refused word, missing tools, a failed audit, or the pull request could not be read), 64 usage. Standard library only.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

HEAD = "## Video script"
MAX_SCENES = 5
WIDTH, HEIGHT, FPS, KBPS = 1080, 1920, 30, 3500
FONT, ROWS, COLS = 84, 19, 20          # measured with vhs 0.12.1: this font at 1080 by 1920 gives 19 rows of 20
TEXT_COLS = COLS - 2
CARD_WORDS, CARD_LINES = 7, 5
STEP_S, STEPS, SLOW_STEPS, CARD_EXTRA_S = 0.25, 6, 7, 0.02  # a card is up for STEPS * STEP_S plus what painting costs (measured)
MIN_S, MAX_S, MAX_CARDS, LAST_HOLD_S = 25, 60, 32, 3  # the last card, the link, stays LAST_HOLD_S longer
PANEL_ROWS = range(5, 14)              # rows of the panel the words stand in
BAR_ROW, FOOT_ROW = 15, 18
RENDER_TIMEOUT_S = 900
# (the frame, the panel) of one card. Dark, and far enough apart that a new card is a change a viewer sees.
PALETTE = (((16, 24, 48), (36, 52, 96)), ((60, 22, 64), (96, 40, 104)), ((10, 62, 58), (18, 98, 92)),
           ((74, 42, 10), (116, 70, 20)), ((20, 56, 22), (36, 92, 40)), ((72, 18, 30), (112, 34, 50)))
BANNED = re.compile(r"(?i)\b(enforced|sandboxed|confined)\b")
_PRIVATE = (("home_path", re.compile(r"(/Users/|/home/|~/|[A-Za-z]:\\)")),
            ("email", re.compile(r"[^\s@]+\s?(@|\(at\)\s?)[^\s@]+\.[A-Za-z]{2,}")))
_TITLE = re.compile(r"^Title: (.+)$")
_SCENE = re.compile(r"^Scene (\d): (.+)$")
# The limits of the owner's tools/video_audit.py for a short video (2026-12-12).
SHORT = {"max_s": 60, "fps": 30, "changes": 30, "still": 0.15, "first3": 1, "vol": (-24.0, -14.0),
         "size": (1080, 1920), "kbps": 2500}


# ------------------------------------------------------------ the script and its words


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


def _plain(text: str) -> str:
    """Printable characters only, one space between words: no control character reaches the terminal that is filmed."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def problem(texts, user=None, blocked=()) -> str | None:
    """The fixed word of why these on-screen words may not be filmed, or None. The owner's rules for every video: no
    enforced, sandboxed or confined; no home path, email address or name of this computer's user; no name on the
    owner's blocklist."""
    whole = "\n".join(texts)
    if BANNED.search(whole):
        return "banned_word"
    for word, shape in _PRIVATE:
        if shape.search(whole):
            return word
    if user and len(user) >= 3 and re.search(r"(?i)(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", whole):
        return "user_name"
    if any(b and b.lower() in whole.lower() for b in blocked):
        return "blocklist"
    return None


def cards_of(captions, number: int, link=None) -> list:
    """The cards of a clip: each a list of lines of at most TEXT_COLS characters. A scene is cut into cards of at most
    CARD_WORDS words that fit CARD_LINES lines, and a card ends early at a comma or a full stop once it has three
    words, so a card is one idea where the sentence allows. The last two cards name the pull request and, when
    known, its link."""
    cards = []
    for caption in captions:
        words, card = _plain(caption).split(), []
        for word in words:
            trial = card + [word]
            if len(trial) > CARD_WORDS or len(textwrap.wrap(" ".join(trial), TEXT_COLS)) > CARD_LINES:
                cards.append(card)
                card = [word]
            else:
                card = trial
            if len(card) >= 3 and card[-1][-1:] in ",;:.!?":
                cards.append(card)
                card = []
        if card:
            cards.append(card)
    cards = [textwrap.wrap(" ".join(c), TEXT_COLS)[:CARD_LINES] for c in cards if c][:MAX_CARDS - 2]
    cards.append(["Read the change:", f"pull request #{number}"])
    where = _plain(link or "")
    if re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/\d+", where):
        cards.append(textwrap.wrap(where[len("https://"):], TEXT_COLS)[:CARD_LINES])
    else:
        cards.append(["It is on GitHub.", "The link is with", "this video."])
    return cards


def plan(cards: int) -> tuple:
    """(steps of the bar a card, seconds a card is up, seconds of the clip). A short story gets the slower card so the
    clip is nearer the 25 seconds the parameters ask for; both speeds change the picture more than 30 times a minute."""
    steps = STEPS if cards * (STEPS * STEP_S + CARD_EXTRA_S) + LAST_HOLD_S >= MIN_S else SLOW_STEPS
    each = steps * STEP_S + CARD_EXTRA_S
    return steps, each, min(int(cards * each) + LAST_HOLD_S, MAX_S - 1)


# ------------------------------------------------------------ the files a recording is made from


def show_script(count: int, tops, steps: int) -> str:
    """The fixed script that paints the cards. It prints the card files with `cat`; none of their words is part of a
    command. Numbers only are put into it."""
    step = (COLS - 2) // steps
    lines = ["#!/usr/bin/env bash",
             "# Paints the cards of one story, one after another. Made by deploy/storyclip.py. It prints the card files",
             "# and runs none of their words.",
             'cd "$(dirname "$0")" || exit 1',
             "printf '\\033[?25l'",
             "bar() {  # the step, and the colour of the frame",
             f"  printf '\\033[{BAR_ROW};%dH\\033[48;2;240;190;60m%{step}s\\033[{BAR_ROW + 1};%dH%{step}s\\033[48;2;%d;%d;%dm' "
             f"$(($1 * {step} + 2)) '' $(($1 * {step} + 2)) '' \"$2\" \"$3\" \"$4\"",
             "}",
             "card() {  # the card, the row its words start on, the colour of the frame, the colour of the panel",
             "  printf '\\033[48;2;%d;%d;%dm\\033[38;2;240;244;248m\\033[2J\\033[2;1H' \"$3\" \"$4\" \"$5\"",
             "  cat head.txt",
             f"  for row in {' '.join(str(r) for r in PANEL_ROWS)}; do",
             f"    printf '\\033[%d;1H\\033[48;2;%d;%d;%dm%{COLS}s' \"$row\" \"$6\" \"$7\" \"$8\" ''",
             "  done",
             "  printf '\\033[%d;1H' \"$2\"",
             '  cat "card-$1.txt"',
             f"  printf '\\033[48;2;%d;%d;%dm\\033[{FOOT_ROW};1H' \"$3\" \"$4\" \"$5\"",
             "  cat foot.txt",
             f"  for s in {' '.join(str(s) for s in range(steps))}; do bar \"$s\" \"$3\" \"$4\" \"$5\"; sleep {STEP_S}; done",
             "}"]
    for n in range(1, count + 1):
        frame, panel = PALETTE[(n - 1) % len(PALETTE)]
        lines.append(f"card {n} {tops[n - 1]} {' '.join(map(str, frame))} {' '.join(map(str, panel))}")
    frame, panel = PALETTE[(count - 1) % len(PALETTE)]
    lines += ["while :; do  # the last card stays, and still moves, until the recording ends",
              f"  card {count} {tops[count - 1]} {' '.join(map(str, frame))} {' '.join(map(str, panel))}",
              "done", ""]
    return "\n".join(lines)


def tape(seconds: int) -> str:
    """The VHS tape. It names no path: vhs is started in the work folder. The typed command is hidden."""
    return "\n".join(['Output "raw.mp4"', "Set Shell bash", f"Set FontSize {FONT}", f"Set Width {WIDTH}", f"Set Height {HEIGHT}",
                      "Set Padding 0", f"Set Framerate {FPS}", "Hide", 'Type "bash show.sh"', "Enter", "Sleep 400ms", "Show",
                      f"Sleep {seconds}s", ""])


def write_files(number: int, cards, out: Path) -> tuple:
    """Write the card files, the show script and the tape into the work folder. Returns (work folder, seconds)."""
    work = out / f"pr-{number}"
    work.mkdir(parents=True, exist_ok=True)
    tops = []
    for n, lines in enumerate(cards, 1):
        (work / f"card-{n}.txt").write_text("".join(f" {line}\n" for line in lines), encoding="utf-8")
        tops.append(PANEL_ROWS[0] + (len(PANEL_ROWS) - len(lines)) // 2)
    (work / "head.txt").write_text(f" umwayi-os  PR #{number}"[:COLS], encoding="utf-8")
    (work / "foot.txt").write_text(" Made with AI\n Story by an AI", encoding="utf-8")
    steps, _each, seconds = plan(len(cards))
    (work / "show.sh").write_text(show_script(len(cards), tops, steps), encoding="utf-8")
    (work / "story.tape").write_text(tape(seconds + 1), encoding="utf-8")
    return work, seconds


def sound(each: float, seconds: int) -> str:
    """The generated tone track as an ffmpeg source: a soft D chord that breathes, and one ping a card on the notes
    D E F# A B. Fixed numbers only. Its mean volume is about minus 20 dB; the audit measures the real figure."""
    k = f"mod(floor(t/{each:.3f})\\,5)"
    note = f"if(eq({k}\\,0)\\,0\\,if(eq({k}\\,1)\\,2\\,if(eq({k}\\,2)\\,4\\,if(eq({k}\\,3)\\,7\\,9))))"
    ping = (f"0.30*sin(2*PI*587.33*pow(2\\,({note})/12)*t)*exp(-5*mod(t\\,{each:.3f}))*(1-exp(-200*mod(t\\,{each:.3f})))")
    chord = "(0.10*sin(2*PI*146.83*t)+0.08*sin(2*PI*220*t)+0.06*sin(2*PI*293.66*t))*(0.75+0.25*sin(2*PI*0.25*t))"
    return f"aevalsrc=exprs='{chord}+{ping}':s=44100:d={seconds}"


# ------------------------------------------------------------ the gate


def audit_rows(dur, w, h, fps, bit_rate, diffs, mean_vol, lim=SHORT) -> list:
    """(name, value, wanted, passed) of each check, from the measured figures. Pure. `diffs` is the mean change of the
    picture between samples taken every half second, on a 48 by 27 copy, as the owner's script takes them."""
    span = max(len(diffs) / 2, 1)
    per_min = sum(1 for x in diffs if x >= 10) / span * 60
    still = sum(1 for x in diffs if x <= 1) / max(len(diffs), 1)
    first3 = sum(1 for x in diffs[:6] if x >= 4)
    low, high = lim["vol"]
    return [("VP-1 length s", round(dur, 1), f"<= {lim['max_s']}", dur <= lim["max_s"]),
            ("VP-2 frame rate", round(fps, 1), f">= {lim['fps']}", fps >= lim["fps"]),
            ("VP-3 changes per min", round(per_min, 1), f">= {lim['changes']}", per_min >= lim["changes"]),
            ("VP-3 still share", round(still, 2), f"<= {lim['still']}", still <= lim["still"]),
            ("VP-4 motion in first 3 s", first3, f">= {lim['first3']}", first3 >= lim["first3"]),
            ("VP-8 mean volume dB", mean_vol, f"{low:g} to {high:g}", mean_vol is not None and low <= mean_vol <= high),
            ("VP-7 size", f"{w}x{h}", "x".join(map(str, lim["size"])), (w, h) == lim["size"]),
            ("VP-2 video kbps", round(bit_rate / 1000), f">= {lim['kbps']}", bit_rate >= lim["kbps"] * 1000)]


def audit(path, run=subprocess.run, tools=None) -> list | None:
    """Measure a file with ffprobe and ffmpeg and return `audit_rows` of it; None when it cannot be measured."""
    tools = tools or _tools()
    if not tools.get("ffmpeg") or not tools.get("ffprobe"):
        return None
    try:
        p = run([tools["ffprobe"], "-v", "error", "-show_entries",
                 "format=duration:stream=codec_type,width,height,r_frame_rate,bit_rate", "-of", "json", str(path)],
                capture_output=True, timeout=120, check=False)
        j = json.loads(p.stdout)
        v = next(s for s in j["streams"] if s["codec_type"] == "video")
        num, den = v["r_frame_rate"].split("/")
        w, h, n = 48, 27, 48 * 27 * 3
        raw = run([tools["ffmpeg"], "-v", "error", "-i", str(path), "-vf", f"fps=2,scale={w}:{h},format=rgb24", "-f", "rawvideo",
                   "-"], capture_output=True, timeout=600, check=False).stdout
        frames = [raw[i:i + n] for i in range(0, len(raw) - n + 1, n)]
        diffs = [sum(abs(a - b) for a, b in zip(frames[i], frames[i - 1])) / n for i in range(1, len(frames))]
        heard = run([tools["ffmpeg"], "-v", "info", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                    capture_output=True, text=True, timeout=600, check=False).stderr
        m = re.search(r"mean_volume:\s*(-?[\d.]+)", heard)
        return audit_rows(float(j["format"]["duration"]), int(v["width"]), int(v["height"]), float(num) / float(den),
                          int(v.get("bit_rate", 0) or 0), diffs, float(m.group(1)) if m else None)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration, ZeroDivisionError, TypeError):
        return None


def failed(rows) -> list:
    return [f"{name} ({value}, want {want})" for name, value, want, good in rows if not good]


# ------------------------------------------------------------ making one clip


def _tools(which=shutil.which) -> dict:
    found = {name: which(name) for name in ("vhs", "ffmpeg", "ffprobe")}
    return {name: path for name, path in found.items() if path and os.path.isabs(path)}


def _user() -> str | None:
    try:
        return Path.home().name or None
    except (OSError, RuntimeError):
        return None


def make(number: int, body: str, out, link=None, run=subprocess.run, which=shutil.which, say=print, user=None,
         blocked=(), check=None) -> str | None:
    """Make the clip of one pull request's video script. Returns the path of the clip that was handed over, or None:
    no script, a refused word, missing tools, a failed render or a failed audit. One line is said either way. `check`
    stands in for `audit` in tests."""
    found = scenes_of(body)
    if found is None:
        say(f"video: none, pull request #{number} has no video script.")
        return None
    cards = cards_of(found[1], number, link)
    word = problem([" ".join(lines) for lines in cards], user=_user() if user is None else user, blocked=blocked)
    if word:
        say(f"video: none, a word on screen is not allowed ({word}). Nothing was rendered for pull request #{number}.")
        return None
    out = Path(out)
    work, seconds = write_files(number, cards, out)
    _steps, each, _s = plan(len(cards))
    say(f"video: estimate 0 units (local render, free): pull request #{number}, {len(cards)} cards, about {seconds} seconds.")
    tools = _tools(which)
    if len(tools) < 3:
        missing = ", ".join(n for n in ("vhs", "ffmpeg", "ffprobe") if n not in tools)
        say(f"video: none, {missing} not installed. The tape is in {work}; render it later with: python3 -m deploy.storyclip {number}")
        return None
    final = work / "clip.mp4"
    try:
        run([tools["vhs"], "story.tape"], cwd=str(work), capture_output=True, text=True, timeout=RENDER_TIMEOUT_S, check=False)
        run([tools["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", "-i", "raw.mp4", "-f", "lavfi", "-i", sound(each, seconds),
             "-t", str(seconds), "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", f"{KBPS}k", "-g", "1",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "clip.mp4"],
            cwd=str(work), capture_output=True, text=True, timeout=RENDER_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        pass
    if not final.is_file() or final.stat().st_size == 0:
        say(f"video: none, the render of pull request #{number} did not make a file. The tape is in {work}.")
        return None
    rows = (check or audit)(final)
    bad = ["it could not be measured"] if rows is None else failed(rows)
    if bad:
        os.replace(final, work / "refused.mp4")
        say(f"video: none, the clip of pull request #{number} fails the audit and is not handed over: {'; '.join(bad)}.")
        return None
    mp4 = out / f"pr-{number}.mp4"
    os.replace(final, mp4)
    short = f" It is shorter than the {MIN_S} seconds the parameters ask for." if seconds < MIN_S else ""
    say(f"video: on. The clip of pull request #{number} is {mp4} ({len(cards)} cards, {seconds} seconds, all "
        f"{len(rows)} audit checks pass).{short} Look at the first frame and listen before you post it: posting is the owner's act.")
    return str(mp4)


def read_pull(root: str, number: int):
    """(the text, the link) of a pull request, read with gh; None when it cannot be read."""
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        p = subprocess.run([gh, "pr", "view", str(number), "--json", "body,url"], cwd=root, capture_output=True, text=True,
                           timeout=120, check=False)
        if p.returncode != 0:
            return None
        got = json.loads(p.stdout)
        return got["body"], got.get("url")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


USAGE = "usage: python3 -m deploy.storyclip NUMBER [--root DIR] [--out DIR]   or   python3 -m deploy.storyclip --audit FILE.mp4"


def main(argv=None, out=print, pull=None, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) == 2 and argv[0] == "--audit":
        rows = (kw.get("check") or audit)(argv[1])
        if rows is None:
            out("No: the file could not be measured (ffmpeg and ffprobe are needed).")
            return 2
        for name, value, want, good in rows:
            out(f"{'PASS' if good else 'FAIL'}  {name}: {value}  (want {want})")
        return 0 if not failed(rows) else 2
    opts = {"--root": ".", "--out": "story-videos"}
    if not argv or not argv[0].isdigit() or len(argv[0]) > 7 or len(argv) % 2 != 1 or any(k not in opts for k in argv[1::2]):
        out(USAGE)
        return 64
    opts.update(zip(argv[1::2], argv[2::2]))
    got = pull if pull is not None else read_pull(opts["--root"], int(argv[0]))
    if got is None:
        out(f"No: pull request #{argv[0]} could not be read. Nothing was made.")
        return 2
    if "blocked" not in kw:
        try:
            from umwayi import blocklist
            kw["blocked"] = tuple(blocklist.words() or ())
        except Exception:  # noqa: BLE001  no blocklist to read: the other scans still run
            kw["blocked"] = ()
    return 0 if make(int(argv[0]), got[0], opts["--out"], link=got[1], say=out, **kw) else 2


assert math.isclose(STEPS * STEP_S + CARD_EXTRA_S, 1.52)  # about 39 cards a minute; the slow card is 1.77 s, 34 a minute

if __name__ == "__main__":
    sys.exit(main())
