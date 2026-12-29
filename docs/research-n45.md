# Research n45: no status row lost, written files order goals, redraw seats (guide row G-0423)

## Purpose

The guide reviewed merged PR 609 and asked for three proofs. Note 1: three PRs in a row seemed to lose status part files and the 2026-12-08 rows; a build must fail when a row of the merge base is in neither the log nor the archive. Note 2: a file a goal writes must still order goals even under tests/ or docs/. Note 5: a redraw at the start of a task must never draw a benched, owner blocked or read only seat for a builder.

## Current state

1. Note 1. Rows were compared by date and the first 60 characters of the `what` cell over docs/status-log.md plus docs/status-log-archive.md (the PR number is renumbered at integration, so it is no key). For PR 604 (merge 4c125afc), PR 607 (8d971b16) and PR 609 (6ac74393), first parent against merge commit, and the second parent against it: 0 rows lost, as a set and as a multiset. The 2026-12-08 rows are 33 before and after each. Main tip 6ac74393 against 20 commits back: 665 rows, 732 rows, 0 lost. What disappears is the part files: 11, 10 and 10 files left docs-parts/status-log/ in those PRs because the archive roll moves the oldest rows into the archive and removes their part files. The rows moved, none vanished. The older test `test_lessons_as_checks.StatusPartsKeptTests` flagged exactly those removed parts (10 files, all rolled into the archive) as lost; it now flags a part only when its `what` text is in neither file. The test `tests/test_n45_status_log_rows.py` now fails the build if that ever changes.
2. Note 2. `reference_only` is applied only to a task's context list in `goalfiles._reads_and_writes`. The plan files (`held_files`) are never filtered by it, so two goals that write one test or doc conflict at the start (`earlier_conflict`) and at plan time (`plan_overlap_of`). A goal that only reads the doc is not ordered after the writer (N25, by design). `tests/test_n45_written_file_order_edge.py` pins both. No code change.
3. Note 5. `redraw_at_start` takes its candidates from `roleseats.eligible`, which leaves out benched names (`draw_gone`), switched off CLIs (the owner's UMWAYI_CLI_* flags) and, for a builder, `read_only: true` rows (`fits`). `tests/test_n45_redraw_seats.py` plants a benched agent, a switched off CLI and a reader row and checks the redraw takes the free seat, or keeps the drawn name when none is free. No code change. Not covered: a `agent_run` rule is checked when the agent starts, not at the redraw (see open questions).

Where it sits: goals form PRs, tasks merge in order, unrelated goals build in parallel. Note 1 guards the merge of every PR into main (the generated files). Note 2 is the start rule between goals. Note 5 is the task start draw. The fix makes automatic: a lost row fails CI before merge.

## Decisions log

- Row key is date plus 60 characters of `what`: a renumbered PR must not look like a lost row.
- Counts are compared as a multiset: two rows with one key cannot hide a lost copy.
- The base is `git merge-base HEAD origin/main`; when that is HEAD (a build of main), the first parent is the base. No history or no origin/main skips the test with a message.
- Notes 2 and 5 are confirm tests: both claims held. Each fails in a scratch copy when the code is bent (writes filtered by reference_only; read_only and the bench check removed).

## Open questions

- Should the redraw also ask the rules for a Yes on `agent_run` before it seats an agent? Recommendation: yes, as a later task; today a seat without a rule fails at the start and the next draw moves on, so the cost is one wasted start.
- Live check on the next Modal run: PR 610 and later keep every row of the base; the line `Draw at start:` never names a benched helper.

## Research

git, git-merge-base, fetched 2026-12-29, https://git-scm.com/docs/git-merge-base : "git merge-base finds the best common ancestor(s) between two commits to use in a three-way merge." Emulated: the change is measured against the common ancestor, and a row that was there must still be there. Not emulated: a full three way merge of the log file; the archive roll moves rows by design, so the test reads the log and the archive together.
