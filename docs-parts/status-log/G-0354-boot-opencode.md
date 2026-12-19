date: 2026-12-19
pr: none
what: Boot skip lines, the day marker freed after a try with no plan, and OpenCode counted as signed in
tests: tests.test_g0354_boot_opencode, tests.test_g0343_first_goal_bootstrap, tests.test_g0347_ten_tasks_boot, tests.test_g0350b_modal_logs, tests.test_deploy_container

The slice after the seed ended with no Boot line at all, because Boot had tried once that day, left a marker, and a goal from that try was still unplanned. Boot now says why it skips in one line, removes the marker when its try made a goal but no plan, and names the unplanned goal so the owner can stop it and let the next slice try again. The panel line also called OpenCode not checkable, though the owner had put it back in work: it now counts as signed in when its login files are present and its credentials import worked. This closes queue rows Q-0992, Q-0994 and Q-0995. Not run on Modal yet.
