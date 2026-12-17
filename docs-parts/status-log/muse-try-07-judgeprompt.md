date: 2026-12-17
pr: none
what: Muse try 7 judgeprompt, the judge reads the aim as a change not made yet
tests: python3 -m unittest tests.test_muse_try_07_judgeprompt tests.test_muse_try_07_vote tests.test_muse_try_07_excerpt

A first real pass showed Out-17. The Claude judge rejected leaves for what the leaf itself will add. Ask20 adds tests/test_task_graph.py and got tests_missing with Expected task graph test is missing from slice. Ask22 splits the two muse try files under 1500 lines and got wrong_behaviour with Both try files still exceed 1500 lines. Ask28, ask32, ask34 and ask38 are the same kind. The Muse judge on the same leaves accepted.

Now the vote prompt carries a fixed note before the data blocks and the files the goal creates block when new is not empty. Both judges get the same text. Ask17 style contradictions still reject.
