# research-g0705d: the hard list for voted Yes rules, the revert line, read only sed

## Purpose

Q-1460 (guide G-0401 ask 2): a vote of two judges writes a Yes rule into the run root's rules.yaml with no person. Some shapes must never get in that way. Q-1381: the vote path may propose read only `sed -n`, and nothing else new. Flow place: shadow mode amendment lane (`deploy/amendlane.py`), at the panel steps after the loop, before the next builder starts.

## Current state

- `umwayi/amend.py`: `SAFE_SHELL` (read only starts), `SCOPED_SHELL` (`rm` inside the task worktree, PR 574), `SAFE_TYPES`. Before this change only the allowlist guarded the apply. A record changed by hand after two accept votes was written as it stood (reproduced: `git push`, `sudo`, `ls && id`, `ls; id`, `ls $(id)`, `cat .env`, `printenv`, `env`, `curl`, `tee`, `rm`, `sed -i` all reached rules.yaml on the old code; 19 failures of the new test module on old files).
- New: `never_shape_reason`, `check_never_shapes` (run at propose time, before a vote in the lane, and at apply time in `apply_in_shadow` and `_append_blocks`), `refuse_never`, `revert_command`, `applied_lines`.
- New shape `sed -n` with a No companion (`SED_NO`: in place edit, `-e`, `-f`, `w` and `e` commands, blocks) next to the chain No rule. Start values need a digit or a slash address, so `sed -n p` and `sed s/..` never match.
- Owner files untouched: the repository's rules.yaml is never read or written (test pins its hash). Only the run root's file is changed.

## Decisions log

1. Deny wins over allow. A Yes rule of a vote must be a read only start of `SAFE_SHELL`, a read only tool type, or the scoped `rm`. Everything else is refused even with two accept votes. The hard list limits what a VOTE adds to builder Yes rules. It does not limit what the panel writes in files (owner 2026-12-25), so it fits round g0703 answer 6.
2. The scoped `rm` of PR 574 stays the one delete shape: only with `cwd__prefix` (task worktree) and `input_workdir__exists` matchers.
3. A Yes rule of a vote may hold only platform, type, `__startswith` (and the two scoped keys). A broader matcher (`__contains`) is refused.
4. `python3` is not read only (runs any code). It is in the hard list and never in `SAFE_SHELL`. Adding an interpreter is an owner decision.
5. A shape that is only a command word (`git`) can still be proposed: the Yes rule holds only the read only starts, so `git push` stays unmatched. The log only keeps the word, so counted evidence may include push calls. Accepted.
6. Revert: `python3 -m umwayi --root ROOT amend repeal A-NNNN` (the global `--root` goes before `amend`). It restores the old text, validated. It needs the owner's terminal (`cli._owner_only`). `cp <backup> rules.yaml` also works but drops later amendments.
7. `amend.applied_lines(root)` returns one text per applied, not repealed amendment: `Amendment A-0001 applied: rule <id>: <rule text> Backup: .umwayi/amendments/rules-before-A-0001.yaml. Revert: python3 -m umwayi --root ROOT amend repeal A-0001`. Builder DE calls it from `deploy/driver.py` at the slice end.
8. Sources (fetched):
   - https://opencode.ai/docs/permissions: "The last matching rule wins, so the specific exceptions follow the broad rule." It shows a deny for `git push *`. Emulated: deny entries for push and delete. Not emulated: last match wins (our rules let a No beat a Yes).
   - https://www.sudo.ws/docs/man/sudoers.man/: "Where there are multiple matches, the last match is used (which is not necessarily the most specific match)." and `!` with ALL "rarely works as intended". Emulated: a named deny list. Not emulated: negation inside an allow, which is why the Yes rule is an exact allowlist and not "all but".

## Open questions

- Owner: add an interpreter (`python3`) as a scoped shape? Recommended no.
- Repeal needs a terminal. In an unattended run the slice end line is informational. Should the panel get a repeal in shadow mode? Queue row text: "Q-new: amend repeal for the panel in shadow mode (revert without a terminal), guarded by the hard list".
- `git diff --output=FILE` writes a file. `--output` is in the hard list text check for starts only, not as a No companion contains value for the live rule. Queue row text: "Q-new: add --output to the git Yes rule No companion".
