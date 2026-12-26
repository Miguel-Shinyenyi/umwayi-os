# Research g0704a: a path check by code for the scoped `rm` rule

## Purpose

Close the open question of g0703a. The scoped Yes rule for `rm` matches command text and the `cwd` of the call. A link made inside a task worktree by a tool other than `ln` (a written git checkout, an archive extract, a file write of a link) lets `rm link/x` delete outside it.

Place in the owner's flow: goals build tasks in parallel (the builder step). The check is in the adapters, so it runs for every builder before any rule is asked. The rule file stays a plain matcher.

## Current state

Reproduced on this Mac with a planted root, a real task worktree folder and real links (tests/test_g0704a_rm_symlink_guard.py).

- Old: the rules alone answer Yes to `rm link/x`, `rm -r link` and `rm link/x link/y`, where `link` points outside the worktree. The matcher sees only text.
- New: `gate.rm_guard(action, root)` in `adapters/common/umwayi_gate.py`. For a shell call that starts with `rm` and runs in a task worktree it resolves every non option argument against the real cwd with `realpath` and refuses when the path leaves the real task worktree folder (the first folder below `<root>-worktrees`), is the folder itself, has a part that is an owner file name, `.git`, `.umwayi` or `.opencode`, or cannot be resolved (`~`, `$`, backtick, unclosed quote). A glob is expanded and every match is checked, with its fixed prefix.
- A cwd named inside the worktrees whose real path is outside is refused (the Claude Code cwd is not resolved by its hook).
- Q-1453: ANY symbolic link on the way of an argument, or in the folder the call stands in (below the worktrees folder), is refused, also a link that stays inside and a dangling one. The check walks each part and never follows a link (`openat2` RESOLVE_NO_SYMLINKS), then the old real path test stays (RESOLVE_BENEATH). The OpenCode cwd is resolved by `generic_action` first, so a cwd that is a link shows as its real folder; the Claude Code cwd is raw and a link in it is refused.
- Q-1448: a refusal now writes one logbook row, `Rule rm-path-guard gave No; action type: tool_shell; command word: rm; matched word: rm` (`rules.log_guard_block`, run in a child by `gate.log_guard_refusal`), so `goalrun._BLOCK_ADDED`, `block_hit_since`, the panel counts and the 5 minute swap see it. No call text.
- Adapters: stdio (OpenCode, Muse, every stdio platform) and Claude Code evaluate the guard. Kiro has no cwd, so the guard does not run there. The OpenCode plugin calls the stdio hook. `adapters/claude_acp` is a canary only.
- E37-09: OpenCode `execute` (Code Mode, JavaScript in `code`) is now type `tool_shell` with the code as `input_command`, so the No rules on shell text apply and a block names a rule. Still Ask me first when no rule names it (owner text in rules.yaml). Not done here: one block line instead of two, and the card text (goalrun.py, goalstate.py are not my files). Queue row: `E37-09b: print one Blocked line for an OpenCode execute block and tell builders on the card not to use execute (goalrun.py, goalstate.py)`.
- Wired in `adapters/stdio/hook.py` (OpenCode, Muse and every other stdio platform) and `adapters/claude_code/hook.py`, before any rule. Kiro has no cwd, so the Yes rule cannot match there either.
- Still Yes: `rm src/a.py`, a link to a place inside the worktree, a dangling link whose target is inside.

## Decisions log

- Code, not a matcher: a rule sees text, a link is a fact of the disk. The rule file is unchanged.
- Refuse anything that cannot be resolved (shell expansion, parse error) rather than guess.
- `rm link` where the link points outside is refused although `rm` would only remove the link. The owner's order was to follow links and refuse; it is the safe side.
- A call outside a task worktree is left to the rules (they give Ask me first, as before).
- The guard names are a copy of `amend.OWNER_WORDS`; a test pins them equal. The suffix equals `goalgit.SUFFIX`, also pinned.
- The refusal is a deny from the adapter, like `muse_guard`, and now also a logbook No row (Q-1448).

Sources (fetched 2026-12-26):

- https://man7.org/linux/man-pages/man2/openat2.2.html : RESOLVE_NO_SYMLINKS "Disallow resolution of symbolic links during path resolution." Emulated: refuse any link. Not emulated: the kernel closes the check-then-rm race, we cannot.
- https://opencode.ai/docs/permissions : "If no rule matches, OpenCode uses `ask`." and it lists `execute` as its own action. Emulated: one table maps the tool name to an action type. Q-1456 (cwd rules inventory, docs/cwd-rules.md) uses the same differential idea: an added matching field changes old rules, so list them and pin the answers (seccomp/AppArmor path profiles: unfetched).

- https://codeql.github.com/codeql-query-help/go/go-unsafe-unzip-symlink : "To fix this vulnerability, resolve pre-existing symbolic links before checking that the link's target is acceptable". Emulated: resolve first, then test containment.
- https://osv.dev/GHSA-3wwj-8j6r-q339 (node-tar advisory) : "Both symlink-target checks collapse `..` lexically before considering symlinks, so the intermediate symlink is never seen". Emulated: no lexical test; `realpath` follows every link. Not emulated: its proposed fix of rejecting `..` after other segments (our path rule already refuses `..`).
- https://www.sentinelone.com/vulnerability-database/cve-2026-41364/ : unfetched (HTTP 429). The search summary said the patch added a boundary resolve so that all symlink targets stay in the sandbox.

## Open questions

- Time of check to time of use: a link could be made between the check and the `rm`. The builder runs one call at a time, so the window is the same call. A closer fix is a mount namespace, not in scope.
- Next Modal run: a refused call shows the helper the text `umwayi adapter: blocked, an rm argument crosses a symbolic link, resolves outside the task worktree, ...` and, in LOGBOOK.md, `Rule rm-path-guard gave No; action type: tool_shell; command word: rm; matched word: rm` and `rm src/a.py` inside a worktree still runs.
