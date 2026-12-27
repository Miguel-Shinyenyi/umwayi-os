# Research: the review notes of PR 580 (G-0715f)

## Purpose

The guide's row G-0408 (2026-12-27) gave six review notes on PR 580. This file records what was built for each, the sources fetched, and the live
lines the next Modal run must show. Where in the owner's flow: the notes sit at the builder step (the scope of the tests a task may edit), the
housekeeping of a slice (prune), the pull request step (the body of umwayi's own pull request) and the panel merge step (`own_pr_word`).

## Current state

Sources fetched on 2026-12-27:

- Kubernetes admission control, https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/ , section "Admission control phases":
  "If any of the controllers in either phase reject the request, the entire request is rejected immediately and an error is returned to the end-user."
  This is now the stored excerpt of an ended ask (`openq.ASK_EXCERPT`), word for word. The old text added a gloss that the page does not hold.
  Emulated: one rejecting gate rejects the whole request. Not emulated: webhooks and the mutating phase.
- Kubernetes validating admission policy, https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/ : unfetched, named
  as the model for a fixed allow list that sits in front of a write; nothing is claimed from it.

What was built:

| Note | Change | Live line |
| --- | --- | --- |
| 1 tests | `test_g0714a`: the cause word `nearby_tests` and the test name are asserted; the `A and B or C` check of the OpenCode plugin test has its parentheses | none (tests only) |
| 2 excerpt | `openq.ASK_EXCERPT` is the fetched sentence | research item with the URL on the first ended ask |
| 3 Aider | not part of this task (queued with G-0714c) | the first 413 line of the next run |
| 4 allowed tests | `pinning.confine_tests` used by `goalrun.allowed_tests`: only `tests/**/*.py`, never `.github`, owner files or the panel's never list | the `Nearby tests` lines name test files only |
| 5 prune | the line shows bytes: `Prune: removed N files M MB (B bytes) of kind K`; tests prove the logbook, `logbook.verified`, logins and volumes stay and `UMWAYI_PRUNE=0` turns it off | `Prune: removed ... bytes) of kind sessions` |
| 6 owner stop | `goalpr.stop_first` puts `Owner stop: yes` first when the branch changes a guard file (or the files cannot be read); used for the task, goal branch and combined pull request | the pull request body line one, and `Own PR #N waits: its first body line says Owner stop: yes` |

## Decisions log

- 2026-12-27: the first line of a body is the owner stop only for a guard file. Other umwayi pull requests keep the header first, so the panel may
  merge them when green (guide G-0408 point 6). Files that cannot be read count as a guard file (closed).
- 2026-12-27: guard file means `panel.never_delegated`, `rules.names_owner_path`, `goalpacket.is_protected` or `guardask.OWN`. One list, no copy.
- 2026-12-27: the prune line keeps the MB figure and adds the exact bytes.

## Open questions

- Note 3 (the Aider file mention rule was written from memory): needs a run on a host with Aider; queued, not built here.
