section: Shadow mode, try 3
title: Three faults that kept a task from the queue to a merged pull request with no person stepping in
number: 441

This try fixed three faults seen live on 2026-12-14, and `tests/test_muse_try_03.py` proves each. No older test was changed except where an old test pinned the old behaviour: two assertions that the merge tool runs as `python -m tools.merge_main` in the worktree, the fake `auto_publish` stand-ins of the loop tests, and the merge doubles of the publish suites now run through the new seams.

- Q-0542: a task branch cut before the merge-tool fix ran its own old copy and stopped on the `number:` line again. Every task-worktree merge (the tester merge, `goal publish`, the merge of an open pull request) now runs the copy of the root that umwayi itself runs from, with the task's worktree as the folder it works in. The tool still finds its work tree from the current folder, and its regenerate and verify commands still run the worktree's own code. The argument list stays fixed: no word of a packet, a goal or a helper is in it.
- Q-0543: a task in review whose publish said the merge of main conflicts went straight to the owner at every pass. Before the owner is asked, the loop now starts one fix try of the task on its own branch, whose prompt says that the merge of main conflicts and names the conflicted paths, as it already does for a conflicting open pull request (`main_merge` events with the result `try`). Once for a task and tip; after that, the owner is asked as before, and the line is printed once for a tip, not at every pass.
- Q-0541: a pull request body said the tester passed 7 of 4 acceptance checks. The body now counts each check once, by its latest verdict.

Not covered: the supervisor and fix runs of the publish suites still plant a stub `tools/merge_main.py` in the fixture only so the `has_merge_tool` gate passes; the stub never runs. The publish-conflict fix try needs the task's fix packet and a builder, so a task at the fix cap or with no builder goes to the owner as before. The `test_owner_stop` terminal test fails in this sandbox with out of pty devices; it fails the same on the untouched base.
