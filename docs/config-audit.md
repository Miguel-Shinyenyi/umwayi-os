# Config audit

## Purpose

This page records which keys each example config declares and which code reads them (Opt-12). The audit is [tools/config_audit.py](../tools/config_audit.py): pure and read only, it prints the table below and the same result as JSON with `--json`. A key with no reader is unread, which is a finding. The test `tests/test_config_audit.py` pins the unread list in `tests/data/config_audit_unread.json`: the list may only shrink, and a new unread key fails with its name.

## Current state

Scope: the active (non comment) mapping keys of `units.yaml` (the real file stands in for the missing `units.example.yaml`), `autonomy.example.yaml`, `agents.example.yaml`, `goal.rules.example.yaml`, `serve.rules.example.yaml`, `schedule.example.yaml`, and the project key list of `umwayi/anyproject.py`. A reader is a line under `umwayi/`, `deploy/` or `tools/` where the key appears as a dict key or attribute read; tests, docs and the audit tool itself are not searched. Comment only keys (for example the `amend_apply` line of `autonomy.example.yaml`) are out of scope. Short generic keys (`name`, `at`, `run`, `day`) match broadly, so their `used` verdict is weaker than that of distinctive keys; the ratchet still catches a key that loses every reader.

Result on 2026-12-17: 63 keys audited, 0 keys not found in code. The audit is a string match: it shows that a key's name appears in code, not that the code reads it as a config key. Short names such as `day`, `type` and `rules` match many unrelated lines, so a clean result is not proof.

