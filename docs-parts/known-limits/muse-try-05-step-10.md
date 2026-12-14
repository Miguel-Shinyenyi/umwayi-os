section: Goal loop
title: What the answered-after-cap resume does not cover
number: 445

- The resume is only for tasks answered after their fix tries ran out. An answered task with tries left still goes to a fix try first, and its plain start still stops as leftover.
- The resume needs the task's own worktree on its branch, at the branch tip and clean. A task whose worktree is gone but whose branch is there still stops as leftover, and the owner removes the branch by hand.
- The resume runs the tester and the guide's check on the kept work with no builder. Work that failed its checks three times fails again unless the branch changed since.
- The no-start naming cannot read what cannot be read. A pass whose records cannot be read still says only that the view cannot be read.
- The release of the holder only covers branch holders at the cap. A task with an open pull request still holds its goal for its fix try.
