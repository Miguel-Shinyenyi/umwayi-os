section: Goal orchestration
title: What recording a merged task that needs the owner does not cover
number: 426

- Only a task in `needs owner` takes the new move. A task that is `failed` or `stopped` whose pull request is merged stays as it is.
- The commit must be named and be on the local main. The command does not ask GitHub whether it is the merge of the task's own pull request; the driver does that read before it calls the command.
- An ask whose deadline has passed is denied first, as for every writing command, and the task is then `stopped`, not merged.
- It needs the owner's Yes rule for `panel_merged`, as the record of a task in review does. Without it the task waits as before.
- The task's cost of the day and its fix tries are not changed.
- None of this ran with a real helper.
