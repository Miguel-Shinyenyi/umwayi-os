# Research n53: the seed lost token_env on the Modal claude rows

## Purpose
The seed replaced the Modal project's agents.yaml with the owner's Mac copy and rewrote only `workdir`. The Modal copy had `token_env: CLAUDE_CODE_OAUTH_TOKEN` on the four platform claude-code rows (u-guide2, u-guide, u-builder, u-tester). The Mac copy has none and cannot have it: `umwayi/agents.py` refuses `token_env` without `confine: true` unless the process is a cooperative Modal container. Without the line a Claude run got no token, the gate said `login: not signed in`, and planning (`agent_cannot_be_gated`) and every Claude judge and guide run failed on Modal. The old Modal copy is kept in `.seed-backup/<date>/` of the home.

Place in the flow: before the panel chat and the main goal. It is the seed step of a slice start. The fix makes the sign-in line automatic for the admin's project, so no one edits the Modal file by hand after a seed.

## Current state
- `deploy/seed.py place(..., token_ok=False)`: for `agents.yaml` the staged copy gets its workdir rewrite, then `_lost_keys` compares it with the old copy by agent name, then `_token_rows` adds `token_env: CLAUDE_CODE_OAUTH_TOKEN` (after `timeout_minutes`, else after `command`) to each row with `platform: claude-code` and `command: claude` that has none. The name is the one in `TOKEN_ENV_NAMES`. No value is read or written.
- `deploy/driver.py prepare` passes `token_ok=agents.cooperative_container(self.environ)`. `deploy/container.py child_environ` sets `UMWAYI_COOPERATIVE_CONTAINER=1` only when `token_allowed` is true (project owner equals `UMWAYI_ADMIN_OWNER`), so a non-admin project never gets the line. The seed does not know the owner; the word is the same check.
- Lines: `agents.yaml key token_env was kept or added for N claude rows: NAMES.` and `Seed: the Modal agents.yaml has key X on N rows that the owner copy lacks.` (keys and counts only).
- Proof: `tests/test_n53_seed_token_env.py` (10 tests). It loads the seeded file with `agents.load` as a cooperative container (works) and as a non-admin (the admin copy fails, the non-admin copy loads). On a `git archive HEAD` copy all 10 fail.

## Decisions log
- Emulated: Kubernetes declarative apply retains fields that another writer set on the live object (fetched, https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/: "This method retains writes made to live objects without merging the changes back into the object configuration files."). The seed likewise keeps the Modal-only line. Not emulated: a three way merge of every key. Only the one credential name is carried, and the loss of any other key is only reported.
- The line is added, not copied from the old file, so a Modal copy that lost it long ago is healed too.
- Only the exact name from `TOKEN_ENV_NAMES`, only platform claude-code with `command: claude`.
- The loss line is computed before the token add, so the loss stays visible each seed.

## Open questions
- Other Modal-only keys: the loss line names them but does not carry them. Recommendation: carry only keys a rule says belong to Modal (none yet); add one when a second case appears.
- Live check for the next Modal run: `agents.yaml key token_env was kept or added for 4 claude rows: u-guide2, u-guide, u-builder, u-tester.` after a seed, and no `login: not signed in` in the gates.
