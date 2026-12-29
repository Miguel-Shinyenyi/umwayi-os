"""Opens a draft pull request for a pushed task branch, marks it ready when its checks end, and reads which pull requests are open; it never merges.

Goal publish, step 3 (docs/goal-publish-design.md, option 1 part c; blocker B4 of G-0149): open a DRAFT pull request for one task branch
that `umwayi/goalpush.py` has just pushed. It never merges and never pushes. Opening leaves the pull request a draft.

`mark_ready` is for the goal loop only (G-0131), so that CI starts: it runs `gh pr ready` once for the pull request of a task in review,
when that pull request is an open draft on the task branch and every check of it is finished (a skipped check is finished) or there is
none, the kill switch is off and the rules say Yes to `goal_publish`. A logbook entry written before the call means no later pass and no
restarted loop asks again, also when the call failed. It never merges.

`open_draft(root, goal, task, repo, when=...)` runs, in this order:

  1. the kill switch is off;
  2. the ids and the repo are in their fixed shapes, and the branch is built from the ids;
  3. the logbook says the task is in review on that branch and its goal is not stopped;
  4. the rules answer Yes to the same `goal_publish` action as the push (asked again, so a rule changed in between counts);
  5. a logbook entry is written (no entry, no pull request), `gh pr create --draft` runs, and a second entry is written.

The text of the pull request is built by `pr_text` from the task record only: the packet the owner approved (its goal sentence and checks),
the tester's verdict counts, the reviewed tip, the files changed and the UU spent, and the builder and the tester of the
task's own runs (its own roles, else its goal's; the stamped builder of the newest passed fix try when one names it).
It has the three parts of every pull request (Story, How it
was built, Record), the built-by header and a built-by trailer. It holds no helper output, no diff and no file content.

For `goal sync` it also reads, and never writes: `open_numbers` asks for the open pull requests of the repo and `merged_prs` asks
`gh pr list --state merged --head BRANCH` for the merged pull requests of one task branch.

For `goal publish` it reads one thing more: after an open that gave no number, `branch_open_numbers` lists the open pull requests of the
task branch.

For `goal loop` (G-0136): `adoptable_number` reads the one open pull request of a task branch that is not from a fork, and
`record_found` writes it to the logbook as the publish record of the task. Neither writes anything to GitHub.

`gh` is the owner's own login: umwayi starts `gh` with a short allow list of environment names and never reads, copies or logs a token. The
argument list is fixed, with no shell; the body goes through a private temporary file. Entries hold ids, counts and fixed words only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from functools import partial

from umwayi import anyproject, fsutil, ghwhy, goalfix as gf, goallog, goalpacket as gp, goalpublish, goalpush
from umwayi import goalstate as gs, kill, logbook
from umwayi.errors import UmwayiError

SOURCE = goalpush.SOURCE
OPENED = "opened"
GH_TIMEOUT = 60
NO_HOST = "This project has no code host set up: open the pull request yourself."


def _host_refuses(root) -> str | None:
    """The refusal line when the project at root names no code host (`host: none`), else None. With no host set up
    no pull request call runs: the owner merges each branch by hand. A present but unreadable file, or a value
    outside its shape, raises ValueError with the fixed line."""
    return NO_HOST if anyproject.host(root) == "none" else None
HEADER = ('<img src="https://raw.githubusercontent.com/Miguel-Shinyenyi/umwayi-os/main/ui/assets/amwayi-logo-512.png" '
          'alt="umwayi-os logo" width="20" height="20"> Made with umwayi-os')
_GOAL = re.compile(r"G-[A-Z]?[0-9]{4,6}")
_TASK = re.compile(r"T-[0-9]{2}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_TIP = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,6}-t-[0-9]{2}")
_GH_ENV = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "XDG_CONFIG_HOME", "GH_CONFIG_DIR", "GH_HOST", "GH_TOKEN", "GITHUB_TOKEN")


def _clean(text, limit):
    """One line of plain text: no line breaks, no pipe, no backtick, cut to `limit`. For the guide's sentences in the packet."""
    t = " ".join(str(text).split()).replace("|", "/").replace("`", "'")
    return t[:limit]


def _last_line(text):
    """The last non-empty line of a check. A check is one sentence; a line before it (a rules line from the task text) is not
    part of it, and `_clean` would join the two into one garbled sentence."""
    lines = [x for x in str(text).splitlines() if x.strip()]
    return lines[-1] if lines else ""


STORY_MIN_WORDS = 100    # the plan job of CI asks for a story of at least this many words
STORY_MAX_CHARS = 3000
STORY_MAX_PARAGRAPHS = 8


# G-0489 (guide G-0367 point 3) refused a story with a comparison marker; the owner withdrew that on 2026-12-25 (analogies back) and
# reversed the soft half of it on 2026-12-26: a usable story with NO marker is refused (`story_refusal`), and the task is held for a fix
# try (`goalrun._Run.scope_check`). The list finds the story's one analogy sentence. A word that only contains a marker (likely, unlike)
# is not a marker.
STORY_MARKERS = ("like a", "like an", "as if", "think of", "imagine", "is a bit like", "just as", "similar to a", "compared to",
                 "in the same way as", "a kind of", "it is like", "it's like", "it works like", "picture a",
                 "just like", "much like", "a bit like", "acts like", "behaves like", "the way a", "the way an", "picture an")
_STORY_MARKER_RX = re.compile(r"(?i)(?<![A-Za-z0-9])(" + "|".join(r"\s+".join(map(re.escape, m.split())) for m in STORY_MARKERS)
                              + r")(?![A-Za-z0-9])")


def story_marker(text) -> str | None:
    """The first analogy marker of STORY_MARKERS in a story (lower case, one space between words), or None. Pure."""
    m = _STORY_MARKER_RX.search(text) if isinstance(text, str) else None
    return " ".join(m.group(1).lower().split()) if m else None


STORY_REFUSAL = ("The story has no analogy and one is required: add one sentence that compares the change to everyday life "
                 "(for example: It is like ..., Think of ..., Imagine ...).")
STORY_ONE_ADVICE = "The builder's story has more than one analogy sentence: keep exactly one."


STORY_SHORT_REFUSAL = ("The story is missing or has under 100 words: write 100 words or more with one analogy sentence "
                       "(It is like ..., Think of ..., Imagine ...).")
STORY_FALLBACK_LINE = ("The builder's story was refused twice (no analogy, or under 100 words), so umwayi told this fixed story "
                       "instead (fallback: story by umwayi, not the builder).")
SOURCE_NOTE_LINE = ("Flag: the builder's report cited no stored research id after two refusals, so umwayi accepted it with a note "
                    "(fallback: no research source cited).")  # G-0691b (guide ask 4)
