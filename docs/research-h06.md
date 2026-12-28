# Research h06: a dead pull request must not hold back a green one

## Purpose

In e2e50 green pull request #597 (both judges accepted, CI green, CLEAN) was not merged for about 40 minutes. CLOSED draft #595 of a
task that needs the owner (reason `pr_closed`) sat first in the number ordered list of `merge_judged`, and the pass returned after it.
This note says what changed, what is copied, and what was left alone on purpose.

## Current state

**Flow placement.** The fix sits in the panel steps after a slice: tasks built in parallel and merged in order, and the shadow mode panel
standing in for the owner. What is now automatic: passing over a closed pull request, going on after a cheap refusal, and not waiting for
the checks of a pull request that is refused anyway.

**Emulated.** A merge queue removes a failed or closed entry and serves the rest. GitHub: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
(fetched). Finding: in the failing CI example "the merge queue automatically removes pull request #1 from the merge queue", and the
other entries are not held up. The panel now does the same: a pull request that is not open is left out of the list, and a refusal
that cost no judge ask does not end the pass. Not emulated: speculative batching of several entries on one temporary branch.

**Changes.**
1. `Driver.live_pulls` drops CLOSED and MERGED pull requests from `loop_pulls`, `judge_new`, `panel_work`, `own_numbers`. GitHub not
   answering keeps the pull request. `merge_pulls` stays whole, so `record_merged` still sees merged ones and `merge_outside` never
   takes a closed own pull request for an outside one. One line per closed pull request and pass.
2. `merge_judged` goes on after a refusal that spent no judge ask. It returns after a merge, a veto window, or a pass that asked a judge
   (each vote costs helper runs). When every pull request was refused it returns how many were refused, as before.
3. `ci_running` (`shadow.py` and `ghbatch.py`, kept equal) is False when the state is not OPEN. `merge_judged` looks at the refusal and
   the day cap before it waits for checks.
4. `panelstep.merge` refuses a CLOSED pull request with the word `closed` before any gate or judge. The driver neither counts it against
   the day's asks nor remembers it as a refused head, so a reopened pull request is looked at again.
6. `mergewatch.take` runs after the guards. A head still ready one pass later is written once more, once, unless refused at that head.

**Found, not changed.** `deploy/panelstep.py` defines `WAITING` twice (line 51 `"waiting"`, later `"gap_slots_full"`). The later one wins
for the whole module, so the merge step returns `gap_slots_full` as its waiting word and the driver compares with the same name. It works
by accident. A fix should rename the second one.

## Decisions log

- 2026-12-28 item 5 (`_publish` slot count): not changed. `goalpr.open_numbers` lists `--state open` only. A task that needs the owner with
  reason `pr_closed`, or a failed task whose pull request is CLOSED, has no open pull request, so it is not counted already. A pull
  request that is open and whose task needs the owner still holds the one slot, as the owner rule says. Excluding it would break that rule.
- 2026-12-28 item 9 (`one_of`, `ci_two`, `main_two`): not changed. `goalci.one_of` returns the list whole only when more pull requests
  are open than `open_limit`. Both callers already drop pull requests that are not open. That state means the owner rule is broken
  (for example a hand opened pull request), and the loop waits and says so, while the panel lane still merges. Acting on the oldest would
  push main into a pull request the owner may not want. Tests pin "looks at none".
- 2026-12-28 item 2: a refusal after a judge ask returns, so one pass spends the helper runs of one vote at most.

## Open questions

- Should the second `WAITING` in `panelstep.py` be renamed? Recommendation: yes, in its own small change with the tests that pin
  `gap_slots_full`.
- Should the loop act on the oldest published pull request when more than `open_limit` are open? Recommendation: no. Say it and let the
  panel merge or the owner close one.
