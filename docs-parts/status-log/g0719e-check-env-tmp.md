date: 2026-12-28
pr: 589
what: G-0719e, E47-01. A tester check that fails with "tempfile could not find a usable directory" or "No usable temporary directory found" ends the try as check_env_tmp: a free restart (3 in a row, then it counts), a printed line, no fix_cap from the machine's fault.
tests: tests/test_g0719e_check_env_tmp.py (5), fails on old code; free restart, g0711b, g0710a, g0713c, g0705a, fix_try_runner pass.
