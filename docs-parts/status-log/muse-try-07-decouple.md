date: 2026-12-16
pr: none
what: Decouple the build flow from this repository (muse try 7, items Any-1 to Any-6)
tests: python3 -m unittest tests.test_muse_try_07_decouple tests.test_muse_try_07_anyproject tests.test_muse_try_07_start

The build flow worked only on this repository. This change gives each
project its own file: `umwayi.json` now also holds `own_files`,
`test_command`, `tools` and `commit_author`, each bounded and validated
with unknown keys ignored and fallback to today's values on a bad file.

- Any-1: `goalpacket.own_files` is unchanged; callers that know the
root ask `anyproject.own_files_for`. An empty list means none: the
plan check, the builder card, the tester scope and the pull request
text all skip the docs parts.
- Any-2: `umwayi project start` clones the new repository with
`gh repo clone OWNER/NAME FOLDER` before writing the root files into
the clone, with its own state record, resumable and idempotent.
- Any-3: `test_command` defaults to `python3 -m unittest`; the plan,
builder, tester, check and conflict paths name it. The merge, number
and generated tools run only when the worktree holds them and the
project uses them; otherwise the step is skipped with one fixed word.
The number step does nothing for a project with no own files.
- Any-4: number commits by the project's author are recognised next
to today's supervisor pair. The `umwayi/` prefix is untouched: it is a
push guard.
- Any-6: `tests/test_muse_try_07_decouple.py` runs the real flow on a
planted non-Python git repository: plan to opened draft pull request,
no docs-parts required or created, no word of this repository in the
pull request, the flow's commits carry the project's author, and the
default flow still produces today's two files.
- Config: `umwayi/config.py` accepts the new keys and keeps only the
private list from the file; no guard pins the key set.
