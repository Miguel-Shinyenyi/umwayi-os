date: 2026-12-28
pr: 596
what: G-0722a. The internal scan has a new kind, inefficient: five fixed code rules (I1 poll, I2 serial slow calls, I3 repeated read, I4 flat floor, I5 pass count wait), report only unless scan_fixes, silenced by a `scan: ok` comment.
tests: tests/test_g0722a_scan_inefficient.py (36); muse_try_06, scan_files, scan_uncalled, g0505_scan_dead run one at a time.
