date: 2026-12-17
pr: none
what: Muse try 8, part 3 of users and user accounts: projects and modules with versioned main goals
tests: tests/test_muse_try_08_projects.py

Built part 3 only: `umwayi/accountprojects.py` grows the part 1 project list into real projects, because the chat in part 4 hangs off a project and needs a main goal that grows. Each project keeps `project.json` with its modules and a `goal-versions.jsonl` with one version per save, plus an outline a page can draw as a mind map. Creation reuses the part 1 call so the 10 project limit and its fixed line stay in one place, and every read follows the part 1 isolation rules with admin reads audited. Checked with 31 tests on planted temp roots covering create, list, isolation both ways, the audited admin path, the 11th project refusal, append on change, oversize refusals, history growth counts, module limits and slugs, the outline shape, path tricks, corrupt files and threaded saves, plus a demo run that prints the outline and the history. Not done: parts 4 to 11, the Modal app, and the pages.
