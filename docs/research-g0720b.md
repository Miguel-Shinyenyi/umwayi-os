# Research G-0720b: check_env_tmp is free only on proof (guide review G-0414 note 2)

## Purpose

PR 589 made a failing check that prints a missing temp directory phrase a free restart. A real code bug can print the same phrase, so the free restart needs proof. Where in the flow: the tester step of a fix try. The fix makes the proof automatic: the failing test modules run once more in a fresh TMPDIR with the real runner.

## Current state

- Before: the phrase alone ended the try as `check_env_tmp` (free, 3 in a row).
- Now: `goalrun.env_tmp_proof` reruns the modules of the failing checks (`goalpacket.check_modules`, the `python3 -m unittest tests.x` form) through `_run_test`, same worktree and environment, only TMPDIR new and empty (system temp, else beside the worktree; removed after). Same phrase again: proven, free. Passes, other output, timeout, no module to rerun, or a fault in the rerun: not proven, the try counts as `check_failed`. One line says which, for example `check_env_tmp not proven: the rerun with a fresh TMPDIR failed with other output (exit 1): ...`. Never raises.
- Limit: a check written as a sentence with no `python3 -m unittest tests.x` cannot be rerun by umwayi, so it counts. This is the safe side.

## Decisions log

- Rerun once, not three times: one clean rerun separates the machine from the code, and a second run adds time with no new evidence.
- Not proven counts the try: a free restart is the exception and needs evidence.

Research (fetched 2026-12-28):
- GitHub Actions, https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/re-running-workflows-and-jobs : "When you re-run failed jobs or a specific job, GitHub also re-runs the jobs that depend on them." Emulated: re-run only what failed. The page did not say a re-run uses a clean environment, so I claim nothing about that.
- Bazel, https://bazel.build/docs/user-manual : `--flaky_test_attempts` "specifies the maximum number of times a test should be attempted if it fails for any reason." and "A test that initially fails but eventually succeeds is reported as `FLAKY`". Emulated: a rerun decides the outcome. Not emulated: Bazel retries for any reason and does not separate infrastructure from code; umwayi does, by requiring the same phrase again.
- Not fetched, not used: Buildkite or Jenkins retry rules.
- Recommendation: keep one rerun. Open question: let the tester name a command for checks written as sentences.

## Open questions

Should a sentence check with no module be rerun by a guide-named command? Not decided.

Proof: `tests/test_g0720b_env_proof.py` (5 tests, stubbed `_run_test`). On old code they error: no `env_tmp_proof`.
