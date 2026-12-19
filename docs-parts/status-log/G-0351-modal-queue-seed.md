date: 2026-12-19
pr: none
what: Modal queue ids get a side letter, and the seed keeps dated copies of the files it replaces
tests: tests.test_g0351a_queue_side, tests.test_g0351b_seed_everything, tests.test_g0326_seed, tests.test_modal_projects, tests.test_deploy_container

The first Modal slice made a decision row numbered Q-0969, the same id as a task on the owner's Mac, because the two queues number rows apart. The owner chose a side letter: a row made on Modal is now Q-M0001 and up, from its own counter, and every id parser accepts the letter. The same change answers the guide's review of PR 517: a seed that replaces rules.yaml or units.yaml keeps a dated copy in the home, prints one line naming the files, and the doc says how to undo skip-worktree. An audit of the owner's live root found nothing else the Modal run needs. Not run on Modal yet.
