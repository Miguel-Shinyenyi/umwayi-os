# Research for G-0681b (owner directed text in shadow mode, e2e33)

## Purpose

In e2e33 (shadow mode, no user) the log still said `Waiting for you ... umwayi goal answer` 18 times, printed the Owner list in full five times (6, 7, 9, 15 items), told the owner to run `muse login` and `aws configure`, and said `The retry waits for the owner`. The question: how do proven systems keep a person out of a flow that a rule can handle, and keep a status list short.

## Current state

Merged and tested in `tests/test_g0681b_owner.py`. `needsyou.owner_cause(..., shadow=True)` returns None for causes in `needsyou.SHADOW_ROUTED`; `worktree_cap` is a PANEL row; `goalloop._shadow_panel` keeps every routed wait off the owner list and says it once as `Handled by the panel (shadow mode, no user)`; `panelstep.shadow_fix` files the gap row for `config` and `leftover` waits; `panelstep.left_line` says `waits for the panel's next pass`; the login repair sentence is a fixed cause line (`container.SIGNIN_AUTO`). Still the owner's: money, a key, a security control, a guard file, a closed pull request. A real account sign in cannot be done by the panel: the line says the check runs again next slice and a lasting gap is one gap row.

## Decisions log

| Question | Choice | Source (https) | What was copied |
| --- | --- | --- | --- |
| When does a person get paged? | Automation runs first or beside the page; a person only for what it does not resolve | https://www.pagerduty.com/resources/incident-management-response/learn/runbook-automation-incident-response/ | Every cause with an automatic route (gap row, retry) never reaches the owner list; the owner list holds only the classes that stay human |
| Who owns a repeated retry? | A level-triggered controller compares desired and current state each pass and acts again | https://kubernetes.io/docs/concepts/architecture/controller/ | A wait is re-read each slice and routed again (gap row written when missing), instead of one printed command for a person |
| What happens to a ticket nobody answers? | A scheduled bot comments, labels, then closes after a set time | https://docs.github.com/en/actions/tutorials/manage-your-work/close-inactive-issues | Same shape as the 24 h panel day and the stale goal close; one line per step |

- 2026-12-25 (G-0681b): `worktree_cap` became a PANEL row (its old text said the owner chooses; the loop reclaims clean worktrees itself). Pins `test_the_owners_causes_stay_the_owners` changed on purpose: no guard loosened, money, keys and security rows stay OWNER.
- The ledger asked that the `Ask me first` text of the fix try not say `counted` when it was: in shadow mode the line now reads `was NOT counted` with no owner wording; outside shadow it is unchanged.
- `python3 -m deploy.websearch` returned nothing (no `ddgs`), so the WebSearch tool was used; the Kubernetes page snippet did not show the words `level-triggered`, so only the loop idea is cited.

- 2026-12-25 (G-0681b, follow up): a helper that stays not signed in over 24 hours across slices becomes one gap row (cause word `config`, `container.signin_gap`, the first sight is kept in `.umwayi/signin-since.json` beside the readiness marks, one row per helper; a row closed with the helper still not signed in is queued again 7 days after it was queued, same title, `container.SIGNIN_AGAIN_S`). The helper is already benched by its `sign_in` readiness mark for 24 hours (`roleseats.LOGIN_S`), so nothing new is benched.
- `Loop: no plan was made. Ask me first: the planning run ... did not start` (N7-B4) comes from `goal.py` (`next_goal`), not from the loop function. In shadow mode it now says the queue row stays and the next plan pass tries again.
- Named actions (publish, push to main, money) stay owner only in shadow mode. Checked: `rules.yaml` has the No rules `no-money`, `no-money-amount`, `no-push-main`, `no-publish`; `shadowresolve.ask_ok` answers only a block whose answer was `Ask me first` and refuses every No, and `STILL_USER` lists them. A No block is never answered: the panel files its block as a task row (`gapfeed.feed_rule_block`, G-0671), which answers nothing.
- Fix try wording: the old text `no fix try ... was counted` was read against `goal.fix_run` (`counted` is true only when the try events grew by one). It says not counted exactly when no try was used, so the change is wording only (shadow mode says `was NOT counted`, no `Ask me first`).

## Open questions

- The panel cannot renew a sign in. Is a 7 day wait between two gap rows for one helper the right pace?