# The fixed story's one analogy sentence, used only by the fallback (G-0688b)
STORY_FALLBACK_ANALOGY = ("It is like a shop that keeps a fixed receipt for every sale: the receipt says what was sold, who made it and "
                          "who checked it, even when the clerk wrote no note of their own.")


def story_refusal(text) -> str | None:
    """The one fixed line that refuses the builder's story, else None. G-0688b (owner, 2026-12-26): a story under STORY_MIN_WORDS words,
    or none, is refused too (the line asks for 100 words and an analogy); a usable story with no analogy marker is refused with
    STORY_REFUSAL. A story over the limits (too long, too many paragraphs) is not refused here (`story_of` gives the fixed story for it).
    A fixed fallback part written by umwayi is not a story: the caller skips it. One printable ASCII line, so it can be a task's
    error line. Pure."""
    if not isinstance(text, str) or len(text.split()) < STORY_MIN_WORDS:
        return STORY_SHORT_REFUSAL
    return STORY_REFUSAL if story_of(text) is not None and story_marker(text) is None else None


def story_advice(text) -> str | None:
    """Soft: one plain line when a story has two or more sentences with an analogy marker (the prompt asks for exactly one). Never
    refuses. Pure."""
    if story_of(text) is None:
        return None
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return STORY_ONE_ADVICE if sum(1 for x in sentences if story_marker(x) is not None) > 1 else None


def story_of(text) -> list | None:
    """The builder's own story as lines of a pull request body, or None when it is not usable. The text is a helper's:
    each paragraph is put on one line, a pipe, a backquote, an angle bracket and an at sign are taken out (no table, no
    code, no tag, nobody is notified), a heading mark at the start is dropped (a heading would end the story section),
    and an em dash becomes a comma. Too short (under STORY_MIN_WORDS words) or too long is not usable. An analogy is required of a usable story, and it is checked by `story_refusal`. Pure."""
    if not isinstance(text, str) or len(text) > STORY_MAX_CHARS:
        return None
    paragraphs = []
    for block in re.split(r"\n\s*\n", text.strip()):
        line = " ".join(block.split()).replace("|", "/").replace("`", "'").replace("@", "(at) ")
        line = line.replace("<", "").replace(">", "").replace("\u2014", ", ").lstrip("#").strip()
        if line and not line.lower().startswith("closes queue rows"):  # G-0530: that line is made by umwayi, never by the builder
            paragraphs.append(line)
    if not paragraphs or len(paragraphs) > STORY_MAX_PARAGRAPHS or sum(len(p.split()) for p in paragraphs) < STORY_MIN_WORDS:
        return None
    lines = []
    for p in paragraphs:
        lines += [p, ""]
    return lines[:-1]


VIDEO_COST_UU = 0   # a story video is rendered locally by fixed code: no helper runs, so its estimate is 0 UU
VIDEO_HEAD = "## Video script"
VIDEO_SCENES, VIDEO_CAPTION = 5, 240
_ON_SCREEN_BANNED = re.compile(r"(?i)\b(enforced|sandboxed|confined)\b")  # the owner's rule for every video (tools/story_video.py)


def video_script(title: str, told) -> list | None:
    """The builder's story as the script of a short video: a title and up to VIDEO_SCENES scenes, each the first two
    sentences of one paragraph of the story, cut to VIDEO_CAPTION characters. `told` is what `story_of` gave. The
    first scene is what was missing (the hook) and the last what the change does not do, because that is the order
    the builder is asked to write in. None when there is no usable story, or when a word on screen would be
    enforced, sandboxed or confined: the owner's rule is that no video says them. Pure; it renders nothing and
    costs nothing. `deploy/storyclip.py` makes the clip from it."""
    if not told:
        return None
    captions = []
    for p in (line for line in told if line):
        first = " ".join(re.split(r"(?<=[.!?])\s", p, maxsplit=2)[:2]).strip()
        captions.append(first if len(first) <= VIDEO_CAPTION else first[:VIDEO_CAPTION - 3].rstrip() + "...")
    captions = captions[:VIDEO_SCENES]
    title = _clean(title, 100)
    if not captions or any(_ON_SCREEN_BANNED.search(t) for t in [title, *captions]):
        return None
    lines = [VIDEO_HEAD, "",
             f"The script of a short vertical video of this story, {len(captions)} scenes, made from the builder's story above, "
             "so it is an AI helper's text. \"Made with AI\" is shown on every frame. The clip is rendered free and locally "
             "and measured against the owner's video parameters before it is handed over (`python3 -m deploy.storyclip`); "
             "posting it is the owner's act.", "",
             f"Title: {title}"]
    lines += [f"Scene {n}: {c}" for n, c in enumerate(captions, 1)]
    return lines


def video_word(root, when: str) -> str:
    """The fixed word of the owner's video line in units.yaml for a story video (`units.video_gate`, estimate
    VIDEO_COST_UU): within_cap when videos are on, else video_off, over_per_video or over_per_day. A units file that
    cannot be read is video_off: no video is made on a guess."""
    try:
        from pathlib import Path
        from umwayi import units
        return units.video_gate(units.load(Path(root), str(when)[:10]), VIDEO_COST_UU)[1]
    except Exception:  # noqa: BLE001
        return "video_off"


def builder_story(root, goal: str, task: str) -> str | None:
    """The free text of the task's status file: the story the builder was asked to write there
    (`goalrun.builder_prompt`). None when the file is not there or cannot be read as a status part. Reads only.

    A task in review usually has no worktree any more (G-0061 T-02), and that is when its pull request is opened: the
    first real pull request after the story change (#381, 2026-12-12) told the fixed story although the builder had
    written its own. So a missing worktree is made again with `goalworktree.ensure`, as `goalpush.number_pr` does,
    and the one made here is removed again; a worktree that was already there stays."""
    try:
        from umwayi import goaldocs, goalgit as gg, goalworktree
        try:
            own = anyproject.own_files_for(root, goal, task)
        except Exception:  # noqa: BLE001  any doubt reads as today
            own = gp.own_files(goal, task)
        if not own:
            return None  # a project with no own files: no story from a docs part
        status = own[0]
        tree = gg.worktree_path(gg.real_root(root), goal, task)
        made = not os.path.lexists(tree)
        if made and goalworktree.ensure(root, goal, task) is not None:
            return None
        try:
            path = os.path.join(tree, status)
            if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > 64 * 1024:
                return None
            with open(path, "rb") as f:
                part = goaldocs.read_status_part(os.path.basename(path), f.read())
            return part.text or None
        finally:
            if made:
                goalworktree.remove(root, goal, task)
    except Exception:  # noqa: BLE001  no story of the builder: the fixed one is used
        return None


