# Research for lane h02a (Q-1833, Q-1834, Q-1829, Q-1817)

## Purpose

Four items of e2e50: the guide's check answer gets one re-read (Q-1833), the main revert gate is waived only for a delete the plan names (Q-1834), the ledger reserve name against the drawn seat (Q-1829), and a small pin checker for the image commands (Q-1817, PR 595 rebuilt).

## Current state

| Item | Choice | Source | What was taken |
| --- | --- | --- | --- |
| Q-1833 | One more ask, once per run, when a clean commit in scope exists | `umwayi/goalrun.py` `reread_wanted` (PR 596, the tester) | The guide has its own flag, so the tester's re-read does not use it up. Bounded retry of one is the same shape as a CI job retry limit. |
| Q-1834 | Waive only a path that is a task file and named with delete or remove on one plan line | `umwayi/goalpacket.py` `declared_removed` | Every other reverted file still ends the task as `file_outside_packet`. |
| Q-1829 | No change to the ledger | `umwayi/goalbudget.py` `_window` (G-0716o) | The reserve names the helper that started (busy redirect, `LINE_REDIRECT`). Spend is counted by run id. A flat `unknown` settle comes from the platform row of `units.yaml` (owner file) and the telemetry, see Open questions. |
| Q-1817 | Check `npm install` for `@x.y.z` and `pip install` for `==` or `--require-hashes` | https://pip.pypa.io/en/stable/topics/secure-installs/ : "Requirements must be pinned (either to a URL, filesystem path or using `==`)." | `deploy/imagecmds.py` `unpinned_installs`, run over every `*_COMMANDS` tuple. Only `pip install --require-hashes` in the Aider chain is found today. |

## Decisions log

- 2026-12-28 (h02a): the pin checker is smaller than PR 595. It touches no docs, no ci row of the audit design and no status part of another task.
- 2026-12-28 (h02a): Q-1829 is not a labelling bug. The reserve of run 801711ca names u-guide2 because the busy redirect started u-guide2. A fixture pins that the spend is still counted by id and that the settle is not measured.
- 2026-12-28 (h02a): the checker covers `deploy/imagecmds.py` only. The Grok `npm install` line is in `deploy/modal_projects.py` (outside this lane).

## Open questions

- `measured unknown` with a flat 100 UU: the platform row in `units.yaml` (owner file) decides the reading, and a Claude Code run reads cost only from the telemetry receiver. Wiring the CLI's printed cost is not cheap here and was not done. Recommendation: queue a task to read `units.yaml` `platforms.<name>.reading` for the seats that show `unknown` and give them `runs` (declared) or `tokens`, so the flat 100 UU is at least declared.
- Whether the checker should also read `deploy/modal_projects.py`. Recommendation: yes, in a later task of that file's lane.

## Links

- https://pip.pypa.io/en/stable/topics/secure-installs/
