section: Helpers
title: The builder hand over is tested with fixture files only; it has never run on Modal or with a real usage limit (G-0335)
number: 542

These are facts of the code of this change. No slice ran with it on Modal.

The hand over text (`umwayi/handover.py`) reads the notes and the code map slice that the scribe writes under `.umwayi/handover/<goal>-<task>/`; until the scribe runs, a swapped builder gets `no notes were kept` and only the diff and the task. The diff is read from the builder's worktree since BASE. After a usage limit the loop goes on in the worktree the first helper left (G-0256, `kept_tree` in `umwayi/goalrun.py`), so the new helper's diff holds the first helper's files; the diff part says `no diff` only when no worktree was kept. This is read from the code, not shown by a real run (Q-0928). The usage limit line is read by `usagepause.seen`; a helper that stops without printing it is not swapped. The size of the text is capped at 64 KiB; a helper with a smaller context window may not use all of it.
