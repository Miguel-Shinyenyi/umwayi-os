section: Goal loop
title: Answers to the guide's review points on pull requests 355 to 361, and what is still open
number: 408

- Without `fcntl` (Windows) no lock can be taken: a queue write, a budget reservation and every goal run refuse with `file locking is not available here` and change nothing. umwayi-os is not run there.
- The main merge reads git's own merge with `git merge-tree --write-tree`, which needs git 2.38. On an older git that command fails, the branch counts as `moved`, nothing is pushed and the loop asks the owner.
- A generated files commit after a merge of main is accepted by its message and by the files it touches. Its contents are not compared with what the merge tool would write.
- Two planning runs of one goal cannot be going at once: `goal start` holds `.umwayi/goal.plan.lock` for the whole run, so the nonce kept on the run is one run's.
- With the kill switch on, the main merge step reads only the logbook to name the pull request, asks GitHub nothing and does nothing else.
- A line of the loop that went through `st.note` was only printed (and not printed again while it stayed the same). No record was ever written by it.
- A helper whose environment is an allow list gets no run id, so its check entries name no run. `deploy/review.py` counts such entries for a day; how often it happens in a real goal run is not measured.
- Still open: a test with a flake and a spent fix count in one task; one planted fault for each close condition of the old start rows; the wording of W9.R15.2 checked against goals.md by a test; the shared fixtures of the loop tests; measured times in `tools/ci_shards.json` in place of the 19.5 s that new files get.
