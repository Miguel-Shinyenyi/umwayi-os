# Research G-0714d: umwayi merges its own pull request

## Purpose
Owner order: umwayi merges its OWN pull request. In e2e40 pull request 579 (G-M0144) was green and clean from about 01:08Z and the guide merged it at 01:16Z. The panel never ran the merge. Also: asks that sat past 24 h (E40-01), loops idle while the lane voted amendments (E40-10), a guard refusal with no guard name (E40-05), a codex builder blamed for an opencode rule (E40-06), the shadow `Waiting for you` line (E40-07), duplicate scan goals (E40-09).

## Current state
Cause of E40-13, read in `deploy/driver.py`: the review lane ran `judge_new` and `merge_judged` once at the start of each round. `checks_still_run` passed 579 over while its checks ran. A round repeated only when a NEW pull request or plan appeared, so nothing looked at 579 again until the final panel steps, after the guide had merged it. Fix: `pull_waits_in_lane` now ends the queue step when a passed-over pull request has no running check (`own_ci_done`, one look per 30 s); `own_pr_pass` runs at the end of the lane and of the panel steps, re-polls pending checks for at most 10 minutes (never past the slice deadline less 60 s), then calls the judging and merge steps. A pull request still pending at the end is said once (`Own PR #N waits: CI pending N check(s)`) and the next slice takes it. A first body line `Owner stop: yes` stays for the owner or the guide and says so.

## Decisions log
- Merge queue way: the change merges when the required checks pass, not at a fixed time. Emulated: poll then merge. Not emulated: batching and speculative merge of several pull requests.
- Asks: earliest deadline first (an overdue or renewed ask goes before the reason order).
- Amendment votes: a time share of 300 s per pass while a plan or ask waits; the rest stays open for the next pass.
- Rule attribution: the rule's own matcher (`platform: opencode`) decides when an entry carries no run id.
- Scan rows: rows that name the same file are held, not merged into one goal text (see Open questions).
- Sources fetched 2026-12-27:
  - https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : "GitHub will merge all these changes into the `base_branch` once the checks required by the branch protections" pass.
  - https://zuul-ci.org/docs/zuul/latest/gating.html : "only when a change is confirmed to work without disruption is it merged."
  - https://bors.tech/documentation/ : "Run the test suite and push to the base branch if it passes."
  - https://en.wikipedia.org/wiki/Work_stealing : "When a processor runs out of work, it looks at the queues of the other processors and \"steals\" their work items." Emulated in part: an idle review slot reads a pull request whose checks ended before the next queue row. Not emulated: stealing queue rows between loops.

## Open questions
- Merging two scan rows that name one file into ONE goal text is not built; the second row waits until the first goal is done. Queued as a task.
- Why 3 plans waited ("held by a waiting plan") is only bounded here (the amendment cap), not fully solved: two judges gave no research and their votes count as none.
