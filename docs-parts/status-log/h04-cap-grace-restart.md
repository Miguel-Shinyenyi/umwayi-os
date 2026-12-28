date: 2026-12-28
pr: 597
what: H04. The body cap goes down for a refusal when it was already learned (E49-01); an Aider exit 0 with no change names a cause word (E49-21); SIGTERM saves the changed files in 15 s of grace as a delta that restore adds (E49-25); the ask clock says a restart redid the slice (E49-26).
tests: `tests/test_h04_cap_grace_restart.py` (13), plus the snapshot, ask clock, fit and proxy modules. Research: [research-h04.md](research-h04.md).