def task_run_names(root, goal: str, task: str, g, t):
    """(builder, tester) of the task's own runs. The task's own roles when it names them (`ROLES_KEY`, the turns of
    `deploy.panelstep.task_turns` written at approval), else its goal's. The builder is the stamped builder of the
    newest passed fix try when one names it: a rotated builder made the reviewed tip (muse try 5, step 4), and the
    pull request names the helper that built it (muse try 6, step 17). Reads only; an unreadable record keeps the
    roles, as before."""
    try:
        roles = gs.task_roles(g or {}, t or {})
    except (AttributeError, TypeError, ValueError):
        roles = {}
    builder = roles.get("builder") or (g or {}).get("builder")
    tester = roles.get("tester") or (g or {}).get("tester")
    try:
        data = fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1)
    except (OSError, UmwayiError, ValueError, AttributeError):
        return builder, tester
    made = None
    for e in goallog.read(data)[0] or ():
        if not (isinstance(e, dict) and e.get("kind") == gf.FIX_TRY_KIND and isinstance(e.get("data"), dict)):
            continue
        if e["data"].get("result") == "passed" and isinstance(e["data"].get("builder"), str) and e["data"]["builder"]:
            made = e["data"]["builder"]
    return made or builder, tester


_QROW = re.compile(r"Q-[A-Z]?[0-9]{4,}")


def closes_line(g, t) -> str | None:
    """G-0530 (Q-0978, guide G-0337 point 5): `Closes queue rows: Q-NNNN, Q-NNNN`, or None when the task names none. The ids are the
    goal's source row (the goal text `Plan the queue task Q-NNNN:`) and any gap rows kept in a `closes` list of the goal or the task
    file, each checked against the row id shape. Built by umwayi from the records, never from the builder's story. Pure."""
    found = []
    text = g.get("text") if isinstance(g, dict) else None
    m = re.match(r"Plan the queue task (" + _QROW.pattern + r"):", text) if isinstance(text, str) else None
    if m:
        found.append(m.group(1))
    for rec in (g, t):
        extra = rec.get("closes") if isinstance(rec, dict) else None
        for x in extra if isinstance(extra, (list, tuple)) else ():
            if isinstance(x, str) and _QROW.fullmatch(x) and x not in found:
                found.append(x)
    return "Closes queue rows: " + ", ".join(found) if found else None


def pr_text(goal: str, task: str, t: dict, g: dict, verdicts: tuple, files: int, story=None, video=False,
            builder=None, tester=None, project="umwayi-os", header=None, branch=None, status_umwayi=False,
            story_fallback=False, source_note=False) -> tuple:
    """(title, body) of the draft pull request of one task. Pure. `t` is the task file, `g` the goal file, `verdicts` the tester's
    (number, word) pairs and `files` the number of files changed. Fixed words, ids, counts and the packet's own sentences;
    and, the owner, 2026-12-12, the builder's own story of the change when it wrote a usable one (`story`, the free
    text of its status file, cleaned by `story_of`). Before that every pull request told the same fixed story with the
    same picture. With no usable story the fixed one stands, as before. The body names the builder and the tester of
    the task's own runs (muse try 6, step 17): the task's own roles, else its goal's, unless `builder` or `tester` is
    given (the stamped builder of the newest passed fix try, read by `task_run_names`).
    `project` is the name the project's own files give (umwayi/anyproject.py): where the fixed sentences say
    umwayi-os, another project's name takes its place, and `header` replaces the logo line. Both default to today's
    values for this repository, so the default text stays byte for byte. `branch` is the task branch the record names;
    with none, it is today's `umwayi/` name."""
    p = t["packet"]
    sentence = _clean(p.get("goal", ""), 200)
    checks = [_clean(_last_line(c), 300) for c in p.get("checks", ())]  # G-0474: one check is its last line, no rules line before it
    latest = {}  # Q-0541: one entry for each check, by its latest verdict; a tester that ran again counts once
    for n, v in verdicts or ():
        latest[n] = v
    passed = sum(1 for v in latest.values() if v == "pass")
    try:
        roles = gs.task_roles(g or {}, t or {})
    except (AttributeError, TypeError, ValueError):
        roles = {}
    guide = _clean((g or {}).get("guide") or "(none)", 40)
    builder = _clean(builder or roles.get("builder") or (g or {}).get("builder") or "(none)", 40)
    tester = _clean(tester or roles.get("tester") or (g or {}).get("tester") or "(none)", 40)
    tip = (t.get("tip") or "")[:12]
    spent, budget = int(t.get("spent_uu") or 0), p.get("budget_uu")
    title = _clean(f"{goal} {task}: {sentence}", 120)
    # G-0688b: after the second refusal umwayi tells its fixed story (with one analogy) and says so; a story that is no longer refusable stands
    fallback = bool(story_fallback) and story_refusal(story) is not None and not status_umwayi
    told = None if fallback else story_of(story)
    say = anyproject.say  # say(project, text): another project's name takes the place of umwayi-os
    fixed = [
        say(project, f"umwayi-os built this change itself, as task {task} of goal {goal}. The goal was planned by the guide {guide} and approved "
            "by the owner, or by the panel under the owner's rule, with the budget the owner last chose. The task in one sentence: "
            + sentence),
        "",
        f"The builder {builder} wrote the change in its own git worktree and committed it on the branch of the task. The tester {tester}, "
        f"which did not build it, checked it against the {len(checks)} acceptance checks of the plan and passed {passed} of them. Then "
        f"the guide checked the result against the plan and accepted it. umwayi pushed the branch and opened this pull request as a "
        "draft. The goal loop does not merge it. A running goal loop may mark the pull request ready once, so that CI starts.",
        "",
        "The second helper only measured what the checks name, so a fault outside the checks can still be here.",
        "",
        "What the owner checks by hand: the diff, the checks below, and whether the change is what the goal asked for.",
    ]
    if fallback:
        story = [*fixed, "", STORY_FALLBACK_ANALOGY, "", STORY_FALLBACK_LINE]
    elif told is None:
        story = fixed
    else:
        story = [f"Told by the builder {builder}, an AI helper, about its own change:", "", *told, "",
                 f"How it was made: task {task} of goal {goal}, planned by the guide {guide}. The tester {tester}, which did not "
                 f"build it, passed {passed} of the {len(checks)} acceptance checks, and the guide accepted the result against the plan."]
    script = video_script(sentence, told) if video else None
    closes = closes_line(g, t)
    video_line = ("Video: on. The script is under the story; the clip is made after a slice and is not posted by umwayi." if script
                  else "Video: none, videos are off in units.yaml." if not video
                  else "Video: none, the builder wrote no usable story to make it from." if told is None
                  else "Video: none, a word on screen is not allowed in a video.")
    body = [anyproject.header_for(project, header), "", say(project, "Owner stop: yes. umwayi-os opened this pull request itself. Note for the guide: only the story check in CI reads the Owner stop line; no merge step reads it, and the merge follows the panel rules in docs/panel.md."),
            video_line,
            *([closes] if closes else []),
            "Limits and honesty: the tester and the guide are AI helpers; their pass is not a proof. Cooperative today.", "",
            "## Story", "", *story, "",
            *([*script, ""] if script else []),
            "## How it was built (said plainly)", "",
            say(project, f"By an umwayi-os goal: {goal} {task}, builder {builder}, tester {tester}, guide {guide}. No person edited the code of this "
            "branch. The derived files a goal cannot make (generated maps, the pull request number) may still need a person."), "",
            "## Record", "",
            f"- Branch `{branch if branch is not None else gp.branch_name(goal, task)}`, reviewed tip `{tip}`, {files} files changed.",
            *(["- Flag: the status part was written by umwayi, not the helper."] if status_umwayi else []),
            *([f"- {SOURCE_NOTE_LINE}"] if source_note else []),  # G-0691b
            f"- Spent: {spent} of {budget} UU on this task.",
            f"- The tester's verdicts: {passed} of {len(checks)} pass.",
            *[f"- Check {i}: {c}" for i, c in enumerate(checks, 1)],
            "", "- [ ] The owner read the diff (umwayi cannot tick this)", "",
            say(project, f"Built-by: umwayi-os goal {goal} task {task}")]
    return title, "\n".join(body) + "\n"


