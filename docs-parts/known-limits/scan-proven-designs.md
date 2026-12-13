section: Goal loop
title: What the changes from the scan of 2026-12-13 do not do
number: 418

- Q-0383: only `loop all` narrows the gate of a broken pull request to its goal. The pull request still holds the one pull request slot, so nothing else is published until a person or a fix repairs it. The retry memory of the repair steps is still in the loop's memory, not on disk.
- Q-0368: a task over its budget is named in the owner's list and left out of the queued count. No queue row is written, and nothing raises a budget.
- Q-0369: a run lock that is held is waited for 60, 120, 240 and 480 seconds, 15 minutes in all. A holder that takes longer still ends the task as `needs owner (busy)`.
- Q-0370: worktrees are given back only when the cap is met, not on a schedule. A tree with a change, or one whose head is not its branch tip, is never removed, so such trees can still fill the cap.
- Q-0371: the wish for the run lock is a plain file. It is honoured by task runs of umwayi only, it is one file for all wishers, and it counts for 90 seconds. A long task that is already running is not cut short.
- Q-0372: each check still takes the logbook lock and reads the whole logbook. Only the stop on one busy lock was changed. The lock is still polled, so waiters are not served in order.
- Q-0373, Q-0374, Q-0377: the waits are counted in passes of the loop, not in seconds, and are kept in the loop's memory. A loop that is started again starts them again.
- Q-0376: the repeated `gh pr list` calls of a pass are not changed. A cached answer could let a second pull request be opened.
- Q-0378: the watchdog ends a loop that only waits for the owner or for CI as well, every 30 minutes. The next round starts it again, which costs its start steps.
- Q-0379: the intent is kept only for a root with a `.umwayi` folder. A cut change is settled when the next change takes the queue lock, not when the queue is read.
- Q-0381: the lock is still probed and let go. The child is started again; the lock is not handed to it.
- The guide's check beside the tester: the guide no longer sees the tester's evidence, so it cannot catch a tester that passed a check on weak evidence by reading that evidence. It must find the fault in the result itself. When the tester fails, the check's spend up to that moment is lost. A fix try still runs the two one after the other. The check's watch reads no logbook state itself; the tester's watch does, once a second.
- The quick CI job is an early answer only. `result` does not read it, so a pull request can still only merge on the full shards.
- Q-0355: more than one open pull request needs `open_pull_requests` in `umwayi.json`; the default is still 1. With several open, a repair step reaches each pull request only every Nth pass. When one merges, the others are behind main until the conflict step merges main into them, one in a pass. The driver's panel steps (`deploy/driver.py`) were not run with two pull requests open. `umwayi/prqueue.py` still allows one open row.
- None of this ran with a real helper.
