# Research G-0716o: faults of the live run e2e42 (Q-1695 to Q-1702)

## Purpose

Where in the flow: panel chat to main goal to modules to goals to tasks. These faults sit at the task end: a builder run (blame of a rules block, spend, the record), and the plan lane of a fix try. What becomes automatic: a block of another platform is never blamed on this builder, an ask that nobody answers is a free restart, a call with no rule is ONE open question for the owner file rules.yaml and the builder is told what to use, a busy logbook lock is tried once more, a helper redirect keeps its spend.

## Current state

- E42-06: `Blame trace` showed conditions a yes, b no, e yes, entry kept. The opencode plugin and the other gates write no run id for a block, so the old filter (codex only) kept the unstamped entry of `oc-build-no-chain` for vibe, bedrock-aider and claude-code builders.
- E42-08: `oc-ask-agent` says Ask me first. Only a No answer was a free restart, so the ask counted as failed try 1 of G-M0154.
- E42-02: `tool_other (tool run)` of codex and opencode has no rule, so the default Ask me first applied. No Yes is added in code (see Decisions).
- E42-07: `LogbookBusy` at the open mode pass entry ended a run (exit 2). The lock cleared by itself.
- E42-03: the settle of a 68 s run met the same busy lock, so the reserve counted in full (600 UU).
- E42-05: the reserve named u-guide2 for a run drawn as u-builder. Cause: the busy helper redirect (`UMWAYI_ROW`, `helpersession.redirect_names`) starts another helper of the same kind. `goalbudget._window` kept only runs of the drawn agent, so the run showed `Spent 0 UU` while the ledger held 100 UU.

## Built (the code now)

- `goalrun.own_entries`: with more than one run active, an unstamped block whose rule platforms exclude this run's platform is dropped, for every platform. One active run keeps it.
- `goalrun._FixRun.block_is_free`: a named rule that says Ask me first is free in shadow mode. `goalfix.block_form` gives such a block `ASK_FORM`.
- `goalrun._Run.ask_owner_for_rule`: through `openq.file_write_ask(..., need=...)` ONE open question per task and need, a fixed line with the need, and a `block_free` event so the next packet carries `ASK_FORM`.
- `umwayi/logwrite.py`: one retry after 1 s on `LogbookBusy`; used by the open mode pass entry, the usage pause entries, the worktree entries, the three goal loop entries and `agents._Run._budget_log` (reserve, settle).
- `goalbudget._window`: the child's own run id is in the window whatever agent the ledger names; `collect_child` passes the run id.

## Decisions log

- No Yes rule in code for `tool_run`: `rules.decide` answers only from rules.yaml (as docs/research-g0715k.md decided for opencode `tool_search`). The question goes to the owner.
- Dropping on condition e is safe with several runs active: the rule only fires for a call of its own platform, so the entry belongs to some opencode run and never to this one. With one run active the entry cannot be told apart, so it is kept (fail closed).
- Not done: a log_fault refusal BEFORE work reserves nothing (`_reserve` writes no reserve until the start entry), so there is no reserve to release. A run that did work and lost its settle is held in full by design (B-Q4) until the retry or `settle-lost`; the retry removes the e2e42 cause.
- Not edited: `umwayi/logbook.py`, `umwayi/panel.py`, `umwayi/amend.py` (guard files).

## Open questions

- Q-1697 follow up: the owner decides whether the `run` tool of codex and opencode gets a Yes rule in the Mac copy of rules.yaml. Recommended: read the tool first; a tool that runs commands needs a No or an ask.
- Should a run that lost its settle after the retry be settled at the measured time and not in full? Needs the owner's yes; not changed here.

## Sources (fetched 2026-12-27)

- SQLite busy_timeout (https://www.sqlite.org/c3ref/busy_timeout.html): "This routine sets a busy handler that sleeps for a specified amount of time when a table is locked." and "After at least "ms" milliseconds of sleeping, the handler returns 0 which causes sqlite3_step() to return SQLITE_BUSY." Emulated: sleep and try again once, then the same error. Not emulated: a long timeout; the lock already waits 3 s.
- Open Policy Agent policy language (https://www.openpolicyagent.org/docs/policy-language): "The default value is used when all the rules sharing the same name are undefined." Emulated: a call no rule answers falls to the default (Ask), never to a Yes written in code. Only the first 100000 characters of the page were read.
- Kubernetes admission controllers (https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/): unfetched; the first-reject-wins order is known from memory and is not relied on.

## Live lines the next Modal run must show

- No `Blame trace` for a block of `oc-build-no-chain` on a vibe, aider or claude-code builder.
- `need: a Yes rule in the owner file rules.yaml for platform ..., action tool_other (tool run)` and `Open question ... is filed for the owner`.
- A fix try ended by `oc-ask-agent`: `... so it is NOT counted (tool_blocked_by_rule)`.
- No `umwayi could not write its record` with `LogbookBusy` at the open mode pass entry.
- `Loop: ... Spent N UU: builder RUN N UU` with N above 0 when the Run line says goalrun drew another agent than the ledger.
