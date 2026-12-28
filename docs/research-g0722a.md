# First scan of umwayi-os for inefficient code

## Purpose

Owner order 2026-12-28: the internal scan (`umwayi scan run`) also sweeps for inefficient code. This note records the five fixed rules, the real runs on this worktree (main eab39950) and how precise each rule was. Linked from [panel.md](panel.md).

## Current state

Fetched 2026-12-28.

1. Python threading, Event objects, https://docs.python.org/3/library/threading.html#event-objects (fetched). Quote: "one thread signals an event and other threads wait for it." Basis of I1: a loop that sleeps a constant to look at state again can wait on an event instead and wake at once.
2. Slurm scheduling configuration, https://slurm.schedmd.com/sched_config.html (fetched). Quote: "Slurm is designed to perform a quick and simple scheduling attempt at events such as job submission or completion". Basis of I1 and I4: act at the event, and do not hold work by a flat number. Not emulated: backfill reservations. Amdahl and parallel for loops (I2): unfetched, named from memory only.

The rules (code only: no helper, no network, no subprocess; Python files of `umwayi/`, `deploy/`, `tools/`; the never lists, secret names and test files are skipped; a line with the comment `scan: ok` on the flagged line or the loop header is silenced, not on the def line):

- I1 poll: a `while` loop, or a `for` over `range(...)`, whose body calls `time.sleep(CONST)`, `sleep(CONST)`, `self.sleep(CONST)`, `self.<x>.sleep(CONST)` or a bare `.wait(CONST)`. CONST is a number or an ALL_CAPS name. A lower-case variable delay is a backoff and is skipped, so is a constant whose name holds RETR, TRIES, ATTEMPT, READS, BACKOFF or INTERVAL, a counted loop with a `try`, a file lock try with a deadline, and a def named lock or held.
- I2 serial slow calls: a `for` loop over data whose body calls one of `urlopen _gh _ask ask vote vote_at vote_node judge checks_still_run ci_running own_pr_facts`, or a local name set from one of them (`read = facts_of or shadow.own_pr_facts`), in a def with no `ThreadPoolExecutor`, `concurrent.futures`, `votepool` or `threading`. `judge` counts as a bare name or `shadow.judge` only. Not in the table: `_git` (a local git call takes milliseconds) and `own_pr_word` (pure code). A loop over a literal list of steps is skipped. A loop that stops on the answer of the call (it assigns it and an `if` on it breaks or returns) is a fallback chain and is skipped; a break for a budget is not.
- I3 repeated read: a read of a loop invariant path inside the loop. Skipped when the loop writes, waits, runs something, or retries in a `try`. Proven by planted tests (no real hit in the tree).
- I4 flat floor: a comparison of a time left against `BUILD_MIN_S`, `MIN_BUILD_START_S`, `*_FLOOR`, `*_FLOOR_S` or `*_MIN_S`, in an `if`, `while`, conditional or `return`. The class of fault of E48-04.
- I5 pass count wait: an `if` that returns or continues while a name or attribute holding `passes` is compared with a constant named `*_PASSES` or `*_AGAIN_*`: idle by a counter of passes, not by an event.

## Decisions log

The auditor found that the first version caught 2 of 7 hand-found inefficiencies. The rules were widened: I1 takes `for ... in range(...)` loops and `self.sleep`; the I2 table has `judge`, `checks_still_run`, `ci_running` and `own_pr_facts` and follows local aliases; the exit skip of I2 now needs the loop to stop on the call's answer; I5 is new.

Run on this worktree (main eab39950 plus this change), `python3 -m umwayi scan run`, report only (no `scan_fixes`), 35.7 s: 34 inefficient candidates: I1 14, I2 16, I3 0, I4 3, I5 1. The sweep runs first in the scan so the file cap cannot starve it.

The seven hand-found items:

