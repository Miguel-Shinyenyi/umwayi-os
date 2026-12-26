# Research g0704a: a path check by code for the scoped `rm` rule

## Purpose

Close the open question of g0703a. The scoped Yes rule for `rm` matches command text and the `cwd` of the call. A link made inside a task worktree by a tool other than `ln` (a written git checkout, an archive extract, a file write of a link) lets `rm link/x` delete outside it.

Place in the owner's flow: goals build tasks in parallel (the builder step). The check is in the adapters, so it runs for every builder before any rule is asked. The rule file stays a plain matcher.

## Current state

Reproduced on this Mac with a planted root, a real task worktree folder and real links (tests/test_g0704a_rm_symlink_guard.py).

- Old: the rules alone answer Yes to `rm link/x`, `rm -r link` and `rm link/x link/y`, where `link` points outside the worktree. The matcher sees only text.
- New: `gate.rm_guard(action, root)` in `adapters/common/umwayi_gate.py`. For a shell call that starts with `rm` and runs in a task worktree it resolves every non option argument against the real cwd with `realpath` and refuses when the path leaves the real task worktree folder (the first folder below `<root>-worktrees`), is the folder itself, has a part that is an owner file name, `.git`, `.umwayi` or `.opencode`, or cannot be resolved (`~`, `$`, backtick, unclosed quote). A glob is expanded and every match is checked, with its fixed prefix.
- A cwd named inside the worktrees whose real path is outside is refused (the Claude Code cwd is not resolved by its hook).
- Wired in `adapters/stdio/hook.py` (OpenCode, Muse and every other stdio platform) and `adapters/claude_code/hook.py`, before any rule. Kiro has no cwd, so the Yes rule cannot match there either.
- Still Yes: `rm src/a.py`, a link to a place inside the worktree, a dangling link whose target is inside.

## Decisions log

- Code, not a matcher: a rule sees text, a link is a fact of the disk. The rule file is unchanged.
- Refuse anything that cannot be resolved (shell expansion, parse error) rather than guess.
- `rm link` where the link points outside is refused although `rm` would only remove the link. The owner's order was to follow links and refuse; it is the safe side.
- A call outside a task worktree is left to the rules (they give Ask me first, as before).
- The guard names are a copy of `amend.OWNER_WORDS`; a test pins them equal. The suffix equals `goalgit.SUFFIX`, also pinned.
- The refusal is a deny from the adapter, like `muse_guard`; it is not written to the logbook as a rule block.

Sources (fetched 2026-12-26):

- https://codeql.github.com/codeql-query-help/go/go-unsafe-unzip-symlink : "To fix this vulnerability, resolve pre-existing symbolic links before checking that the link's target is acceptable". Emulated: resolve first, then test containment.
- https://osv.dev/GHSA-3wwj-8j6r-q339 (node-tar advisory) : "Both symlink-target checks collapse `..` lexically before considering symlinks, so the intermediate symlink is never seen". Emulated: no lexical test; `realpath` follows every link. Not emulated: its proposed fix of rejecting `..` after other segments (our path rule already refuses `..`).
- https://www.sentinelone.com/vulnerability-database/cve-2026-41364/ : unfetched (HTTP 429). The search summary said the patch added a boundary resolve so that all symlink targets stay in the sandbox.

## Open questions

- Time of check to time of use: a link could be made between the check and the `rm`. The builder runs one call at a time, so the window is the same call. A closer fix is a mount namespace, not in scope.
- A logbook row for a guard refusal, so the panel can count them (queue task if wanted).
- Next Modal run: a refused call shows the helper the text `umwayi adapter: blocked, an rm argument resolves outside the task worktree, or to an owner file or a guard folder (.git, .umwayi, .opencode).` and `rm src/a.py` inside a worktree still runs.
