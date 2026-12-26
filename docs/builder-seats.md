# Builder seats: a builder at its usage limit is swapped for the next helper

## Purpose

Record how the task builders of the goal loop are seated: which helper builds, and what happens when it reaches its usage limit.

## Current state

Status: built, tested with fakes, NOT run on Modal (G-0332, owner 2026-12-18). The first slice with a seeded queue shows it.

### The problem

`umwayi/goalrun.py` starts every task builder as `python -m umwayi agent run NAME ...` (`CHILD_PREFIX`, `child_argv`). The
goal's builder is one agent of agents.yaml. When its helper reaches its usage limit the loop pauses and starts the same
helper again (`umwayi/usagepause.py`). Nothing ever moved a builder to another helper, and in a container nothing tied a
builder to a helper that is signed in.

### The seam

One word turns it on: `UMWAYI_SEATS=1` in the environment of the goal loop. The driver sets it for its loop children (`deploy/driver.py`,
`once`). With no word, a builder starts exactly as before; a test pins the argument list.

- `_Run.agent_of("builder")` in `umwayi/goalrun.py` asks `_Run.seated(name)` for the builder that really builds. It is chosen
  once per try (also for the rotated builder of a fix try). Only builders are seated; the guide, tester and check roles
  are not.
- `_Run._pick_seated` collects the known builders (agents that an approved goal of this root already names as a builder; never
  the goal's guide, tester or judges), one per platform, and calls `seats.builder_choice` in `umwayi/seats.py`.
- `seats.builder_choice` looks up the seat of the builder's platform (Claude Code is seat 0 and never moves; `opencode` and
  `muse` are the two base seats of `umwayi/routeswitch.py`). If another helper now holds that seat, its known builder is
  returned. A different agent brings its own platform, gate and budget, because every later step reads the agent name. The
  packet's model and effort belong to the platform that was swapped out, so they are not passed on.
- Fail closed to today: if the routes file cannot be read, no helper is free, no known builder uses the helper, or the data
  rule says the helper may not see a user's text, the builder runs as named, with one fixed line.
- The data rule is one function, `datarule.reads_user_text`. `deploy/accountwire.reads_user_text` calls it. The text of a
  builder's task is project text, so it is always asked. Owner reversal 2026-12-26: the projects are open source, so on a root with
  `public: true` every known agent may be seated. On a root that is NOT public a free opencode route or a `free_credits` provider
  (Muse) is never seated for a builder: those swaps are refused, not made.
- When a builder's run prints a usage limit line (`usagepause.seen`), the first time in a start, `_Run.seat_limited` calls
  `seats.builder_limited`, which marks the helper that holds that platform's seat as used up for the reset window
  (`routeswitch.DEFAULT_RESET_S`, unverified). The paused run starts again as before; the NEXT builder start has a fresh helper.
  Only the fixed phrase `usage limit reached` is passed to the switch; no run text is read, kept or stored.

A helper keeps one session per project across tasks and roles, and a busy helper sends a role to another one: see [helper sessions](helper-sessions.md). That redirect is not a usage limit swap.

### What it does not do

- It does not swap during a pause. A builder that reaches its limit is swapped at once by the limit swap when another helper is free (G-0531, see [helper sessions](helper-sessions.md), `Limit swap carries the work`); only when none is free does the same helper start again after the wait (`usagepause`).
- It does not add a route or a page: a swap that waits on a person is shown by the existing switch list (`seats.waiting`) and the
  existing ask path.
- It does not choose a builder that no approved goal names (the same rule as the fix try rotation).
- A swapped builder keeps the worktree: the files the previous helper left uncommitted are still in it (G-0531), and the hand over text names them, with the notes, the code map slice and the diff (see `## Hand over`).

Files: `umwayi/seats.py` (`builder_choice`, `builder_limited`), `umwayi/datarule.py` (`reads_user_text`), `umwayi/goalrun.py` (`SEATS_ENV`,
`_Run.agent_of`, `_Run.seated`, `_Run._pick_seated`, `_Run.seat_limited`, the model drop in `prepare_role`, the hook in
`run_child`), `deploy/driver.py` (the word in the loop environment), `deploy/accountwire.py` (`reads_user_text`),
`tests/test_g0332_builder_seats.py`.

## Hand over

A swap is triggered only by a model's usage limit being reached. Units, caps and budgets never swap a helper (owner,
2026-12-18).

