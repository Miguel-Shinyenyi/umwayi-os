section: Users and user accounts
title: Task board and mind map as read models, and the project work folder
number: 515

Part 5 of the users and user accounts module is pure code in `umwayi/accountboard.py`, behind the design in [the accounts design](accounts-design.md). Each user project runs as a umwayi project in its own work folder, and the board and the map are read only views over it. There is no story or bible writer, no linked tool, no report, no web app, and no page yet. Those are parts 6 to 11 of the design.

- `accountprojects.project_root` returns `<root>/accounts/<uid>/projects/<pid>/work/`, derived from the store root and the validated list held ids, never from user text, created on demand. A bad pid, a path trick, or another user's pid is refused with the part 1 fixed line before any path is touched. An admin read is audited with what `get_project` and when None, and visible to that user.
- Steps are the state words of `goalpacket.STATES` in order; no new word is invented. Tasks come from the goal records and from the open queue rows no goal was planned from, which read as `queued` at step 0. At most 500 tasks, newest first: open queue rows by row number, then goal tasks by goal and task.
- Each task holds goal, task, title, state, step, step name, pr, spent whole UU, story, and video. The title is the mapped queue row's title, else the first line of the task packet's goal. The story flag parses the builder's status part, the number is its `pr` header, and the video flag checks `videos/pr-<number>.mp4`.
- Missing or corrupt records are skipped and counted under `unreadable`, never crashed on and never invented. A corrupt tree fails closed; a missing tree gives the modules only. A link inside the work folder is never followed; the task that needs it counts as unreadable. A corrupt spend counts the task as unreadable too.
- The mind map returns the part 3 outline with, under each module the tree names, the nested nodes of `.umwayi/goal-tree.json` (at most 400), each node's checks count, and the goal tasks and open rows attached to a leaf by the `[node ID]` tail tag.
