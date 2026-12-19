date: 2026-12-19
pr: none
what: a refused agent gate names the failed check
tests: tests.test_g0361_gate_reason

The Modal slice of 2026-12-19 ended its first planning goal with the words agent_cannot_be_gated and nothing else. The gate runs six or more checks: the helper command on the path, its version, the login, the hook script, the hook self test and the sandbox settings. The owner could not tell which one failed, so the run could not be fixed from its log. This change prints one Gate line before the refusal. The line names the agent, the failed check and its detail, scrubbed of secrets, emails and home paths and cut at 200 characters. A gate that cannot run, an agents file that cannot be read or a name that is not in it, prints its own line. The exit code, the cause word and the records stay as they were. Seven tests with fakes cover a named check, a result with no failed line, a gate that raises, an unknown agent, a pass that says nothing, and scrubbing of keys and emails. This closes the queue row of G-0361 and unblocks reading the Modal run.
