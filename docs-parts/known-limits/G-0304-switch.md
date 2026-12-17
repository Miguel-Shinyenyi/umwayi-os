section: Agent routes
title: What the helper seats and the swap do not cover
number: 512

- `umwayi/routeswitch.py` is pure data and file code. Nothing calls it yet: the goal supervisor and the driver do not seat helpers through it, so no run is swapped today. Wiring it in is a later pull request and an owner stop.
- Three helpers sit at once: Claude Code in seat 0 and two rotating seats. Claude Code is never swapped out, even when its own limit is reached; then the run simply fails as it does today.
- The pool is OpenCode, Muse, and any route that has the owner's `accept NAME` line and a recorded probe that ran. The order is fixed: OpenCode, Muse, then the routes in sorted order. Nothing weighs quality, speed or price.
- Any non-zero exit of a rotating helper counts as a limit, as the owner ordered for an unknown message, so a helper that failed for another reason (a bad flag, a sign in lost) is also swapped out for an hour. The switch line says `known` or `unknown` in the record, not in the printed line.
- A helper stays out for one hour after a limit (`DEFAULT_RESET_S`). The real reset rule of each CLI is unverified, so this is a guess, not a fact.
- A routes file that cannot be read, has the wrong shape, or is over 64 KiB leaves only Claude Code, and the file is not overwritten.
- Only the last 50 switches are kept. The user and the project admin each give one answer per switch; the answer changes nothing by itself, the caller decides what an answer means.
- The hand-over passes the previous helper's notes file (`.umwayi/handover/<task>.md`, at most 8 KiB, refused whole when it holds a key shaped string) and the code map slice of the task's files. A key shape is found by a fixed list of shapes and can miss a new kind of key. A start-over is a fresh path name; nothing creates or deletes that folder here.
