# Research n44: stale limit marks and a closed branch that proves nothing (audit 6)

## Purpose

Audit 6 found two faults. R1: old guessed month end marks (epoch 1798761599, 2026-12-31 23:59:59 UTC) stayed in `judges-at-limit.json`, `platforms-at-limit.json` and kept Copilot out of every draw, because the n42 cap only covers new marks. R2: `goalgit.same_on_branch_and_main` is true when the closed branch never touched a listed file, so the task was closed as merged without proof. N1, N2: stale text about `hold_due`.

## Current state

1. R1. `limitwindows.is_month_guess(epoch)` is a pure test: the epoch plus one second is the first second of a UTC month. `roleseats.read_until` reads such a value as ending at most `MAX_WAIT_S` after the mark file's mtime. The mtime is a fixed point, so the cap does not slide with the read time. Nothing is rewritten on read. Stated times of any other second stay, long or not (agy 12-31 15:32Z, a 24 h droid mark). A stated time that ends a month costs one extra probe.
2. Readers checked, all through `read_until`: `out_today`, `out_today_names`, `helpers_out`, `platform_limited`, `return_time`, `back_at`, `draw_gone`, `judgelimit.out_today`, `judgeprime.precheck`, `asked_again`, `note_refusal`, `hold_due`, `judgesupply` (through `judgelimit.out_today` and `shadow.seat_words`), `judgelog.slow_marked`, `goalrun` and `modelturn` marks.
3. R2. `goal._task_work_on_main` now also needs `goalgit.branch_changed_file` true for at least one listed file: the branch tip blob differs from the blob at `git merge-base main branch`. A branch that never changed any listed file is handed to goal creation. A squash merge (branch changed it, main holds the same content) still closes. The `already_done` path is untouched. A missing branch, file or git error is False.
4. N1, N2. `hold_due` only reads. Its docstring and the lines in research n41 and n33 say so.

Where it sits: shadow mode, panel plan vote draw (stale limit marks) and the closed PR step. The fix makes automatic: a legacy guess leaves the draw within a day, and a closed branch without work no longer counts as merged.

## Decisions log

- The cap is read side, in `read_until`, because one reader covers every draw path. Writers already cap (n42).
- Anchor is the file mtime, not the read time: a cap of now plus a day would slide and never expire (found by a test).
- The first write of any name to the file stores the capped value, so the legacy value goes away without a special pass.
- R2 needs "any one listed file changed", not all: a task may list a file it only reads.
- The n43 test that closed a task whose branch changed nothing now builds a real squash.

## Open questions

- Should a stated reset that falls on a month end carry a proof flag so it is not capped? Recommendation: no. The cost is one probe a day and a flag needs a new record.
- Live check on the next Modal run: `u-copilot` is drawn again within a day of the file mtime; a closed PR task with an untouched branch says `handed to goal creation`.

## Research

Kubernetes, Leases, fetched 2026-12-29, https://kubernetes.io/docs/concepts/architecture/leases/ : "Under the hood, every kubelet heartbeat is an update request to this Lease object, updating the spec.renewTime field for the Lease. The Kubernetes control plane uses the time stamp of this field to determine the availability of this Node." Also: "Expired leases from kube-apiservers that no longer exist are garbage collected by new kube-apiservers after 1 hour." Emulated: a holder's claim is judged from the time of its last renewal plus a fixed duration, so a stale holder cannot block forever (here, the file mtime plus one day). Not emulated: renewal by the holder, and leader election. The page text was read to character 100000 of 102467.
