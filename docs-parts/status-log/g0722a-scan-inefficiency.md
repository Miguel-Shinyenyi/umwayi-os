date: 2026-12-28
pr: 592
what: G-0722a. The internal scan has a new kind, inefficient: four fixed code rules (I1 poll, I2 serial slow calls, I3 repeated read, I4 flat floor), report only unless scan_fixes, silenced by a `scan: ok` comment.
tests: tests/test_g0722a_scan_inefficient.py (28); muse_try_06, scan_files, scan_uncalled, g0505_scan_dead run one at a time.
