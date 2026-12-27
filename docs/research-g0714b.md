# Research: the owner decisions of 2026-12-27 (G-0714b)

## Purpose

The owner answered the researched open questions on 2026-12-27. This file records what was built, what was copied from proven approval gates,
and the live lines the next Modal run must show. Where in the owner's flow: panel chat, main goal, modules, goals, tasks. The owner file write
rule sits at the step "plan or merge approval" (a gate in front of a write); the Sources check sits at the builder step; the ask timer at the wait
step; the plugin at the guard adapter of a helper's tool call.

## Current state

Sources fetched on 2026-12-27:

- Kubernetes admission control, https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/ : "If any of the controllers in either
  phase reject the request, the entire request is rejected immediately and an error is returned to the end-user." Emulated: a write nobody admitted
  is denied, never admitted by silence (the ask timer never approves; an owner file write without the Yes row is refused). Not emulated: webhooks,
  mutating phases.
- GitHub deployment review, https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments : "Once a job is
  approved (and any other deployment protection rules have passed), the job will proceed." and "If a job is rejected, the workflow will fail."
  Emulated: a job waits for a named reviewer; here the write waits for the owner's Yes row. The page does not say what happens to a review nobody
  answers, so the ask timer keeps its own rule (denial, plus one open question). Not emulated: a reviewer list, a wait timer.
- Change management, https://en.wikipedia.org/wiki/Change_management_(ITSM) : "to ensure that standardized methods and procedures are used for
  efficient and prompt handling of all changes to control IT infrastructure". The page names no approval board, so nothing more is claimed from it.
  Emulated: a written record of each change (the open question file) before it is made.

What was built, with the live line the next run must show:

| Item | Change | Live line |
| --- | --- | --- |
| Q-1622 Sources check | `goalrun.check_builder_report`: `end_on_proxy_body` first, then one re-ask (`start_role_again`, `source_reask`); only a second miss is a refusal, bound `SOURCE_REFUSALS_MAX` kept | `Sources: the builder report names no stored research id, so the builder is asked once more in the same try` then `the re-ask was answered with a stored research id` |
| Q-1623 Q-1492 plugin | `adapters/opencode/plugin/index.js` throws the hook's `reason` when exit code and decision agree and the line is plain; else the fixed text. A guard adapter: owner stop | an OpenCode block in the run log that names `Allowed next:` of the rule |
| Q-1624 openqlane | an unparseable answer is asked once more with a new nonce, then `none`; `tried.json` keeps `ROW#1` and `ROW` | `the guide's answer was not in the fixed shape, so it is asked once more with a new nonce` |
| Q-1625 ask timer | `goalstate._deny_task` calls `openq.file_ask_ended`: one question, recommendation keep the denial, never an approval | `Open questions for you (owner files): N` after an `Ask ended` line |
| Q-1626 owner files | `panel.never_delegated(approved=)`, `guardask`, `panelstep._approved` and `_consume_owner_rows`, `amend.owner_question` and `owner_approval`, `deploy/amendlane.py` | `rules.yaml is an owner file, so open question Q-nnnn waits for the owner's Yes. The rule is NOT written.` and, after the Yes, `applied in shadow mode` |
| Q-1454 | a test: a guard only PR in shadow mode is not blocked and gets a backup; an owner file PR needs the Yes row | `Panel: backup ... written for pull request #N` |

Code: `umwayi/panel.py` is a guard file. `umwayi/goalrun.py`, `umwayi/guardask.py`, `umwayi/amend.py` and the plugin are owner stops by the rule
"only docs and tests merge on green". Tests: `tests/test_g0714b_owner_decisions.py`. Existing pins updated in the same commit:
`tests/adapters/test_opencode_plugin.py` (the plugin now throws the hook text; `message_for`), `tests/test_g0631_shadow_backups.py`,
`tests/test_g0709p1_panel_owner_files.py`, the derived table of `docs/panel.md` (G-0648), and the amendment tests (`tests/owner_yes.py` answers
the open question the way the owner does).

## Decisions log

- The approval is by file for a merge (a PR cannot be matched to one exact change) and by the exact change for `rules.yaml` (the key of file, old and new text). One Yes covers one write: the row is closed after the write.
- `openq.MAX_CHANGE` is 4000 characters for the old and new text, because a rule block is longer than a field of 600.
- The ask timer question uses the stored research item of the Kubernetes quote above (stored by code with `who` `umwayi`); it never writes an owner file.
- A guard adapter change (the plugin) and the guard files change only with this PR's owner stop; no value of a hook reason with the tool input is passed, because the hook writes none.

## Open questions

- The panel's answer to a builder's Ask me first write of an owner file path in shadow mode (`panel.may_answer`, `owner_path_block`, G-0631) still answers once after a backup. That is a task worktree write, not a merge or an amendment, so it was not changed here. Recommendation: a follow up task that holds it for the Yes row too.