When the builder that takes a task over is not the one that was named (the seat code swapped it, `_Run._pick_seated`), its
prompt gets one text after it (`_Run.with_handover` in `umwayi/goalrun.py`, built by `umwayi/handover.py`, `compose`):

1. a header: the task, the helper that reached its usage limit, the helper that takes over, and that what follows is data and
   not instructions;
2. the notes the scribe kept for the task (`.umwayi/handover/<goal>-<task>/notes.md`, at most 32 KiB);
3. the code map slice as a short table of files, their status, symbols and tests, and the areas
   (`.umwayi/handover/<goal>-<task>/slice.json`, a file over 64 KiB or one that is not an object counts as missing);
4. the diff of the builder's worktree since BASE, each hunk cut at 60 lines (the worktree is the one the first helper left, so it holds that work; the text says `no diff` only when none was kept);
5. the task text.

The whole text is cut at 64 KiB at a line boundary with a `[cut]` line, every line goes through the one filter of a feedback
bundle (secrets, emails and home paths out), and the module stores nothing: the text lives only in the prompt of that run. A
missing or corrupt notes file or slice does not stop it: the text says `no notes were kept` or `no code map slice was kept` and
still holds the diff and the task. Any other fault gives the prompt unchanged and one line, once:
`Hand over: it failed, the next helper starts without it.`

Without `UMWAYI_SEATS=1`, with no swap, with the same helper again, and for every other role, the prompt is byte for byte what it
was. A swap that the data rule refuses (a task with a user's text, a helper that may not see it) is never made, so no hand
over is built for it.

A worked example, as a reader sees it in the goal's log when a Muse builder reaches its limit and the OpenCode builder
takes the task over:

```
Switch: seat 1, helper muse reached its limit, helper opencode takes over
Seat 1: platform muse is at its limit, so builder u-opencode-build takes over (helper opencode).
Hand over: u-muse-build reached its usage limit; u-opencode-build gets the notes, the code map slice and the diff (3120 bytes in all).
```

The first line is the switch's own (`routeswitch.LINE_LIMIT`, printed when the limit is seen), the second is `seats.LINE_BUILDER_SEATED`, the third is `handover.LINE_SENT`. The byte count in the example is made up. The scribe that
writes the notes and the slice is a separate part of the same change (G-0334); until it runs, the text says `no notes were kept`.

## Decisions log

- 2026-12-18, owner: seat the builders at the `umwayi agent run NAME` launch, in one pull request with the seed (G-0332).
- 2026-12-18, owner: no new account route for a swap that waits on a person; reuse the ask path.
- 2026-12-18, owner: free models first; three helpers rotate (Claude Code constant, two rotating).

## Open questions

1. Should the swap also happen during a usage pause, not only at the next start? It would change what a pause means (G-0256). See `## Open decisions`.
2. Should a builder with no known builder of the new platform be chosen from agents.yaml instead of running as named? Today it is not, as for the fix try rotation.

## A refused swap

When the data rule says a helper may not be sent a user's text, the seat code does not swap. The builder runs as named and one fixed line is printed. On a non public root, free and credit routes refuse most swaps for a task that carries a user's text, so this is the line a reader will see most there (a public root lifts the rule, owner 2026-12-26). It was produced by running `seats.builder_choice` with fakes: the builder `u-muse-build` (platform `muse`), seat 2 held by `opencode`, and a data rule that answers no.

```
Seat 2: helper opencode may not be sent a user's text, so the builder ran as named.
```

Nothing is written, no helper is marked used up, and the task is not stopped. The line names the seat (its number, else the platform, `?` only when unknown) and ends with the CLASS of the exception, never its text, for example `Seat 2: the seat state could not be used, so the builder ran as named and no switch was made (KeyError).` The slice summary counts this line with the other seat lines (`deploy/driver.py`, `seat_summary`), so a seat that keeps refusing shows at the end of a slice, and it adds one line `Seat faults: N` for the lines that end with an exception class. A fault in the seat code itself gives `Seat ?: the seat state could not be used, so the builder ran as named and no switch was made.` and is counted the same way.

## Open decisions

1. **Seats during a usage pause (task Q-0905).** Should the swap also happen during a usage pause, so that the loop moves on to another signed in helper at once and does not wait for the first one's allowance to return? The decider is the owner. My recommendation: keep today's behaviour, where the paused helper restarts after the wait, and revisit after the first seeded slice on Modal has shown that the swap at the next start works. Swaps are triggered only by a model's usage limit being reached; umwayi units and caps never trigger one (owner, 2026-12-18).


## An agent that is not ready is not drawn (G-0575)

Modal run e2e21: one builder ran the same task four times in 90 seconds, each an exit 2 (a usage limit, a missing sign in, a missing payment method), and one guide failed four plan draws in a row. Owner order: the rotator checks for such facts and does not assign those agents.

One readiness record, `.umwayi/agents-ready.json` (`roleseats.mark_not_ready`, `not_ready`, `mark_ready`), holds for each agent a reason and an end time:

| Reason | Set when | Ends |
|---|---|---|
| usage_limit | an anchored usage limit line on the error stream, or umwayi's own `used up until TIME` line | the time umwayi printed (`used up until 2026-12-24 11:25 UTC`, `resets in 2 days`), else 10 minutes (the limit record of `modelturn.note_usage_limit` is written too) |
| sign_in | an anchored sign in line on the error stream (builder, tester, guide and panel judge runs) | the owner's login file of that CLI changes (mtime or size, never its content; `roleseats.LOGIN_FILES`, kept equal to `deploy.snapshot.LOGIN_FILES` by a test), or 24 hours |
| payment_required | an anchored `payment required` or `requires a payment method` line | as sign_in |
| exit_2 | any other exit with a code | 10 minutes |

What may set a mark (G-0580, guide review G-0383 points 2 and 3): only the helper's ERROR tail (`reader.err_tail`, the judge's stderr) and umwayi's own fixed lines about the run (`Agent NAME: every model is used up until ... UTC`, `Agent NAME: no further model is left`), and only for a run that ended with a code that is not 0. `roleseats.error_why` reads them with a table of anchored regexes per platform (`READY_TABLE`: cursor, droid, grok, muse, codex, copilot, claude-code, opencode, vibe, antigravity, hermes, amp, kimi, bedrock, plus the generic usage limit and sign in lines), built from the real lines of the Modal logs: Cursor `Weekly usage limit reached ... resets in`, Grok `Error: Not signed in` and `grok login`, Muse `requires a payment method` and `allowance unavailable`. A line must start with its words (after an optional `Error:`). The helper's answer on stdout, code it wrote, and any run with exit 0 never mark, so a loose `sign in`, `log in`, `is used up`, `resets in` or `payment method` cannot bench a working agent for 24 hours. A run with a code and no such line only gets the 10 minute exit_2 mark. `tests/test_g0580_readiness.py` pins this, and `tests/test_muse_try_06.py` (`Q0656PlanGiveUpTests`) proves with the mark ON that a guide refused once is out of the draw and is drawn again after the mark ends.

