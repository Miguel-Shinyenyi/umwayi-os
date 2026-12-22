# Test modules whose kernel parts run only in CI (G-0461)

## Purpose

Checked on 2026-12-22 on a Mac. Each module below imports and runs on the Mac, but its kernel tests are skipped there. A skip is not a pass. The CI runner is Linux and reports Landlock ABI 8, so the kernel parts run there.

## Current state

- `tests/test_bypass_paths.py`: the six planted-bypass paths need a confined child. The kernel must refuse with EACCES, so Landlock must exist. Mac result: 13 tests, 7 skipped.
- `tests/test_confine.py`: the ruleset tests call the Landlock system calls. `CiKernelTests` fails a CI runner that has no Landlock instead of skipping. Mac result: 36 tests, 16 skipped.
- `tests/test_landlock_probe.py`: reads the ABI the kernel reports, one fact for the CI log. Mac result: 1 test, 1 skipped.

A fourth module has the same reason for part of its tests: `tests/agents/test_confined_run.py` (the confined runs need Landlock, or Seatbelt with a local socket).

Why none is made runnable on the Mac: the reason is the kernel, not a slow test or an environment check. A fake kernel would prove nothing about the kernel refusal. The parts that do not need the kernel (the plans, the lists, the refusal words) already run on the Mac.

Two other modules skip only a part when `node` is missing: `tests/test_merge_main.py` and `tests/test_merge_main_files.py`. They run in CI, which has node, and are slow on the Mac. They are not kernel tests.

## Decisions log

- 2026-12-22 (G-0461): no kernel module is made runnable on the Mac. A fake kernel proves nothing about the kernel refusal.

## Open questions

- Should the three kernel modules print the Landlock ABI they ran under in the CI log? Only `tests/test_landlock_probe.py` does today.
