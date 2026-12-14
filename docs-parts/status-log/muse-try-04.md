date: 2026-12-14
pr: 430
what: the merge fix try resolves generated files and limit numbers by code and gives the builder only what is left, a try whose run came back with no builder is tried once more, and a clean leftover worktree of the same task is made again for a fix try
tests: `tests/test_muse_try_04.py` (23).

Minutes after try 3 merged on 2026-12-14, the loop used its new fix try on a real task, goal G-0187 task T-02, whose branch conflicted with main. The try ended in two seconds and no helper had started. Six files conflicted. Four were files no builder may edit: three generated files and a known limit whose only difference was its number. The fix try refused to start a builder as soon as one such file was in the list, and almost every task changes such files.

It is like a repair shop that sends a car away because the job sheet lists the odometer, which the mechanic may not touch, although the front desk resets the odometer itself. Now the front desk does its part first and hands the mechanic only the brakes.

Muse Code built this as its fourth of ten tries. A conflict in a test, a workflow, a rules file or another guard file that the code cannot resolve is still refused with no builder, and a loop that ended during its try still starts no second try.
