section: Goal loop
title: What the amendment step does not cover
number: 447

- The loop never applies a due amendment by itself. `amend.maybe_apply_due` lists what the switch would apply, but only the owner's `umwayi amend apply` runs it; with the switch off an accepted amendment stays recorded in shadow.
- No real judge voted. The vote path runs through `shadow.judges_for` and `panel.parse_verdict`, but every test uses made-up verdict texts; no helper was asked.
- The owner notice is best effort. `tell_owner` sends one ntfy message with the veto line, but with no topic configured it only counts the message; the veto line is also in the logbook entry.
- Evidence reads only what the records hold. A harm counts only with a well formed date inside 14 days; a task file that cannot be read gives no task and no failed-or-capped count; free text anywhere never counts.
- The floor revert fires only in `umwayi check`. Other paths that lower a call through the always owner stop record nothing on the amendment; the answer they give is unchanged either way.
- A guard change is only filed, never shaped. Apply writes one queue task that names the amendment, but nothing checks that the later pull request carries the `Amendment: A-NNNN` line; that check belongs to a later step.

What a green pull request of a lapsed task does not cover

Step 4 (Q-0582, 2026-12-15): the merge step looks at every open pull request of a task of the root whose head is green, whatever the state of the task.

- A failed task whose pull request the panel merges is not recorded as merged. The state table has no move from `failed` to `merged`, and this step adds none, so `record_merged` reports the merged pull request through the same refused-record path as before ("could not be recorded as merged ... It waits for the owner"). A task that needs the owner is recorded as before (`merged_while_waiting` drops the ask and closes its queue row as "Merged").
- A reject on the head of a lapsed task still blocks, and no fix try starts for it. `fix_after_reject` only runs for a task still in review, so the refusal is remembered at its head like any other, and the task stays as it was.
- Only pull requests of the root's own tasks are covered. A pull request from outside (`fix/...`, `muse/try-NN`) is untouched by this step; step 5 decides that lane.

What voting on outside pull requests does not cover

Step 5 (Q-0463, 2026-12-15): the panel votes on every open pull request of the project's repository that is not a draft, in shadow form first.

- The vote needs the author's helper to have a seat, as for the loop's own. A pull request whose author sits on no panel helper gets two judges of two platforms drawn by seed; a panel that spans one helper, or names that are no panel, judges nothing and the pull request waits.
- A kept vote is read only at the very same head and only when the kept seed still draws the same judges for the same author. A panel that changed since, or an author login that changed, gets a new vote with a fresh seed, so its judges may differ from the shadow vote's.
- An outside wait holds no slice. The veto window of an accepted outside pull request is finished by a later pass of `merge_judged`; `panel_work` does not keep a slice alive for it, so with no other panel work the window ends on the next slice, not the current one.
- Drafts are never voted on, and a pull request the loop already counts as its own is never handled as outside, even when its branch is named `fix/...` or `muse/try-NN`: outside means not any task's own number.
- No real helper ran and no real pull request was merged. Every new check uses a fake pull request list, fake facts, made up verdicts and a fake merge step; the switch-on merge path was shown with the same gate call the loop's own uses, not with a real merge.
- The vote still needs the diff and both judges. A head the panel has not judged gets its vote first through the same `vote_at` path, so an unreadable or too large diff, a silent judge, or a missing seat sends the pull request back or to the owner exactly as today.
- No real helper ran. Every new check uses a fake merge step, a fake vote, and a fake GitHub head.
