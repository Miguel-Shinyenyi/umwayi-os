# Research for G-0676x (guide row G-0393 asks 7 and 8)

## Purpose

Three weak tests were tightened and two owed items were built: the one fixed line a 400 from Bedrock gets in the proxy log, and a small table of role seats drawn per helper. Each choice was searched with `python3 -m deploy.websearch` and stored with `umwayi/research.py append` into a temporary store (R-0001 to R-0003).

## Current state

| Item | Choice | Source (https) | What was taken |
| --- | --- | --- | --- |
| Aider 400 line | After the `upstream error 400 TYPE: MESSAGE` line, the proxy logs `upstream status 400: not retried by the proxy, the answer went to the harness as it is` | https://docs.aws.amazon.com/sdkref/latest/guide/feature-retry-behavior.html and https://docs.litellm.ai/docs/errors/bedrock/validation-exception | AWS SDKs retry transient errors and throttling only; a 400 is a fault of the request. Bedrock returns a ValidationException as HTTP 400 and names its cause. So the line says what happened to the 400 and the earlier line says why. |
| Seat table | `rolerotation.table_lines`: one row per helper (at most ten), one column per kind of seat, printed once per slice after the `Role seats drawn today` line | https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/table/ | A status table has one row per instance and one column per measure, sorted by the largest. |

## Decisions log

- 2026-12-25 (G-0676x): the guide gave no columns for the "10 rotation run table". The columns judge, reserve, builder, tester and guide are our reading; the ten is read as at most ten helper rows. The counts are the seats drawn today (`used_today`), the same data as the `use_line`.
- 2026-12-25 (G-0676x): the table is printed once, the first time the panel steps of a slice finish, not at the very end; a loop restart does not print it again.
- 2026-12-25 (G-0676x): the 400 line is logged for every 400 (Aider's plain `converse` calls and the rest), because the proxy never retries any call.
- 2026-12-25 (G-0676x): tests of G-0670i, G-0673t and G-0670j now assert the real functions (`queuedecide.meaning`, `panelstep._verdict_words`, `container.copilot_check`, `sessionstore.save_changed`). No bug was found.

## Open questions

- Is the table what the guide meant? If it wants other columns, they are one tuple (`TABLE_KINDS`).
- A Modal run must show the new 400 line next to the `upstream error 400` line of an Aider builder.

## Links

- https://docs.aws.amazon.com/sdkref/latest/guide/feature-retry-behavior.html
- https://docs.litellm.ai/docs/errors/bedrock/validation-exception
- https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/table/
