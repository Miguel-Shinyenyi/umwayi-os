date: 2026-12-08
pr: none
what: On a Seatbelt start umwayi no longer also turns on Claude Code's own sandbox. macOS refuses a sandbox inside a sandbox (`sandbox_apply: Operation not permitted`, measured), and Claude Code's sandbox wraps each shell command in one with no unsandboxed fallback, so every shell command of a confined helper failed: in enforced runs 2 and 4b every git check came back unclear while the file checks passed. umwayi's Seatbelt profile confines the whole helper process. Linux and starts that are not Seatbelt are unchanged. Code: owner stop.
tests: `tests/agents/test_seatbelt_no_nested_sandbox.py` (no inner sandbox on a Seatbelt start, kept elsewhere; on a Mac a nested sandbox is refused).
