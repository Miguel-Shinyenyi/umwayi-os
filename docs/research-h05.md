# Research h05: the code map in the task packet, serial places, and decoupling a pipeline

## Purpose

Give a builder the purpose, imports and importers of the files its task names (owner order 2026-12-28: the code map says what files
do and how they interact). List the serial places of umwayi-os seen while reading. Name what is copied from proven systems.

## Current state

**Flow placement.** The slice sits in goals, tasks built in parallel and merged in order: the builder prompt of a task and of a fix try
(`umwayi/orient.py` `task_slice`, called from `umwayi/goalrun.py` `builder_prompt`, `fix_builder_prompt`). Before this the builder
was told to read the code map (`diligence.block`) and got a size table only at orientation. The step that is now automatic: reading
who imports a file before changing it.

**How it reads the map.** It reads the record `.umwayi/code-map.json` that `umwayi map build` wrote, re-read only when the file's
mtime or size changed. Version 2 entries carry `purpose`, `imports`, `imported_by` (depth 1). The slice prints those three lines for
each named file (a name ending in `/` is every mapped file under it, at most 12), cut at a line boundary under 3000 characters.
`UMWAYI_TASK_SLICE_CAP` sets the cap; `0` turns it off; `UMWAYI_ORIENT=0` also turns it off.

**A version 1 map.** An entry without the `purpose` key gets its size line and the fixed text "no dependency data (version 1 map: run
`umwayi map build`)". Nothing is guessed. A named file not in the map (a new file) gets "not in the map". With no record at all the
slice is empty and the prompt is unchanged. It builds nothing and starts no process, so a stale map is the one risk: the map is made
by the build step, not per task.

**Proof.** `tests/test_g0416_task_slice.py` plants a git repo of `pkg/core.py` and `pkg/user.py`, builds the real map, and checks that
the slice for `core.py` names `pkg/user.py` under `imported_by`. It fails on the old code (`task_slice` does not exist) and passes now.

**Serial places seen.** Read with `umwayi/scan.py` `find_inefficient` on this worktree (read only, 33 candidates, nothing missed).
Running `python3 -m umwayi scan run` writes a report into the tree, so the sweep function was called on its own. It crashed first:
`umwayi/scan.py:1067` `_writes_in` calls `name.startswith` where `_call_name` returns `None` for a call such as `f()()`. That is a
bug of PR 596, not fixed here (not in this lane). The run below patched `_call_name` to return an empty string.

| Where | What it waits for | What could run together |
| --- | --- | --- |
| `umwayi/goalvote.py:424-436` `vote_node` | one judge after the other, each a model call with its own slice text | the judges of one node are independent: ask them at once (the file already has a vote pool elsewhere) |
| `deploy/driver.py:4225-4231` `merge_watch` | one `gh` read per open pull request | reads of different pull requests |
| `deploy/driver.py:4061-4084`, `4429-4443`, `4670-4706` | `checks_still_run` per pull request, one by one | the same reads in a pool |
| `deploy/panelstep.py:3097-3135` `queue_decisions` | `ask` per queue row | rows that share no file |
| `deploy/shadow.py:188-191` `rescope`, `2413-2419` `replay` | `ask` / `judge` per item | each item |
| `umwayi/goalgrow.py:1752-1764`, `umwayi/goalproven.py:376-405`, `umwayi/goaltalk.py:261-263` | `vote_node` / `ask` / `judge` per leaf | leaves of one goal tree |
| `deploy/driver.py:3160`, `3552`, `deploy/seedqueue.py:179` (I4) | a flat floor (`BUILD_MIN_S`) decides the start of work | a floor measured from the runs of the slice (as `goalfix.end_floor` does) |
| `umwayi/goalloop.py:3510` (I5) | a pass counter, not an event | wake on the event |
| `deploy/driver.py:1263-1267` | one thread polls every 60 s (`PANEL_LOOK_S`) for merges, votes and watch | an event from the panel merge (`release_after_merge` already does this for the panel's own merge) |

Real scan output, rule and place (full list in the run, `I1` poll, `I2` serial slow call, `I4` flat floor, `I5` pass count wait):
I1 13 (`deploy/driver.py` 1179, 1263, 3972, 4403; `deploy/panelstep.py` 553; `deploy/proof.py` 181; `umwayi/agents.py` 4090, 4132, 4174;
`umwayi/broker.py` 451; `umwayi/goalloop.py` 5098; `umwayi/logbook.py` 1448; `umwayi/telemetry.py` 581), I2 16, I4 3, I5 1.

**Proven systems and what is emulated.**

- Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html (fetched): "performing speculative execution of test jobs; it assumes
  that all jobs will succeed", and "Zuul then starts immediately testing all of the changes in parallel." Emulated: umwayi already
  builds tasks in parallel and merges in order. Not emulated: speculative testing of a task on top of the one ahead of it.
  Where a later task names a file an earlier one changes, the slice shows the importers, so the builder sees the coupling early.
- Bazel dependencies, https://bazel.build/basics/dependencies (fetched): finer targets "lead to faster distributed builds and a less
  frequent need to rebuild targets", and a coarse module "won't be able to parallelize or distribute parts of the build". Emulated:
  the `imported_by` edge is the graph that says which tasks can run together (no shared file and no importer edge). Not emulated:
  a build graph that decides the order by itself. `goalfiles.busy_files` still uses file overlap only; using the import edge is a
  possible next step.

## Decisions log

- 2026-12-28: the slice is data in the builder prompt only (and the fix builder prompt), not in the tester or check prompts: they
  read the diff, not the surroundings.
- 2026-12-28: the map is read, never built, per task. A build per task would walk every tracked file for each prompt.

## Open questions

- Should `goalfiles.busy_files` treat two tasks as overlapping when one names a file the other's file imports? Recommendation: yes,
  as a warning line first (Bazel's graph and Zuul's dependent queue both order by dependency, not by name); it changes scheduling, so
  it needs the owner's yes.
- Should the judges of `vote_node` run in a pool? Recommendation: yes, with the cap the votepool already has; each judge is one
  model call and the calls share no state (the scan rule I2 names the same place).
