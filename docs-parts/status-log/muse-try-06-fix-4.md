date: 2026-12-16
pr: none
what: Try 6 fix 4: tasks and pull requests that were not fully hands off
tests: `tests/test_muse_try_06.py` (the 35 new tests of Q-0646, Q-0592, Q-0645, Q-0629, Q-0627 and Q-0628)

Real runs of 2026-12-15 and 16 showed six faults, each one queue row of the goal root. A pull request closed without merge left its task in review for ever with the stale not-open line; a failed task whose own pull request merged was not recorded; a behind-main pull request that was red or twice rejected got no merge and no fix while it held the slot; `goal answer` lost to the loop lock at once; the `result` check read a stale shard report after a rerun of only the failed job; and two clock-counting tests failed by timing.

Now a CLOSED pull request records `pr_closed` and its task needs the owner; a failed task with its merge commit on main is recorded merged; a mergeable but behind and held pull request gets main merged once before the next fix try through the existing conflicting path; `goal answer` waits 30 seconds polled for the lock with one fixed refusal line; the two timing tests run on a fake clock; and the shard collection needs this workflow change, which is the owner's file and is not edited here: in `.github/workflows/ci.yml`, in the `Upload the shard report` step of the `test` job, add `overwrite: true` beside the artifact name, so the rerun of only the failed job replaces that shard's old report instead of failing beside it:

```yaml
      - name: Upload the shard report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: report-${{ matrix.python-version }}-${{ matrix.shard }}
          path: reports/
          if-no-files-found: error
          overwrite: true
```
