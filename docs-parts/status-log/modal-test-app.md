date: 2026-12-08
pr: none
what: `deploy/modal_app.py` runs a fixed umwayi-os test suite (smoke, goal with fake helpers, or Landlock) in one Modal Linux container with `modal run`, one CPU, 30 minutes, no secret, and writes one result line to a Modal Volume (G-0170, steps 1 to 3). The owner signs in to Modal once; Claude Code never handles a token. A real goal on Modal is not built. Owner stop: a new file that talks to a cloud service.
tests: `tests/test_modal_app.py` reads the file as source (fixed suites, timeout, no secret, never deployed, private folders not shipped); CI has no `modal` package.
