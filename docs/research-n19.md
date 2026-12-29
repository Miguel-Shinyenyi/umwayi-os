# Research n19: goal creation plans while a pull request is open

## Purpose

Queue row Q-1864, owner decision 2026-12-29: planning may run while a pull request is open. Builds and publishing still wait under the one open pull request rule. Before, the plan lane held its fill with `Goal creation pass: held ... a pull request is open`, so no second plan was made while one pull request waited for CI and merge, and the queue idled.

Flow placement: modules -> goals, goal creation (the plan lane). The fix makes the next plan automatic while an earlier goal's pull request is in review. Builds and the publish step (tasks built and merged in order) are unchanged.

## Current state

- `umwayi/goalloop.py` `_fill_hold` returned `a pull request is open` when `_pr_open` was true. It now says one line per open pull request and goes on to the cap checks. An unreadable list still holds.
- `_waiting_plan_hold` held on any open pull request (`a waiting plan`). It now holds only when the list cannot be read; the file overlap rule of the same function stays.
- Unchanged: the cap `_fill_cap` (3 ready plans, the panel's plan vote still runs), the one pull request rule at publish (`umwayi/goal.py` `_publish_checked`, `goalpr.slot`), `_keep_ready`, which never read the pull requests.
- Line: `Goal creation: planning goes on while pull request #N is open (planning writes no pull request).` Once per number through `note_once`.

## Decisions log

- Smallest change: remove the hold, do not add a second path. Planning writes a plan file and no branch, so no second pull request can come from it; the only place a pull request opens is publish, which still waits.
- An unreadable list keeps the hold: the plan lane cannot then say which pull request is open, and the line would be false.
- Sources. Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html, fetched this session: changes in a shared queue are tested in parallel on the assumption that the changes ahead will merge, and each merges only after the one ahead of it. GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue (already cited in docs/research-n17.md, not fetched again): queued pull requests are checked ahead and merged in order. Emulated: work ahead of the merge goes on, only the merge (here the publish) is serialized. Not emulated: speculative building on top of an unmerged change; builds still wait.

## Open questions

1. Should a plan wait for the panel's vote while its predecessor is unmerged, and should it be re-based if that merge changes the files it names? Recommendation: yes as now; `goalfiles.overlap` already holds a row that names a file of a waiting plan.
2. Should an unreadable pull request list also let planning go on? Recommendation: no, keep the hold until a run shows it often.
