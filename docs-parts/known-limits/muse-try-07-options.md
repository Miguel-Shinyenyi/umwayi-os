section: Helper tools and the repository
title: Options of the helper tools and of GitHub that umwayi-os does not use yet
number: 493

Read on 2026-12-16 from `muse exec --help`, `claude --help`, `gh pr merge --help`, the repository settings, `umwayi/muse.py`, `umwayi/agents.py`, `.github/workflows/ci.yml` and `deploy/`. Each line is an option that exists and is not used. None is a defect; each is a gap for goal creation.

- Structured replies: Muse has `--output-schema` and Claude Code has `--json-schema`. umwayi asks for pipe text and parses it, so a reply with backticks, an empty reply or an unreadable line is a fault the parser must catch.
- Model fallback and effort: only an OpenCode agent can name further models used in turn. Claude Code has `--fallback-model`. The Muse launcher refuses a model and an effort option; the plan already has a model and an effort column per task.
- Long runs: Muse has context compaction settings, `--max-tool-output-bytes` and `--session-id`; Claude Code has `--session-id`. A fix try starts a new session instead of continuing the builder's.
- Cost cap: Claude Code has `--max-budget-usd`. umwayi counts UU after a run. Muse has no such flag.
- Rules as system text: Claude Code has `--append-system-prompt`. The guidance lines travel in the prompt.
- Images and a second folder: Muse `--image`, Claude Code `--add-dir`.
- Tool permissions: Claude Code `--allowedTools` and `--disallowedTools`, Muse `--permission-profile`. umwayi sets its own permission mode, settings file and hook.
- Merging: the repository does not allow auto merge and does not delete a branch after a merge. umwayi merges with `gh pr merge --merge --match-head-commit`, no `--delete-branch`. On 2026-12-16 the remote held 479 branches, 463 of them merged into main, and the clone held 124 worktrees. The ruleset on main requires the `result` check and forbids deletion and force pushes; it has no merge queue rule, so the one-pull-request-at-a-time rule is the only queue.
- CI: the workflow has no `merge_group` trigger, so a GitHub merge queue could not run the checks. A merge queue may need an organization repository; not checked.
- Modal: the app uses an image, a volume, a secret and a schedule. It sets no retries and no warm container. Not checked whether either would help.
- Not read: OpenCode beyond its ACP launch, `git` features beyond worktree, diff, log, merge, push, fetch, apply and notes, and umwayi's own optional keys in units.yaml, rules.yaml and guidance.yaml.
