date: 2026-12-28
pr: 601
what: n05: the review lane no longer waits for the checks of a pull request while an answer or a plan waits (Q-1874, e2e51 waited 616 s); the pull request is read again when its checks end. The wait line says "at most N s of waiting for the checks" (Q-1872).
tests: tests/test_n05_ci_wait.py: two tests fail on the old code, two pin the unchanged wait and the re-read.
