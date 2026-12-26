# Platform rows in units.yaml

## Purpose

A run is priced by the row `platforms.NAME` of the root's units.yaml, where NAME is the platform word of the agent row (`umwayi/units.py`, `reading`). A platform with no row is read at `limits.unknown_worst_case` and tagged unknown. G-0567 made `deploy/rootstate.missing_rows` name such platforms in the run log. This page lists which platforms of the owner's agents have no row, what each is billed against, and the line the owner would add. Code never writes units.yaml: the owner approves each row. Linked from [bedrock.md](bedrock.md).

## Current state

Read on 2026-12-24 from the repo (`umwayi/routetable.py`, `umwayi/limitwindows.py`, `umwayi/agents.py`, `units.yaml`, `agents.example.yaml`) and, read only, the owner's `~/workspace/umwayi-self/units.yaml` and `agents.yaml` (platform words only). The owner files were not changed.

The agents of project self use these platform words: antigravity, bedrock, bedrock-aider, claude-code, codex, copilot, cursor, droid, grok, hermes, muse, opencode, vibe. The owner's units.yaml has a platform row for: bedrock (tokens), copilot, droid, codex, vibe, agy, cursor, grok, hermes (runs). So five words have no row that matches:

| platform word | billed against | can it reach a card | line the owner would add |
| --- | --- | --- | --- |
| `antigravity` | a Google plan; paid plans refresh every 5 hours, free tier unpublished (`limitwindows`) | unknown | `platforms: antigravity: reading: runs, run_micros: UNKNOWN`. The owner's file has this row under the word `agy`. The agent rows say `antigravity`, so the `agy` row is never read. Rename the row key or add a second one. |
| `bedrock-aider` | AWS credits, a paid route (`free: false`); the 5 percent stop counts it with `bedrock` | yes: `docs/bedrock.md` says to stop every call if the card is charged | `platforms: bedrock-aider: reading: tokens` (the same shape as the `bedrock` row; the model rates are under `models:`) |
| `claude-code` | a subscription with a 5 hour and a weekly window (`limitwindows`) | unknown | none for measured runs: the telemetry receiver gives the cost. For a run with only token counts: `platforms: claude-code: reading: usd_micros, fallback: tokens`, with `models:` rates |
| `muse` | free credits, the `muse` provider of units.yaml (`credits_uu`), with the owner's acceptance | no: free credits, public repo only | `platforms: muse: reading: runs, run_micros: UNKNOWN`. Muse reports no cost to umwayi. |
| `opencode` | free models on a free tier, 429 at its limit (`limitwindows`); an agent on provider `amazon-bedrock` is priced by tokens at the `models:` rates instead | free tier: unknown; Bedrock provider: yes, it is the AWS account | `platforms: opencode: reading: runs, run_micros: UNKNOWN` for the free tier |

`UNKNOWN` means the repo does not hold the figure. The shape of the line is the one `missing_rows` prints, with the per run limit as its figure; the owner chooses the number. No price is stated here. The row for `kiro` is not needed: no agent of project self uses it.

Which platforms made the 2,300 UU of unknown in the e2e20 log is not read from the repo: the run log is not in it. By the table, the candidates are the five above.

## Decisions log

- 2026-12-24 (G-0572): the table is a list for the owner to act on. No row is added by code, and the owner's units.yaml is not touched.

## Open questions

- What does the owner want as `run_micros` for muse, opencode and antigravity? A figure of one run, in micros of a dollar.
- Should the platform word `agy` be an alias of `antigravity` in `umwayi/units.py`, so the row key and the agent word need not match? That is a code change and is not made here.
- Does the owner's Google plan behind `agy` reach a card, and is the Claude Code seat a flat subscription? The repo does not say.

The optional line `limits.failed_fast_share: 0.1` (Q-1278) cuts what a helper run that exits non-zero in under 90 seconds with no request is charged: declared reading times the share, never below what was measured. An unknown reading is cut the same way when the run failed in under 5 seconds with no request (it stays tagged unknown). See [budget-governor.md](budget-governor.md). Add it only after the code that reads it is deployed.
