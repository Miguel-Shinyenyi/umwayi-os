section: Users and user accounts
title: Stories, videos and the project bible
number: 504

Part 6 of the users and user accounts module is pure code in `umwayi/accountstory.py`, behind the design in [the accounts design](accounts-design.md). Each task keeps the builder's story where the repo already keeps it, and the project bible is built from the stories alone with fixed code: no model call, no network, no clock. There is no linked tool, no report, no web app, and no page yet. Those are parts 7 to 11 of the design.

- `story` returns one task's goal, task, title, text and video flag. The story is the free text of the builder's status part `docs-parts/status-log/<goal>-<task>.md`, read with `goaldocs.read_status_part`; the video flag is true only when the clip `videos/pr-<number>.mp4` the part's `pr` header names exists. The text is capped at 8 KiB with a fixed cut marker.
- A missing story returns None. A corrupt or oversize record (a part file over 64 KiB, a file that does not parse, a link at the part's or clip's place, or a task that cannot be read) fails closed with the part 1 fixed line.
- `stories` lists the tasks that hold a story, newest first, each with the same fields minus the text plus a first line (at most 160 chars), at most `limit` (default 100). Unreadable entries are skipped, like the part 5 board, never crashed on.
- `bible` returns the deterministic project bible text: why the project exists (the first sentence of the main goal text from part 3 `current_goal`), what was built (one line per merged task story: title and its first sentence, in task order), problems solved (the story sentences that start with a cue word from a fixed list, at most 12 lines, in order), and still open (tasks not merged, titles only). Sorting by goal and task before writing keeps the same stories on the same bytes, and no timestamps sit inside.
- Isolation follows part 1 through `accountprojects.project_root`: a user reads only their own projects, an admin read is audited and visible to that user, and another user's pid, a path trick, or a symlink out of the work folder is refused with the part 1 fixed lines.
