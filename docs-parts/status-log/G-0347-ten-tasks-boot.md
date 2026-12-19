date: 2026-12-19
pr: 516
what: Ten queue tasks and the Modal boot fault message in one pull request
tests: tests.test_g0347_ten_tasks_boot, tests.test_g0345_helper_capabilities, tests.test_g0346_cursor_grok_logins, tests.test_g0343_first_goal_bootstrap, tests.test_g0347b_seed_replace

The first slice on Modal with seeded files printed only the class of the boot fault, so nobody could tell which file broke the first goal start. This change prints a short redacted message with it. It also builds the points the guide made on the capability work: the Codex bearer variable name is now only configured and not signed in, records older than a day show as old, the qwen sign in field is honest, the tests that could skip or always pass now fail when they should, and the design probe's process is named in the doc. The slice's first sign in report no longer prints false not signed in lines or makes a wasted Claude call before the project user exists. The login docs gain two owner steps and the first plan approval sentence no longer contradicts the owner decision. All of it is UNVERIFIED on Modal until the next slice runs.

The owner then said yes to the seed fix: a repeat seed replaces the three whole files of rule A, so a stale agents.yaml on Modal no longer survives, and yes to keeping the whole `.cursor` and `.grok` folders as login paths. New tests in tests.test_g0347b_seed_replace pass on fakes. Not run on Modal yet.
