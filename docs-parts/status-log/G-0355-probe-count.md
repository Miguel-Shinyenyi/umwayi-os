date: 2026-12-19
pr: none
what: The slice probes signed in route CLIs without a fresh record and counts the helpers in use
tests: tests.test_g0355_probe_count, tests.test_deploy_container, tests.test_g0315_probe_routes, tests.test_g0345_helper_capabilities

The owner knows that Antigravity and several other helpers are signed in on Modal, but umwayi-os counted only the helpers whose CLI has a status command, so those stayed invisible to the shuffle. The slice now probes each signed in route CLI that has no fresh record, with a real small call as the project user, and records the answer in the project's probes file. A probe that worked puts the helper in the count of helpers in use, even without a status command. The probes are capped in number, time and share of the slice, and they say plainly that they use subscription requests the budget does not count. Joining the shuffle still needs the owner's agent row and accept line. Closes the owner order of 2026-12-19. Unverified on Modal.
