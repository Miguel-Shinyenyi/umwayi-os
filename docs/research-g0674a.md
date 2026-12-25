# Research for G-0674a (judges and panel log)

## Purpose

The rows F3, B1, X14, F4, B8, F11, Q-1334, Q-1339, Q-1312, Q-1313, Q-1333, Q-1335 and C7 of the e2e 31 ledger were built after a search for how proven systems solve each one. The search used the free tool (`python3 -m deploy.websearch`). The items were stored with `umwayi/research.py` `append` in a temporary store (R-0001 to R-0007, 2026-12-25, who `g0674a-researcher`). Rule: [the research rule](panel.md).

## Current state

| Row | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| F4, B8 | A judge that accepted the same plan is not asked again when a recheck note is added; the silent and the rejecting judge are asked (`judgecache.get_accept`) | https://enaxia.com/blog/exact-sha-merge-queue-proof/ | Confirms the idea: a check that passed on the exact same input is not run again. |
| F4, B8 | The recheck note still goes to the judges that are asked | https://www.rand.org/content/dam/rand/pubs/tools/TLA3000/TLA3082-1/RAND_TLA3082-1.pdf and https://en.wikipedia.org/wiki/Delphi_method | Partly. Delphi gives controlled feedback to every panelist. Only the judge that disagreed needs it to change its mind, an accept has nothing to change. |
| Q-1335, Q-1333, C7 | The plan or row that holds the most tasks is taken first, and the order is printed | https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue | Confirms that a queue has a stated order and that a change at the top is a visible event. It names no rule for what goes first, so the rule is ours. |
| F3, B1, X14 | One word set for a helper that does not sit: `not_known`, `not_signed_in`, `off` | https://gateway-api.sigs.k8s.io/geps/gep-1364/ | Confirms. A condition is true, false or unknown, and unknown means the controller cannot determine the state. A failed usage call is `not_known`, not `not_signed_in`. |
| F11, Q-1334, Q-1339 | The OpenCode judge keeps its session over ACP `session/load` (`opencodesession`); no `opencode run --session` is started | https://agentclientprotocol.com/protocol/v1/session-setup and https://opencode.ai/docs/cli/commands/ | Confirms that ACP restores a session by id. The page for `opencode run` gives the flag list only by `--help`, and nothing in the code starts that command (see the Decisions log). |
| Q-1312, Q-1313 | A shadow row settles from the outcome: a task that failed is a No; a merge row whose tasks needed a fix try is `fixed_later` | https://enaxia.com/blog/exact-sha-merge-queue-proof/ | Partly. The same canary idea as `shadow._plan_outcome` (judge a decision by what happened). No outside source names `fixed_later`. |

## Decisions log

- 2026-12-25 (G-0674a): F4/B8. `judgecache.plan_key` names the input without the notes of a recheck. An accept is kept under it and reused in `panelstep._vote_text._prep` when a note, another judge's codes or a scope note was added. A reject, a silent judge and an unclear one are asked again. The test `test_the_note_of_a_recheck_is_part_of_the_input` in `tests/test_g0640_panel_waste.py` was changed on purpose: it said both judges are asked again. No guard was loosened: a plan with two accepts still needs the same two accepts.
- 2026-12-25 (G-0674a): F11. There is no code that starts `opencode run --session` or `--continue`. `umwayi/agents.py` line 1826 allows only `opencode acp` ("never `opencode run`"); `deploy/container.py` line 2850 builds `opencode run --standalone -m MODEL PROMPT` for the sign in probe only, with no session. The OpenCode judge does keep a session: `agents._acp_run` loads the last id (`opencodesession.saved_id`). The log said `none (judge run)` because `helpersession.PLATFORMS` has no `opencode`. `judgeprime.session_state` now reads that id: `resumed`, `new` or `none`.
- 2026-12-25 (G-0674a): F3/B1/X14. The usage check line drops the scrubbed `(<redacted>)` text and carries `state not_known`. The panel short line names the helpers that sit out with their word. The scrub itself (`scrub_head`) was not changed.
- 2026-12-25 (G-0674a): Q-1312/Q-1313. `shadow.settle` sets `fixed_later` from the `fix_try` events and judges an answer row by the task outcome in shadow mode (`failed` is a No).
- 2026-12-25 (G-0674a): Q-1333/Q-1335/C7. `revet_plans` takes the plan with the most tasks behind it first and prints `Panel pick order of N waiting plans`. `goal._next_row` prints `Goal creation: row pick order`. A plan whose marker file cannot be written now says `marker_unwritable`.

## Open questions

- Delphi gives feedback to every panelist. Skipping a judge that accepted means the accept judge never sees the reject reason. The owner asked for this; if a changed mind of an accepting judge is wanted, `get_accept` can be turned off for rechecks.
- No source was found for the rule "the plan with the most tasks behind it first". It is the same rule `goal._next_row` already used for gap rows.
- The OpenCode session on the real Modal image was not run here: `resumed` is read from the saved id file, not from a live run.
