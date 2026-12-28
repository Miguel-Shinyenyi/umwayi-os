# Research G-0720c: a failed CI of the loop's own pull request reaches the fix try (Q-1783, E47-02, guide G-0414 note 5)

## Purpose

In e2e 47 the checks of own pull request #588 ended red at 00:50:23Z. The panel's fix try (kept vote, judges said scope and wrong_behaviour) began at 00:50:58Z with the judges' words only. The CI step then said `GitHub did not accept the rerun ... The one fix try of the failed shard starts in this pass` at 00:51:05Z, met a busy goal lock (the panel's try held it) and the slice drained at 00:52. No builder was ever told the failing tests. At 01:04Z the line `Own PR #588 waits: CI failed 4 check(s)` was still there. Where in the flow: the fix try of a task in review, shadow mode, no user.

## Current state

- Before: two separate fix paths read two separate event kinds. The panel path (`panelstep.fix_after_reject`) wrote a `panel_reject` event. The CI path (`goalci._second_failure`) wrote a `ci` fix event with the test ids. The packet (`goalfix`) already merges both, but only when both events exist. The panel path never read the CI.
- Now: `fix_after_reject` first reads the failed shards of the same head (`goalci.panel_ci_failure`, reads only, none while a run is going), records them as the one CI fix of that head (`goalci.note_panel_fix`), and runs the try. The packet holds the failing tests and the judges' words together. The CI step sees `fix` for the head and starts no second try. A try that does not start records `unstarted`, so the CI step may still use its one try (`note_panel_unstarted`).
- Not changed: the CI step's own timing (it still runs in each loop pass), the vote read while checks run, guard files.

## Decisions log

- One try with both packets, not two tries: the cap of three failed tries is not spent twice for one head.
- A head with no vote yet keeps the CI path as before (it starts at the next loop pass). The panel path already fires when CI ends because the kept vote is read then.
- Research (fetched 2026-12-28):
  - GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : "if there are failed required status checks or conflicts with the base branch, the pull request will be removed from the queue". Emulated: a failed check is acted on at once and named, and is not left until a review step.
  - Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html : "Since C failed, Zuul will report its failure and drop C from the queue, keeping D and E". Emulated: the failure is reported with the change, and one failure does not stop the others. Not emulated: dropping the change from a queue.

## Open questions

- When no vote exists at CI end, should the driver start the CI fix try inside its own pass instead of waiting for the loop? Recommendation: wait for the next e2e line before adding a second start path.
- Live line to look for in the next Modal run: `Goal G-... task T-..: ... CI failed: tests....` in the fix packet of a panel fix try, and no later `CI: this head of pull request #N already had its one fix try` line without a try before it.
