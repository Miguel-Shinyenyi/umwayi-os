date: 2026-12-17
pr: none
what: Muse try 7 audit of what is configured against what is used (Opt-10, Opt-11, Opt-12): a read only audit tool with its test and fixture, plus three docs. The [config audit](config-audit.md) prints every active key of each example config and the anyproject keys with its readers and finds no unread key. The [Modal options](modal-options.md) lists what the deploy code sets and recommends later or skip for each unset option. The [repo settings](repo-settings-audit.md) records the CI triggers, the ruleset and a ready to apply merge queue patch. No deploy file and no workflow file changed.
tests: python3 -m unittest tests.test_config_audit tests.test_docs tests.test_ci_map tests.test_generated_files

The three docs are linked from this row so they resolve from the status log; PROJECT.md links stay the owner's to add.
