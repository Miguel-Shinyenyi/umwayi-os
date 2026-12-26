# Research g0703a: a scoped `rm` rule, and no 4 hour bench for a rule block

## Purpose

Two owner answers of 2026-12-26.

- `rm` inside the task worktree is allowed by a scoped Yes rule, written through the amendment vote of G-0702b (lane b of PR 574). Every other `rm` stays refused.
- Q-1436: a tool block by a rule no longer benches the builder for 4 hours in shadow mode.

Place in the owner's flow: goals build tasks in parallel (the builder step). In shadow mode the panel stands in for the owner. The vote and the rule write run in the panel steps (`deploy/amendlane.py`). The swap runs in the goal run (`umwayi/goalrun.py`, after a block).

## Current state

Reproduced on this Mac with a planted root (tests/test_g0703a_rm_scoped_rule.py, 13 of its 18 tests fail on the code of PR 574 and pass now).

- Old: an OpenCode `rm` call matches no rule, so it is Ask me first. Three of them on two runs are counted (`amend.unmatched_shapes`). `rm` was not eligible, so `bench_unmatched_builder` benched the builder for `HARD_FAULT_S` (4 hours). A call refused by a No rule was not benched at all, so the same builder was drawn again.
- OpenCode actions carried no `cwd` (`adapters/common/umwayi_gate.py` `generic_action`), so no rule could hold a call to the task worktrees. Muse and Claude Code actions had it.
- A `contains` matcher strips outer spaces from its values (`rules._norm`), so " /" would mean any slash.
- `CHAIN_PARTS` held `&&` but not a single `&`, so `ls & curl x` passed the read only Yes rules. Fixed here for all shapes.

## Decisions log

- Eligible: `rm` joins `amend.SCOPED_SHELL`, not `SAFE_SHELL`. `curl`, `execute` and every unknown shape stay never proposed. The count and the vote are those of G-0702b (3 calls, 2 runs, two judges of two platforms, apply in shadow mode after a backup, `review_by` 60 days).
- Three rules are written as one amendment: `auto-yes-opencode-rm`, `auto-no-chain-opencode-rm`, `auto-no-path-opencode-rm`. No beats Yes.
  - Yes: platform, shell type, `cwd__prefix` the fixed worktree folder of the root (`goalgit.worktree_root_of`), `input_workdir__exists: false` (a call that names another folder could be the folder of another task), command starts with `rm `.
  - No (chain): `&& || ; | backtick $( > < &`.
  - No (path): `..`, `/.`, `~`, `$`, quotes, backslash, `* ? [ {`, the owner files (rules.yaml queue.md agents.yaml units.yaml autonomy.yaml guidance.yaml credits.yaml jobs.yaml main-goal.md projects.json logbook.md), `.git`, `.umwayi`, `.opencode`, `opencode.json`, and any argument that starts with `/` or `.` (values "x /" and "x ." for every last character x, because outer spaces are stripped).
  - What is left is a relative path with no way out of the folder the call runs in. `rm -r build` is allowed; `rm -r .`, `rm -rf /`, `rm ../x`, `rm .git/config`, `rm rules.yaml`, `rm a; rm b` are No.
- `cwd` is added to the OpenCode action: the hook `cwd`, joined with a `workdir`, links followed (`realpath`), so a link inside the folder cannot name a place outside it.
- Q-1436: `swap_on_rule_block` marks the builder out for `RULE_SWAP_S` (5 minutes) after a block by a rule in shadow mode (in `after_block` and in the fix try move), with one fixed line that names the call and the rule. `bench_unmatched_builder` uses the same swap for an unmatched call that no vote can resolve (`amend.votable` is false: not eligible, or the rule is in rules.yaml already). A votable call keeps the 20 minute wait for the vote (`AMEND_BENCH_S`). A usage limit keeps its own bench and swap (`after_exit`); `after_block` returns before the swap for it.
- Not changed: `helper_denied` keeps 4 hours (`bench_denied_builder`). It is the CLI's own denial with no allow flag, not a rule block, and no vote or rule changes it.
- Existing pins changed on purpose: `test_g0702b_unmatched_calls` (rm is no longer never proposed; the stub of `after_block` gets `swap_on_rule_block`), `test_g0694d_benched` (the unmatched tool bench is the swap, not 4 hours).

Sources (fetched 2026-12-26):

- https://opencode.ai/docs/permissions/ : "The last matching rule wins, so the specific exceptions follow the broad rule." Emulated: a broad allow with specific refusals. Not emulated: last wins; umwayi keeps "No beats Yes", which is stricter.
- https://www.gnu.org/software/coreutils/manual/html_node/rm-invocation.html : unfetched (the page did not answer in 30 s). The idea named from memory: `rm` refuses `/` by default (`--preserve-root`). Our rule refuses it by path shape.

## Open questions

- Symlinks: `rm link/x` where `link` is a link made by the builder inside the worktree reaches outside. The matcher sees only text. A builder cannot make a link with a rule that allows `ln` (none exists: `ln` is Ask me first). A path check by code in the gate would close it.
- Own worktree only: the rule is fixed text per root, so it holds the worktree folder, not one task. The launch folder of a builder is its own worktree and `workdir` is refused, so a call reaches only that folder.
- Glob refusal means `rm *.pyc` is refused (swap). A later vote could add a rule.
- Next Modal run: look for `Amendment A-NNNN proposed for rule auto-yes-opencode-rm (...)`, `the panel voted, result accepted`, `applied in shadow mode: rule auto-yes-opencode-rm`, then no `tool_shell (rm)` refusal for a call inside a worktree. For a refused path: `is swapped out for 5 minutes after the call tool_shell (rm) that rule auto-no-path-opencode-rm refused` and no `out for the next 4 hours`.
