# Research g0705a: a refused chained call must not end a fix try

## Purpose

E37-06, E37-07 and E37-05 of the e2e37 run. Builders keep making chained shell calls (`cd x && ls`, `grep a f | head`). The owner's No rules `builder-no-chain` and `oc-build-no-chain` refuse them, and no vote can change a No. Each block then ended a fix try as a failed try with no check run (G-M0129 and G-M0083, 2 of 3 tries used). The rules stay untouched. The fix is in what the helper is told and in how the try is counted.

Where it sits in the flow: step 5 (tasks built in parallel) and the fix try that handles what slips. The fix makes two things automatic: the helper is told the allowed form at once, and a try that only met a refused convenience call is not spent.

## Current state

- umwayi never stops a helper at a block. `goalrun.py` `after_block` runs after the helper has exited on its own. Evidence: the claude-code try of e2e37 ran 92 s before the block lines. So a "run that continues after a block" is the helper's own session, and what it reads on the deny decides whether it retries or gives up.
- Reproduced locally with the real hook `adapters/claude_code/hook.py` and a planted root holding the owner's rule text. Old reason the helper read: `umwayi: No (rule builder-no-chain). ... Allowed next: do not do this; ask the owner to do it, or to change the rule.` That is a dead end, so the helper quits with no commit and `after_block` ends the try.
- The OpenCode plugin (`adapters/opencode/plugin/index.js`) throws one fixed text, `DENIED`, for every deny. `tests/adapters/test_opencode_plugin.py` pins that text and pins that no other text is thrown (a guard). It is not changed here.
- A blocked fix try wrote a `fix_try` event with result failed (goalrun `move`), so `goalfix.failed_tries` counted it. PR 574's free restarts (`FREE_RESTARTS`) only covered tries that wrote no `fix_try` event.
- The swap line printed twice per block because `after_block` and `move` both called `swap_on_rule_block`.

## Decisions log

1. Gate reason (`adapters/common/umwayi_gate.py`): for a No by a rule whose id holds `no-chain`, `Allowed next` names the allowed form: one command per call, no `&&`, `;`, `|`, redirect or `cd`, read and search tools, then separate calls. The rule and its No stay. Claude Code shows this reason to the model. Source (fetched): https://code.claude.com/docs/en/hooks, "Claude Code reads the JSON decision, blocks the tool call, and shows Claude the reason." and "the tool call is blocked and Claude Code continues."
2. Builder card (`goalrun.BUILDER_ONE_COMMAND`): the allowed form first, with the examples that were refused live. `BUILDER_NO_CHAIN` stays word for word (the owner's line, pinned by `tests/test_muse_try_05.py`).
3. A fix try that a No rule block ended, with no check run, in shadow mode, is not counted. It writes a `block_free` event (new kind in `goallog`) and no `fix_try` event. `run_fix_try` then applies `bound_free_restart` (the PR 574 counter, `FREE_RESTARTS` = 3, cause word `tool_blocked_by_rule`). The fourth block counts as one failed try, so the cap of three still ends any loop. Emulated: a retry scheduler that does not charge the retry budget for an infrastructure refusal, and that bounds the free retries (Kubernetes Job back-off, already used by G-0702a). Not emulated: lifting the No rule.
4. The next packet carries the refused call (fixed words) and the allowed form (`goalfix.free_block_lines`, labelled data, newest two blocks).
5. The slice line `a tool was blocked ... the builder was told` names the allowed form for a chain rule.
6. E37-05: one swap line per block (memo of agent and block words on the run).
7. Not built: ending a run only after N refusals of one rule. umwayi has no seam that stops a helper at a block, and the helper already retries inside its own session when the reason shows the allowed form. The `FREE_RESTARTS` bound plays that role between tries.
8. Local CLI run of `claude -p` or `opencode run` with a deny hook was not done: it would use the owner's signed-in session. The hook output was run for real instead, and the hook doc was fetched.
9. Source https://opencode.ai/docs/permissions fetched: it says only "Any `deny` denies the operation; otherwise any `ask` asks; otherwise the operation is allowed." It does not say what the model reads after a deny. Unproven for OpenCode.

## Open questions

- OpenCode builders still read the fixed `DENIED` text. Owner decision (guard test): let the plugin throw a second fixed text `CHAIN_DENIED` when the hook's reason names a `no-chain` rule. Queue row text: "OpenCode plugin: throw a fixed chain text with the allowed form for a no-chain deny; update the pinned test in tests/adapters/test_opencode_plugin.py".
- Live check for the next Modal run: `ended on a call that rule ... refused and no check ran, so it is NOT counted`, `free restarts N of 3 (tool_blocked_by_rule)`, fix tries still `of 3` with no `Fix tries: 2 (2 failed)` after two chain blocks, and one `is swapped out for 5 minutes` line per block.
- `gate.py` is also edited by the GATE lane; the hunk here is small and local.
