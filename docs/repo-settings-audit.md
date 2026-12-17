# Repository settings audit

## Purpose

This page records which CI triggers exist, what the `main` ruleset requires, what a merge queue would need, and the exact owner changes for it. It edits nothing in `.github/`: the patch below is for the owner to apply. Every fact comes from the repository (no network was used): [ci.yml](../.github/workflows/ci.yml), [progress-page.yml](../.github/workflows/progress-page.yml), [merge-ready-design.md](merge-ready-design.md), [testing.md](testing.md) and [KNOWN-LIMITS.md](KNOWN-LIMITS.md).

## Current state

### Which triggers the CI has

There is no `merge_group` trigger. The workflows trigger on:

| Workflow | Triggers today |
| --- | --- |
| `tests` ([ci.yml](../.github/workflows/ci.yml)) | `pull_request` with types opened, synchronize, reopened, ready_for_review; `push` to branch `main` |
| progress page ([progress-page.yml](../.github/workflows/progress-page.yml)) | `push` to branch `main` only |

### What the ruleset `main requires result` is

One active ruleset, `main requires result` (id 27314271, per [merge-ready-design.md](merge-ready-design.md)). It requires the status check `result`, refuses a non fast forward and a deletion of `main`, and has no bypass actors. `strict_required_status_checks_policy` is false, so GitHub does not require a branch to contain `main` before merging. The required check `result` is the workflow job that runs `python -m tools.ci_shards verify`, described in [testing.md](testing.md).

### What a merge queue would need

Two things, both missing today:

1. A `merge_group` trigger in the CI workflow, so GitHub runs the checks for each queued entry ([KNOWN-LIMITS.md](KNOWN-LIMITS.md) notes the workflow has none).
2. A merge queue rule in the ruleset, so GitHub tests the exact head it would merge ([KNOWN-LIMITS.md](KNOWN-LIMITS.md) notes the ruleset has no merge queue rule and only `result` is required).

One caveat first: the repository is owned by a personal account, and GitHub merge queue was recorded as not available for it (status log of 2026-11-15, [KNOWN-LIMITS.md](KNOWN-LIMITS.md)). The patch below is ready, but the owner applies it only if GitHub offers a merge queue for this repository.

### The exact owner changes, as a ready to apply patch

```diff
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ on:
   pull_request:
     types: [opened, synchronize, reopened, ready_for_review]
   push:
     branches: [main]
+  merge_group:
 
 permissions:
   contents: read
```

```text
Ruleset change (repo Settings, ruleset "main requires result", id 27314271):
  Add a merge queue rule that requires the `result` check on the queued head,
  the same check the ruleset requires on pull requests today.
  Do not remove the existing required check, the non fast forward refusal,
  or the deletion refusal.
```

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-17 | This page records the triggers, the ruleset and the merge queue patch without editing `.github/` (Opt-10) | workflow and ruleset changes are the owner's alone, so the owner applies them |
| 2026-12-17 | The patch stays unapplied until GitHub offers a merge queue for a personal account repository | the repository records that the queue is not available for it |

## Open questions

- Does GitHub now offer a merge queue for this personal account repository, which would let the owner apply the patch above.
- When a merge queue rule exists, does the `result` job need a `merge_group` aware plan step, or does the full run it already does on `push` suffice.
