section: Agent options
title: What the try-7 agent option keys (Opt-1, Opt-5 to Opt-8) do not cover yet
number: 502

Step 12 (2026-12-17): an agent entry may carry nine optional keys, each refused
on the wrong platform and absent by default (absent leaves the argv byte for
byte as before). `schema` lets one ask carry a JSON schema (Muse
`--output-schema` with a temp file, Claude Code `--json-schema` with
`--output-format json`); the vote, gaps and proposal schemas live as data in
`umwayi/agentflags.py` with a parser that equals the pipe parser on the saved
real replies, but no grow, vote or plan caller is switched to schemas.
`max_budget_usd` (0.01 to 100) passes `--max-budget-usd` on Claude Code; Muse
has no such flag, so the UU count after the run stays the cap there.
`system_text` (a project file, at most 8 KiB, read at launch) and
`exclude_dynamic` pass `--append-system-prompt` and
`--exclude-dynamic-system-prompt-sections`; Muse lists no equivalent, so both
are refused there. `images` (1 to 4 .png or .jpg, each at most 5 MiB) passes
repeatable `--image` on Muse only; `add_dirs` (1 to 4 existing folders, never
the home folder or /) passes `--add-dir` on Claude Code only. `allowed_tools`
and `disallowed_tools` (1 to 30 names) pass `--allowedTools` and
`--disallowedTools`; never looser (no bare `*`, no bare `Bash`, no overlap).
`permission_profile` passes `--permission-profile` on Muse only; the help names
no fixed profile words, so any plain id word is accepted. The other branch
(muse/try-07-agentopts) changes the same launcher lines for fallback models,
compaction, max tool output bytes, session and effort; the merge is resolved by
hand after.

- The Muse schema temp file is written at argv build time and not removed
  after the run; a later step should pass it through the run folder or remove
  it when the run ends.
- A Claude Code ACP chat ignores the new run flags the way it ignores the file
  model today; the keys are validated but change nothing on that transport.
- `parse_structured` on JSON of the wrong shape is a ValueError; only a
  non-JSON answer falls back to the pipe parser.
