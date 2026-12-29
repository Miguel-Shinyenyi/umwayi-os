# Research n31: kept branch not published (Q-1914), start redraw cause and seats (Q-1923), cheaper reads (Q-1924)

## Purpose

Three faults of the e2e56 log (~/Documents/once-self-e2e50-1056.txt). Q-1914: `publish_kept_satisfied` returned False for G-M0207 T-01 and no line said why. Q-1923: the `Draw at start:` line named no cause, the task roles record kept the approval seat, and refused OpenCode calls were missed by the early end of Q-1911. Q-1924: `_Run.watch` parsed the whole logbook every 15 s per builder, and `_slot_wait_holder` listed pull requests once per failed task.

## Current state

- Q-1914. New `_Run.kept_no`: `publish_kept_satisfied` now names the first failing condition once per goal, task and cause: `not_a_fix_try`, `claim_untrusted`, `on_main`, `no_base`, `count_ahead` (value: commits past the base), `tree_not_clean` (value: paths), `own_file_missing` (value: the file), `error` (value: the exception name). A test pins each. Which condition failed for G-M0207 T-01 (line 214 to 215 of the e2e56 log, fix try 2, 08:05) the log does not show: the "already satisfied" line is there, the "its branch holds the work" line is not, and the old code said nothing between them. The task did hold a kept commit later (line 504), so `count_ahead` is the least likely; `claim_untrusted`, `no_base` or a missing own file remain. The same unknown covers Q-1918 (a done branch with no pull request): the cause is a False from this function, the next run's new line names it. Next Modal run: look for "the kept branch is not published as already satisfied (cause:".
- Q-1923, line. `start_cause` gives one of `limit`, `bench`, `off`, `probe`, `timeout`, `refused_rule`, `not_free`, read in the order `roleseats.eligible` reads them. The line ends "is not free now (cause: off)."
- Q-1923, record. `_Run.record_redraw` writes the new builder or tester into the task `roles` record and the pair `[drawn at approval, now]` into the new optional task key `redrawn` (`goalstate.REDRAWN_KEY`; a guide has the pair only). `goal show` prints `Seats: builder now X (drawn at approval Y)` for a task that has it. A fix try now starts from the new seat, as the record says.
- Q-1923, OpenCode. The plugin (`adapters/opencode/plugin/index.js`) writes no entry itself: it asks the hook, and `umwayi check` writes the `tool_` entry (e2e56 line 828 shows one counted). What Q-1911 missed: `acp_permission` entries (a refused permission request). `refusal_calls` now counts them (key type `acp_permission`). Not visible, and not fixable in umwayi/ without a new subprocess: a plugin side deny with no entry (hook timeout, no JSON, a signal, a non object input). Queue row text: "Q-NEW: the OpenCode plugin denies without a logbook entry when the hook times out or answers no JSON; make the plugin write a one line refusal marker file in its private folder (adapters/opencode/plugin, no umwayi subprocess) that `_Run.watch` counts."
- Q-1924, watch. New `LogTail` in `goalrun.py`: one full `logbook.read_checked` per watch, kept with size and SHA-256 of the bytes. Unchanged stat: same rows, no read. Grown with the same first bytes: only the new bytes are parsed. Anything else (shorter, other prefix, torn tail, no file, stat moved during the read): the full checked read as before. The tamper and chain checks stay with the full read and with every writer; the watch only decides whether refusals were logged, and a failed read still means no stop, as before. The guard file `logbook.py` is untouched (its `_read_logbook` and `parse` are only called).
- Q-1924, slot. `_slot_wait_holder(ctx, g, t, split=None)` takes a dict that `_retry_failed_claimed` keeps for one pass. One pull request list read per pass instead of one per failed task. `goalpr.slot` with a limit above 1 still asks once more for heads (goalpr.py is not edited here).

## Decisions log

- Stat guard plus tail parse, not an offset alone: an offset without a prefix hash would read a replaced file wrongly.
- The cause words are fixed words, once per task and cause, so a retried start adds no noise.
- `redrawn` is optional and checked, so older task files read; `task_roles` is unchanged.

Where it sits in the flow: all three sit in a builder run inside a task (goal loop, build lane; the slot memo in the fix try step). They make automatic what the owner read by hand from the log: which condition kept a branch back, why a seat moved, and the load of the watch.

Research (fetched): Kubernetes API concepts, https://kubernetes.io/docs/reference/using-api/api-concepts/. Quote: "If a client watch is disconnected then that client can start a new watch from the last returned `resourceVersion`; the client could also perform a fresh get / list request and begin again." Emulated: keep the last position and read only what is newer, with a full list as the fallback. Not emulated: server side versions (the logbook has no resourceVersion, so the first bytes' hash stands in) and the 410 Gone case (we read in full again).

## Open questions

- Should the plugin write its own refusal marker (row text above)? Recommendation: yes, as a task for the OpenCode plugin lane.
- Next Modal run: look for "cause:" in the two new lines, and for "Seats:" in `umwayi goal show`.
