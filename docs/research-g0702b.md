# Research g0702b: calls no rule matches, and one word for a rate limit

## Purpose

Fix E36-01 and E36-32 of the Modal run e2e36.

- E36-01: OpenCode builders were refused plain calls (`ls`, `id`, `rm`, `git`, `pytest`, tool `search`, `execute`, `readdir`). The unmatched call benched the builder for 4 hours and the next builder failed the same way. Now a repeated read only call becomes a panel vote on a new Yes rule.
- E36-32: one `provider.rate-limit` read `usage_limit` in the run line and `refused` in the agent table. Now it is `usage_limit` in both.

Place in the owner's flow: goals build tasks in parallel (the builder step). In shadow mode the panel stands in for the owner. The new lane (`deploy/amendlane.py`) runs in the panel steps after the loop and makes the vote and the rule write automatic.

## Current state

Reproduced on this Mac with fixtures (tests/test_g0702b_unmatched_calls.py, failing on the old code, passing now).

- The repo rules.yaml has `oc-ask-shell` (every shell call asks). A root with no such rule gives `No rule gave Ask me first` for `id` and `ls`. The block record keeps only the type and the command word (umwayi/goalstate.py `block_words`).
- Git case (line 1237): `git add rules.yaml` is refused by `oc-no-guard-shell` because the command holds the owner word `rules.yaml`. The line named only `tool_shell (git)`. The check entry now keeps `matched word: rules.yaml` (umwayi/rules.py `rule_hit`, owner's word from rules.yaml, never a word of the call) and `say_blocked_call` prints it.
- umwayi/amend.py had proposals, votes and apply for changed rule text, but nothing counted unmatched calls and nothing called the vote in the loop.
- E36-32: `verdictwhy.exit_class` read `provider.rate-limit` as `other` (no hyphen needle), `refusalnote.exit_word` as `unknown_exit_2`. The run line took usage_limit from the route fact when it was set. `after_block` then ended a run that had an earlier unmatched call as `tool_blocked_by_rule`, which the table shows as `refused`.

## Decisions log

- Count from the logbook: `amend.unmatched_shapes` reads `No rule gave Ask me first` entries of the gate (platform, type, command word) within 14 days. A shape needs 3 calls on 2 supervised runs (the existing MIN_HARMS and MIN_TASKS).
- Only read only shapes can be proposed: shell words `ls id pwd whoami pytest` and `git status/log/diff/show/rev-parse/ls-files`; tool types `tool_search tool_readdir tool_list tool_ls`. Not proposed: `rm` (destroy data stays the owner's), `execute` (runs code), `curl`, anything unknown. For these the old 4 hour bench stays.
- A shell Yes rule is written with a companion No rule for `&& || ; | backtick $( > <`, because a start-of-command match would otherwise allow `ls; rm x`. No beats Yes in the rule order, so the guard rules and the always owner stop keep working.
- Vote: two judges of two platforms through `deploy.amendvote.start_vote`. One reject ends it.
- Apply in shadow mode only (owner, 2026-12-25): backup `rules-before-A-NNNN.yaml` first, validate, append to the ROOT's rules.yaml, `review_by` 60 days. No veto wait (nobody is there). STOP-AMEND stops all. The owner's rules.yaml in this repository is not touched; the test compares its hash.
- Bench for a votable call is 20 minutes, not 4 hours.
- E36-32: add `rate-limit`, `rate_limit`, `ratelimit` to the usage_limit words of `verdictwhy` and `refusalnote`. `after_block` returns when the exit class is usage_limit, so `after_exit` says usage_limit and swaps the builder. A rule block still ends as `tool_blocked_by_rule`.

Sources (fetched 2026-12-26):

- https://opencode.ai/docs/permissions/ : "If no rule matches, OpenCode uses `ask`." Emulated: narrow patterns for read only commands. Not emulated: a prompt per call (no person in shadow mode).
- https://code.claude.com/docs/en/permissions : "Rules are evaluated in order: deny, then ask, then allow." Emulated: deny first, so No rules beat the new Yes. Also: "a rule like `Bash(safe-cmd *)` won't give it permission to run the command `safe-cmd && other-cmd`." Emulated by the companion No rule, because the umwayi matcher does not split commands.
- https://resilience4j.readme.io/docs/circuitbreaker : unfetched in this session (named in the task spec). The idea used: one failure type counts once, one word.

## Open questions

- `rm` and `execute` calls stay benched for 4 hours. Owner decision: allow `rm` of files inside the task worktree through a path rule, or let the builder card tell builders to use edit tools.
- A Yes rule lapses after 60 days to Ask me first. Its block then names the rule, not `none`, so it is not counted again. A renewal path is not built.
- The floor revert of `amend.floor_check` covers changed rule text only, not new rules. A new rule is removed by `repeal`.
- Next Modal run: look for `Amendment A-NNNN proposed for rule auto-yes-opencode-ls (N unmatched calls on M runs ...)`, then `the panel voted, result accepted`, then `applied in shadow mode ... (backup rules-before-A-NNNN.yaml first)`, and no repeat of `refused the call tool_shell (id)` with a 4 hour bench. The agent table shows `usage_limit` for every Bedrock OpenCode rate limit.
