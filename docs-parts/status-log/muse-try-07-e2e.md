date: 2026-12-16
pr: none
what: Muse Code try 7 end to end follow-up: three faults the dry run on the real root found
tests: python3 -m unittest tests.test_muse_try_07_module tests.test_muse_try_07_draw tests.test_muse_try_07_start tests.test_muse_try_07_connect

The dry run on the real root refused the main goal because its modules are bullets under Context, dropped other-module rows without naming them, and drew queue rows the plan lane would never take. This follow-up fixes all three on this branch only, with no push and no commit.

- The unknown-module refusal now names the heading to add (`## NAME` with its text under it), in both `deploy/maingoal.py` and the `tree grow --dry-run` line. The `none` wording is unchanged and the exception word stays `unknown`.
- Each `ask` writes one logbook entry through the same path it already used, now naming the dropped answer rows (at most 40 places and titles, then a count).
- Each drawn row title starts with the module mark (first word and a colon, the same rule the plan lane uses), stays one line of at most 200 characters with no pipe, keeps the `[node ID]` tail in the recommendation, and a second draw adds nothing. A drawn row is accepted by `goal._row_of_module`.
- Project start matches the name and the owner with `fullmatch`, so a trailing newline no longer passes. A name or owner with a slash, a dot, a newline, or an empty name is refused with the same fixed line and the hosting service is not called.
