date: 2026-12-19
pr: 517
what: Modal audit fixes: rules.yaml and units.yaml seeded, log line fixes, GitHub token for goal pushes
tests: tests.test_g0350a_personal_files, tests.test_g0350b_modal_logs, tests.test_g0350c_goal_path, tests.test_g0326_seed, tests.test_modal_projects

The first real slices on Modal started the first goal but never planned it. Three parallel audits found why. The owner's live rules and budget files never reached Modal because the root there is a clone that holds the generic copies; the seed now carries them, rewrites their Mac paths by key and hides them from git. The slice log had four misleading lines, including a false panel line printed before the project user existed and an OpenCode version read as unknown; they are fixed. A goal push would have failed because no GitHub token reached git; it now does. Open: the queue id collision between the two queues, the units copy that ships to Modal, and the token Secret itself. Nothing here ran on Modal yet.
