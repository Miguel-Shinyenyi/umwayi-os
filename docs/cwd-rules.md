# Rules with a `cwd` matcher (Q-1456)

## Purpose

PR 574 gave OpenCode actions a `cwd` (`generic_action`). Before, only Claude Code sent one. This table lists every shipped rule that has a `cwd` matcher and what changed for an OpenCode call. Pinned by `tests/test_g0705_cwd_rules.py`. The owner's live `rules.yaml` is seeded on Modal and may differ: re-run the test against it with a copy.

## Current state

| rule id | file | platform | answer | OpenCode call before | OpenCode call after |
| --- | --- | --- | --- | --- | --- |
| none | `rules.yaml` (generic copy) | | | no change | no change |
| `builder-no-chain`, `builder-no-git-output`, `builder-write`, `builder-shell`, `builder-shell-bare` | `goal.rules.example.yaml` (commented out) | claude-code | No, No, Yes, Yes, Yes | Ask me first, no rule | same: the platform matcher keeps OpenCode out |
| `auto-yes-opencode-rm` (written by the panel vote) | the live `rules.yaml` | opencode | Yes | Ask me first (no cwd) | Yes inside the task worktrees only |

## Decisions log

- 2026-12-26 (G-0705b, Q-1456): the inventory was read from the repo copy only. No rule changes meaning, so no queue row for the owner. Kiro has no `cwd`: its calls never match a `cwd` rule, and the `rm` path guard cannot run there.

## Open questions

- Re-run `tests/test_g0705_cwd_rules.py` on a copy of the owner's live `rules.yaml` from Modal: this table covers the repo copy.
