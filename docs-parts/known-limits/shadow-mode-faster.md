section: The panel
title: What the early vote, the kept vote and the wider start gate do not do
number: 417

- A vote taken while the checks run is spent when the head then moves for another reason (a merge of main, a red check that is fixed): the new head is voted on again. Two helper runs are the price of not waiting.
- The judges of an early vote do not know whether the checks pass. A reject for `tests_fail` can therefore only come from reading the diff.
- A kept vote is used again only when its seed still draws the same judges for the same builder. A panel list that changed makes every kept vote unused; nothing says so.
- `panel-votes.jsonl` is a plain file of the home, like the shadow rows. Someone who can write the home can write a row. Such a row still merges nothing by itself: green checks at the same head, the owner's Yes rule for `goal_merge`, the rows of the class and the veto window are read again at every merge. Only the newest 2000 rows are read.
- A pull request whose kept vote is not two accepts is sent back while its checks run, so its checks are never seen to end on that head.
- Pull requests are still opened one at a time on a repo. Another goal now builds past a goal with two waiting tasks, up to four waiting tasks together, but each still waits its turn to be published. More than one open pull request, or one pull request for a whole goal with its repair steps, is not built (queue task Q-0355).
- The tester and the guide's check still run one after the other: the check reads the tester's verdicts, so running them side by side would change what the check is. Not built.
- Six CI shards use twelve jobs on a pull request and twenty-four on a push to main. The seconds per file are the measured ones of three shards; the new split is balanced on those and was not measured again.
- A rule that blocks the fix builder of a failed task now costs up to three tries before the owner is asked. Each try is a helper run that ends at the first blocked command.
- The holder rule covers one wait cycle: an answered task with an open pull request. It is not a general deadlock check. A task that needs the owner while its pull request is open still holds the slot until the owner answers.
- `FIX_TRANSITIONS` lets any queued task start under the fix try mark. Which queued task may is decided before that, by `goalfix.holds_work` (answered, with a branch and a tip). The table alone no longer refuses it.
- A fix try of an answered task gets the fix packet of its last failure. What the owner was asked, and answered, is not in it.
- None of this ran with a real helper.
