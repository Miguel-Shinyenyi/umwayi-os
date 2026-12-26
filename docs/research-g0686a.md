# Research G-0686a: builders and fix tries that waste runs (e2e34)

## Purpose

Ids R1-02 to R1-06, R2-01, R2-02, R2-08, R2-20, R3-04 and R3-10 of the reader reports of the Modal run e2e34. A builder that is blocked by the default ask, or that exits 0 with no change, must not use up a counted fix try, and a plan refused for a wrong field must say which field. Every fix recovers by itself and prints one fixed line.

## Current state

Why the shadow panel did not resolve the blocks (sed, unlink, git, python3):

- `shadowresolve.ask_ok` already accepts a block with rule `none` and answer Ask me first (`umwayi/shadowresolve.py:33-40`), and `panel.may_answer` uses it in shadow mode (`umwayi/panel.py:124`).
- The panel never saw these blocks. In a fix try of a failed task, `_FixRun.move` turned the block into a counted failed try (Q-0366, `umwayi/goalrun.py` move, the branch that sets `blocked_failed`). Tries 1 to 3 of G-M0116, G-M0119, G-M0128 ended that way.
- Even a panel yes only restarts the task. The platforms aider, droid, grok, codex and bedrock-aider have no entry in `umwayi-self/rules.yaml` (only claude-code, kiro, muse, opencode and stdio have). The same builder meets the same default ask again. A yes cannot be given by code without a rule, and rules.yaml is the owner's.
- The block record holds only the action type and the command word, never a path (`goalstate.block_words`). The panel cannot verify "inside the task worktree" from it, so code does not answer the call. It benches the builder instead.

Why the builder was blamed (R1-02, R1-05, R1-06, R2-02, R3-10): `scope_check` ended an exit 0 with no commit as `no_commit`; the bench in `note_fast_no_commit` applied only under FAST_S (60 s); the try was counted.

R2-08: `tidy_noise` restored only noise and the generated list, so a changed `docs-parts/status-log/G-T.md` refused the try.

R2-20: `_guide_task` raised `PlanError("field", i)` with no key name; the prompt showed only a template line.

R3-04: the halt line after one failed try is the loop's report of a failed task until the fix tries run (the cap of 3 is not broken). The person steps ("Run one more try with ...") were printed in shadow mode.

## Decisions log

1. A block with no matching rule in shadow mode (`shadowresolve.unmatched_ask`, `umwayi/shadowresolve.py`): the try is not counted, the builder is marked out for HARD_FAULT_S, and one line names the builder, the platform, the call and that it never ran (`goalrun._Run.bench_unmatched_builder`, `_FixRun.move`). Named actions keep their rule ids (`publish-ask`, `owner-path`, No rules) and are never matched. Source of the pattern: a Job pod failure policy lets the controller ignore failures that the pod did not cause, so they do not use the backoff limit: https://kubernetes.io/docs/tasks/job/pod-failure-policy
2. Exit 0 with no change: (a) when every listed file is there and every check umwayi can run passes, the task is already satisfied (`_Run.satisfied_without_change`), the builder is not benched and the cause is `already_done`; (b) otherwise the builder is out after the FIRST such run whatever its length, and the fix try is not counted (`no_change_swap`). Same source as 1.
3. R2-08: `goalcommit.tidy_noise(..., own=)` puts a changed own part back to HEAD before the try; umwayi writes it again (`write_status_part`). A revert keeps the head, so the recorded tip still matches. A commit would move the head and end as `worktree_leftover`.
4. R2-20: `PlanError.key`, `refused_shape["key"]`, one example task in the prompt (`PLAN_EXAMPLE_LINE`) and one replan with the key name in the line (`_PlanRun.replan_for_field`). The key name is shown only when it is a plain word. A job queue that retries once with the error text is the same pattern as source 1.
5. R3-04: in shadow mode the counted-try line says the next try starts by itself.

Decided not a bug: the halt after one failed try (R3-04, first part); the log line at 658 and 630 are wording only. The reader's suggestion for R1-04 to name the cause `no_rule_ask` was not taken: the cause word is pinned in `goalpacket.CAUSES` and across the panel; the line names the real cause instead.

## Open questions

- Corrected by the check of 2026-12-26 (builder V, read only): aider, droid, grok and codex have no rule gate at all, so no rule text for them can match (`agents.py:132-136`: a route run is cooperative, no hook runs inside the CLI; `bedrock-aider` is the platform word, a bare `aider` is none). Their own sandbox flags block them. The tool blocks of e2e34 came from a hooked platform (claude-code, kiro, opencode or muse); the log does not say which. The matcher names of the first proposal were also wrong: a generic adapter call carries `input_command`, `input_path` and `input_filePath`, never `command` or `cwd`. Open owner decision: add the shell Yes lines (`git log `, `git show `, `sed -n `) to the existing claude-code and opencode builder shell rules, after the next run's `Matcher fields:` line names the platform. A hook for the other CLIs is a separate build.
- Not done: moving a failed task whose branch already holds passing work straight to review or a pull request. It would skip the tester and the check. The task ends `already_done` instead.
- Not done: the leftover text in `goalgit.py:65` ("remove it with git worktree remove, then answer") still addresses a person in shadow mode; it is a shared refusal table.
