section: Helpers
title: Two owner functions mount every project's Volume, and session resume is unverified for every CLI (G-0341)
number: 546

Two functions in `deploy/modal_projects.py` mount the Volume of every project: `set_flag`, which sets or clears the stop flag, and `shell_project`, the container for a person's terminal. That is safe only while there is one owner, who is allowed to see every project. With a second owner each project needs its own function or its own token. Session resume is assumed for every CLI and verified for none (`docs/helper-sessions.md`, table "Which resumes are verified"): a row flips only after a real run. The decision whether a swap also happens during a usage pause (Q-0905) is still open; swaps are triggered only by a model's usage limit being reached.
