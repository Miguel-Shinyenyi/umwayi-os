date: 2026-12-19
pr: 516
what: Ten queue tasks and the Modal boot fault message in one pull request
tests: tests.test_g0347c_seed_workdir, tests.test_g0347b_seed_replace, tests.test_g0347_ten_tasks_boot, tests.test_g0326_seed, tests.test_modal_projects

The first slice on Modal with seeded files printed only the class of the boot fault, so nobody could tell which file broke the first goal start. This change prints a short redacted message with it. It also builds the points the guide made on the capability work: the Codex bearer variable name is now only configured and not signed in, records older than a day show as old, the qwen sign in field is honest, the tests that could skip or always pass now fail when they should, and the design probe's process is named in the doc. The slice's first sign in report no longer prints false not signed in lines or makes a wasted Claude call before the project user exists. The login docs gain two owner steps and the first plan approval sentence no longer contradicts the owner decision. All of it is UNVERIFIED on Modal until the next slice runs.

The owner then said yes to the seed fix: a repeat seed replaces the three whole files of rule A, so a stale agents.yaml on Modal no longer survives, and yes to keeping the whole `.cursor` and `.grok` folders as login paths. New tests in tests.test_g0347b_seed_replace pass on fakes. Not run on Modal yet.

The owner then ran `agent validate` in the Modal project shell. It listed nine problems, all the same: every agent's workdir was a folder of the owner's own machine, missing on Modal. That was the real cause of the boot fault, not a stale file alone. The seed now rewrites such a workdir to a folder in the project user's home when it places or replaces agents.yaml, changes no other line, and says how many it rewrote. Unverified on Modal until the next seed and slice.
