# A change to a guarded file goes to the panel first

## Purpose

Owner rule, 2026-12-18: when a build needs a change in a guarded file, it does not stop for the person and it does not edit
around the guard. It asks the panel. The person is told only when the panel says no. Automation first.

Code: `umwayi/guardask.py` (the rule), `umwayi/goalpacket.py` (`files_problem` and `parse_plan` take an `allow` tuple, empty by
default), `umwayi/goalrun.py` (`_PlanRun.guard_allow`, the plan parse loop, the scope check in the task's end step, `move`).
Test: `tests/test_g0339_guard_ask.py`. Off switch: `UMWAYI_GUARD_ASK=0` leaves the loop exactly as it was.

## Current state

### Which paths are guarded

The module adds no list. It reads the two the repo has.

| Word | Source | What happens |
| --- | --- | --- |
| `protected` | `goalpacket.is_protected`, the loop's list of paths a plan may not name | the panel is asked |
| `owner_file`, `workflow`, `guard_list`, `budget`, `safety_file`, `secret`, `spec`, `main_goal`, `mode_file` | `panel.never_delegated`, the panel's never list | never sent to the panel; the owner is told |
| `panel_file` | `OWN` in `guardask.py`: the panel's own two files | never sent to the panel; the owner is told |
| `path_unclear` | a path that is not a plain relative path | the owner is told |

The panel never judges its own rules, security controls, the audit log, budgets, secrets or workflows. Those rows of the
never list stay as they were. The panel's own exception stays too: the three lists a tool writes (`tools/ci_map.json`,
`tools/ci_map_table.md`, `tools/ci_shards.json`) are not guarded.

### The flow

1. A guide's plan lists a protected file. `parse_plan` refuses it with the word `protected`, as before.
2. `_PlanRun.guard_allow` reads the files of the plan. For each protected file it calls `guardask.gate`. At most five files; more
   means the plan is refused as before.
3. A protected file gets a request record under `.umwayi/guardask/`, then a vote: two judges, the panel's own verdict lines
   (`panel.parse_verdict`), the panel's own rule (`panel.decide_plan`), one second round after a split.
4. Two accepts approve exactly that file for exactly that task, today. The plan is parsed again with those entries allowed.
   The scope check at the end of the build treats an approved path like the task's own file. A merged or stopped task closes its records.
5. Anything else denies: two rejects, a split twice, no judge, no names, a fault. The plan is refused as before and the
   owner is told once.

The plan is all or nothing. One file the panel did not approve, or one owner file, refuses the whole plan.

### What the owner sees

- `Guard: NAME may only be changed by the owner.` for a path the panel is never asked about.
- `Guard: the panel did not approve a change to PATH for task ID, the owner is told.` (NAME in place of PATH) when the panel said no or could not decide.

NAME is the protected list's own entry (`docs-parts/`, `.github/`, `rules.yaml`) or the guard's word (`panel_file`, `safety_file`). A path comes from a plan that a helper wrote, so it is never printed or put in the queue.

Each is printed once and becomes one open `decision` row in the queue, once per task and path. The queue's notice path
(`deploy/notify.py`) sends the row. Nothing here reads or prints a notice topic.

### What a record holds

The task id, the path, a reason line cut to 200 characters (a line with a key shaped run, a Bearer word, an email or a
secret like name is dropped; line breaks and other control characters are removed first, so a reason that spans several lines becomes one line and a pasted `verdict:` line cannot start a line of its own), the counts of added and removed lines, the votes as words. Never a file body.

### What is not built

- **The real judges.** `_PlanRun.guard_judge` is `None` until a caller supplies the two judges as `judge(name, prompt) -> text`.
  Today the panel's judges run in `deploy/panelstep.py`, which is an owner file, so this change does not edit it. With no judges
  every ask is undecided and the owner is told, which is what happened before plus one notice.
- **Pins in tests.** A guard test pins lines of a file (for example `tests/test_g0304_deploy.py`). There is no list of them in
  code, so a build that edits a pinned file outside the lists above is stopped by CI and not by this gate.
- **The scope check at a fix try.** An approval is read at the first build's scope check. A fix try reads it the same way
  through `approved_paths`.

## Decisions log

- 2026-12-18, owner: a change to a guarded file asks the panel first; the owner is told only when the panel says no.
- 2026-12-18, owner: automation first; involve the person last.

## Open questions

- The owner's rule names workflow files and owner files, and the panel's never list holds them. This change keeps the never
  list as it is. To let the panel decide any of them, the owner changes `umwayi/panel.py`, which only the owner edits.
