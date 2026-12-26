# Research behind G-0689f (stale data rule text, and ten real rotation runs of e2e34)

## Purpose

Two docs jobs. First: after the owner's order of 2026-12-26 (open source projects, a `public: true` root sends the user's text to every known helper), two notes still stated the old rule. Second: the guide asked for a table of ten real rotation runs, built from the Modal run e2e34 log, with every cell taken from a real log line.

## Current state

- The rule in code: `umwayi/datarule.py` `reads_user_text`. A root with `public: true` in `units.yaml`: every known agent may be sent the text. A root without it: the old rule (signed out free OpenCode route out, a `free_credits` provider out, a platform with no `providers` row out unless in `DATA_RULE_DECIDED`). An unknown helper or an unreadable file is out in every root. Details: [research-g0689d.md](research-g0689d.md).
- Stale text found with `grep -rn -i 'train' docs docs-parts` and a search for "public work only" and "never receives": `docs/muse-route-design.md` (section "Data use on free credits": "treat everything sent to Muse ... may train Meta models", "Only public umwayi-os work goes to Muse") and `docs/projects-a-and-b.md` (section "The data rule" and Q-p1). Both are rewritten in place. Neither is built from `docs-parts/`, and `docs/goals.md` is untouched.
- Lines that stay, because they are still true for a root without the mark or are history: `docs/third-party.md` line 38 (public work only goes to Muse; the owner sets the public mark), `docs/bedrock.md` line 52 (Bedrock refuses a root without `public: true`), `docs/opencode-goal-helper-design.md` line 117 (the D-93 acceptance), `docs/muse-trust-and-hook.md` line 32 (public work only, as the data rule says), `docs/model-routing.md` lines 80 to 82 (what OpenCode says about its free models), `docs/KNOWN-LIMITS.md` lines 4886 and 4899 (already say a public root lifts it), and the status-log rows in `docs/status-log.md` and `docs-parts/status-log/` (dated history rows). The `docs/third-party.md` sentence "only public umwayi-os work is ever sent to Muse" is consistent with the new rule only if "public" means a root marked `public: true`, which is what it says.
- The log: `/Users/miguelshinyenyi/.claude/jobs/71673805/tmp/e2e34.log`, 851 lines, read only. Times are UTC (`Z`). The per agent platform is only named in the "Agent results" table at lines 818 to 832, and in lines 555 to 557 for one planner run. A run line itself names agent, role, start or end and result, but not the platform.

### Ten real rotation runs of e2e34

Each row is one run of one helper. "Platform" is the cell of the agent in the "Agent results" table (line in the last column). "Result" and "cause" are quoted from the run line (the line in the first column) or the line right after it (cited).

| Log line | Time (UTC) | Agent | Platform (table line) | Role | Result | Cause word |
|---|---|---|---|---|---|---|
| 202 | 2026-12-25 23:22:01 | u-builder | claude-code (821) | builder | "ended after 47 s with exit code 0 and no commit" | no_commit (204) |
| 207 | 2026-12-25 23:22:04 | u-bedrock-aider-gptoss20b | bedrock-aider (831) | builder | "ended after 171 s with exit code 0 and no commit" | no_commit (208) |
| 251 | 2026-12-25 23:26:11 | u-codex-build | codex (826) | builder | "ended after 45 s with exit code 0 and no commit" | no_commit (253) |
| 276 | 2026-12-25 23:29:04 | u-agy | antigravity (828) | judge | "no verdict line (reply 0 chars, took 33.9 s, exit 2 ... exit class refused)" | usage limit ("Agent u-agy: usage limit reached", same line; 277 "refused by agent run (limit)") |
| 284 | 2026-12-25 23:29:21 | u-vibe | vibe (827) | judge | "answered with a verdict (accept, ok) on queue decision Q-M0266" | none (passed) |
| 291 | 2026-12-25 23:30:02 | u-opencode | opencode (822) | judge | "answered with a verdict (accept, ok) on queue decision Q-M0266" | none (passed) |
| 302 | 2026-12-25 23:31:01 | u-guide | claude-code (820) | judge | "answered with a verdict (accept, ok) on goal G-M0116 task T-01" | none (passed) |
| 410 | 2026-12-25 23:35:09 | u-codex | codex (825) | judge | "answered with a verdict (accept, ok) on queue decision Q-M0270" | none (passed) |
| 472 | 2026-12-25 23:37:24 | u-bedrock-opencode-gptoss120b | opencode (830) | builder | "ended after 74 s with exit code 0 and no commit" | no commit (472; 478 "failed (outcome)") |
| 664 | 2026-12-25 23:46:41 | u-copilot | copilot (824) | judge (reserve, tie break) | "answered with a verdict (reject, unsafe) on queue decision Q-0987" | none (a verdict, not a fault; 666 "reserve judge u-copilot broke the tie") |

