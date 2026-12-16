section: Goal loop
title: The goal flow runs on a project that is not this repository
number: 486

The goal flow assumed this repository: two docs parts by right for
every task, `python3 -m unittest` as the only test command, the repo
tools whenever the worktree holds them, and the supervisor pair as the
only author of number commits. A planted project that is not Python and
has no docs parts or tools folder could not run the flow: the plan named
files by right the project does not have, the scope check required a
status part that does not exist, and the config refused the project's
own file for its new keys.

- What happens today: the project's own file `umwayi.json` holds
`project_name`, `pr_header`, `own_files`, `test_command`, `tools` and
`commit_author`. Each is bounded and validated, unknown keys are
ignored, and a bad file falls back to today's values the way the brand
does. `own_files` holds at most 4 path templates with `{goal}` and
`{task}`; an empty list means none, and the default is today's two.
Callers that know the root ask `umwayi/anyproject.py` for the
project's list; `goalpacket.own_files` is unchanged. A project with
none skips the status and limits requirement, the builder card, the
tester scope lines and the docs part of the pull request text. The plan
prompt names the project's own files and test command, or today's
words when the file is absent. The merge tool, the number tool and the
generated list run only when the worktree holds them and the project
uses them; otherwise the step is skipped with its fixed word, never an
error. The number step does nothing for a project with no own files.
Number commits by the project's author are recognised next to today's
pair; the `umwayi/` prefix stays a push guard. `umwayi project start`
clones the new repository through the injected gh runner before writing
the root files into the clone, resumable by its own state record.
- Why it matters: umwayi-os exists to build other people's projects
and this repository is only the first test case. Without the project
file the flow cannot start, build, or publish anywhere else.
- A later fix: the grow fixes, which ride another branch.
