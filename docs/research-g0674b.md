# Research for G-0674b (F12, B20, B23, F13, B3, F8)

## Purpose

Six faults of the e2e 31 log were fixed in the loop and the container: the research step grammar and the plan lock holder (F12), halted goals with no gap row (B20), the repeated wait for a free gap row (B23), a per slice module summary line (F13), the repeated sign in lines (B3) and the repeated switch lines (F8). Each design choice below was searched with the free tool (`python3 -m deploy.websearch`) and stored with `umwayi/research.py append` into a temporary store. Nothing here comes from memory.

## Current state

| Row | Choice | Source (https) | What was taken |
| --- | --- | --- | --- |
| F12 | `1 item`, not `1 items` | https://unicode-org.github.io/icu/userguide/format_parse/messages/ and https://better-i18n.com/en/blog/icu-message-format/ | A count plus a fixed plural word gives `1 items`; the plural form follows the number. `umwayi/research.py` already chooses the form from the count; `tests/test_g0674b_loop.py` pins it. |
| F12 | A busy plan lock names its holder and how long it has held it | https://kubernetes.io/docs/concepts/architecture/leases/ and https://www.golinuxcloud.com/operator-leader-election-explained/ | A Lease records the holder identity and a renew time, so a waiter can say who holds it and for how long. `plan_lock` writes `PID START` into the lock file; the wait line shows `held by process N for S s`. |
| B20 | A failed task that waits for a free slot is handled, not an owner step | https://fixdevs.com/blog/kubernetes-resource-quota-exceeded/ and https://www.ajayk.sh/blog/kubernetes-pod-pending-troubleshooting-guide/ | A pod blocked by quota stays Pending and is retried by the scheduler; it is a recorded wait, not a failure for a person. The failed task moves to the `Handled` list. |
| B23 | A wait is said once; a change of its counts alone is not a change | https://www.mdmhost.com/guides/journald-rate-limit-suppressed-messages-fix and https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands | journald drops repeated lines and says one `suppressed` line; a CI log folds a repeated group. The digest ignores `(N of M open, held by ...)`, and the gate line is said once per task and loop. |
| F13 | One summary line per slice with the order and the pull requests | https://bazel.build/run/build and https://docs.bazel.build/versions/3.1.0/skylark/performance.html | Bazel prints the targets and where the outputs are at the end of a build, and a critical path. The line lists goals from the core up, their task states and pull request numbers. |
| B3 | The late sign in pass prints only what is new | https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands | A CI log shows a step once. The early states are handed to the late pass (`said`), which skips equal answers. |
| F8 | A switch line is said once per pass | https://www.mdmhost.com/guides/journald-rate-limit-suppressed-messages-fix | Repeated identical messages are dropped, as journald does. `switches.say_once` keeps the pass's lines. |

## Decisions log

- 2026-12-25 (G-0674b): `failed_` words are not words the panel answers (`feedable` is false), so a failed task's wait is read from the loop's own record (`gapfeed.failed_wait`), not through `panel_wait`.
- 2026-12-25 (G-0674b): F8 keeps the `Switches:` first line (the states) and the `Switch:` lines (the spend promise): they are two forms, and the old log showed both. Only a repeat of one line is dropped. The log of a real run must show whether the owner still sees a second form as a duplicate.
- 2026-12-25 (G-0674b): the plan lock record is advisory text. The flock stays the lock; the record is read only after the lock is found busy.

## Open questions

- Whether the owner wants the `Switch:` per switch lines folded into the first line. That changes what the owner sees, so it was not done here.
- The summary line reads the logbook once per loop run; a very large logbook would make that slow. No measure was taken.

## Links

- https://kubernetes.io/docs/concepts/architecture/leases/
- https://www.golinuxcloud.com/operator-leader-election-explained/
- https://unicode-org.github.io/icu/userguide/format_parse/messages/
- https://better-i18n.com/en/blog/icu-message-format/
- https://www.mdmhost.com/guides/journald-rate-limit-suppressed-messages-fix
- https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands
- https://bazel.build/run/build
- https://docs.bazel.build/versions/3.1.0/skylark/performance.html
- https://www.ajayk.sh/blog/kubernetes-pod-pending-troubleshooting-guide/
- https://fixdevs.com/blog/kubernetes-resource-quota-exceeded/
