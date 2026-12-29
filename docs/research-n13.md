# Research n13: tests that hold a date literal (date bomb sweep, slice 1 of 9, Q-1889)

## Purpose

Tests with a literal date like 2026-12-2x rot once the real date passes it. Slice 1 checks the first 50 test modules (alphabetical path order) of the 310 files that match `2026-12-[23][0-9]`, and makes each independent of the real clock.

## Current state

Result: none of the 50 modules reads the real clock against a literal. Each passes with the clock set to 2026-12-05, 2026-12-29 (today), 2026-12-31, 2027-01-20, 2027-02-15 and 2027-07-01. The dated literals in them are data (a fixed `today` handed to the code, queue or log text, history in comments and docstrings). Where a module needs the real clock (test_g0307_fixes: `TODAY = time.strftime(..., time.gmtime())`), it already computes it from the real clock. No test file was changed, because a change would only add noise.

Slice 1 list (the next slice starts after tests/test_g0395_prior_art.py): tests/agents/test_g0574_exit_cause, tests/autonomy/test_gates, test_status, tests/budget/test_change_values, test_credits, test_g0589_fast_failure, test_providers, tests/goal/test_g0520_prune_missing, test_g0523_dirty_scope, test_g0526_scope_revert, test_g0539_fix_carry, test_g0587_status_part_fallback, test_g0592_status_part_guard, test_guidance_lessons, test_limit_swap_guide, test_limit_swap, test_plan_refusal_word, test_supervisor_commit, tests/test_ci_shards, test_deploy_projects, test_g0304_deploy, test_g0304_logins, test_g0306_fixes, test_g0307_fixes, test_g0313_g0314, test_g0315_probe_routes, test_g0341_guide_points_509, test_g0344b_guide_points_511_512, test_g0367_seed_main_goal, test_g0368_seed_queue, test_g0370_session_probe, test_g0372_cli_session_flags, test_g0373_cli_audit_fixes, test_g0374_probe_fixes, test_g0376_guide_0347, test_g0377_modal_test_2, test_g0378_modal_test_3, test_g0380_aider, test_g0382_modal_test_6, test_g0383b_panel_lines, test_g0384_boot_no_day_limit, test_g0386_boot_ceiling, test_g0387_route_platforms, test_g0388_route_platforms_more, test_g0389_route_check, test_g0390_session_mode, test_g0391_trial_and_shuffle, test_g0392_panel_revote, test_g0394_panel_seats, test_g0395_prior_art.

## Decisions log

- No faketime on this Mac. A runner (below) moves the clock in process: it replaces datetime.date and datetime.datetime (today, now, utcnow) and time.time, gmtime, localtime, strftime before the test module imports. Run: `python3 -B runclock.py 2027-02-15 tests.test_x` from the repo root, one module at a time.
- Positive control: a scratch test `assertLess(date.today().isoformat(), "2026-12-31")` gives OK at 2026-12-29 and FAILED at 2027-02-15, so the runner does catch a date bomb.
- A first run showed test_g0307_fixes failing at 2027-02-15. That was the runner: gmtime was not yet moved, so the test's own `TODAY` stayed real. After the runner moved gmtime the module passes at every clock. Not a bomb.
- Not covered: tests that start a subprocess (the child has the real clock). None of the 50 depends on that for a date.
- Flow place: tests and the CI shards, outside the goal flow. No step becomes automatic; the runner is the proof for the next slices.

## Open questions

- Slices 2 to 9 may find real bombs (a literal deadline compared with the real clock). Recommendation: run the same runner first on each slice and change only modules that fail, as slice 1 found none among 50.
- Keep the runner in the repo as `tools/`? It needs a source-side file, which this slice may not add. Recommendation: the owner or the next source builder adds it as `tools/runclock.py`.

## Sources

- FreezeGun, fetched 2026-12-29, https://github.com/spulec/freezegun : "calls to datetime.date.today() and time.time() ... will return the time that has been frozen." Emulated: the same idea (replace the clock before import), with a shifted clock instead of a frozen one and no third party package. Not emulated: freezegun's patching of already imported names.

## Runner (not committed as a file)

```python
"""Run one unittest module with the clock moved: python3 runclock.py YYYY-MM-DD module"""
import sys, os; sys.path.insert(0, os.getcwd())
import datetime as _dt, time as _time, unittest
_RD, _RDT = _dt.date, _dt.datetime
target = _RDT.fromisoformat(sys.argv[1] + "T12:00:00+00:00")
delta = target - _RDT.now(_dt.timezone.utc)
class DT(_RDT):
    @classmethod
    def now(cls, tz=None):
        r = _RDT.now(tz) + delta
        return cls(r.year, r.month, r.day, r.hour, r.minute, r.second, r.microsecond, r.tzinfo)
    @classmethod
    def utcnow(cls):
        return cls.now(_dt.timezone.utc).replace(tzinfo=None)
    @classmethod
    def today(cls):
        return cls.now()
class D(_RD):
    @classmethod
    def today(cls):
        r = DT.now(); return cls(r.year, r.month, r.day)
_dt.datetime = DT; _dt.date = D
_real_time = _time.time
_time.time = lambda: _real_time() + delta.total_seconds()
_rg, _rl = _time.gmtime, _time.localtime
_time.gmtime = lambda s=None: _rg(_real_time() + delta.total_seconds() if s is None else s)
_time.localtime = lambda s=None: _rl(_real_time() + delta.total_seconds() if s is None else s)
_rs = _time.strftime
_time.strftime = lambda f, t=None: _rs(f, _time.localtime() if t is None else t)
unittest.main(module=None, argv=["x", sys.argv[2]], verbosity=0)
```
