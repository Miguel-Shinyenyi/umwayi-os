section: Goal loop
title: Which Part C rows are not built, and what the loop's own fix tries do not cover
number: 406

- Not built: one fix try on a code conflict (Q-0174, Q-0197, goal G-0127). Its branch does not apply to the loop and publish code as they are now, and the guide had rejected it for a broken test.
- The loop marks its own open draft ready, once (Q-0180, goal G-0131, owner 2026-12-12). The guard test now allows that one call and still refuses any merge or push word. It was never run against GitHub: the tests use a stand-in.
- Not built: a plan that names the old tests a change replaces (Q-0198); the rest of the silent failures (Q-0189); a plan that retries once after a Yes rule appears (Q-0104).
- The loop's own fix try is for a failed task. A stopped task still halts its goal.
- A fix try takes the run lock alone, so the loop's own fix try waits for every other task run of the root.
- The owner list is said by the loop that waits. A loop that is not running says nothing; `deploy/review.py` gives the same facts for a root.
- The terminal session on Modal relies on the Volume being committed when the session's container ends. That was not seen.
