date: 2026-12-12
pr: 382
what: An OpenCode agent may name further models in `agents.yaml` (`models:`). A model that answers that its usage limit is reached is written down for the day, and `agent run` does the run again with the next one. On pull request 381 the panel's OpenCode member had one model, it was used up, and the merge went to the owner.
tests: `tests/agents/test_opencode_models.py` (real child processes with the fake OpenCode); not yet seen with a real used up model in an ACP session.
