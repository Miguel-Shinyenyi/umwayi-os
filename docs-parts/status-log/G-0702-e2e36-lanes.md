date: 2026-12-26
pr: 574
what: the e2e36 run answered in one pull request: the shadow file class no longer hands a pull request to the owner (G-0699), the CI shards are rebalanced from 7 to 10, and eight lanes fix what the run showed (free restarts, merge conflicts in a fix try, outside patches, unmatched tool calls voted into a new Yes rule, judge reasons, one CI clock, the Aider body and Bedrock throttle, driver spend lines, agent names, gap counts, halted leaves sent back for vetting, goal creation, the overlap line)
tests: python3 -m unittest tests.test_g0699_shadow_no_file_class tests.test_g0702a_free_restarts

The e2e36 run on Modal showed that the self project stayed on one module with 35 goals, none finishing, and that umwayi handed its own pull request to the owner as a budget file class although shadow mode has no never list. This pull request fixes the file class call sites, rebalances the CI shards, and lifts limits that stopped work in shadow mode. Each fix has a test that fails on the old code.

Not done: the worktree cap hand off and the 4 hour bench on rule blocks (queued as Q-1434 to Q-1436), the Bedrock cause word and route pause (Q-1443, Q-1444), and any Modal proof. The next Modal run must show the live lines named in the pull request text.