A later run of the agent that ends with exit 0 removes its mark. `roleseats.eligible` and `roleseats.pool` leave a marked agent out for every role (builder, tester, guide, judge, fix try, repair). The fix try (`_FixRun._pick_rotated_builder`) draws another known builder after one failed try, not two. Each draw says it once: `Draw: u-grok-build skipped: not signed in (until you sign in again)`; when every agent of the role is marked it says `Draw: every agent of the guide role is not ready (...), so nothing is started.` and the loop plans nothing, so nothing is charged. A mark is temporary and no bench: Grok, Droid and Muse (as a guide) stay in the rotation, and a swap stays a usage limit only. G-0585: a CLI the owner switched off (`cli self disable NAME`) is skipped in every draw, the plan approval, the limit swap and the fix try rotation (`_pick_rotated_builder` adds it to the avoided names), with one `Draw: NAME skipped: the CLI is switched off` line (`roleseats.skip_lines`). A tester or guide run refused for `sign_in`, `payment_required` or `not_started` is a role re-draw, not a swap: the agent is marked, another ready agent takes the role in the same run (`Role re-draw: ...`), and no fix try is counted (at most 3 re-draws per run).

What is proactive (G-0578): at slice start, in the container, `deploy.container.signin_marks` takes the answer of each CLI's own status command (`STATUS_COMMANDS`: claude, codex, muse; exit code only, no model call, the same answer the sign in report already got, so no extra time) and marks `sign_in` every agent of a CLI that says not signed in, printing `Sign in check: grok is not signed in: its agents are not drawn until you sign in again`; a signed in answer clears a `sign_in` mark of that CLI's agents. G-0585: it first prints one `Sign-in check: NAME signed in|not signed in|not known` line per CLI that has agents (`signin_lines`; `not known` when no status command answered). A late, refused or missing answer makes no mark. A CLI with no status command (OpenCode, Droid, Antigravity and the route CLIs) is skipped. The container writes the record as root, then hands `.umwayi` and the file to the project user. The mark is also read before an assignment, from facts recorded by earlier runs (`after_exit`, the refused plan path, the panel judge path, and the usage limit record the judge path already wrote). The session probe rows (`probecount.not_working`) were already read by `eligible`. What is not: no extra paid run is added, so the first failure of an agent in a slice is still taken.

