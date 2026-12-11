section: Goal loop
title: What the Part C rows cover and what they leave
number: 406

- One fix try on a code conflict (Q-0174, Q-0197, goal G-0127) is the task branch of G-0127 applied here. It ran with fake helpers only.
- The loop marks its own open draft ready, once (Q-0180, goal G-0131, owner 2026-12-12). The guard test allows that one call and still refuses any merge or push word. It was never run against GitHub.
- A plan refused on an Ask me first is planned once more after a rule answers Yes (Q-0104). The rules are asked about the action type and the first command word only, so a rule that looks at the whole command may answer otherwise for the real call.
- Q-0189: a scope failure now names its files and a failed helper its exit code, in the owner's why file only. The last five lines of a failed child's error output go there too. That output is what `umwayi agent run` wrote; whether a helper's own error text reaches it depends on the helper.
- Q-0198 is closed with no change (owner, 2026-12-12): a fix try may change no test, also not one the plan lists. A task that changes a behaviour on purpose must get the old test right in its first build; when it does not, a person fixes the test.
- Goal G-0098 (the tester's reason) is not applied: PR 355 keeps the tester's line in the why file another way, and the two do not fit together.
- The loop's own fix try is for a failed task. A stopped task still halts its goal.
- A fix try takes the run lock alone, so the loop's own fix try waits for every other task run of the root.
- The owner list is said by the loop that waits. A loop that is not running says nothing; `deploy/review.py` gives the same facts for a root.
- The terminal session on Modal relies on the Volume being committed when the session's container ends. That was not seen.
- Goal pull request mode (`"goal_pr": "goal"`) publishes and marks ready only. A conflict with main, a red check and a fix after review are not repaired on a goal's pull request: the loop says it waits. A fix try of an earlier task leaves that task's branch off the straight line, and the goal is then `not_straight` until a person sorts it.
- In that mode the pull request's text is each task's own text one after the other, and it is written when the pull request is opened: later tasks are commits, not new text.
- In goal mode the loop says one line for the goal's pull request and runs none of the repair steps of a task's own pull request (the conflict step, the CI step, the ready step).
- Not tested: git older than 2.38 (the merge check uses `merge-tree --write-tree`; on an older git that command fails and the step that uses it refuses), and a computer with no `fcntl` (Windows), where the queue lock, the budget step and every goal lock refuse.
- Review points of the guide that are not built: the content check of a regenerated file after a hand merge (pull request 356), one test that plants a flake and a spent fix count together (pull request 360), the wording of goals.md against the review queue note (pull request 359), and measured times in `tools/ci_shards.json` in place of the 19.5 second place holders.
