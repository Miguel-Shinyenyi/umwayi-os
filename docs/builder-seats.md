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
  builder's task is project text, so it is always asked. On the owner's own routes today this means a free opencode route or a
  `free_credits` provider (Muse) is never seated for a builder: those swaps are refused, not made.
- When a builder's run prints a usage limit line (`usagepause.seen`), the first time in a start, `_Run.seat_limited` calls
  `seats.builder_limited`, which marks the helper that holds that platform's seat as used up for the reset window
  (`routeswitch.DEFAULT_RESET_S`, unverified). The paused run starts again as before; the NEXT builder start has a fresh helper.
  Only the fixed phrase `usage limit reached` is passed to the switch; no run text is read, kept or stored.

A helper keeps one session per project across tasks and roles, and a busy helper sends a role to another one: see [helper sessions](helper-sessions.md). That redirect is not a usage limit swap.

### What it does not do

- It does not swap during a pause: the same helper starts again after the wait (`usagepause`), as before.
- It does not add a route or a page: a swap that waits on a person is shown by the existing switch list (`seats.waiting`) and the
  existing ask path.
- It does not choose a builder that no approved goal names (the same rule as the fix try rotation).
- A hand over of notes and a code map slice (`seats.after_run`) is not made for a builder: the next builder starts in a fresh
  worktree with the packet.

Files: `umwayi/seats.py` (`builder_choice`, `builder_limited`), `umwayi/datarule.py` (`reads_user_text`), `umwayi/goalrun.py` (`SEATS_ENV`,
`_Run.agent_of`, `_Run.seated`, `_Run._pick_seated`, `_Run.seat_limited`, the model drop in `prepare_role`, the hook in
`run_child`), `deploy/driver.py` (the word in the loop environment), `deploy/accountwire.py` (`reads_user_text`),
`tests/test_g0332_builder_seats.py`.

## Decisions log

- 2026-12-18, owner: seat the builders at the `umwayi agent run NAME` launch, in one pull request with the seed (G-0332).
- 2026-12-18, owner: no new account route for a swap that waits on a person; reuse the ask path.
- 2026-12-18, owner: free models first; three helpers rotate (Claude Code constant, two rotating).

## Open questions

1. Should the swap also happen during a usage pause, not only at the next start? It would change what a pause means (G-0256). See `## Open decisions`.
2. Should a builder with no known builder of the new platform be chosen from agents.yaml instead of running as named? Today it is not, as for the fix try rotation.

## A refused swap

When the data rule says a helper may not be sent a user's text, the seat code does not swap. The builder runs as named and one fixed line is printed. Free and credit routes refuse most swaps for a task that carries a user's text, so this is the line a reader will see most. It was produced by running `seats.builder_choice` with fakes: the builder `u-muse-build` (platform `muse`), seat 2 held by `opencode`, and a data rule that answers no.

```
Seat 2: helper opencode may not be sent a user's text, so the builder ran as named.
```

Nothing is written, no helper is marked used up, and the task is not stopped. The slice summary counts this line with the other seat lines (`deploy/driver.py`, `seat_summary`), so a seat that keeps refusing shows at the end of a slice. A fault in the seat code itself gives `Seat ?: the seat state could not be used, so the builder ran as named and no switch was made.` and is counted the same way.

## Open decisions

1. **Seats during a usage pause (task Q-0905).** Should the swap also happen during a usage pause, so that the loop moves on to another signed in helper at once and does not wait for the first one's allowance to return? The decider is the owner. My recommendation: keep today's behaviour, where the paused helper restarts after the wait, and revisit after the first seeded slice on Modal has shown that the swap at the next start works. Swaps are triggered only by a model's usage limit being reached; umwayi units and caps never trigger one (owner, 2026-12-18).

