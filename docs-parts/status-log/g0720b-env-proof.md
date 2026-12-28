date: 2026-12-28
pr: 590
what: G-0720b, guide review G-0414 note 2. check_env_tmp is a free restart only on proof: the failing test modules rerun once in a fresh TMPDIR; same phrase again is free, anything else counts as check_failed and the line says why.
tests: tests/test_g0720b_env_proof.py (5); g0719e, g0711b, g0710a, g0713c, g0705a, fix_try_runner pass.
