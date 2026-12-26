# Budget governor

## Purpose

The budget governor gives every agent run one unit of cost (UU, one US cent of estimated list price), reserves a per-run cap before a start, checks it while the run goes on, and settles every run in the logbook. It exists so a runaway agent cannot spend without the owner knowing, measured where it can be and counted at the worst case where it cannot.

The governor's first job, planned, is to keep a user inside the limits of their plan or free credits, with pacing, heads ups, a stop line and per-goal shares; the design is in [the Muse route note](muse-route-design.md) (task M4). Built so far (M4 a): an optional `providers` section of `units.yaml` (a cost kind, the limit the provider sets, and the owner's written acceptance) and `provider_gate`, which says Yes or Ask me first with a fixed reason. Heads ups and the stop line (M4 c and d) are pure functions too: `heads_up` (the limit left, today's share, the estimate, a louder line at 50, 20 and 10 percent left) and `stop_gate` (new runs refused at 5 percent left of free credits, or at 80 percent of a five hour and 90 of a weekly allowance, moved or removed by the owner with `stop_left_pct`, `five_hour_stop_pct` and `weekly_stop_pct`). Nothing calls them yet. The video line (L9, part 1) is the owner's cap on concept videos: `mode` (on or off), `per_video` and `per_day` in UU. Without it videos are off. `video_gate` says Yes (`within_cap`) or No with a fixed reason (`video_off`, `owner_off`, `over_per_video`, `over_per_day`) and makes, logs and spends nothing; the estimate in the logbook, the waiting list and the render itself are later parts. Pacing (M4 b) is a pure function, `pace`, that spreads what is left over the days to `until` (or `horizon_days`, default 30), with `pacing_line` for a goal above today's share. Goal shares (M4 g and h, first part) are pure functions in `umwayi/goalshare.py`: `caps` (the monthly, weekly and daily cap of a share), `cap_gate` (Yes, wait with the widest window it does not fit, or refuse with `task_larger_than_cap`), `shares_ok` (shares add up to at most 100 minus a 20 percent reserve, else `share_over_allocated`) and the Nairobi day and week (UTC+3, not UTC). All of it spends and stops nothing yet; no command calls them to start or stop a task. The share is written in an optional `goals` section of `units.yaml` (a provider and a whole percent; the shares on one provider may add up to 80, else `share_over_allocated`), and `umwayi budget status` lists each goal with its full caps. What a goal has used is not recorded per goal yet, so the lines are the full caps, not what is left. How use per goal will be recorded is designed in [the goal use note](goal-use-design.md); it is not built. The credit reading (M4 f, first part) is a rounded number and a date per provider in `credits.yaml`, written by hand from the billing page with the owner's permission, never the exact figure and nothing else from the page. `umwayi budget status` shows it, says STALE for a reading older than two days, and says that the spend since the read is not counted per provider yet. No command stops or refuses anything by it, and nothing writes the file: an agent that could edit it would only change a number on a screen.

## Current state

Every agent start reserves a budget first, and every run is settled in the logbook when it ends. The unit is UU: one US cent of estimated list price. On a subscription nothing is billed per token; UU then says what the same use would cost at list price, so a limit means the same on every platform. It is an estimate, not a bill.

```
umwayi budget validate                    check units.yaml, every problem with a line number (writes nothing)
umwayi budget status [--date D]           used, reserved and left per limit, and how much was measured (writes nothing)
umwayi budget calibrate                   propose per_run and per_day from your measured runs (changes nothing; its per_run also feeds the proposed goal task budgets of W54)
umwayi budget settle-lost --by YOU        settle the reservations a killed umwayi left behind
```

- **Limits** (in UU, placeholders until you calibrate): `per_run` 100, `per_day` 500, `per_agent_per_day` 300, `per_platform_per_day` 400, and `unknown_worst_case` 100. A day is the logbook date.
- **Fast failure share** (Q-1278, optional, `limits.failed_fast_share`, a number above 0 and at most 1; it is a share, not a UU limit): a helper run that exits non-zero in under 90 seconds and made no request did no work (not signed in, at its usage limit). Its declared reading is multiplied by the share (the owner chose 0.1), never below what was measured, and a measured reading is never lowered. An unknown reading is cut the same way only when the run failed in under 5 seconds with no request, and it stays tagged unknown. The line `Budget: run X settled` then ends with `, fast failure share 0.1`. Left out, the share is 1 and nothing changes. A units.yaml that names it is invalid on code from before Q-1278, so the owner adds the line only after that code is deployed.
- **Before a start**, after the gate checks: `units.yaml` is validated (64), any change to it is logged first (2 if it cannot be), the reservation of `per_run` must fit the three day limits (otherwise exit 3, one entry, nothing started), then the rules are asked for `budget_check`. Yes goes on, No is exit 2, and Ask me first is exit 3 with one queue item "Spend up to N UU on agent NAME?". The kill switch and a broken logbook are checked first and still win. A start then writes one reserve entry before its start entry.
- **A lower cap for one run** (W9.6): `umwayi agent run NAME --cap-uu N` (N from 1 to `per_run`) reserves N UU instead of `per_run`, checks the three day limits against N, shows N in the `budget_check` action (`reserve_uu`) and the queue item, and stops a Claude Code run that passes N UU like the `per_run` stop (exit 3). N above `per_run` is exit 64 and starts nothing. For a platform whose cost is not read while it runs (Kiro) a reading above N (declared, or `unknown_worst_case`) is refused at the start (exit 3, nothing reserved). Without the flag nothing changes.
- **The rules.** No rule for `budget_check` means Ask me first, so add one next to your `agent_run` rule, for example:

  ```yaml
  - id: reviewer-may-spend
    title: The reviewer may spend within the limits
    text: The limits in units.yaml decide; this rule only says the reviewer may use them.
    verdict: yes
    matchers:
      type: budget_check
      agent: reviewer
  ```

  The action is `{"type": "budget_check", "agent": NAME, "platform": P, "reserve_uu": N, "left_today_uu": M}`.
- **While Claude Code runs** (`agent run`, the cli chat and the ACP chat), umwayi runs a receiver for that run only, on 127.0.0.1 and a free port, and points Claude Code's own telemetry at it with a fresh secret header. Every `OTEL_*` variable you set, `BETA_TRACING_ENDPOINT` and `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA` are removed first, so no export goes elsewhere, and prompts, responses and tool details stay off. The receiver keeps counts only (cost, tokens by type, requests, model names) and drops every body. A token count is a whole number from 0 to 10^12, sent as `asInt` or, as Claude Code 2.1.322 does, as a whole-number `asDouble`; a fraction, a negative, text or both keys in one point make the run invalid. Above `per_run`, the agent is stopped like a timeout, with exit 3. A report umwayi cannot count (a number below 0 or above 10^12, a float or a string where a count belongs, a body over 1 MB, more than 16 MB in all) stops the run with exit 2 and settles the full reservation.
- **The receiver against a local client** (the security scan, S.2): only the exact run header, given once; one Content-Length and no Transfer-Encoding; every request cut at 10 s however slowly it arrives (S-Q6); at most 16 requests at once, one more answered 503 at once (S-Q7). A refusal after the run header matched makes the run invalid; one before it is only counted.
- **The reading** is tagged `measured` (Claude Code's own report), `declared` (rates in `units.yaml`) or `unknown`. A route that prints its own token counts (Bedrock `converse`) is `measured` at the `models` rates; a model without a rate, and a platform with no `platforms` row (every route but Bedrock and Claude Code today), is `unknown`, and the Spent line names the agents that hold the unknown part and the platforms the owner has no row for (Q-1259). Unknown counts at `unknown_worst_case`, never zero. Kiro sends umwayi nothing, so a Kiro run is whatever `units.yaml` declares (`runs`, or `credits` times your own credits per run), otherwise unknown.
- **The ledger is the logbook** (no second file): reserve, settle and change entries with source `umwayi budget`, in fixed shapes, chained once you started the hash chain (`umwayi logbook seal --chain`). A budget entry that is not one of those shapes stops every start (exit 2), like a broken chain. If umwayi is killed (SIGKILL) during a run, its reservation counts in full until you run `umwayi budget settle-lost --by YOU`, which settles it as unknown.
- **Calibrate** only after at least 20 measured runs over at least 7 days: it proposes `per_run` = 1.5 times the 95th percentile of one run and `per_day` = 2 times the median day, with the data. It changes nothing; you edit `units.yaml`, and that change is logged before it is used.
- **units.yaml** in the root (optional; without it every reading is unknown under the placeholders). Whole numbers only. Every rate has a value, a date (not in the future) and a source (`owner` or an https URL):

  ```yaml
  version: 1
  platforms:
    claude-code:
      reading: usd_micros       # measured from Claude Code's own report
      fallback: tokens          # only token counts arrived: use the rates below
    kiro:
      reading: runs
      run_micros:               # micros of a dollar per run (400000 is 40 UU)
        value: 400000
        date: 2026-11-09
        source: owner
  models:                       # micros per million tokens
    claude-sonnet-5:
      input:
        value: 3000000
        date: 2026-11-09
        source: https://example.com/pricing
  limits:
    per_run: 100
    per_day: 500
    # mode: open
  ```

- Exit codes of `budget` commands and of a start: 0, 2 (No, a logbook or ledger problem, a change that cannot be logged, an invalid report), 3 (a limit, before or during a run; Ask me first; the kill switch; the run lock), 64 (usage or a bad `units.yaml`). Never 1.
- Not checked against a real Claude Code export yet: the exact JSON shape comes from the docs. Run the owner's capture first (`UMWAYI_TELEMETRY_CAPTURE`, tasks.md B.10). Limits: KNOWN-LIMITS 110 to 128.

## Open budget mode (Q-0616, 2026-12-15)

The owner turns it on and off in `units.yaml`, under `limits`: `mode: open`. Absent, or `mode: capped`, means today's behaviour exactly. Any other value refuses the file, as an unknown value does today. The key is read only; no command writes `units.yaml`.

Open mode lifts umwayi's own counted limits: the task budget, the goal budget, the plan budget, the fix budget of a task, the replan and extra plan budgets, and the day limits `per_day`, `per_agent_per_day` and `per_platform_per_day`. No run is refused, no task failed, no goal stopped and no ask raised because one of these is spent or too small; a run starts with the cap of `per_run`, whatever is left. A cap above 0 and below what umwayi counts for one run of the platform counts as spent too (fix 2, Q-0641): the first build, the fix try, the planning run and the replan start with the per-run cap, with the same open mode line and logbook entry. Every counted-budget gate reads the one switch `budget.limited(units)`.

Open mode never lifts: `per_run` (one start still reserves and is capped at it); the `agents.py` reading check (unchanged; the per-run cap covers it by itself); anything that keeps a paid route from starting (provider `cost_kind`, free-credit acceptance and stop lines, `public: true`, used-up marks); the caps that are not budgets (3 failed fix tries, `MAIN_MERGE_MAX`, the judges' asks per head and day, time limits, one open pull request); the kill switch and every rule of `rules.yaml`.

The ledger reserves and settles as today. Each time a limit would have stopped something, one logbook line (source `umwayi budget open`, never read by the ledger) and one line in the log say which limit, the figure, and that open mode let it pass. `umwayi budget status` says open on its first line and marks each limit line not enforced. The slice end review and the goal report show the spend over the fixed budget plainly (for example "Spent: 912 UU, 162 UU over the 750 UU of the plan; open mode").

Tasks that wait only because a budget was spent are not restarted by this step. The loop's wait text says what sets each going again: `umwayi goal answer GOAL TASK yes` (needs owner), `umwayi goal fix GOAL TASK --run` (failed), a new `umwayi goal start` (a stopped goal is not reopened). In open mode a runaway loop is bounded only by `per_run`, the fix cap and the provider's own limits.

### Why a task can end over its UU (guide review G-0365, G-0484)

In open mode a task runs past its task budget by design. It is the owner's setting (`limits.mode: open` in `units.yaml`; the other word is `capped`, and capped is the default when the key is absent). While a task has any of its budget left, a run starts with the per-run cap (`limits.per_run`; 600 UU in the reviewed run) and umwayi logs one line that names the limit. A run settles after it ends, so the run that crosses the cap finishes over it, and then no further run starts: the task ends as `task_budget_spent` (G-0597, `task_cap_crossed` in `umwayi/goalrun.py`; before it, every later run started and PR 558 spent 500 UU of 120, the review of PR 543 saw 137 of 120). A task whose runs cost a flat 100 UU against a 120 UU budget therefore gets two runs. In capped mode the same task stops at its UU (`task_budget_spent`, the task fails).

The guide's check runs beside the tester, not after it, and has its own cap from the same task budget. Its spend is part of the task's total. Where the 17 UU went is told by the line `Spent per role: builder N UU, tester N UU, check N UU` of the goal report, when the task file has the measured figures. The event log keeps the cap of each run, not its spend, so a spend per run is not known.

Since G-0484 the goal report ends the part of each over-budget task, in open mode only, with one fixed line: `Budget: task T of G spent N UU of M UU (over by K)`. Tests: `tests/test_g0484_review543.py` (capped stops at its UU, open logs the overrun). The mode default is unchanged.

The slice summary has one more line since G-0484: `Goal PR cost: G-M0011 T-01 624 of 772 UU, G-M0033 T-01 137 of 120 UU; day total N UU`. It lists the tasks that reached review or merged that day, from the task files (`spent_uu`, the packet's `budget_uu`). The day total is the sum of those tasks, not the ledger's day spend.

### What open mode allows in numbers

Guide review G-0371 point 1, built in G-0510.

Every slice prints `Budget mode: open ...` or `Budget mode: capped ...` as a fixed line. The open line also states the worst case of the panel's renewals (G-0684b: `budget.task_worst_case_uu` for a 9+ file task of 500 UU, `needsyou.MAX_RECHECKS` + 1 allowances that each end at most one `limits.per_run` run over, times `gapfeed.MAX_OPEN` for a slice with that many open gap rows; 6594 and 32970 UU at 600 UU. The first figure of G-0676v, renewals times `limits.per_run` = 3000, left the task budget out). A second fixed line, `Budget worst case ...`, says the figures by size class for a plan of 8 tasks, without and with 3 fix tries, in both modes. A size class cap on a docs only task is kept in capped mode only; open mode has none (the owner's no limit rule, G-0398 ask 2), and only `limits.per_run` holds each run. Q-1410: the 26376 UU figure with 3 fix tries is a paper bound; a panel yes does NOT give the counted fix tries again (`tests/test_g0698c_open_chain.py`), so a task with its tries used ends at `fix_cap`, and the line says so.

The day cap judges `budget.metered`: measured spend, plus unknown runs (a run with no reading is charged at its declared price, `limits.unknown_worst_case`), plus work in flight. Declared estimates are printed apart and do not count. An unmetered helper therefore reaches the cap after a bounded number of runs. With `limits.mode: open` in the owner's `units.yaml`:

- A task run starts with the per-run cap `limits.per_run` (600 UU in the reviewed run), whatever is left of the task budget. A task may end over its limit by the one run that crosses it, and no later run starts. The per-task limits that umwayi proposes never go above `CEILING_UU = 600` (`umwayi/taskuu.py`).
- The day limits `per_day`, `per_agent_per_day` and `per_platform_per_day` are lifted. The only day bound left is the project's `daily_cap_uu`, and in open mode a slice starts even when that is passed (the line `Project self spent N UU, at or over its cap ... but the budget mode is open`).
- Automatic answers stop at 12 a day (`HARD_PER_DAY` in `deploy/autocount.py`), also in open mode.
- The schedule `0 */6 * * *` of `deploy/projects.json` starts at most 4 slices a day.

The owner decides whether to return to `mode: capped` before the next Modal run.

### What still stops a run in open mode

Guide review G-0386 points 1 and 2, built in G-0595. Open mode and test mode lift the day cap and the per task cap. These still stop work, and a test pins each one (`tests/test_g0595_test_mode_proof.py`):

- The Bedrock credit stop: a run is refused when 5 percent of the credits or less is left (`STOP_PERCENT` in `umwayi/bedrockgate.py`, read by `check`). The file does not read the mode or the test word.
- The proxy call caps: 150 calls per harness run and 600 per slice, the body cap and the output clamp (`deploy/bedrockproxy.py`). None of them reads the mode or the test word. See [bedrock-harnesses.md](bedrock-harnesses.md).
- The slice length (`SLICE_S`, 5 hours in `deploy/modal_projects.py`) and the kill switch (stopping the driver).
- An unreadable spend or ledger: the loops end after two reads (`Driver.over_cap` in `deploy/driver.py`).
- The automatic answer ceiling of 12 a day, unless the test word is on.

`UMWAYI_TEST_MODE` has one writer: `deploy/container.py` sets it in the slice environment only when `once --test-mode` is run by hand. The schedule passes nothing. It is not in `deploy/projects.json`, not in the image, and not in `PASSED_ON`, so a Modal secret cannot carry it into a slice.

## Decisions log

Newest first. Each row names where it was decided.

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-24 | G-0572: a task start reserves under a goal budget lock (`.umwayi/budget-GOAL.lock`, taken briefly, never across a run). `goalrun.reserve_start` runs `budget_block` and writes `.umwayi/reserve-GOAL-TASK.uu`; the file ends with the task. A reservation counts only while its task lock is held, so a dead supervisor leaves none | Two starts in one instant were not reserved against each other (guide review G-0382, point 3). |
| 2026-11-15 | A token count may come as a whole-number `asDouble` (W45); `asInt` is unchanged; a point with both keys or neither is refused | A real run with Claude Code 2.1.322 sent its token counts that way and was marked invalid; the owner approved the rule on Nov 15. |
| 2026-11-10 | The receiver: a 10 s whole-request deadline, at most 16 requests at once (503 for more), and the run header and Content-Length each exactly once, no Transfer-Encoding | The security scan (S.2, PR 37; S-Q6, S-Q7): a trickling client held a thread without end, 200 connections made 202 threads, and a second header was ignored. |
| 2026-11-10 | A negative cost is invalid on every path (400, the run stopped with exit 2, the full reservation settled) | The owner's review of PR 33: no report may subtract from a run. |
| 2026-11-09 | B-Q1 to B-Q3: the ledger is read from chained logbook entries only; an unknown run counts at 100 UU, including Kiro; `calibrate` only proposes | Approved in PR 24; built in PR 33. |
| 2026-11-09 | B-Q4 to B-Q6: a reservation without a settle counts in full until `settle-lost`; forged reports are a known limit; the cap and the receiver also cover the cli chat | Approved in PR 24; built in PR 33. |

## Open questions

- B.10: the owner's capture of one real Claude Code export (`adapters/NOTES-layer10.md`, "Budget governor: Claude Code telemetry").
