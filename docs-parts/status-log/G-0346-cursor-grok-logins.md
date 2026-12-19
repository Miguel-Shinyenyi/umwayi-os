date: 2026-12-19
pr: none
what: Cursor and Grok Build sign in folders join the login paths
tests: tests.test_g0346_cursor_grok_logins, tests.test_g0304_logins, tests.test_g0315_probe_routes

The owner signs the helpers in once inside the login container and the slice copies the sign ins from the private logins Volume. Until now Cursor and Grok were not on that list, so a sign in made in a throwaway shell was lost with the container, and a snapshot would have carried their folders. This change adds the two folders, `.cursor` and `.grok`, to the login path list. A snapshot now leaves them out and a slice copies them from the owner's folder. The pinned lists in two tests changed, and a new test checks that look alike names such as `.cursorrules` are refused. Nothing ran on Modal: whether either CLI keeps its token in that folder is unverified. The image still does not install either CLI, because that needs checked downloads, and this is a guarded change, so the pull request waits for the owner.
