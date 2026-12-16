section: Builder lessons from projects (try 07, step 0.2)
title: What any project pull requests do and do not cover
number: 480

Step 0.2 (2026-12-16): a planted project that is not this repository
opens a pull request in its own name. The name and the header line
come from the project's own files (root umwayi.json `project_name`
and `pr_header`, read by umwayi/anyproject.py); a missing or malformed
value falls back to today's values for this repository. The task and
goal pull request builders take the brand as arguments and default to
today's text, and the open paths load the brand from the root, so this
repository's own text stays byte for byte.

- Only the task and goal pull request text is branded. goalpr.pr_text
  and goalcombine.combine_text replace umwayi-os with the project name
  and the logo line with the project header; the tool word umwayi in
  passing sentences stays, since every project on this system runs it.
- Commit authors, the task branch shape and the guidance source list
  are untouched. Changing them would weaken the publish check, the
  push guard or the guidance validation, so each stays as the known
  limit named in the step report with the exact owner change.
- Scripts outside the goal flow keep this repository's names. The board
  status, the history backfill and the green check name
  Miguel-Shinyenyi/umwayi-os; the container test user and the Modal app
  names stay. They never run between a main goal and its merged pull
  request, so they are recorded as known limits, not changed.
- Python checks are skipped, not forced. The conflict and publish
  steps only run checks the packet names as python3 -m unittest
  sentences; a planted project with no such checks opens its pull
  request without them, which the step test proves.
