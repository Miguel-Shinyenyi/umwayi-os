date: 2026-12-17
pr: none
what: Muse try 7, budget: one allowance for a valid goal to rerun after spending its task budget
tests: tests/goal/test_answer_allowance.py

A task that stopped for fix_cap because its builder hit a dead default model had spent its whole task budget, so the next yes reran with nothing left and stopped at once. Now yes grants one allowance per task when spent is at or over budget: the task budget becomes spent plus the original budget, recorded as `allowance_uu` and `allowance_at` in the task file, and the rerun lines say the grant before anything runs. The grant never passes what the goal budget has left, and a second yes grants nothing with one fixed line.

The change touches `umwayi/goal.py` (the answer path and the rerun and resume lines) and the task file checks in `umwayi/goalstate.py` only. The packet sha is renewed with the new budget. Verified with the G-0322 numbers (415 budget, 512 spent) giving budget 927, and by running the real `goal answer` command on a planted root.
