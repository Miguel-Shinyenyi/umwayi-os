# Research G-0694c: docs only reject, pending checks, Sources line, judge repair

## Purpose

Fix five findings of the e2e35 run: S1-14, S2-12 and S3-18 (pull request 571, a docs only change, was rejected `tests_missing` by both judges while its checks still ran), S3-10 and S1-04 (builder tries failed for a missing research id, and the report says no fix try starts) and S1-05 (a judge verdict dropped as "not accepted: no research").

## Current state

- The panel reads a pull request while its checks run on purpose (`deploy/shadow.py` judge_early). Nothing told the judges the checks were open, or that a documentation change needs no test.
- `tests_missing` was decided by the judges alone. No rule removed it for a docs only change (`umwayi/panel.py` classify knows `docs`, the vote did not use it).
- The Sources check reads `res.reader.tail`, the last `TAIL_KEPT` = 8 printed lines (`umwayi/goalrun.py` TAIL_KEPT, `check_builder_report`). The builder prompt said "add one line Sources" (`umwayi/research.py` block) but not where. A builder that prints its story after the line loses it. This is the likely cause of the four failed tries.
- Fix tries DO start after `no_research_source`. Log e2e35: G-M0118 fix try 1 at line 1226, G-M0085 at line 1216, G-M0117 at line 1315 and its fix try passed at line 1463. Only G-M0065 shows no start in the slice. The halt line "Nothing more of goal ... starts" (`umwayi/goalloop.py:1925`) is printed when the fix cap is used or the try was refused for the pass. The log has no line that tells which for G-M0065 (earlier days are not in it: its goal budget was already spent, line 1105). Not changed, no evidence of a defect.
- The judge repair prompt `SAME_VOTE + tail + Nonce` (`deploy/judgelog.py`) has no Sources instruction. `_sourced` in `deploy/panelstep.py` then drops an accept with no Sources line twice ("not accepted: no research", e2e35 line 1423). The drop is by design; the repair prompt caused it.

## Decisions log

1. Docs only change: `shadow.docs_only(paths)` (docs/, docs-parts/, .md). The judge prompt gets `DOCS_NOTE`. A reject code `tests_missing` on such a change is replaced by `unclear` in `shadow.vote` (`void_codes`), as `rescope` already does for `scope`. Source: GitHub treats a docs only change as one that needs no build, via path filters ([troubleshooting required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)). A forced green is a lie (Mergify), so we do not accept: we only drop a reason that cannot hold ([path filters are not a ci gate](https://mergify.com/blog/path-filters-are-not-a-ci-gate)).
2. Pending checks: `vote(..., ci_pending=True)` from `judge_early` only. The prompt gets `CI_PENDING_NOTE`, and `tests_fail` becomes `unclear`. A merge queue waits for the required checks to report before it decides ([managing a merge queue](https://docs.github.com/en/enterprise-server@3.20/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)). The merge step still waits for CI, so no judge verdict can merge early. `tests_missing` on a code change is a fact of the diff and stays.
3. Sources line: the builder prompt (`with_research(prompt, last=True)`) says to print `Sources:` and `Pins read:` as the very last lines (`SOURCES_LAST_NOTE`). The check is not loosened. Same proven pattern as a merge queue: state the rule where the actor reads it.
4. Judge repair: `judgelog.sources_reminder(prompt)` adds the research ids and the Sources instruction to the short repair prompt. The check in `panelstep._sourced` is unchanged.
5. S3-10 and S1-04 reader claim "no fix try starts": decided not a bug for three of four goals (log lines above). G-M0065 is not explained by the log.

## Open questions

- G-M0065 in e2e35: was its fix cap used? Run `umwayi goal report G-M0065` on the Modal volume. If not, the silent skips in `_retry_failed` (`umwayi/goalloop.py:1544`, the busy and held keys) need a printed line.
- Should the halt line say "its 3 fix tries are used" instead of "Nothing more starts"? Tests pin parts of that text, so it was not changed here.
- The builders `u-hermes-build` exited 1 with no reason (S3-07); not in this scope.
