section: Helpers
title: The builder hand over is tested with fixture files only; it has never run on Modal and a fresh worktree carries no earlier diff (G-0335)
number: 539

These are facts of the code of this change. No slice ran with it on Modal.

The hand over text (`umwayi/handover.py`) reads the notes and the code map slice that the scribe writes under `.umwayi/handover/<task-id>/`; until the scribe runs, a swapped builder gets `no notes were kept` and only the diff and the task. The diff is read from the builder's worktree since BASE: a swapped builder works in the worktree the loop makes for it, so unless that worktree is a kept one it holds none of the first helper's uncommitted files, and the diff part says so. The usage limit line is read by `usagepause.seen`; a helper that stops without printing it is not swapped. The size of the text is capped at 64 KiB; a helper with a smaller context window may not use all of it.
