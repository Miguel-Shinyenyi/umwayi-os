# Helper capabilities: which CLIs work, which have design tools

## Purpose

The usage limit shuffle swaps a helper only when a model or tool usage limit is hit. For that to work, umwayi-os must know
which CLIs it can swap to, which of them actually work, and which of them have a signed in UI design tool. This page is the
record of that knowledge. It is read only: nothing here starts a helper, signs in, or changes a route.

## Current state

- **Routes.** `umwayi/routetable.py` knows `cursor`, `grok`, `auggie` and `qwen` beside the older routes. All are
  `verified=False`: the flags come from each CLI's own help read on 2026-12-19, not from a run.
  - `cursor`: `agent -p`. Sign in: `agent login`.
  - `grok`: `grok --output-format json --always-approve -p`. Sign in: `grok login --device-auth`. Its JSON output will not
    match the probe's plain `ready` line, so the first probe may need a flag change. That is a fact to check, not a fix made here.
  - `auggie`: `auggie --mode json --print`. Paid plan (`free: False`). Sign in: `auggie auth login --headless`.
  - `qwen`: `qwen -p`. Sign in is browser only and its OAuth needs a paid plan (`free: False`, `headless_signin: False`), so it
    cannot be used on Modal.
  - `warp` and `freebuff` are in `NOT_ROUTES`: no print mode is documented, so they cannot take a run.
- **Lock group.** Since 2026-12-19 the x.ai installer links `grok`, `agent`, `gork` and `cursor-agent` to one shared program.
  Both CLIs are kept (owner decision) but never run at once: a route has `lock_group`, and `cursor` and `grok` share
  `agent-host`. `helpersession.use` takes one lock named `group-agent-host` for either, so while one runs the other is busy and
  the existing busy redirect sends the role to the next free helper of the row, or waits and then skips. Other helpers and
  routes without a group are unchanged.
- **Working.** `umwayi agent caps` (and `umwayi/helpercaps.py`, `working(root)`) lists the seat helpers (Claude Code, OpenCode,
  Muse) plus every route that is enabled, meaning a recorded probe that ran AND the owner's `accept NAME` line.
- **Design capable.** `umwayi agent probe` is for models. The design record is separate: `umwayi agent caps --probe-design NAME`
  runs `NAME mcp list` once and records, per tool (lovable, canva, v0, stitch), only a true or false (plus a `configured` map: listed with a way to sign in but not proven, such as a Codex bearer env var name or an agy `enabled`), with the time `at`, under
  `design` of that helper in `.umwayi/probes.json`. The output is parsed in memory and never kept. The parse rules, from real
  runs on 2026-12-19:
  - Claude Code: `lovable: URL (HTTP) - ✔ Connected` is true.
  - Codex: the Auth column says `OAuth`, or a bearer env var name is shown, is true. `Not logged in` is false.
  - OpenCode: `✓ lovable  connected` is true.
  - agy: `enabled` is NOT a sign in, so it is always false.
  - Any other helper has no recognised format and is false. Unknown counts as no.
  `design_capable(root, tool=None)` returns the working helpers with a true record. A design record never enables a route.

## How the new CLIs enter the shuffle

They enter through the existing gate only. `routeswitch.pool(root)` already adds every route that `routetable.enabled` accepts,
in sorted order, after the base pool. So a new CLI joins the shuffle when the owner has run `umwayi agent probe NAME` and added
`accept NAME` to `.umwayi/routes-accepted.txt`. `BASE_POOL`, `units.yaml` and the guard tests need no change.

One more step is needed before a route can take a run: an agent in `agents.yaml` whose platform is the route name (the redirect
looks for an agent of that platform). `agents.yaml` is an owner file, so it was not edited. The row for `cursor` and `grok`
is the owner's to add.

## Decisions log

- 2026-12-19, owner: keep both Cursor and Grok, and never use both at the same time. Built as one lock group.
- 2026-12-19, builder: the lock covers only the group's one lock, not a session record, because these routes have no run path
  with session words yet.
- 2026-12-19, builder: the shuffle needs no change to `BASE_POOL`. The gate is the probe plus the owner's acceptance.
- 2026-12-19, builder: auggie and qwen are known and flagged paid, so the report shows why they are not working. They are not removed.

## Open questions

- Does `grok -p --output-format json` print a line that `answered()` accepts as `ready`? Only a real probe shows it.
- Is the Grok free tier enough for builder work? The docs show a limited Free plan with no numbers.
- Does Codex show `Not logged in` for Stitch because its key is a header and not OAuth? Unconfirmed.
- Should an `agents.yaml` row for `cursor` and `grok` be added now, or after each has a recorded probe?

## The process that runs the design probe (G-0335 p5)

The design probe runs `NAME mcp list` through `umwayi/routeprobe.py`, one of the listed starter files of the pinned list in
`tests/test_automation.py` (agents.py, goalgit.py, goalpr.py, goalrun.py, provsign.py, report.py, routeprobe.py). The argument
list is fixed: `[program, "mcp", "list"]`, with no word taken from the helper's output or from a user. The environment is the short
list `ENV_KEEP`, stdin is closed, the time cap is 30 seconds and the output is cut at `MAX_OUT`.

## Old records and the word configured (G-0335 p2, p3)

A helper's design record shows as `(old)` in `umwayi agent caps` when its `at` is more than 24 hours old or cannot be read: a sign
out after the probe is not seen until the next probe. `configured` is not `signed in`: a bearer env var name in the Codex table, or
`enabled` in the agy list, says a tool is set up, not that a call works. Both are shown on their own lines.
