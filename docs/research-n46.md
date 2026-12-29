# Research n46: body 413 retries and the size of the task files (e2e56)

## Purpose

In e2e56 three goals halted after three tries each. G-M0211 T-01 met the Bedrock proxy limit twice: u-bedrock-aider-gptoss120b (preflight, 669327 bytes against 512000, log line 855, free) and u-bedrock-aider-qwen-coder (1043102 against 1024000, line 881, counted as try 2). The task file umwayi/goalrun.py is 677233 bytes.

## Current state

1. Cause A1. The swap after a 413 (`swap_proxy_body_agent`) marks the agent and its Bedrock siblings out for 30 minutes, but keeps one builder drawable. When no non Bedrock builder was free, the next agent was another Bedrock Aider agent. The draw never looked at the size of the task files, so an agent with a 512000 byte cap was drawn for a 677 KB file. New: `aiderbedrock.holds_files` and `_Run.body_too_small`; `redraw_benched` replaces such an agent and filters the candidates.
2. Cause A2. `end_on_proxy_body` made the second refusal with another agent a counted try. The log shows the refusal had lowered the cap of the model (1024000 to 996706), so the next request was a new one. New: a refusal that taught a smaller cap (`learn_413`, `learn_cap_400`) is a free restart. `FREE_RESTARTS` (3) still bounds it. A refusal that teaches nothing, from another agent, still counts.
3. B, fix_scope (lines 746 and 1134). The refused path is kept only in the owner's why file, not in the log. The nearby test failed at 705 on `tests.test_docs` (generated docs stale), then the fix try ended `fix_scope`: the diff held a closed class (test, workflow, rules, budget or guard, `goalrun.fix_scope_word`). The refusal is correct by design. The fix brief already lists the task files (`goalfix.history_lines`, `fix_scope` line) and `BUILDER_REGEN` tells the builder to run the docs build. Nothing was changed. Open: name the failing nearby test in the brief as "fix the code, not the test".
4. C, rules_said_ask (e2e57 lines 229, 241). Every `rules_said_ask` end in goalrun is the `goal_start` check. The log names no agent. With the owner's Mac rules.yaml, `rules.check` answers Yes for goal_start of u-opencode-build, u-bedrock-opencode-minimax, u-bedrock-aider-qwen-coder, u-bedrock-aider-gptoss120b, u-codex-build, u-copilot-build (builder), u-codex-tester3 (tester) and u-guide (guide), and Yes for agent_run of u-codex-tester, 3, 4 and 5. So the Ask came from the old Volume copy, replaced by the seed on 2026-12-29. No rule text is needed.
5. D, already_done with no proof. It exists: `_Run.satisfied_without_change` (goalrun.py:6735) runs `recorded_checks` and needs at least one and all pass before the line "every check ... passes" is said. `already_done_again_unproven` (goalrun.py:8416, N-21) counts a second claim at once when files are off main and the branch holds no work. `publish_kept_satisfied` (goalrun.py:6751) sends a branch with work to review. Not built: the e2e56 G-M0200 tries (lines 602, 674, 718) had a branch with a commit; why `publish_kept_satisfied` said False is in the `kept_no` line (Q-1914), which the e2e56 log does not hold. Queued as Q-1959: read that line on the next run.

Where it sits: tasks of a goal build in parallel and merge in order; the fix try. The fix makes automatic: the draw of a builder that fits the task, and the restart after a 413.

## Decisions log

- Free by progress, not by agent: the cap table changed, so the request changed. Bounded by FREE_RESTARTS.
- The filter reads only Aider on Bedrock rows (the preflight is theirs). Other agents are never skipped.
- The first start redraw (`redraw_at_start`) is n45's and is untouched; a first build is covered when `redraw_benched` runs in `prepare_role`.
- No rule or owner file was edited.

## Open questions

- Should all Bedrock caps drop by the overshoot of one refusal, as the Aider overhead is shared? Recommendation: wait for one more run; a model by model cap is safe and bounded.
- Live check on the next Modal run: the line `Draw: the builder u-bedrock-aider-gptoss120b ... is not drawn (its body cap is under the size of the files of this task)` for a goalrun.py task, and no `this try is counted` after a `body cap ... now` line.

## Research

RFC 9110, section 15.5.14, fetched 2026-12-29, https://www.rfc-editor.org/rfc/rfc9110.html#name-413-content-too-large : "The 413 (Content Too Large) status code indicates that the server is refusing to process a request because the request content is larger than the server is willing or able to process." The server may close the request. Emulated: the 413 is the server's limit and not the client's fault, and a client sends a smaller request, not the same one again (the cap table lowers and the prompt is refitted). Not emulated: Retry-After handling, because the proxy sends none.
