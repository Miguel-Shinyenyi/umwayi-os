# umwayi-os on Modal: tests on a Linux container first

## Purpose

The owner asked (G-0170) to run umwayi-os on Modal, test it and record it, as the first step toward long goals that run in the cloud while the owner is away (the auto mode design, S3 of G-0149). This page says what is built, how the owner runs it, and what is not proven. `deploy/modal_app.py` is outside the `umwayi` package: the core stays standard library only, and only this file imports `modal`.

## Current state

### What is built

- `deploy/modal_app.py`: one Modal function that runs a fixed test suite in one Linux container (Debian slim, Python 3.12, git), one CPU, 2 GiB, a 30 minute timeout, and no secret attached. It is started with `modal run`, never deployed, so nothing keeps running after a run ends.
- Three suites, a fixed list: `smoke` (a few fast modules), `goal` (the goal suite: the supervisor end to end with fake helpers, no model), `landlock` (the Landlock tests: does this kernel offer it).
- Each run writes one small result (suite, exit code, the unittest summary line, the kernel release, the time) to the Modal Volume `umwayi-os-root` under `results/`, and prints it. No test output beyond the summary is kept.
- `tests/test_modal_app.py` reads the file as source, because CI has no `modal` package: the suites are fixed and exist, the timeout is at most 30 minutes, no secret or key name appears, it is never deployed, and `.git`, `.umwayi` and `memory/private` are not shipped.

### How the owner runs it

1. Once, on the Mac: `python3 -m pip install modal`, then `python3 -m modal setup` (a browser sign-in). Claude Code never types or reads the token.
2. From the umwayi-os folder, in order, each recorded:
   - `modal run deploy/modal_app.py --suite smoke`
   - `modal run deploy/modal_app.py --suite goal`
   - `modal run deploy/modal_app.py --suite landlock`
3. Each prints one line: `suite NAME: exit N, Ran N tests in Ns OK, kernel RELEASE`.

### Not built, not proven

- A real goal on Modal with a real helper (step 4 of G-0170, about 300 UU). It needs the whole root on the Volume (`.git`, the worktrees, the logbook), a helper login passed as a Modal secret, and an owner stop of its own.
- Landlock on Modal. Modal containers run under gVisor, which may not offer Landlock; the `landlock` suite finds out. Nothing here is called enforced or confined.
- The spend. Each run is bounded by its timeout and one CPU; the Modal account has its own usage limit. umwayi's budget governor does not count Modal spend.

## Decisions log

- 2026-12-08 (owner, G-0170): deploy umwayi-os on Modal, test it and record it; `modal run` only, no standing deploy; the owner signs in once and the builder never handles a token.
- 2026-12-08 (this page): steps 1 to 3 (smoke, the goal suite with fake helpers, Landlock) are built as one file with a fixed list of suites; the real goal is a later owner stop.

## Open questions

- **Q-m1.** For the real goal, does the whole root live on the Volume, or is it cloned fresh from GitHub each run? Recommendation: on the Volume, because the logbook and the worktrees are the state a restart needs.
- **Q-m2.** If Landlock is missing on Modal, which confinement there? Recommendation: bubblewrap if the container allows it; otherwise say cooperative and run only public goals.
