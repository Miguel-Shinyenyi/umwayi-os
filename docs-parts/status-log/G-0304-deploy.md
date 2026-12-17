date: 2026-12-17
pr: none
what: G-0304 part 4: the Modal deploy pipeline, and helper sign-in by each CLI's own status command, no API key
tests: tests.test_g0304_deploy tests.test_deploy_container tests.test_modal_projects tests.test_muse_try_06

A merge to main now has a path to Modal. A new workflow waits for the tests of the merge to pass, checks that the commit is on main, installs one exact version of the Modal client and deploys the project runner, and the accounts web app when the owner turns that on. By hand it can deploy an earlier commit as a rollback. Until the owner adds the two GitHub secrets it deploys nothing and says so.

Inside the container the helpers no longer sign in by an API key. Each one is asked by its own status command, as the project's user, and only the exit code is kept: signed in, not signed in, or unchecked when the CLI has no such command. The Secret that held the key is gone, and one Secret now carries the Claude subscription token. The image also installs Codex at an exact version. Opencode and Gemini are left out and the docs say why. Where the other helpers keep their login files is an open decision for the owner, with three options and a recommendation, because a login file is a credential and nothing was built for it.