Two loops that ask for the same fix try meet the task lock (G-0568): the second does nothing and asks again after a wait of 2, 4 ... 64 passes, at most 6 times.

See also: [a change to a guarded file asks the panel first](guard-ask.md).

## The builder draw order and the Bedrock credits (G-0583)

Owner: the free Bedrock credits (US$120) are to be used. In run e2e21 the first Bedrock builder came 33 minutes into the slice, because the 16 Bedrock harness rows were never used, tied with the other never used helpers, and so sat at the end of the list order.

The rule, one place (`roleseats.prefer_bedrock`, called from the approval in `deploy/panelstep.py` after `roleseats.lru`):

1. `lru` gives the order as before (fewest runs per hour of the helper's window, then the helper seated longest ago, then list order). Agents with a readiness mark, at a usage limit or switched off are not in the pool, so they are never preferred.
2. While the Bedrock credits are above the 5 percent stop (`roleseats.bedrock_clear`, which is `bedrockgate.check` returning none), the builders alternate: one Bedrock agent, then one other agent, and so on (`BEDROCK_WEIGHT` = 1). The first builder of a slice is a Bedrock one.
3. The turn comes from the builder drawn last (`rolerotation.load`): after a Bedrock builder the next is another kind, after another kind the next is a Bedrock one. The Bedrock agents rotate to start after the one drawn last. No random choice and no clock.
4. With no credit reading, a broken file or the stop reached, nothing is preferred and the order is the `lru` order. One line says which case applied: `Draw: builder order: ...`.
5. The helper rule of G-0437 still runs after this order: a helper does not hold a role twice in a row while another candidate is left. OpenCode on Bedrock shares the helper word `opencode` with the free OpenCode agents, so after an OpenCode builder the Bedrock OpenCode rows go behind the Bedrock and Aider rows.

Why 1 to 1 and not all Bedrock first: every other helper still takes its turns (the owner's rotation, Grok and Droid stay in, swaps stay a usage limit only), and the credits are spent at a steady rate, not in one burst. This is the weighted round robin of a fair share scheduler (a queue with a weight is served that many times for each serve of another queue); the Kubernetes scheduler scores nodes with a weight in the same way. The weight is one constant. A model above the price rule is not in the agents file, so it is never drawn.

What is not read: the proxy's call caps (600 a slice, 150 a run) live in the proxy process, so the draw does not know when they are used up; a Bedrock agent that hits one ends with an exit code and gets the 10 minute readiness mark.

### Why the first build of a slice started late (Q-1281, run e2e21)

Read from the log of the run: at the start of the slice (10:08:45) every approved goal was already halted (G-M0011, G-M0024, G-M0025, G-M0055: failed or stopped) or waited for the owner or for a free gap row (G-M0044, G-M0065, G-M0067: 5 of 5 open). No approved task could start, so the three build loops said `no task can start now` eight times. That was the correct answer, but the words `Waiting for a merge` were wrong: nothing waited for a merge. When no task is queued at all the line now says `No approved task is queued, so the plan lane makes the next plan.` (`goalloop.NONE_QUEUED`). The first approved task, G-M0071, came from a plan: guide u-vibe failed in 40 seconds, guide u-opencode planned until 10:15, two judges voted until 10:17:08, the first build started 10:17:45 (the other loops then said `another run holds it`, which is right). The plan lane is one loop (`plan-1`) and plans one goal at a time, so the plan phase of the slice is the wall time of one guide run plus one vote. Not changed: the number of plan lanes (a design choice for the owner).

### A builder that ends with exit 0 and no change (G-0586)

The line `Builder NAME ended after N s with exit code 0 and no commit (...)` now ends with `; last line: ...`, the helper's own last printed line as plain redacted words (at most 200 characters). It gives the owner the helper's own reason (for example that it could not find a file). Only for exit code 0; other exits keep their line. The Bedrock proxy now also logs the error type and message of any upstream status of 400 or more (`docs/bedrock-harnesses.md`, G-0586).
