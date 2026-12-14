date: 2026-12-14
pr: 428
what: task branches are merged with the root's own copy of the merge tool, a task in review that conflicts with main gets one fix try before the owner is asked, and a pull request body counts each check once
tests: `tests/test_muse_try_03.py` (5).

After tries 1 and 2 merged on 2026-12-14, the loop had two finished tasks ready to publish and neither moved. Each pass printed that merging main conflicts and that the owner should resolve it. One conflicted only on the number of a known limit, which try 1 had taught the merge tool to solve, but umwayi ran the task branch's own old copy of the tool. The other was 191 commits behind main and conflicted on one docstring, and nothing tried to repair it.

It is like a workshop that repairs each machine with the manual printed the day the machine was ordered, even after the manual was corrected, and that calls the owner for every jammed drawer without first asking the person at the bench to open it. Now the newest manual is used, and the person at the bench gets one try.

Muse Code built this as its third of ten tries. A branch merged by hand past its reviewed tip is still refused, and a conflict the one fix try cannot solve still goes to the owner.