| key | config | readers | status |
| --- | --- | --- | --- |
| version | units.yaml | umwayi/acp.py:444, umwayi/agents.py:1382, umwayi/agents.py:1530 | used |
| public | units.yaml | umwayi/agents.py:2462, umwayi/goalgrow.py:748, umwayi/muse.py:455 | used |
| providers | units.yaml | umwayi/agents.py:965, umwayi/credits.py:116, umwayi/muse.py:462 | used |
| muse | units.yaml | umwayi/agents.py:112, umwayi/agents.py:597, umwayi/agents.py:609 | used |
| cost_kind | units.yaml | umwayi/units.py:221, umwayi/units.py:482, umwayi/units.py:493 | used |
| limit | units.yaml | umwayi/budget.py:321, umwayi/goalevidence.py:189, umwayi/goalevidence.py:202 | used |
| credits_uu | units.yaml | umwayi/units.py:113 | used |
| acceptance | units.yaml | umwayi/units.py:228, umwayi/units.py:229, umwayi/units.py:230 | used |
| accepted_free | units.yaml | umwayi/units.py:114, umwayi/units.py:534, umwayi/units.py:536 | used |
| date | units.yaml | umwayi/agents.py:1811, umwayi/agents.py:1824, umwayi/agents.py:1832 | used |
| amount_uu | units.yaml | umwayi/units.py:114, umwayi/units.py:230, umwayi/units.py:544 | used |
| source | units.yaml | umwayi/archive.py:34, umwayi/archive.py:75, umwayi/autonomy.py:201 | used |
| version | autonomy.example.yaml | umwayi/acp.py:444, umwayi/agents.py:1382, umwayi/agents.py:1530 | used |
| enabled | autonomy.example.yaml | umwayi/agents.py:1047, umwayi/autonomy.py:46, umwayi/autonomy.py:355 | used |
| window_days | autonomy.example.yaml | umwayi/autonomy.py:47, umwayi/autonomy.py:299 | used |
| min_decisions | autonomy.example.yaml | umwayi/autonomy.py:48, umwayi/autonomy.py:396, umwayi/autonomy.py:406 | used |
| min_lower_bound | autonomy.example.yaml | umwayi/autonomy.py:49, umwayi/autonomy.py:400, umwayi/autonomy.py:407 | used |
| confidence_z | autonomy.example.yaml | umwayi/autonomy.py:50, umwayi/autonomy.py:399, umwayi/autonomy.py:550 | used |
| revert_weight | autonomy.example.yaml | umwayi/autonomy.py:51, umwayi/autonomy.py:394, umwayi/autonomy.py:399 | used |
| max_cost_uu | autonomy.example.yaml | umwayi/autonomy.py:52, umwayi/autonomy.py:388, umwayi/autonomy.py:407 | used |
| cooldown_days | autonomy.example.yaml | umwayi/autonomy.py:53, umwayi/autonomy.py:309 | used |
| max_moves_per_day | autonomy.example.yaml | umwayi/autonomy.py:54, umwayi/autonomy.py:403, umwayi/autonomy.py:408 | used |
| agents | agents.example.yaml | umwayi/agents.py:285, umwayi/agents.py:286, umwayi/agents.py:438 | used |
| name | agents.example.yaml | umwayi/acp.py:444, umwayi/agents.py:331, umwayi/agents.py:334 | used |
| platform | agents.example.yaml | umwayi/agents.py:317, umwayi/agents.py:331, umwayi/agents.py:334 | used |
| command | agents.example.yaml | umwayi/agents.py:331, umwayi/agents.py:334, umwayi/agents.py:559 | used |
| workdir | agents.example.yaml | umwayi/acp.py:162, umwayi/acp.py:451, umwayi/agents.py:331 | used |
| max_turns | agents.example.yaml | umwayi/agents.py:332, umwayi/agents.py:595, umwayi/agents.py:596 | used |
| timeout_minutes | agents.example.yaml | umwayi/agents.py:332, umwayi/agents.py:601, umwayi/agents.py:602 | used |
| trust_tools | agents.example.yaml | umwayi/agents.py:331, umwayi/agents.py:582, umwayi/agents.py:583 | used |
| transport | agents.example.yaml | umwayi/agents.py:331, umwayi/agents.py:564, umwayi/agents.py:565 | used |
| provider | agents.example.yaml | umwayi/agents.py:332, umwayi/agents.py:636, umwayi/agents.py:638 | used |
| model | agents.example.yaml | umwayi/acp.py:50, umwayi/acp.py:188, umwayi/agents.py:332 | used |
| rules | goal.rules.example.yaml | umwayi/cli.py:409, umwayi/cli.py:748, umwayi/cli.py:1332 | used |
| rules | serve.rules.example.yaml | umwayi/cli.py:409, umwayi/cli.py:748, umwayi/cli.py:1332 | used |
| id | serve.rules.example.yaml | umwayi/acp.py:219, umwayi/acp.py:226, umwayi/acp.py:243 | used |
| title | serve.rules.example.yaml | umwayi/acp.py:337, umwayi/acp.py:371, umwayi/agents.py:2882 | used |
| text | serve.rules.example.yaml | umwayi/acp.py:331, umwayi/acp.py:332, umwayi/acp.py:535 | used |
| cause | serve.rules.example.yaml | umwayi/amend.py:87, umwayi/amend.py:90, umwayi/amend.py:439 | used |
| verdict | serve.rules.example.yaml | umwayi/amend.py:505, umwayi/amend.py:506, umwayi/amend.py:534 | used |
| matchers | serve.rules.example.yaml | umwayi/amend.py:208, umwayi/goalrun.py:1092, umwayi/goalrun.py:1135 | used |
| type | serve.rules.example.yaml | umwayi/acp.py:331, umwayi/acp.py:535, umwayi/acp.py:590 | used |
| class | serve.rules.example.yaml | umwayi/autonomy.py:412, umwayi/panel.py:304, umwayi/panel.py:332 | used |
| schedules | schedule.example.yaml | umwayi/schedule.py:159, umwayi/schedule.py:167, umwayi/schedule.py:171 | used |
| name | schedule.example.yaml | umwayi/acp.py:444, umwayi/agents.py:331, umwayi/agents.py:334 | used |
| run | schedule.example.yaml | umwayi/acp.py:24, umwayi/agents.py:335, umwayi/agents.py:1300 | used |
| job | schedule.example.yaml | umwayi/cli.py:1352, umwayi/jobs.py:14, umwayi/jobs.py:238 | used |
| every | schedule.example.yaml | umwayi/goalvet.py:89, umwayi/schedule.py:47, umwayi/schedule.py:48 | used |
| day | schedule.example.yaml | umwayi/amend.py:888, umwayi/goal.py:1125, umwayi/goalbudget.py:82 | used |
| at | schedule.example.yaml | umwayi/amend.py:302, umwayi/amend.py:322, umwayi/amend.py:443 | used |
| jobs_file | schedule.example.yaml | umwayi/schedule.py:47, umwayi/schedule.py:266, umwayi/schedule.py:269 | used |
| workflow | schedule.example.yaml | umwayi/cli.py:446, umwayi/cli.py:2081, umwayi/cli.py:2083 | used |
| project_name | anyproject | umwayi/anyproject.py:99, umwayi/anyproject.py:100, umwayi/config.py:22 | used |
| pr_header | anyproject | umwayi/anyproject.py:101, umwayi/anyproject.py:102, umwayi/config.py:22 | used |
| own_files | anyproject | umwayi/anyproject.py:173, umwayi/config.py:22, umwayi/goal.py:509 | used |
| test_command | anyproject | umwayi/anyproject.py:236, umwayi/config.py:22, umwayi/goalconflict.py:100 | used |
| tools | anyproject | umwayi/anyproject.py:251, umwayi/config.py:22, umwayi/goalpush.py:250 | used |
| merge_main | anyproject | umwayi/anyproject.py:63, umwayi/anyproject.py:64, umwayi/goal.py:2017 | used |
| pr_number | anyproject | umwayi/anyproject.py:63, umwayi/anyproject.py:64, umwayi/goal.py:2153 | used |
| generated_files | anyproject | umwayi/anyproject.py:63, umwayi/anyproject.py:65, umwayi/goalcommit.py:348 | used |
| commit_author | anyproject | umwayi/anyproject.py:278, umwayi/config.py:23, umwayi/goalpush.py:167 | used |
| name | anyproject | umwayi/acp.py:444, umwayi/agents.py:331, umwayi/agents.py:334 | used |
| email | anyproject | umwayi/anyproject.py:32, umwayi/anyproject.py:281, umwayi/goalcommit.py:24 | used |
| excerpts | anyproject | umwayi/anyproject.py:301, umwayi/goalgrow.py:716 | used |

### Unread keys

None: the unread count is 0, so there is no key to remove or wire.

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-17 | The audit covers active keys only, not comment suggested ones (Opt-12) | comments are prose with colons, so parsing them adds noise and misses quoted keys, and the scope is written down here instead |
| 2026-12-17 | `units.yaml` stands in for the missing `units.example.yaml` | no example file with that name exists in this repository |
| 2026-12-17 | The unread list is empty and pinned by the fixture | every key has at least one reader, so the ratchet guards future keys instead of present debt |

## Open questions

- Should comment suggested keys (such as the `scan_fixes` line of `autonomy.example.yaml`) join the audit once a parser reads them without prose noise.
- Should short generic keys get a stricter match (validator module first) so their `used` verdict means more.
