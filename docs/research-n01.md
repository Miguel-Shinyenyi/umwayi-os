# Research n01: follow up of the PR 598 audit

## Purpose

An audit of PR 598 found six items that were closed only in part. This page records what was changed, what was copied from systems that already solve the same problem, and what was left open.

## Current state

- Q-1870: `Driver.merge_judged` runs `merge_outside` after a pass that only refused. A fault in it is said with its type and keeps the count of the pass.
- Q-1839: `orient.ensure_map` builds the code map once per process before the first task slice, with `codemap.build` and the file `umwayi map build` writes. No network.
- Q-1817, Q-1843: a test runs the pin checker on the npm and pip install lines that `deploy/modal_projects.py` builds. All are pinned (Grok is `@xai-official/grok@1.0.116`).
- Q-1806, Q-1849: `container._save_on_term` holds the SIGTERM save of `run_slice`. A failure says one line with the exception type.
- Q-1852, Q-1793: in shadow mode `deploy/shadow.py` says only what the panel decided. Outside shadow mode the compare line stays.
- Q-1858, Q-1818: not changed, see the decisions log.

Flow: items 1 and 5 sit at merge in order and shadow mode (the panel stands in for the owner). Item 2 sits at task build, goals from the core up. Item 4 sits under every step, at preemption of the Modal container. Item 3 sits at the image build. Item 6 sits at the fix try.

## Decisions log

- Emulated: the GitHub merge queue keeps going when one entry fails. Source: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue ("the merge queue automatically removes pull request #1 from the merge queue", and the next entry is rebuilt). So a refusal or a fault in one step does not stop the next step.
- Emulated: Kubernetes sends SIGTERM and waits a grace period before it kills. Source: https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ ("first sending a TERM (aka. SIGTERM) signal, with a grace period timeout"). The delta save inside the grace stays, and a fault in it is now visible.
- Not emulated: a queue with a lock service. The loop has one driver, so a returned count is enough.
- Item 6 not done. `finish("already_done")` at the scope check means the files are in the task's tree and its checks pass. A fix try works on the branch, not on main. Marking the task done there would call a task done that no merge holds. When the files are in main, `satisfied_on_main` already closes it with no counted try and no bound (G-0716r). Before that, the free tries are bounded by SATISFIED_FREE and ALREADY_DONE_FREE. Past those bounds the task is not on main, so a counted try is right.
- Item 3 found no unpinned install, so nothing was changed in the image.

## Open questions

- Should a task whose branch has the files and passing checks, but main lacks them, be merged as is by the loop? Recommendation: no. The merge step already decides it with the panel, and a close without a merge would hide the missing change.
- Should `ensure_map` also rebuild when HEAD moved during a long process? Recommendation: not now. One build per slice process matches the slice length; add a HEAD stamp if the next Modal run shows `not in the map` lines for files that exist.
