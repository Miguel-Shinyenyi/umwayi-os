section: Modal deploy security (G-0363)
title: the workdir rewrite and the boot failure line say what happened without private values; two owner claims in the docs are marked open
number: 565

These are facts of the code and docs of this change. Nothing ran on Modal with it.

- The seed prints one line per rewritten `workdir:` of `agents.yaml`: `agents.yaml key workdir was rewritten for agent NAME`. It names the key and the agent, never the path value. An entry with no `name:` line above it shows `(unnamed)`.
- The Boot failure line now scrubs through `umwayi.scribe.scrub_message`, which uses the same patterns as the builder's lines (`clean_line`): key shaped runs, Bearer words, emails, secret-like names with the word after them, and absolute paths. A foreign absolute path (any path, not only `/home`, `/root`, `/Users`) now shows as `<path>`. `clean_line` still drops a line whole; `scrub_message` keeps the rest of the message so the cause stays readable.
- Already built before this change: a dated copy of each replaced seed file under `<home>/.seed-backup/YYYY-MM-DD/` with one line naming the files (PR 518), and the command that undoes the hiding of a replaced file (`git update-index --no-skip-worktree`) in `docs/modal-seed-and-sync.md`. This change adds a test that both stay.
- The docs no longer show a vendor install script piped into a shell. The owner downloads the script, reads it, then runs the vendor's documented command. The Cursor and Grok install lines stay unverified.
- `docs/modal-deploy.md` and `docs/ui-workflow.md` no longer call the Boot first plan self approval (Q-m6) or the Stitch first lane an owner decision. No queue row records the owner's yes, so both read `recommended by the guide, owner decision open`. The queue row Q-0940 records the owner's yes to starting the first goal by itself with approval by the panel, not to the driver approving the plan.
- The owner check test in `tests/test_g0344_guide_points_510.py` builds its rows from the smallest valid row and asserts the line names `2 different owners` and no id.
