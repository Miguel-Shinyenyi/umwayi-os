date: 2026-12-12
pr: 367
what: The panel's judges on real helpers. Every Muse run is started read only (`--disable-shell --disable-write --disable-web-tools`), so no hook file is asked for; a judge gets the change as text in its prompt (`gh pr diff`, at most 60000 characters, between marker lines, as data) and uses no tool; a change that cannot be read is not judged and a larger one goes to the owner; the last line of an ACP run ends before umwayi's own line. Real runs on 2026-12-12: Muse Code 1.4.28 skipped a write and a shell command (by hand), OpenCode 2.3.0 judged two made-up changes through `agent run`.
tests: `tests/agents/test_muse_platform.py`, `tests/test_panel.py`, `tests/test_panelstep.py`, `tests/agents/test_agents_opencode_run.py`; fakes only in the suite.
