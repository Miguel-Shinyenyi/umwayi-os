date: 2026-12-16
pr: 476
what: Muse try 7 agent model field: agents.yaml model for Muse and Claude Code agents, --model passed before the prompt, model_gone line on a failed start
tests: python3 -m unittest tests.test_muse_try_07_agentmodel tests.agents.test_muse_platform tests.agents.test_agents_opencode_file tests.budget.test_run_options

The agents validator accepts `model` for platform muse (one token of at most 80 characters, no slash) and for platform claude-code (the `agent run --model` shape, reused), and refuses it for Kiro and the rest with the same style of message. `muse.exec_argv` takes an optional model and adds `--model MODEL` before the prompt, with the prompt last and every flag as before; a Muse run without a model builds byte for byte the same list. The file model reaches a Claude Code run through the same `--model` path an explicit option uses, and an explicit `--model` wins; for Muse an explicit `--model` stays refused. A Muse run that fails with `does not exist or you lack access` prints the fixed `refused: model_gone` line with the model name and one logbook entry, shaped like the `hook_not_confirmed` report. The example file gains one commented Muse `model: muse-spark-1.3` line and one for a Claude agent.

The negative case `model for claude` of tests/agents/test_agents_opencode_file.py was removed on purpose: the refusals now live in tests/test_muse_try_07_agentmodel.py as test_bad_claude_models_are_refused_with_the_field_message and test_bad_muse_models_are_refused_with_the_field_message.