| Item | Where | Caught now |
|---|---|---|
| a | `umwayi/goalloop.py:5055` `_wait`, `for _ in range(wait_s): sleep(1)` | yes, I1 |
| b | `deploy/driver.py:1115` `once`, `while any(k[0].poll() ...): self.sleep(1)` | yes, I1 |
| c | `deploy/driver.py:3797` `_wait_for_checks` and `:4185` `own_pr_pass`, `self.sleep(CI_POLL_S)` | yes, I1 (both) |
| d | not named in the order; the two items that were caught before are `build_time_ok` and `idle_vote_due` (I4) | yes |
| e | `deploy/driver.py:4471` `judge_new`, serial `checks_still_run` and `shadow.judge` | yes, I2 (the first slow call of the loop is the one named) |
| f | `umwayi/goalloop.py:3476` `PLAN_AGAIN_PASSES` against `st.plan_passes` | yes, I5 |
| g | `deploy/driver.py:4160` `own_pr_pass`, `own_pr_word(read(...))` | yes, I2 through the alias `read`; `own_pr_word` itself is pure and not in the table |

First 15 findings (report order) and verdict:

1. I1 `deploy/driver.py:1034` `_end` waits for a killed process one second at a time. True: `proc.wait(timeout)` fits.
2. I1 `deploy/driver.py:3797` `_wait_for_checks` sleeps `CI_POLL_S`. True (hand-found c).
3. I1 `deploy/driver.py:1115` `once` ticks one second while loops run. True (b). It also runs the merge watch each tick, so the tick is shared work.
4. I1 `deploy/driver.py:4185` `own_pr_pass` sleeps `CI_POLL_S`. True (c).
5. I1 `deploy/panelstep.py:547` `merge` waits out the veto window one second at a time, looking for a file. True: a file watch fits.
6. I1 `deploy/proof.py:181` `kill_resume` waits for a task to run. True.
7. I1 `umwayi/agents.py:4090` `_stop_chat` polls for a child to end. True, minor.
8. I1 `umwayi/agents.py:4174` `_stop_group_and_seen`. True, minor.
9. I1 `umwayi/agents.py:4132` `stop_agent`. True, minor.
10. I1 `umwayi/broker.py:451` `wait_for` polls for a socket file. True.
11. I1 `umwayi/goalloop.py:5055` `_wait`. True (a).
12. I1 `umwayi/goalrun.py:4535` `run_child` waits for a lock race, checking the stop each second. True, minor.
13. I1 `umwayi/logbook.py:1448` `_view` re-reads until two looks agree. Noise: a file view has no event.
14. I1 `umwayi/telemetry.py:581` `Receiver.drain` polls a counter. True.
15. I2 `deploy/driver.py:4471` `judge_new`. True (e).

Precision on the 15: 14 true (4 of them minor), 1 noise. The rest of the list: I2 true: `goalci.py:1100`, `goalproven.py:405`, `driver.py:3909 4056 4160 4225 4436`, `openqlane.py:121`, `panelstep.py:3104`, `shadow.py:191`; I2 borderline: `goalgrow.py:1764`, `goalvote.py:436`, `goaltalk.py:263`, `judgeprobe.py:118`, `shadow.py:2217` (ordered or budgeted on purpose); I4: `driver.py:2987`, `driver.py:3377`, `seedqueue.py:179` true; I5: `goalloop.py:3476` true.

Tuning made from the looks: a lock try is no poll; a `.wait` whose answer is used is no poll; a literal list of steps is no fan out; a loop that writes, waits, runs or retries is no repeated read; an I4 comparison counts only when the other side is a time left (`GAP_MIN_S` and `REFRESH_MIN_S` are age checks); a sleep constant named for a retry, backoff or interval is no poll (it removed `over_cap`, `signin_report`, `state_of`, `merge_flag` and `Publisher.run`); `_git` and the pure `judge` functions were dropped from I2 because they flooded it with local, fast calls.

What stays uncatchable by a static rule: a poll whose sleep is a lower-case variable (it looks the same as a backoff), a poll behind a helper that hides the sleep (`wait_until(fn)`), a slow call reached only through a name that is not set from a table name in the same def (a method passed in from another module), and whether a serial loop is serial on purpose (a shared bound or an ordered `seen` set).

## Open questions

- I3 is proven by planted tests only.
- The first scan also said `uncalled: git could not be read` on this worktree (not part of this change).
