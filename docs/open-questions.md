# Open questions for the owner files

## Purpose

An owner file (queue.md rows, rules.yaml, agents.yaml, units.yaml, autonomy.yaml, guidance.yaml, credits.yaml, jobs.yaml, main-goal.md, `.github/*`,
deploy/projects.json) changes only by the owner. When a stuck task or a gap needs one to change, the panel files ONE open question, backed by stored
research. The user agrees or disagrees with `umwayi queue answer ID Yes` or `... No --revisit-if none`. Everything keeps running with the file as it is
until the user decides. Shadow mode never agrees. Code: `umwayi/openq.py`. Research: [research-g0712b.md](research-g0712b.md).

## Current state

The module, the never word `owner-file-change` and the owner flow lines exist. The automatic trigger from the gap feed is not built (see the research file).
The owner flow prints `Open questions for you (owner files): N`, and the slice end prints `Open questions: N` when N is above 0.

## Decisions log

- 2026-12-26: owner order; reuse the `decision` row kind and `queue answer`; a No that stands is not filed again.

## Open questions

First rows, seeded from the docs and not filed in code:

1. Shadow mode owner files hard stop: rules.yaml, agents.yaml, units.yaml, autonomy.yaml, main-goal.md (advice in the PR 577 body).
2. The ask timer.
3. E36-36 Sources check.
