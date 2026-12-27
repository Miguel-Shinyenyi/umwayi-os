# Research G-0717y: build gaps of e2e44

## Purpose

The e2e44 run (log `once-self-e2e44-1919.txt`, readers A and B) showed thirteen faults in how a try is built, counted and told. Where in the flow: tasks built in parallel by the builders, then the goal PR; the fixes sit at the builder commit, the retry count, the panel's ask clock and the lines the loop prints. They make these steps automatic: a stray scratch file is left out of the commit, a refused body teaches the real cap, a refused call files one gap row, and a retry says whether it is counted.

## Current state

- E44-07: `commit_now` (the Q-r4 path) now names the in scope paths (`exit0_commit_paths`) when a stray path is in the tree. The stray file stays in the tree.
- E44-05: a busy helper redirect never starts a helper whose CLI is switched off. A redirect that does run another helper still reserves under that helper, because its spend is its own (E42-05).
- E44-06, E44-08: one line, `Nearby tests: pinned M, ran N, left out K, batches B`, with M = N + K. The start line says batches, not one process.
- E44-14: the start line of a fix try says the free restarts are used when all three are, so it no longer says `not counted` for a try that will count.
- E44-03: the 413 line may end before `, model X`; the builder's own model is then the one learned.
- E44-04: the ledger books OpenCode on Bedrock as `bedrock`, the rule says `opencode`; the blame filter maps one to the other.
- E44-12: a judge cut off by `slice_over` is named so and is not a silent ask.
- E44-15: one gap row per refused call (`tool_blocked_by_rule` and `rule_blocks_tool` check each other).
- E44-19: the prompt always held the whole exit line (`giveup.EXIT_LINE`); only the log label ended at `NEED:`. The label now names both forms.
- E44-09: the denial line names the platform's write flag and the line that matched.
- E44-10: `check_unclear` names the checks, the first reason, the run seconds and a same helper note; a refused plan names the answer shape.
- E44-16: the ask rule is one text in every line (`goalstate.ASK_RULE_WORDS`). The rule itself is unchanged.

## Sources (fetched 2026-12-27)

- Kubernetes Job, https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "Failed Pods associated with the Job are recreated by the Job controller with an exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes." Also: "`Ignore`: use to indicate that the counter towards the `.spec.backoffLimit` should not be incremented and a replacement Pod should be created." Emulated: a free restart is a restart that does not count (the `Ignore` action), and it is bounded by a limit (`FREE_RESTARTS`, then the try counts). Not emulated: the counted bound is the fix cap of three, not `backoffLimit` 6.
- Google SRE book, Addressing Cascading Failures, https://sre.google/sre-book/addressing-cascading-failures/ : "Limit retries per request. Don't retry a given request indefinitely." and "Consider having a server-wide retry budget. For example, only allow 60 retries per minute in a process." and "avoid amplifying retries by issuing retries at multiple levels". Emulated: one count for a retry (E44-14: the line says what the next end does), one gap row per refused call (E44-15, no second producer retrying the same filing). Not emulated: a per minute retry budget; the slice time cap bounds umwayi instead.

## Decisions log

- 2026-12-27 E44-05: the task said reserve under the drawn agent. The ledger names the agent that really ran after a redirect (E42-05), and per agent limits depend on it. The cause seen was a redirect to a helper whose CLI is off. Fixed there. The u-codex to u-opencode and u-guide to u-guide2 pairs are real busy redirects.
- 2026-12-27 E44-16: a rule change (a second renewal, or a panel pass before the stop) needs the logbook parser, which refuses a second renewal, and tests of Q-1437. Only the wording is unified. See open questions.
- 2026-12-27 E44-09: umwayi already starts codex with `-s workspace-write`, so `needs an allow flag` is not the cause for codex. The line says so and quotes the matching line.
- 2026-12-27 E44-07: a stray path now leaves the tree dirty, so the try ends `tree_not_clean` (a free restart), as for `commit_exit0_work`. A protected path is no longer committed and named `protected_file_changed`; it ends the same way.

## Open questions

- E44-16: asks wait wall clock time while the Modal app is stopped, so they can reach `deadline_passed` before the panel runs once. Recommendation: count the 2 h wait and the 6 h window only over slices that ran. It needs a field in the approval entry and a parser change in `goalstate.py`: an owner decision.
- E44-05: should a redirect reserve under the drawn agent? Recommendation: no, keep the ledger true.
