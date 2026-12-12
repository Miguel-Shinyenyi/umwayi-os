date: 2026-12-12
pr: 382
what: When an OpenCode model is stopped by its usage limit, the next model gets a handover note at the start of its prompt: which model was stopped, the uncommitted files of the working folder, and the notes the stopped model kept in `.umwayi-notes.md`. A copy is in `.umwayi/handover/`.
tests: `tests/agents/test_opencode_models.py`; not yet seen with a real stopped model.