Coverage: 8 platforms (claude-code twice, codex twice, opencode twice, bedrock-aider, antigravity, vibe, copilot), 4 builder runs and 6 judge runs. The log has more than ten such runs; the table lists the first of each kind it found, not all. No tester run line of its own was found in the log: the tester seat appears in "State: waiting. Guide u-guide, builder u-droid-build, tester u-agy." (line 354) and in "Answered by the panel ... tester u-builder in place of u-codex" (line 453), neither of which gives a start, a time and a result for a tester run. The summary table (lines 820 to 832) counts tester runs inside `roles` and `runs` (for example u-codex "tester, judge", 12 runs, 12 ok) without separating them. A planner run appears once: line 555, "Refused plan of goal G-M0133: agent u-guide, platform claude-code, cause: field: task 1, rule field (each task has exactly the keys ...)", which is a plan refused, so a failed run with the cause word `field`.

### What the log cannot show

The log is one slice of one run, about 41 minutes (23:14:57Z to 23:55:16Z, with the end at 23:57:14Z). It cannot show: how often a seat rotates over many runs (the "vote 745 of the rotation" numbers at lines 297 and 417 are counters, not a history); whether a swap by usage limit works end to end for every platform (lines 124, 328 and 474 say a swap seats another builder, but the log has no line proving the new helper then finished the task); the draw order and weights that picked a helper (only the result "Panel seats: judges u-vibe and u-guide, reserve u-copilot" is printed); the real token or money cost of a run (the lines show budget units, not provider bills); the exact time a limit ends for every helper (only u-agy prints a reset, 135 h, at line 276); or a run of a helper that was not drawn (the log says "Did not run: ... 36 did not run" at line 833, with the reason, but no run). It also shows a platform only through the summary table, so a platform cell here is the table's word and not a field of the run line.

## Decisions log

- 2026-12-26: rewrite the two stale notes in place, not add a new note beside them, so a reader finds one current rule. The new text names the three parts of the rule (public root, non public root, fail closed) and points at `umwayi/datarule.py`. Source of the proven system: a public repository on GitHub is readable by everyone, so sending its text to a tool adds no exposure: https://docs.github.com/en/repositories/creating-and-managing-repositories/about-repositories (same source as [research-g0689d.md](research-g0689d.md)).
- 2026-12-26: the table takes only cells quoted from the log, with line numbers. No invented cell, and where the log has no tester run line the doc says so. No proven system applies to this decision: it is a record of facts, so no https source is given (none was read).
- 2026-12-26: no code, no test module, no `docs/goals.md` line, no `docs-parts` edit. A single new line was added to `docs/panel.md` to link this note.

## Open questions

- Should `docs/third-party.md` line 38 and `docs/bedrock.md` line 52 say "a root marked `public: true`" in those words? They are true as written but short.
- The log has no separate tester run lines. Should the loop print one fixed line per tester run (agent, role, start, result), so the next table can include tester and planner runs? This would be code and an owner stop, so it is not built here.
- The u-opencode line 504 says "limit words: yes" with exit 2 and a logbook lock, while the summary table (822) calls the cause `sign_in`. The two disagree on the cause word. Not changed here; a reader of the next log should know which is right.