def event_kind_used(root, goal: str, task: str, kind: str) -> bool:
    """G-0691b: True when the task's event log holds an event of `kind`. Reads only; any doubt is False."""
    try:
        events, _skipped = goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))
        return any(isinstance(e, dict) and e.get("kind") == kind for e in events)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, UmwayiError):
        return False


def story_fallback_used(root, goal: str, task: str) -> bool:
    """G-0688b: True when the task's event log holds the flag that umwayi told its fixed story after two refusals. Reads only; any doubt is False."""
    return event_kind_used(root, goal, task, goallog.STORY_FALLBACK_KIND)


def source_note_used(root, goal: str, task: str) -> bool:
    """G-0691b: True when the task's event log holds the note that a report with no research id was accepted after the refusals."""
    return event_kind_used(root, goal, task, goallog.SOURCE_NOTE_KIND)


def status_by_umwayi(root, goal: str, task: str) -> bool:
    """G-0592: True when the task's event log holds the flag that umwayi wrote its status part. Reads only; any doubt is False."""
    try:
        events, _skipped = goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))
        return any(isinstance(e, dict) and e.get("kind") == goallog.STATUS_BY_UMWAYI_KIND for e in events)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, UmwayiError):
        return False


def _branch_re(prefix="umwayi/"):
    """The task branch pattern for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"g-[a-z]?[0-9]{4,6}-t-[0-9]{2}")


def create_argv(gh: str, repo: str, branch: str, title: str, body_file: str, base="main",
                prefix="umwayi/") -> list:
    """The argument list of the draft pull request. Pure. A shape outside its pattern is a ValueError. With a base,
    the pull request opens against the project's own line instead of `main`; with a prefix, the branch is checked
    against that prefix instead of `umwayi/`."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        raise ValueError("bad repo")
    if not anyproject.valid_default_branch(base):
        raise ValueError("bad base")
    if not anyproject.valid_branch_prefix(prefix):
        raise ValueError("bad prefix")
    if branch == base or not branch.startswith(prefix + "g-"):
        raise ValueError("bad branch")
    return [gh, "pr", "create", "--draft", "--repo", repo, "--base", base, "--head", branch, "--title", title,
            "--body-file", body_file]


def _gh(argv: list) -> tuple:
    """The one way this module starts gh: no shell, an allow list of environment names, 60 seconds. A test replaces it."""
    env = {k: os.environ[k] for k in _GH_ENV if k in os.environ}
    global LAST_WHY, LAST_LINE
    LAST_WHY = LAST_LINE = ""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=GH_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        LAST_WHY = "timeout"
        return 1, b""
    except OSError:
        LAST_WHY = "no_gh"
        return 1, b""
    if p.returncode != 0:
        LAST_WHY = why_word(p.stderr)
        LAST_LINE = ghwhy.last_line(p.stderr)
    return p.returncode, p.stdout


LAST_LINE = ""  # G-0593: the redacted last line of stderr of the last failed `_gh` call
LAST_WHY = ""  # G-0508: the fixed word for why the last `_gh` call failed ("" when it did not)


why_word = ghwhy.why_word  # G-0529: the table of words is `umwayi/ghwhy.py`, shared with `umwayi/goalci.py`


def list_argv(gh: str, repo: str) -> list:
    """The argument list that asks GitHub for the open pull requests of the repo. Pure. Reads only."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        raise ValueError("bad repo")
    return [gh, "pr", "list", "--repo", repo, "--state", "open", "--json", "number,headRefName", "--limit", "20"]


def open_numbers(repo: str, prefix="umwayi/", host="github"):
    """The numbers of the open pull requests that hold umwayi-os's slot, sorted, or None when it cannot be told (no gh, an error, an
    answer that is not a list of numbers). One pull request of umwayi-os at a time, and one from outside beside it (owner, 2026-12-11):
    a pull request whose head branch does not start with the prefix is outside and does not count. One with no readable head counts.
    With `host: none` no call runs and the answer is None, as when GitHub cannot be reached."""
    if host == "none":
        return None
    kept = _MEMO.get(repo) if _MEMO is not None else None
    if kept is not None:
        return list(kept)
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(list_argv(gh, repo))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list) or not all(isinstance(d, dict) and isinstance(d.get("number"), int) for d in data):
        return None
    found = sorted(d["number"] for d in data if not _outside(d.get("headRefName"), prefix))
    if _MEMO is not None:
        _MEMO[repo] = tuple(found)
    return found


def open_split(repo: str, prefix="umwayi/", host="github"):
    """One fresh answer of GitHub, never from the memo, as two sorted lists: (the numbers `open_numbers` gives, the
    numbers of the open pull requests from outside), or None when it cannot be told. It decides whether a pull request
    may be opened. The owner, 2026-12-14: one pull request at a time, the outside builder's and umwayi's together. The
    repair steps (CI, conflict, ready) still look only at umwayi's own (`open_numbers`): an outside one is not theirs
    to repair. With a prefix, that prefix tells ours from outside instead of `umwayi/`. With `host: none` no call
    runs and the answer is None."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(list_argv(gh, repo))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list) or not all(isinstance(d, dict) and isinstance(d.get("number"), int)
                                             and not isinstance(d.get("number"), bool) for d in data):
        return None
    return (sorted(d["number"] for d in data if not _outside(d.get("headRefName"), prefix)),
            sorted(d["number"] for d in data if _outside(d.get("headRefName"), prefix)))


# Q-0376: one pass of the goal loop asked GitHub for the same list four or five times, in the steps that only read
# (ready, the conflict step, the CI step, the start gate). Between `memo_start` and `memo_end` the first answer that
# could be read is used again. The loop starts it only AFTER its publish step and ends it before a task runs, and no
# publish path is inside it, so the answer that decides whether a pull request may be opened is always a fresh one.
_MEMO = None


