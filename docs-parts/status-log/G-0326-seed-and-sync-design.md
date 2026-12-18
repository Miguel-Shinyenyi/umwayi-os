date: 2026-12-18
pr: none
what: the seed step that copies the personal root files to a project's Volume once, plus the onboarding page and the sync design
tests: python3 -m unittest tests.test_g0326_seed tests.test_g0304_deploy tests.test_deploy_container tests.test_deploy_driver

A slice on Modal clones the public repo and has none of the files that stay out of git: the queue, `agents.yaml`, `autonomy.yaml`, `main-goal.md`, the memory folder and the logbook. Without them the Modal project cannot run the owner's tasks, so an end to end test could not start. The owner decided on 2026-12-18 that these files stay out of git and go to Modal through the terminal.

This change adds that step. `docs/umwayi-seed.sh` is a bash script. By default it is a dry run that prints names and sizes. With `--go` it runs `modal volume put` into the folder `/seed/` of the project's Volume. At slice start `deploy/seed.py` stages that folder into the project's home. After the driver's clone, it copies each staged file into the root only when no file is there. It never overwrites, adds the names to the root's own git exclude file, and prints counts only.

Think of the way a new user's home is filled from `/etc/skel`: once, and never over what the user made.

The order mattered. The driver clones into the root only when it has no `.git`, and a clone into a folder that already has files fails. So the files wait in a staging folder until the clone is done.

The two way sync is a design page only, with three options and a recommendation. Nothing in it is built. The checks use fake folders and a fake modal program. No real slice has run with the seed.
