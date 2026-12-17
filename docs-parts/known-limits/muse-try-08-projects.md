section: Users and user accounts
title: Projects hold versioned main goals, modules, and a page ready outline
number: 513

Part 3 of the users and user accounts module is pure code in `umwayi/accountprojects.py`, behind the design in [the accounts design](accounts-design.md). It grows the part 1 project list into real projects: `project.json` holds id, owner, name, created and modules, and `goal-versions.jsonl` holds one version per line. There is no chat, no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 4 to 11 of the design.

- Creation goes through the part 1 call, so the 11th project is refused with the part 1 fixed line: `A user has up to 10 projects for now.`
- Every other refusal uses the part 1 fixed line with no detail: `The account request was refused.` It covers a bad pid, another user's project, a path trick, a corrupt file, a bad module, and an oversize goal or file.
- `save_goal` appends a version only when the text differs from the current one, refuses text over 256 KiB, and returns the version number. The sha, the size and the gapless numbering are rechecked on every read.
- `goal_history` returns the versions without text plus added and removed line counts, so a page can show how the main goal grows. `project_outline` returns the plain tree a page draws as a mind map.
- Modules are at most 12 with unique slug ids, each with a name, a main goal of at most 8 KiB, and a state of draft, building or done. Module goals are not versioned. The project state is derived from its modules.
- An admin read of another user's project is audited with what `get_project` and visible to that user. Writes stay owner only: an admin write to another user's project is refused.
- A project file over 256 KiB and a versions file over 8 MiB are refused fail closed.