def memo_start():
    global _MEMO
    _MEMO = {}


def memo_end():
    global _MEMO
    _MEMO = None


# Q-0355 (the owner, 2026-12-13): more than one pull request of umwayi may be open, one for a goal. A merge queue holds
# several entries, each against main, and an entry that fails holds back only itself. `open_pull_requests` in
# umwayi.json says how many (1 to 4). Without it the number is 1, the rule of 2026-12-08, and nothing here changes.
_GOAL_HEAD = re.compile(r"umwayi/(g-[a-z]?[0-9]{4})(?:-t-[0-9]{2})?")


def open_limit(root) -> int:
    """How many pull requests of umwayi may be open at once. A config that cannot be read is 1: the old rule."""
    from umwayi import config
    try:
        n = config.load_config(root).open_pull_requests
    except UmwayiError:
        return 1
    return n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 4 else 1


def open_heads(repo: str, prefix="umwayi/", host="github"):
    """As `open_numbers`, with the head branch of each: a sorted list of (number, head or None), or None. With a
    prefix, that prefix tells ours from outside instead of `umwayi/`. With `host: none` no call runs and the
    answer is None."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(list_argv(gh, repo))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list) or not all(isinstance(d, dict) and isinstance(d.get("number"), int) for d in data):
        return None
    return sorted((d["number"], d.get("headRefName") if isinstance(d.get("headRefName"), str) else None)
                  for d in data if not _outside(d.get("headRefName"), prefix))


def goal_of_head(head, prefix="umwayi/"):
    """`G-0179` for the head branch `umwayi/g-0179-t-02` or `umwayi/g-0179`, else None. With a prefix, that prefix
    is read instead of `umwayi/`."""
    rx = re.compile(re.escape(prefix) + r"(g-[a-z]?[0-9]{4})(?:-t-[0-9]{2})?")
    m = rx.fullmatch(head) if isinstance(head, str) else None
    return m.group(1).upper() if m else None


def task_of_head(head, prefix="umwayi/"):
    """`T-02` for the head branch `umwayi/g-0179-t-02`, None for the goal
    branch `umwayi/g-0179` (the goal's pull request has no single task), else
    None. Reads only; the widths match `goal_of_head`. With a prefix, that
    prefix is read instead of `umwayi/`."""
    rx = re.compile(re.escape(prefix) + r"g-[a-z]?[0-9]{4}-t-([0-9]{2})")
    m = rx.fullmatch(head) if isinstance(head, str) else None
    return ("T-" + m.group(1)) if m else None


def split_by_open_pr(root, found, heads):
    """N39 (shared by `goal._in_review` and `roleseats.standby_need`): (kept, dropped) of the (goal, task) pairs in `found`, by one open list `heads`
    (from `open_heads`). A pair is kept when the number recorded for it is open, when an open head is its goal branch or its own task branch, or
    when the logbook cannot be read. `heads` None (the list could not be read) keeps every pair. Reads the logbook only. Never raises."""
    if heads is None:
        return list(found), []
    try:
        numbers = {n for n, _h in heads}
        kept, dropped = [], []
        for g, t in found:
            own, ok = own_number_read(root, g, t)
            if not ok or own in numbers or any(goal_of_head(h) == g.upper() and task_of_head(h) in (None, t) for _n, h in heads):
                kept.append((g, t))
            else:
                dropped.append((g, t))
        return kept, dropped
    except Exception:  # noqa: BLE001  a doubt keeps the count
        return list(found), []


def slot(root, repo: str, goal: str, own=(), busy=None, outside=()):
    """May `goal` open a pull request now? (True, None, None), or (False, the number that holds it back, `goal` or
    `limit`), or (None, None, None) when the open pull requests cannot be read. `own`: numbers that do not count (the
    task's own pull request). With a limit of 1 any other open pull request holds it back, as before. With more, a pull
    request of the same goal does (its tasks are stacked, the first goes first), one whose head names no goal counts
    for every goal, and so does a full count. `outside`: the open pull requests from outside (`open_split`). Each
    takes one place of the limit, so with a limit of 1 one of them holds every goal back (the word `outside`)."""
    outside = [n for n in outside or () if n not in own]
    if busy is None:
        memo_end()  # Q-0376: the answer that lets a pull request be opened is never one read earlier in the pass
    limit = open_limit(root)
    prefix = anyproject.branch_prefix(root)
    host = anyproject.host(root)
    if (prefix, host) == (anyproject.DEFAULT_BRANCH_PREFIX, "github"):
        ours, theirs = open_numbers, open_heads  # today's call shape, which the tests replace
    else:
        ours = partial(open_numbers, prefix=prefix, host=host)
        theirs = partial(open_heads, prefix=prefix, host=host)
    if limit <= 1:  # `busy`: the list the caller has read already, so GitHub is not asked twice
        busy = ours(repo) if busy is None else busy
        if busy is None:
            return None, None, None
        others = [n for n in busy if n not in own]
        if others:
            return False, others[0], "limit"
        return (False, outside[0], "outside") if outside else (True, None, None)
    heads = theirs(repo)
    if heads is None:
        return None, None, None
    others = [(n, h) for n, h in heads if n not in own]
    same = [n for n, h in others if goal_of_head(h, prefix) in (goal, None)]
    if same:
        return False, same[0], "goal"
    if len(others) >= limit:
        return False, others[0][0], "limit"
    if outside and len(others) + len(outside) >= limit:
        return False, outside[0], "outside"
    return True, None, None


def slot_words(root) -> str:
    n = open_limit(root)
    return "umwayi-os opens one pull request at a time" if n <= 1 else \
        f"umwayi-os keeps at most {n} pull requests open, one for a goal"


def _outside(head, prefix="umwayi/") -> bool:
    """True when `head` is not one of our own branches: it does not start with the prefix. Pure."""
    return isinstance(head, str) and bool(head) and not head.startswith(prefix)


_OWNER_VOTE = re.compile(r"; result owner( \(|$)")


def panel_gave_to_owner(root, number) -> bool:
    """G-0639: True when the newest panel vote on pull request `number` in the logbook has the result owner: the panel handed the
    pull request to the owner, who is told once. A start is not held back for it (a merge queue takes an entry that waits for a
    person out of the line and lets the rest go on), and no `pull request is open` notice follows the owner notice. A logbook
    that cannot be read says False."""
    try:
        entries = logbook.read_checked(root)
    except (UmwayiError, OSError):
        return False
    head = f"Panel vote on pull request #{number}:"
    newest = None
    for e in entries:
        if e.added.startswith(head):
            newest = e
    return newest is not None and _OWNER_VOTE.search(newest.added) is not None


def own_number(root, goal: str, task: str):
    """The number of the pull request that the logbook records for this task (the latest one), or None. Reads only. It was opened
    by `open_draft`, or found open by the goal loop (`record_found`, "asked for: 0").
    A task that has one is published again only after a fix, so its new tip goes to that same pull request (G-0056)."""
    return own_number_read(root, goal, task)[0]


def own_number_read(root, goal: str, task: str):
    """G-0635: (the number as `own_number`, whether the logbook could be read). A number of None with False means the
    logbook was busy or broken, not that no pull request was opened."""
    want = f"Goal {goal} task {task}: draft pull request attempt ended"
    try:
        entries = logbook.read_checked(root)
    except (UmwayiError, OSError):
        return None, False
    found = None
    for e in entries:
        if e.source == SOURCE and e.added == want:
            m = re.fullmatch(r"Pull requests asked for: [01]\. Opened as a draft: 1, number ([0-9]{1,7})\.", e.checked)
            if m:
                found = int(m.group(1))
    return found, True


def view_argv(gh: str, repo: str, number: int) -> list:
    """The argument list that asks GitHub for the state of one pull request. Pure. Reads only."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        raise ValueError("bad repo")
    if not (isinstance(number, int) and not isinstance(number, bool) and number > 0):
        raise ValueError("bad number")
    return [gh, "pr", "view", str(number), "--repo", repo, "--json", "state"]


def pr_state(repo: str, number: int, host="github"):
    """`OPEN`, `CLOSED` or `MERGED` for one pull request, or None when it cannot be told. With `host: none` no
    call runs."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(view_argv(gh, repo, number))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    state = data.get("state") if isinstance(data, dict) else None
    return state if state in ("OPEN", "CLOSED", "MERGED") else None


def mergeable_argv(gh: str, repo: str, number: int) -> list:
    """The argument list that asks GitHub whether one pull request conflicts with its base. Pure. Reads only."""
    return [*view_argv(gh, repo, number)[:-1], "state,headRefName,headRefOid,mergeable"]


def merge_answer(repo: str, number: int, branch: str, host="github") -> tuple:
    """(word, head) of what GitHub says about merging one pull request. The word is `conflicting`, `mergeable`, `unknown`
    (GitHub has not worked it out yet), `elsewhere` (not open, or its head is not `branch`) or `unreadable`. The head is None
    for `elsewhere` and `unreadable`. Only `conflicting` lets the goal loop touch the pull request. Reads only. With
    `host: none` no call runs and the answer is `unreadable`."""
    if host == "none":
        return "unreadable", None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return "unreadable", None
    try:
        code, out = _gh(mergeable_argv(gh, repo, number))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return "unreadable", None
    if not isinstance(data, dict):
        return "unreadable", None
    if data.get("state") != "OPEN" or data.get("headRefName") != branch:
        return "elsewhere", None
    head, word = data.get("headRefOid"), data.get("mergeable")
    if not (isinstance(head, str) and _TIP.fullmatch(head)) or word not in ("CONFLICTING", "MERGEABLE", "UNKNOWN"):
        return "unreadable", None
    return word.lower(), head


def reopen_argv(gh: str, repo: str, number: int) -> list:
    """The argument list that reopens a closed pull request. Pure. It has no merge word and no ready word."""
    view_argv(gh, repo, number)  # the same shape checks
    return [gh, "pr", "reopen", str(number), "--repo", repo]


def reopen(root, goal: str, task: str, repo: str, number: int, *, when: str) -> str:
    """Reopen the closed pull request of a task whose fixed branch was just pushed. It opens no new pull request. Returns one word:
    `reopened`; nothing ran: `kill`, `name`, `state`, `local`, `no`, `ask`, `unlogged`, `gh`; it ran: `failed`, `unrecorded`.
    With `host: none` nothing runs and the fixed line says the owner opens the pull request by hand."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo) and isinstance(number, int) and number > 0):
        return "name"
    refused = _host_refuses(root)
    if refused is not None:
        return refused
    from umwayi import goalgit as gg
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
    try:
        act = goalpublish.action(goal, task, repo, branch)
        view = gs.view(root).get(goal)
    except (goalpublish.PublishRefused, UmwayiError):
        return "state"
    tv = view.tasks.get(task) if view is not None and not view.stopped else None
    if tv is None or tv.state != "in review" or tv.branch != branch:
        return "state"
    if not _origin_on_github(root, repo):
        return "local"
    answer = goalpublish.decide(root, act, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return "gh"
    if not _log(root, when, goal, task, "pull request reopen attempt starts", "Pull requests to reopen: 1.", "None was reopened yet."):
        return "unlogged"
    ran, done = 0, 0
    try:
        if not kill.stopped(kill.state(root)):
            ran = 1
            done = 1 if _gh(reopen_argv(gh, repo, number))[0] == 0 else 0
    finally:
        recorded = _log(root, when, goal, task, "pull request reopen attempt ended",
                        f"Pull requests asked to reopen: {ran}. Reopened: {done}, number {number}.",
                        "Nothing was merged and nothing was marked ready.")
    if not ran:
        return "kill"
    if not recorded:
        return "unrecorded"
    return "reopened" if done else "failed"


def draft_argv(gh: str, repo: str, number: int) -> list:
    """The argument list that asks GitHub whether one pull request is a draft and how its checks stand. Pure. Reads only."""
    return [*view_argv(gh, repo, number)[:-1], "state,isDraft,headRefName,statusCheckRollup"]


def ready_argv(gh: str, repo: str, number: int) -> list:
    """The argument list that marks one draft pull request ready. Pure. It has no merge word."""
    view_argv(gh, repo, number)  # the same shape checks
    return [gh, "pr", "ready", str(number), "--repo", repo]


def _finished(check) -> bool:
    """True for a check that is over: a completed check run (skipped too) or a commit status with a result."""
    if not isinstance(check, dict):
        return False
    if check.get("__typename") == "CheckRun":
        return check.get("status") == "COMPLETED"
    return check.get("__typename") == "StatusContext" and check.get("state") in ("SUCCESS", "FAILURE", "ERROR")


def draft_view(repo: str, number: int, host="github"):
    """The one read of a pull request that the ready step needs: the dict GitHub gives for `state,isDraft,headRefName,statusCheckRollup`, or None
    when no answer of that shape could be read. Reads only (N30, Q-1929: a poll reads once and passes the view to `is_draft` and `idle_draft`)."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(draft_argv(gh, repo, number))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def idle_draft(repo: str, number: int, branch: str, host="github", view=None) -> bool:
    """True only when GitHub says the pull request is an open draft on `branch` with no check queued or running. No answer or
    an answer of another shape is False. With `host: none` no call runs and the answer is False. `view` is an answer already read
    by `draft_view`: with it no call runs."""
    data = view if isinstance(view, dict) else draft_view(repo, number, host)
    if data is None:
        return False
    if not (data.get("state") == "OPEN" and data.get("isDraft") is True and data.get("headRefName") == branch):
        return False
    checks = data.get("statusCheckRollup")
    return isinstance(checks, list) and all(_finished(c) for c in checks)


def is_draft(repo: str, number: int, branch: str, host="github", view=None):
    """True when GitHub says the pull request is an open draft on `branch` (its checks may still run), False when it is open and not a
    draft, or is not open or has another head, None when no answer could be read. Reads only (N29, E56-12: the end of a slice marks a
    draft ready only while it is one). `view` is an answer already read by `draft_view`: with it no call runs."""
    data = view if isinstance(view, dict) else draft_view(repo, number, host)
    if data is None:
        return None
    return data.get("state") == "OPEN" and data.get("isDraft") is True and data.get("headRefName") == branch


def _ready_what(goal: str, task: str, end: str) -> str:
    return f"Goal {goal} task {task}: pull request ready attempt {end}"


def ready_tried(root, goal: str, task: str, number: int) -> bool:
    """True when the logbook says `gh pr ready` was already tried for this pull request, or when it cannot be read."""
    try:
        entries = logbook.read_checked(root)
    except (UmwayiError, OSError):
        return True
    want = (_ready_what(goal, task, "starts"), f"Pull requests to mark ready: 1, number {number}.")
    return any(e.source == SOURCE and (e.added, e.checked) == want for e in entries)


def _wait_what(goal: str, task: str) -> str:
    return f"Goal {goal} task {task}: pull request ready wait gave up"


def ready_waited(root, goal: str, task: str, number: int) -> bool:
    """N30 (Q-1928): True when the logbook says the slice end already waited for the draft runs of this pull request and gave up. Said once; a
    later slice end tries once more without waiting. False when it cannot be read."""
    try:
        entries = logbook.read_checked(root)
    except (UmwayiError, OSError):
        return False
    want = (_wait_what(goal, task), f"Pull requests waited for: 1, number {number}.")
    return any(e.source == SOURCE and (e.added, e.checked) == want for e in entries)


def note_wait_gave_up(root, goal: str, task: str, number: int, *, when: str) -> bool:
    """N30 (Q-1928): record that the wait for the draft runs of this pull request ended with no result. True when the entry was written."""
    return _log(root, when, goal, task, "pull request ready wait gave up", f"Pull requests waited for: 1, number {number}.",
                "Its draft runs did not end in the wait.")


def mark_ready(root, goal: str, task: str, repo: str, number: int, *, when: str, pr_view=None) -> str:
    """Mark the draft pull request of a task in review ready, once. It never merges. Returns one word: `marked`; nothing ran:
    `kill`, `name`, `state`, `local`, `tried`, `waits` (not an open draft with finished checks, or no readable answer), `no`,
    `ask`, `unlogged`, `gh`; it ran: `failed`, `unrecorded`. A busy goal lock raises `GoalLockBusy` and nothing ran.
    With `host: none` nothing runs and the fixed line says the owner opens the pull request by hand."""
    if kill.stopped(kill.state(root)):
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo) and type(number) is int and number > 0):
        return "name"
    refused = _host_refuses(root)
    if refused is not None:
        return refused
    from umwayi import goalgit as gg
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
    try:
        act = goalpublish.action(goal, task, repo, branch)
        view = gs.view(root).get(goal)
    except (goalpublish.PublishRefused, UmwayiError):
        return "state"
    tv = view.tasks.get(task) if view is not None and not view.stopped else None
    if tv is None or tv.state != "in review" or tv.branch != branch:
        return "state"
    if not _origin_on_github(root, repo):
        return "local"
    if ready_tried(root, goal, task, number):
        return "tried"
    if not idle_draft(repo, number, branch, view=pr_view):
        return "waits"
    answer = goalpublish.decide(root, act, when, kill_state=kill.state(root))
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return "gh"
    with gs.lock(root):  # so two loops cannot both pass the look above
        if ready_tried(root, goal, task, number):
            return "tried"
        if not _log(root, when, goal, task, "pull request ready attempt starts", f"Pull requests to mark ready: 1, number {number}.",
                    "None was marked ready yet."):
            return "unlogged"
    ran, done = 0, 0
    try:
        if not kill.stopped(kill.state(root)):
            ran = 1
            done = 1 if _gh(ready_argv(gh, repo, number))[0] == 0 else 0
    finally:
        recorded = _log(root, when, goal, task, "pull request ready attempt ended",
                        f"Pull requests asked to be marked ready: {ran}. Marked ready: {done}, number {number}.",
                        "Nothing was merged.")
    if not ran:
        return "kill"
    if not recorded:
        return "unrecorded"
    return "marked" if done else "failed"


def merged_argv(gh: str, repo: str, branch: str, prefix="umwayi/") -> list:
    """The argument list that asks GitHub for the merged pull requests whose head is one task branch. Pure. Reads only: it is
    `gh pr list --state merged --head BRANCH` and nothing else. With a prefix, the branch is checked against that
    prefix instead of `umwayi/`."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        raise ValueError("bad repo")
    if not (isinstance(branch, str) and _branch_re(prefix).fullmatch(branch)):
        raise ValueError("bad branch")
    return [gh, "pr", "list", "--repo", repo, "--state", "merged", "--head", branch, "--json", "number,headRefName,mergeCommit",
            "--limit", "5"]


def merged_prs(repo: str, branch: str, host="github"):
    """The merged pull requests of one task branch as a sorted list of (number, merge commit), or None when it cannot be told (no gh,
    an error, an answer of another shape). The merge commit is None when GitHub gives none of 40 or 64 hex characters. A pull request
    whose head is another branch is an answer of another shape, so it is None too. With `host: none` no call runs."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(merged_argv(gh, repo, branch))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list):
        return None
    found = []
    for d in data:
        if not (isinstance(d, dict) and isinstance(d.get("number"), int) and not isinstance(d.get("number"), bool)
                and d.get("headRefName") == branch):
            return None
        mc = d.get("mergeCommit")
        oid = mc.get("oid") if isinstance(mc, dict) else None
        found.append((d["number"], oid if isinstance(oid, str) and _TIP.fullmatch(oid) else None))
    return sorted(found)


def branch_open_argv(gh: str, repo: str, branch: str, prefix="umwayi/") -> list:
    """The argument list that asks GitHub for the open pull requests whose head is one task branch. Pure. Reads only."""
    merged_argv(gh, repo, branch, prefix)  # the same shape checks
    return [gh, "pr", "list", "--repo", repo, "--state", "open", "--head", branch, "--json", "number,headRefName,isCrossRepository",
            "--limit", "5"]


def branch_open_numbers(repo: str, branch: str, host="github"):
    """The numbers of the open pull requests of one task branch, sorted, or None when it cannot be told (no gh, an error, an answer of
    another shape). A pull request from a fork is left out. `gh pr create` can open one and still not report it, so a failed open is
    checked here before it is reported. With `host: none` no call runs."""
    data = _branch_open(repo, branch, host)
    return None if data is None else sorted(d["number"] for d in data if not d.get("isCrossRepository"))


def adoptable_number(repo: str, branch: str, host="github"):
    """The number of the one open pull request of a task branch that is not from a fork, or None: none, more than one, or an
    answer that cannot be read. Stricter than `branch_open_numbers`, because the number is written down: each pull request
    must say whether it is from a fork. With `host: none` no call runs."""
    data = _branch_open(repo, branch, host)
    if data is None or not all(type(d.get("isCrossRepository")) is bool and d["number"] < 10_000_000 for d in data):
        return None
    own = [d["number"] for d in data if not d["isCrossRepository"]]
    return own[0] if len(own) == 1 else None


def record_found(root, goal: str, task: str, number: int, *, when: str) -> bool:
    """Write the publish record of an open pull request that umwayi has no record of. It has the shape of the second entry of
    `open_draft`, which is what the readers of a publish record know, with "asked for: 0". False when it was not written."""
    return _log(root, when, goal, task, "draft pull request attempt ended",
                f"Pull requests asked for: 0. Opened as a draft: 1, number {number}.",
                "umwayi found this pull request open on the task branch. It opened, pushed, merged and marked ready nothing.")


def _branch_open(repo: str, branch: str, host="github"):
    """GitHub's list of the open pull requests of one task branch, each with a number and that head, or None.
    With `host: none` no call runs."""
    if host == "none":
        return None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return None
    try:
        code, out = _gh(branch_open_argv(gh, repo, branch))
        data = json.loads(out.decode("utf-8")) if code == 0 else None
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, list) or not all(
            isinstance(d, dict) and type(d.get("number")) is int and d["number"] > 0 and d.get("headRefName") == branch for d in data):
        return None
    return data


def _number(out: bytes, repo: str):
    """The pull request number from gh's answer, which is its URL. None if the answer is not that URL."""
    try:
        text = out.decode("utf-8").strip().splitlines()[-1]
    except (UnicodeDecodeError, IndexError):
        return None
    m = re.fullmatch(r"https://github\.com/" + re.escape(repo) + r"/pull/([0-9]{1,7})", text)
    return int(m.group(1)) if m else None


def _log(root, when, goal, task, what, counts, not_done) -> bool:
    try:
        logbook.append(root, logbook.Entry(when, SOURCE, f"Goal {goal} task {task}: {what}", counts, not_done))
    except (UmwayiError, OSError):
        return False
    return True


def _origin_on_github(root, repo: str) -> bool:
    """True only if the remote has one push URL and it is this repo on GitHub. A bare repo on this computer (as in the tests) is False,
    so no test and no local remote ever reaches GitHub. The remote is the project's own, or `origin`."""
    from umwayi import goalgit as gg
    try:
        remote = anyproject.remote(root)
        code, out = goalpush._git([*goalpush._PREFIX, gg.real_root(root), "remote", "get-url", "--push", "--all",
                                   remote])
        lines = out.decode("utf-8").split("\n") if code == 0 else []
    except (gg.GitError, UnicodeDecodeError, UmwayiError):
        return False
    if len(lines) != 2 or lines[1]:
        return False
    return any(lines[0] in (h + repo, h + repo + ".git") for h in goalpush._GITHUB)


def open_draft(root, goal: str, task: str, repo: str, *, when: str, verdicts=(), files: int = 0) -> tuple:
    """Open the draft pull request of one pushed task branch. Returns (word, number). Only `opened` has a number.

    Nothing was opened: `kill`, `name`, `state`, `local` (origin is not GitHub), `no`, `ask`, `unlogged`, `gh` (no gh on the PATH).
    It ran: `failed`, `unrecorded`. With `host: none` nothing runs and the fixed line says the owner opens the pull
    request by hand."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill", None
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo)):
        return "name", None
    refused = _host_refuses(root)
    if refused is not None:
        return refused, None
    from umwayi import goalgit as gg
    prefix = anyproject.branch_prefix(root)
    branch = gg.task_branch(goal, task, prefix)
    try:
        act = goalpublish.action(goal, task, repo, branch)
        view = gs.view(root).get(goal)
    except (goalpublish.PublishRefused, UmwayiError):
        return "state", None
    tv = view.tasks.get(task) if view is not None and not view.stopped else None
    if tv is None or tv.state != "in review" or tv.branch != branch:
        return "state", None
    if not _origin_on_github(root, repo):
        return "local", None
    answer = goalpublish.decide(root, act, when, kill_state=switch)
    if answer != "yes":
        return (answer if answer in ("no", "unlogged") else "ask"), None
    gh = shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return "gh", None
    try:
        made = task_run_names(root, goal, task, gs.read_goal(root, goal), gs.read_task(root, goal, task))
        mark = anyproject.brand(root)  # the project's own files name the pull request, not this repository
        title, body = pr_text(goal, task, gs.read_task(root, goal, task), gs.read_goal(root, goal), tuple(verdicts), int(files),
                              story=builder_story(root, goal, task), video=video_word(root, when) == "within_cap",
                              builder=made[0], tester=made[1],
                              project=mark["name"], header=mark["header"], branch=branch,
                              status_umwayi=status_by_umwayi(root, goal, task),
                              story_fallback=story_fallback_used(root, goal, task), source_note=source_note_used(root, goal, task))
    except (UmwayiError, KeyError, TypeError, ValueError):
        return "state", None
    told = builder_story(root, goal, task)
    # a fixed part by umwayi or the fallback is not the builder's story: nothing to refuse (G-0688b)
    advice = None if status_by_umwayi(root, goal, task) or story_fallback_used(root, goal, task) \
        else story_refusal(told) or story_advice(told)
    if advice:
        print(advice)  # the build refuses it before review (`scope_check`); here it only says so, for a task built earlier
    if not _log(root, when, goal, task, "draft pull request attempt starts", "Pull requests to open: 1.", "None was opened yet."):
        return "unlogged", None
    number, ran = None, 0
    with tempfile.TemporaryDirectory(prefix="umwayi-pr-") as d:
        path = os.path.join(d, "body.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        try:
            if not kill.stopped(kill.state(root)):
                ran = 1
                code, out = _gh(create_argv(gh, repo, branch, title, path, anyproject.default_branch(root), prefix))
                number = _number(out, repo) if code == 0 else None
        finally:
            recorded = _log(root, when, goal, task, "draft pull request attempt ended",
                            f"Pull requests asked for: {ran}. Opened as a draft: {1 if number else 0}"
                            + (f", number {number}." if number else "."),
                            "Nothing was merged and nothing was marked ready.")
    if not ran:
        return "kill", None
    if not recorded:
        return "unrecorded", number
    return (OPENED, number) if number else ("failed", None)
