date: 2026-12-14
pr: 417
what: a build that changed no file of its task while a listed file is missing fails at once with no tester, and its next try is judged as a first build
tests: `tests/goal/test_nothing_built.py` (13).

On 2026-12-14 the task G-0193 T-02 cost 341 UU and ended with the owner, and it never had a chance. Its packet listed four files, one of them a test file the task had to make. The builder changed none of them and wrote only its two notes. umwayi did not notice. It paid a tester, which found no test file and no code. Then it paid for three fix tries, and each one that made the test file was refused, because a fix try may not touch a test file. That rule is right, but here there was no work to protect.

It is like a builder who is sent to put up a shed, leaves a note and goes home. The inspector is then called out to an empty plot, and the repair crew that follows may fix what is there but may not bring timber. Now someone looks at the plot first. If it is empty, no inspector is called, and the next crew comes as builders, not repairers. The picture stops being true in one place: umwayi does not ask why the first builder left.

This change does not check the plan, and a build that changes one listed file with one empty line is work to it.
