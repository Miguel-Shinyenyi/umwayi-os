# Research n15: Copilot login files exist but the token is stale (guide row G-0420 notes 3 and 4)

## Purpose

PR 604 made `container.copilot_login_files` treat non empty Copilot login files as signed in with no request. This note says what the first real Copilot call does when the token behind those files is stale or revoked, and closes the status log archive and ci map table checks of note 3.

## Current state

Before the change, a builder run of Copilot that ended with `Error: Authentication failed` went like this:
- `umwayi/failcause.py` `classify`: cause not_signed_in (word `authentication failed` in SIGNIN_WORDS). `No authentication information found` was not known (unknown).
- `umwayi/verdictwhy.py` `exit_class`: no_login. `umwayi/goalrun.py` `_Run.after_exit`: result row `sign_in` in the agent results table, cause word `agent_exit_nonzero` (exit 1) or `agent_exit_2`.
- `_Run.cool_builder` calls `roleseats.error_why("copilot", ...)`. READY_TABLE for copilot held only a usage_limit line and the generic lines match `not signed in` and `not logged in` only, so it returned None and the mark was `exit_2` for COOL_S (10 minutes). After that Copilot was drawn again and failed again.
- The cause `agent_exit_nonzero` is not in FREE_NOT_RESTARTS, so the failed run is a failed task and a fix try that draws Copilot counts as a try. The first build is not a fix try; the next draw skips Copilot only while the mark lives.
- The container sign in check returns `files` (no request), so no `sign_in` mark is written at slice start.

After the change: `roleseats.READY_TABLE["copilot"]` has a sign_in line for `authentication failed`, `no authentication information found` and `not authenticated`; `failcause.SIGNIN_WORDS` knows `no authentication information`. The builder is marked sign_in: out until a login file stamp changes or 24 hours (LOGIN_FILES has no copilot row, so 24 hours). The counted failed run (cause `agent_exit_nonzero`) is not changed: it is shared by every helper and the mark now stops the repeat.

Note 3: all 11 rows removed from docs/status-log.md by commit 829121ef (PRs 266 to 273, 277, 278, 280) stand in docs/status-log-archive.md, byte identical to the removed rows. The ci map table lists only python test files with a non empty entry (W47a in `tools/ci_map.py` `table_markdown`), so test_n08_q1879 and test_n08_q1881 (empty entries) have no row by design. It is not truncated.

## Decisions log

- The wording comes from GitHub's page "Authentication errors" (found by search; the page itself was not fetched): `Error: Authentication failed` for an expired or revoked token, `No authentication information found` for no stored credential.
- Narrowest change: the cause classification already matched the stale token text; only the readiness line was missing. No change to goalrun.
- Emulated: a circuit breaker that opens on an auth error (a 401 is not retried). Not emulated: an uncounted try for a sign in fault, because that is a change for all helpers.
- Flow place: tasks built in parallel (builder draw). The fix makes the bench of a signed out Copilot automatic.

## Open questions

- Should `agent_exit_nonzero` with exit class no_login be an uncounted try, bounded by FREE_RESTARTS? Recommendation: yes, as a separate goalrun change for every helper, after a Modal run shows the repeat.
- Add copilot to `roleseats.LOGIN_FILES` so a new login ends the mark early? Recommendation: yes, with the paths of `snapshot.LOGIN_PATHS["copilot"]`; the test that keeps both in step must change with it.
- Live line for the next Modal run: a `Draw: ... skipped` line for the Copilot agent with `not signed in` after a failed run.

## Sources

- https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/troubleshoot-copilot-cli-auth (unfetched, from a search result): "Authentication failed" for a token that may be invalid, expired, or lack permissions.
