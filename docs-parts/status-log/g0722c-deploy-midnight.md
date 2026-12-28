date: 2026-12-28
pr: 592
what: G-0722c, the deploy workflow runs only at midnight UTC or by hand (owner order 2026-12-28). A scheduled run deploys main only when the tests passed for that commit, else says Deploy skipped and ends red. The skipped job is gone.
tests: `tests/test_g0722c_deploy_midnight.py` plus the deploy pins in test_g0304, test_g0311 and test_g0313; text only, no real run.
